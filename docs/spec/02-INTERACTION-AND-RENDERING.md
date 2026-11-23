# 02 — Interaction and Rendering

## 1. Hold sources and arbitration

| Source | How | Notes |
|---|---|---|
| `global` | Hyprland non-consuming press/release binds run `immersion hold down` / `immersion hold up` → daemon | Works for every app. Daemon broadcasts `hold` to overlay and every browser connection. |
| `page` | Content script `keydown`/`keyup` (capture phase) for `config.input.hold_key` | Works without the daemon's bind; useful if the bind is not installed. Enabled by `[input] in_page_key = true`. |

`held = global_down || page_down(tab)`. Each source sets/clears only its own flag.
Cancel all sources' effects (hide everything) on: window `blur`, `visibilitychange` to hidden, any other `keydown` while held (user is typing a shortcut), `pointerdown`, `wheel`/`scroll` (see §4.6), Hyprland `activewindow`/`workspace` event (desktop), max-hold timeout 60 s.
After a cancel, the hold must be released and pressed again to resume (prevents re-triggering mid-shortcut).

Key repeat events (`event.repeat`) are ignored.

## 2. State machine (identical logic in content script and daemon desktop loop)

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> Armed: hold down
  Armed --> Resolving: hit-test finds word (new target_id)
  Armed --> Armed: pointer moves, no word
  Resolving --> Shown: result arrives AND target_id == current AND gloss non-empty
  Resolving --> Armed: no gloss / provider error
  Resolving --> Resolving: pointer moves to another word (new target_id; old result discarded)
  Shown --> Resolving: pointer enters another word
  Shown --> Armed: pointer leaves sticky rect (fade out)
  Armed --> Idle: hold up / cancel
  Resolving --> Idle: hold up / cancel
  Shown --> Idle: hold up / cancel (fade out)
```

- **target_id**: `u64`, incremented on every new target. Each layer element is keyed by its target_id. A result whose id ≠ current is dropped.
- **Sticky rect**: while `Shown`, the target persists while the pointer is inside `union(word_rect, displayed_rect)` inflated by 2 px. Prevents flicker.
- **Same word re-entry**: if a new hit-test returns the same (node, start, end) as current, no new target.
- **Hit-test throttle**: at most once per animation frame, and only if the pointer moved ≥ 2 px or the hold just started.

## 3. Layout decision

Input: `gloss` (string), `word_rects` (one or more line fragments), `style`, `available_width`.

```
if gloss contains ' ':                        → ABOVE_LINE
elif word has >1 line fragment (wrapped):     → ABOVE_LINE (anchored to the fragment under the pointer)
else:
  w_en  = measure(gloss, style)
  w_av  = word_rect.width + trailing_space_width   (trailing space only if next char is a space)
  if w_en <= w_av:                            → IN_PLACE, scaleX = 1
  elif w_en * 0.80 <= w_av:                   → IN_PLACE, scaleX = w_av / w_en
  elif config.wide_single_word == "overflow": → IN_PLACE, scaleX = 0.80, plate extends right
  else:                                       → ABOVE_LINE
