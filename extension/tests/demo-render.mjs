// Renders a local HTML/SVG file to a 2x PNG in headless system Chromium (no extension).
// Usage: node tests/demo-render.mjs <input.html|svg> <output.png> [selector] [cssWidth]
import { chromium } from "playwright-core";
import { mkdtempSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [input, output, selector = "body > *", width = "880"] = process.argv.slice(2);
const udd = mkdtempSync("/tmp/immersion-demo-");
let ctx;
try {
  ctx = await chromium.launchPersistentContext(udd, {
    executablePath: "/usr/bin/chromium", headless: true,
    viewport: { width: Number(width), height: 900 }, deviceScaleFactor: 2,
  });
  const page = await ctx.newPage();
  await page.goto(pathToFileURL(resolve(input)).href);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(200);
  const el = await page.$(selector);
  await el.screenshot({ path: output, omitBackground: false });
  const box = await el.boundingBox();
  console.log(JSON.stringify({ output, css: box }));
} finally {
  if (ctx) await ctx.close();
  rmSync(udd, { recursive: true, force: true });
}
