# Serbian Language Immersion for Omarchy — Development Plan v2

> Revision of the original plan. Section 0 lists what changed and why. Items marked **[VERIFY]** are facts the implementation agent must confirm on the target machine before relying on them.

---

## 0. What changed from v1 (summary)

| # | Problem in v1 | Change in v2 |
|---|---|---|
| 1 | The plan assumes AT-SPI gives screen coordinates. **On Wayland, applications do not know where their windows are**, so AT-SPI screen coordinates are missing, zero, or window-relative depending on toolkit. | Desktop geometry is computed as *window-relative AT-SPI extents + window origin from Hyprland IPC + per-toolkit offset correction*, validated in M0. This is now the main feasibility gate for desktop support. |
| 2 | Browser replacement is described as "replace text in the DOM". Changing page text breaks framework-managed pages (React/Vue keep references to text nodes), mutates editable fields, triggers page observers, and causes reflow. Reflow can move a *different* word under the cursor → flicker loop. | **"Render-over" model everywhere**: never change page/app content. Draw the English word in a pointer-transparent layer exactly over the Serbian word, hiding it with a matched background. Restore = remove the layer. One model for browser and desktop. |
| 3 | No defined hold-to-translate state machine, IPC protocol, stale-result rule, or implementation language. | Added explicit state machine (§3.3), target-generation IDs for stale-result safety (§4.4), a socket protocol (§4.3), and a recommended stack (§4.5). |
| 4 | "Display only one English word" conflicts with real vocabulary (*prekosutra* = "day after tomorrow", reflexive *se*, clitics). | Precise rule: one *equivalent*, normally one word, max 3 words, never explanations (§3.2). Flagged as a product decision. |
| 5 | Lexicon plan doesn't foresee the hard joins: English Wiktionary files Serbian under *Serbo-Croatian*, uses ijekavian headwords and accent marks; naive accent stripping destroys č/ć/š/ž; licences are share-alike/GPL. | Concrete source list, join rules (ekavian/ijekavian, accent stripping, digraph code points), coverage metrics, and a licence decision for the compiled data (§6). |
| 6 | Phase order: the Phase 0 browser PoC needs a lexicon that isn't built until Phase 2; the low-risk locale switcher is Phase 1 while the high-risk parts wait. | Reordered as **vertical slices**: browser slice first (with a seed lexicon), then full lexicon, then immersion controller, then desktop, then OCR (§7). |
| 7 | Plan targets Firefox first. Omarchy's default browser is Chromium, and Omarchy's web apps (WhatsApp, HEY, YouTube, etc.) run in Chromium. | Chromium MV3 extension is the first target; Firefox via the same WebExtension codebase second. One extension covers all Omarchy web apps. |
| 8 | Assumes Omarchy has a native runtime language switcher. I found none (the installer picks the language). Locale changes also need a one-time root step (`locale-gen`) and re-login/app restarts. Omarchy's own menus/bar are hardcoded English. | Immersion controller uses `~/.config/locale.conf` + session env, documents the one-time privileged step, and states clearly what will stay English (§5). **[VERIFY]** whether a newer Omarchy release adds a language command. |
| 9 | OCR fallback would read its own overlay; screen capture via portal+PipeWire is heavy for tiny regions. | Capture before drawing / exclude overlay; use wlr-screencopy (as `grim` does) on Hyprland with the portal as a portable fallback (§8). Same capture also feeds background-colour sampling for the desktop overlay. |
| 10 | Missing: password fields, editable fields, `text-transform`, English width > Serbian width, Cyrillic text on Serbian sites, diacritic-less text ("kuca"), English inflection (*kućama* → "houses"?), lost key-release events. | All handled explicitly (§3, §6). |
| 11 | Success criteria mostly qualitative. | Measurable acceptance criteria per milestone and an end-to-end latency budget (§9). |

Things v1 got right and that are kept: provider architecture, native-first preference, honesty about non-universal support, local-only privacy stance, licence auditing, the rapid-cursor stale-translation test, user-level installation.

---

## 1. Objective

Build a local-first, offline language-immersion tool for an Omarchy (Arch + Hyprland) desktop:

1. **Immersion mode** — switch the desktop and browser to Serbian (Latin script) where applications support it, and switch back exactly.
2. **Hold-to-translate** — while a key is held, the Serbian word under the pointer is visually replaced *in place* by a single English equivalent, then restored.