```

The daemon returns `mode_hint` = `single` or `multi` (whether the gloss contains a space); the final choice is made by whichever side measures text (extension for pages, daemon for desktop using font metrics from the overlay — see §5.4).

### 3.1 IN_PLACE geometry
- Plate rect = word rect, inflated by 0.5 px left/right (antialiasing), not vertically.
- If `w_en < word_rect.width`, the plate still covers the whole Serbian word; English is left-aligned at `word_rect.left` (keeps reading flow).
- If `w_en > word_rect.width` (but fits with trailing space), plate width = `max(word_rect.width, w_en*scaleX)`; it may cover the following space, never the next word.
- Text baseline = original baseline (see §4.4 for how).
- Casing and `text-transform` mirror the source (03 §7.6).

### 3.2 ABOVE_LINE geometry
- Line box = the rect of the hovered fragment, expanded vertically to the computed line height (`line-height`, or font-size × 1.2 if `normal`).
- Label height = label font line height. Label font = same family/weight/style/colour as the word, same size.
- Vertical: `label.bottom = line_box.top - 1px`. If `label.top < clip_top` (viewport or nearest scrolling/clipping ancestor top, or monitor top for desktop) → place below: `label.top = line_box.bottom + 1px`.
- Horizontal: centred on the word's centre; clamp to `[clip_left + 2, clip_right - 2 - label.width]`.
- Plate behind label: background colour resolved at the label's position (it covers part of the previous line), padding `0 3px`, radius 2 px, **no border, no shadow** (it should read as text written on the page, not as a popup card).
- The Serbian word gets a 1 px underline at 45 % opacity in the text colour (drawn in the layer, not by changing the page), so the label is visibly tied to it. `[display] above_line_underline = true`.
- Max label width: 60 % of clip width; if longer, shrink font down to 85 % then truncate with "…" (should not happen given ≤3-word glosses).

## 4. Browser renderer (content script)

### 4.1 Pointer tracking
Passive `pointermove` listener on `window` (always on, ~zero cost) stores `lastX/lastY` and a timestamp. A frame "owns" the pointer if it received a `pointermove` and no `pointerleave` on `document.documentElement` since. Only the owning frame acts on hold.

### 4.2 Hit-test algorithm
1. `pos = document.caretPositionFromPoint(x, y, {shadowRoots: openShadowRoots})` → fallback `document.caretRangeFromPoint(x, y)`. No result or not a Text node → no word.
2. Reject if the text node is inside: `input, textarea, select, [contenteditable]:not([contenteditable=false])`, any editable host, `code, pre, kbd, samp` (configurable), `svg text`, or our own host element.
3. **Block text**: from the nearest block-level ancestor (computed `display` not `inline*`), walk Text nodes with a `TreeWalker` (skip `display:none`, `script`, `style`, our host), build `blockText` and an offset map `[(node, nodeStart, blockStart, len)]`. Cap at 4 000 chars centred on the hit.
4. Segment `blockText` with `new Intl.Segmenter('sr-Latn', {granularity: 'word'})`; find the segment containing the hit offset with `isWordLike === true`. Additionally require ≥ 1 letter (`\p{L}`). Words may span several Text nodes (`<b>ku</b>ća`) — the offset map handles it.
5. Build a DOM `Range` over the word; `rects = range.getClientRects()`. Require the pointer to be inside some rect inflated by 1 px (caret APIs return the nearest caret even over blank space).
6. **Sentence**: segment `blockText` with granularity `sentence`, take the sentence containing the word (cap 400 chars, word-centred). Send `sentence`, `word_start`, `word_end` (UTF-16 offsets converted to Unicode scalar offsets before sending — protocol uses scalar offsets).
7. Result: `{node_range, word, sentence, word_start, word_end, rects, style, bg}`.

### 4.3 Style capture
From `getComputedStyle(element containing the word's first char)`:
`fontFamily, fontSize, fontWeight, fontStyle, fontStretch, fontVariant, fontFeatureSettings, fontVariationSettings, letterSpacing, wordSpacing, textTransform, color, webkitTextFillColor, textShadow, textDecorationLine, textDecorationColor, textDecorationStyle, textDecorationThickness, textUnderlineOffset, lineHeight, direction`.
Links keep their underline because the decoration properties are copied to the English text.

### 4.4 Baseline-exact positioning
The overlay text element is a `<span>` with `display:inline-block; line-height: normal; white-space: pre; font: <copied>` placed at `top = rect.top`, `left = rect.left`, `height = rect.height`. For inline text, a Range's client rect equals the font's content area (ascent + descent), and `line-height: normal` on the same font reproduces the same content area, so baselines match. Verify in the Playwright pixel test (±1 px).

### 4.5 Background colour resolution
1. Walk from the word's element up to `html`: compose `background-color` (alpha compositing, top-down) until an opaque colour is reached. If the root is reached without opacity, compose over the canvas colour (white, or dark if `color-scheme` resolves to dark and the page didn't set a background — use `getComputedStyle(document.documentElement).colorScheme`).
2. If any visited element has `background-image != none`, `backdrop-filter`, `mix-blend-mode != normal`, or `opacity < 1` → **complex**.
3. Complex → ask background for a capture: `tabs.captureVisibleTab` (once per hold session per tab, invalidated on scroll/resize/DOM mutation in the hovered block; Chromium rate-limits this API to about two calls per second — the cache keeps us under it). Sample the median colour of a 2 px ring just outside the word rect (scaled by `devicePixelRatio`). Capture not available → use step-1 colour.
4. For ABOVE_LINE, resolve the colour at the label's rect (re-run step 1 using `elementFromPoint` at the label centre, ignoring our host).

### 4.6 Layer host
- One `<immersion-layer>` element appended to `document.documentElement`, closed shadow root, styles: `position:fixed; inset:0; pointer-events:none; z-index:2147483647; contain:strict; all:initial`.
- Make it a **manual popover** (`popover="manual"`, `showPopover()`) so it sits in the browser's top layer above modal dialogs and other popovers. If `document.fullscreenElement` is set, re-parent the host into the fullscreen element.
- A `MutationObserver` on `documentElement` (childList only) re-appends the host if a page removes it.
- Elements: `div.plate` (absolute, background colour, `will-change: opacity`), `span.text`, `div.underline`.
- **Scroll/resize**: hide immediately (no fade), drop capture cache; if still held, re-hit-test 120 ms after the last scroll event.
- **Content change**: while Shown, a `MutationObserver` on the word's block (characterData, childList, subtree) → if the word's text changed, hide.
- **rAF check** while Shown: re-read `range.getClientRects()`; if moved > 1 px (e.g. animation, lazy layout) → reposition.

### 4.7 Iframes
`all_frames: true`, `match_about_blank: true`. Each frame runs its own content script and renders inside its own document. Hold state from background is broadcast to all frames of the tab; only the pointer-owning frame acts.

### 4.8 Not reachable (documented)
Browser UI and `chrome://`/`about:` pages, extension store pages, PDF viewer, canvas-drawn text, closed shadow roots of the page, cross-origin iframes where the extension is blocked by policy.

