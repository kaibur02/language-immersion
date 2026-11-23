# Serbian Language Immersion for Omarchy — Build Specification

This folder is the complete build specification. It supersedes `serbian-language-immersion-plan-v2.md` (kept for history). An implementation agent should be able to build the whole system from these files, in this order:

| File | Contents | Read when |
|---|---|---|
| `00-README.md` | Product decisions, glossary, reading order | First |
| `01-ARCHITECTURE.md` | Components, processes, data flows, repo layout, crates, threading | Before writing any code |
| `02-INTERACTION-AND-RENDERING.md` | State machine, hit-testing, in-place vs above-line layout, browser and desktop renderers, animation, edge cases | Building the extension, overlay, desktop providers |
| `03-LEXICON-AND-GRAMMAR.md` | Data sources, compile pipeline, binary format, tagger, English inflection, curated tables, resolver algorithm | Building the lexicon and resolver |
| `04-INTERFACES-AND-CONFIG.md` | Rust traits, wire protocol schemas, native messaging, extension messages, config file, CLI, file paths, Hyprland/systemd snippets | While coding every component |
| `05-BUILD-PLAN.md` | Ordered build steps with "done when" checks, fallback branches for unverified facts, test plan, gap audit | Driving the build |

---

## 1. Product decisions (final)

| # | Decision |
|---|---|
| D1 | **Script**: Serbian Latin everywhere we display. Cyrillic input is transliterated losslessly to Latin before lookup. |
| D2 | **Display mode — IN-PLACE**: if the resolved English is a single word (one token, no spaces; hyphenated words and contractions such as `isn't` count as one), it covers the Serbian word exactly, matching font, size, weight, colour and background, as seamlessly as possible. |
| D3 | **Display mode — ABOVE-LINE**: if the English is several words (no 1:1 equivalent, or grammar needs an auxiliary, e.g. *pisaću* → "will write"), it appears **above the line the pointer is on**, centred on the hovered word, without changing the size or layout of the current line. The Serbian word stays visible with a faint underline linking it to the label. If there is no room above, it goes below. |
| D4 | **Single word too wide to fit in place**: condense horizontally down to 80 %; if still too wide, use ABOVE-LINE. Configurable (`wide_single_word = "above" \| "overflow"`). |
| D5 | **Grammar — chosen approach: context-aware inflection for a defined set of grammar points, with base-form fallback.** A small part-of-speech tagger reads the sentence; English is inflected for noun number, verb tense/person/form, adjective/adverb degree, and pronoun case/possession; Serbian auxiliaries and clitics map to English auxiliaries (*ću* → "will", *bih* → "would", perfect *sam* → "have"). When the tagger is not confident about the feature that matters, the plain dictionary form is shown. **Not attempted**: articles (*a/the*), word order, aspect nuance, case-driven preposition meaning (except a few rules), idioms spanning several Serbian words. Rationale in `03` §6. |
| D6 | **Hold key**: not chosen yet. Every component reads it from config (`[input] hold_key`); the Hyprland snippet uses a variable. Nothing hard-codes a key. |
| D7 | **Never modify app or page content.** Everything is drawn in a separate, pointer-transparent layer. "Restore" = remove the layer. |
| D8 | **Offline.** No network calls at runtime. Data is downloaded once at build time. |
| D9 | **One brain**: a single Rust daemon owns the lexicon, grammar, desktop recognition and immersion mode. The browser extension and the Wayland overlay are thin clients. |
| D10 | **Unknown word / no gloss** → nothing is shown (no flash, no placeholder). Numbers, URLs, punctuation and non-Serbian words are ignored. |
| D11 | Personal names with no dictionary entry are not translated. |

## 2. Glossary
- **Hold**: the key is down (from any source).
- **Target**: one hovered Serbian word, identified by a monotonically increasing `target_id`.
- **Gloss**: the English text to show for a target, after grammar.
- **Plate**: the solid rectangle, coloured like the background, that hides the Serbian word in IN-PLACE mode or backs the label in ABOVE-LINE mode.
- **Provider**: a way of finding text under the pointer (`browser`, `atspi`, `ocr`).
- **[VERIFY]**: an environment fact the build must confirm. Every [VERIFY] has a fallback in `05-BUILD-PLAN.md` §2, so the build never stalls on it.

## 3. Support tiers at v1.0
| Tier | Surfaces |
|---|---|
| Supported | Chromium (Omarchy default) incl. Omarchy web apps; Firefox |
| Supported if calibration passes | GTK3/GTK4 and Qt5/Qt6 apps that expose AT-SPI text (e.g. Nautilus/Files, GNOME apps, Qt apps) |
| Experimental | Everything else via OCR (terminals such as Foot, LibreOffice until calibrated, Electron apps without a11y) |
| Unsupported | Browser-internal pages (`chrome://`), canvas-rendered web text, password and editable fields, Omarchy's own English menus/Waybar labels |
