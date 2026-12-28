#!/usr/bin/env python3
"""Loopback stub of the Redspine server API + static /admin host for browser smoke tests.
Implements the contract endpoints used by packages/web (setup, web-login, me, logout,
works list/create) with an in-memory catalog and HttpOnly session cookie + CSRF header checks.
Usage: python3 scripts/stub_server.py [PORT]
"""
import json
import os
import secrets
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".wasm": "application/wasm",
    ".wgsl": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; "
       "connect-src 'self'; img-src 'self' data:; font-src 'self'; object-src 'none'; "
       "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


def iso_expiry(seconds=43200):
    return datetime.fromtimestamp(time.time() + seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.initialized = False
        self.owner = None
        self.sessions = {}  # token -> {user, csrf, expires_at}
        self.works = []
        self.next_work = 1
        self.requests = []
        self.set_cookies = []
        self.seed()

    def seed(self):
        self.works = [
            {"id": str(uuid.uuid4()), "title": "The Left Hand of Darkness",
             "authors": ["Ursula K. Le Guin"], "revision": 1},
            {"id": str(uuid.uuid4()), "title": "Piranesi",
             "authors": ["Susanna Clarke"], "revision": 1},
        ]
        self.next_work = 3

    def record(self, method, path, headers, status):
        self.requests.append({
            "method": method,
            "path": path,
            "csrf": headers.get("X-CSRF-Token", ""),
            "cookie": headers.get("Cookie", ""),
            "content_type": headers.get("Content-Type", ""),
            "status": status,
        })


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "RedspineStub/0.2"

    def log_message(self, fmt, *args):
        pass

    @property
    def state(self):
        return self.server.state

    def _send(self, status, body=b"", content_type=None, extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _problem(self, status, code, detail, title=None, fields=None):
        obj = {
            "type": f"https://redspine.dev/problems/{code.replace('_', '-')}",
            "title": title or code.replace("_", " ").title(),
            "status": status,
            "code": code,
            "detail": detail,
        }
        if fields:
            obj["fields"] = fields
        body = json.dumps(obj)
        self.state.record(self.command, self.path, self.headers, status)
        self._send(status, body, "application/problem+json; charset=utf-8",
                   [("X-Redspine-Api", "v1")])

    def _json(self, status, obj, extra=None):
        body = json.dumps(obj)
        self.state.record(self.command, self.path, self.headers, status)
        self._send(status, body, "application/json; charset=utf-8",
                   [("X-Redspine-Api", "v1")] + list(extra or []))

    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            n = 0
        raw = self.rfile.read(n) if n > 0 else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return None

    def _session(self):
        cookie = self.headers.get("Cookie", "")
        token = None
        for part in cookie.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "redspine_admin":
                token = v
                break
        if not token:
            return None, None
        sess = self.state.sessions.get(token)
        return token, sess

    # ---- routes ----
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/healthz":
            self._json(200, {"status": "ok", "service": "redspine", "version": "0.2.0"})
            return
        if path == "/api/v1/setup/status":
            with self.state.lock:
                init = self.state.initialized
            self._json(200, {"initialized": init})
            return
        if path == "/api/v1/auth/me":
            _, sess = self._session()
            if not sess:
                self._problem(401, "unauthenticated", "Authentication required", fields=None)
                return
            self._json(200, {"user": sess["user"], "auth": "web_session", "expires_at": sess["expires_at"]})
            return
        if path == "/api/v1/reading/overview":
            _, sess = self._session()
            if not sess:
                self._problem(401, "unauthenticated", "Authentication required")
                return
            with self.state.lock:
                entries = []
                for w in self.state.works:
                    entries.append({
                        "work_id": w["id"], "title": w["title"], "authors": list(w["authors"]),
                        "asset_id": "", "format": "", "coord_total": 0, "coord_version": "",
                        "status": "unread", "rating": 0, "covered_units": 0, "annotation_count": 0,
                        "resume_device_id": None, "resume_page": None, "resume_global_offset": None,
                        "resume_progression_milli": None, "resume_seq": 0,
                    })
            self._json(200, {
                "counts": {"unread": len(entries), "reading": 0, "finished": 0, "with_progress": 0},
                "entries": entries,
            })
            return
        if path.startswith("/api/v1/works/") and path.endswith("/reading"):
            _, sess = self._session()
            if not sess:
                self._problem(401, "unauthenticated", "Authentication required")
                return
            wid = path[len("/api/v1/works/"):-len("/reading")]
            with self.state.lock:
                w = next((item for item in self.state.works if item["id"] == wid), None)
            if w is None:
                self._problem(404, "not_found", "Work not found")
                return
            self._json(200, {
                "work_id": w["id"],
                "assets": [],
                "reading_states": [{
                    "asset_id": "",
                    "status": "reading",
                    "rating": 5,
                    "notes": "A haunting labyrinth of statues and tides.",
                }],
                "annotations": [],
            })
            return
        if path.startswith("/api/v1/works/") and "/" not in path[len("/api/v1/works/"):]:
            _, sess = self._session()
            if not sess:
                self._problem(401, "unauthenticated", "Authentication required")
                return
            wid = path[len("/api/v1/works/"):]
            with self.state.lock:
                w = next((item for item in self.state.works if item["id"] == wid), None)
            if w is None:
                self._problem(404, "not_found", "Work not found")
                return
            is_piranesi = "piranesi" in (w.get("title") or "").lower()
            default_sub = "A novel of infinite halls" if is_piranesi else ""
            default_desc = (
                "Inside the House, tides climb staircases and statues guard forgotten chambers."
                if is_piranesi
                else "An envoy is sent to the icy world of Gethen to invite its nations into an interstellar coalition."
                if "left hand" in (w.get("title") or "").lower()
                else ""
            )
            self._json(200, {
                "id": w["id"],
                "title": w["title"],
                "subtitle": w.get("subtitle") or default_sub,
                "authors": list(w["authors"]),
                "revision": w["revision"],
                "description": w.get("description") or default_desc,
                "published_year": 2020,
                "language": "en",
                "formats": ["epub"],
                "has_file": True,
                "assets": [],
                "copies": [],
                "collections": [],
                "libraries": [],
                "metadata_claims": [],
                "metadata_locks": [],
            })
            return
        if path == "/api/v1/works":
            _, sess = self._session()
            if not sess:
                self._problem(401, "unauthenticated", "Authentication required")
                return
            q = parse_qs(parsed.query).get("q", [""])[0].strip().lower()
            with self.state.lock:
                items = []
                for w in self.state.works:
                    hay = (w["title"] + " " + " ".join(w["authors"])).lower()
                    if not q or q in hay:
                        items.append({"id": w["id"], "title": w["title"], "subtitle": w.get("subtitle"),
                                      "authors": list(w["authors"]), "revision": w["revision"]})
            self._json(200, {"items": items, "next_cursor": None})
            return
        if path == "/__test/requests":
            self._json(200, {"requests": list(self.state.requests), "works": list(self.state.works)})
            return
        if path == "/admin" or path == "/admin/":
            self._serve_static("index.html")
            return
        if path.startswith("/admin/"):
            rel = path[len("/admin/"):]
            self._serve_static(rel)
            return
        if path == "/":
            self._send(302, b"", extra=[("Location", "/admin/")])
            return
        self._send(404, "not found", "text/plain; charset=utf-8")

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/v1/setup":
            body = self._read_json()
            if body is None:
                self._problem(400, "malformed_request", "Unparseable JSON")
                return
            with self.state.lock:
                if self.state.initialized:
                    self._problem(409, "already_initialized", "Server is already initialized")
                    return
                username = str(body.get("username", "")).strip()
                password = str(body.get("password", ""))
                if not username:
                    self._problem(422, "validation_failed", "Invalid setup fields", fields={"username": "username is required"})
                    return
                if len(password) < 12:
                    self._problem(422, "validation_failed", "Invalid setup fields", fields={"password": "password must be at least 12 characters"})
                    return
                user = {"id": str(uuid.uuid4()), "username": username, "role": "owner"}
                self.state.owner = {"username": username, "password": password, "user": user}
                self.state.initialized = True
                if body.get("library_name"):
                    self.state.library_name = str(body["library_name"])
            self._json(201, {"user": user})
            return
        if path == "/api/v1/auth/web-login":
            body = self._read_json()
            if body is None:
                self._problem(400, "malformed_request", "Unparseable JSON")
                return
            with self.state.lock:
                owner = self.state.owner
                ok = owner is not None and body.get("username") == owner["username"] and body.get("password") == owner["password"]
                if not ok:
                    self._problem(401, "invalid_credentials", "Invalid username or password")
                    return
                token = secrets.token_urlsafe(32)
                csrf = secrets.token_urlsafe(24)
                exp = iso_expiry()
                sess = {"user": owner["user"], "csrf": csrf, "expires_at": exp}
                self.state.sessions[token] = sess
                cookie = f"redspine_admin={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200"
                self.state.set_cookies.append(cookie)
            self._json(200, {"user": owner["user"], "csrf_token": csrf, "expires_at": exp},
                       [("Set-Cookie", cookie)])
            return
        if path == "/api/v1/auth/web-logout":
            token, sess = self._session()
            if not sess:
                self._problem(401, "unauthenticated", "Authentication required")
                return
            csrf = self.headers.get("X-CSRF-Token", "")
            if not csrf or csrf != sess["csrf"]:
                self._problem(403, "csrf_failed", "CSRF token missing or invalid")
                return
            with self.state.lock:
                self.state.sessions.pop(token, None)
            clear = "redspine_admin=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
            self.state.set_cookies.append(clear)
            self.state.record(self.command, self.path, self.headers, 204)
            self._send(204, b"", extra=[("Set-Cookie", clear), ("X-Redspine-Api", "v1")])
            return
        if path == "/api/v1/works":
            _, sess = self._session()
            if not sess:
                self._problem(401, "unauthenticated", "Authentication required")
                return
            csrf = self.headers.get("X-CSRF-Token", "")
            if not csrf or csrf != sess["csrf"]:
                self._problem(403, "csrf_failed", "CSRF token missing or invalid")
                return
            body = self._read_json()
            if body is None:
                self._problem(400, "malformed_request", "Unparseable JSON")
                return
            title = str(body.get("title", "")).strip()
            authors = body.get("authors")
            if not title:
                self._problem(422, "validation_failed", "Invalid work fields", fields={"title": "title is required"})
                return
            if not isinstance(authors, list) or not [a for a in authors if str(a).strip()]:
                self._problem(422, "validation_failed", "Invalid work fields", fields={"authors": "at least one author is required"})
                return
            authors = [str(a).strip() for a in authors if str(a).strip()]
            with self.state.lock:
                w = {"id": str(uuid.uuid4()), "title": title, "authors": authors, "revision": 1}
                sub = body.get("subtitle")
                if sub is not None and str(sub).strip():
                    w["subtitle"] = str(sub).strip()
                self.state.works.append(w)
                self.state.next_work += 1
            self._json(201, w, [("Location", f"/api/v1/works/{w['id']}")])
            return
        self._send(404, "not found", "text/plain; charset=utf-8")

    def _serve_static(self, rel):
        rel = rel.split("?")[0]
        if rel == "":
            rel = "index.html"
        if ".." in rel.split("/") or rel.startswith("/"):
            self._send(403, "forbidden", "text/plain; charset=utf-8")
            return
        full = os.path.join(WEB_DIR, rel)
        if not os.path.isfile(full):
            self._send(404, "not found", "text/plain; charset=utf-8")
            return
        ext = os.path.splitext(full)[1].lower()
        with open(full, "rb") as f:
            data = f.read()
        headers = [
            ("Content-Security-Policy", CSP),
            ("X-Frame-Options", "DENY"),
        ]
        self._send(200, data, MIME.get(ext, "application/octet-stream"), headers)


def start_stub(port=0, web_dir=None):
    global WEB_DIR
    if web_dir:
        WEB_DIR = web_dir
    state = State()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.state = state
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, t, state


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8792
    httpd, _, _ = start_stub(port)
    print(f"stub listening on http://127.0.0.1:{httpd.server_address[1]}/admin/", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        httpd.shutdown()
