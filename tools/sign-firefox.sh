#!/bin/bash
# Sign the Firefox add-on privately ("unlisted": not published on addons.mozilla.org)
# and open it in Firefox so it installs permanently.
#
# One-time: create API credentials at https://addons.mozilla.org/developers/addon/api/key/
# (log in with a Firefox account). The key and secret are read from the environment
# (WEB_EXT_API_KEY / WEB_EXT_API_SECRET) or asked for here; they are never saved.
set -euo pipefail
cd "$(dirname "$0")/../extension"
[ -d node_modules/web-ext ] || npm install --no-audit --no-fund
node build.mjs >/dev/null
if [ -z "${WEB_EXT_API_KEY:-}" ]; then read -rp "AMO JWT issuer (user:...): " WEB_EXT_API_KEY; fi
if [ -z "${WEB_EXT_API_SECRET:-}" ]; then read -rsp "AMO JWT secret: " WEB_EXT_API_SECRET; echo; fi
export WEB_EXT_API_KEY WEB_EXT_API_SECRET
rm -rf dist/signed
npx web-ext sign --channel=unlisted --source-dir dist/firefox --artifacts-dir dist/signed
xpi=$(ls -t dist/signed/*.xpi | head -1)
mkdir -p "$HOME/.local/share/language-immersion/extension"
cp "$xpi" "$HOME/.local/share/language-immersion/extension/language-immersion.xpi"
echo "Signed: $xpi"
echo "Opening it in Firefox — click 'Add' when asked."
firefox "$HOME/.local/share/language-immersion/extension/language-immersion.xpi" >/dev/null 2>&1 &
