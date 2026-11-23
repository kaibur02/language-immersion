// Records the README hero demo: the real extension (dist/chromium) in headless system
// Chromium, talking to the running daemon through the real native-messaging host.
// Nothing in the page contains English; every translation in the frames is drawn by the
// extension. Frames come from the CDP screencast (lossless PNG, real timestamps).
//
// Usage: node tests/demo-browser.mjs            -> docs/demo-src/frames/ + concat list,
//                                                  docs/demo-src/hover-log.json,
//                                                  docs/media/browser-{before,after}.png
import { chromium } from "playwright-core";
import http from "node:http";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const extRoot = dirname(dirname(fileURLToPath(import.meta.url)));
const proj = dirname(extRoot);
const src = join(proj, "docs", "demo-src");
const media = join(proj, "docs", "media");
const framesDir = join(src, "frames");
rmSync(framesDir, { recursive: true, force: true });
mkdirSync(framesDir, { recursive: true });
mkdirSync(media, { recursive: true });

const ext = join(extRoot, "dist", "chromium");
const id = readFileSync(join(extRoot, "keys", "chromium.id"), "utf8").trim();
const VW = 880, VH = 600, DSF = 2;

const server = http.createServer((req, res) => {
  let body;
  try { body = readFileSync(join(src, "demo-article.html")); } catch { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" }); res.end(body);
}).listen(0);
const base = `http://127.0.0.1:${server.address().port}`;

const udd = mkdtempSync("/tmp/immersion-demo-");
let ctx;
try {
  mkdirSync(join(udd, "NativeMessagingHosts"), { recursive: true });
  writeFileSync(join(udd, "NativeMessagingHosts", "com.language_immersion.host.json"), JSON.stringify({
    name: "com.language_immersion.host", description: "demo", type: "stdio",
    path: process.env.HOME + "/.local/bin/immersion-nm-host", allowed_origins: [`chrome-extension://${id}/`],
  }));
  ctx = await chromium.launchPersistentContext(udd, {
    executablePath: "/usr/bin/chromium", headless: true,
    viewport: { width: VW, height: VH }, deviceScaleFactor: DSF,
    args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`, "--hide-scrollbars", "--font-render-hinting=none"],
  });
  let [sw] = ctx.serviceWorkers();
  if (!sw) sw = await ctx.waitForEvent("serviceworker");
  const page = ctx.pages()[0] || await ctx.newPage();
  await page.goto(base + "/");
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(1000);
  const cdp = await ctx.newCDPSession(page);

  // ------------------------------------------------------------------ helpers
  // rect of a word inside an element (DOM Range over its text nodes)
  const wordRect = (sel, word) => page.evaluate(([sel, word]) => {
    const el = document.querySelector(sel);
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let text = "", nodes = [];
    for (let n = w.nextNode(); n; n = w.nextNode()) { nodes.push([n, text.length]); text += n.data; }
    const i = text.indexOf(word);
    if (i < 0 || text.indexOf(word, i + 1) >= 0) throw new Error("word not unique: " + word);
    const find = off => { for (let k = nodes.length - 1; k >= 0; k--) if (nodes[k][1] <= off) return [nodes[k][0], off - nodes[k][1]]; };
    const r = document.createRange();
    const [a, ao] = find(i), [b, bo] = find(i + word.length - 1);
    r.setStart(a, ao); r.setEnd(b, bo + 1);
    const rc = r.getBoundingClientRect();
    return { x: rc.left, y: rc.top, w: rc.width, h: rc.height };
  }, [sel, word]);
  // where the arrow tip rests on a word: towards its bottom-right corner, at the foot of
  // the glyph box, so the arrow hangs below the line instead of hiding the English
  const restPoint = r => ({ x: r.x + r.w * 0.8, y: r.y + r.h - 2 });

  let mx = 0, my = 0;
  const ease = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  async function glide(to, ms, bend = 0.06) {
    const fx = mx, fy = my, dx = to.x - fx, dy = to.y - fy;
    const dist = Math.hypot(dx, dy) || 1;
    const k = Math.min(26, dist * bend);               // slight arc, like a real hand
    const nx = -dy / dist, ny = dx / dist;
    const t0 = Date.now();
    for (;;) {
      const t = Math.min(1, (Date.now() - t0) / ms);
      const e = ease(t), arc = Math.sin(Math.PI * e) * k;
      mx = fx + dx * e + nx * arc; my = fy + dy * e + ny * arc;
      await page.mouse.move(mx, my);
      if (t >= 1) break;
      await page.waitForTimeout(12);
    }
  }
  const glideMs = to => Math.round(Math.max(420, Math.min(850, 260 + Math.hypot(to.x - mx, to.y - my) * 1.15)));

  // read what the extension's (closed) shadow layer is showing, via CDP DOM piercing
  async function layerText() {
    const { root } = await cdp.send("DOM.getDocument", { depth: -1, pierce: true });
    const out = [];
    const walk = (n, inLayer) => {
      if (!n) return;
      const isHost = n.nodeName === "IMMERSION-LAYER";
      const attrs = n.attributes || [];
      const cls = attrs[attrs.indexOf("class") + 1];
      if (inLayer && n.nodeName === "DIV" && attrs.includes("class") && /\bitem\b/.test(cls) && /\bon\b/.test(cls)) {
        const span = (n.children || []).find(c => c.nodeName === "SPAN");
        const txt = span && (span.children || []).map(c => c.nodeValue).join("");
        const mode = (n.children || []).some(c => (c.attributes || []).includes("ul")) ? "above" : "in_place";
        const plate = (n.children || []).find(c => { const a = c.attributes || []; return a[a.indexOf("class") + 1] === "plate"; });
        if (txt) out.push({ english: txt, mode, plateId: plate && plate.backendNodeId });
      }
      for (const c of n.children || []) walk(c, inLayer || isHost);
      for (const s of n.shadowRoots || []) walk(s, inLayer || isHost);
    };
    walk(root, false);
    for (const o of out) {
      if (o.plateId) {
        const { model } = await cdp.send("DOM.getBoxModel", { backendNodeId: o.plateId });
        const q = model.border; // x1,y1, x2,y2, x3,y3, x4,y4 (CSS px, viewport)
        o.plate = { left: Math.min(q[0], q[6]), top: Math.min(q[1], q[3]), right: Math.max(q[2], q[4]), bottom: Math.max(q[5], q[7]) };
      }
      delete o.plateId;
    }
    return out;
  }

  // every word box on the page (and the byline rule), to prove a plate hides nothing but
  // the hovered word itself
  const pageBoxes = () => page.evaluate(() => {
    const out = [];
    const w = document.createTreeWalker(document.querySelector("main"), NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      for (const m of n.data.matchAll(/\S+/g)) {
        const r = document.createRange(); r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
        for (const c of r.getClientRects()) out.push({ word: m[0], left: c.left, top: c.top, right: c.right, bottom: c.bottom });
      }
    }
    const b = document.querySelector(".byline").getBoundingClientRect();
    out.push({ word: "<byline rule>", left: b.left, top: b.bottom - 1, right: b.right, bottom: b.bottom });
    return out;
  });
  const overlaps = (plate, boxes, hovered) => boxes.filter(b =>
    !(b.word.includes(hovered) || hovered.includes(b.word.replace(/[^\p{L}]/gu, ""))) &&
    plate.left < b.right - 1 && plate.right > b.left + 1 && plate.top < b.bottom - 0.5 && plate.bottom > b.top + 0.5);
  // A glyph box is taller than the ink (e.g. a headline's unused descender space), so for each
  // box a plate touches, count the actual ink pixels of the idle page (no Alt) under the plate.
  const inkUnder = (png, pairs) => page.evaluate(async ([b64, pairs, dsf]) => {
    const bmp = await createImageBitmap(await (await fetch("data:image/png;base64," + b64)).blob());
    const c = new OffscreenCanvas(bmp.width, bmp.height), g = c.getContext("2d");
    g.drawImage(bmp, 0, 0);
    const P = v => Math.round(v * dsf);
    const px = (r) => g.getImageData(P(r.left), P(r.top), Math.max(1, P(r.right) - P(r.left)), Math.max(1, P(r.bottom) - P(r.top))).data;
    return pairs.map(({ plate, box }) => {
      const pd = px(plate), hist = new Map();
      for (let i = 0; i < pd.length; i += 4) { const k = (pd[i] << 16) | (pd[i + 1] << 8) | pd[i + 2]; hist.set(k, (hist.get(k) || 0) + 1); }
      const bg = [...hist].sort((a, b) => b[1] - a[1])[0][0], R = bg >> 16, G = (bg >> 8) & 255, B = bg & 255;
      const d = px({ left: Math.max(plate.left, box.left), right: Math.min(plate.right, box.right),
                     top: Math.max(plate.top, box.top), bottom: Math.min(plate.bottom, box.bottom) });
      let ink = 0;
      for (let i = 0; i < d.length; i += 4) if (Math.max(Math.abs(d[i] - R), Math.abs(d[i + 1] - G), Math.abs(d[i + 2] - B)) > 10) ink++;
      return ink;
    });
  }, [png.toString("base64"), pairs, DSF]);

  const targets = [
    ["#standfirst", "pogled", "noun, in place"],
    ["#standfirst", "najlepši", "superlative"],
    ["#p1", "kuće", "plural noun"],
    ["#p1", "videli", "perfect tense"],
    ["#p1", "glasniji", "comparative"],
    ["#p2", "pisaću", "synthetic future"],
    ["#p3", "prekosutra", "multi-word gloss"],
    ["#cyr", "кућа", "Cyrillic"],
  ];
  const boxes = await pageBoxes();
  const rects = [];
  for (const [sel, word] of targets) rects.push(await wordRect(sel, word));
  const park = { x: 640, y: 545 };

  // ------------------------------------------------------------------ warm-up (not recorded)
  // first resolves load lexicon pages; do them now so the recording shows steady-state speed
  await page.mouse.move(park.x, park.y); mx = park.x; my = park.y;
  for (const r of rects) {
    const p = restPoint(r);
    await page.mouse.move(p.x, p.y); mx = p.x; my = p.y;
    await page.keyboard.down("Alt");
    await page.waitForTimeout(350);
    await page.keyboard.up("Alt");
    await page.waitForTimeout(150);
  }
  await page.mouse.move(park.x, park.y); mx = park.x; my = park.y;
  await page.waitForTimeout(600);
  const idle = await page.screenshot();     // reference for the ink check below

  // ------------------------------------------------------------------ recording
  const frames = [];
  const marks = [];
  const mark = label => marks.push({ t: Date.now() / 1000, label });
  let n = 0;
  cdp.on("Page.screencastFrame", f => {
    const file = `f${String(n++).padStart(5, "0")}.png`;
    writeFileSync(join(framesDir, file), Buffer.from(f.data, "base64"));
    frames.push({ file, ts: f.metadata.timestamp });
    cdp.send("Page.screencastFrameAck", { sessionId: f.sessionId }).catch(() => {});
  });
  await cdp.send("Page.startScreencast", { format: "png", everyNthFrame: 1, maxWidth: VW * DSF, maxHeight: VH * DSF });
  // nudge one paint so the first frame exists
  await page.mouse.move(park.x + 1, park.y); mx = park.x + 1;
  const tStart = Date.now() / 1000;
  mark("start");
  await page.waitForTimeout(900);

  const log = [];
  for (let i = 0; i < targets.length; i++) {
    const [sel, word, feature] = targets[i];
    const p = restPoint(rects[i]);
    await glide(p, glideMs(p));
    mark("on " + word);
    if (i === 0) {
      await page.waitForTimeout(380);
      await page.keyboard.down("Alt");
      mark("alt down");
    }
    await page.waitForTimeout(420);
    const shown = await layerText();
    for (const s of shown) s.touches = s.plate ? overlaps(s.plate, boxes, word) : [];
    log.push({ word, feature, sentenceEl: sel, shown });
    await page.waitForTimeout(i === 0 ? 900 : 700);
  }
  await page.waitForTimeout(250);
  await page.keyboard.up("Alt");
  mark("alt up");
  await page.waitForTimeout(800);
  await glide(park, 750, 0.04);
  await page.waitForTimeout(500);
  const tEnd = Date.now() / 1000;
  mark("end");
  await cdp.send("Page.stopScreencast");
  await page.waitForTimeout(200);

  for (const h of log) for (const s of h.shown) {
    const ink = s.touches.length ? await inkUnder(idle, s.touches.map(box => ({ plate: s.plate, box }))) : [];
    s.glyphBoxesTouched = s.touches.map(b => b.word);
    s.covers = s.touches.filter((b, i) => ink[i] > 2).map((b, i) => b.word);
    delete s.touches;
  }

  // concat list for ffmpeg: each frame lasts until the next one; the last until tEnd
  frames.sort((a, b) => a.ts - b.ts);
  let lines = ["ffconcat version 1.0"];
  for (let i = 0; i < frames.length; i++) {
    const next = i + 1 < frames.length ? frames[i + 1].ts : Math.max(frames[i].ts + 0.04, tEnd);
    lines.push(`file '${frames[i].file}'`, `duration ${(next - frames[i].ts).toFixed(4)}`);
  }
  lines.push(`file '${frames[frames.length - 1].file}'`);
  writeFileSync(join(framesDir, "list.ffconcat"), lines.join("\n") + "\n");
  writeFileSync(join(src, "hover-log.json"), JSON.stringify({
    note: "English read back from the extension's own shadow layer (CDP DOM, pierce) while each word was hovered with Left Alt held, during the recording. plate = the label's backing box (CSS px); glyphBoxesTouched = other words whose glyph box the plate touches; covers = those of them with real ink under the plate on the idle page (must be empty).",
    browser: "Chromium (headless) + extension/dist/chromium + immersion daemon via native messaging",
    hovers: log,
    frames: frames.length,
    duration_s: +(tEnd - tStart).toFixed(2),
    marks: marks.map(m => ({ t: +(m.t - tStart).toFixed(2), label: m.label })),
  }, null, 2));

  // ------------------------------------------------------------------ stills (2x)
  await page.mouse.move(park.x, park.y); mx = park.x; my = park.y;
  await page.waitForTimeout(400);
  const body = await page.evaluate(() => {
    const a = document.querySelector(".byline").getBoundingClientRect();
    const b = document.querySelector(".more").getBoundingClientRect();
    const c = document.querySelector(".cyr").getBoundingClientRect();
    // down to the viewport's foot, so the Left Alt keycap (and its glow) is in the shot too
    return { top: a.bottom + 2, bottom: Math.max(b.bottom, c.bottom, innerHeight) };
  });
  const clip = { x: 0, y: Math.round(body.top), width: VW, height: Math.round(body.bottom - body.top) };
  const k = restPoint(rects[4]);           // "glasniji" (in place)
  await glide(k, 500);
  await page.waitForTimeout(500);
  await page.screenshot({ path: join(media, "browser-before.png"), clip });
  await page.keyboard.down("Alt");
  await page.waitForTimeout(500);
  const still = await layerText();
  await page.screenshot({ path: join(media, "browser-after.png"), clip });
  await page.keyboard.up("Alt");
  console.log(JSON.stringify({ frames: frames.length, duration: +(tEnd - tStart).toFixed(2), hovers: log.map(h => [h.word, h.shown]), still, clip }));
  const bad = log.filter(h => h.shown.length !== 1 || h.shown[0].covers.length);
  if (bad.length) { console.error("PROBLEM:", JSON.stringify(bad)); process.exitCode = 1; }
} finally {
  if (ctx) await ctx.close().catch(() => {});
  server.close();
  rmSync(udd, { recursive: true, force: true });
}
