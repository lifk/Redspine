#!/usr/bin/env python3
"""Live TLS egress verification for packages/egress.

Starts local mock HTTPS/HTTP servers with generated test-only fixtures (regenerated with
scripts/gen_fixtures.sh if absent; private keys are never committed), runs the compiled Blood
egress CLI against them and (unless TLS_LOCAL_ONLY=1) public endpoints,
and asserts certificate/hostname/expiry/limit/timeout/no-plaintext behaviour.
"""
import os
import socket
import subprocess
import tempfile
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
FIX = PKG / "fixtures" / "tls"
TMP = os.environ.get("TMPDIR", tempfile.gettempdir())
BIN = os.environ.get("EGRESS_BIN", os.path.join(TMP, "redspine-egress"))
LOCAL_ONLY = os.environ.get("TLS_LOCAL_ONLY") == "1"
PY = sys.executable

passed = 0
failed = 0
skipped = 0
lines = []


def out(line):
    print(line, flush=True)
    lines.append(line)


def start_server(cert=None, key=None, http=False):
    args = [PY, str(HERE / "mock_tls_server.py")]
    if http:
        args.append("--http")
    else:
        args += ["--cert", str(cert), "--key", str(key)]
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    line = p.stdout.readline().strip()
    if not line.startswith("LISTENING "):
        err = p.stderr.read()
        raise RuntimeError(f"mock server failed: {line} {err}")
    return p, int(line.split()[1])


def run_cli(args):
    cp = subprocess.run([BIN] + args, capture_output=True, text=True, timeout=30)
    kv = {}
    headers = {}
    body = ""
    for line in cp.stdout.splitlines():
        if line.startswith("header:") and "=" in line:
            k, v = line[len("header:"):].split("=", 1)
            headers[k] = v
        elif "=" in line:
            k, v = line.split("=", 1)
            if k in ("body", "read"):
                body = v
            else:
                kv[k] = v
    return cp.returncode, kv, headers, body, cp.stdout.strip()


def expect(name, args, code=0, checks=None, retries=0):
    global passed, failed
    for attempt in range(retries + 1):
        try:
            rc, kv, headers, body, raw = run_cli(args)
        except Exception as e:
            rc, kv, headers, body, raw = -999, {}, {}, "", f"exception {e}"
        ok = rc == code
        if ok and checks:
            ok = checks(rc, kv, headers, body, raw)
        if ok:
            passed += 1
            if rc == 0:
                out(f"PASS {name}: status={kv.get('status')} body_len={kv.get('body_len')} peer={kv.get('peer')}")
            else:
                out(f"PASS {name}: {raw.splitlines()[0] if raw else 'error'}")
            return (rc, kv, headers, body, raw)
        if attempt == retries:
            failed += 1
            out(f"FAIL {name}: rc={rc} out={raw[:400]!r}")
    return (rc, kv, headers, body, raw)


def status_is(want):
    return lambda rc, kv, h, b, raw: kv.get("status") == str(want)


def err_is(kind):
    return lambda rc, kv, h, b, raw: raw.startswith("error=EgressError." + kind)



def expect_public_failure(name, args, kind):
    """Public badssl outcomes: PASS on the expected verification error; SKIP when the third-party
    endpoint resets/times out at the transport layer (local mock cert tests remain gating); FAIL
    only on an unexpected result such as a 200 or a different TLS error class."""
    global passed, failed, skipped
    network_markers = ("TLS handshake failed", "timed out", "resolve ", "connect ")
    last = ""
    rc = -999
    for _ in range(2):
        try:
            rc, kv, headers, body, raw = run_cli(args)
        except Exception as e:
            rc, raw = -999, f"exception {e}"
        last = raw
        if rc == 2 and raw.startswith("error=EgressError." + kind):
            passed += 1
            out(f"PASS {name}: {raw.splitlines()[0]}")
            return
        if rc == 2 and any(m in raw for m in network_markers):
            continue
        break
    if rc == 2 and any(m in last for m in network_markers):
        skipped += 1
        out(f"SKIP {name}: third-party endpoint transport failure ({last.splitlines()[0]}); local mock cert tests cover this")
    else:
        failed += 1
        out(f"FAIL {name}: rc={rc} out={last[:400]!r}")



