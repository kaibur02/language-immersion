# M0 findings — this machine, and what changed from the spec

Audit date: 2026-11-23.

## Environment

| Item | Found |
|---|---|
| Omarchy | 4.5.0-3, Hyprland **0.56.2 with Lua config** (`~/.config/hypr/*.lua`, not hyprlang) |
| Monitors | DP-2 1920×1080 @ (0,0); DP-1 2560×1440 @ (1920,−110), both scale 1 |
| Focus | `input:follow_mouse = 1` (focus follows the pointer) |
| Default browser | **Firefox 158** (release build). Chromium 155 is installed and runs Omarchy web apps |
| Quickshell | 0.3.2 (Omarchy build); `Quickshell.Io.Socket`, `GlobalShortcut` available |
| Python | 3.14, python-gobject + Atspi 2.62, PyQt6, PIL, numpy, python-evdev |
| Rust | **not installed** |
| Node | 26 (mise) |
| Tesseract | 5.5.3 with `eng`, `osd` only (no `srp_latn`) |
| grim | present; 8–19 ms for a small region |
| Locales | `sr_RS UTF-8` and `sr_RS@latin UTF-8` present but commented in `/etc/locale.gen` |
| AT-SPI | `IsEnabled` was false; Qt accessibility already forced on by Superwhisper's environment.d file |

## [VERIFY] results

| # | Result | Branch taken |
|---|---|---|
| V1 | `caretPositionFromPoint` works in Chromium 155 and Firefox 158 | as specified |
| V2 | kaikki per-language JSONL exists (385 MB, 70 k lines) | download it, stream-parse |
| V3 | LemmInflect is MIT | used at build time only |
| V4 | Quickshell has a `Socket` client and `GlobalShortcut` | overlay is a socket client **and** receives the hold key itself |
| V5 | **A release bind on a modifier keysym never fires on 0.56.2** (`o.bind_hold` on `ALT_L` never released; tested with real and uinput keys) | press on `ALT_L`, release on `code:64` with `ignore_mods`; both send global shortcut `language-immersion:hold` (pressed/released). Layer rule syntax: `hl.layer_rule({match={namespace=...}, no_anim=true, animation="none"})` |
| V6 | Chromium host dir `~/.config/chromium/NativeMessagingHosts` | written there and to every other Chromium-family config dir that exists |
| V7 | `--load-extension` works in Chromium 155 (Omarchy uses it) | our path is appended to Omarchy's existing comma-separated `--load-extension=` line (a second line would override theirs) |
| V8 | Firefox release only installs **signed** add-ons permanently | Firefox build is MV2 (persistent background; MV3 host permissions are opt-in on Firefox); `tools/sign-firefox.sh` signs it as *unlisted* on AMO |
| V9 | locale names: `sr_RS.UTF-8@latin` → `locale -a` shows `sr_RS.utf8@latin` | `doctor` prints the exact sudo commands |
| V10 | Omarchy launches apps through `uwsm app` → systemd user env | `systemctl --user set-environment` is enough, no re-login |
| V11 | Qt a11y env already set by Superwhisper | nothing to add |
| V12 | Tesseract has no Serbian data | OCR provider not shipped yet (config `ocr = false`) |
| V13 | grim works without prompts | used for background/colour sampling |
| V14 | not checked (needs immersion on) | — |

## Deviations from the spec (objective unchanged)

1. **Python instead of Rust.** Rust is not installed and every hot path measured fast
   enough in Python: resolve p99 ≈ 0.2 ms (spec: < 1 ms), daemon start 0.2 s, desktop
   pointer → show ≈ 15 ms (spec: ≤ 60 ms). Lexicon is a 109 MB read-only, mmapped SQLite
   file instead of FST files; the tagger is the specified averaged perceptron
   (UD test: MSD 90.1 %, UPOS 98.5 %, Number 96.0 % — all spec gates met).
2. **Hold key path.** No process is spawned per key press: Hyprland → global shortcut →
   the Quickshell overlay → daemon socket. The `immersion hold down|up` CLI still exists.
3. **No measure round trip.** The overlay chooses in-place vs above-line itself using Qt
   `TextMetrics` in the same font; the daemon only sends the word box, text, font, colours.
4. **GTK4 AT-SPI quirks.** `GetRangeExtents` is wrong in GTK 4.24 (ignores line breaks,
   ~10 % narrow) and `GetCharacterExtents` returns zero boxes. Word boxes come from binary
   search on `GetOffsetAtPoint`, which returns the *nearest caret* in GTK; the code detects
   that behaviour and corrects edges with Pango glyph widths (±1 px). SCREEN coordinates are
   unusable on Wayland as predicted; WINDOW coordinates match Hyprland's window geometry
   exactly (calibration offset 0 for GTK4 here, still configurable).
5. **Cancel rules.** With focus-follows-mouse, `activewindow` changes whenever the pointer
   crosses windows, so it only refreshes the window index; workspace changes still cancel.
6. **Space after a word.** English may use at most 20 % of the following space, so the
   replaced word never touches the next one (the spec allowed the whole space).
7. **Two systemd user units** (`immersion`, `immersion-overlay`) instead of the daemon
   supervising Quickshell; systemd restarts either one.
8. **Desktop heartbeat** only runs while something is held or shown (no 10 Hz wakeups at idle).

## Gloss quality
- Gloss filter rejects definition phrases only ("used to", "form of"…), on word boundaries;
  the earlier substring filter had dropped real meanings such as "letter" and "used".
- The 450 most frequent glossed lemmas were reviewed; ~60 overrides added to
  `data/curated/core.tsv` where Wiktionary's first sense is not the everyday one
  (*pismo* letter, *mreža* network, *račun* bill, *sat* hour, nationality adjectives).
- Golden set: 35/35. A Serbian speaker should still spot-check `core.tsv`.

## Not done yet
- OCR provider for terminals (needs `srp_latn` tessdata).
- `immersion calibrate` command (GTK4 offset measured 0 here by direct comparison).
- Golden set is 35 rows, not the spec's 300.
- Firefox add-on signing needs the user's own AMO API key.