Initial pair: Serbian → English. Display/recognition script: **Serbian Latin**. Cyrillic text is accepted as input (transliterated losslessly before lookup).

### 1.1 Explicit support tiers (target for v1.0)

| Tier | Surface | Method |
|---|---|---|
| **Supported** | Chromium (Omarchy default) + all Omarchy web apps; Firefox | WebExtension, render-over in page |
| **Supported (after M4 gate)** | 1–2 named desktop apps, chosen in M0 from what is installed (candidates: Nautilus or Omarchy's new Files app, LibreOffice, a GTK4 GNOME app) | AT-SPI + Wayland overlay |
| **Experimental** | Any other app; terminals (Foot is Omarchy's current default); games | OCR + overlay |
| **Out of scope** | Browser-internal pages (`chrome://`, settings, menus), canvas-rendered web apps (e.g. Google Docs body), Omarchy's own menus/Waybar labels (hardcoded English), password fields | — |

### 1.2 Non-goals for v1.0
Other language pairs, vocabulary tracking/SRS, settings GUI, background reconstruction over images/gradients, broad game support, cloud translation.

---

## 2. Product decisions to confirm with the user (defaults chosen so work can proceed)

| Decision | Default in this plan |
|---|---|
| Multi-word equivalents | Allowed only when no single English word fits; max 3 words (*prekosutra* → "day after tomorrow"). |
| English inflection | v1.0 shows the base gloss; v1.1 matches number and tense where the analysis is unambiguous (*kućama* → "houses", *pisao* → "wrote"). |
| Cyrillic web pages | Hold-to-translate works on them. Optional "Latinise page" toggle (lossless Cyrillic→Latin) in the extension, off by default. |
| Hold key | Decided in M0 after conflict testing. First candidate: bare **Left Alt** (non-consuming). |
| Croatian/Bosnian Latin content | Not requested by default in `Accept-Language`; opt-in setting. |
| Strict Latin vs. more Serbian | Strict: gettext fallback excludes Cyrillic `sr`, so an app with only Cyrillic Serbian stays English. Configurable. |

---

## 3. Interaction specification

### 3.1 Behaviour
1. User holds the hold key.
2. The word currently under the pointer (even without movement) is resolved immediately.
3. The English equivalent fades in over the Serbian word (≈200 ms crossfade; the lookup itself starts at once).
4. Moving to another word: old overlay fades out, new one fades in, each bound to its own target ID.
5. Leaving a word, releasing the key, scrolling, changing focus/workspace, pressing any other key, or pressing a mouse button → the overlay is removed (fade ≤150 ms, logically removed at once).
6. `prefers-reduced-motion` / config → 0 ms transitions.

### 3.2 Display rules
- One equivalent, no notes. Normally one word; up to 3 when unavoidable.
- Casing mirrors the source: `kuća`→`house`, `Kuća`→`House`, `KUĆA`→`HOUSE` (digraph-aware: `LJUBAV`, `Ljubav`).
- Apply the source element's `text-transform`, font family/size/weight/style, colour, letter-spacing, text-shadow.
- Punctuation attached to the word stays visible (only the word box is covered).
- **Width rule** (English often longer): (a) fit if ≤ original width + trailing space; (b) else condense with `scaleX` down to 0.85; (c) else overflow to the right with background extended, never wrapping. Measured with the same font before display.
- Unknown word → show nothing (no flash). Low-confidence fallback results (e.g. diacritic-less match) may display; configurable.

### 3.3 State machine (shared by all providers)

```
IDLE ──key down──▶ ARMED ──hit-test ok──▶ RESOLVING(target_id) ──result & id current──▶ SHOWN(target_id)
  ▲                  │                        │                                         │
  │                  └─pointer on no word─────┤◀──── pointer leaves sticky rect ───────┘
  └──── key up / blur / scroll / other key / mouse button / timeout / provider error ───── (from any state)
```

- **Sticky rect**: while SHOWN, the target stays active while the pointer is inside the union of the original word box and the overlay box (prevents flicker when the overlay is wider).
- **Safety timeout**: max hold 60 s; also cancel on Hyprland `activewindow`/`workspace` events. Covers lost key-release events.
- Every exit path removes all overlays; there is no "restore content" step because content is never modified.

### 3.4 Never
- Never modify page/app text, DOM text nodes, input values or undo history.
- Never act on password fields (`input[type=password]`, AT-SPI role password text) or, in v1.0, inside editable fields.
- Never take focus or receive pointer input (overlay is pointer-transparent).

---

## 4. Architecture

### 4.1 Components

```
                 ┌────────────────────── lexicon core (Rust) ─────────────────────┐
                 │ normalise → analyse (form→lemma+features) → rank → gloss → case │
                 └───────────────┬───────────────────────────────┬────────────────┘
                     compiled to WASM                     native library
                                 │                               │
┌──────────────── Browser extension (MV3, TS) ─────┐   ┌──── immersiond (daemon) ─────────────┐
│ content script: hit-test, word segmentation,     │   │ hold state (Hyprland binds → ctl)    │
│ render-over layer (closed shadow root),          │◀─▶│ cursor polling (Hyprland IPC socket) │
│ in-page hold key; optional native-messaging link │   │ AT-SPI provider · OCR provider       │
│ to daemon for global hold key + shared config    │   │ capture (wlr-screencopy / portal)    │
└──────────────────────────────────────────────────┘   │ immersion controller (locale)        │
                                                       └───────────────┬──────────────────────┘
                                                            Unix socket (NDJSON)
                                                       ┌───────────────▼──────────────────────┐
                                                       │ overlay (Quickshell/QML layer-shell) │
                                                       └──────────────────────────────────────┘
```

Key choice: **the browser path has no native dependency.** The extension ships the lexicon as WASM + data file and works on its own. The daemon is needed only for desktop apps, the global hotkey and immersion mode. This gets the highest-value surface working first with the fewest moving parts.

### 4.2 Provider interfaces
- `Recogniser`: `hit_test(point) -> Option<Target{target_id, text, word_range, context, rect(s), style?, source}>`
- `Renderer`: `show(target_id, rect, style, english)`, `hide(target_id)`, `hide_all()`
- `Lexicon`: `resolve(word, context, features?) -> Option<Gloss{english, confidence, lemma}>`
- `Capture`: `region(rect) -> Pixels` (memory only, never written to disk)

### 4.3 Daemon ↔ overlay/extension protocol
Newline-delimited JSON over `$XDG_RUNTIME_DIR/language-immersion.sock` (mode 0600). Every message carries `v` (protocol version).
`hold{state,seq}`, `show{target_id,rect,style,text,anim_ms}`, `hide{target_id}`, `hide_all{}`, `heartbeat{seq}`, `resolve{req_id,text,context}` → `resolved{req_id,english,confidence}`.
**Overlay watchdog**: if no heartbeat for 300 ms, the overlay hides everything (covers daemon crash).

### 4.4 Stale-result guarantee
`target_id` is a monotonically increasing integer created at hit-test time. Every async result carries it; a renderer only displays a result whose `target_id` equals the current target. Lookups for superseded targets are cancelled where cancellable and discarded otherwise. Covered by a property test (§10).

### 4.5 Recommended stack (agent may change with written rationale)
- **Lexicon core + daemon: Rust** — `fst` crate for compact memory-mapped form index, `zbus`/`atspi` crates for AT-SPI, `tokio`; one binary, low idle use; same lexicon crate compiled to WASM for the extension.
- **Extension: TypeScript, Manifest V3**, one codebase for Chromium and Firefox.
- **Overlay: Quickshell (QML)** — one persistent full-output layer-shell surface per monitor, overlay layer, no keyboard interactivity, **empty input region** (click-through), items moved inside it. Avoids creating/moving surfaces per word.
- **Data pipeline: Python** (one-off compile step, reproducible, pinned inputs with checksums).
- M0 spikes may be throwaway Python.

---

## 5. Immersion controller

### 5.1 Mechanism
- **One-time privileged step** (documented, run by installer with explicit `sudo` prompt): enable Serbian Latin and Serbian locales in `/etc/locale.gen` and run `locale-gen`. **[VERIFY]** exact entry names in Arch's `locale.gen` (expected `sr_RS@latin UTF-8`, `sr_RS UTF-8`).
- **Per-user switch**: write `~/.config/locale.conf` (Arch supports a per-user override there) with e.g. `LANG=sr_RS.UTF-8@latin`, `LANGUAGE=sr@latin:sr_RS@latin` (plus `:sr` only if Cyrillic fallback is allowed). **[VERIFY]** how Omarchy's session (uwsm/Hyprland) loads environment and whether `~/.config/uwsm/env` or Hyprland `env =` lines must also be set; write to a sourced, owned file rather than editing user files in place, adding at most one `source` line.
- Snapshot original values to `~/.local/state/language-immersion/snapshot.json` before the first change; write changes via temp file + atomic rename; keep a journal so an interrupted switch can be completed or rolled back (`immersion recover`).
- Locale changes affect **new** processes. After switching: notify (via `notify-send`/mako) and list running GUI apps that need restarting; offer a re-login. Do not kill apps.

### 5.2 Per-application levers
| Surface | Lever |
|---|---|
| GTK/Qt/gettext apps | `LANGUAGE`/`LANG`; many Arch packages ship `sr@latin` catalogues — audit which installed apps do. |
| Chromium UI | Follows env locale on Linux. **[VERIFY]** whether Chromium's UI offers Serbian Latin or only Cyrillic. |
| Web content | Extension sets `Accept-Language: sr-Latn-RS, sr-Latn, sr;q=0.7, en;q=0.3` via `declarativeNetRequest` while immersion is on → sites serve Serbian versions. No browser policy files (would need root). |
| Firefox UI | `intl.locale.requested` in a `user.js`; **[VERIFY]** script of the Serbian language pack. |
| LibreOffice | Has a Serbian Latin UI translation (`sr-Latn`) — **[VERIFY]** package availability. |
| Date/time (Waybar clock etc.) | `LC_TIME` follows automatically. |
| Keyboard (optional) | Add a Serbian Latin layout through Omarchy's user input config so the user can type č ć š ž đ; Omarchy's bar shows a layout switcher when >1 layout. |
| Omarchy menus, Walker entries, Waybar labels | Hardcoded English → **documented as staying English**. |

### 5.3 Commands
`immersion on|off|status|doctor|recover`. `doctor` reports: locales generated, env actually seen by a new process, which running apps still use the old locale, which installed apps have Latin / Cyrillic / no Serbian catalogue.

---

## 6. Lexical database

### 6.1 Sources (audit versions and licences before bundling)
| Source | Role | Licence (as published) |
|---|---|---|
| **srLex 1.3** (CLARIN.SI) | Serbian form → lemma + MSD + UD features + corpus frequency | CC BY-SA 4.0 (earlier versions GPL-3.0) |
| **English Wiktionary via Wiktextract (kaikki.org)** — *Serbo-Croatian* entries | Main lemma → English gloss source; also forms in both scripts | CC BY-SA (+ GFDL) **[VERIFY]** |
| **apertium-hbs-eng** (v0.5.1) | Additional lemma↔lemma pairs with POS | GPL-3.0 |
| **Curated core table** (written for this project) | Hand-checked glosses for the ~500 most frequent lemmas, incl. function words and homographs | Project licence |
| OPUS-MT `sh-en` models (optional, later) | Background context disambiguation only | CC-BY-4.0 (models) |

**Licence decision**: keep code and data separately licensed. The compiled dictionary is a derivative of share-alike sources; if Apertium data is included, publish the compiled data under GPL-3.0 (CC BY-SA 4.0 is one-way compatible with GPLv3), otherwise CC BY-SA 4.0. Ship attribution in `data/licenses/`. Confirm before public release (not legal advice).

### 6.2 Join and normalisation rules (the hard part)
- **Serbo-Croatian ≠ Serbian**: Wiktionary entries cover Bosnian/Croatian/Serbian; prefer Serbian/ekavian variants, tag Croatian-only words.
- **Ekavian ↔ ijekavian**: Wiktionary headwords are often ijekavian (*mlijeko*), srLex is Serbian/ekavian (*mleko*). Build a reflex map (ije/je ↔ e) and use Wiktionary's listed ekavian alternates first.
- **Accent marks**: Wiktionary headwords carry tonal accents (e.g. *kȕća*). Strip **only** prosodic combining marks (grave, acute, double grave, inverted breve, macron, tilde) after NFD, then NFC. *Never* strip all combining marks — that destroys č ć š ž.
- **Digraph code points**: normalise U+01C4–U+01CC (DŽ/Dž/dž, LJ/Lj/lj, NJ/Nj/nj) to two-letter sequences; keep digraph awareness for casing.
- **Cyrillic → Latin**: deterministic, lossless direction (љ→lj, њ→nj, џ→dž, ђ→đ…). Never require Latin→Cyrillic (ambiguous: *konjunkcija*).
- **Diacritic-less input** (*kuca*, *dj* for đ): secondary index keyed on de-diacriticised forms; resolve collisions by frequency; mark lower confidence.
- **Gloss → single equivalent**: Wiktionary glosses are definitions ("to go (on foot)"). Extract the head term: drop parentheticals, leading "to " for display, take the first comma-separated item; reject glosses that are explanations ("used to indicate…"); route rejects to the curated table or mark unknown.
- **Clitics and homographs**: *je* (is / her), *sam* (am / alone), *se*, *li*, *da*, *ga*, *ću*… handled by the curated table + rules (§6.4), not by generic data.

### 6.3 Compiled format
- Pipeline: pinned downloads (checksums) → normalise → join → rank → emit:
  - `forms.fst` (normalised form → list of analysis IDs), `analyses.bin` (lemma, features, freq), `glosses.bin` (ranked English candidates per lemma+POS), `meta.json` (versions, licences, build hash).
- Memory-mapped; no full load needed. Benchmark against SQLite once (v1's request) and record numbers, but expect FST: ~6.9 M form entries in srLex compress well.
- Same files consumed by daemon (native) and extension (WASM).

### 6.4 Ranking (deterministic, v1.0)
Score each (lemma, POS, gloss) with: srLex frequency of the exact (form, lemma, MSD) → source rank of gloss → curated overrides → simple context rules (e.g. *je* after a pronoun/noun subject → "is"; *je* after a verb/preposition → "her"). Context = ±5 tokens from the hit-test.
Later (optional, async, never blocking): small local tagger or OPUS-MT sentence translation + alignment to re-rank, cached per sentence.

### 6.5 Coverage targets (measured on a held-out Serbian Latin sample: news + Wikipedia + UI strings)
- ≥ 97 % of running tokens analysed by morphology.
- ≥ 92 % of running tokens get a gloss.
- ≥ 90 % "acceptable gloss" on a 300-token hand-judged sample; 100 % on the curated top-500.

---

## 7. Milestones (vertical slices, each with an exit gate)

### M0 — Environment audit and spikes (timebox ≈1 week)
Produce `docs/m0-findings.md` with versions, measurements and go/no-go per item.
1. Versions: Omarchy, Hyprland, Quickshell/Qt, at-spi2-core, browsers, Tesseract + `srp_latn` data. Confirm current default browser/terminal/file manager (Omarchy has been changing these between releases).
2. Locale: generate locales, set per-user locale, confirm a new process sees it, list installed apps with `sr@latin` catalogues. Check whether Omarchy has any language command.
3. **Hold key**: Hyprland press bind + release bind with the non-consuming flag; confirm the app still receives the key; test release reliability when other modifiers are pressed/released in between; test candidate keys for conflicts (incl. AltGr on Serbian layouts).
4. **Cursor**: poll `cursorpos` on Hyprland's request socket at display rate; measure latency and CPU.
5. **AT-SPI geometry (critical)**: in 2–3 candidate desktop apps, get window-relative character extents and `GetOffsetAtPoint`; map to global coordinates using the Hyprland window origin (`clients`, matched by PID); measure error in px at scale 1.0 and a fractional scale, single and multi-monitor; record per-toolkit offsets. Also measure `GetAccessibleAtPoint` latency.
6. **Overlay**: Quickshell layer surface with empty input region — confirm click-through, no focus change, correct position across monitors and scales, no compositor animation (layer rule).
7. **Capture**: region capture via wlr-screencopy (`grim -g` equivalent) — latency for a 400×100 region; confirm no prompt; confirm portal path as fallback.
8. **Browser spike**: content script on a fixture page and on 3 real Serbian sites (one React-heavy): `caretPositionFromPoint` (fallback `caretRangeFromPoint`) → `Intl.Segmenter` word → verify the point is inside the word's client rect → draw render-over element.
9. OCR: Tesseract `srp_latn` on cropped UI text at 1×/2× upscale; word-box accuracy and latency.

**Gate**: browser spike works with zero page mutation; at least one desktop app has ≤ 2 px geometry error after correction — else desktop tier moves to "experimental" and the plan says so.

### M1 — Browser vertical slice (seed lexicon)
- Seed lexicon: curated top-2 000 lemmas + their srLex forms, compiled with the real pipeline (so formats are final).
- Extension: in-page hold key, hit-test, sticky rect, render-over layer in a closed shadow root (`position: fixed`, `pointer-events: none`), style copy, width rule, background from nearest opaque ancestor background colour; if an ancestor has an image/gradient, sample one `captureVisibleTab` per hold session (Chromium rate-limits this API — cache it) or fall back to a solid colour.
- All frames (`all_frames`), cancel on scroll/blur/visibilitychange/keydown/mousedown; re-measure rect each animation frame while shown.
- **Exit**: Playwright suite passes (§10), rapid-sweep test shows zero stale glosses, zero DOM mutations observed by a MutationObserver on fixture pages, works in Omarchy web apps.

### M2 — Full lexicon
- Full pipeline with all sources, join rules, ranking, curated table, coverage report generated on every build.
- English inflection (plural nouns, past tense) behind a flag.
- **Exit**: §6.5 targets met; lookup p99 < 1 ms native, < 3 ms WASM; extension bundle size recorded.

### M3 — Daemon + immersion controller
- `immersiond` (systemd user service), `immersion` CLI, socket protocol, Hyprland bind snippet in a sourced user file.
- Extension optional native-messaging link (global hold key, shared config). **[VERIFY]** native-messaging manifest path for Omarchy's Chromium build.
- Immersion on/off/recover/doctor; `Accept-Language` switching in the extension.
- **Exit**: 50 on/off cycles leave config byte-identical to the snapshot; killing the process mid-switch then `recover` restores a known state.

### M4 — Desktop provider (AT-SPI + overlay) for the 1–2 apps chosen in M0
- AT-SPI hit-test via window-relative coordinates + Hyprland window origin + toolkit offset; skip browsers/Electron (handled elsewhere or too slow).
- Text attributes from AT-SPI (family, size, weight, colour) with fallbacks (system font, size from glyph height, colour from capture).
- Background: capture the region **before** showing the overlay; median of a ring of pixels around the word box; if variance is above threshold, draw on the median colour anyway and log "non-uniform background".
- Overlay watchdog, heartbeat, hide-all on daemon exit.
- **Exit**: hit-test-to-first-frame p95 ≤ 60 ms; geometry error ≤ 2 px; no focus change or click interception across 1 000 scripted interactions.

### M5 — OCR provider (experimental)
- Only when AT-SPI yields nothing for the window under the pointer. Capture ~400×120 logical px around the pointer, upscale 2×, Tesseract `srp_latn`, pick the word box containing the pointer.
- Capture excludes our own overlay (capture before drawing; hide overlay for the capture if one is visible).
- Cache OCR per (window, region hash) for the hold session; nothing persisted.
- **Exit**: ≥ 85 % correct word on a fixed set of screenshots of Foot and one other app; p95 ≤ 350 ms; shown only when ready (no placeholder).

### M6 — Packaging and docs
User-level installer (with the one explicit `sudo` step), uninstall that restores the snapshot and removes binds/service/extension host, `doctor`, logs without screen content or hovered text (log word lengths and timings, not words, unless debug is enabled), support matrix in the README marked Supported/Experimental/Unsupported, licence notices, reproducible data build.

---

## 8. Platform notes and gotchas
- **Wayland coordinates**: treat any AT-SPI "screen" coordinate as untrusted; always request window-relative and transform. Qt and LibreOffice have had bugs in window-relative handling — the M0 per-toolkit correction table exists for this.
- **Accessibility cost**: AT-SPI must be enabled for apps to expose trees; Chromium/Electron need it forced and get slower. Enable per-app, not globally.
- **Hyprland binds**: use non-consuming binds for press/release so the key still reaches apps; `hyprctl` per event is acceptable (a few ms) but a direct socket write is better.
- **Fractional scaling / multi-monitor**: do everything in logical coordinates; convert to physical only for capture; test at 1.0, 1.25/1.5, 2.0 and with monitors of different scale.
- **Browser limits**: content scripts can't run on browser-internal pages or the extension store; canvas-rendered text isn't reachable; `<input>/<textarea>` text isn't reachable by caret APIs (skip in v1.0).
- **Omarchy churn**: defaults change between releases (terminal, file manager). Detect apps at runtime; never hardcode Omarchy paths; touch nothing under Omarchy's own directories.

---

## 9. Performance budget (measured, CI-tracked)

| Path | Budget (p95) |
|---|---|
| Lexicon lookup (native / WASM) | < 1 ms / < 3 ms |
| Browser: key-down or word-enter → first animation frame | ≤ 16 ms |
| Desktop AT-SPI: pointer on word → first frame | ≤ 60 ms |
| OCR: pointer settles → first frame | ≤ 350 ms |
| Overlay frame | ≤ 16 ms at 60 Hz |
| Idle daemon | ~0 % CPU, < 60 MB RSS (lexicon mmapped) |
| Crossfade | ≈200 ms in / ≤150 ms out (visual only) |

Cursor polling and capture happen only while the key is held.

---

## 10. Testing
- **Lexicon**: golden tests for inflection paradigms, homographs, digraph casing (`LJUBAV/Ljubav/ljubav`), digraph code points, accent stripping that preserves č/ć/š/ž, Cyrillic input, diacritic-less input; coverage report on every data build.
- **Extension (Playwright, Chromium + Firefox)**: fixture pages (plain, React app, iframes, `text-transform`, RTL-free mixed punctuation, long English glosses, gradients, scrolling containers, sticky headers); assertions: no DOM mutation outside our shadow host, overlay rect matches word rect ±1 px, correct casing, cancel paths.
- **Stale-result property test**: random pointer walks at high speed with injected lookup latency (0–200 ms jitter); assert the displayed gloss always belongs to the word under the pointer at render time.
- **Chaos tests**: kill daemon/overlay mid-display, drop the key-release event, change workspace mid-hold, unplug a monitor → overlay must be gone within 300 ms.
- **Immersion**: repeated on/off, interrupted switch + recover, snapshot equality.
- **Desktop**: scripted pointer moves (ydotool or Hyprland `movecursor` dispatcher) over known labels in the chosen apps; geometry error histogram.
- **Manual checklist** per release for each Supported app.

---

## 11. Privacy, security, reliability
- Fully offline normal path; the extension requests no network permissions beyond header modification.
- Screen pixels: memory only, smallest region, only while held, never logged or saved; overlay excluded from capture.
- Socket and state files are user-only (0600/0700). Native-messaging host restricted to our extension ID.
- Never modify app content → no "restoration" failure mode; overlays always removable by watchdog.
- Unsupported apps fail quietly (no overlay) and log one line per app per session.

---

## 12. Risks (updated)

| Area | Risk | Mitigation |
|---|---|---|
| Desktop geometry on Wayland | **High** | M0 gate; per-toolkit correction; fall back to "experimental". |
| Lexicon gloss quality (definition-style glosses, homographs) | Medium | Curated top-500 table; coverage/quality metrics; confidence threshold. |
| Data licensing (share-alike/GPL) | Medium | Separate data licence; attribution; confirm before public release. |
| Visual match over complex backgrounds | Medium–high | Uniform backgrounds supported; documented limitation elsewhere. |
| Locale switching | Low–medium | Needs one root step and restarts; strict Latin may leave some apps English. |
| Hold-key conflicts / lost release | Medium | Non-consuming binds, M0 testing, timeout + focus-change cancel. |
| Omarchy release churn | Medium | Runtime detection, no core-file edits, `doctor`. |
| OCR | Medium | Experimental tier only. |

---

## 13. Guidance for the implementation agent
1. Start with M0 and write findings down; update this plan where facts differ (mark each [VERIFY] as confirmed or changed).
2. Ship the browser slice before touching desktop overlay code.
3. Never change application content; if a design needs to, stop and document why.
4. Keep the lexicon one crate with native + WASM targets; one data format.
5. Benchmark every budget in §9 and keep the numbers in CI.
6. Treat every async result as possibly stale; check `target_id`.
7. Keep all changes user-scoped and reversible, except the single documented `locale-gen` step.
8. Write the support matrix from test results, not intentions.

---

## 14. Definition of done (v1.0)
- `immersion on` switches supported apps and web content to Serbian Latin after restart/re-login; `immersion off` restores the exact prior configuration.
- In Chromium, Firefox and Omarchy web apps, holding the key over a Serbian word (Latin or Cyrillic) shows one English equivalent in the word's place within one frame of the fade start, styled to match, and it disappears on leave/release with no page change, no focus change and no stale gloss under a rapid sweep.
- The same works in the 1–2 named desktop apps if the M0 gate passed, or the README clearly lists them as experimental.
- Everything runs offline, installs and uninstalls at user level (plus the one documented privileged step), and ships with licence notices and a reproducible data build.
