"""Native messaging bridge: browser (length-prefixed JSON on stdio) <-> daemon (NDJSON socket).

Spawned by Firefox/Chromium for the extension's long-lived connectNative port.
Kept dependency-free so it starts fast.
"""
from __future__ import annotations

import json
import os
import socket
import struct
import sys
import threading
import time


def _sock_path():
    rt = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return os.path.join(rt, "language-immersion", "daemon.sock")


def _write_native(out, lock, payload: bytes):
    with lock:
        out.write(struct.pack("=I", len(payload)))
        out.write(payload)
        out.flush()


def main():
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    lock = threading.Lock()
    s = None
    for _ in range(10):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(_sock_path())
            break
        except OSError:
            s = None
            time.sleep(0.2)
    if s is None:
        _write_native(stdout, lock, json.dumps({"t": "error", "code": "no_daemon",
                                                "message": "immersion daemon is not running"}).encode())
        sys.exit(1)
    s.sendall((json.dumps({"v": 1, "t": "hello", "role": "browser", "pid": os.getppid(),
                           "client_version": "nm-host"}) + "\n").encode())

    def browser_to_daemon():
        try:
            while True:
                hdr = stdin.read(4)
                if len(hdr) < 4:
                    break
                (n,) = struct.unpack("=I", hdr)
                body = stdin.read(n)
                if len(body) < n:
                    break
                # one JSON message per line; the browser never sends raw newlines inside JSON
                s.sendall(body.replace(b"\n", b" ") + b"\n")
        except OSError:
            pass
        finally:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    threading.Thread(target=browser_to_daemon, daemon=True).start()
    buf = b""
    try:
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if line.strip():
                    _write_native(stdout, lock, line)
    except OSError:
        pass
    sys.exit(0)


if __name__ == "__main__":
    main()
