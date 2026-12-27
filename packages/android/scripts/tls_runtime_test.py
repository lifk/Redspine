#!/usr/bin/env python3
"""End-to-end verification for Android HTTPS/TLS egress + Keystore token storage.

Runs the real Blood server behind a local Python HTTPS reverse proxy with a generated
test CA, then drives Redspine Reader through:
  - HTTPS auto-pair (explicit CA file under app files), catalog, sync status
  - opening/reading an EPUB downloaded over HTTPS and syncing progress via HTTPS POST
  - relaunch: Keystore decrypts the token (no plaintext token anywhere)
  - untrusted-CA and hostname-mismatch servers are rejected before any request
  - Forget deletes config + Keystore key; old ciphertext becomes undecryptable
  - recovery pairing over HTTPS recreates a Keystore key and stores new ciphertext
Evidence lands in packages/android/evidence/tls/.
"""
import hashlib
import http.cookies
import json
import os
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
SDK = Path(os.environ.get("ANDROID_HOME", os.environ.get("ANDROID_SDK_ROOT", str(Path.home() / "Android" / "Sdk"))))
ADB = Path(os.environ.get("ADB", str(SDK / "platform-tools" / "adb")))
EMULATOR = SDK / "emulator" / "emulator"
JAVA_HOME = SDK / "jdk" / "21"
AVD = os.environ.get("AVD", "redspine35x")
SERVER_BIN = Path(os.environ.get("REDSPINE_SERVER", str(TMP_ROOT / "redspine-server")))
APK = ROOT / "artifacts" / "redspine-android-debug.apk"
MINI_EPUB = ROOT.parent.parent / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub"
PKG = "dev.luis.redspine.app"
ACT = PKG + "/.RedspineActivity"
FILES = "/data/user/0/dev.luis.redspine.app/files"
CONF = FILES + "/redspine.conf"
STATUS = FILES + "/status.txt"
CA_GOOD = FILES + "/test_ca.pem"
CA_BAD = FILES + "/rogue_ca.pem"
HTTP_PORT = int(os.environ.get("TLS_HTTP_PORT", "18095"))
HTTPS_GOOD_PORT = int(os.environ.get("TLS_HTTPS_PORT", "18443"))
HTTPS_ROGUE_PORT = int(os.environ.get("TLS_ROGUE_PORT", "18445"))
HTTPS_WRONGHOST_PORT = int(os.environ.get("TLS_WRONGHOST_PORT", "18446"))
RUN_DIR = Path(os.environ.get("TLS_RUNTIME_DIR", str(TMP_ROOT / "redspine-android-tls-rt")))
EVIDENCE = ROOT / "evidence" / "tls"
SHOTS = EVIDENCE / "shots"

NAV_Y = 2288
NAV_OPTIONS_X = 960
SHELL_NAV_LIBRARY_2 = 810
SHELL_BOOK_FIRST = (275, 1200)
SHELL_READ_BOOK = (500, 280)
TAP_NEXT = (794, 2305)

log_lines = []
checks = []


def log(msg=""):
    print(msg, flush=True)
    log_lines.append(msg)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "tls-runtime-test.txt").write_text("\n".join(log_lines) + "\n")


