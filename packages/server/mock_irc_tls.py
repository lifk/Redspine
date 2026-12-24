#!/usr/bin/env python3
"""Loopback mock IRC-over-TLS server + plain loopback DCC senders for acquisition tests.

Binds 127.0.0.1 only. Wraps IRC connections in TLS using the supplied test certificate/key
(generated on demand by packages/egress/scripts/gen_fixtures.sh). Speaks minimal IRC:
NICK/USER -> 001, JOIN -> 353/366 NAMES, PING, CTCP VERSION and one @search with results DCC;
a second session accepts the selected result echo and offers one book DCC.
Never contacts a real network.
"""
import argparse
import os
import re
import socket
import ssl
import sys
import threading
import time


def log(msg):
    print(f"MOCK {msg}", flush=True)


class DccSender(threading.Thread):
    def __init__(self, payload, label):
        super().__init__(daemon=True)
        self.payload = payload
        self.label = label
        self.lsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.lsock.bind(("127.0.0.1", 0))
        self.lsock.listen(1)
        self.lsock.settimeout(15.0)
        self.port = self.lsock.getsockname()[1]
        self.ok = False
        self.error = ""

    def run(self):
        try:
            conn, _addr = self.lsock.accept()
            with conn:
                conn.settimeout(5.0)
                conn.sendall(self.payload)
                try:
                    conn.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                time.sleep(0.05)
            self.ok = True
            log(f"DCC_SENT label={self.label} bytes={len(self.payload)} port={self.port}")
        except Exception as e:  # noqa: BLE001
            self.error = repr(e)
            log(f"DCC_SEND_FAILED label={self.label} error={self.error}")
        finally:
            try:
                self.lsock.close()
            except OSError:
                pass


def send_line(conn, wire):
    conn.sendall(wire.encode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port-file", required=True)
    ap.add_argument("--results", required=True)
    ap.add_argument("--book", required=True)
    ap.add_argument("--cert", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--query", default="the quiet river")
    ap.add_argument("--expected-echo", required=True)
    args = ap.parse_args()

    results = open(args.results, "rb").read()
    book = open(args.book, "rb").read()
    expected_echo = args.expected_echo
    m = re.search(r" - (.+?\.(?:epub|pdf|cbz)) ::INFO::", expected_echo)
    offer_name = m.group(1) if m else "book.epub"

    lsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    lsock.bind(("127.0.0.1", 0))
    lsock.listen(4)
    # The Web/API smoke starts this mock long before the IRC acquisition step; keep it waiting.
    lsock.settimeout(600.0)
    port = lsock.getsockname()[1]
    tmp = args.port_file + ".tmp"
    with open(tmp, "w") as f:
        f.write(str(port) + "\n")
    os.replace(tmp, args.port_file)
    log(f"LISTEN 127.0.0.1:{port}")

    failures = []
    results_sender = None
    book_sender = None
    seen_pong = seen_version = search_sent = echo_seen = sent_book_offer = False
    try:
        for session in range(2):
            raw, peer = lsock.accept()
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(certfile=args.cert, keyfile=args.key)
            conn = ctx.wrap_socket(raw, server_side=True)
            conn.settimeout(20.0)
            log(f"ACCEPTED_TLS session={session + 1} {peer[0]}:{peer[1]} {conn.version()}")
            rfile = conn.makefile("rb")
            seen_nick = seen_user = False
            while not (seen_nick and seen_user):
                raw_line = rfile.readline()
                if not raw_line:
                    raise RuntimeError("EOF before registration")
                upper = raw_line.upper()
                if upper.startswith(b"NICK "):
                    seen_nick = True
                if upper.startswith(b"USER "):
                    seen_user = True
            send_line(conn, ":mock.irc 001 Redspine :Welcome to mock\r\n")
            joined = False
            while not joined:
                raw_line = rfile.readline()
                if not raw_line:
                    raise RuntimeError("EOF before JOIN")
                if raw_line.upper().startswith(b"JOIN "):
                    joined = True
            send_line(conn, ":mock.irc 353 Redspine = #ebooks :Redspine @bookserver +helper regularuser %mod\r\n")
            send_line(conn, ":mock.irc 366 Redspine #ebooks :End of /NAMES list.\r\n")
            send_line(conn, ":mock.irc PING :mock-ping-1\r\n")
            send_line(conn, ":helper!h@mock PRIVMSG Redspine :\x01VERSION\x01\r\n")
            while True:
                raw_line = rfile.readline()
                if not raw_line:
                    break
                text = raw_line.decode("utf-8", "replace").rstrip("\r\n")
                if text.startswith(":mock"):
                    continue
                if text.upper().startswith("PONG"):
                    if "mock-ping-1" in text:
                        seen_pong = True
                    continue
                if text.startswith("NOTICE"):
                    if "\x01VERSION Redspine " in text and text.endswith("\x01"):
                        seen_version = True
                    else:
                        failures.append(f"malformed VERSION reply: {text!r}")
                    continue
                if text.startswith("PRIVMSG #ebooks :@"):
                    payload = text.split("PRIVMSG #ebooks :", 1)[1]
                    expected_search = f"@search {args.query}"
                    if payload != expected_search:
                        failures.append(f"search payload {payload!r} != {expected_search!r}")
                    search_sent = True
                    results_sender = DccSender(results, "results")
                    results_sender.start()
                    offer = (f':bookserver!srv@mock PRIVMSG Redspine :\x01DCC SEND '
                             f'"Redspine_results_for_search.txt" 2130706433 {results_sender.port} {len(results)}\x01\r\n')
                    send_line(conn, offer)
                    continue
                if text.startswith("PRIVMSG #ebooks :!"):
                    echoed = text.split("PRIVMSG #ebooks :", 1)[1]
                    if echoed != expected_echo:
                        failures.append(f"echoed result {echoed!r} != expected {expected_echo!r}")
                    else:
                        echo_seen = True
                        book_sender = DccSender(book, "book")
                        book_sender.start()
                        offer = (f':bookserver!srv@mock PRIVMSG Redspine :\x01DCC SEND '
                                 f'"{offer_name}" 2130706433 {book_sender.port} {len(book)}\x01\r\n')
                        send_line(conn, offer)
                        sent_book_offer = True
                    continue
            try:
                conn.close()
            except OSError:
                pass
            # The search connection closes after results; the download connection is next.
            if echo_seen:
                break
        for sender in (results_sender, book_sender):
            if sender is not None:
                sender.join(timeout=5.0)
                if not sender.ok:
                    failures.append(f"DCC sender failed: {sender.error}")
        if not seen_pong:
            failures.append("no PONG :mock-ping-1")
        if not seen_version:
            failures.append("no honest CTCP VERSION reply")
        if not search_sent:
            failures.append("no @search command")
        if not echo_seen:
            failures.append("no exact selected result echo")
        if not sent_book_offer:
            failures.append("book offer never sent")
    except Exception as e:  # noqa: BLE001
        failures.append(f"exception: {e!r}")
    finally:
        try:
            lsock.close()
        except OSError:
            pass

    if failures:
        for f in failures:
            log(f"FAIL {f}")
        print("MOCK_FAIL " + "; ".join(failures), flush=True)
        return 1
    log("MOCK_OK")
    print("MOCK_OK", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())