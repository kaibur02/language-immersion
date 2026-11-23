# 01 — Architecture

## 1. Process model

```mermaid
flowchart LR
  subgraph Browser["Chromium / Firefox"]
    CS["Content script<br/>(every frame)<br/>hit-test · render layer"]
    BG["Background worker<br/>hold fan-out · cache · DNR headers"]
    CS <-->|runtime messages| BG
  end
  NM["immersion nm-host<br/>(stdio ↔ socket bridge,<br/>spawned by browser)"]
  BG <-->|native messaging<br/>JSON, length-prefixed| NM

  subgraph Daemon["immersion daemon (systemd --user)"]
    HUB["Session hub<br/>hold state · target ids · routing"]
    LEX["Lexicon + grammar<br/>(mmapped data)"]
    DESK["Desktop pipeline<br/>Hyprland IPC · AT-SPI · capture · OCR"]
    IMM["Immersion controller<br/>locale snapshot/apply/restore"]
    HUB --- LEX
    HUB --- DESK
    HUB --- IMM
  end
  NM <-->|Unix socket NDJSON| HUB

  OV["Overlay (Quickshell QML)<br/>layer-shell, click-through,<br/>one surface per monitor"]
  OV <-->|Unix socket NDJSON| HUB

  HYPR["Hyprland binds<br/>immersion hold down/up"] -->|immersion CLI → socket| HUB
  CLI["immersion CLI<br/>on/off/status/doctor/…"] -->|socket| HUB
  HYPRIPC["Hyprland IPC sockets<br/>(cursorpos, clients, events)"] <--> DESK
  ATSPI["AT-SPI bus"] <--> DESK
  CAP["grim / wlr-screencopy"] <--> DESK
```

| Process | Lifetime | Language | Responsibility |
|---|---|---|---|
| `immersion daemon` | systemd user service, always on | Rust | All logic: lexicon, grammar, hold arbitration, desktop recognition, layout decisions for desktop, immersion mode |
| `quickshell -p …/overlay` | child of daemon, restarted if it dies | QML | Draws desktop plates/labels. No logic beyond positioning and animation |
| `immersion nm-host` | spawned by the browser per extension connection | Rust (same binary) | Byte bridge between browser native messaging and the daemon socket |
| Extension | browser | TypeScript (MV3) | Page hit-testing, style capture, page rendering (pages are rendered by the extension, never by the Wayland overlay) |
| `immersion <cmd>` | short-lived | Rust (same binary) | CLI, Hyprland hold events |

One Rust binary `immersion` with subcommands keeps packaging simple.

## 2. Data flow — browser hover

```mermaid
sequenceDiagram
  participant K as Key (page or Hyprland)
  participant CS as Content script
  participant BG as Background
  participant D as Daemon
  K->>CS: hold down (in-page keydown) / via D→BG broadcast
  CS->>CS: hit-test at last pointer pos → word, sentence, rect, style
  CS->>CS: target_id = ++counter
  CS->>BG: resolve{target_id, sentence, word_start, word_end}
  BG->>BG: cache hit? → reply
  BG->>D: resolve (via nm-host)
  D->>D: normalise → tokenise → tag → pick lemma → gloss → inflect → case
  D-->>BG: resolved{req_id, gloss, mode_hint, confidence}
  BG-->>CS: resolved
  CS->>CS: if target_id still current → layout (in-place / above-line) → fade in
  K->>CS: hold up / pointer leaves sticky rect
  CS->>CS: fade out → remove nodes
```

## 3. Data flow — desktop hover

```mermaid
sequenceDiagram
  participant H as Hyprland bind
  participant D as Daemon
  participant HY as Hyprland IPC
  participant A as AT-SPI app
  participant O as Overlay
  H->>D: hold down
  loop every frame while held
    D->>HY: cursorpos
    D->>D: pointer moved ≥2px or new? find window under pointer (cached clients)
    alt window is a browser
      D->>D: skip (extension handles it)
    else app has AT-SPI text
      D->>A: accessible/offset/word/extents/attributes at point (WINDOW coords)
      D->>D: window-relative → global (window origin + calibrated offset)
    else
      D->>D: OCR provider (capture region, Tesseract)
    end
    D->>D: capture background ring (before drawing), resolve gloss, choose layout
    D->>O: show{target_id, rects, style, text, mode}
  end
  H->>D: hold up
  D->>O: hide_all
```

## 4. Repository layout

