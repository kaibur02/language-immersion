# 05 — Build Plan

Build in this order. Each step has a **Done when** check; do not start the next stage until the stage's gate passes. Steps inside a stage can run in parallel.

```mermaid
flowchart LR
  S0["Stage 0<br/>Environment audit"] --> S1["Stage 1<br/>Workspace + protocol"]
  S1 --> S2["Stage 2<br/>Lexicon + grammar"]
  S1 --> S3a["Stage 3<br/>Daemon core + CLI"]
  S2 --> S4["Stage 4<br/>Browser extension"]
  S3a --> S4
  S3a --> S5["Stage 5<br/>Immersion controller"]
  S3a --> S6["Stage 6<br/>Overlay + desktop AT-SPI"]
  S6 --> S7["Stage 7<br/>OCR provider"]
  S4 --> S8["Stage 8<br/>Install, docs, release checks"]
  S5 --> S8
  S7 --> S8
```

## 1. Stages

### Stage 0 — Environment audit (write `docs/m0-findings.md`)
| # | Task | Done when |
|---|---|---|
| E1 | Record versions: Omarchy, Hyprland (`hyprctl version`), Quickshell, Qt, GTK, at-spi2-core, Chromium, Firefox (if any), grim, Tesseract + languages (`tesseract --list-langs`), Rust, Node, Python | file lists all |
| E2 | Resolve every [VERIFY] in §2 below; record result and the branch taken | table filled |
| E3 | Confirm default browser/terminal/file manager (Omarchy changes these between releases) and update `browser_classes`/`terminal_classes` defaults | defaults updated |

### Stage 1 — Workspace and protocol
| # | Task | Done when |
|---|---|---|
| W1 | Cargo workspace with crates from 01 §4; CI script `scripts/check.sh` (fmt, clippy -D warnings, test) | `check.sh` passes |
| W2 | `protocol` crate: all messages of 04 §2 with serde + schemars; round-trip tests; schema export | schema file generated; TS types generated |
| W3 | `extension/` skeleton: esbuild, two manifests, generated protocol types, Playwright config | `npm run build` outputs both dist folders |

### Stage 2 — Lexicon and grammar (`03`)
| # | Task | Done when |
|---|---|---|
| L1 | `data/sources.toml` + `tools/fetch-data.sh` (download, sha256 verify, unpack to `data/sources/`, git-ignored) | all inputs present, hashes pinned |
| L2 | `normalize_key`, `ascii_fold_key`, Cyrillic translit, tokenizer + unit tests (incl. `kȕća→kuća`, `ćȁo→ćao`, `LJUBAV`, `Ǉubav`, `љубав→ljubav`, `pisaću`) | tests pass |
| L3 | srLex parser → normalized analyses; tagset alignment to UD | count of forms/lemmas logged; matches srLex docs order of magnitude (~6.9 M rows) |
| L4 | kaikki parser + gloss extraction (03 §4); apertium `.dix` parser | unit tests on 30 hand-picked entries |
| L5 | Join + rank (03 §5); English forms (03 §7.3) | coverage report produced |
| L6 | Author `curated/core.tsv`, `rules.toml`, `english_irregular.tsv` (03 §10) from the top-600 list + unglossed top-500 | all §7.1/§7.2 rows present; report shows 0 unglossed function words |
| L7 | Tagger: train/eval (03 §6) | MSD ≥ 90 %, UPOS ≥ 96 %, Number ≥ 95 % on UD test |
| L8 | Emit binary files (03 §9) + `manifest.json`; `Lexicon::open` + `resolve` | golden test suite (§3.1) passes; p99 < 1 ms |
| L9 | `immersion lookup` debug command | prints lemma/tags/construction/english |
**Gate L**: on a held-out Serbian Latin sample (UD test + 2 000 tokens of news/Wikipedia/UI strings): ≥ 97 % of tokens analysed, ≥ 92 % glossed; a 300-token hand-judged sample ≥ 90 % acceptable; 100 % of golden rows (§3.1) pass.

### Stage 3 — Daemon core and CLI
| # | Task | Done when |
|---|---|---|
| D1 | Socket server, hello/welcome, hub actor, config load/reload, logging policy (no text unless `debug.log_text`) | integration test with 3 fake clients |
| D2 | Hold arbitration + `immersion hold down/up` (< 5 ms) + max-hold timeout | test: lost `up` cancels after timeout |
| D3 | `resolve` handling with LRU caches | 10 k random resolves, no panic, p99 < 1 ms |
| D4 | `nm-host` bridge (length-prefixed ↔ NDJSON) | test with a fake browser process |
| D5 | systemd unit, `status`, `doctor` (checks list in 04 §6 — stub checks for later stages return "not built") | `doctor` runs |

