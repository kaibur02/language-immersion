"""Desktop recognition: AT-SPI text under the pointer + screen sampling for colours.

All AT-SPI calls run on one worker thread (libatspi is synchronous). Geometry:
global = window.at + AT-SPI WINDOW coords + calibration offset (Wayland apps do not
know their screen position, so AT-SPI SCREEN coords are useless here).
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass, field

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

from .text import TOKEN_RE  # noqa: E402

W = Atspi.CoordType.WINDOW
SENT_END = re.compile(r"[.!?…]+[\"'”»)]*\s+|\n+")


@dataclass
class _Rect:
    x: int
    y: int
    width: int
    height: int


@dataclass
class Target:
    word: str
    sentence: str
    ws: int
    we: int
    rect: tuple            # global logical (x, y, w, h)
    font: dict
    key: tuple             # identity: (pid, accessible path hash, abs start, abs end)
    toolkit: str = ""
    extra: dict = field(default_factory=dict)


def set_a11y_enabled(on: bool) -> bool | None:
    """Toggle org.a11y.Status.IsEnabled; returns previous value."""
    try:
        out = subprocess.run(["busctl", "--user", "get-property", "org.a11y.Bus", "/org/a11y/bus",
                              "org.a11y.Status", "IsEnabled"], capture_output=True, text=True, timeout=2)
        prev = out.stdout.strip().endswith("true")
        subprocess.run(["busctl", "--user", "set-property", "org.a11y.Bus", "/org/a11y/bus",
                        "org.a11y.Status", "IsEnabled", "b", "true" if on else "false"],
                       capture_output=True, timeout=2)
        return prev
    except Exception:
        return None


class AtspiProvider:
    def __init__(self, calibration: dict | None = None):
        self.apps = {}          # pid -> accessible app
        self.calibration = calibration or {}
        try:
            Atspi.set_timeout(80, 2000)
        except Exception:
            pass

    def _app_for_pid(self, pid: int):
        app = self.apps.get(pid)
        if app is not None:
            try:
                app.get_child_count()
                return app
            except Exception:
                self.apps.pop(pid, None)
        desk = Atspi.get_desktop(0)
        found = None
        for i in range(desk.get_child_count()):
            a = desk.get_child_at_index(i)
            if not a:
                continue
            try:
                p = a.get_process_id()
            except Exception:
                continue
            self.apps[p] = a
            if p == pid:
                found = a
        return found

    def _frame(self, app, win_w, win_h):
        best, best_score = None, None
        for i in range(app.get_child_count()):
            f = app.get_child_at_index(i)
            if not f:
                continue
            try:
                comp = f.get_component_iface()
                if not comp:
                    continue
                e = comp.get_extents(W)
                st = f.get_state_set()
                if not st.contains(Atspi.StateType.SHOWING) and not st.contains(Atspi.StateType.VISIBLE):
                    continue
                score = abs(e.width - win_w) + abs(e.height - win_h)
                if score > 80:
                    continue
                score -= 50 if st.contains(Atspi.StateType.ACTIVE) else 0
                if best_score is None or score < best_score:
                    best, best_score = f, score
            except Exception:
                continue
        return best

    def hit_test(self, window: dict, gx: float, gy: float):
        pid = window.get("pid")
        app = self._app_for_pid(pid)
        if app is None:
            return None
        toolkit = ""
        try:
            toolkit = app.get_toolkit_name() or ""
        except Exception:
            pass
        ax, ay = window["at"]
        ww, wh = window["size"]
        frame = self._frame(app, ww, wh)
        if frame is None:
            return None
        dx, dy = self.calibration.get(toolkit.upper(), (0.0, 0.0))
        px, py = int(round(gx - ax - dx)), int(round(gy - ay - dy))
        acc, path = frame, []
        txt = None
        for _ in range(32):
            comp = acc.get_component_iface()
            if not comp:
                break
            child = comp.get_accessible_at_point(px, py, W)
            if not child or child == acc:
                break
            try:
                path.append(child.get_index_in_parent())
            except Exception:
                path.append(-1)
            acc = child
            t = acc.get_text_iface()
            if t is not None and acc.get_child_count() == 0:
                txt = t
                break
        if txt is None:
            txt = acc.get_text_iface()
            if txt is None:
                return None
        role = acc.get_role()
        st = acc.get_state_set()
        if role == Atspi.Role.PASSWORD_TEXT or st.contains(Atspi.StateType.EDITABLE):
            return None
        off = txt.get_offset_at_point(px, py, W)
        if off is None or off < 0:
            return None
        n = txt.get_character_count()
        lo, hi = max(0, off - 300), min(n, off + 300)
        chunk = Atspi.Text.get_text(txt, lo, hi) or ""
        rel = off - lo
        word = None
        for m in TOKEN_RE.finditer(chunk):
            # GTK returns the nearest caret position, so over the right half of a
            # word's last letter the offset is the word's end: accept rel == end too
            # (the final pointer-inside-box check rejects the space after the word).
            if m.start() <= rel < m.end() or (rel == m.end() and word is None):
                word = m
                if rel < m.end():
                    break
        if not word or not any(c.isalpha() for c in word.group()):
            return None
        ws_abs, we_abs = lo + word.start(), lo + word.end()
        font = self._font(txt, off, None, toolkit)
        prev_char = chunk[word.start() - 1] if word.start() > 0 else ("\n" if lo == 0 else " ")
        r = self._word_box(txt, ws_abs, we_abs, px, py, word.group(), prev_char, font)
        if r is None:
            return None
        if font.get("px_guess"):
            font["px"] = round(r.height / 1.25, 2)
        font.pop("px_guess", None)
        # the caret API returns the nearest offset even over blank space
        if not (r.x - 2 <= px <= r.x + r.width + 2 and r.y - 2 <= py <= r.y + r.height + 2):
            return None
        # sentence around the word
        s0 = 0
        for m in SENT_END.finditer(chunk, 0, word.start()):
            s0 = m.end()
        m2 = SENT_END.search(chunk, word.end())
        s1 = m2.start() + len(m2.group().rstrip()) if m2 else len(chunk)
        sentence = chunk[s0:s1]
        gxr = ax + dx + r.x
        gyr = ay + dy + r.y
        key = (pid, tuple(path), ws_abs, we_abs)
        after = chunk[word.end():word.end() + 1]
        return Target(word.group(), sentence, word.start() - s0, word.end() - s0,
                      (gxr, gyr, r.width, r.height), font, key, toolkit,
                      {"space_after": after in (" ", "\u00a0")})

    @staticmethod
    def _word_box(txt, ws, we, px, py, word_text, prev_char, font):
        """Word rectangle in WINDOW coords.

        GetRangeExtents is unreliable (GTK4 4.24 ignores line breaks and reports narrow,
        shifted boxes), so edges come from binary search on GetOffsetAtPoint (~40 calls,
        ~4 ms). Toolkits differ in what that returns: the character under the point, or
        (GTK) the nearest caret position, whose switch points lie half a character
        early. The measured switch-to-switch distance tells which one applies; Pango
        widths then turn switch points into exact glyph edges.
        """
        def off(x, y):
            try:
                return txt.get_offset_at_point(int(x), int(y), W)
            except Exception:
                return -1

        def edge(lo_x, hi_x, pred):  # smallest x in [lo_x, hi_x] with pred(x) true
            while hi_x - lo_x > 1:
                mid = (lo_x + hi_x) // 2
                if pred(mid):
                    hi_x = mid
                else:
                    lo_x = mid
            return hi_x

        o = off(px, py)
        if not (ws <= o <= we):
            return None
        span = 800
        s_l = edge(px - span, px, lambda x: off(x, py) >= ws)
        s_r = edge(px - 2, px + span, lambda x: off(x, py) >= we or off(x, py) < 0)
        lost_l, lost_r = s_l <= px - span + 1, s_r >= px + span - 1
        w_word = measure_word(word_text, font)
        line_start = prev_char in ("\n", "\r", "\u2028") or lost_l or off(s_l - 1, py) < 0
        if w_word is None:
            if lost_l or lost_r:
                return None
            left, right = s_l, s_r
        else:
            w_last = measure_word(word_text[-1], font) or 0
            w_prev = 0 if line_start else (measure_word(prev_char, font) or 0)
            measured = s_r - s_l
            caret_pred = w_word - w_last / 2 + w_prev / 2
            caret = not (lost_l or lost_r) and abs(measured - caret_pred) < abs(measured - w_word)
            if lost_l and lost_r:
                return None
            if lost_l:   # first word of a line whose margin we could not see
                right = s_r + (w_last / 2 if caret else 0)
                left = right - w_word
            else:
                left = s_l + (w_prev / 2 if caret and not line_start else 0)
                right = left + w_word
        cx = (left + right) // 2
        top = edge(py - 200, py, lambda y: off(cx, y) >= ws)
        bottom = edge(py, py + 200, lambda y: off(cx, y) >= we or off(cx, y) < 0)
        h = bottom - top
        if right - left < 2 or h < 4:
            return None
        return _Rect(round(left, 1), top, round(right - left, 1), h)

    @staticmethod
    def _font(txt, off, rect, toolkit):
        family, px, weight, italic = "sans-serif", None, 400, False
        try:
            attrs, _s, _e = txt.get_attribute_run(off, True)
        except Exception:
            attrs = {}
        attrs = attrs or {}
        family = attrs.get("family-name") or attrs.get("font-family") or family
        size = attrs.get("size") or attrs.get("font-size")
        if size:
            m = re.match(r"([\d.]+)\s*(pt|px)?", str(size))
            if m:
                v = float(m.group(1))
                unit = m.group(2) or ("px" if toolkit.upper() == "GTK" else "pt")
                px = v * 96 / 72 if unit == "pt" else v
        guess = False
        if not px or px < 4 or px > 200:
            px, guess = 16.0, True
        w = attrs.get("weight") or attrs.get("font-weight")
        if w:
            try:
                weight = int(float(w))
            except ValueError:
                weight = 700 if "bold" in str(w).lower() else 400
        italic = (attrs.get("style") or attrs.get("font-style") or "normal") in ("italic", "oblique")
        out = {"family": family, "px": round(px, 2), "weight": weight, "italic": italic}
        if guess:
            out["px_guess"] = True
        return out


_PANGO = None


def measure_word(text: str, font: dict):
    """Advance width of `text` in px with Pango (what GTK renders with)."""
    global _PANGO
    try:
        if _PANGO is None:
            gi.require_version("Pango", "1.0")
            gi.require_version("PangoCairo", "1.0")
            import cairo
            from gi.repository import Pango, PangoCairo
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 4, 4)
            lay = PangoCairo.create_layout(cairo.Context(surf))
            _PANGO = (Pango, lay)
        Pango, lay = _PANGO
        fd = Pango.FontDescription()
        fd.set_family(font.get("family") or "sans-serif")
        fd.set_absolute_size(float(font.get("px", 16)) * Pango.SCALE)
        fd.set_weight(Pango.Weight(int(font.get("weight", 400))))
        if font.get("italic"):
            fd.set_style(Pango.Style.ITALIC)
        lay.set_font_description(fd)
        lay.set_text(text, -1)
        return lay.get_pixel_size()[0]
    except Exception:
        return None


# --- screen sampling ------------------------------------------------------------
def capture(x, y, w, h):
    """Return (width, height, bytes RGB) for a global logical region via grim."""
    x, y, w, h = int(x), int(y), max(1, int(w)), max(1, int(h))
    out = subprocess.run(["grim", "-g", f"{x},{y} {w}x{h}", "-t", "ppm", "-"],
                         capture_output=True, timeout=1.0)
    data = out.stdout
    if not data.startswith(b"P6"):
        return None
    # header: P6\n<w> <h>\n255\n
    parts = data.split(b"\n", 3)
    pw, ph = map(int, parts[1].split())
    return pw, ph, parts[3]


def _px(img, x, y):
    pw, ph, b = img
    x = min(max(0, x), pw - 1)
    y = min(max(0, y), ph - 1)
    i = (y * pw + x) * 3
    return b[i], b[i + 1], b[i + 2]


def sample_colors(rect, pad=3):
    """Median background on a ring around rect + highest-contrast text colour inside."""
    x, y, w, h = rect
    t = time.perf_counter()
    img = capture(x - pad, y - pad, w + 2 * pad, h + 2 * pad)
    if not img:
        return None
    pw, ph, _ = img
    sx = pw / (w + 2 * pad)
    sy = ph / (h + 2 * pad)
    ring = []
    for i in range(pw):
        ring.append(_px(img, i, 0))
        ring.append(_px(img, i, ph - 1))
    for j in range(ph):
        ring.append(_px(img, 0, j))
        ring.append(_px(img, pw - 1, j))
    ring.sort(key=lambda c: c[0] * 3 + c[1] * 6 + c[2])
    bg = ring[len(ring) // 2]

    def lum(c):
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    lb = lum(bg)
    best, bd = None, -1
    x0, y0 = int(pad * sx), int(pad * sy)
    x1, y1 = pw - int(pad * sx), ph - int(pad * sy)
    stepx = max(1, (x1 - x0) // 60)
    stepy = max(1, (y1 - y0) // 20)
    cands = []
    for yy in range(y0, y1, stepy):
        for xx in range(x0, x1, stepx):
            c = _px(img, xx, yy)
            d = abs(lum(c) - lb)
            cands.append((d, c))
            if d > bd:
                best, bd = c, d
    # use the 90th percentile contrast pixel (antialiasing makes the max noisy)
    cands.sort()
    fg = cands[int(len(cands) * 0.97)][1] if cands else (0, 0, 0)
    if bd < 40:
        fg = (0, 0, 0) if lb > 128 else (255, 255, 255)
    return {"bg": "#%02x%02x%02x" % bg, "fg": "#%02x%02x%02x" % fg, "ms": round((time.perf_counter() - t) * 1000, 1)}
