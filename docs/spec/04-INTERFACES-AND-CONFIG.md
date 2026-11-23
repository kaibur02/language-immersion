# 04 — Interfaces, Protocols and Configuration

## 1. Rust core traits (`crates/lexicon`, `crates/desktop`)

```rust
// lexicon
pub struct Lexicon { /* mmapped */ }
impl Lexicon {
    pub fn open(dir: &Path) -> Result<Arc<Self>, LexError>;
    pub fn resolve(&self, req: &ResolveRequest) -> Option<Resolved>;
    pub fn build_hash(&self) -> [u8; 32];
}
pub struct ResolveRequest { pub sentence: String, pub word_start: usize, pub word_end: usize } // Unicode scalar offsets
pub struct Resolved {
    pub english: String,
    pub mode_hint: ModeHint,          // Single | Multi
    pub lemma: String, pub upos: Upos,
    pub confidence: f32, pub low_conf: bool,
}

// desktop
#[async_trait] pub trait Recogniser: Send + Sync {
    fn name(&self) -> &'static str;
    async fn hit_test(&self, ctx: &HitContext) -> Result<Option<DesktopTarget>, ProviderError>;
}
pub struct HitContext { pub pointer: PointF, pub window: HyprWindow, pub deadline: Instant }
pub struct DesktopTarget {
    pub word: String, pub sentence: String, pub word_start: usize, pub word_end: usize,
    pub rects: Vec<RectF>,            // global logical px, one per line fragment
    pub baseline_y: Option<f32>,
    pub style: TextStyle,             // family, px size, weight, italic, fg: Rgba
    pub source: &'static str,         // "atspi" | "ocr"
}
pub trait Capture: Send + Sync { fn region(&self, r: RectI /*physical, global*/) -> Result<RgbaImage, CaptureError>; }
```
Providers are tried in order `atspi` → `ocr` (if enabled), each with its deadline.

## 2. Daemon socket protocol

- Path: `$XDG_RUNTIME_DIR/language-immersion/daemon.sock` (dir 0700, socket 0600).
- Framing: newline-delimited JSON (one object per line, UTF-8, max 64 KiB).
- Every message: `{"v":1,"t":"<type>", ...}`. Unknown `t` → ignored + logged. Version mismatch → daemon replies `error{code:"version"}` and closes.
- First message from a client: `hello{role: "overlay"|"browser"|"ctl", pid, client_version}` → daemon `welcome{daemon_version, build_hash, config}`.

### 2.1 Messages
| t | Direction | Fields |
|---|---|---|
| `hello` | C→D | `role, pid, client_version` |
| `welcome` | D→C | `daemon_version, build_hash, config` (client-relevant subset, §5) |
| `config` | D→C | same as welcome.config, on reload |
| `hold` | ctl→D | `state: "down"\|"up"` |
| `hold` | D→overlay/browser | `state, seq` (seq increments on every change) |
| `resolve` | browser→D | `req_id: u64, sentence, word_start, word_end` |
| `resolved` | D→browser | `req_id, english?: string, mode_hint: "single"\|"multi", confidence, low_conf` (english absent = nothing to show) |
| `measure` | D→overlay | `req_id, text, font: FontSpec` |
| `measured` | overlay→D | `req_id, width, ascent, descent, line_height` |
| `show` | D→overlay | `target_id, mode: "in_place"\|"above_line", monitor, plate: Rect, text: string, text_pos: Point, x_scale, font: FontSpec, fg: "#rrggbbaa", bg: "#rrggbbaa", underline?: Rect, fade_ms` |
| `hide` | D→overlay | `target_id, fade_ms` |
| `hide_all` | D→overlay | — |
| `heartbeat` | D→overlay | `seq` (every 100 ms while overlay connected) |
| `cmd` | ctl→D | `name: "on"\|"off"\|"status"\|"reload"\|"doctor"\|"recover"\|"calibrate", args` |
| `cmd_result` | D→ctl | `ok, output (text), data (json)` |
| `error` | D→C | `code, message` |

`FontSpec = {family, px, weight (100–900), italic}`. `Rect = {x,y,w,h}` in **monitor-local logical px** for overlay messages, global logical elsewhere.
`protocol` crate is the source of truth; `cargo run -p protocol --bin export-schema` writes `extension/src/shared/protocol.schema.json`, converted to TS types at extension build.

