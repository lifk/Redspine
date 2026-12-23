#!/usr/bin/env python3
"""Loopback mock IRC server + DCC sender for the Redspine A1 acquisition spike.

Never touches a real network: binds 127.0.0.1:0 only. Speaks just enough IRC for the
Blood client: NICK/USER/001, JOIN, 353/366 NAMES, PING, CTCP VERSION, one @search,
a results-file DCC SEND, an exact result echo check, and one book DCC SEND.
"""
import argparse
import os
import socket
import sys
import threading
import time

LOGF = None


def log(msg):
    line = f"MOCK {msg}"
    print(line, flush=True)
    if LOGF is not None:
        LOGF.write(line + "\n")
        LOGF.flush()


def readable_wire(data: bytes) -> str:
    s = data.decode("utf-8", "replace")
    return s.replace("\x01", "<CTCP>").replace("\r", "\\r").replace("\n", "\\n")


class DccSender(threading.Thread):
    def __init__(self, payload: bytes, label: str):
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
            conn, addr = self.lsock.accept()
            with conn:
                conn.settimeout(5.0)
                conn.sendall(self.payload)
                try:
                    conn.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                time.sleep(0.05)
            self.ok = True
            log(f"DCC_SENT label={self.label} bytes={len(self.payload)} peer={addr[0]}:{addr[1]}")
        except Exception as e:  # noqa: BLE001
            self.error = repr(e)
            log(f"DCC_SEND_FAILED label={self.label} error={self.error}")
        finally:
            try:
                self.lsock.close()
            except OSError:
                pass


def read_line(rfile):
    raw = rfile.readline()
    if not raw:
        return None
    return raw


def send_line(conn, wire: str):
    log(f"-> {readable_wire(wire.encode())}")
    conn.sendall(wire.encode("utf-8"))


def main():
    global LOGF
    ap = argparse.ArgumentParser()
    ap.add_argument("--port-file", required=True)
    ap.add_argument("--results", required=True)
    ap.add_argument("--book-zip", required=True)
    ap.add_argument("--log-file", default="")
    ap.add_argument("--query", default="dune")
    args = ap.parse_args()

    if args.log_file:
        LOGF = open(args.log_file, "w", encoding="utf-8")

    results = open(args.results, "rb").read()
    book_zip = open(args.book_zip, "rb").read()
    result_lines = [l for l in results.decode("utf-8").splitlines() if l.startswith("!")]
    expected_echo = result_lines[0]
    slug = args.query.replace(" ", "_")

    lsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    lsock.bind(("127.0.0.1", 0))
    lsock.listen(1)
    lsock.settimeout(30.0)
    port = lsock.getsockname()[1]
    tmp = args.port_file + ".tmp"
    with open(tmp, "w") as f:
        f.write(str(port) + "\n")
    os.replace(tmp, args.port_file)
    log(f"LISTEN 127.0.0.1:{port}")

    failures = []
    try:
        conn, peer = lsock.accept()
    except Exception as e:  # noqa: BLE001
        log(f"ACCEPT_FAILED {e!r}")
        print("MOCK_FAIL accept", flush=True)
        return 1
    log(f"ACCEPTED {peer[0]}:{peer[1]}")
    conn.settimeout(20.0)
    rfile = conn.makefile("rb")

    try:
        seen_nick = False
        seen_user = False
        while not (seen_nick and seen_user):
            raw = read_line(rfile)
            if raw is None:
                raise RuntimeError("EOF before registration")
            log(f"<- {readable_wire(raw)}")
            upper = raw.upper()
            if upper.startswith(b"NICK "):
                seen_nick = True
            if upper.startswith(b"USER "):
                seen_user = True
        send_line(conn, ":mock.irc 001 Redspine :Welcome to mock\r\n")

        joined = False
        while not joined:
            raw = read_line(rfile)
            if raw is None:
                raise RuntimeError("EOF before JOIN")
            log(f"<- {readable_wire(raw)}")
            if raw.upper().startswith(b"JOIN "):
                joined = True
        send_line(conn, ":mock.irc 353 Redspine = #ebooks :Redspine @bookserver +helper regularuser %mod\r\n")
        send_line(conn, ":mock.irc 366 Redspine #ebooks :End of /NAMES list.\r\n")
        send_line(conn, ":mock.irc PING :mock-ping-1\r\n")
        send_line(conn, ":helper!h@mock PRIVMSG Redspine :\x01VERSION\x01\r\n")

        seen_pong = False
        seen_version = False
        search_sent = False
        results_sender = None
        echo_seen = False
        book_sender = None
        sent_book_offer = False

        while True:
            raw = read_line(rfile)
            if raw is None:
                break
            log(f"<- {readable_wire(raw)}")
            text = raw.decode("utf-8", "replace").rstrip("\r\n")
            if text.startswith("PONG") or text.startswith(":mock"):
                pass
            if text.upper().startswith("PONG"):
                if "mock-ping-1" in text:
                    seen_pong = True
                continue
            if text.startswith("NOTICE"):
                if "\x01VERSION Redspine " in text and text.endswith("\x01"):
                    seen_version = True
                    continue
                failures.append(f"dishonest or malformed VERSION reply: {text!r}")
                continue
            if text.startswith("PRIVMSG #ebooks :@"):
                payload = text.split("PRIVMSG #ebooks :", 1)[1]
                expected_search = f"@{'search'} {args.query}"
                if payload != expected_search:
                    failures.append(f"search payload {payload!r} != {expected_search!r}")
                search_sent = True
                log(f"SEARCH_OK payload={payload}")
                results_sender = DccSender(results, "results")
                results_sender.start()
                offer = (f':bookserver!srv@mock PRIVMSG Redspine :\x01DCC SEND '
                         f'"Redspine_results_for_{slug}.txt" 2130706433 {results_sender.port} {len(results)}\x01\r\n')
                send_line(conn, offer)
                continue
            if text.startswith("PRIVMSG #ebooks :!"):
                echoed = text.split("PRIVMSG #ebooks :", 1)[1]
                if echoed != expected_echo:
                    failures.append(f"echoed result {echoed!r} != expected {expected_echo!r}")
                else:
                    echo_seen = True
                    log("ECHO_OK")
                    book_sender = DccSender(book_zip, "book")
                    book_sender.start()
                    offer = (f':bookserver!srv@mock PRIVMSG Redspine :\x01DCC SEND '
                             f'"Dune.epub" 2130706433 {book_sender.port} {len(book_zip)}\x01\r\n')
                    send_line(conn, offer)
                    sent_book_offer = True
                continue

        # Client closed the IRC connection after finishing; wait for DCC threads.
        if results_sender is not None:
            results_sender.join(timeout=5.0)
            if not results_sender.ok:
                failures.append(f"results DCC failed: {results_sender.error}")
        if book_sender is not None:
            book_sender.join(timeout=5.0)
            if not book_sender.ok:
                failures.append(f"book DCC failed: {book_sender.error}")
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
            rfile.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            lsock.close()
        except Exception:  # noqa: BLE001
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