## 5. Desktop renderer (overlay)

### 5.1 Surfaces
- `Variants { model: Quickshell.screens }` → one `PanelWindow` per monitor: anchors on all four edges, `color: "transparent"`, `exclusionMode: ExclusionMode.Ignore`, `WlrLayershell.layer: WlrLayer.Overlay`, `WlrLayershell.keyboardFocus: WlrKeyboardFocus.None`, `WlrLayershell.namespace: "language-immersion"`, `mask: Region {}` (empty region → whole surface click-through). [VERIFY] property names against installed Quickshell version.
- Hyprland layer rule to disable open/close animations and blur for namespace `language-immersion` ([VERIFY] current syntax, see 04 §8).
- Surfaces are created once and stay mapped (empty) for the overlay's lifetime: no per-word surface creation.

### 5.2 Messages → items
`show` creates or updates the item for `target_id` on the monitor containing the rect (rects spanning monitors: use the monitor containing the pointer). `hide{target_id}` fades it out then destroys. `hide_all` removes everything immediately (no fade). Heartbeat timeout 300 ms → `hide_all`.

### 5.3 Item rendering
- `Plate.qml`: `Rectangle { color: bg; x,y,width,height }` + `Text { text; font.family; font.pixelSize; font.weight; font.italic; color; transform: Scale { xScale } ; renderType: Text.NativeRendering }`. Use `NativeRendering` to match app text rasterisation (hinting) — [VERIFY] visually vs `QtRendering`, keep the better.
- `Label.qml`: same, plus underline `Rectangle` under the Serbian word.
- Baseline: the daemon sends `baseline_y` (global) when known (AT-SPI char extents give glyph box; baseline ≈ `y + ascent` from font metrics); overlay positions `Text` using `FontMetrics.ascent` so that `text_top = baseline_y - ascent`.

### 5.4 Measuring text for layout (desktop)
The overlay owns font metrics. Flow: daemon sends `measure{req_id, text, font}` → overlay replies `measured{req_id, width, ascent, descent, line_height}` using `TextMetrics`/`FontMetrics` (≤1 ms). Daemon then decides IN_PLACE/ABOVE_LINE (§3) and sends `show`. Cache measurements per (text, font) in the daemon.

### 5.5 Desktop style sources (priority order)
1. AT-SPI `GetAttributeRun(offset, include_defaults=true)`: `family-name`, `size` (pt → px: × 96/72 × scale-independent logical), `weight`, `style`, `fg-color`, `bg-color`.
2. Toolkit default font: GTK `gsettings get org.gnome.desktop.interface font-name`; Qt `fc-match sans-serif`; terminal windows (class list in config) → `fc-match monospace` and terminal config font if parseable.
3. Size from glyph box height: `px = char_height / 1.2`.
4. Colour fallback: from capture — the pixel cluster inside the word box with the greatest contrast against the background.

### 5.6 Desktop background
Capture `rect ⊕ 4 px` (physical) **before** showing anything for this target; median of the 2 px ring outside the word box. If ring variance > threshold → still use the median and log `bg=complex`. Line cache: once a line's background is known, reuse it for other words on the same line (same window, same y band) during this hold, so captures never include our own overlay. If a needed capture region intersects a visible overlay item, use the line cache; if none, hide intersecting items for one frame, capture, then show (rare).

## 6. Animation
| Event | IN_PLACE | ABOVE_LINE |
|---|---|---|
| Show | plate+text opacity 0→1 over `fade_in_ms` (200) ease-out. Plate and text fade together, so the Serbian word cross-fades into the English. | label opacity 0→1 + translateY 2 px → 0 over 200 ms |
| Move to another word | old item fades out over `fade_out_ms` (140) while new fades in; independent items | same |
| Release / leave | fade out 140 ms | fade out 140 ms |
| Cancel (scroll, blur, shortcut, crash) | instant removal | instant |
| Reduced motion (`prefers-reduced-motion` or `[display] reduce_motion`) | 0 ms | 0 ms |

The lookup starts at hit-test; the fade starts when the result arrives (typically < 5 ms later), so there is no deliberate delay.

## 7. Edge cases checklist (each must have a test)
- Pointer resting on a word when the key goes down → immediate target.
- Word at the very top of the viewport → label placed below.
- Word in a narrow container (table cell) → label clamped inside the clipping ancestor.
- RTL text in the same page → ignored unless the word itself is Serbian Latin/Cyrillic.
- `text-transform: uppercase` → English uppercased.
- Small caps / `font-variant` → copied.
- Word split across inline elements → single target.
- Hyphenated line-break word → ABOVE_LINE on the fragment under the pointer.
- Link underline continues across the replaced word.
- Dark mode pages → background resolution yields dark plate.
- Zoomed page (Ctrl +) → rects already in CSS px; capture sampling multiplies by `devicePixelRatio`.
- Two monitors with different scales (desktop) → per-monitor conversion.
- Overlay present when a capture is needed → line cache path.
