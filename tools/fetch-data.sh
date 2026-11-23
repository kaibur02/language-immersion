#!/bin/bash
# Download the build inputs into data/sources/ (≈ 450 MB). Only needed to rebuild the lexicon.
set -euo pipefail
cd "$(dirname "$0")/../data/sources" 2>/dev/null || { mkdir -p "$(dirname "$0")/../data/sources"; cd "$(dirname "$0")/../data/sources"; }
[ -f srLex_v1.3.gz ] || curl -fL -o srLex_v1.3.gz "https://www.clarin.si/repository/xmlui/bitstream/handle/11356/1233/srLex_v1.3.gz?sequence=3&isAllowed=y"
[ -f kaikki-sh.jsonl ] || curl -fL -o kaikki-sh.jsonl https://kaikki.org/dictionary/Serbo-Croatian/kaikki.org-dictionary-SerboCroatian.jsonl
[ -f apertium-hbs-eng.hbs-eng.dix ] || curl -fL -o apertium-hbs-eng.hbs-eng.dix https://raw.githubusercontent.com/apertium/apertium-hbs-eng/master/apertium-hbs-eng.hbs-eng.dix
[ -d ud_sr ] || git clone -q --depth 1 --branch r2.19 https://github.com/UniversalDependencies/UD_Serbian-SET.git ud_sr
sha256sum srLex_v1.3.gz kaikki-sh.jsonl apertium-hbs-eng.hbs-eng.dix > ../sources.sha256
echo "sources ready; hashes in data/sources.sha256"
