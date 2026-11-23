#!/usr/bin/env bash
# Encodes the hero browser demo from the lossless screencast frames written by
# extension/tests/demo-browser.mjs (docs/demo-src/frames/ + list.ffconcat, real timestamps).
#   docs/media/browser-demo.mp4  h264, yuv420p, 30 fps, faststart
#   docs/media/browser-demo.gif  15 fps, one shared 256-colour palette
# Usage: bash docs/demo-src/encode-browser.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
media="$here/../media"
list="$here/frames/list.ffconcat"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT

ffmpeg -v error -y -f concat -safe 0 -i "$list" \
  -vf "fps=30,format=yuv420p" -c:v libx264 -preset slow -crf 18 -tune stillimage \
  -movflags +faststart -an "$media/browser-demo.mp4"

ffmpeg -v error -y -f concat -safe 0 -i "$list" \
  -vf "fps=15,palettegen=max_colors=256:stats_mode=full" "$tmp/palette.png"
ffmpeg -v error -y -f concat -safe 0 -i "$list" -i "$tmp/palette.png" \
  -lavfi "fps=15[v];[v][1:v]paletteuse=dither=sierra2_4a:diff_mode=rectangle" \
  -loop 0 "$media/browser-demo.gif"

for f in "$media/browser-demo.mp4" "$media/browser-demo.gif"; do
  printf '%s  %s bytes  ' "$(basename "$f")" "$(stat -c %s "$f")"
  ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate:format=duration \
    -of csv=p=0 "$f" | tr '\n' ' '; echo
done
