"""The immersion daemon: one brain for browsers, the desktop overlay and the CLI.

Socket: $XDG_RUNTIME_DIR/language-immersion/daemon.sock, newline-delimited JSON.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import os
import signal
import time

from . import __version__, config as cfgmod, hypr
from .lexicon import Lexicon

log = logging.getLogger("immersion")
MAX_LINE = 1 << 20


class Client:
    def __init__(self, daemon, reader, writer):
        self.d = daemon
        self.reader = reader
        self.writer = writer
        self.role = "unknown"
        self.pid = 0
        self.closed = False

    def send(self, msg: dict):
        if self.closed:
            return
        msg.setdefault("v", 1)
        try:
            self.writer.write((json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
        except Exception:
            self.closed = True

    async def run(self):
        try:
            while True:
                line = await self.reader.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                try:
                    await self.d.handle(self, msg)
                except Exception:
                    log.exception("handling %s", msg.get("t"))
                if self.writer.transport.get_write_buffer_size() > 64 * 1024:
                    await self.writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError, ValueError):
            pass
        finally:
            self.closed = True
            self.d.disconnected(self)
            try:
                self.writer.close()
            except Exception:
                pass


class Daemon:
    def __init__(self):
        self.cfg, warns = cfgmod.load()
        for w in warns:
            log.warning(w)
        self.clients: set[Client] = set()
        self.lex: Lexicon | None = None
        self.lex_error = None
        self.global_held = False
        self.hold_seq = 0
        self.hold_started = 0.0
        self.target_id = 0
        self.desktop_task: asyncio.Task | None = None
        self.overlay_items = {}       # target_id -> info (for debug/overlay-state)
        self.atspi_pool = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="atspi")
        self.provider = None
        self.a11y_prev = None
        self.window_index = None
        self.index_dirty = True
        self.started = time.time()
        self.stats = {"resolves": 0, "desktop_shows": 0}
        self.calibration = self._load_calibration()

    # ------------------------------------------------------------------ setup
    def _load_calibration(self):
        path = os.path.join(cfgmod.STATE_DIR, "calibration.json")
        try:
            with open(path) as f:
                return {k: tuple(v) for k, v in json.load(f).items()}
        except Exception:
            return {}

    def data_dir(self):
        for d in (os.environ.get("IMMERSION_DATA"), os.path.join(cfgmod.SHARE_DIR, "data"),
                  os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "generated")):
            if d and os.path.exists(os.path.join(d, "lexicon.sqlite")):
                return d
        return None

    def load_lexicon(self):
        d = self.data_dir()
        if not d:
            self.lex_error = "lexicon data not found (run the build or reinstall)"
            log.error(self.lex_error)
            return
        t = time.time()
        g = self.cfg["grammar"]
        self.lex = Lexicon(d, g["min_confidence"], g["enabled"])
        # warm caches
        self.lex.resolve("Ovo je kuća.", 7, 11)
        log.info("lexicon loaded from %s in %.2fs (build %s)", d, time.time() - t, self.lex.build_id)

    async def run(self):
        os.makedirs(cfgmod.RUNTIME_DIR, mode=0o700, exist_ok=True)
        try:
            os.unlink(cfgmod.SOCKET_PATH)
        except FileNotFoundError:
            pass
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self.load_lexicon)
        server = await asyncio.start_unix_server(self._accept, path=cfgmod.SOCKET_PATH, limit=MAX_LINE)
        os.chmod(cfgmod.SOCKET_PATH, 0o600)
        if self.cfg["providers"]["atspi"]:
            await loop.run_in_executor(self.atspi_pool, self._init_atspi)
        bg = [asyncio.create_task(hypr.events(self._hypr_event)), asyncio.create_task(self._heartbeat())]
        stop = asyncio.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
        loop.add_signal_handler(signal.SIGHUP, lambda: asyncio.ensure_future(self.reload()))
        log.info("daemon %s listening on %s", __version__, cfgmod.SOCKET_PATH)
        async with server:
            await stop.wait()
            self.broadcast({"t": "hide_all"}, roles=("overlay",))
            # Server.wait_closed() waits for every connection, and the overlay and
            # browsers never hang up on their own: close them so shutdown is instant.
            for c in list(self.clients):
                try:
                    c.writer.close()
                except Exception:
                    pass
        for t in bg + ([self.desktop_task] if self.desktop_task else []):
            t.cancel()
        await asyncio.gather(*bg, return_exceptions=True)
        if self.a11y_prev is False:
            from .desktop import set_a11y_enabled
            set_a11y_enabled(False)
        try:
            os.unlink(cfgmod.SOCKET_PATH)
        except FileNotFoundError:
            pass

    def _init_atspi(self):
        try:
            from .desktop import AtspiProvider, set_a11y_enabled
            self.a11y_prev = set_a11y_enabled(True)
            self.provider = AtspiProvider(self.calibration)
            log.info("AT-SPI provider ready (IsEnabled was %s)", self.a11y_prev)
        except Exception as e:
            log.warning("AT-SPI unavailable: %s", e)

    async def _accept(self, reader, writer):
        c = Client(self, reader, writer)
        self.clients.add(c)
        await c.run()

    def disconnected(self, c: Client):
        self.clients.discard(c)
        if c.role == "browser":
            pass

    def broadcast(self, msg, roles=("overlay", "browser")):
        for c in list(self.clients):
            if c.role in roles:
                c.send(dict(msg))

    def overlay(self):
        for c in self.clients:
            if c.role == "overlay" and not c.closed:
                return c
        return None

    async def reload(self):
        self.cfg, warns = cfgmod.load()
        for w in warns:
            log.warning(w)
        if self.lex:
            self.lex.min_conf = self.cfg["grammar"]["min_confidence"]
            self.lex.grammar_enabled = self.cfg["grammar"]["enabled"]
            self.lex._results.clear()
        self.broadcast({"t": "config", "config": cfgmod.client_subset(self.cfg)})
        log.info("config reloaded")

    # ------------------------------------------------------------------ messages
    async def handle(self, c: Client, msg: dict):
        t = msg.get("t")
        if t == "hello":
            c.role = msg.get("role", "ctl")
            c.pid = msg.get("pid", 0)
            c.send({"t": "welcome", "daemon_version": __version__,
                    "build": self.lex.build_id if self.lex else None,
                    "config": cfgmod.client_subset(self.cfg),
                    "hold": {"state": "down" if self.global_held else "up", "seq": self.hold_seq},
                    "immersion": _immersion_state()})
            if c.role == "browser":
                # Extension builds before 1.0.1 only apply the Accept-Language rule from a
                # `config` message carrying the immersion state, so send one right away.
                c.send({"t": "config", "config": cfgmod.client_subset(self.cfg),
                        "immersion": _immersion_state()})
            log.info("client connected: %s pid=%s", c.role, c.pid)
        elif t == "resolve":
            c.send(self.resolve(msg))
        elif t == "hold":
            self.set_hold(msg.get("state") == "down", msg.get("source", c.role))
        elif t == "cmd":
            out = await self.command(msg.get("name"), msg.get("args") or {})
            c.send({"t": "cmd_result", **out})
        elif t == "ping":
            c.send({"t": "pong", "ts": msg.get("ts")})

    def resolve(self, msg):
        rid = msg.get("req_id")
        base = {"t": "resolved", "req_id": rid}
        if not self.lex:
            return base
        try:
            r = self.lex.resolve(msg.get("sentence", ""), int(msg.get("word_start", 0)), int(msg.get("word_end", 0)))
        except Exception:
            log.exception("resolve failed")
            r = None
        self.stats["resolves"] += 1
        if not r or (r.low_conf and not self.cfg["display"]["show_low_confidence"]):
            return base
        if self.cfg["debug"]["log_text"]:
            log.info("resolve %r -> %r", msg.get("sentence", "")[msg.get("word_start", 0):msg.get("word_end", 0)], r.english)
        return {**base, "english": r.english, "mode_hint": r.mode_hint,
                "confidence": r.confidence, "low_conf": r.low_conf}

    # ------------------------------------------------------------------ hold
    def set_hold(self, down: bool, source="global"):
        if down == self.global_held:
            return
        self.global_held = down
        self.hold_seq += 1
        self.broadcast({"t": "hold", "state": "down" if down else "up", "seq": self.hold_seq, "source": "global"})
        if down:
            self.hold_started = time.monotonic()
            if self.desktop_task is None or self.desktop_task.done():
                self.desktop_task = asyncio.create_task(self.desktop_loop(self.hold_seq))
        else:
            self.hide_all()

    def hide_all(self):
        self.overlay_items.clear()
        ov = self.overlay()
        if ov:
            ov.send({"t": "hide_all"})

    def cancel(self, why):
        if self.global_held:
            log.debug("cancel: %s", why)
            self.set_hold(False)

    def _hypr_event(self, name, data):
        if name in ("workspace", "workspacev2", "focusedmon", "focusedmonv2"):
            self.index_dirty = True
            if self.global_held and name.startswith("workspace"):
                self.cancel("workspace change")
        elif name in ("openwindow", "closewindow", "movewindow", "movewindowv2", "changefloatingmode",
                      "fullscreen", "activewindowv2", "windowtitlev2", "resizewindow"):
            self.index_dirty = True

    async def _heartbeat(self):
        while True:
            await asyncio.sleep(0.1)
            if self.global_held and time.monotonic() - self.hold_started > self.cfg["input"]["max_hold_s"]:
                self.cancel("max hold")
            if self.overlay_items or self.global_held:
                ov = self.overlay()
                if ov:
                    ov.send({"t": "heartbeat"})

    # ------------------------------------------------------------------ desktop
    async def desktop_loop(self, seq):
        loop = asyncio.get_running_loop()
        prov = self.provider
        hz = max(30, min(240, self.cfg["input"]["pointer_poll_hz"] or 120))
        period = 1.0 / hz
        pcfg = self.cfg["providers"]
        try:
            idx = await loop.run_in_executor(None, hypr.WindowIndex)
        except Exception as e:
            log.warning("hyprland ipc: %s", e)
            return
        self.index_dirty = False
        last_pos = None
        cur = None          # dict(key, id, rect, sticky)
        line_cache = {}
        while self.global_held and self.hold_seq == seq:
            t0 = time.monotonic()
            try:
                x, y = hypr.cursor_pos()
            except Exception:
                await asyncio.sleep(0.05)
                continue
            moved = last_pos is None or abs(x - last_pos[0]) >= 1.5 or abs(y - last_pos[1]) >= 1.5
            if self.index_dirty:
                try:
                    idx = await loop.run_in_executor(None, hypr.WindowIndex)
                except Exception:
                    pass
                self.index_dirty = False
                moved = True
            if moved:
                last_pos = (x, y)
                await self._desktop_step(idx, x, y, prov, pcfg, line_cache, cur_ref := [cur])
                cur = cur_ref[0]
            dt = time.monotonic() - t0
            await asyncio.sleep(max(0.0, period - dt))
        # leaving: everything hidden by set_hold(False)

    async def _desktop_step(self, idx, x, y, prov, pcfg, line_cache, cur_ref):
        t_step = time.monotonic()
        cur = cur_ref[0]
        ov = self.overlay()
        if cur and _inside(cur["sticky"], x, y, 2):
            return
        win = idx.window_at(x, y)
        if (win is None or prov is None or hypr.class_matches(win.get("class", ""), pcfg["browser_classes"])):
            self._hide_cur(cur_ref)
            return
        loop = asyncio.get_running_loop()
        try:
            tgt = await asyncio.wait_for(loop.run_in_executor(self.atspi_pool, prov.hit_test, win, x, y),
                                         timeout=pcfg["atspi_timeout_ms"] / 1000 * 3)
        except Exception as e:
            log.debug("atspi hit-test: %s", e)
            tgt = None
        if not self.global_held:
            return
        if tgt is None:
            self._hide_cur(cur_ref)
            return
        if cur and cur["key"] == tgt.key:
            return
        r = self.lex.resolve(tgt.sentence, tgt.ws, tgt.we) if self.lex else None
        if not r or (r.low_conf and not self.cfg["display"]["show_low_confidence"]):
            self._hide_cur(cur_ref)
            return
        self.target_id += 1
        tid = self.target_id
        rx, ry, rw, rh = tgt.rect
        lk = (win.get("address"), round(ry), round(rh))
        colors = line_cache.get(lk)
        if colors is None:
            from .desktop import sample_colors
            # capture before our own overlay can be in the sampled ring
            if cur:
                self._hide_cur(cur_ref, fade=False)
                cur = None
                await asyncio.sleep(0.018)
            try:
                colors = await loop.run_in_executor(None, sample_colors, tgt.rect)
            except Exception as e:
                log.debug("capture failed: %s", e)
                colors = None
            colors = colors or {"bg": "#ffffff", "fg": "#000000"}
            line_cache[lk] = colors
        if not self.global_held:
            return
        mon = idx.monitor_at(rx + rw / 2, ry + rh / 2) or {}
        msg = {"t": "show", "target_id": tid, "monitor": mon.get("name"),
               "word": {"x": rx, "y": ry, "w": rw, "h": rh},
               "text": r.english, "mode_hint": r.mode_hint, "font": tgt.font,
               "fg": colors["fg"], "bg": colors["bg"], "fade_ms": self._fade("in"),
               "fade_out_ms": self._fade("out"),
               "wide_single_word": self.cfg["display"]["wide_single_word"],
               "min_x_scale": self.cfg["display"]["min_x_scale"],
               "underline": self.cfg["display"]["above_line_underline"],
               "space_after": tgt.extra.get("space_after", True)}
        if cur:
            self._hide_cur(cur_ref)
        if ov:
            ov.send(msg)
        self.stats["desktop_shows"] += 1
        self.stats["last_desktop_ms"] = round((time.monotonic() - t_step) * 1000, 1)
        if self.cfg["debug"]["log_text"]:
            log.info("desktop %r -> %r", tgt.word, r.english)
        sticky = (rx, ry, rw, rh)
        self.overlay_items[tid] = {"rect": sticky, "text": r.english}
        cur_ref[0] = {"key": tgt.key, "id": tid, "sticky": sticky}

    def _fade(self, which):
        d = self.cfg["display"]
        if d["reduce_motion"]:
            return 0
        return d["fade_in_ms"] if which == "in" else d["fade_out_ms"]

    def _hide_cur(self, cur_ref, fade=True):
        cur = cur_ref[0]
        if not cur:
            return
        ov = self.overlay()
        if ov:
            ov.send({"t": "hide", "target_id": cur["id"], "fade_ms": self._fade("out") if fade else 0})
        self.overlay_items.pop(cur["id"], None)
        cur_ref[0] = None

    # ------------------------------------------------------------------ commands
    async def command(self, name, args):
        if name == "status":
            roles = {}
            for c in self.clients:
                roles[c.role] = roles.get(c.role, 0) + 1
            from . import immersion_ctl
            return {"ok": True, "data": {
                "version": __version__, "uptime_s": round(time.time() - self.started),
                "lexicon": self.lex.build_id if self.lex else self.lex_error,
                "hold": self.global_held, "clients": roles,
                "atspi": self.provider is not None, "stats": self.stats,
                "immersion": immersion_ctl.state().get("state", "off"),
                "hold_key": self.cfg["input"]["hold_key"]}}
        if name == "reload":
            await self.reload()
            return {"ok": True, "output": "reloaded"}
        if name == "lookup":
            if not self.lex:
                return {"ok": False, "output": self.lex_error}
            s, ws, we = args["sentence"], args["word_start"], args["word_end"]
            r = self.lex.resolve(s, ws, we, debug=True)
            return {"ok": True, "data": r.__dict__ if r else None}
        if name == "show_test":
            ov = self.overlay()
            if not ov:
                return {"ok": False, "output": "overlay not connected"}
            self.target_id += 1
            msg = {"t": "show", "target_id": self.target_id, "fade_ms": self._fade("in"),
                   "fade_out_ms": self._fade("out"), "min_x_scale": 0.8, "wide_single_word": "above",
                   "underline": True, "space_after": True, **args}
            ov.send(msg)
            self.overlay_items[self.target_id] = {"rect": tuple(args["word"].values()), "text": args.get("text")}
            self.hold_started = time.monotonic()
            return {"ok": True, "output": str(self.target_id)}
        if name == "hide_test":
            self.hide_all()
            return {"ok": True}
        if name == "overlay_state":
            return {"ok": True, "data": {str(k): v for k, v in self.overlay_items.items()}}
        if name in ("on", "off"):
            from . import immersion_ctl
            res = await asyncio.get_running_loop().run_in_executor(None, getattr(immersion_ctl, "turn_" + name), self.cfg)
            self.broadcast({"t": "config", "config": cfgmod.client_subset(self.cfg),
                            "immersion": immersion_ctl.state().get("state", "off")}, roles=("browser",))
            return res
        return {"ok": False, "output": f"unknown command {name}"}


def _immersion_state():
    from . import immersion_ctl
    return immersion_ctl.state().get("state", "off")


def _inside(r, x, y, pad=0):
    rx, ry, rw, rh = r
    return rx - pad <= x <= rx + rw + pad and ry - pad <= y <= ry + rh + pad


def main():
    logging.basicConfig(level=os.environ.get("IMMERSION_LOG", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(Daemon().run())
