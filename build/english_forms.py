"""English inflection tables for gloss candidates (build time only, uses lemminflect)."""
from __future__ import annotations

import re

from lemminflect import getInflection

_VOWELS = re.compile(r"[aeiouy]+")


def _syllables(w: str) -> int:
    w = w.lower()
    n = len(_VOWELS.findall(w))
    if w.endswith("e") and not w.endswith(("le", "ee")) and n > 1:
        n -= 1
    return max(1, n)


def _infl(word: str, tag: str) -> str | None:
    try:
        r = getInflection(word, tag)
    except Exception:
        return None
    return r[0] if r else None


def _regular_cmp(word: str, sup: bool) -> str:
    suffix = "est" if sup else "er"
    w = word
    if w.endswith("e"):
        return w + suffix[1:]
    if w.endswith("y") and len(w) > 2 and w[-2] not in "aeiou":
        return w[:-1] + "i" + suffix
    if (len(w) >= 3 and w[-1] not in "aeiouwxy" and w[-2] in "aeiou" and w[-3] not in "aeiou"
            and _syllables(w) == 1):
        return w + w[-1] + suffix
    return w + suffix


def degree(word: str, sup: bool) -> str:
    if " " in word:
        return ("most " if sup else "more ") + word
    irregular = {"good": ("better", "best"), "bad": ("worse", "worst"), "far": ("farther", "farthest"),
                 "well": ("better", "best"), "badly": ("worse", "worst"), "little": ("less", "least"),
                 "much": ("more", "most"), "many": ("more", "most"), "old": ("older", "oldest")}
    if word in irregular:
        return irregular[word][1 if sup else 0]
    syl = _syllables(word)
    if word.endswith("ly") and syl >= 2:
        return ("most " if sup else "more ") + word
    if syl == 1 or (syl == 2 and word.endswith(("y", "ow", "le", "er")) and not word.endswith("ly")):
        r = _infl(word, "JJS" if sup else "JJR")
        if r and not r.startswith(("more ", "most ")):
            return r
        return _regular_cmp(word, sup)
    return ("most " if sup else "more ") + word


def _head_verb(phrase: str, tag: str) -> str:
    words = phrase.split(" ")
    r = _infl(words[0], tag)
    if not r:
        return phrase
    return " ".join([r] + words[1:])


def _head_noun(phrase: str) -> str:
    words = phrase.split(" ")
    # "piece of cake" -> inflect first noun before "of"
    idx = words.index("of") - 1 if "of" in words and words.index("of") > 0 else len(words) - 1
    r = _infl(words[idx], "NNS") or words[idx] + "s"
    words[idx] = r
    return " ".join(words)


def inflect_all(base: str, uposes) -> dict:
    out = {}
    if {"NOUN", "PROPN", "X", "*", "NUM"} & set(uposes):
        out["pl"] = _head_noun(base)
    if {"VERB", "AUX", "X", "*"} & set(uposes):
        out["past"] = _head_verb(base, "VBD")
        out["pp"] = _head_verb(base, "VBN")
        out["3sg"] = _head_verb(base, "VBZ")
        out["ger"] = _head_verb(base, "VBG")
    if {"ADJ", "ADV", "DET", "X", "*"} & set(uposes):
        out["cmp"] = degree(base, False)
        out["sup"] = degree(base, True)
    return {k: v for k, v in out.items() if v and v != base}