### Stage 4 — Browser extension (`02` §4)
| # | Task | Done when |
|---|---|---|
| B1 | Background: native port, reconnect, cache, hold fan-out, `page_hold`, capture, DNR rule | unit tests with mocked chrome API |
| B2 | Content: pointer tracking, frame ownership, hold handling, cancel rules | Playwright: hold/cancel matrix |
| B3 | Hit-test, block text, segmentation, sentence, offset conversion UTF-16 → scalar | fixture tests incl. split inline elements, emoji before word |
| B4 | Style capture, background resolution (simple + complex via capture) | pixel tests on light/dark/gradient fixtures |
| B5 | Layer host (popover top layer, fullscreen re-parenting, re-append), plate/label rendering, baseline, width rule, ABOVE_LINE placement & clamping, underline | pixel test: in-place text baseline within ±1 px; label never overlaps hovered line |
| B6 | State machine + target ids + sticky rect + rAF reposition + mutation hide + scroll hide/re-hit | stale-result property test (§3.2) passes |
| B7 | Stable key/ID, Firefox build, packaging into install dir | both builds load; Chromium ID matches host manifest |
**Gate B**: Playwright suite green on Chromium and Firefox; zero page DOM mutations outside our host (MutationObserver audit on all fixtures); works in an Omarchy web app window.

### Stage 5 — Immersion controller (`04` §7)
| # | Task | Done when |
|---|---|---|
| I1 | Snapshot, journal, on/off/recover, environment.d + systemd env + locale.conf | 50 on/off cycles → state byte-identical to snapshot |
| I2 | Stale-app detection via `/proc/<pid>/environ` + notification | lists running apps correctly |
| I3 | Extension Accept-Language toggle | header verified in a request log |
| I4 | `doctor` locale checks | reports missing locale with exact sudo commands |

