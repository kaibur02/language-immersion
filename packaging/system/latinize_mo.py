#!/usr/bin/python3 -I
"""Serbian Latin message catalogs for programs that only ship Cyrillic Serbian.

glibc's gettext falls back from `sr@latin` to plain `sr` (Cyrillic) when a program has
no Latin catalog, so with LANG=sr_RS.UTF-8@latin the terminal mixes both scripts
(coreutils, bash, sudo, glibc's own messages, ...). Serbian Cyrillic -> Latin
transliteration is exact, so this writes a transliterated copy of every Cyrillic-only
catalog into /usr/share/locale/sr_RS@latin/LC_MESSAGES, a directory no package uses.
Immersion mode sets LANGUAGE=sr_RS@latin:sr@latin; glibc then looks up
sr_RS@latin -> sr_RS -> sr@latin -> sr, so: our copy if the program only has Cyrillic,
the program's own Latin catalog if it has one, never Cyrillic.

Run by root only (installed to /usr/local/lib/language-immersion/ by
install-latin-catalogs.sh, re-run by a pacman hook):

  latinize_mo.py generate   write catalogs for every sr-only domain, record them
  latinize_mo.py remove     delete exactly the files this script created
  latinize_mo.py status     list what is installed

The list of created files lives in /var/lib/language-immersion/latin-mo.list. A
PostTransaction pacman hook regenerates them whenever Serbian catalogs change, which
also drops our copy once a package starts shipping a real sr@latin catalog. Since no
package owns sr_RS@latin, pacman never sees a file conflict.
Standard library only.
"""
from __future__ import annotations

import os
import struct
import sys

SRC = "/usr/share/locale/sr/LC_MESSAGES"
REAL_LATIN = "/usr/share/locale/sr@latin/LC_MESSAGES"
DST = "/usr/share/locale/sr_RS@latin/LC_MESSAGES"
STATE_DIR = "/var/lib/language-immersion"
LIST = os.path.join(STATE_DIR, "latin-mo.list")
MARK = b"X-Generated-By: language-immersion latinize_mo.py\n"

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "đ", "е": "e", "ж": "ž",
    "з": "z", "и": "i", "ј": "j", "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n",
    "њ": "nj", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "ћ": "ć", "у": "u",
    "ф": "f", "х": "h", "ц": "c", "ч": "č", "џ": "dž", "ш": "š",
}
_UP = {k.upper(): v for k, v in _CYR.items()}


def cyr_to_lat(s: str) -> str:
    out = []
    n = len(s)
    for i, ch in enumerate(s):
        if ch in _CYR:
            out.append(_CYR[ch])
        elif ch in _UP:
            lat = _UP[ch]
            if len(lat) == 1:
                out.append(lat.upper())
            else:  # Љ Њ Џ: "LJ" inside an all-caps word, "Lj" otherwise
                nxt = s[i + 1] if i + 1 < n else ""
                prv = s[i - 1] if i else ""
                caps = nxt.isupper() or (not nxt.isalpha() and prv.isupper())
                out.append(lat.upper() if caps else lat[0].upper() + lat[1:])
        else:
            out.append(ch)
    return "".join(out)


def read_mo(path):
    data = open(path, "rb").read()
    magic = struct.unpack("<I", data[:4])[0]
    end = "<" if magic == 0x950412DE else ">" if magic == 0xDE120495 else None
    if end is None:
        raise ValueError("not a .mo file")
    _rev, n, o_off, t_off = struct.unpack(end + "4I", data[4:20])
    entries = []
    for i in range(n):
        ol, oo = struct.unpack(end + "2I", data[o_off + 8 * i:o_off + 8 * i + 8])
        tl, to = struct.unpack(end + "2I", data[t_off + 8 * i:t_off + 8 * i + 8])
        entries.append((data[oo:oo + ol], data[to:to + tl]))
    return entries


def write_mo(path, entries):
    """Little-endian .mo without a hash table (glibc then binary-searches the
    originals, which must stay sorted; they are, since they come from msgfmt)."""
    entries = sorted(entries, key=lambda e: e[0])
    n = len(entries)
    o_off = 28
    t_off = o_off + 8 * n
    data_off = t_off + 8 * n
    head = struct.pack("<7I", 0x950412DE, 0, n, o_off, t_off, 0, data_off)
    otab, ttab, blob = [], [], bytearray()
    for orig, _ in entries:
        otab.append(struct.pack("<2I", len(orig), data_off + len(blob)))
        blob += orig + b"\0"
    for _, trans in entries:
        ttab.append(struct.pack("<2I", len(trans), data_off + len(blob)))
        blob += trans + b"\0"
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(head + b"".join(otab) + b"".join(ttab) + bytes(blob))
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def latinize(src, dst):
    entries = read_mo(src)
    out = []
    for orig, trans in entries:
        if orig == b"":  # header: declare the new language, keep charset/plural rules
            text = trans.decode("utf-8", "replace")
            if "charset=UTF-8" not in text and "charset=utf-8" not in text:
                raise ValueError("catalog is not UTF-8")
            lines = [l for l in text.split("\n") if l and not l.startswith("Language:")]
            lines.append("Language: sr_RS@latin")
            out.append((orig, ("\n".join(lines) + "\n").encode() + MARK))
            continue
        out.append((orig, cyr_to_lat(trans.decode("utf-8")).encode("utf-8")))
    write_mo(dst, out)


def recorded():
    try:
        return [l.strip() for l in open(LIST) if l.strip()]
    except FileNotFoundError:
        return []


def ours(path):
    try:
        return MARK in open(path, "rb").read()
    except OSError:
        return False


def remove():
    n = 0
    for p in recorded():
        if os.path.exists(p) and ours(p):
            os.remove(p)
            n += 1
    if os.path.exists(LIST):
        os.remove(LIST)
    try:
        os.rmdir(DST)                       # only if empty
        os.rmdir(os.path.dirname(DST))
    except OSError:
        pass
    return n


def generate():
    remove()
    if not os.path.isdir(SRC):
        return 0
    os.makedirs(DST, exist_ok=True)
    os.makedirs(STATE_DIR, exist_ok=True)
    made, skipped = [], []
    for name in sorted(os.listdir(SRC)):
        if not name.endswith(".mo"):
            continue
        dst = os.path.join(DST, name)
        if os.path.exists(os.path.join(REAL_LATIN, name)):   # the package ships real Latin
            continue
        if os.path.exists(dst) and not ours(dst):            # never touch foreign files
            continue
        try:
            latinize(os.path.join(SRC, name), dst)
            made.append(dst)
        except Exception as e:      # never break a pacman transaction
            skipped.append(f"{name}: {e}")
    with open(LIST, "w") as f:
        f.write("\n".join(made) + ("\n" if made else ""))
    for s in skipped:
        print("language-immersion: skipped", s, file=sys.stderr)
    return len(made)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "generate":
        print(f"language-immersion: {generate()} Serbian Latin catalogs written to {DST}")
    elif cmd == "remove":
        print(f"language-immersion: removed {remove()} generated catalogs")
    elif cmd == "status":
        files = recorded()
        print(f"{len(files)} generated catalogs" + (":" if files else ""))
        for p in files:
            print("  " + p)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
