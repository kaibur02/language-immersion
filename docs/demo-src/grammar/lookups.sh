#!/usr/bin/env bash
# Runs the real daemon lookup for every row of the grammar card and stores the raw JSON.
# build.py reads ONLY these files for the English shown on the card.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p lookups
while IFS='|' read -r slug sentence word; do
  immersion lookup "$sentence" "$word" > "lookups/$slug.json"
  printf '%-10s %-24s %-9s -> %s\n' "$slug" "$sentence" "$word" \
    "$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps(d and d.get("english")), d and d.get("mode_hint"))' "lookups/$slug.json")"
done <<'ROWS'
plural|Vidim kuće.|kuće
perf-aux|Juče sam pisao pismo.|sam
perf-part|Juče sam pisao pismo.|pisao
future|Pisaću ti sutra.|Pisaću
cmp|Ovaj grad je veći.|veći
sup|Ona je najlepša.|najlepša
neg|On nije ovde.|nije
cyr|Видим куће.|куће
name|Marko je došao.|Marko
ROWS