### Stage 6 — Overlay + desktop AT-SPI (`02` §5, `04` §10)
| # | Task | Done when |
|---|---|---|
| O1 | `ui/overlay` QML: per-monitor click-through surfaces, socket client, heartbeat watchdog, Plate/Label items, measure replies | manual: clicking through works; no focus change (Hyprland `activewindow` unchanged) |
| O2 | Supervisor in daemon (spawn, restart, backoff) | killing overlay → back within 1 s |
| H1 | Hyprland client: request socket (`j/cursorpos`, `j/clients`, `j/monitors`), event socket2 subscription, window-under-pointer (workspace, floating/fullscreen order, ignore layers) | unit tests against a mock socket with recorded JSON |
| A1 | AT-SPI connection, IsEnabled toggle, PID→app map, frame match | lists apps and frames |
| A2 | Hit-test chain + word/sentence/extents/attributes with timeouts | `immersion debug atspi-at-pointer` prints the word under the pointer |
| C1 | Capture via `grim -g "x,y wxh" -t ppm -` (physical px), ring sampling, line cache | 400×100 region < 30 ms |
| K1 | **Calibration**: probe apps `tools/calibrate/{gtk4,qt6}_probe.py` show a window with a label `KALIBRACIJA` and a 6×6 magenta (#FF00FF) square drawn at the label's top-left. `immersion calibrate` launches each probe, waits for the window, reads the label's AT-SPI extents (WINDOW), captures the window region, finds the magenta square, computes `dx,dy = marker_global - (window.at + atspi_xy)`. Repeats for each monitor scale present. | offsets saved; re-run error ≤ 1 px |
| G1 | Desktop loop: poll, hit-test, resolve, measure, layout, show/hide, cancellation | §3.4 desktop tests pass |
**Gate G**: for each calibrated toolkit, geometry error ≤ 2 px on 50 sampled words; p95 pointer-on-word → first frame ≤ 60 ms; no focus/click interference in 1 000 scripted moves. Toolkits failing the gate are marked Experimental in the support matrix (not a build failure).

### Stage 7 — OCR provider (experimental)
| # | Task | Done when |
|---|---|---|
| R1 | Warm Tesseract instance (`srp_latn`, PSM 6, TSV/word boxes) on a worker thread | 1 000 calls without leak |
| R2 | Region: 480×140 logical around pointer, clipped to window; preprocess: grayscale; if mean luminance < 0.5 invert; upscale ×2 if estimated x-height < 10 px | — |
| R3 | Choose the word box containing the pointer (± 3 px); line text = words with the same `line_num`; style from box height + contrast cluster; family from terminal/UI font rules | ≥ 85 % correct on `tests/fixtures/ocr/` set |
| R4 | Cache per (window address, region hash) for the hold session; never written to disk | — |

### Stage 8 — Install, docs, release checks
| # | Task | Done when |
|---|---|---|
| P1 | `packaging/install.sh`: build (or use prebuilt), copy files (04 §9), native host manifests with stable ID, systemd enable, Hyprland source line + binds file, optional sudo locale step, extension install (§2 V7), run `doctor` | fresh user account install succeeds |
| P2 | `uninstall.sh`: `immersion off`, remove everything we added, remove source line, `hyprctl reload`, disable service | system diff after uninstall = empty (except opted-in locales) |
| P3 | README: install, set hold key, supported matrix (from test results), privacy, licences | reviewed |
| P4 | Release checklist §4 | all ticked |

## 2. [VERIFY] items and fallback branches

| # | Fact to confirm | If true | If false (fallback) |
|---|---|---|---|
| V1 | `caretPositionFromPoint` available in installed Chromium | use it | `caretRangeFromPoint` |
| V2 | Kaikki per-language Serbo-Croatian JSONL URL | download it | download full raw extract, stream-filter `lang_code=="sh"` |
| V3 | `lemminflect` data licence is permissive | use it | AGID + rules + irregular list |
| V4 | Quickshell property names (`mask: Region {}`, `WlrLayershell.*`, `exclusionMode`) & `Quickshell.Io` socket client | use as specified | if no socket client in QML: overlay reads NDJSON from **stdin** (daemon spawns it and writes to its stdin; `Process`/stdin API) |
| V5 | Hyprland `bindn`/`bindrn` flags & layer rule syntax for installed version | as specified | release via `bindr` (consuming) and document; layer rule omitted if syntax unknown (fades still work, only open/close animation differs) |
| V6 | Chromium native messaging dir for Omarchy's build | as specified | write to every `~/.config/*chrom*/NativeMessagingHosts` that exists; `doctor` tests a round trip |
| V7 | Omarchy Chromium honours `--load-extension` from `~/.config/chromium-flags.conf` | installer appends the flag (marker comments) | installer opens `chrome://extensions`, prints "enable Developer mode → Load unpacked → <path>" |
| V8 | Firefox can load the unsigned extension | — | document: temporary add-on, or sign as unlisted on AMO |
| V9 | Locale names in `/etc/locale.gen` and resulting `locale -a` names | as specified | adapt `[immersion] lang` to the generated name |
| V10 | Apps launched via Omarchy launchers (`uwsm app`) inherit systemd user env | no re-login needed | notify "log out and in" after `on`/`off` |
| V11 | AT-SPI `IsEnabled` makes GTK4/Qt expose text; Qt needs `QT_LINUX_ACCESSIBILITY_ALWAYS_ON` | as specified | add the env var via environment.d when providers.atspi = true |
| V12 | Tesseract binding crate builds against system libtesseract | use crate | thin FFI over the C API (`TessBaseAPICreate`, `SetImage`, `GetTSVText`) |
| V13 | grim available and wlr-screencopy allowed without prompt | use grim | xdg-desktop-portal Screenshot (interactive=false) per hold; if prompts appear, disable background sampling and use AT-SPI `bg-color` or the toolkit theme background |
| V14 | Chromium UI has Serbian Latin | documented as Latin | documented: Chromium UI stays Cyrillic or English (with `allow_cyrillic_fallback=false` it stays English) |

## 3. Test plan

### 3.1 Lexicon/grammar golden set (`tests/fixtures/golden.tsv`, ≥ 300 rows, authored in L6)
Columns: `sentence, word_index, expected_english, expected_mode`. Must include:
- Noun number: *Vidim kuće.* → "houses"; *Kuća je velika.* → "House", "is", "big".
- Perfect: *Juče sam pisao pismo.* → sam "have", pisao "written".
- Future: *Ja ću doći.* → "will", "come"; *Pisaću sutra.* → "will write" (multi).
- Conditional: *Ja bih išao.* → "would", "go".
- Copula negation: *On nije ovde.* → "isn't", "here".
- Pronouns: *Daj mi knjigu.* → "me"; *Mi smo ovde.* → "We", "are".
- Comparatives: *veći* → "bigger"; *najlepši* → "most beautiful" (multi).
- Cyrillic input: *Видим куће* → "houses".
- Diacritic-less: *kuca* → "house" with low_conf.
- Casing: *KUĆA* → "HOUSE"; *Ljubav* → "Love".
- Unknown/name: *Marko* → none.
- Confidence gate: an ambiguous form where the tagger is unsure → base form.

### 3.2 Stale-result property test (extension and daemon)
Random pointer walks over a 300-word paragraph at 1–20 px/ms; resolver latency randomly delayed 0–200 ms; assert at every rendered frame: every visible item's `target_id` == current target, and its text == expected gloss for the word under the pointer.

### 3.3 Browser fixtures (`extension/tests/fixtures/`)
plain article; React app re-rendering every 500 ms; nested iframes; modal `<dialog>`; fullscreen element; dark mode; gradient & image backgrounds; `text-transform`; links; narrow table cells; top-of-viewport words; wrapped hyphenated word; zoom 150 %; scrolling container.

### 3.4 Desktop tests (run on the target machine; `tests/desktop/run.sh`)
Use the calibration probe apps with a paragraph of known Serbian text; move the pointer with `hyprctl dispatch movecursor x y`; read overlay state via a debug socket command `overlay_state` (lists items + rects); compare to expected. Chaos: `kill -9` daemon/overlay mid-show; `hyprctl dispatch workspace 2` mid-hold; drop `hold up`.

### 3.5 Immersion tests
On/off ×50; kill during `on` then `recover`; `doctor` output snapshot.

### 3.6 Performance (CI-tracked where possible)
| Metric | Budget |
|---|---|
| resolve p99 (warm) | < 1 ms |
| browser hit-test → first frame | ≤ 16 ms |
| desktop AT-SPI pointer → first frame p95 | ≤ 60 ms |
| OCR p95 | ≤ 350 ms |
| idle daemon CPU / RSS | ~0 % / < 60 MB (+ mmapped data) |

## 4. Release checklist
- [ ] Gates L, B, G passed (G may mark toolkits experimental)
- [ ] Support matrix generated from test results
- [ ] No hovered text or screen content in logs (grep test with `log_text=false`)
- [ ] Licences and attribution present; data licence matches build flags
- [ ] `install.sh` + `uninstall.sh` verified on a clean user
- [ ] Hold key empty by default and `doctor` explains how to set it
- [ ] Curated table spot-checked by a Serbian speaker (or marked "unreviewed" in README)

## 5. Gap audit (checked while writing this spec)
| Gap found | Where resolved |
|---|---|
| AT-SPI screen coords unusable on Wayland | 04 §10, K1 calibration |
| Lexicon in the browser would reload in a short-lived MV3 worker | D9: daemon is the single lexicon; native port keeps worker alive |
| Browser and daemon word boundaries could disagree | 03 §8 forced boundaries from the client |
| UTF-16 (JS) vs scalar (Rust) offsets | 02 §4.2 step 6, protocol uses scalar offsets |
| Tagger features implemented twice (train vs runtime) | 03 §6.2 single Rust implementation |
| MTE tagset revisions differ between srLex and UD | 03 §6.4 align to UD features |
| Accent stripping deletes ć | 03 §3 step 4 |
| Wiktionary ekavian pages are redirects | 03 §4 `form_of/alt_of`, §5 step 3 |
| Overlay could be captured by background sampling | 02 §5.6 line cache |
| Page dialogs/fullscreen cover our layer | 02 §4.6 popover top layer + re-parenting |
| Extension ID changes break native messaging | 04 §3 stable key |
| Lost key-release leaves overlay up | 02 §1 timeout + focus/workspace cancel |
| Desktop text measurement needs the renderer's fonts | 02 §5.4 measure round trip |
| Locale change needs root once | 04 §9 explicit step; never automatic |
| Above-line label at top edge / narrow container | 02 §3.2 flip below + clamp |
| Function words with no English equivalent | 03 §10 curated policy (never empty) |
| Hold key undecided | D6: config-driven, binds generated, empty by default |
| Daemon crash leaves overlay visible | 01 §8 heartbeat watchdog |
| Omarchy defaults change between releases | E3 + config class lists |
