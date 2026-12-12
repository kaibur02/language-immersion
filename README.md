<h1 align="center">Language immersion — Serbian → English, in place</h1>

<p align="center">
Hold <b>Left Alt</b>, point at a Serbian word, and its English equivalent fades in <i>exactly over it</i><br>
in the same font, size, colour and background. Let go and the page is Serbian again.<br>
Built for <a href="https://omarchy.org">Omarchy</a> (Arch + Hyprland). Fully offline.
</p>

<p align="center">
  <img src="docs/media/browser-demo.gif" width="880" alt="Holding Left Alt over Serbian words in a browser: English fades in over each word">
</p>

<p align="center"><sub>Real recording: every English word above was drawn by the extension and the local daemon — nothing is typed into the page.
<a href="docs/media/browser-demo.mp4">MP4 version</a></sub></p>

<p align="center">
<img src="https://img.shields.io/badge/license-MIT%20(code)-green" alt="License: MIT for the code">
<img src="https://img.shields.io/badge/platform-Omarchy%20%2F%20Hyprland-1793d1" alt="Platform: Omarchy and Hyprland">
<img src="https://img.shields.io/badge/browsers-Firefox%20%C2%B7%20Chromium-ff7139" alt="Browsers: Firefox and Chromium">
<img src="https://img.shields.io/badge/privacy-100%25%20offline-2ea44f" alt="Privacy: fully offline">
</p>

---

## What it does

- **Hold-to-translate, in place.** A single English word covers the Serbian word on a background-matched plate,
  sitting on the original baseline. When English needs several words (*pisaću* → "will write",
  *prekosutra* → "day after tomorrow") they appear just above the line, tied to the word by a faint underline.
- **Grammar-aware.** A part-of-speech tagger reads the whole sentence, so the same dictionary word comes out
  as a plural, a tense or a comparison: *kuće* → "houses", *sam pisao* → "have written", *veći* → "bigger".
- **Everywhere you read.** Firefox and Chromium (including Omarchy web apps) through a browser extension;
  GTK and Qt desktop apps through accessibility text and a click-through overlay.
- **Immersion mode.** `immersion on` switches newly started apps to Serbian (Latin script);
  `immersion off` restores your previous settings exactly.
- **Private by design.** Everything runs locally. No text leaves the machine and nothing is logged.

| Before | Holding Left Alt |
|---|---|
| <img src="docs/media/browser-before.png" width="430" alt="Serbian article"> | <img src="docs/media/browser-after.png" width="430" alt="Same article with 'louder' shown in place over 'glasniji'"> |

## Why it matters

The best way to learn a language is to live in it, but full immersion is exhausting: one unknown word and you are
out of the article and into a dictionary tab. This keeps you in. Your browser, your file manager and your apps
can all be in Serbian, and help is one key away, exactly where your eyes already are, without breaking the page
or the flow. It is built for people learning Serbian for family, heritage, travel or love, a language that
mainstream learning apps serve poorly, especially in Latin script.

## Why open source

It is built on open linguistic work: the srLex lexicon, the UD Serbian-SET treebank, Apertium and Wiktionary.
Giving back in the same spirit is only fair. It also runs on everything you read, so you should be able to check
that no text ever leaves your machine. And the hard parts here, grammar-aware lookup and drawing over arbitrary
desktop text, are reusable well beyond one language pair.

## It reads the sentence, not just the word

<p align="center"><img src="docs/media/grammar.png" width="880" alt="Examples: kuće to houses, sam pisao to have written, pisaću to will write, veći to bigger, najlepša to most beautiful, nije to isn't, Cyrillic input, names left alone"></p>

The lexicon joins **1.8 million Serbian word forms** (srLex) with English Wiktionary, Apertium and a hand-checked
table of function words, covering about **95 % of running text**. The tagger (an averaged perceptron trained on
UD Serbian-SET) reaches 90 % on full morphology, 98.5 % on part of speech and 96 % on number. When it is unsure, the
plain dictionary form is shown instead of a guess. Personal names, numbers and unknown words show nothing.

## Desktop apps too

<p align="center"><img src="docs/media/desktop-gtk.png" width="880" alt="Real captures of a GTK4 window with English drawn over Serbian words"></p>

## Install

<p align="center"><img src="docs/media/install.gif" width="880" alt="Terminal: make install, immersion doctor, immersion lookup"></p>

```bash
git clone https://github.com/kaibur02/language-immersion && cd language-immersion
gh release download data -D data/generated     # the compiled lexicon + tagger (or build them, see below)
make install                                   # user-level only: ~/.local, two user services, a Hyprland module
immersion doctor                               # checks every part and prints the fix for anything missing
```

`make install` needs no root. It:
- installs the daemon and overlay as user services (`immersion`, `immersion-overlay`);
- writes `~/.config/hypr/language-immersion.lua` and requires it from `hyprland.lua` between marker comments;
- registers the native-messaging host for Firefox and every Chromium-family browser present;
- adds the extension to Omarchy's Chromium `--load-extension` line;
- tells Firefox not to open its menu bar on a bare Alt.

