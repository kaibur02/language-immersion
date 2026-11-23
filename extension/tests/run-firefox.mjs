// Drives the Firefox build in headless stock Firefox (WebDriver BiDi) against the daemon.
import puppeteer from "puppeteer-core";
import http from "node:http";
import { mkdirSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const out = process.argv[2] || join(root, "tests", "out-firefox");
mkdirSync(out, { recursive: true });
const server = http.createServer((req, res) => {
  const f = join(root, "tests", "fixtures", (req.url === "/" ? "/article.html" : req.url).split("?")[0]);
  let body;
  try { body = readFileSync(f); } catch { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" }); res.end(body);
}).listen(0);
const base = `http://127.0.0.1:${server.address().port}`;

const browser = await puppeteer.launch({
  browser: "firefox", executablePath: "/usr/bin/firefox", headless: true,
  userDataDir: mkdtempSync(join(tmpdir(), "immersion-ff-")),
  extraPrefsFirefox: { "ui.key.menuAccessKeyFocuses": false },
});
const extId = await browser.installExtension(join(root, "dist", "firefox"));
const page = await browser.newPage();
await page.setViewport({ width: 900, height: 700 });
await page.goto(base + "/");
await new Promise(r => setTimeout(r, 1500));

async function wordPos(sel, word) {
  return page.evaluate((sel, word) => {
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
  }, sel, word);
}
const cases = [["#p1", "Kuća"], ["#p1", "Pisaću"], ["#p2", "kuća"], ["#p3", "grad"], ["#p5", "vesti"], ["#p6", "кућа"], ["#title", "Beograda"]];
for (const [sel, word] of cases) {
  const p = await wordPos(sel, word);
  await page.mouse.move(p.x, p.y);
  await page.keyboard.down("Alt");
  await new Promise(r => setTimeout(r, 350));
  await page.screenshot({ path: join(out, `${sel.slice(1)}-${word}.png`),
    clip: { x: Math.max(0, p.rect.x - 90), y: Math.max(0, p.rect.y - 40), width: p.rect.w + 180, height: p.rect.h + 70 } });
  await page.keyboard.up("Alt");
  await new Promise(r => setTimeout(r, 200));
}
console.log("firefox ok", extId);
await browser.close();
server.close();