## 3. Native messaging (browser ↔ nm-host ↔ daemon)

- Host name: `com.language_immersion.host`.
- Chromium manifest: `~/.config/chromium/NativeMessagingHosts/com.language_immersion.host.json` [VERIFY path for Omarchy's Chromium build; also write to `~/.config/google-chrome/…` and `~/.config/BraveSoftware/Brave-Browser/…` if those dirs exist]:
```json
{ "name": "com.language_immersion.host",
  "description": "Language immersion bridge",
  "path": "/home/<user>/.local/bin/immersion-nm-host",
  "type": "stdio",
  "allowed_origins": ["chrome-extension://<STABLE_EXTENSION_ID>/"] }
```
- Firefox manifest: `~/.mozilla/native-messaging-hosts/com.language_immersion.host.json` with `"allowed_extensions": ["immersion@language-immersion.local"]`.
- `immersion-nm-host` is a symlink to `immersion` (argv[0] dispatch) — the browser passes the origin as an argument; ignore it.
- Bridge: read 4-byte native-endian length + JSON from stdin → write as one NDJSON line to the daemon socket; read lines from the socket → write length-prefixed to stdout. Sends `hello{role:"browser"}` itself on connect. If the daemon socket is absent: retry 3× over 1 s, then exit(1).
- **Stable extension ID**: `tools/gen-extension-key.sh` creates an RSA key once; the public key goes into `manifest.chromium.json` `"key"`; the derived ID is written into the host manifest at install.
- Chromium keeps the MV3 service worker alive while a native port is open, so the background holds one long-lived `connectNative` port; on disconnect it reconnects with backoff (0.5, 1, 2, 5 s) and on the next key press.

## 4. Extension internal messages (`chrome.runtime` / `browser.runtime`)
| type | From → To | Payload |
|---|---|---|
| `hold` | BG → all frames of all tabs (global) or the sender's tab (page source) | `{state, seq, source}` |
| `page_hold` | CS → BG | `{state}` (BG rebroadcasts to all frames of that tab) |
| `resolve` | CS → BG | `{req_id, sentence, word_start, word_end}` → response `{english?, mode_hint, confidence}` |
| `capture` | CS → BG | `{}` → `{dataUrl, devicePixelRatio, scrollX, scrollY}` or `{error}` |
| `config` | BG → CS | config subset |
| `status` | BG → CS | `{connected: bool}` |

BG cache: `Map<hash(sentence)+start+end, resolved>` LRU 2 000 entries, cleared on config/build_hash change.
Header rule (immersion on): `declarativeNetRequest.updateDynamicRules` id 1, action `modifyHeaders` set `Accept-Language` to `config.browser.accept_language`, condition `resourceTypes: main_frame, sub_frame, xmlhttprequest`. Removed when immersion is off.

### Manifest (Chromium) essentials
```json
{ "manifest_version": 3, "name": "Language Immersion", "version": "1.0.0", "key": "<PUBLIC_KEY>",
  "background": { "service_worker": "background.js", "type": "module" },
  "permissions": ["nativeMessaging", "storage", "declarativeNetRequest"],
  "host_permissions": ["<all_urls>"],
  "content_scripts": [{ "matches": ["<all_urls>"], "js": ["content.js"], "all_frames": true,
                        "match_about_blank": true, "run_at": "document_idle" }] }
```
Firefox: `background.scripts`, `browser_specific_settings.gecko.id = "immersion@language-immersion.local"`, same permissions.

## 5. Configuration — `~/.config/language-immersion/config.toml`

Missing file → defaults below. Unknown keys → warning. Invalid values → error at load, previous config kept.

```toml
[input]
hold_key        = ""          # e.g. "ALT_L" (Hyprland keysym) — REQUIRED before use; installer leaves it empty
hold_key_dom    = ""          # e.g. "AltLeft" (KeyboardEvent.code) for in-page detection
in_page_key     = true
max_hold_s      = 60
pointer_poll_hz = 0           # 0 = monitor refresh rate

[display]
fade_in_ms             = 200
fade_out_ms            = 140
reduce_motion          = false
wide_single_word       = "above"   # "above" | "overflow"
min_x_scale            = 0.80
above_line_underline   = true
show_low_confidence    = true      # diacritic-less matches
skip_code_elements     = true

[grammar]
enabled        = true
min_confidence = 0.85

[providers]
atspi             = true
ocr               = true          # experimental
ocr_languages     = "srp_latn"
browser_classes   = ["chromium", "Chromium", "google-chrome", "firefox", "brave-browser", "zen"]  # skipped by desktop pipeline
terminal_classes  = ["foot", "Alacritty", "kitty", "com.mitchellh.ghostty"]
atspi_timeout_ms  = 40
ocr_timeout_ms    = 400

[immersion]
lang             = "sr_RS.UTF-8@latin"
language         = "sr@latin:sr_RS@latin"   # add ":sr" to allow Cyrillic Serbian fallback
allow_cyrillic_fallback = false

[browser]
accept_language = "sr-Latn-RS,sr-Latn;q=0.9,sr;q=0.7,en;q=0.3"

[debug]
log_text = false          # never log hovered words unless true
```

Calibration data (written by `immersion calibrate`): `~/.local/state/language-immersion/calibration.toml`:
```toml
[[offset]]
toolkit = "GTK"     # AT-SPI application toolkit-name
toolkit_version = "4.16"
scale = 1.25
dx = 0.0
dy = 0.0
```

## 6. CLI (`immersion`)
| Command | Effect |
|---|---|
| `immersion daemon` | run daemon (systemd uses this) |
| `immersion hold down\|up` | send hold event (used by Hyprland binds); exits in < 5 ms |
| `immersion on` / `off` | enable/disable immersion (§7) |
| `immersion status` | hold state, providers, connected clients, immersion state, build hash |
| `immersion doctor` | checks: locales generated, session env, apps with stale env, AT-SPI enabled, Quickshell present, grim present, Tesseract + `srp_latn`, native host manifests, extension connected, data files valid, hold key configured & bound |
| `immersion recover` | finish or roll back an interrupted on/off |
| `immersion calibrate [--toolkit gtk\|qt\|all]` | run probe windows, compute offsets |
| `immersion lookup "<sentence>" --word N` | debug resolver output (lemma, tags, construction, english) |
| `immersion reload` | reload config |
| `immersion install-binds` | regenerate `~/.config/hypr/language-immersion.conf` from config and `hyprctl reload` |
| `immersion-nm-host` | (argv[0]) native messaging bridge |
| `immersion debug atspi-at-pointer` / `debug overlay-state` / `debug capture-at-pointer` | developer diagnostics used by tests; print JSON, never save images |

## 7. Immersion controller

Files:
- State: `~/.local/state/language-immersion/immersion.json` = `{state: "off"|"on"|"switching", snapshot: {...}, journal: [...]}`.
- Snapshot (taken on first `on`): values of `LANG, LANGUAGE, LC_*` from `systemctl --user show-environment`, presence/content of `~/.config/locale.conf`, presence of our environment.d file.

`on` (each step journaled; idempotent):
1. Check locale `sr_RS.UTF-8@latin` exists (`locale -a`, case-insensitive `sr_RS.utf8@latin`); if not → print the exact sudo commands (§9 install step) and abort.
2. Write `~/.config/environment.d/90-language-immersion.conf`: `LANG=…`, `LANGUAGE=…`.
3. `systemctl --user set-environment LANG=… LANGUAGE=…` and `dbus-update-activation-environment --systemd LANG LANGUAGE` → apps started afterwards via `uwsm app` / D-Bus activation get Serbian without re-login.
4. Write `~/.config/locale.conf` (back up original to state dir) for login shells/TTYs.
5. Tell the extension (via daemon `config`) to install the Accept-Language rule.
6. Notify (`notify-send "Immersion on" "Restart apps to switch language: <list>"`), where the list = Hyprland clients whose `/proc/<pid>/environ` `LANG` ≠ new value.

`off`: reverse 6→2 using the snapshot (`unset-environment` for vars that were unset, set original values otherwise), delete our files, restore `locale.conf` from backup.
Never touches `/etc`, Omarchy's directories, or kills apps.

## 8. Hyprland integration — `~/.config/hypr/language-immersion.conf`
Installer adds one line to the user's `~/.config/hypr/hyprland.conf`: `source = ~/.config/hypr/language-immersion.conf` (with marker comments; uninstall removes it).
```ini
# Managed by language-immersion. Set the key in config.toml, then run `immersion install-binds`.
$immersion_key = ALT_L
bindn  = , $immersion_key, exec, immersion hold down
bindrn = , $immersion_key, exec, immersion hold up
# Layer rule (syntax depends on Hyprland version — installer writes the variant matching `hyprctl version`):
# legacy:  layerrule = noanim, language-immersion
# 0.53+ :  layerrule = no_anim on, match:namespace language-immersion   [VERIFY]
```
`immersion install-binds` regenerates this file from `config.input.hold_key` and runs `hyprctl reload`. If `hold_key` is empty, the bind lines are written commented out.

## 9. Install layout (user level)
| Item | Path |
|---|---|
| Binary | `~/.local/bin/immersion` (+ symlink `immersion-nm-host`) |
| Data | `~/.local/share/language-immersion/data/` (lexicon.bin, forms.fst, forms_ascii.fst, tagger.bin, manifest.json, licenses/) |
| Overlay QML | `~/.local/share/language-immersion/overlay/` |
| Extension | `~/.local/share/language-immersion/extension/{chromium,firefox}/` |
| Config | `~/.config/language-immersion/config.toml` |
| State/logs | `~/.local/state/language-immersion/` (journald for daemon logs) |
| Cache | `~/.cache/language-immersion/` (nothing persistent of screen content) |
| Service | `~/.config/systemd/user/immersion.service` |

`immersion.service`:
```ini
[Unit]
Description=Language immersion daemon
PartOf=graphical-session.target
After=graphical-session.target
[Service]
ExecStart=%h/.local/bin/immersion daemon
Restart=on-failure
RestartSec=1
[Install]
WantedBy=graphical-session.target
```

One-time privileged step (installer asks first, prints the commands):
```bash
sudo sed -i -E 's/^#\s*(sr_RS@latin UTF-8)/\1/; s/^#\s*(sr_RS UTF-8)/\1/' /etc/locale.gen
sudo locale-gen
```
[VERIFY] exact `locale.gen` entry names on the machine; installer greps for `sr_RS` lines and shows what it will uncomment.

Packages required (Arch): `at-spi2-core`, `quickshell` [VERIFY repo/AUR name], `grim`, `tesseract`, `tesseract-data-srp_latn` [VERIFY name], `libnotify`, `rust` (build), `nodejs`/`npm` (extension build), `python` (data build).

## 10. AT-SPI usage (desktop provider)
- Enable: set `org.a11y.Status.IsEnabled = true` on the session bus while the daemon runs (restore previous value on exit). Qt apps may also need `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1` in the session env ([VERIFY]; `doctor` reports Qt apps with no tree).
- Map window → app: Hyprland client `pid` → AT-SPI application whose bus connection PID (`org.freedesktop.DBus.GetConnectionUnixProcessID`) matches (cache; refresh on miss).
- Choose the app's top-level frame whose `GetExtents(WINDOW)` size matches the Hyprland window size within 40 px (CSD shadows) and is `SHOWING`; tie → `ACTIVE` state.
- Point in window coords: `p_win = pointer - window.at - calib_offset`.
- Descend: `Component.GetAccessibleAtPoint(p_win, WINDOW)` repeatedly until a node implements `Text` or no child (max depth 32, each call within `atspi_timeout_ms`).
- `Text.GetOffsetAtPoint(p_win, WINDOW)` → offset (−1 → none). `GetStringAtOffset(offset, WORD)` → word + bounds; sentence via `GetStringAtOffset(offset, SENTENCE)` or `GetText(start-200, end+200)` with our own sentence split.
- Rects: `GetRangeExtents(start, end, WINDOW)` (one fragment) + per-char extents if the word wraps. Convert to global.
- Skip: role `PASSWORD_TEXT`, states `EDITABLE` (v1.0), `SENSITIVE=false` is fine.
- Style: `GetAttributeRun(offset, true)`.