def expect_public_success(name, args):
    """Public success endpoints: PASS on 200; SKIP on third-party rate limits (403/429) or
    transport resets; FAIL on unexpected status or empty body. Local mock checks stay gating."""
    global passed, failed, skipped
    try:
        rc, kv, headers, body, raw = run_cli(args)
    except Exception as e:
        rc, kv, raw = -999, {}, f"exception {e}"
    status = kv.get("status")
    if rc == 0 and status == "200" and int(kv.get("body_len", "0")) > 0:
        passed += 1
        out(f"PASS {name}: status=200 body_len={kv.get('body_len')} peer={kv.get('peer')}")
    elif rc == 0 and status in ("403", "429"):
        skipped += 1
        out(f"SKIP {name}: third-party rate limit/refusal (HTTP {status}); TLS handshake+HTTP verified")
    elif rc == 2 and any(m in raw for m in ("TLS handshake failed", "timed out", "resolve ", "connect ")):
        skipped += 1
        out(f"SKIP {name}: third-party transport failure ({raw.splitlines()[0]}); local mock tests cover TLS")
    else:
        failed += 1
        out(f"FAIL {name}: rc={rc} out={raw[:400]!r}")


def cleanup(procs):
    for p in procs:
        try:
            p.terminate()
            p.wait(timeout=2)
        except Exception:
            p.kill()


if not (FIX / "ca.crt").exists():
    subprocess.run(["bash", str(HERE / "gen_fixtures.sh")], check=True, stdout=subprocess.DEVNULL)

