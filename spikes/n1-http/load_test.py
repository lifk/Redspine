#!/usr/bin/env python3
"""Load test for the Sanguine N1 loopback server (stdlib only, keep-alive per worker)."""
import concurrent.futures, http.client, json, statistics, sys, threading, time

HOST, PORT = "127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 18080
N_SEQ = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
N_CONC = int(sys.argv[3]) if len(sys.argv) > 3 else 1000
WORKERS = int(sys.argv[4]) if len(sys.argv) > 4 else 32

def request(conn, method, path, headers=None, body=None):
    h = dict(headers or {})
    data = None
    if body is not None:
        data = body.encode()
        h.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=data, headers=h)
    r = conn.getresponse()
    raw = r.read()
    return r.status, r.getheaders(), raw

def fresh():
    return http.client.HTTPConnection(HOST, PORT, timeout=15)

def login():
    c = fresh()
    t0 = time.perf_counter()
    st, hdrs, raw = request(c, "POST", "/api/v1/auth/login", body=json.dumps({"username": "luis", "password": "correct-horse-battery-staple"}))
    dt = time.perf_counter() - t0
    c.close()
    assert st == 200, (st, raw)
    body = json.loads(raw)
    sc = [v for k, v in hdrs if k.lower() == "set-cookie"][0]
    cookie = sc.split(";", 1)[0]
    return cookie, body["csrf_token"], dt

cookie, csrf, first_login_s = login()
AUTH = {"Cookie": cookie}
POST_H = {"Cookie": cookie, "X-CSRF-Token": csrf}

def pct(xs, p):
    xs = sorted(xs)
    if not xs: return 0.0
    i = min(len(xs) - 1, int(round((p / 100.0) * (len(xs) - 1))))
    return xs[i]

def summarize(name, lat_ms, errors, wall_s, count):
    print(f"{name}: n={count} errors={errors} wall={wall_s:.3f}s throughput={count/wall_s:.1f} req/s "
          f"mean={statistics.mean(lat_ms):.3f}ms p50={pct(lat_ms,50):.3f}ms p95={pct(lat_ms,95):.3f}ms "
          f"p99={pct(lat_ms,99):.3f}ms max={max(lat_ms):.3f}ms")

# KDF latency sample (10 successful logins)
login_ms = []
for _ in range(10):
    _, _, dt = login()
    login_ms.append(dt * 1000.0)
print(f"login (Argon2id 4096 KiB t=2 p=1 + SHA-256/Hex + session): n=10 mean={statistics.mean(login_ms):.2f}ms "
      f"p50={pct(login_ms,50):.2f}ms max={max(login_ms):.2f}ms first={first_login_s*1000:.2f}ms")

# Sequential, one keep-alive connection, mixed read + auth-gated + writes
conn = fresh()
lat = []
errors = 0
t0 = time.perf_counter()
created = 0
for i in range(N_SEQ):
    op = i % 4
    try:
        s = time.perf_counter()
        if op == 0:
            st, _, _ = request(conn, "GET", "/healthz")
            ok = st == 200
        elif op == 1:
            st, _, _ = request(conn, "GET", "/api/v1/auth/me", AUTH)
            ok = st == 200
        elif op == 2:
            st, _, _ = request(conn, "GET", "/api/v1/works", AUTH)
            ok = st == 200
        else:
            st, _, _ = request(conn, "POST", "/api/v1/works", POST_H, json.dumps({"title": f"Load {i}", "authors": ["Load Tester"]}))
            ok = st == 201
            created += 1
        lat.append((time.perf_counter() - s) * 1000.0)
        if not ok: errors += 1
    except Exception:
        errors += 1
        try: conn.close()
        except Exception: pass
        conn = fresh()
wall = time.perf_counter() - t0
conn.close()
print(f"created_works={created}")
summarize("sequential keep-alive", lat, errors, wall, N_SEQ)

# Concurrent, keep-alive per worker
local = threading.local()
def get_conn():
    c = getattr(local, "conn", None)
    if c is None:
        c = fresh()
        local.conn = c
    return c

def task(i):
    op = i % 4
    s = time.perf_counter()
    try:
        c = get_conn()
        try:
            if op == 0:
                st, _, _ = request(c, "GET", "/healthz")
                ok = st == 200
            elif op == 1:
                st, _, _ = request(c, "GET", "/api/v1/auth/me", AUTH)
                ok = st == 200
            elif op == 2:
                st, _, _ = request(c, "GET", "/api/v1/works", AUTH)
                ok = st == 200
            else:
                st, _, _ = request(c, "POST", "/api/v1/works", POST_H, json.dumps({"title": f"Conc {i}", "authors": ["Load Tester"]}))
                ok = st == 201
        except Exception:
            try: c.close()
            except Exception: pass
            local.conn = fresh()
            c = local.conn
            if op == 3:
                st, _, _ = request(c, "POST", "/api/v1/works", POST_H, json.dumps({"title": f"Conc {i}", "authors": ["Load Tester"]}))
                ok = st == 201
            else:
                path = ["/healthz", "/api/v1/auth/me", "/api/v1/works"][op]
                st, _, _ = request(c, "GET", path, AUTH if op else None)
                ok = st == 200
    except Exception:
        return ((time.perf_counter() - s) * 1000.0, False)
    return ((time.perf_counter() - s) * 1000.0, ok)

t0 = time.perf_counter()
lat_c = []
errors_c = 0
with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
    for ms, ok in ex.map(task, range(N_CONC)):
        lat_c.append(ms)
        if not ok: errors_c += 1
wall_c = time.perf_counter() - t0
summarize(f"concurrent x{WORKERS}", lat_c, errors_c, wall_c, N_CONC)

# Close worker connections
try:
    for t in threading.enumerate():
        pass
except Exception:
    pass
