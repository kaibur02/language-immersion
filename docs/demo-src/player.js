// Deterministic terminal player for terminal.html.
//
// window.__DEMO = { install, doctor, captured: [{scene, cmd, out}] } holds the real output
// (injected by extension/tests/demo-install.mjs). This file builds a timeline once and
// exposes window.__seek(t) which draws the exact state at time t (seconds), so frames can
// be captured one by one without timer jitter. window.__duration and window.__marks give
// the total length and named points in time.
(function () {
  "use strict";
  const D = window.__DEMO;
  const screen = document.getElementById("screen");
  const card = document.getElementById("card");
  const win = document.getElementById("win");
  const wtitle = document.getElementById("wtitle");
  const steps = [...document.querySelectorAll("#steps span")];
  if (!D) { screen.textContent = "window.__DEMO missing: render through extension/tests/demo-install.mjs"; return; }

  // ---------- seeded randomness (same GIF every run) ----------
  let seed = 20261123;
  const rnd = () => { seed |= 0; seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const between = (a, b) => a + (b - a) * rnd();

  // ---------- ANSI SGR -> spans ----------
  function sgrLine(line) {
    const spans = []; let cls = { b: false, f: 0 };
    const re = /\x1b\[([0-9;]*)m/g; let last = 0, m;
    const push = (text) => { if (text) spans.push([text, (cls.b ? "b " : "") + (cls.f ? "f" + cls.f : "")]); };
    while ((m = re.exec(line))) {
      push(line.slice(last, m.index)); last = re.lastIndex;
      for (const c of (m[1] || "0").split(";").map(Number)) {
        if (c === 0) cls = { b: false, f: 0 };
        else if (c === 1) cls.b = true;
        else if (c === 22) cls.b = false;
        else if ((c >= 30 && c <= 37) || c === 39 || (c >= 90 && c <= 97)) cls.f = c;
      }
    }
    push(line.slice(last));
    return spans;
  }
  const lines = (text) => text.replace(/\n$/, "").split("\n");

  // ---------- light input highlighting (what a highlighting shell shows) ----------
  function highlight(cmd) {
    const out = []; let i = 0, first = true;
    while (i < cmd.length) {
      const ch = cmd[i];
      if (ch === '"' || ch === "'") {
        let j = cmd.indexOf(ch, i + 1); j = j < 0 ? cmd.length : j + 1;
        out.push([cmd.slice(i, j), "c-str"]); i = j; continue;
      }
      if (ch === "|") { out.push([ch, "c-op"]); i++; first = true; continue; }
      if (ch === " ") { out.push([ch, ""]); i++; continue; }
      let j = i; while (j < cmd.length && !" |\"'".includes(cmd[j])) j++;
      out.push([cmd.slice(i, j), first ? "c-cmd" : "c-arg"]); first = false; i = j;
    }
    return out; // [[text, cls]] covering cmd exactly
  }

  // ---------- timeline ----------
  const ops = []; let T = 0; const marks = {};
  const at = (dt, op) => { T += dt; ops.push(Object.assign({ t: T }, op)); };
  const wait = (dt) => { T += dt; };

  function type(cmd, speed) {
    // speed: [min,max] seconds per key; small hesitations after spaces / before quotes
    for (let i = 0; i < cmd.length; i++) {
      const c = cmd[i];
      let dt = between(speed[0], speed[1]);
      if (c === " " && rnd() < 0.35) dt += between(0.05, 0.16);
      if (c === '"' || c === "|") dt += between(0.03, 0.09);
      at(dt, { k: "type", n: i + 1, cmd });
    }
    at(between(0.28, 0.42), { k: "enter" });
  }
  function output(text, gap) {
    for (const l of lines(text)) at(between(gap[0], gap[1]), { k: "out", spans: sgrLine(l) });
  }

  const HUMAN = [0.055, 0.12], QUICK = [0.03, 0.062], FAST = [0.018, 0.04];
  const HOME = "~/language-immersion";

  // 0. title card
  marks.cardIn = 0; marks.cardOut = 2.8; T = 3.4; marks.termIn = 3.0;
  // 1. install
  at(0, { k: "step", n: 0 }); at(0, { k: "prompt", dir: "~" }); wait(0.5);
  type("cd language-immersion", HUMAN);
  at(0, { k: "prompt", dir: HOME }); wait(0.55);
  type("make install", HUMAN);
  // make echoes each recipe line before running it; the extension build is quick, install.py a bit slower
  const inst = lines(D.install);
  for (const l of inst) {
    const recipe = l.startsWith("cd extension") || l.startsWith("python3 ");
    at(recipe ? 0.22 : l === "" ? 0.12 : l.startsWith("built ") ? between(0.15, 0.25) : between(0.12, 0.3),
       { k: "out", spans: sgrLine(l) });
    if (recipe) wait(0.3);
  }
  at(0.08, { k: "prompt", dir: HOME }); marks.installDone = T; wait(2.4);
  // 2. doctor
  at(0, { k: "clear" }); at(0, { k: "step", n: 1 }); at(0, { k: "prompt", dir: HOME }); wait(0.45);
  type("immersion doctor", HUMAN);
  output(D.doctor, [0.05, 0.13]);
  at(0.1, { k: "prompt", dir: HOME }); marks.doctorDone = T; wait(3.4);
  // 3. lookup (JSON)
  const look = D.captured.filter((c) => c.scene === "lookup");
  const words = D.captured.filter((c) => c.scene === "words");
  at(0, { k: "clear" }); at(0, { k: "step", n: 2 }); at(0, { k: "prompt", dir: HOME }); wait(0.45);
  for (const c of look) { type(c.cmd, QUICK); output(c.out, [0.02, 0.05]); at(0.08, { k: "prompt", dir: HOME }); wait(1.9); }
  // 4. one-line lookups
  for (const c of words) { type(c.cmd, FAST); output(c.out, [0.08, 0.14]); at(0.06, { k: "prompt", dir: HOME }); wait(1.0); }
  marks.end = T; wait(3.2);
  marks.fadeOut = T; T += 0.5;
  const DURATION = T;

  // ---------- render ----------
  function esc(s) { return s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]); }
  function spansHTML(spans) { return spans.map(([t, c]) => c ? `<span class="${c}">${esc(t)}</span>` : esc(t)).join(""); }
  function promptSpans(dir) { return [[dir, "p-dir"], [" ❯ ", "p-sym"]]; }

  let lastKey = "";
  function seek(t) {
    // card / window opacity
    const clamp = (x) => Math.max(0, Math.min(1, x));
    const ease = (x) => x * x * (3 - 2 * x);
    const cardA = ease(clamp(t / 0.45)) * (1 - ease(clamp((t - marks.cardOut) / 0.5)));
    const winA = ease(clamp((t - marks.termIn) / 0.5)) * (1 - ease(clamp((t - marks.fadeOut) / 0.5)));
    card.style.opacity = cardA.toFixed(3);
    card.style.transform = `translateY(${(-(1 - cardA) * 6).toFixed(2)}px)`;
    card.style.visibility = cardA > 0.001 ? "visible" : "hidden";
    win.style.opacity = winA.toFixed(3);
    win.style.transform = `translateY(${((1 - winA) * 8).toFixed(2)}px) scale(${(0.985 + 0.015 * winA).toFixed(4)})`;

    // replay ops up to t
    let buf = [], step = 0, input = null, running = false, lastT = 0;
    for (const op of ops) {
      if (op.t > t) break;
      lastT = op.t;
      if (op.k === "clear") buf = [];
      else if (op.k === "step") step = op.n;
      else if (op.k === "prompt") { buf.push({ prompt: op.dir, cmd: "" }); input = buf[buf.length - 1]; running = false; }
      else if (op.k === "type") { input.cmd = op.cmd.slice(0, op.n); input.full = op.cmd; }
      else if (op.k === "enter") { input = null; running = true; }
      else if (op.k === "out") buf.push({ spans: op.spans });
    }
    steps.forEach((s, i) => s.classList.toggle("on", i === step));
    // window title follows the shell's working directory (like a terminal's OSC title)
    const cwd = [...buf].reverse().find((l) => l.prompt)?.prompt || "~";
    if (wtitle.textContent !== cwd) wtitle.textContent = cwd;

    // cursor: solid while typing, blinking when idle, hidden while a command runs
    const idle = t - lastT;
    const curOn = input && !running && (idle < 0.45 || Math.floor((idle - 0.45) / 0.53) % 2 === 1);
    const key = JSON.stringify([buf.length, buf.map((l) => l.cmd ?? ""), step, !!input, curOn]);
    const sig = key + "|" + cardA.toFixed(3) + "|" + winA.toFixed(3);
    if (key === lastKey) return sig;
    lastKey = key;
    screen.innerHTML = buf.map((l) => {
      if (l.spans) {
        // bullet lines ("  • ...") wrap with a hanging indent, like a list
        const hang = /^\s*• /.test(l.spans.map((s) => s[0]).join(""));
        return `<div class="ln${hang ? " hang" : ""}">${spansHTML(l.spans)}</div>`;
      }
      let html = spansHTML(promptSpans(l.prompt));
      if (l.cmd) {
        // highlight the full command, then cut to what has been typed so colours don't flicker
        const hl = l.full ? highlight(l.full) : [[l.cmd, ""]];
        let left = l.cmd.length; const cut = [];
        for (const [txt, c] of hl) { if (left <= 0) break; cut.push([txt.slice(0, left), c]); left -= txt.length; }
        html += spansHTML(cut);
      }
      if (l === input) html += `<span class="cur${curOn ? "" : " off"}"></span>`;
      return `<div class="ln">${html}</div>`;
    }).join("");
    return sig;
  }

  window.__seek = seek;
  window.__duration = DURATION;
  window.__marks = marks;
  seek(new URLSearchParams(location.search).has("t") ? +new URLSearchParams(location.search).get("t") : 0);
})();