procs = []
try:
    valid, p_valid = start_server(FIX / "server.crt", FIX / "server.key")
    procs.append(valid)
    expired, p_expired = start_server(FIX / "expired.crt", FIX / "expired.key")
    procs.append(expired)
    selfs, p_selfs = start_server(FIX / "selfsigned.crt", FIX / "selfsigned.key")
    procs.append(selfs)
    wrong, p_wrong = start_server(FIX / "wronghost.crt", FIX / "wronghost.key")
    procs.append(wrong)
    plain, p_plain = start_server(http=True)
    procs.append(plain)
    ca = str(FIX / "ca.crt")

    out("== local mock HTTPS with test CA ==")
    expect("valid-ca-127.0.0.1", ["https", "GET", "127.0.0.1", str(p_valid), "/ok", ca, "5000", "1048576"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "200" and b == '{"ok":true,"service":"redspine"}' and "TLSv1." in kv.get("peer", ""))
    expect("valid-ca-localhost-sni", ["https", "GET", "localhost", str(p_valid), "/ok", ca, "5000", "1048576"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "200" and b == '{"ok":true,"service":"redspine"}')
    expect("post-json-echo", ["https", "POST", "localhost", str(p_valid), "/echo", ca, "5000", "1048576", '{"x":1}'],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "200" and "POST" in b and "len\\\\\": 7" in b.replace('"', '\\"').replace('\\\\', '\\') or (kv.get("status") == "200" and 'len": 7' in b))
    expect("chunked-response", ["https", "GET", "localhost", str(p_valid), "/chunked", ca, "5000", "1048576"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "200" and b == "hello chunked world")
    expect("close-delimited", ["https", "GET", "localhost", str(p_valid), "/close", ca, "5000", "1048576"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "200" and b == "close-delimited body")
    expect("not-found-404", ["https", "GET", "localhost", str(p_valid), "/notfound", ca, "5000", "1048576"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "404" and b == '{"code":"not_found"}')
    expect("redirect-302-not-followed", ["https", "GET", "localhost", str(p_valid), "/redirect", ca, "5000", "1048576"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "302" and h.get("location") == "/ok")
    expect("no-content-204", ["https", "GET", "localhost", str(p_valid), "/empty", ca, "5000", "1048576"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "204" and kv.get("body_len") == "0")
    expect("head-no-body", ["https", "HEAD", "localhost", str(p_valid), "/ok", ca, "5000", "1048576"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "200" and kv.get("body_len") == "0")
    expect("large-2mib", ["https", "GET", "localhost", str(p_valid), "/large", ca, "5000", "8388608"],
           checks=lambda rc, kv, h, b, raw: kv.get("status") == "200" and kv.get("body_len") == str(2 * 1024 * 1024) and b == "<large>")
    expect("large-over-limit", ["https", "GET", "localhost", str(p_valid), "/large", ca, "5000", "1048576"], code=2,
           checks=err_is("ResponseTooLarge"))
    expect("slow-timeout", ["https", "GET", "localhost", str(p_valid), "/slow", ca, "800", "1048576"], code=2,
           checks=lambda rc, kv, h, b, raw: err_is("Timeout")(rc, kv, h, b, raw) or err_is("Io")(rc, kv, h, b, raw))
    expect("raw-tls-stream", ["stream", "localhost", str(p_valid), ca, "5000", "GET /ok HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"],
           checks=lambda rc, kv, h, b, raw: "HTTP/1.1 200 OK" in b and "redspine" in b)

    out("== certificate and hostname verification failures ==")
    expect("untrusted-local-ca-with-system-roots", ["https", "GET", "localhost", str(p_valid), "/ok", "-", "5000", "1048576"], code=2,
           checks=err_is("Certificate"))
    expect("expired-cert", ["https", "GET", "localhost", str(p_expired), "/ok", ca, "5000", "1048576"], code=2,
           checks=err_is("Certificate"))
    expect("self-signed-cert", ["https", "GET", "localhost", str(p_selfs), "/ok", ca, "5000", "1048576"], code=2,
           checks=err_is("Certificate"))
    expect("hostname-mismatch", ["https", "GET", "localhost", str(p_wrong), "/ok", ca, "5000", "1048576"], code=2,
           checks=err_is("Hostname"))
    expect("https-to-plaintext-port-no-fallback", ["https", "GET", "localhost", str(p_plain), "/ok", ca, "3000", "1048576"], code=2,
           checks=lambda rc, kv, h, b, raw: raw.startswith("error=EgressError.") and kv.get("status") is None)
    expect("invalid-host-scheme", ["https", "GET", "https://example.com", "443", "/", "-", "5000", "1048576"], code=2,
           checks=err_is("InvalidRequest"))
    expect("connection-refused", ["https", "GET", "127.0.0.1", "1", "/", ca, "2000", "1048576"], code=2,
           checks=err_is("Connect"))
    expect("dns-failure", ["https", "GET", "nonexistent.invalid", "443", "/", "-", "3000", "1048576"], code=2,
           checks=err_is("Resolve"))

    if not LOCAL_ONLY:
        out("== public HTTPS with system trust store ==")
        expect_public_success("public-example-com", ["https", "GET", "example.com", "443", "/", "-", "10000", "1048576"])
        expect_public_success("public-github-api", ["https", "GET", "api.github.com", "443", "/zen", "-", "10000", "1048576"])
        # badssl.com occasionally resets a handshake under request bursts; treat transport resets as
        # SKIP (deterministic local mock checks above still gate this run) and fail only on wrong results.
        expect_public_failure("public-wrong-host", ["https", "GET", "wrong.host.badssl.com", "443", "/", "-", "10000", "1048576"], "Hostname")
        expect_public_failure("public-expired", ["https", "GET", "expired.badssl.com", "443", "/", "-", "10000", "1048576"], "Certificate")
        expect_public_failure("public-self-signed", ["https", "GET", "self-signed.badssl.com", "443", "/", "-", "10000", "1048576"], "Certificate")
finally:
    cleanup(procs)

out(f"TLS_LIVE_TESTS passed={passed} failed={failed} skipped={skipped}")
log_path = PKG / "evidence"
log_path.mkdir(exist_ok=True)
(log_path / "tls-live.log").write_text("\n".join(lines) + "\n")
sys.exit(0 if failed == 0 else 1)