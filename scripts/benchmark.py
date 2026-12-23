#!/usr/bin/env python3
"""Reusable synthetic benchmark for the Redspine server and Web bundle.

Starts an isolated Redspine server with a temporary database, seeds a deterministic
synthetic catalog through the public API, measures binary sizes, memory/CPU usage,
per-endpoint latency percentiles and concurrent read throughput, and prints/writes a
Markdown + JSON report. Uses only the Python standard library and loopback HTTP.

Run via scripts/benchmark.sh (which builds first), or directly:
  python3 scripts/benchmark.py --server-bin build/bench/redspine-server --web-dir packages/web/web
"""
import argparse
import concurrent.futures
import datetime
import http.client
import json
import os
import platform
import random
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[k]


def summarize_ms(samples):
    if not samples:
        return {}
    ms = [v * 1000.0 for v in samples]
    return {
        "count": len(ms),
        "min_ms": round(min(ms), 3),
        "p50_ms": round(statistics.median(ms), 3),
        "p95_ms": round(percentile(ms, 95), 3),
        "p99_ms": round(percentile(ms, 99), 3),
        "max_ms": round(max(ms), 3),
        "mean_ms": round(statistics.fmean(ms), 3),
    }


def proc_rss_mb(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return 0.0


def proc_hwm_mb(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return 0.0


def proc_cpu_seconds(pid):
    try:
        parts = Path(f"/proc/{pid}/stat").read_text().split()
        hz = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        return (int(parts[13]) + int(parts[14])) / float(hz)
    except (OSError, ValueError, KeyError):
        return 0.0


class MemorySampler(threading.Thread):
    def __init__(self, pid, interval=0.05):
        super().__init__(daemon=True)
        self.pid = pid
        self.interval = interval
        self.stop_event = threading.Event()
        self.samples = []

    def run(self):
        while not self.stop_event.is_set():
            rss = proc_rss_mb(self.pid)
            if rss > 0:
                self.samples.append(rss)
            self.stop_event.wait(self.interval)

    def stop(self):
        self.stop_event.set()
        self.join(timeout=2.0)


class Client:
    def __init__(self, port):
        self.port = port
        self.conn = None

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except OSError:
                pass
            self.conn = None

    def _connect(self, timeout):
        self.close()
        self.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)

    def request(self, method, path, body=None, headers=None, timeout=30.0, measure=False):
        headers = dict(headers or {})
        data = None
        if body is not None:
            if isinstance(body, (dict, list)):
                data = json.dumps(body).encode()
                headers.setdefault("Content-Type", "application/json")
            elif isinstance(body, str):
                data = body.encode()
            else:
                data = body
        last_err = None
        for attempt in range(2):
            try:
                if self.conn is None:
                    self._connect(timeout)
                t0 = time.perf_counter()
                self.conn.request(method, path, body=data, headers=headers)
                resp = self.conn.getresponse()
                raw = resp.read()
                elapsed = time.perf_counter() - t0
                status = resp.status
                resp_headers = {k.lower(): v for k, v in resp.getheaders()}
                text = raw.decode("utf-8", "replace")
                try:
                    js = json.loads(text) if text else None
                except Exception:
                    js = None
                return status, resp_headers, text, js, elapsed
            except Exception as e:  # reconnect once on keep-alive EOF
                last_err = e
                self.close()
        raise RuntimeError(f"request failed {method} {path}: {last_err}")


def timed(client, method, path, iterations, body_fn=None, headers_fn=None, warmup=3):
    for _ in range(warmup):
        client.request(method, path(0) if callable(path) else path, body=None if body_fn is None else body_fn(0),
                       headers=None if headers_fn is None else headers_fn(0))
    samples = []
    errors = 0
    for i in range(iterations):
        path_i = path(i) if callable(path) else path
        body_i = body_fn(i) if body_fn is not None else None
        headers_i = headers_fn(i) if headers_fn is not None else None
        status, _, _, _, elapsed = client.request(method, path_i, body=body_i, headers=headers_i, measure=True)
        if 200 <= status < 300:
            samples.append(elapsed)
        else:
            errors += 1
    res = summarize_ms(samples)
    res["errors"] = errors
    return res


def dir_size_bytes(path):
    total = 0
    if path.exists():
        for p in path.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
    return total


def file_size(path):
    try:
        return Path(path).stat().st_size
    except OSError:
        return None


def human_bytes(n):
    if n is None:
        return "-"
    units = ["B", "KiB", "MiB", "GiB"]
    v = float(n)
    i = 0
    while v >= 1024.0 and i < len(units) - 1:
        v /= 1024.0
        i += 1
    return f"{v:.2f} {units[i]}" if i else f"{int(v)} B"


def seed_library(client, count, cookie, csrf):
    headers = {"Cookie": cookie, "X-CSRF-Token": csrf}
    ids = []
    for i in range(count):
        payload = {
            "title": f"Synthetic Shelf {i:04d}",
            "authors": [f"Bench Author {i % 37:02d}", f"Coauthor {i % 11:02d}"],
            "subtitle": f"Volume {i % 17}",
            "description": f"Deterministic synthetic catalog record {i} for benchmark timing and search.",
        }
        if i % 10 == 0:
            payload.update({
                "publisher": "Bench Press",
                "published_date": "2020-01-01",
                "language": "en",
                "page_count": 120 + (i % 400),
                "series_name": f"Benchmark Series {i // 25:02d}",
                "series_position": str((i % 25) + 1),
                "genres": ["Fiction", "Benchmark"],
            })
        status, _, text, js, _ = client.request("POST", "/api/v1/works", body=payload, headers=headers)
        if status != 201 or not isinstance(js, dict) or not js.get("id"):
            raise RuntimeError(f"seed failed at {i}: HTTP {status} {text[:200]}")
        ids.append(js["id"])
    return ids


def build_report(args, metrics):
    md = []
    md.append("# Redspine synthetic benchmark")
    md.append("")
    md.append(f"- Generated: {metrics['timestamp_utc']}")
    md.append(f"- Commit: `{metrics['commit']}`")
    md.append(f"- Platform: {metrics['platform']}")
    md.append(f"- Server binary: `{metrics['server_bin']}`")
    md.append(f"- Synthetic catalog: {metrics['works']} works ({metrics['iterations']} timed samples/endpoint, {metrics['concurrency']} concurrent clients)")
    md.append("")
    md.append("## Binary and asset sizes")
    md.append("")
    md.append("| Artifact | Bytes | Size |")
    md.append("|---|---:|---:|")
    for k, v in metrics["sizes"].items():
        if v is not None:
            md.append(f"| {k} | {v} | {human_bytes(v)} |")
    md.append("")
    md.append("## Memory and CPU")
    md.append("")
    md.append("| Metric | Value |")
    md.append("|---|---:|")
    md.append(f"| Startup to health (ms) | {metrics['startup_ms']} |")
    md.append(f"| Idle RSS (MiB) | {metrics['idle_rss_mb']} |")
    md.append(f"| RSS after seeding (MiB) | {metrics['after_seed_rss_mb']} |")
    md.append(f"| Peak VmHWM (MiB) | {metrics['peak_hwm_mb']} |")
    md.append(f"| Mean sampled RSS (MiB) | {metrics['mean_rss_mb']} |")
    md.append(f"| Max sampled RSS (MiB) | {metrics['max_sampled_rss_mb']} |")
    md.append(f"| CPU time total (s) | {metrics['cpu_total_s']} |")
    md.append(f"| Load-phase CPU (s) | {metrics['load_cpu_s']} |")
    md.append(f"| Load-phase wall (s) | {metrics['load_wall_s']} |")
    md.append(f"| Load-phase CPU utilization (%) | {metrics['load_cpu_percent']} |")
    md.append(f"| Total wall time (s) | {metrics['total_wall_s']} |")
    md.append("")
    md.append("## Feature timings (sequential)")
    md.append("")
    md.append("| Operation | n | p50 ms | p95 ms | p99 ms | max ms | mean ms | errors |")
    md.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for name, t in metrics["timings"].items():
        md.append(f"| {name} | {t.get('count', 0)} | {t.get('p50_ms', 0)} | {t.get('p95_ms', 0)} | {t.get('p99_ms', 0)} | {t.get('max_ms', 0)} | {t.get('mean_ms', 0)} | {t.get('errors', 0)} |")
    md.append("")
    md.append("## Concurrent read throughput")
    md.append("")
    conc = metrics["throughput"]
    md.append(f"- Requests: {conc['requests']}, concurrency: {conc['concurrency']}, wall: {conc['wall_s']} s")
    md.append(f"- Throughput: **{conc['requests_per_second']} req/s** (errors: {conc['errors']})")
    md.append(f"- Latency: p50 {conc['latency']['p50_ms']} ms, p95 {conc['latency']['p95_ms']} ms, p99 {conc['latency']['p99_ms']} ms")
    md.append("")
    md.append("## Raw JSON")
    md.append("")
    md.append("```json")
    md.append(json.dumps(metrics, indent=2, sort_keys=True))
    md.append("```")
    md.append("")
    return "\n".join(md)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server-bin", default=str(ROOT / "build" / "bench" / "redspine-server"))
    ap.add_argument("--web-dir", default=str(ROOT / "packages" / "web" / "web"))
    ap.add_argument("--works", type=int, default=300)
    ap.add_argument("--iterations", type=int, default=60)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--concurrent-requests", type=int, default=320)
    ap.add_argument("--json-out", default="")
    ap.add_argument("--markdown-out", default="")
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    server_bin = Path(args.server_bin).resolve()
    web_dir = Path(args.web_dir).resolve()
    if not server_bin.exists():
        print(f"server binary not found: {server_bin}", file=sys.stderr)
        return 2
    if not web_dir.exists():
        print(f"web dir not found: {web_dir}", file=sys.stderr)
        return 2

    tmp = Path(tempfile.mkdtemp(prefix="redspine-bench-"))
    port = free_port()
    env = dict(os.environ)
    env.update({
        "REDSPINE_DB": str(tmp / "redspine.db"),
        "REDSPINE_BLOB_DIR": str(tmp / "blobs"),
        "REDSPINE_WEB_DIR": str(web_dir),
        "REDSPINE_METADATA_FIXTURE": "1",
    })
    server_log = open(tmp / "server.log", "wb")
    t_launch = time.perf_counter()
    proc = subprocess.Popen([str(server_bin), "--port", str(port)], env=env, stdout=server_log, stderr=subprocess.STDOUT)
    sampler = None
    client = Client(port)
    started = False
    try:
        # wait for health
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                status, _, _, _, _ = client.request("GET", "/healthz", timeout=1.0)
                if status == 200:
                    started = True
                    break
            except Exception:
                time.sleep(0.02)
        startup_ms = round((time.perf_counter() - t_launch) * 1000.0, 2)
        if not started:
            raise RuntimeError("server did not become healthy")
        idle_rss = round(proc_rss_mb(proc.pid), 2)
        sampler = MemorySampler(proc.pid)
        sampler.start()

        # setup + login
        st, _, text, _, _ = client.request("POST", "/api/v1/setup", body={"username": "bench", "password": "redspine-bench-123"})
        if st != 201:
            raise RuntimeError(f"setup failed: {st} {text[:200]}")
        st, headers, text, js, _ = client.request("POST", "/api/v1/auth/web-login", body={"username": "bench", "password": "redspine-bench-123"})
        if st != 200:
            raise RuntimeError(f"login failed: {st} {text[:200]}")
        cookie = headers["set-cookie"].split(";", 1)[0]
        csrf = js["csrf_token"]
        auth_headers = {"Cookie": cookie}
        write_headers = {"Cookie": cookie, "X-CSRF-Token": csrf}

        work_ids = seed_library(client, args.works, cookie, csrf)
        after_seed_rss = round(proc_rss_mb(proc.pid), 2)

        # warmup metadata cache and list
        for _ in range(2):
            client.request("GET", "/api/v1/works?limit=200", headers=auth_headers)
            client.request("GET", "/api/v1/metadata/lookup?isbn=9780441013593&limit=3", headers=auth_headers)
            client.request("GET", "/api/v1/reading/overview", headers=auth_headers)
            client.request("GET", f"/api/v1/works/{work_ids[0]}", headers=auth_headers)
        client.request("POST", "/api/v1/auth/web-login", body={"username": "bench", "password": "redspine-bench-123"})

        cpu_load_start = proc_cpu_seconds(proc.pid)
        wall_load_start = time.perf_counter()
        n = args.iterations
        timings = {}
        timings["health"] = timed(client, "GET", "/healthz", n)
        timings["works_list_200"] = timed(client, "GET", "/api/v1/works?limit=200", n, headers_fn=lambda _i: auth_headers)
        queries = ["Synthetic", "Bench Author 07", "Shelf 0010", "Benchmark"]
        timings["catalog_search"] = timed(
            client, "GET", lambda i: "/api/v1/works?q=" + queries[i % len(queries)].replace(" ", "%20") + "&limit=50",
            n, headers_fn=lambda _i: auth_headers)
        timings["work_detail"] = timed(client, "GET", lambda i: f"/api/v1/works/{work_ids[i % len(work_ids)]}", n, headers_fn=lambda _i: auth_headers)
        timings["reading_overview"] = timed(client, "GET", "/api/v1/reading/overview", n, headers_fn=lambda _i: auth_headers)
        timings["metadata_lookup_cached"] = timed(client, "GET", "/api/v1/metadata/lookup?isbn=9780441013593&limit=3", n, headers_fn=lambda _i: auth_headers)
        # Metadata miss: unique queries (fixture provider returns search results for synthetic titles)
        def lookup_path(i):
            return f"/api/v1/metadata/lookup?q=Synthetic%20Shelf%20{i:04d}&limit=2"
        timings["metadata_lookup_miss"] = timed(client, "GET", lookup_path, min(n, 25), headers_fn=lambda _i: auth_headers, warmup=0)
        create_counter = [0]
        def create_body(_i):
            create_counter[0] += 1
            idx = create_counter[0]
            return {
                "title": f"Benchmark Created {idx:04d}",
                "authors": [f"Bench Author {idx % 19:02d}"],
                "subtitle": "Created during benchmark",
                "description": "Synthetic create-path benchmark work.",
            }
        timings["create_work"] = timed(client, "POST", "/api/v1/works", min(n, 40), body_fn=create_body, headers_fn=lambda _i: write_headers, warmup=0)
        # cached metadata lookup again after create
        timings["metadata_lookup_cached_after_writes"] = timed(client, "GET", "/api/v1/metadata/lookup?isbn=9780441013593&limit=3", min(n, 30), headers_fn=lambda _i: auth_headers)
        load_cpu_end = proc_cpu_seconds(proc.pid)
        wall_load_end = time.perf_counter()

        # concurrent throughput
        total = args.concurrent_requests
        conc = args.concurrency
        latencies = []
        errors = [0]
        lock = threading.Lock()

        def worker(start, count):
            local = Client(port)
            try:
                for j in range(count):
                    idx = start + j
                    ms = time.perf_counter()
                    if idx % 3 == 0:
                        st, _, _, _, _ = local.request("GET", "/api/v1/works?limit=200", headers=auth_headers)
                    elif idx % 3 == 1:
                        q = queries[idx % len(queries)].replace(" ", "%20")
                        st, _, _, _, _ = local.request("GET", f"/api/v1/works?q={q}&limit=50", headers=auth_headers)
                    else:
                        st, _, _, _, _ = local.request("GET", f"/api/v1/works/{work_ids[idx % len(work_ids)]}", headers=auth_headers)
                    el = time.perf_counter() - ms
                    with lock:
                        if 200 <= st < 300:
                            latencies.append(el)
                        else:
                            errors[0] += 1
            finally:
                local.close()

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=conc) as pool:
            futures = []
            base = total // conc
            rem = total % conc
            for w in range(conc):
                count = base + (1 if w < rem else 0)
                futures.append(pool.submit(worker, w * base, count))
            for f in futures:
                f.result()
        conc_wall = time.perf_counter() - t0

        sampler.stop()
        cpu_total = proc_cpu_seconds(proc.pid)
        total_wall = time.perf_counter() - t_launch
        peak_hwm = proc_hwm_mb(proc.pid)
        rss_samples = sampler.samples or [0.0]

        sizes = {
            "server_binary": file_size(server_bin),
            "web_bundle_total": dir_size_bytes(web_dir),
            "surface_wasm": file_size(web_dir / "surface.wasm"),
            "host_js": file_size(web_dir / "host.js"),
            "render_js": file_size(web_dir / "render.js"),
            "admin_css": file_size(web_dir / "admin.css"),
            "index_html": file_size(web_dir / "index.html"),
        }
        apk = ROOT / "packages" / "android" / "artifacts" / "redspine-android-debug.apk"
        if apk.exists():
            sizes["android_debug_apk"] = file_size(apk)

        try:
            commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
            dirty = bool(subprocess.check_output(
                ["git", "status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)docs/benchmarks"],
                cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip())
            if dirty:
                commit += "-dirty"
        except Exception:
            commit = "unknown"

        metrics = {
            "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "commit": commit,
            "label": args.label,
            "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
            "python": platform.python_version(),
            "server_bin": str(server_bin),
            "web_dir": str(web_dir),
            "works": args.works,
            "iterations": args.iterations,
            "concurrency": conc,
            "concurrent_requests": total,
            "sizes": sizes,
            "startup_ms": startup_ms,
            "idle_rss_mb": idle_rss,
            "after_seed_rss_mb": after_seed_rss,
            "peak_hwm_mb": round(peak_hwm, 2),
            "mean_rss_mb": round(statistics.fmean(rss_samples), 2),
            "max_sampled_rss_mb": round(max(rss_samples), 2),
            "rss_samples": len(rss_samples),
            "cpu_total_s": round(cpu_total, 3),
            "load_cpu_s": round(load_cpu_end - cpu_load_start, 3),
            "load_wall_s": round(wall_load_end - wall_load_start, 3),
            "load_cpu_percent": round(100.0 * (load_cpu_end - cpu_load_start) / max(1e-9, wall_load_end - wall_load_start), 2),
            "total_wall_s": round(total_wall, 3),
            "timings": timings,
            "throughput": {
                "requests": total,
                "concurrency": conc,
                "wall_s": round(conc_wall, 3),
                "requests_per_second": round(len(latencies) / conc_wall, 2) if conc_wall > 0 else 0.0,
                "errors": errors[0],
                "latency": summarize_ms(latencies),
            },
        }
        report = build_report(args, metrics)
        print(report)
        if args.json_out:
            out = Path(args.json_out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n")
        if args.markdown_out:
            out = Path(args.markdown_out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(report + "\n")
        return 0
    finally:
        if sampler is not None:
            sampler.stop()
        client.close()
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        try:
            server_log.close()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())