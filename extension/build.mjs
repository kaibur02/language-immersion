// Builds dist/firefox (Manifest V2, persistent background) and dist/chromium (MV3).
// No bundler needed: the sources are plain browser JavaScript.
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(fileURLToPath(import.meta.url));
const version = "1.0.1";
export const GECKO_ID = "language-immersion-sr@omarchy.local";
const key = readFileSync(join(root, "keys/chromium.pub.b64"), "utf8").trim();
const icons = { 16: "icons/icon16.png", 32: "icons/icon32.png", 48: "icons/icon48.png", 96: "icons/icon96.png", 128: "icons/icon128.png" };
const description = "Hold a key over a Serbian word to see its English equivalent in place.";
const content = [{ matches: ["<all_urls>"], js: ["content.js"], all_frames: true, match_about_blank: true, run_at: "document_idle" }];

const manifests = {
  firefox: {
    manifest_version: 2, name: "Language Immersion (Serbian)", version, description, icons,
    browser_specific_settings: { gecko: { id: GECKO_ID, strict_min_version: "142.0",
      data_collection_permissions: { required: ["none"] } } },
    background: { scripts: ["background.js"], persistent: true },
    permissions: ["nativeMessaging", "<all_urls>", "declarativeNetRequestWithHostAccess"],
    content_scripts: content,
  },
  chromium: {
    manifest_version: 3, name: "Language Immersion (Serbian)", version, description, icons, key,
    background: { service_worker: "background.js" },
    permissions: ["nativeMessaging", "declarativeNetRequestWithHostAccess"],
    host_permissions: ["<all_urls>"],
    content_scripts: content,
  },
};

for (const [target, manifest] of Object.entries(manifests)) {
  const out = join(root, "dist", target);
  rmSync(out, { recursive: true, force: true });
  mkdirSync(out, { recursive: true });
  cpSync(join(root, "src"), out, { recursive: true });
  cpSync(join(root, "icons"), join(out, "icons"), { recursive: true });
  writeFileSync(join(out, "manifest.json"), JSON.stringify(manifest, null, 2));
  console.log("built", out);
}
