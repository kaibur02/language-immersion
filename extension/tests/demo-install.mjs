// Renders the install walkthrough (docs/demo-src/terminal.html) in headless system Chromium
// and writes docs/media/install.gif, install.mp4 and install-doctor.png.
//
// Every line of terminal output comes from real files:
//   docs/demo-src/make-install.out          (written by docs/demo-src/capture-make.py: make's recipe
//                                            echoes, a real extension build, then install.out)
//   docs/demo-src/doctor.out                (redacted output of immersion doctor)
//   docs/demo-src/captured.json             (written by docs/demo-src/capture.py, which runs the
//                                            lookup commands exactly as they are typed on screen)
// The page only animates them. Frames are captured by seeking a deterministic timeline.
//
// Usage: node tests/demo-install.mjs            (from extension/)
//        node tests/demo-install.mjs --png-only
import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { hostname, userInfo } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const repo = dirname(dirname(dirname(fileURLToPath(import.meta.url))));
const src = join(repo, "docs", "demo-src");
const media = join(repo, "docs", "media");
const frames = join(src, "frames");
const FPS = 15, SCALE = 2;
const pngOnly = process.argv.includes("--png-only");

const demo = {
  install: readFileSync(join(src, "make-install.out"), "utf8"),
  doctor: readFileSync(join(src, "doctor.out"), "utf8"),
  captured: JSON.parse(readFileSync(join(src, "captured.json"), "utf8")),
};
// nothing private may reach a frame
const blob = JSON.stringify(demo);
for (const bad of ["/home/", "/mnt/", userInfo().username, hostname()]) {
  if (bad && blob.includes(bad)) throw new Error(`private string in demo data: ${bad}`);
}

mkdirSync(media, { recursive: true });
const browser = await chromium.launch({ executablePath: "/usr/bin/chromium", headless: true });
const ctx = await browser.newContext({ viewport: { width: 880, height: 560 }, deviceScaleFactor: SCALE });
const page = await ctx.newPage();
await page.addInitScript((d) => { window.__DEMO = d; }, demo);
page.on("pageerror", (e) => { console.error("page error:", e); process.exitCode = 1; });
await page.goto(pathToFileURL(join(src, "terminal.html")).href);
await page.evaluate(() => document.fonts.ready);
const { duration, marks } = await page.evaluate(() => ({ duration: window.__duration, marks: window.__marks }));
console.log(`timeline ${duration.toFixed(1)} s`, marks);

// static: the finished doctor screen, cursor visible
await page.evaluate((t) => window.__seek(t), marks.doctorDone + 0.2);
await page.screenshot({ path: join(media, "install-doctor.png"), clip: { x: 0, y: 0, width: 880, height: 560 } });

// --stills=1.5,9,30 : single frames for checking, into docs/demo-src/still-<t>.png
const stills = process.argv.find((a) => a.startsWith("--stills="));
if (stills) {
  for (const s of stills.slice(9).split(",")) {
    const t = s in marks ? marks[s] + 0.2 : +s;
    await page.evaluate((t) => window.__seek(t), t);
    await page.screenshot({ path: join(src, `still-${s}.png`) });
  }
}

if (!pngOnly && !stills) {
  rmSync(frames, { recursive: true, force: true });
  mkdirSync(frames, { recursive: true });
  const n = Math.round(duration * FPS);
  let prevSig = null, prevFile = null;
  for (let i = 0; i < n; i++) {
    const file = join(frames, String(i).padStart(5, "0") + ".png");
    const sig = await page.evaluate((t) => window.__seek(t), i / FPS);
    if (sig === prevSig) copyFileSync(prevFile, file);
    else await page.screenshot({ path: file });
    prevSig = sig; prevFile = file;
    if (i % 100 === 0) console.log(`frame ${i}/${n}`);
  }
  const input = ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", join(frames, "%05d.png")];
  execFileSync("ffmpeg", [...input, "-vf",
    "scale=880:-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff:max_colors=256[p];" +
    "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle",
    join(media, "install.gif")], { stdio: "inherit" });
  execFileSync("ffmpeg", [...input, "-c:v", "libx264", "-preset", "slow", "-tune", "animation", "-crf", "18",
    "-pix_fmt", "yuv420p", "-movflags", "+faststart", join(media, "install.mp4")], { stdio: "inherit" });
  if (!process.argv.includes("--keep-frames")) rmSync(frames, { recursive: true, force: true });
}
await browser.close();
for (const f of ["install.gif", "install.mp4", "install-doctor.png"]) {
  try { console.log(f, (statSync(join(media, f)).size / 1048576).toFixed(2), "MB"); } catch {}
}
