// Drives the real extension in headless system Chromium against the running daemon.
// Usage: node tests/run.mjs [outdir]
import { chromium } from "playwright-core";
import http from "node:http";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const out = process.argv[2] || join(root, "tests", "out");
mkdirSync(out, { recursive: true });
const ext = join(root, "dist", "chromium");
const id = readFileSync(join(root, "keys", "chromium.id"), "utf8").trim();

const server = http.createServer((req, res) => {
  const f = join(root, "tests", "fixtures", (req.url === "/" ? "/article.html" : req.url).split("?")[0]);
  let body;
  try { body = readFileSync(f); } catch { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" }); res.end(body);
}).listen(0);
const base = `http://127.0.0.1:${server.address().port}`;

const udd = mkdtempSync(join(tmpdir(), "immersion-test-"));
mkdirSync(join(udd, "NativeMessagingHosts"), { recursive: true });
writeFileSync(join(udd, "NativeMessagingHosts", "com.language_immersion.host.json"), JSON.stringify({
  name: "com.language_immersion.host", description: "test", type: "stdio",
  path: process.env.HOME + "/.local/bin/immersion-nm-host", allowed_origins: [`chrome-extension://${id}/`],
}));

const ctx = await chromium.launchPersistentContext(udd, {
  executablePath: "/usr/bin/chromium", headless: true, viewport: { width: 900, height: 700 },
  args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`],
});
let [sw] = ctx.serviceWorkers();
if (!sw) sw = await ctx.waitForEvent("serviceworker");
const page = await ctx.newPage();
await page.goto(base + "/");
await page.waitForTimeout(800);

// centre of a word inside an element, located with a DOM Range
async function wordPos(sel, word) {
  return page.evaluate(([sel, word]) => {
    const el = document.querySelector(sel);
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let text = "", nodes = [];
    for (let n = w.nextNode(); n; n = w.nextNode()) { nodes.push([n, text.length]); text += n.data; }
    const i = text.indexOf(word);
    const find = off => { for (let k = nodes.length - 1; k >= 0; k--) if (nodes[k][1] <= off) return [nodes[k][0], off - nodes[k][1]]; };
    const r = document.createRange();
    const [a, ao] = find(i), [b, bo] = find(i + word.length - 1);
    r.setStart(a, ao); r.setEnd(b, bo + 1);
    const rc = r.getBoundingClientRect();
    return { x: rc.left + rc.width / 2, y: rc.top + rc.height / 2, rect: { x: rc.left, y: rc.top, w: rc.width, h: rc.height } };
  }, [sel, word]);
}

const cases = [
  ["#p1", "pisao"], ["#p1", "Kuća"], ["#p1", "igraju"], ["#p1", "Pisaću"], ["#p2", "najlepši"],
  ["#p2", "kuća"], ["#p2", "prekosutra"], ["#p3", "grad"], ["#p4", "gradijentu"], ["#p5", "vesti"],
  ["#td1", "Prekosutra"], ["#p6", "кућа"], ["#title", "Beograda"], ["#p7", "više"],
];
const results = [];
for (const [sel, word] of cases) {
  const p = await wordPos(sel, word);
  await page.mouse.move(p.x, p.y);
  await page.keyboard.down("Alt");
  const t0 = Date.now();
  await page.waitForTimeout(320);
  const clip = { x: Math.max(0, p.rect.x - 90), y: Math.max(0, p.rect.y - 40), width: p.rect.w + 180, height: p.rect.h + 70 };
  const file = join(out, `${sel.slice(1)}-${word}.png`);
  await page.screenshot({ path: file, clip });
  await page.keyboard.up("Alt");
  await page.waitForTimeout(200);
  results.push({ sel, word, file });
}
// before/after pair for the first paragraph
const p = await wordPos("#p1", "pisao");
await page.mouse.move(p.x, p.y);
await page.screenshot({ path: join(out, "p1-before.png"), clip: { x: 0, y: 0, width: 900, height: 330 } });
await page.keyboard.down("Alt"); await page.waitForTimeout(300);
await page.screenshot({ path: join(out, "p1-after.png"), clip: { x: 0, y: 0, width: 900, height: 330 } });
await page.keyboard.up("Alt");
// DOM audit: the page must be unchanged except our host element
const mutated = await page.evaluate(() => [...document.documentElement.children].map(e => e.localName));
console.log(JSON.stringify({ results: results.length, topLevel: mutated }));
await ctx.close();
server.close();
