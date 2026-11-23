// Language immersion — content script (runs in every frame).
// Hold the key, point at a Serbian word: its English equivalent is drawn over it in a
// pointer-transparent layer. The page itself is never modified (only our own host
// element is added), so "restore" is simply removing the layer.
(() => {
  "use strict";
  if (window.__languageImmersion) return;
  window.__languageImmersion = true;

  const api = globalThis.browser ?? globalThis.chrome;
  const HOST_TAG = "immersion-layer";
  const SKIP_SEL = "input,textarea,select,[contenteditable]:not([contenteditable=false]),script,style,noscript";
  const CODE_SEL = "code,pre,kbd,samp";
  const LETTER = /\p{L}/u;

  let cfg = {
    input: { hold_key_dom: "AltLeft", in_page_key: true, max_hold_s: 60 },
    display: { fade_in_ms: 160, fade_out_ms: 120, reduce_motion: false, wide_single_word: "above",
               min_x_scale: 0.8, above_line_underline: true, skip_code_elements: true },
  };

  // ---------------------------------------------------------------- state
  let globalDown = false;      // from the daemon (Hyprland key)
  let pageDown = false;        // from this tab's own key events
  let cancelled = false;       // a cancel happened; wait for a fresh press
  let ownsPointer = false;
  let px = -1, py = -1;
  let lastHitX = -1e9, lastHitY = -1e9;
  let rafPending = false;
  let targetSeq = 0;
  let current = null;          // {id, node info, range, rects, item}
  let holdTimer = 0;
  const reduceMotion = () => cfg.display.reduce_motion || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const held = () => (globalDown || pageDown) && !cancelled;

  // ---------------------------------------------------------------- layer host
  let host = null, shadow = null, layer = null;
  function ensureHost() {
    if (host && host.isConnected) return;
    host = document.createElement(HOST_TAG);
    shadow = host.attachShadow({ mode: "closed" });
    const style = document.createElement("style");
    style.textContent = `
      :host { all: initial !important; position: fixed !important; inset: 0 !important;
              width: 100vw !important; height: 100vh !important; margin: 0 !important; padding: 0 !important;
              border: 0 !important; background: transparent !important; overflow: visible !important;
              pointer-events: none !important; z-index: 2147483647 !important; contain: strict;
              display: block !important; color-scheme: normal; }
      .item { position: absolute; left: 0; top: 0; opacity: 0; will-change: opacity, transform;
              transition-property: opacity, transform; transition-timing-function: cubic-bezier(.2,.7,.2,1); }
      .item.on { opacity: 1; transform: none !important; }
      .plate { position: absolute; }
      .text { position: absolute; white-space: pre; display: block; transform-origin: 0 0;
              font-kerning: normal; margin: 0; padding: 0; border: 0; }
      .ul { position: absolute; height: 1px; opacity: .45; }
      .measure { position: absolute; left: -10000px; top: 0; visibility: hidden; white-space: pre; }
    `;
    shadow.appendChild(style);
    layer = document.createElement("div");
    shadow.appendChild(layer);
    host.setAttribute("popover", "manual");
    const parent = document.fullscreenElement || document.documentElement;
    parent.appendChild(host);
    try { host.showPopover(); } catch (_) { /* popover unsupported: z-index still applies */ }
  }
  // keep the host alive if a page removes it, and in the top layer above dialogs
  new MutationObserver(() => {
    if (host && current && !host.isConnected) {
      host = null; ensureHost();
      if (current && current.item) layer.appendChild(current.item);
    }
  }).observe(document.documentElement, { childList: true });
  document.addEventListener("fullscreenchange", () => { hideAll(); if (host) { host.remove(); host = null; } });

  // ---------------------------------------------------------------- hit-test
  function caretAt(x, y) {
    if (document.caretPositionFromPoint) {
      const p = document.caretPositionFromPoint(x, y);
      if (p && p.offsetNode) return { node: p.offsetNode, offset: p.offset };
    }
    if (document.caretRangeFromPoint) {
      const r = document.caretRangeFromPoint(x, y);
      if (r) return { node: r.startContainer, offset: r.startOffset };
    }
    return null;
  }

  function isBlock(el) {
    const d = getComputedStyle(el).display;
    return !d.startsWith("inline") && d !== "contents";
  }

  function skipped(el) {
    if (!el || !el.closest) return true;
    if (el.closest(SKIP_SEL) || el.closest(HOST_TAG)) return true;
    if (el.isContentEditable) return true;
    if (cfg.display.skip_code_elements && el.closest(CODE_SEL)) return true;
    if (el.closest("svg")) return true;
    return false;
  }

  const segWord = new Intl.Segmenter("sr-Latn", { granularity: "word" });
  const segSent = new Intl.Segmenter("sr-Latn", { granularity: "sentence" });

  function hitTest(x, y) {
    const c = caretAt(x, y);
    if (!c || c.node.nodeType !== Node.TEXT_NODE) return null;
    const textNode = c.node;
    const el = textNode.parentElement;
    if (skipped(el)) return null;
    // block-level text around the hit, with a node/offset map (words may span inline tags)
    let block = el;
    while (block.parentElement && !isBlock(block) && block !== document.body) block = block.parentElement;
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        const p = n.parentElement;
        if (!p || p.closest("script,style,noscript," + HOST_TAG)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      },
    });
    const map = [];
    let text = "", hitPos = -1;
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (n === textNode) hitPos = text.length + c.offset;
      map.push([n, text.length, n.data.length]);
      text += n.data;
      if (text.length > 20000) break;
    }
    if (hitPos < 0) return null;
    // window of ~4000 chars around the hit
    const w0 = Math.max(0, hitPos - 2000), w1 = Math.min(text.length, hitPos + 2000);
    const win = text.slice(w0, w1);
    const rel = hitPos - w0;
    let word = null;
    for (const s of segWord.segment(win)) {
      if (s.index <= rel && rel <= s.index + s.segment.length) {
        if (s.isWordLike && LETTER.test(s.segment) && (rel < s.index + s.segment.length || !word)) {
          word = s;
          if (rel < s.index + s.segment.length) break;
        }
      }
    }
    if (!word) return null;
    const ws = w0 + word.index, we = ws + word.segment.length;
    const range = rangeFor(map, ws, we);
    if (!range) return null;
    const rects = mergeLineRects([...range.getClientRects()].filter(r => r.width > 0 && r.height > 0));
    const hitRect = rects.find(r => x >= r.left - 1 && x <= r.right + 1 && y >= r.top - 1 && y <= r.bottom + 1);
    if (!hitRect) return null;
    // sentence containing the word (≤ 400 chars, centred on the word)
    let sent = null;
    for (const s of segSent.segment(win)) {
      if (s.index <= word.index && word.index < s.index + s.segment.length) { sent = s; break; }
    }
    let sStart = sent ? w0 + sent.index : ws, sEnd = sent ? sStart + sent.segment.length : we;
    if (sEnd - sStart > 400) { sStart = Math.max(sStart, ws - 200); sEnd = Math.min(sEnd, we + 200); }
    const sentence = text.slice(sStart, sEnd);
    // UTF-16 -> code-point offsets (the daemon counts Unicode scalars)
    const cp = s => [...s].length;
    const wordStart = cp(text.slice(sStart, ws));
    const wordEnd = wordStart + cp(text.slice(ws, we));
    const nextChar = text[we] || "";
    return {
      key: `${ws}:${we}:${word.segment}`, block, range, rects, hitRect, word: word.segment,
      sentence, wordStart, wordEnd, styleEl: map.find(m => m[1] <= ws && ws < m[1] + m[2])?.[0].parentElement || el,
      spaceAfter: nextChar === " " || nextChar === " ",
    };
  }

  // A word split across inline tags (<b>ku</b>ća) yields one rect per node: join the
  // pieces that sit on the same line so it still counts as a single fragment.
  function mergeLineRects(rs) {
    const out = [];
    for (const r of rs) {
      const last = out[out.length - 1];
      if (last && Math.abs(r.top - last.top) < 2 && Math.abs(r.bottom - last.bottom) < 2 && r.left <= last.right + 1) {
        const left = Math.min(last.left, r.left), right = Math.max(last.right, r.right);
        out[out.length - 1] = new DOMRect(left, Math.min(last.top, r.top), right - left, Math.max(last.bottom, r.bottom) - Math.min(last.top, r.top));
      } else out.push(r);
    }
    return out;
  }

  function rangeFor(map, a, b) {
    const r = document.createRange();
    let started = false;
    for (const [n, start, len] of map) {
      if (!started && a >= start && a <= start + len) { r.setStart(n, a - start); started = true; }
      if (started && b >= start && b <= start + len) { r.setEnd(n, b - start); return r; }
    }
    return null;
  }

  // ---------------------------------------------------------------- style + colour
  function parseColor(s) {
    const m = s && s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  }
  const over = (top, bot) => {
    const a = top.a + bot.a * (1 - top.a);
    if (a === 0) return { r: 0, g: 0, b: 0, a: 0 };
    return { r: (top.r * top.a + bot.r * bot.a * (1 - top.a)) / a,
             g: (top.g * top.a + bot.g * bot.a * (1 - top.a)) / a,
             b: (top.b * top.a + bot.b * bot.a * (1 - top.a)) / a, a };
  };
  const css = c => `rgb(${Math.round(c.r)} ${Math.round(c.g)} ${Math.round(c.b)})`;

  function canvasColor() {
    const scheme = getComputedStyle(document.documentElement).colorScheme || "";
    const dark = scheme.includes("dark") && (!scheme.includes("light") || matchMedia("(prefers-color-scheme: dark)").matches);
    return dark ? { r: 18, g: 18, b: 18, a: 1 } : { r: 255, g: 255, b: 255, a: 1 };
  }

  // Composite background colours from the element up to the root.
  function backgroundAt(el) {
    const layers = [];
    let complex = false;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement || (e.getRootNode && e.getRootNode().host)) {
      const cs = getComputedStyle(e);
      const c = parseColor(cs.backgroundColor);
      if (cs.backgroundImage !== "none" && !cs.backgroundImage.startsWith("linear-gradient(transparent")) complex = true;
      if ((cs.backdropFilter && cs.backdropFilter !== "none") || cs.mixBlendMode !== "normal" || Number(cs.opacity) < 1) complex = true;
      if (c && c.a > 0) {
        layers.push(c);
        if (c.a >= 0.999) break;
      }
    }
    let col = { r: 0, g: 0, b: 0, a: 0 };
    for (const l of layers) col = over(col, l); // top-down: col is above l
    if (col.a < 0.999) col = over(col, canvasColor());
    return { color: col, complex };
  }

  // Complex backgrounds (images, gradients): sample a ring around the word from a
  // screenshot of the tab (cached per hold, ≤ 2/s because Chromium rate-limits it).
  let shot = null, shotAt = 0, shotPending = null;
  async function screenshot() {
    if (shot && performance.now() - shotAt < 1500) return shot;
    if (shotPending) return shotPending;
    shotPending = (async () => {
      try {
        const res = await api.runtime.sendMessage({ type: "capture" });
        if (!res || !res.dataUrl) return null;
        const img = new Image();
        img.src = res.dataUrl;
        await img.decode();
        const c = new OffscreenCanvas(img.width, img.height);
        const ctx = c.getContext("2d", { willReadFrequently: true });
        ctx.drawImage(img, 0, 0);
        shot = { ctx, scale: img.width / innerWidth };
        shotAt = performance.now();
        return shot;
      } catch (_) { return null; } finally { shotPending = null; }
    })();
    return shotPending;
  }
  function ringMedian(s, r) {
    const k = s.scale, pts = [];
    const x0 = Math.max(0, Math.floor((r.left - 2) * k)), x1 = Math.ceil((r.right + 2) * k);
    const y0 = Math.max(0, Math.floor((r.top - 2) * k)), y1 = Math.ceil((r.bottom + 2) * k);
    const d = s.ctx.getImageData(x0, y0, Math.max(1, x1 - x0), Math.max(1, y1 - y0)).data;
    const w = Math.max(1, x1 - x0), h = Math.max(1, y1 - y0);
    const at = (x, y) => { const i = (y * w + x) * 4; return [d[i], d[i + 1], d[i + 2]]; };
    for (let x = 0; x < w; x++) { pts.push(at(x, 0), at(x, h - 1)); }
    for (let y = 0; y < h; y++) { pts.push(at(0, y), at(w - 1, y)); }
    pts.sort((a, b) => (a[0] * 3 + a[1] * 6 + a[2]) - (b[0] * 3 + b[1] * 6 + b[2]));
    const m = pts[pts.length >> 1];
    return { r: m[0], g: m[1], b: m[2], a: 1 };
  }

  // ---------------------------------------------------------------- rendering
  function hideItem(t, instant) {
    if (!t || !t.item) return;
    const el = t.item;
    t.item = null;
    if (instant || reduceMotion()) { el.remove(); return; }
    el.style.transitionDuration = cfg.display.fade_out_ms + "ms";
    el.classList.remove("on");
    setTimeout(() => el.remove(), cfg.display.fade_out_ms + 30);
  }

  function hideAll(instant = true) {
    if (current) { hideItem(current, instant); current = null; }
    if (layer) for (const el of [...layer.children]) el.remove();
    watchOff();
  }

  const FONT_PROPS = ["fontFamily", "fontSize", "fontWeight", "fontStyle", "fontStretch", "fontVariant",
    "fontFeatureSettings", "fontVariationSettings", "letterSpacing", "wordSpacing", "textTransform",
    "color", "webkitTextFillColor", "textShadow", "textDecorationLine", "textDecorationColor",
    "textDecorationStyle", "textDecorationThickness", "textUnderlineOffset", "direction", "fontOpticalSizing",
    "fontSynthesis", "fontKerning", "webkitFontSmoothing"];

  function styledSpan(cs, text) {
    const s = document.createElement("span");
    s.className = "text";
    for (const p of FONT_PROPS) if (cs[p]) s.style[p] = cs[p];
    s.textContent = text;
    return s;
  }

  async function render(t, english) {
    ensureHost();
    const cs = getComputedStyle(t.styleEl);
    const item = document.createElement("div");
    item.className = "item";
    const rects = t.rects;
    const frag = t.hitRect;
    const single = !/\s/.test(english.trim());
    // measure the English with the page's own font
    const meas = styledSpan(cs, english);
    meas.classList.add("measure");
    meas.style.position = "absolute";
    layer.appendChild(meas);
    const wEn = meas.getBoundingClientRect().width;
    meas.remove();
    let spaceW = 0;
    if (t.spaceAfter) {
      const sp = styledSpan(cs, " ");
      sp.classList.add("measure");
      layer.appendChild(sp);
      spaceW = sp.getBoundingClientRect().width;
      sp.remove();
    }
    // English may run into the following space, but keeps most of it so words never touch
    const avail = frag.width + spaceW * 0.2;
    let mode = "above", xScale = 1;
    if (single && rects.length === 1) {
      if (wEn <= avail) mode = "in_place";
      else if (wEn * cfg.display.min_x_scale <= avail) { mode = "in_place"; xScale = avail / wEn; }
      else if (cfg.display.wide_single_word === "overflow") { mode = "in_place"; xScale = cfg.display.min_x_scale; }
    }
    // background
    let bg = backgroundAt(t.styleEl);
    let bgColor = bg.color;
    if (bg.complex) {
      const s = await screenshot();
      if (s) bgColor = ringMedian(s, frag);
      if (!current || current.id !== t.id) return;
    }
    const text = styledSpan(cs, english);
    const lineH = frag.height;
    if (mode === "in_place") {
      const plate = document.createElement("div");
      plate.className = "plate";
      Object.assign(plate.style, {
        left: frag.left - 0.5 + "px", top: frag.top + "px",
        width: Math.max(frag.width, wEn * xScale) + 1 + "px", height: frag.height + "px",
        background: css(bgColor),
      });
      Object.assign(text.style, {
        left: frag.left + "px", top: frag.top + "px", height: lineH + "px", lineHeight: lineH + "px",
        transform: xScale < 1 ? `scaleX(${xScale})` : "",
      });
      item.append(plate, text);
    } else {
      const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
      const lineTop = frag.top - Math.max(0, (lh - frag.height) / 2);
      const lineBottom = frag.bottom + Math.max(0, (lh - frag.height) / 2);
      const labelH = frag.height;
      const clip = clipRect(t.styleEl);
      let maxW = (clip.right - clip.left) * 0.6, scale = 1;
      if (wEn > maxW) scale = Math.max(0.85, maxW / wEn);
      const labelW = wEn * scale + 6;
      let top = lineTop - labelH - 1;
      if (top < clip.top) top = lineBottom + 1;
      let left = frag.left + frag.width / 2 - labelW / 2;
      left = Math.max(clip.left + 2, Math.min(clip.right - 2 - labelW, left));
      let labelBg = bgColor;
      const under = elementBelow(left + labelW / 2, top + labelH / 2);
      if (under) {
        const b2 = backgroundAt(under);
        labelBg = b2.complex && shot ? ringMedian(shot, { left, right: left + labelW, top, bottom: top + labelH }) : b2.color;
      }
      const plate = document.createElement("div");
      plate.className = "plate";
      Object.assign(plate.style, {
        left: left + "px", top: top + "px", width: labelW + "px", height: labelH + "px",
        background: css(labelBg), borderRadius: "2px",
      });
      Object.assign(text.style, {
        left: left + 3 + "px", top: top + "px", height: labelH + "px", lineHeight: labelH + "px",
        transform: scale < 1 ? `scaleX(${scale})` : "",
      });
      item.append(plate, text);
      if (cfg.display.above_line_underline) {
        const ul = document.createElement("div");
        ul.className = "ul";
        Object.assign(ul.style, {
          left: frag.left + "px", top: frag.bottom - 1 + "px", width: frag.width + "px",
          background: cs.color,
        });
        item.append(ul);
      }
      item.style.transform = "translateY(2px)";
      t.labelRect = { left, top, right: left + labelW, bottom: top + labelH };
    }
    if (!current || current.id !== t.id || !held()) return;
    const dur = reduceMotion() ? 0 : cfg.display.fade_in_ms;
    item.style.transitionDuration = dur + "ms";
    layer.appendChild(item);
    t.item = item;
    t.mode = mode;
    t.shownRect = frag;
    if (dur) { void item.offsetWidth; item.classList.add("on"); } else item.classList.add("on");
    watchOn(t);
  }

  function clipRect(el) {
    let r = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (/(hidden|clip|auto|scroll)/.test(cs.overflowX + cs.overflowY)) {
        const b = e.getBoundingClientRect();
        r = { left: Math.max(r.left, b.left), top: Math.max(r.top, b.top),
              right: Math.min(r.right, b.right), bottom: Math.min(r.bottom, b.bottom) };
      }
    }
    return r;
  }

  function elementBelow(x, y) {
    const els = document.elementsFromPoint(Math.round(x), Math.round(y));
    return els.find(e => e.localName !== HOST_TAG) || null;
  }

  // while shown: follow layout changes, hide if the word's text changes
  let rafWatch = 0, mo = null;
  function watchOn(t) {
    watchOff();
    mo = new MutationObserver(() => {
      if (!current || current.id !== t.id) return;
      if (t.range.toString() !== t.word) { hideAll(false); }
    });
    mo.observe(t.block, { characterData: true, childList: true, subtree: true });
    const tick = () => {
      if (!current || current.id !== t.id || !t.item) return;
      const r = [...t.range.getClientRects()].find(r => r.width > 0);
      if (!r || Math.abs(r.left - t.shownRect.left) > 1 || Math.abs(r.top - t.shownRect.top) > 1) {
        hideItem(t, true);
        current = null;
        lastHitX = -1e9;
        schedule();
        return;
      }
      rafWatch = requestAnimationFrame(tick);
    };
    rafWatch = requestAnimationFrame(tick);
  }
  function watchOff() {
    if (rafWatch) cancelAnimationFrame(rafWatch);
    rafWatch = 0;
    if (mo) { mo.disconnect(); mo = null; }
  }

  // ---------------------------------------------------------------- main loop
  function inside(r, x, y, pad) {
    return r && x >= r.left - pad && x <= r.right + pad && y >= r.top - pad && y <= r.bottom + pad;
  }

  function schedule() {
    if (rafPending || !held()) return;
    rafPending = true;
    requestAnimationFrame(step);
  }

  function step() {
    rafPending = false;
    if (!held() || !ownsPointer || px < 0) return;
    if (Math.abs(px - lastHitX) < 2 && Math.abs(py - lastHitY) < 2) return;
    lastHitX = px; lastHitY = py;
    // sticky: stay while inside the word or the shown English
    if (current && current.item && (inside(current.hitRect, px, py, 2) ||
        (current.labelRect && inside(current.labelRect, px, py, 2)) ||
        (current.mode === "in_place" && inside(current.item.firstChild.getBoundingClientRect(), px, py, 2)))) return;
    let hit = null;
    try { hit = hitTest(px, py); } catch (_) { hit = null; }
    if (hit && current && hit.key === current.key && hit.block === current.block) return;
    if (current) { hideItem(current, false); current = null; watchOff(); }
    if (!hit) return;
    const t = { ...hit, id: ++targetSeq };
    current = t;
    api.runtime.sendMessage({ type: "resolve", sentence: hit.sentence, word_start: hit.wordStart, word_end: hit.wordEnd })
      .then(res => {
        if (!current || current.id !== t.id || !held()) return;
        if (!res || !res.english) return;
        render(t, res.english);
      })
      .catch(() => {});
  }

  function holdChanged() {
    if (held()) {
      lastHitX = -1e9;
      schedule();
      clearTimeout(holdTimer);
      holdTimer = setTimeout(() => cancel("timeout"), (cfg.input.max_hold_s || 60) * 1000);
    } else {
      clearTimeout(holdTimer);
      if (current) { hideItem(current, false); current = null; }
      watchOff();
      shot = null;
    }
  }

  function cancel() {
    if (!(globalDown || pageDown)) return;
    cancelled = true;
    hideAll(true);
  }

  // ---------------------------------------------------------------- events
  addEventListener("pointermove", e => {
    px = e.clientX; py = e.clientY; ownsPointer = true;
    if (held()) schedule();
  }, { passive: true, capture: true });
  document.documentElement.addEventListener("pointerleave", () => {
    ownsPointer = false;
    if (current) { hideItem(current, false); current = null; watchOff(); }
  });
  addEventListener("pointerdown", () => cancel(), { capture: true, passive: true });
  addEventListener("wheel", () => { if (held()) { hideAll(true); lastHitX = -1e9; } }, { capture: true, passive: true });
  let scrollTimer = 0;
  addEventListener("scroll", () => {
    if (!held() && !current) return;
    hideAll(true);
    shot = null;
    clearTimeout(scrollTimer);
    scrollTimer = setTimeout(() => { lastHitX = -1e9; schedule(); }, 120);
  }, { capture: true, passive: true });
  addEventListener("resize", () => { if (current) hideAll(true); shot = null; }, { passive: true });
  addEventListener("blur", () => { if (pageDown) setPage(false); hideAll(true); });
  document.addEventListener("visibilitychange", () => { if (document.hidden) { if (pageDown) setPage(false); hideAll(true); } });

  function setPage(down) {
    if (pageDown === down) return;
    pageDown = down;
    if (!down && !globalDown) cancelled = false;
    try { api.runtime.sendMessage({ type: "page_hold", state: down ? "down" : "up" }); } catch (_) {}
    holdChanged();
  }

  addEventListener("keydown", e => {
    const k = cfg.input.hold_key_dom;
    if (cfg.input.in_page_key && e.code === k) {
      if (!e.repeat) setPage(true);
      e.preventDefault();  // keeps Firefox's menu bar from opening on a bare Alt
      return;
    }
    if (globalDown || pageDown) cancel();  // user is typing a shortcut
  }, true);
  addEventListener("keyup", e => {
    if (e.code === cfg.input.hold_key_dom) {
      if (cfg.input.in_page_key) e.preventDefault();
      setPage(false);
    }
  }, true);

  api.runtime.onMessage.addListener(msg => {
    if (!msg) return;
    if (msg.type === "hold") {
      if (msg.source === "page") {
        // another frame of this tab saw the key
        pageDown = msg.state === "down";
        if (!pageDown && !globalDown) cancelled = false;
      } else {
        globalDown = msg.state === "down";
        if (!globalDown && !pageDown) cancelled = false;
      }
      holdChanged();
    } else if (msg.type === "config" && msg.config) {
      cfg = { ...cfg, ...msg.config, input: { ...cfg.input, ...(msg.config.input || {}) },
              display: { ...cfg.display, ...(msg.config.display || {}) } };
    } else if (msg.type === "status" && !msg.connected) {
      globalDown = false; holdChanged();
    }
  });

  api.runtime.sendMessage({ type: "hello" }).then(r => {
    if (r && r.config) {
      cfg = { ...cfg, ...r.config, input: { ...cfg.input, ...(r.config.input || {}) },
              display: { ...cfg.display, ...(r.config.display || {}) } };
    }
    if (r && r.held) { globalDown = true; holdChanged(); }
  }).catch(() => {});
})();
