#!/bin/bash
# One-time, root: Latin Serbian for programs that only ship Cyrillic Serbian.
#   sudo packaging/system/install-latin-catalogs.sh            install + generate
#   sudo packaging/system/install-latin-catalogs.sh --remove   undo everything
# Adds: /usr/local/lib/language-immersion/latinize_mo.py,
#       /etc/pacman.d/hooks/language-immersion-latin.hook,
#       /usr/share/locale/sr_RS@latin/LC_MESSAGES/*.mo (generated, listed in
#       /var/lib/language-immersion/latin-mo.list). Nothing else is touched.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
here=$(cd "$(dirname "$0")" && pwd)
lib=/usr/local/lib/language-immersion
hook=/etc/pacman.d/hooks/language-immersion-latin.hook
if [ "${1:-}" = "--remove" ]; then
  [ -x "$lib/latinize_mo.py" ] && "$lib/latinize_mo.py" remove || true
  rm -f "$hook" "$lib/latinize_mo.py"; rmdir "$lib" /var/lib/language-immersion 2>/dev/null || true
  echo "Removed Serbian Latin catalogs, the pacman hook and the helper."; exit 0
fi
install -Dm755 "$here/latinize_mo.py" "$lib/latinize_mo.py"
install -Dm644 "$here/language-immersion-latin.hook" "$hook"
"$lib/latinize_mo.py" generate
echo "Done. Takes effect for programs started with immersion on (LANGUAGE=sr_RS@latin:sr@latin)."
