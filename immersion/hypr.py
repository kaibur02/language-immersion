"""Minimal Hyprland IPC client (request socket + event socket2)."""
from __future__ import annotations

import asyncio
import json
import os
import re
import socket


def _sock_dir():
    his = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    rt = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    if not his:  # started outside the session env (e.g. early systemd): pick the newest instance
        base = os.path.join(rt, "hypr")
        try:
            cands = sorted((os.path.join(base, d) for d in os.listdir(base)), key=os.path.getmtime, reverse=True)
        except FileNotFoundError:
            return None
        for c in cands:
            if os.path.exists(os.path.join(c, ".socket.sock")):
                return c
        return None
    return os.path.join(rt, "hypr", his)


def request(cmd: str, timeout=0.5) -> str:
    d = _sock_dir()
    if not d:
        raise OSError("Hyprland socket not found")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(os.path.join(d, ".socket.sock"))
        s.sendall(cmd.encode())
        chunks = []
        while True:
            b = s.recv(65536)
            if not b:
                break
            chunks.append(b)
        return b"".join(chunks).decode("utf-8", "replace")
    finally:
        s.close()


def jreq(cmd: str):
    return json.loads(request("j/" + cmd))


def cursor_pos():
    d = jreq("cursorpos")
    return float(d["x"]), float(d["y"])


class WindowIndex:
    """Snapshot of clients + monitors to find the window under the pointer quickly."""

    def __init__(self):
        self.clients = []
        self.monitors = []
        self.refresh()

    def refresh(self):
        self.monitors = jreq("monitors")
        self.clients = jreq("clients")
        visible = set()
        for m in self.monitors:
            visible.add(m["activeWorkspace"]["id"])
            sw = m.get("specialWorkspace") or {}
            if sw.get("id"):
                visible.add(sw["id"])
        self.visible = visible

    def monitor_at(self, x, y):
        for m in self.monitors:
            sc = m.get("scale", 1.0) or 1.0
            w, h = m["width"] / sc, m["height"] / sc
            if m["x"] <= x < m["x"] + w and m["y"] <= y < m["y"] + h:
                return m
        return self.monitors[0] if self.monitors else None

    def window_at(self, x, y):
        best, best_key = None, None
        for c in self.clients:
            if not c.get("mapped", True) or c.get("hidden"):
                continue
            if c["workspace"]["id"] not in self.visible:
                continue
            ax, ay = c["at"]
            w, h = c["size"]
            if not (ax <= x < ax + w and ay <= y < ay + h):
                continue
            special = c["workspace"]["id"] < 0
            key = (special, c.get("fullscreen", 0) > 0, c.get("floating", False), -c.get("focusHistoryID", 99))
            if best_key is None or key > best_key:
                best, best_key = c, key
        return best


def class_matches(cls: str, patterns) -> bool:
    for p in patterns:
        if p.startswith("^"):
            if re.match(p, cls or ""):
                return True
        elif (cls or "").lower() == p.lower():
            return True
    return False


async def events(callback):
    """Subscribe to socket2 and call callback(name, data) per event; reconnects forever."""
    while True:
        d = _sock_dir()
        try:
            if not d:
                raise OSError("no hyprland")
            reader, writer = await asyncio.open_unix_connection(os.path.join(d, ".socket2.sock"))
            while True:
                line = await reader.readline()
                if not line:
                    break
                name, _, data = line.decode("utf-8", "replace").rstrip("\n").partition(">>")
                callback(name, data)
        except (OSError, asyncio.IncompleteReadError):
            pass
        await asyncio.sleep(2)