def check(name, cond, detail=""):
    checks.append((name, bool(cond), detail))
    mark = "PASS" if cond else "FAIL"
    log(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        raise AssertionError(f"{name}: {detail}")


def run(cmd, check_rc=True, input_bytes=None, timeout=120):
    p = subprocess.run(cmd, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    out = p.stdout.decode("utf-8", "replace")
    if check_rc and p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(map(str, cmd))}\n{out}")
    return out


def adb(*args, check_rc=True, input_bytes=None, timeout=120):
    return run([str(ADB), *map(str, args)], check_rc=check_rc, input_bytes=input_bytes, timeout=timeout)


def adb_shell(*args, check_rc=True, input_bytes=None, timeout=120):
    return adb("shell", *map(str, args), check_rc=check_rc, input_bytes=input_bytes, timeout=timeout)


def screenshot(name):
    time.sleep(0.8)
    data = subprocess.run([str(ADB), "exec-out", "screencap", "-p"], stdout=subprocess.PIPE, check=True).stdout
    path = SHOTS / name
    path.write_bytes(data)
    w = int.from_bytes(data[16:20], "big")
    h = int.from_bytes(data[20:24], "big")
    log(f"screenshot {path.relative_to(ROOT)} ({w}x{h}, {len(data)} bytes)")
    return w, h


def parse_kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.rstrip("\r")
    return out


def get_status():
    txt = adb_shell("run-as", PKG, "cat", STATUS, check_rc=False)
    if "state=" not in txt:
        return None, txt
    return parse_kv(txt), txt


def wait_status(pred, desc, timeout=25.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        st, txt = get_status()
        last = txt
        if st is not None and pred(st):
            return st, txt
        time.sleep(0.25)
    raise AssertionError(f"timed out waiting for {desc}; last status:\n{last}")


def swipe(x1, y1, x2, y2, wait=1.0):
    adb_shell("input", "motionevent", "DOWN", x1, y1)
    steps = 8
    for i in range(1, steps + 1):
        xi = x1 + (x2 - x1) * i // steps
        yi = y1 + (y2 - y1) * i // steps
        adb_shell("input", "motionevent", "MOVE", xi, yi)
        time.sleep(0.03)
    time.sleep(0.2)
    adb_shell("input", "motionevent", "UP", x2, y2)
    time.sleep(wait)


def shell_nav_library():
    st, _ = get_status()
    if st and st.get("shared_screen") == "catalog" and st.get("shared_works_loaded") == "1":
        return st
    x = 270 if st and st.get("shared_manage_mode") == "1" else SHELL_NAV_LIBRARY_2
    adb_shell("input", "tap", x, NAV_Y)
    st, _ = wait_status(lambda v: v.get("shared_screen") == "catalog" and v.get("shared_works_loaded") == "1",
                        "shared Library", timeout=12.0)
    return st


def shell_open_work_detail():
    st, _ = get_status()
    if not (st and st.get("shared_screen") == "work" and st.get("shared_work_detail_loaded") == "1"):
        shell_nav_library()
        adb_shell("input", "tap", *SHELL_BOOK_FIRST)
        st, _ = wait_status(lambda v: v.get("shared_screen") == "work" and v.get("shared_work_detail_loaded") == "1",
                            "shared work detail", timeout=12.0)
    return st


def open_reader_with_retries(pred, desc, timeout=12.0):
    shell_open_work_detail()
    last = None
    for _ in range(4):
        st, _ = get_status()
        if not (st and st.get("screen") == "reader"):
            adb_shell("input", "tap", *SHELL_READ_BOOK)
        try:
            return wait_status(pred, desc, timeout=timeout)
        except AssertionError as e:
            last = e
            time.sleep(0.4)
    raise last


def unpair_via_shared_shell():
    st, _ = get_status()
    if st and st.get("shared_manage_mode") != "1":
        adb_shell("input", "tap", 965, 145)
        wait_status(lambda v: v.get("shared_manage_mode") == "1", "manage mode for unpair", timeout=10.0)
    adb_shell("input", "tap", NAV_OPTIONS_X, NAV_Y)
    wait_status(lambda v: v.get("shared_screen") == "options" and v.get("shared_options_loaded") == "1",
                "Options before unpair", timeout=15.0)
    swipe(540, 1800, 540, 900)
    adb_shell("input", "tap", 540, 1541)
    return wait_status(lambda v: v.get("state") == "pairing" and v.get("screen") == "pairing",
                       "Unpair returns to native pairing", timeout=15.0)


def launch_app():
    adb("logcat", "-c", check_rc=False)
    out = adb_shell("am", "start", "-W", "-n", ACT, timeout=60)
    m = re.search(r"TotalTime:\s*(\d+)", out)
    time.sleep(1.0)
    return int(m.group(1)) if m else -1, out


def stop_app():
    adb_shell("am", "force-stop", PKG, check_rc=False)
    time.sleep(0.3)


def pid_of():
    out = adb_shell("pidof", PKG, check_rc=False).strip()
    return out.split()[0] if out else ""


def crash_log():
    return adb("logcat", "-d", "-b", "crash", check_rc=False)


def ensure_emulator():
    serials = []
    try:
        out = adb("devices")
        serials = [line.split("\t")[0] for line in out.splitlines()[1:] if "\tdevice" in line]
    except Exception:
        pass
    if not serials:
        log(f"starting headless emulator {AVD}…")
        env = os.environ.copy()
        env["ANDROID_HOME"] = str(SDK)
        env["ANDROID_SDK_ROOT"] = str(SDK)
        env["JAVA_HOME"] = str(JAVA_HOME)
        env["PATH"] = f"{JAVA_HOME}/bin:{SDK}/cmdline-tools/latest/bin:{SDK}/emulator:{SDK}/platform-tools:{env.get('PATH','')}"
        emu_log = open(str(TMP_ROOT / "redspine-emulator-tls.log"), "wb")
        subprocess.Popen(
            [str(EMULATOR), "-avd", AVD, "-no-window", "-no-audio", "-no-boot-anim",
             "-no-snapshot", "-gpu", "swiftshader_indirect", "-memory", "3072", "-cores", "4"],
            stdout=emu_log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        adb("wait-for-device", timeout=180)
    deadline = time.time() + 180
    while time.time() < deadline:
        if adb_shell("getprop", "sys.boot_completed", check_rc=False).strip() == "1":
            break
        time.sleep(1)
    else:
        raise RuntimeError("emulator did not finish booting")
    abi = adb_shell("getprop", "ro.product.cpu.abilist").strip()
    rel = adb_shell("getprop", "ro.build.version.release").strip()
    size = adb_shell("wm", "size").strip()
    log(f"emulator ready: Android {rel}; abilist={abi}; {size}")
    check("emulator can run arm64-v8a", "arm64-v8a" in abi, abi)
    check("emulator screen is 1080x2400", "1080x2400" in size, size)
    adb_shell("settings", "put", "system", "accelerometer_rotation", "0", check_rc=False)
    adb_shell("settings", "put", "system", "user_rotation", "0", check_rc=False)
    time.sleep(1.5)


def stop_emulator():
    try:
        out = adb("devices")
        for line in out.splitlines()[1:]:
            if "\tdevice" in line:
                serial = line.split("\t")[0]
                if serial.startswith("emulator-"):
                    log(f"stopping emulator {serial}…")
                    adb("-s", serial, "emu", "kill", check_rc=False, timeout=30)
    except Exception as e:
        log(f"emulator stop note: {e}")


def start_server():
    if RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    RUN_DIR.mkdir(parents=True)
    env = os.environ.copy()
    env["REDSPINE_DB"] = str(RUN_DIR / "redspine.db")
    env["REDSPINE_WEB_DIR"] = str(RUN_DIR / "no-web-assets")
    logf = open(RUN_DIR / "server.log", "wb")
    proc = subprocess.Popen([str(SERVER_BIN), "--port", str(HTTP_PORT)], stdout=logf, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{HTTP_PORT}/healthz", timeout=1) as r:
                if r.status == 200:
                    log(f"server ready on 127.0.0.1:{HTTP_PORT} (pid {proc.pid}, db {RUN_DIR / 'redspine.db'})")
                    return proc
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("server did not become healthy")


def make_certs(dirpath):
    paths = {k: dirpath / v for k, v in {
        "ca_key": "ca.key", "ca_pem": "ca.pem",
        "srv_key": "server.key", "srv_csr": "server.csr", "srv_pem": "server.pem",
        "rogue_key": "rogue.key", "rogue_csr": "rogue.csr", "rogue_pem": "server_rogue.pem",
        "wrong_key": "wrong.key", "wrong_csr": "wrong.csr", "wrong_pem": "server_wronghost.pem",
    }.items()}
    def o(*args):
        run(["openssl", *map(str, args)])
    o("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", paths["ca_key"], "-out", paths["ca_pem"],
      "-days", "2", "-subj", "/CN=Redspine Test CA")
    o("req", "-newkey", "rsa:2048", "-nodes", "-keyout", paths["srv_key"], "-out", paths["srv_csr"],
      "-subj", "/CN=127.0.0.1")
    san_good = dirpath / "san_good.ext"
    san_good.write_text("subjectAltName=IP:127.0.0.1,DNS:localhost\n")
    o("x509", "-req", "-in", paths["srv_csr"], "-CA", paths["ca_pem"], "-CAkey", paths["ca_key"],
      "-CAcreateserial", "-out", paths["srv_pem"], "-days", "2", "-extfile", san_good)
    # rogue CA + cert for 127.0.0.1 (untrusted chain)
    o("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", paths["rogue_key"], "-out",
      dirpath / "rogue_ca.pem", "-days", "2", "-subj", "/CN=Redspine Rogue CA")
    # separate key for rogue leaf
    rogue_leaf_key = dirpath / "rogue_leaf.key"
    o("req", "-newkey", "rsa:2048", "-nodes", "-keyout", rogue_leaf_key, "-out", paths["rogue_csr"],
      "-subj", "/CN=127.0.0.1")
    o("x509", "-req", "-in", paths["rogue_csr"], "-CA", dirpath / "rogue_ca.pem", "-CAkey", paths["rogue_key"],
      "-CAcreateserial", "-out", paths["rogue_pem"], "-days", "2", "-extfile", san_good)
    # valid test CA signed cert with wrong SAN (hostname mismatch)
    o("req", "-newkey", "rsa:2048", "-nodes", "-keyout", paths["wrong_key"], "-out", paths["wrong_csr"],
      "-subj", "/CN=wrong.example")
    san_wrong = dirpath / "san_wrong.ext"
    san_wrong.write_text("subjectAltName=IP:127.0.0.2,DNS:wrong.example\n")
    o("x509", "-req", "-in", paths["wrong_csr"], "-CA", paths["ca_pem"], "-CAkey", paths["ca_key"],
      "-CAcreateserial", "-out", paths["wrong_pem"], "-days", "2", "-extfile", san_wrong)
    return {
        "ca_pem": paths["ca_pem"], "rogue_ca_pem": dirpath / "rogue_ca.pem",
        "good": (paths["srv_pem"], paths["srv_key"]),
        "rogue": (paths["rogue_pem"], rogue_leaf_key),
        "wronghost": (paths["wrong_pem"], paths["wrong_key"]),
    }


class TlsProxy:
    """Minimal TLS-terminating HTTP/1.1 proxy in front of the real Blood server."""
    def __init__(self, listen_port, backend_port, cert_pem, key_pem):
        self.backend_port = backend_port
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        self.ctx.load_cert_chain(str(cert_pem), str(key_pem))
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", listen_port))
        self.sock.listen(32)
        self.running = True
        self.lock = threading.Lock()
        self.requests = []
        self.handshake_errors = []
        self.thread = threading.Thread(target=self._accept_loop, daemon=True)
        self.thread.start()

    def _accept_loop(self):
        while self.running:
            try:
                raw, _ = self.sock.accept()
            except OSError:
                break
            threading.Thread(target=self._handle, args=(raw,), daemon=True).start()

    def _handle(self, raw):
        tls = None
        upstream = None
        try:
            raw.settimeout(15)
            try:
                tls = self.ctx.wrap_socket(raw, server_side=True)
            except Exception as e:
                with self.lock:
                    self.handshake_errors.append(str(e))
                return
            version = tls.version() or ""
            cipher = (tls.cipher()[0] if tls.cipher() else "")
            req = b""
            while b"\r\n\r\n" not in req:
                chunk = tls.recv(65536)
                if not chunk:
                    return
                req += chunk
            hend = req.index(b"\r\n\r\n")
            head = req[:hend]
            body = req[hend + 4:]
            m = re.search(br"(?i)content-length:\s*(\d+)", head)
            need = int(m.group(1)) if m else 0
            while len(body) < need:
                chunk = tls.recv(65536)
                if not chunk:
                    break
                body += chunk
            body = body[:need]
            first = head.split(b"\r\n", 1)[0].decode("ascii", "replace")
            if b"connection:" not in head.lower():
                head += b"\r\nConnection: close"
            out_req = head + b"\r\n\r\n" + body
            upstream = socket.create_connection(("127.0.0.1", self.backend_port), timeout=15)
            upstream.settimeout(15)
            upstream.sendall(out_req)
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = upstream.recv(65536)
                if not chunk:
                    break
                resp += chunk
            rh = resp.find(b"\r\n\r\n")
            if rh >= 0:
                rhead0 = resp[:rh]
                rbody0 = resp[rh + 4:]
                mcl = re.search(br"(?i)content-length:\s*(\d+)", rhead0)
                if mcl:
                    need_r = int(mcl.group(1))
                    while len(rbody0) < need_r:
                        chunk = upstream.recv(65536)
                        if not chunk:
                            break
                        rbody0 += chunk
                    resp = rhead0 + b"\r\n\r\n" + rbody0[:need_r]
                elif b"transfer-encoding: chunked" in rhead0.lower():
                    while not rbody0.endswith(b"0\r\n\r\n"):
                        chunk = upstream.recv(65536)
                        if not chunk:
                            break
                        rbody0 += chunk
                    resp = rhead0 + b"\r\n\r\n" + rbody0
                else:
                    while True:
                        chunk = upstream.recv(65536)
                        if not chunk:
                            break
                        rbody0 += chunk
                    resp = rhead0 + b"\r\n\r\n" + rbody0
            rh = resp.find(b"\r\n\r\n")
            if rh >= 0:
                rhead = resp[:rh]
                rbody = resp[rh + 4:]
                if b"connection:" not in rhead.lower():
                    rhead += b"\r\nConnection: close"
                resp = rhead + b"\r\n\r\n" + rbody
            status = ""
            if resp.startswith(b"HTTP/"):
                line = resp.split(b"\r\n", 1)[0].decode("ascii", "replace")
                status = line
            with self.lock:
                self.requests.append({"request": first, "version": version, "cipher": cipher, "status": status})
            tls.sendall(resp)
            try:
                tls.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
        except Exception as e:
            with self.lock:
                self.handshake_errors.append(str(e))
        finally:
            for s in (tls, upstream, raw):
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass

    def stop(self):
        self.running = False
        try:
            self.sock.close()
        except Exception:
            pass


class Api:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"
        self.cookie = ""
        self.csrf = ""

    def req(self, method, path, body=None, bearer=None, raw=None, extra_headers=None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        h = {"Accept": "application/json"}
        if raw is not None:
            h["Content-Type"] = "application/octet-stream"
        elif body is not None:
            h["Content-Type"] = "application/json"
        if extra_headers:
            h.update(extra_headers)
        if self.cookie:
            h["Cookie"] = self.cookie
        if self.csrf:
            h["X-CSRF-Token"] = self.csrf
        if bearer:
            h["Authorization"] = "Bearer " + bearer
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(r, timeout=20) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def login(self, username, password):
        s, h, b = self.req("POST", "/api/v1/auth/web-login", {"username": username, "password": password})
        if s != 200:
            raise RuntimeError(f"login failed {s}: {b!r}")
        c = http.cookies.SimpleCookie()
        c.load(h.get("Set-Cookie"))
        self.cookie = "redspine_admin=" + c["redspine_admin"].value
        self.csrf = json.loads(b)["csrf_token"]

    def pairing_code(self):
        s, _, b = self.req("POST", "/api/v1/devices/pairing-codes", {})
        if s != 200:
            raise RuntimeError(f"pairing code failed {s}: {b!r}")
        return json.loads(b)["code"]

    def work_reading(self, work_id):
        s, _, b = self.req("GET", f"/api/v1/works/{work_id}/reading")
        if s != 200:
            raise RuntimeError(f"reading failed {s}: {b!r}")
        return json.loads(b)

    def upload_epub(self, path):
        data = Path(path).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        size = len(data)
        s, _, b = self.req("POST", "/api/v1/uploads", {"filename": Path(path).name, "byte_size": size, "sha256": sha})
        if s != 201:
            raise RuntimeError(f"upload create failed {s}: {b!r}")
        uid = json.loads(b)["upload_id"]
        s, _, b = self.req("PUT", f"/api/v1/uploads/{uid}", raw=data,
                           extra_headers={"Content-Range": f"bytes 0-{size - 1}/{size}"})
        if s != 200:
            raise RuntimeError(f"upload chunk failed {s}: {b!r}")
        s, _, b = self.req("POST", f"/api/v1/uploads/{uid}/complete", None)
        if s != 201:
            raise RuntimeError(f"upload complete failed {s}: {b!r}")
        sid = json.loads(b)["staged_import_id"]
        state = json.loads(b).get("state")
        for _ in range(100):
            if state != "awaiting_analysis":
                break
            time.sleep(0.1)
            s2, _, b2 = self.req("GET", f"/api/v1/imports/{sid}")
            if s2 == 200:
                state = json.loads(b2).get("state")
        s, _, b = self.req("PATCH", f"/api/v1/imports/{sid}", {"authors": ["Ursula K. Le Guin"]})
        if s != 200:
            raise RuntimeError(f"import patch failed {s}: {b!r}")
        s, _, b = self.req("POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"})
        if s != 200:
            raise RuntimeError(f"import approve failed {s}: {b!r}")
        appr = json.loads(b)
        log(f"uploaded mini.epub -> work {appr['work_id']} asset {appr['asset_id']}")
        return appr


def db_rows(db, sql):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = con.execute(sql).fetchall()
    con.close()
    return rows


def write_config(url, pair_code, device_name="Android Reader", ca_file=None, extra=""):
    text = f"server_url={url}\npair_code={pair_code}\ndevice_name={device_name}\ntoken=\ndevice_id=\nreader_continuous=0\n"
    if ca_file:
        text += f"ca_file={ca_file}\n"
    text += extra
    adb_shell(f"run-as {PKG} sh -c 'cat > {CONF}'", input_bytes=text.encode())


def read_config():
    txt = adb_shell("run-as", PKG, "cat", CONF, check_rc=False)
    return parse_kv(txt), txt


def config_exists():
    out = adb_shell("run-as", PKG, "ls", CONF, check_rc=False)
    return "No such file" not in out and "redspine.conf" in out


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    if SHOTS.exists():
        shutil.rmtree(SHOTS)
    SHOTS.mkdir(parents=True)
    (EVIDENCE / "tls-runtime-test.txt").write_text("")
    log(f"Redspine Reader Android TLS + Keystore runtime test — {time.strftime('%Y-%m-%d %H:%M:%S %z')}")
    log(f"APK: {APK.relative_to(ROOT)} ({APK.stat().st_size} bytes, sha256 {hashlib.sha256(APK.read_bytes()).hexdigest()})")
    check("APK exists", APK.exists(), str(APK.relative_to(ROOT)))
    check("server binary exists", SERVER_BIN.exists(), str(SERVER_BIN))
    check("mini.epub fixture exists", MINI_EPUB.exists(), str(MINI_EPUB.relative_to(ROOT.parent.parent)))

    server = None
    proxies = []
    cert_dir = Path(tempfile.mkdtemp(prefix="redspine-tls-rt-", dir=str(TMP_ROOT)))
    try:
        ensure_emulator()
        server = start_server()
        db_path = RUN_DIR / "redspine.db"
        api = Api(HTTP_PORT)
        s, _, b = api.req("POST", "/api/v1/setup", {"username": "owner", "password": "correct-horse-battery",
                                                     "server_name": "Android TLS Test Library", "library_name": "TLS Test"})
        check("server setup creates owner (201)", s == 201, f"status={s}")
        api.login("owner", "correct-horse-battery")
        appr = api.upload_epub(MINI_EPUB)
        work_id = appr["work_id"]

        certs = make_certs(cert_dir)
        proxies.append(TlsProxy(HTTPS_GOOD_PORT, HTTP_PORT, *certs["good"]))
        proxies.append(TlsProxy(HTTPS_ROGUE_PORT, HTTP_PORT, *certs["rogue"]))
        proxies.append(TlsProxy(HTTPS_WRONGHOST_PORT, HTTP_PORT, *certs["wronghost"]))
        log(f"HTTPS proxies ready: good={HTTPS_GOOD_PORT}, rogue CA={HTTPS_ROGUE_PORT}, wrong host={HTTPS_WRONGHOST_PORT}")

        out = adb("install", "-r", str(APK), timeout=180)
        check("adb install succeeds", "Success" in out, out.strip().splitlines()[-1])
        adb_shell("pm", "clear", PKG, check_rc=False)
        adb_shell("run-as", PKG, "mkdir", "-p", FILES)
        for port in (HTTPS_GOOD_PORT, HTTPS_ROGUE_PORT, HTTPS_WRONGHOST_PORT):
            adb("reverse", f"tcp:{port}", f"tcp:{port}")
        ca_pem = Path(certs["ca_pem"]).read_bytes()
        rogue_ca = Path(certs["rogue_ca_pem"]).read_bytes()
        adb_shell(f"run-as {PKG} sh -c 'cat > {CA_GOOD}'", input_bytes=ca_pem)
        adb_shell(f"run-as {PKG} sh -c 'cat > {CA_BAD}'", input_bytes=rogue_ca)
        check("test CA public certs copied to app files", len(ca_pem) > 0 and len(rogue_ca) > 0)

        code1 = api.pairing_code()
        write_config(f"https://127.0.0.1:{HTTPS_GOOD_PORT}", code1, ca_file=CA_GOOD)
        log("wrote config with https://127.0.0.1:18443 + ca_file; launching")
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "1",
            "HTTPS auto-pair shared shell")
        (EVIDENCE / "status-https-paired.txt").write_text(status_txt)
        log("--- files/status.txt after HTTPS pair ---\n" + status_txt.strip())
        check("HTTPS pair loads shared shell over TLS", st.get("server_url") == f"https://127.0.0.1:{HTTPS_GOOD_PORT}",
              st.get("server_url"))
        check("status reports configured ca_file", st.get("ca_file") == CA_GOOD, st.get("ca_file"))
        cfg, cfg_raw = read_config()
        enc1 = cfg.get("token_enc", "")
        device1 = cfg.get("device_id", "")
        check("token persisted as Keystore ciphertext (no plaintext token line)",
              enc1.startswith("v1:") and len(enc1) > 40 and cfg.get("token") is None and "sng_" not in cfg_raw
              and f"ca_file={CA_GOOD}" in cfg_raw, f"enc_len={len(enc1)} device={device1[:13]}…")
        check("status/config raw never contain plaintext token", enc1 not in status_txt and "sng_" not in status_txt)
        applog = adb("logcat", "-d", check_rc=False)
        check("logcat has no plaintext token or ciphertext", "sng_" not in applog and enc1 not in applog)
        rows = db_rows(db_path, "select id, token_hash from devices")
        check("server has one device row with 64-hex token hash only",
              len(rows) == 1 and rows[0][0] == device1 and len(rows[0][1]) == 64
              and all(c in "0123456789abcdef" for c in rows[0][1]) and rows[0][1] != enc1,
              f"rows={len(rows)} hash={rows[0][1][:12] if rows else ''}…")
        with proxies[0].lock:
            reqs = list(proxies[0].requests)
        versions = sorted(set(r["version"] for r in reqs))
        log(f"HTTPS good proxy requests: {[(r['request'], r['version'], r['cipher']) for r in reqs]}")
        check("app made multiple HTTPS requests through TLS proxy (pair/works/overview)",
              len(reqs) >= 3 and any(r["request"].startswith("POST /api/v1/auth/pair") for r in reqs)
              and any("/api/v1/works" in r["request"] for r in reqs)
              and any("/api/v1/reading/overview" in r["request"] for r in reqs),
              f"count={len(reqs)}")
        check("all verified TLS connections used TLS 1.2+",
              len(versions) > 0 and all(v in ("TLSv1.2", "TLSv1.3") for v in versions), str(versions))
        screenshot("01-https-catalog.png")

        # --- Read EPUB + sync progress over HTTPS ------------------------------
        st, status_txt = open_reader_with_retries(
            lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1"
            and x.get("loading") == "0" and x.get("reader_page_count") == "4",
            "EPUB reader opened over HTTPS", timeout=14.0)
        check("EPUB download/parse over HTTPS opens reader", True)
        with proxies[0].lock:
            reqs = list(proxies[0].requests)
        check("asset binary download and reading GET went over HTTPS",
              any(f"/api/v1/assets/{appr['asset_id']}/file" in r["request"] for r in reqs)
              and any(f"/api/v1/works/{work_id}/reading" in r["request"] for r in reqs),
              f"count={len(reqs)}")
        time.sleep(2.5)
        adb_shell("input", "tap", *TAP_NEXT)
        st, status_txt = wait_status(lambda x: x.get("reader_page") == "2" and x.get("loading") == "0",
                                     "page 2 after dwell over HTTPS")
        (EVIDENCE / "status-reader-page2.txt").write_text(status_txt)
        screenshot("02-https-reader-page2.png")

        def synced_reading():
            rd = api.work_reading(work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == appr["asset_id"]][0]
            if a["covered_units"] == 302 and a["ranges"] == [{"start": 0, "end": 302}]:
                return rd
            return None
        rd = None
        deadline = time.time() + 15.0
        while time.time() < deadline and rd is None:
            try:
                rd = synced_reading()
            except Exception:
                pass
            if rd is None:
                time.sleep(0.25)
        check("sync ops POST over HTTPS updated server reading evidence/position",
              rd is not None, "covered=302 ranges=[0,302]")
        with proxies[0].lock:
            reqs = list(proxies[0].requests)
        check("POST /api/v1/sync/ops traversed HTTPS with request body",
              any(r["request"].startswith("POST /api/v1/sync/ops") for r in reqs), f"count={len(reqs)}")

        # --- Relaunch: Keystore decrypts token, same device row ----------------
        cfg_before_relaunch_raw = cfg_raw
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "1",
            "relaunch with Keystore-decrypted token")
        (EVIDENCE / "status-relaunch-paired.txt").write_text(status_txt)
        cfg_after, cfg_after_raw = read_config()
        rows_after = db_rows(db_path, "select id, token_hash from devices")
        check("relaunch decrypts token from Android Keystore without re-pairing",
              st.get("device_id") == device1 and cfg_after.get("token_enc") == enc1
              and len(rows_after) == 1 and rows_after[0][0] == device1,
              f"device={st.get('device_id','')[:13]}… rows={len(rows_after)}")
        check("relaunch did not rewrite config with plaintext", "sng_" not in cfg_after_raw and cfg_after_raw == cfg_before_relaunch_raw)

        # --- Forget deletes config + Keystore key ------------------------------
        st, status_txt = unpair_via_shared_shell()
        (EVIDENCE / "status-after-forget.txt").write_text(status_txt)
        check("Forget removes config and Keystore-encrypted token", not config_exists() and st.get("state") == "pairing")
        screenshot("03-after-forget.png")

        # --- Negative: rogue CA rejected before any HTTP request ---------------
        code_rogue = api.pairing_code()
        unused_before = db_rows(db_path, "select count(*) from pairing_code where used_at is null")[0][0]
        write_config(f"https://127.0.0.1:{HTTPS_ROGUE_PORT}", code_rogue, ca_file=CA_GOOD)
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "error" and x.get("screen") == "pairing" and x.get("loading") == "0"
            and "http" in x.get("error", "").lower(),
            "untrusted CA HTTPS failure")
        (EVIDENCE / "status-rogue-ca-error.txt").write_text(status_txt)
        log("--- error with rogue CA server ---\n" + status_txt.strip())
        err_low = st.get("error", "").lower()
        check("untrusted CA is rejected by TLS verification",
              any(w in err_low for w in ("https request failed", "ssl", "tls", "certificate", "trust")),
              st.get("error"))
        rows_neg = db_rows(db_path, "select id from devices")
        unused_after = db_rows(db_path, "select count(*) from pairing_code where used_at is null")[0][0]
        check("rogue-CA server received no pairing/device creation",
              len(rows_neg) == 1 and unused_after == unused_before,
              f"devices={len(rows_neg)} unused_codes={unused_before}->{unused_after}")
        with proxies[1].lock:
            rogue_requests = list(proxies[1].requests)
            rogue_errors = list(proxies[1].handshake_errors)
        check("TLS handshake to rogue-CA server failed before HTTP", len(rogue_requests) == 0,
              f"requests={len(rogue_requests)} errors={rogue_errors[:1]}")
        screenshot("04-rogue-ca-error.png")

        # --- Negative: trusted CA but wrong hostname rejected ------------------
        code_wrong = api.pairing_code()
        unused_before2 = db_rows(db_path, "select count(*) from pairing_code where used_at is null")[0][0]
        write_config(f"https://127.0.0.1:{HTTPS_WRONGHOST_PORT}", code_wrong, ca_file=CA_GOOD)
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "error" and x.get("screen") == "pairing" and x.get("loading") == "0"
            and "http" in x.get("error", "").lower(),
            "wrong hostname HTTPS failure")
        (EVIDENCE / "status-wronghost-error.txt").write_text(status_txt)
        log("--- error with wrong-hostname cert ---\n" + status_txt.strip())
        err_low = st.get("error", "").lower()
        check("hostname verification rejects certificate for a different host",
              any(w in err_low for w in ("https request failed", "ssl", "tls", "hostname", "certificate")),
              st.get("error"))
        rows_neg2 = db_rows(db_path, "select id from devices")
        unused_after2 = db_rows(db_path, "select count(*) from pairing_code where used_at is null")[0][0]
        check("wrong-hostname server received no pairing/device creation",
              len(rows_neg2) == 1 and unused_after2 == unused_before2,
              f"devices={len(rows_neg2)} unused_codes={unused_before2}->{unused_after2}")
        with proxies[2].lock:
            wrong_requests = list(proxies[2].requests)
        check("hostname-mismatch server received no HTTP request", len(wrong_requests) == 0,
              f"requests={len(wrong_requests)}")
        screenshot("05-wronghost-error.png")

        # --- Recovery over HTTPS generates a fresh Keystore key ----------------
        code2 = api.pairing_code()
        write_config(f"https://127.0.0.1:{HTTPS_GOOD_PORT}", code2, ca_file=CA_GOOD)
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "1",
            "recovery HTTPS pairing with fresh Keystore key")
        (EVIDENCE / "status-recovery-paired.txt").write_text(status_txt)
        cfg2, cfg2_raw = read_config()
        enc2 = cfg2.get("token_enc", "")
        device2 = cfg2.get("device_id", "")
        check("recovery pairing creates new encrypted token (new key after delete)",
              enc2.startswith("v1:") and enc2 != enc1 and device2 != device1 and "sng_" not in cfg2_raw,
              f"enc_len={len(enc2)} device={device2[:13]}…")
        rows2 = db_rows(db_path, "select id, token_hash from devices order by created_at")
        check("server now has two device rows (original + recovery), hashes only",
              len(rows2) == 2 and rows2[1][0] == device2 and all(len(r[1]) == 64 for r in rows2),
              f"rows={len(rows2)}")
        screenshot("06-https-recovered.png")

        # --- Old ciphertext cannot be decrypted after Keystore key deletion ----
        old_conf = f"server_url=https://127.0.0.1:{HTTPS_GOOD_PORT}\npair_code=\ndevice_name=Android Reader\ntoken_enc={enc1}\ndevice_id={device1}\nca_file={CA_GOOD}\n"
        adb_shell(f"run-as {PKG} sh -c 'cat > {CONF}'", input_bytes=old_conf.encode())
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("screen") == "pairing" and x.get("state") == "pairing" and x.get("loading") == "0",
            "old ciphertext fails after Keystore key deletion")
        (EVIDENCE / "status-old-ciphertext-rejected.txt").write_text(status_txt)
        check("old Keystore ciphertext is undecryptable after Forget/key deletion",
              st.get("state") == "pairing" and st.get("screen") == "pairing", f"state={st.get('state')}")
        # Restore the valid encrypted config and confirm relaunch works again.
        adb_shell(f"run-as {PKG} sh -c 'cat > {CONF}'", input_bytes=cfg2_raw.encode())
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "1",
            "restored current ciphertext decrypts")
        check("current ciphertext still decrypts after restoring config", st.get("device_id") == device2)

        # --- Crash/log/hygiene checks ------------------------------------------
        crash = crash_log()
        (EVIDENCE / "crash.log").write_text(crash)
        check("logcat crash buffer empty", crash.strip() == "", crash.strip()[:200])
        pid = pid_of()
        adb_out = adb("logcat", "-d", "--pid=" + pid, check_rc=False) if pid else ""
        (EVIDENCE / "app-logcat.txt").write_text(adb_out)
        check("app logcat has no FATAL/AndroidRuntime crash",
              "FATAL EXCEPTION" not in adb_out and "AndroidRuntime" not in adb_out)
        for secret in (enc1, enc2, "sng_"):
            check("no token/ciphertext in app logcat (" + secret[:12] + ")", secret not in adb_out)
        check("no token/ciphertext in status.txt", enc1 not in status_txt and enc2 not in status_txt and "sng_" not in status_txt)
        server_log = (RUN_DIR / "server.log").read_text(errors="replace")
        (EVIDENCE / "server.log").write_text(server_log)
        check("server log contains no token/ciphertext/password",
              all(x not in server_log for x in (enc1, enc2, "sng_")) and "correct-horse-battery" not in server_log)
        check("app process alive at end", pid != "")

        passed = sum(1 for _, ok, _ in checks if ok)
        log("")
        log(f"SUMMARY: {passed}/{len(checks)} checks passed, {len(checks) - passed} failed")
        log("Evidence: evidence/tls/tls-runtime-test.txt, evidence/tls/shots/*.png, evidence/tls/*.txt")
        return 0
    except Exception as e:
        log(f"ERROR: {e}")
        try:
            crash = crash_log()
            (EVIDENCE / "crash.log").write_text(crash)
            pid = pid_of()
            if pid:
                (EVIDENCE / "app-logcat.txt").write_text(adb("logcat", "-d", "--pid=" + pid, check_rc=False))
        except Exception:
            pass
        log(f"SUMMARY: FAILED ({len(checks)} checks attempted)")
        return 1
    finally:
        for p in proxies:
            try:
                p.stop()
            except Exception:
                pass
        if server is not None:
            try:
                server.terminate()
                server.wait(timeout=5)
            except Exception:
                try:
                    server.kill()
                except Exception:
                    pass
        stop_emulator()
        try:
            shutil.rmtree(cert_dir)
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
