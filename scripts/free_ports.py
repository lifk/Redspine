#!/usr/bin/env python3
"""Print N available loopback TCP ports (one per line) for parallel-safe tests."""
from __future__ import annotations
import argparse
import socket
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", nargs="?", type=int, default=1)
    args = parser.parse_args()
    if args.count < 1:
        print("count must be >= 1", file=sys.stderr)
        return 2
    sockets: list[socket.socket] = []
    try:
        # Keep every socket bound while allocating so returned ports are distinct.
        for _ in range(args.count):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))
            sockets.append(sock)
        for sock in sockets:
            print(sock.getsockname()[1])
    finally:
        for sock in sockets:
            try:
                sock.close()
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
