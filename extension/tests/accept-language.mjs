// Checks that the installed (signed) Firefox add-on sends Serbian Accept-Language while immersion is on.
import puppeteer from "puppeteer-core";
import http from "node:http";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const xpi = process.argv[2];
const server = http.createServer((req, res) => {
  res.writeHead(200, { "content-type": "text/plain" }); res.end(req.headers["accept-language"] || "(none)");
}).listen(0);
const url = `http://127.0.0.1:${server.address().port}/`;
const browser = await puppeteer.launch({ browser: "firefox", executablePath: "/usr/bin/firefox", headless: true,
  userDataDir: mkdtempSync(join(tmpdir(), "immersion-al-")) });
await browser.installExtension(xpi);
const page = await browser.newPage();
await new Promise(r => setTimeout(r, 2500));   // let the add-on reach the daemon
await page.goto(url);
console.log("Accept-Language seen by the website:", await page.evaluate(() => document.body.innerText));
await browser.close(); server.close();
