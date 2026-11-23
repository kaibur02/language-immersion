"""Serbian text normalisation, transliteration, tokenisation and casing.

Shared by the lexicon build and the runtime resolver, so a form normalised at
build time always produces the same key at lookup time.
"""
from __future__ import annotations

import re
import unicodedata

# --- Cyrillic -> Latin (lossless) -------------------------------------------
_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "đ", "е": "e", "ж": "ž",
    "з": "z", "и": "i", "ј": "j", "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n",
    "њ": "nj", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "ћ": "ć", "у": "u",
    "ф": "f", "х": "h", "ц": "c", "ч": "č", "џ": "dž", "ш": "š",
}
_CYR_UPPER = {k.upper(): v for k, v in _CYR.items()}
_CYR_RE = re.compile("[Ѐ-ӿ]")

# Single code-point digraphs -> two letters.
_DIGRAPH_CP = str.maketrans({
    "Ǆ": "DŽ", "ǅ": "Dž", "ǆ": "dž", "Ǉ": "LJ", "ǈ": "Lj", "ǉ": "lj",
    "Ǌ": "NJ", "ǋ": "Nj", "ǌ": "nj",
})

# Prosodic marks to strip (never the caron, never the acute that makes ć).
_STRIP_MARKS = {"̀", "́", "̂", "̃", "̄", "̏", "̑"}
_KEEP_COMPOSED = set("čćšžđČĆŠŽĐ")
_INVISIBLE = dict.fromkeys(map(ord, "­​‌‍⁠﻿"), None)
_APOS = str.maketrans({"’": "'", "ʼ": "'", "‘": "'"})


def has_cyrillic(s: str) -> bool:
    return bool(_CYR_RE.search(s))


def cyr_to_lat(s: str) -> str:
    if not has_cyrillic(s):
        return s
    out = []
    n = len(s)
    for i, ch in enumerate(s):
        if ch in _CYR:
            out.append(_CYR[ch])
        elif ch in _CYR_UPPER:
            lat = _CYR_UPPER[ch]
            if len(lat) == 1:
                out.append(lat.upper())
            else:  # Љ Њ Џ: "LJ" inside an all-caps word, "Lj" otherwise
                nxt = s[i + 1] if i + 1 < n else ""
                out.append(lat.upper() if nxt.isupper() else lat[0].upper() + lat[1:])
        else:
            out.append(ch)
    return "".join(out)


def strip_accents(s: str) -> str:
    """Remove prosodic accents but keep č ć š ž đ."""
    if s.isascii():
        return s
    out = []
    for ch in s:
        d = unicodedata.normalize("NFD", ch)
        if len(d) == 1:
            out.append(ch)
            continue
        base, marks = d[0], d[1:]
        kept = base
        for m in marks:
            if m in _STRIP_MARKS:
                composed = unicodedata.normalize("NFC", kept + m)
                if len(composed) == 1 and composed in _KEEP_COMPOSED:
                    kept = composed
                # else: drop the mark
            else:
                kept = unicodedata.normalize("NFC", kept + m)
        out.append(kept)
    return "".join(out)


def clean(s: str) -> str:
    """NFC, digraph code points, invisible chars, apostrophes. Keeps case."""
    s = unicodedata.normalize("NFC", s)
    s = s.translate(_DIGRAPH_CP).translate(_INVISIBLE).translate(_APOS)
    return s


def to_latin(s: str) -> str:
    """Display-safe Latin form, case kept."""
    return strip_accents(cyr_to_lat(clean(s)))


def normalize_key(s: str) -> str:
    return to_latin(s).lower()


_ASCII = str.maketrans({"č": "c", "ć": "c", "š": "s", "ž": "z"})


def ascii_fold_key(key: str) -> list[str]:
    """Diacritic-less keys for an already-normalised key (đ indexed as dj and d)."""
    k = key.replace("dž", "dz").translate(_ASCII)
    if "đ" in k:
        return [k.replace("đ", "dj"), k.replace("đ", "d")]
    return [k]


def ascii_query_key(word: str) -> str:
    """Key used to query the ASCII index for a word typed without diacritics."""
    return normalize_key(word).replace("dž", "dz").translate(_ASCII).replace("đ", "dj")


def has_diacritics(key: str) -> bool:
    return any(c in "čćšžđ" for c in key)


# --- tokenisation -------------------------------------------------------------
# A word: letters (incl. combining marks), optionally joined by - or '.
TOKEN_RE = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*|\d+(?:[.,]\d+)*|[^\w\s]", re.UNICODE)


def tokenize(sentence: str):
    """Return [(start, end, text)] in code-point offsets."""
    return [(m.start(), m.end(), m.group()) for m in TOKEN_RE.finditer(sentence)]


def is_word(tok: str) -> bool:
    return any(c.isalpha() for c in tok)


# --- casing -------------------------------------------------------------------
def _letters(s: str) -> str:
    return "".join(c for c in s if c.isalpha())


def case_class(src: str) -> str:
    """'upper' | 'title' | 'lower' — digraph aware (Lj, Nj, Dž count as one capital)."""
    lat = to_latin(src)
    letters = _letters(lat)
    if len(letters) >= 2 and letters.isupper():
        return "upper"
    if letters and letters[0].isupper():
        return "title"
    return "lower"


def apply_case(src: str, english: str) -> str:
    cls = case_class(src)
    if cls == "upper":
        return english.upper()
    if cls == "title":
        return english[:1].upper() + english[1:]
    return english
