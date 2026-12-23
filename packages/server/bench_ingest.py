#!/usr/bin/env python3
"""Quick ingest benchmark: 100 unique generated EPUBs through create -> PUT -> complete/analyze -> approve."""
import argparse, hashlib, http.client, io, json, os, shutil, statistics, subprocess, tempfile, time, zipfile
import tempfile

def build_epub(i):
    title = f"Bench Book {i:03d}"
    uid = f"urn:uuid:00000000-0000-7000-8000-{i:012d}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        zi = zipfile.ZipInfo("mimetype"); zi.compress_type = zipfile.ZIP_STORED; z.writestr(zi, "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf", f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">{uid}</dc:identifier><dc:title>{title}</dc:title><dc:creator>Bench Author</dc:creator><dc:language>en</dc:language></metadata><manifest><item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="ch1"/></spine></package>')
        text = f"{title} chapter one. " + ("The quick brown fox jumps over the lazy dog. " * 30)
        z.writestr("OEBPS/ch1.xhtml", f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{title}</title></head><body><h1>{title}</h1><p>{text}</p></body></html>')
    return buf.getvalue()

class Client:
    def __init__(self, port):
        self.port = port; self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    def req(self, method, path, body=None, headers=None):
        for attempt in range(2):
            try:
                h = dict(headers or {})
                data = body
                if isinstance(body, (dict, list)):
                    data = json.dumps(body).encode(); h.setdefault("Content-Type", "application/json")
                self.conn.request(method, path, data, h)
                r = self.conn.getresponse(); raw = r.read(); hd = {k.lower(): v for k, v in r.getheaders()}
                if hd.get("connection", "").lower() == "close":
                    self.conn.close(); self.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
                return r.status, hd, raw
            except Exception:
                self.conn.close(); self.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
                if attempt == 1: raise

def stats_ms(vals):
    s = sorted(vals); n = len(s)
    p = lambda q: s[min(n - 1, max(0, int(round((n - 1) * q))))]
    return dict(n=n, min=s[0], p50=p(0.50), p95=p(0.95), p99=p(0.99), max=s[-1], mean=sum(s) / n)

def fmt(name, st):
    return f"{name:14s} n={st['n']:4d} min={st['min']:7.2f}ms p50={st['p50']:7.2f}ms p95={st['p95']:7.2f}ms p99={st['p99']:7.2f}ms max={st['max']:7.2f}ms mean={st['mean']:7.2f}ms"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--binary", default=os.path.join(tempfile.gettempdir(), "redspine-server")); ap.add_argument("--port", type=int, default=18095); ap.add_argument("--books", type=int, default=100)
    a = ap.parse_args(); n = a.books; tmp = tempfile.mkdtemp(prefix="redspine-bench-"); db = os.path.join(tmp, "bench.db")
    env = dict(os.environ, REDSPINE_DB=db, REDSPINE_WEB_DIR="/missing-web")
    log = open(db + ".log", "wb"); srv = subprocess.Popen([a.binary, "--port", str(a.port)], env=env, stdout=log, stderr=subprocess.STDOUT)
    lines = []
    try:
        c = Client(a.port)
        for _ in range(200):
            try:
                if c.req("GET", "/healthz")[0] == 200: break
            except Exception: time.sleep(0.1)
        c.req("POST", "/api/v1/setup", {"username": "bench", "password": "bench-password-123"})
        st, hd, raw = c.req("POST", "/api/v1/auth/web-login", {"username": "bench", "password": "bench-password-123"})
        js = json.loads(raw); cookie = hd["set-cookie"].split(";", 1)[0]; csrf = js["csrf_token"]
        web = {"Cookie": cookie, "X-CSRF-Token": csrf}
        st, _, raw = c.req("POST", "/api/v1/devices/pairing-codes", {}, headers=web); code = json.loads(raw)["code"]
        st, _, raw = c.req("POST", "/api/v1/auth/pair", {"code": code, "device": {"name": "Bench", "platform": "linux", "app_version": "0.2.0"}}); tok = json.loads(raw)["token"]
        auth = {"Authorization": f"Bearer {tok}"}
        # warmup
        for i in range(3):
            data = build_epub(9000 + i)
            st, _, raw = c.req("POST", "/api/v1/uploads", {"filename": f"warm{i}.epub", "byte_size": len(data)}, headers=auth); uid = json.loads(raw)["upload_id"]
            h = dict(auth); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(data)-1}/{len(data)}"
            c.req("PUT", f"/api/v1/uploads/{uid}", data, headers=h)
            st, _, raw = c.req("POST", f"/api/v1/uploads/{uid}/complete", b"", headers=auth); sid = json.loads(raw)["staged_import_id"]
            c.req("POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"}, headers=auth)
        lat = {"create": [], "upload": [], "complete": [], "approve": [], "total": []}
        sizes = []
        t_all = time.perf_counter()
        for i in range(n):
            data = build_epub(i); sizes.append(len(data)); t0 = time.perf_counter_ns()
            t = time.perf_counter_ns(); st, _, raw = c.req("POST", "/api/v1/uploads", {"filename": f"bench-{i:03d}.epub", "byte_size": len(data), "sha256": hashlib.sha256(data).hexdigest()}, headers=auth); t1 = time.perf_counter_ns()
            assert st == 201, (st, raw[:200]); up = json.loads(raw); uid = up["upload_id"]; lat["create"].append((t1 - t) / 1e6)
            h = dict(auth); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(data)-1}/{len(data)}"
            t = time.perf_counter_ns(); st, _, raw = c.req("PUT", f"/api/v1/uploads/{uid}", data, headers=h); t1 = time.perf_counter_ns(); assert st == 200, (st, raw[:200]); lat["upload"].append((t1 - t) / 1e6)
            t = time.perf_counter_ns(); st, _, raw = c.req("POST", f"/api/v1/uploads/{uid}/complete", b"", headers=auth); t1 = time.perf_counter_ns(); assert st == 201, (st, raw[:200]); comp = json.loads(raw); assert comp["state"] == "needs_review", comp; sid = comp["staged_import_id"]; lat["complete"].append((t1 - t) / 1e6)
            t = time.perf_counter_ns(); st, _, raw = c.req("POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"}, headers=auth); t1 = time.perf_counter_ns(); assert st == 200, (st, raw[:200]); lat["approve"].append((t1 - t) / 1e6)
            lat["total"].append((time.perf_counter_ns() - t0) / 1e6)
        wall = time.perf_counter() - t_all
        lines.append(f"ingest benchmark: {n} unique EPUBs (mean {sum(sizes)/len(sizes):.0f} B, max {max(sizes)} B), persistent connection, Bearer auth")
        for k in ("create", "upload", "complete", "approve", "total"):
            lines.append(fmt(k, stats_ms(lat[k])))
        lines.append(f"ingest wall={wall:.3f}s throughput={n/wall:.1f} books/s ({4*n/wall:.0f} API req/s)")
        # list/search/health
        def timed(fn, reps):
            out = []
            for _ in range(reps):
                t = time.perf_counter_ns(); r = fn(); out.append((time.perf_counter_ns() - t) / 1e6); assert r == 200, r
            return out
        list_lat = timed(lambda: c.req("GET", "/api/v1/works?limit=50", headers=auth)[0], 100)
        search_lat = timed(lambda: c.req("GET", "/api/v1/works?q=Bench%20Book%20050", headers=auth)[0], 100)
        status_lat = timed(lambda: c.req("GET", "/api/v1/sync/status", headers=auth)[0], 100)
        lines.append(fmt("list50", stats_ms(list_lat)))
        lines.append(fmt("search", stats_ms(search_lat)))
        lines.append(fmt("sync_status", stats_ms(status_lat)))
        t = time.perf_counter(); ok = 0
        for _ in range(2000):
            if c.req("GET", "/healthz")[0] == 200: ok += 1
        hw = time.perf_counter() - t
        lines.append(f"healthz keep-alive: n={ok} wall={hw:.3f}s throughput={ok/hw:.0f} req/s mean={hw/ok*1000:.3f}ms")
        # storage/RSS
        dbsize = os.path.getsize(db) + sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(tmp) for f in fs if f.endswith("-wal"))
        blobs = sum(len(fs) for _, _, fs in os.walk(os.path.join(tmp, "blobs", "sha256")))
        rss = "?"; mem = "?"
        try:
            for ln in open(f"/proc/{srv.pid}/status"):
                if ln.startswith("VmRSS:"): rss = ln.split()[1] + " kB"
                if ln.startswith("VmHWM:"): mem = ln.split()[1] + " kB"
        except Exception: pass
        lines.append(f"storage: db+wal={dbsize/1024/1024:.2f} MiB, blobs={blobs}, server VmRSS={rss}, VmHWM={mem}")
    finally:
        srv.terminate()
        try: srv.wait(timeout=5)
        except Exception: srv.kill()
        log.close(); shutil.rmtree(tmp, ignore_errors=True)
    report = "\n".join(lines)
    print(report)
    out = os.path.join(os.path.dirname(__file__), "evidence"); os.makedirs(out, exist_ok=True); open(os.path.join(out, "bench-ingest.txt"), "w").write(report + "\n")

if __name__ == "__main__": main()