**Firefox** keeps only signed add-ons. Sign it privately (unlisted, never published) with your own
[AMO API key](https://addons.mozilla.org/developers/addon/api/key/), then click **Add**:

```bash
tools/sign-firefox.sh
```

**Chromium and web apps** load the extension after a restart.

### Immersion mode (Serbian Latin interface)

Generate the locale once, then switch it on and off whenever you like:

```bash
sudo sed -i -E 's/^#\s*(sr_RS@latin UTF-8)/\1/' /etc/locale.gen && sudo locale-gen
immersion on        # new apps open in Serbian (Latin); the Omarchy shell and file pickers restart
immersion off       # restores your previous settings exactly
```

About 60 common programs (coreutils, bash, sudo, glibc messages…) only ship *Cyrillic* Serbian, and glibc falls
back to it, so terminal messages would come out half Cyrillic. One optional root step writes exact Latin
transliterations into a directory no package uses and keeps them current with a pacman hook:

```bash
sudo ~/.local/share/language-immersion/system/install-latin-catalogs.sh      # --remove undoes it
```

Websites are asked for Serbian Latin (`Accept-Language` and Firefox's website-language list) while immersion is on.
Interfaces without a Serbian Latin translation stay English: Firefox's own menus, Omarchy's bar and menus (Omarchy
ships Serbian in Cyrillic only), Chromium's UI (Cyrillic pack only), Claude, kitty, btop and others.

## How it works

<p align="center"><img src="docs/media/architecture.png" width="880" alt="Architecture: Left Alt, Hyprland global shortcut, Quickshell overlay, immersion daemon with lexicon, tagger and grammar, browsers via native messaging, desktop apps via AT-SPI"></p>

- **No process per key press.** Hyprland sends the hold as a global shortcut straight to the overlay.
- **Pages are never modified.** The English lives in a pointer-transparent layer in a closed shadow root,
  in the browser's top layer. Restoring is just removing that layer.
- **Desktop geometry.** GTK4 reports wrong word rectangles over AT-SPI, so word edges are found by binary search
  on the character-at-point query and corrected with Pango glyph widths (±1 px). From pointer to overlay takes about 15 ms.

## Commands

| | |
|---|---|
| `immersion status` | daemon state, connected browsers and overlay |
| `immersion doctor` | checks every part and prints fixes |
| `immersion lookup "Juče sam pisao pismo." pisao` | how a word resolves (lemma, tags, construction, English) |
| `immersion on` / `off` | immersion mode |
| `immersion reload` | re-read `~/.config/language-immersion/config.toml` |
| `immersion install-binds` | rewrite the Hyprland hold-key module after changing `hold_key` |

Logs: `journalctl --user -u immersion -u immersion-overlay`.

## Support

| | |
|---|---|
| Firefox, Chromium, Omarchy web apps | supported |
| GTK4/GTK3 and Qt apps that expose accessibility text (Files, GNOME apps…) | supported (verified on GTK4) |
| Terminals, canvas-drawn text, games | not yet (an OCR provider is planned) |
| `about:` / `chrome://` pages, password and editable fields | never touched |

While the daemon runs, it keeps the session's accessibility switch on so GTK and Qt apps expose their text.
If you notice any slowdown, set `[providers] atspi = false` in the config. Browsers keep working.

## Build from source

```bash
tools/fetch-data.sh                                   # ≈ 450 MB of sources into data/sources/
python3 -m venv .buildvenv && .buildvenv/bin/pip install lemminflect
make data          # lexicon (~70 s) + tagger (~15 s)
make test          # golden grammar set
make install
make test-browser  # headless Chromium + Firefox against the running daemon
```

Layout:
- `immersion/`: daemon, lexicon, grammar, tagger, AT-SPI, CLI
- `overlay/`: Quickshell overlay
- `extension/`: WebExtension
- `build/`: data pipeline
- `data/curated/core.tsv`: hand-checked glosses
- `packaging/`: installer, units, Latin catalogs
- `docs/m0-findings.md`: device audit and design decisions

The demos are reproducible from `docs/demo-src/` and `extension/tests/demo-*.mjs`.

Uninstall: `make uninstall` (keeps your config).

## What's next

- **An OCR provider** for text that has no accessibility layer: terminals, canvas-drawn pages and games.
- **A native-speaker review** of the hand-checked gloss table (`data/curated/core.tsv`). Corrections from Serbian
  speakers are very welcome.
- **Under consideration: other language pairs.** The pipeline is built around Serbian today; generalising the
  lexicon and tagger build would open it to other languages with open lexicons.

This project is actively maintained and regularly updated. Issues and pull requests are welcome, especially
from Serbian speakers.

## Licences

Code: [MIT](LICENSE). The compiled data is GPL-3.0, because it includes Apertium data; the other sources are
CC BY-SA 4.0. See [data/licenses/ATTRIBUTION.md](data/licenses/ATTRIBUTION.md).
The curated table has not yet been reviewed by a native Serbian speaker.
