#!/usr/bin/env python3
"""Local HTTPS mock server for Sanguine egress TLS tests.

Usage: mock_tls_server.py --cert CERT --key KEY [--http] [--port N]
Binds 127.0.0.1 (port 0 = ephemeral), prints "LISTENING <port>" and serves
HTTP/1.1 responses with Connection: close on the routes used by tls_live_test.py.
"""
import argparse
import http.server
import json
import socket
import ssl
import sys
import time


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SanguineMock/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body=b"", ctype="application/json", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)
        self.close_connection = True

    def do_GET(self):
        if self.path == "/ok":
            self._send(200, b'{"ok":true,"service":"sanguine"}')
        elif self.path == "/notfound":
            self._send(404, b'{"code":"not_found"}')
        elif self.path == "/empty":
            self.send_response(204)
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
        elif self.path == "/redirect":
            self._send(302, b"", extra={"Location": "/ok"})
        elif self.path == "/chunked":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            for part in (b"hello ", b"chunked", b" world"):
                self.wfile.write(b"%x\r\n" % len(part) + part + b"\r\n")
            self.wfile.write(b"0\r\nX-Trailer: done\r\n\r\n")
            self.wfile.flush()
            self.close_connection = True
        elif self.path == "/close":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(b"close-delimited body")
            self.wfile.flush()
            self.close_connection = True
        elif self.path == "/large":
            self._send(200, b"x" * (2 * 1024 * 1024), ctype="application/octet-stream")
        elif self.path == "/slow":
            time.sleep(3.0)
            self._send(200, b'{"slow":true}')
        elif self.path == "/echo":
            self._send(200, b'{"method":"GET"}')
        else:
            self._send(404, b"unknown path")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(n) if n else b""
        if self.path == "/echo":
            out = json.dumps({"method": "POST", "len": len(body), "body": body.decode("utf-8", "replace")}).encode()
            self._send(200, out)
        else:
            self._send(404, b"unknown path")

    def do_HEAD(self):
        self.do_GET()


class Server(http.server.ThreadingHTTPServer):
    address_family = socket.AF_INET
    daemon_threads = True
    allow_reuse_address = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cert")
    ap.add_argument("--key")
    ap.add_argument("--http", action="store_true")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    srv = Server(("127.0.0.1", args.port), Handler)
    if not args.http:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(args.cert, args.key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    port = srv.server_address[1]
    print(f"LISTENING {port}", flush=True)
    try:
        srv.serve_forever(poll_interval=0.1)
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()