```text
language-immersion/
├── Cargo.toml                    # workspace
├── crates/
│   ├── protocol/                 # wire types (serde) + JSON Schema export (schemars)
│   ├── lexicon/                  # runtime: normalise, translit, tokenise, tagger, lookup, english gen, resolver
│   ├── lexicon-build/            # bin: parse sources, join, train tagger, emit data files
│   ├── desktop/                  # hyprland ipc, atspi provider, capture, ocr provider, calibration
│   ├── immersion-ctl/            # locale snapshot/apply/restore, doctor checks
│   └── immersion/                # the single binary: daemon, nm-host, CLI subcommands
├── extension/
│   ├── src/
│   │   ├── content/              # hittest.ts, segment.ts, style.ts, background-color.ts, render.ts, layout.ts, state.ts
│   │   ├── background/           # main.ts, native.ts, cache.ts, dnr.ts, capture.ts
│   │   └── shared/               # protocol.ts (generated), config.ts
│   ├── manifest.chromium.json
│   ├── manifest.firefox.json
│   ├── build.mjs                 # esbuild → dist/chromium, dist/firefox
│   └── tests/                    # Playwright + fixture pages
├── ui/overlay/
│   ├── shell.qml                 # Quickshell entry
│   ├── Connection.qml            # socket client, NDJSON parse
│   ├── Plate.qml                 # in-place element
│   └── Label.qml                 # above-line element
├── data/
│   ├── sources.toml              # pinned URLs + sha256 for every input
│   ├── curated/core.tsv          # hand-checked lemma glosses (≈600 rows)
│   ├── curated/rules.toml        # function-word & construction rules
│   ├── curated/english_irregular.tsv
│   ├── licenses/                 # licence texts + ATTRIBUTION.md
│   └── generated/                # build output (git-ignored): lexicon.bin, forms.fst, forms_ascii.fst, tagger.bin
├── tools/
│   ├── fetch-data.sh             # downloads inputs listed in sources.toml, checks sha256
│   ├── calibrate/gtk4_probe.py   # marker window for GTK calibration
│   ├── calibrate/qt6_probe.py    # marker window for Qt calibration
│   └── gen-extension-key.sh      # stable extension ID
├── packaging/
│   ├── install.sh  uninstall.sh
│   ├── systemd/immersion.service
│   ├── hypr/language-immersion.conf
│   ├── native-messaging/com.language_immersion.host.json.in
│   └── PKGBUILD                  # optional Arch package
├── tests/
│   ├── fixtures/                 # sentences, golden glosses, screenshots for OCR
│   └── integration/              # daemon tests with mock Hyprland socket
├── docs/                         # these spec files + support matrix + m0-findings.md
├── README.md
└── LICENSE (code: MIT OR Apache-2.0) · data/licenses/ (data: see 03 §2)
```

## 5. Crates and libraries

| Use | Choice | Note |
|---|---|---|
| Async runtime | `tokio` | multi-thread |
| D-Bus / AT-SPI | `zbus` + `atspi` (odilia project) | async, pure Rust |
| Serialization | `serde`, `serde_json`, `toml`, `schemars` | schemas exported for TS |
| Lexicon index | `fst` (Map) + `memmap2` + `bytemuck` | zero-copy, mmapped |
| Unicode | `unicode-normalization`, `unicode-segmentation` | |
| Image | `image` | PPM from grim, ring sampling |
| OCR | `tesseract` C API via `tesseract-sys`/`leptess`-style binding behind cargo feature `ocr` | warm `TessBaseAPI` in a worker thread; [VERIFY] crate health, else thin FFI |
| CLI | `clap` | |
| Paths | `directories` | XDG |
| Logging | `tracing`, `tracing-subscriber` (journald via stdout) | |
| Errors | `thiserror`, `anyhow` | |
| Extension build | TypeScript, `esbuild`, `json-schema-to-typescript` | |
| Tests | `cargo test`, `insta` (golden), Playwright | |

## 6. Daemon internals

```mermaid
flowchart TB
  SOCK["Socket server<br/>$XDG_RUNTIME_DIR/language-immersion/daemon.sock"] --> HUB
  HUB["Hub task<br/>(single owner of session state)"]
  HUB -->|resolve| RES["Resolver<br/>(sync, <1 ms)"]
  HUB -->|hold on/off| LOOP["Desktop loop task<br/>runs only while held"]
  LOOP --> HYC["HyprClient<br/>request socket + event socket2"]
  LOOP --> ATP["AtspiProvider"]
  LOOP --> OCRP["OcrProvider<br/>(blocking thread pool)"]
  LOOP --> CAPT["Capture<br/>(grim subprocess)"]
  HUB --> OVC["Overlay client handle"]
  HUB --> BRC["Browser client handles"]
  HUB --> IMMC["Immersion controller"]
  SUP["Supervisor<br/>spawns/restarts overlay,<br/>heartbeats 100 ms"] --> OVC
```

- **Hub** is an actor (one `tokio::sync::mpsc` inbox). It owns: hold state per source, current desktop `target_id`, connected clients, config. No locks around session state.
- **Desktop loop** starts on hold-down and stops on hold-up. Every tick it checks a `CancellationToken`; any outstanding AT-SPI/OCR future for an old target is dropped.
- **Resolver** is pure and synchronous; the hub calls it inline. Lexicon data is mmapped once at start (`Arc<Lexicon>`).
- **Config** is read at start and on `SIGHUP` / `immersion reload`; changes are pushed to clients (`config` message).

## 7. Coordinate systems (desktop)

| Space | Origin | Unit | Used by |
|---|---|---|---|
| Global logical | Hyprland layout origin | logical px | cursorpos, clients `at/size`, all daemon geometry, overlay messages |
| Monitor-local logical | monitor top-left | logical px | inside overlay (`x - screen.x`) |
| Window logical | app window top-left as AT-SPI reports | logical px | AT-SPI `WINDOW` coords |
| Physical | monitor pixels | device px | capture (grim), OCR boxes |

Conversions live in one module (`desktop::geom`) with unit tests for fractional scales (1.0, 1.25, 1.5, 2.0) and negative monitor offsets.
`global = window_at + atspi_window_xy + calib_offset[toolkit][scale]`.

## 8. Failure containment
| Failure | Effect | Recovery |
|---|---|---|
| Daemon crash | Overlay misses heartbeats → hides all within 300 ms. nm-host exits → extension marks disconnected, removes layers | systemd `Restart=on-failure` |
| Overlay crash | Daemon supervisor restarts it (backoff 0.5→8 s) | — |
| AT-SPI call hangs | per-call timeout 40 ms → treat as no text → OCR fallback (if enabled) | — |
| Lost key-up | max-hold timeout (60 s) + cancel on workspace/active-window change | — |
| Lexicon file missing/corrupt | daemon starts in "no-lexicon" mode, `doctor` reports, nothing displayed | rebuild data |
| Page framework re-renders under the word | content script detects the range's text changed → hide | — |
