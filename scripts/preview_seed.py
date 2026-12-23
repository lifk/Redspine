#!/usr/bin/env python3
"""Seed the Redspine preview server with demo books and print a pairing code.

Used by scripts/preview.sh (local quick start) and run-preview.sh inside the CI preview bundle.
"""
import argparse
import hashlib
import http.cookies
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


class Api:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookie = ""
        self.csrf = ""

    def req(self, method, path, body=None, raw=None, headers=None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        h = {"Accept": "application/json"}
        if raw is not None:
            h["Content-Type"] = "application/octet-stream"
        elif body is not None:
            h["Content-Type"] = "application/json"
        if headers:
            h.update(headers)
        if self.cookie:
            h["Cookie"] = self.cookie
        if self.csrf:
            h["X-CSRF-Token"] = self.csrf
        req = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def login(self, username, password):
        s, h, b = self.req("POST", "/api/v1/auth/web-login", {"username": username, "password": password})
        if s != 200:
            raise RuntimeError(f"login failed ({s}): {b!r}")
        c = http.cookies.SimpleCookie()
        c.load(h.get("Set-Cookie"))
        self.cookie = "redspine_admin=" + c["redspine_admin"].value
        self.csrf = json.loads(b)["csrf_token"]

    def pairing_code(self):
        s, _, b = self.req("POST", "/api/v1/devices/pairing-codes", {})
        if s != 200:
            raise RuntimeError(f"pairing code failed ({s}): {b!r}")
        return json.loads(b)["code"]

    def upload_book(self, path, authors):
        data = Path(path).read_bytes()
        s, _, b = self.req("POST", "/api/v1/uploads", {
            "filename": Path(path).name, "byte_size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        })
        if s != 201:
            raise RuntimeError(f"upload create failed ({s}): {b!r}")
        uid = json.loads(b)["upload_id"]
        s, _, b = self.req("PUT", f"/api/v1/uploads/{uid}", raw=data,
                           headers={"Content-Range": f"bytes 0-{len(data) - 1}/{len(data)}"})
        if s != 200:
            raise RuntimeError(f"upload chunk failed ({s}): {b!r}")
        s, _, b = self.req("POST", f"/api/v1/uploads/{uid}/complete", None)
        if s != 201:
            raise RuntimeError(f"upload complete failed ({s}): {b!r}")
        sid = json.loads(b)["staged_import_id"]
        # Upload completion is asynchronous: poll until background analysis leaves awaiting_analysis.
        detail = None
        for _ in range(120):
            s, _, b = self.req("GET", f"/api/v1/imports/{sid}")
            if s == 200:
                detail = json.loads(b)
                if detail.get("state") != "awaiting_analysis":
                    break
            time.sleep(0.1)
        if not detail or detail.get("state") != "needs_review":
            raise RuntimeError(f"import analysis did not reach needs_review: {detail!r}")
        s, _, b = self.req("PATCH", f"/api/v1/imports/{sid}", {"authors": authors})
        if s != 200:
            raise RuntimeError(f"import patch failed ({s}): {b!r}")
        s, _, b = self.req("POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"})
        if s != 200:
            raise RuntimeError(f"import approve failed ({s}): {b!r}")
        return json.loads(b)


def seed(args):
    api = Api(args.base_url)
    s, _, b = api.req("POST", "/api/v1/setup", {
        "username": args.username, "password": args.password,
        "server_name": "Redspine Demo Library", "library_name": "Demo Library",
    })
    if s not in (201, 409):
        raise RuntimeError(f"setup failed ({s}): {b!r}")
    api.login(args.username, args.password)
    summary = []
    if args.epub and Path(args.epub).exists():
        appr = api.upload_book(args.epub, ["Ursula K. Le Guin"])
        summary.append(f"The Quiet River (EPUB {appr['work_id'][:8]})")
    if args.pdf and Path(args.pdf).exists():
        appr = api.upload_book(args.pdf, ["PDF Fixture Author"])
        summary.append(f"simple_2page (PDF {appr['work_id'][:8]})")
    s, _, b = api.req("POST", "/api/v1/works", {"title": "Kindred", "authors": ["Octavia E. Butler"]})
    if s == 201:
        summary.append("Kindred (catalog-only)")
    code = api.pairing_code()
    print("seeded=" + ", ".join(summary))
    print("username=" + args.username)
    print("password=" + args.password)
    print("pair_code=" + code)


def pair_only(args):
    api = Api(args.base_url)
    api.login(args.username, args.password)
    print("pair_code=" + api.pairing_code())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--username", default="demo")
    ap.add_argument("--password", default="redspine-demo")
    ap.add_argument("--epub", default="")
    ap.add_argument("--pdf", default="")
    ap.add_argument("--pair-only", action="store_true")
    args = ap.parse_args()
    try:
        if args.pair_only:
            pair_only(args)
        else:
            seed(args)
        return 0
    except Exception as e:
        print(f"preview_seed error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
