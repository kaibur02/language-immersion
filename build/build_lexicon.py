#!/usr/bin/env python3
"""Compile the Serbian->English lexicon into data/generated/lexicon.sqlite.

Inputs (data/sources/, fetched by tools/fetch-data.sh):
  srLex_v1.3.gz                 forms -> lemma + MSD + UD feats + frequency
  kaikki-sh.jsonl               English Wiktionary, Serbo-Croatian entries
  apertium-hbs-eng.hbs-eng.dix  secondary lemma pairs
  data/curated/core.tsv         hand-checked function words and overrides

Run with the build venv (needs lemminflect):  .buildvenv/bin/python build/build_lexicon.py
"""
from __future__ import annotations

import gzip
import json
import os
import re
import sqlite3
import struct
import sys
import time
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from english_forms import _head_verb  # noqa: E402
from immersion.text import ascii_fold_key, has_diacritics, normalize_key  # noqa: E402

SRC = os.path.join(ROOT, "data", "sources")
OUT_DIR = os.path.join(ROOT, "data", "generated")
OUT = os.path.join(OUT_DIR, "lexicon.sqlite")

# ---------------------------------------------------------------------------
KAIKKI_POS = {
    "noun": "NOUN", "name": "PROPN", "verb": "VERB", "adj": "ADJ", "adv": "ADV",
    "pron": "PRON", "det": "DET", "num": "NUM", "prep": "ADP", "postp": "ADP",
    "conj": "CCONJ", "particle": "PART", "intj": "INTJ", "phrase": "X",
    "prep_phrase": "ADV", "contraction": "X",
}
FAMILY = {
    "NOUN": ("NOUN", "PROPN"), "PROPN": ("PROPN", "NOUN"),
    "VERB": ("VERB", "AUX"), "AUX": ("VERB",),
    "ADJ": ("ADJ", "DET", "NUM", "VERB"), "DET": ("DET", "PRON", "ADJ"),
    "PRON": ("PRON", "DET"), "NUM": ("NUM", "ADJ"),
    "ADV": ("ADV", "PART", "ADJ"), "ADP": ("ADP",),
    "CCONJ": ("CCONJ", "SCONJ"), "SCONJ": ("SCONJ", "CCONJ"),
    "PART": ("PART", "ADV", "INTJ"), "INTJ": ("INTJ", "PART"),
    "X": ("X",),
}
DEMOTE = {"archaic", "obsolete", "dialectal", "rare", "regional", "Croatia", "Bosnia",
          "slang", "vulgar", "derogatory", "colloquial", "Chakavian", "Kajkavian",
          "historical", "Montenegro", "figuratively", "nonstandard", "dated"}
PROMOTE = {"Serbia", "Ekavian"}
# Definition-style phrases (not meanings). Matched as phrases on word boundaries, so real
# glosses such as "letter", "used", "alternative" or "synonym" survive.
REJECT_PHRASES = re.compile(r"\b(" + "|".join([
    r"used (?:to|as|for|in|with|when)", r"indicat(?:es|ing|ion of)", r"denot(?:es|ing)", r"form of",
    r"plural of", r"alternative (?:form|spelling)", r"spelling of", r"abbreviation (?:of|for)",
    r"synonym of", r"one who", r"someone who", r"something (?:that|which)", r"that which",
    r"relating to", r"pertaining to", r"given name", r"surname", r"letter of the",
    r"serbo-croatian", r"inflection of", r"diminutive of", r"augmentative of", r"name of",
    r"a person (?:who|that)", r"female equivalent", r"male equivalent", r"act of", r"state of",
    r"quality of", r"having (?:a|an|the|been)", r"characteristic of", r"process of",
    r"person who", r"member of", r"(?:male|female) (?:given )?name",
]) + r")\b", re.I)
ART_RE = re.compile(r"^(the|a|an) ", re.I)


def clean_gloss(g: str, upos: str) -> list[str]:
    g = re.sub(r"\([^)]*\)|\[[^]]*\]|\{[^}]*\}", "", g)
    g = re.split(r"—|:|\bi\.e\.|\be\.g\.", g)[0]
    out = []
    for part in re.split(r";", g):
        for c in part.split(","):
            c = c.strip().strip(".").strip()
            c = re.sub(r"\s+", " ", c)
            if not c:
                continue
            if upos in ("VERB", "AUX"):
                c = re.sub(r"^to ", "", c)
            if upos in ("NOUN", "ADV", "ADJ", "PROPN"):
                c = ART_RE.sub("", c)
            low = c.lower()
            if len(c.split()) > 3 or REJECT_PHRASES.search(low):
                continue
            if re.search(r"[\"“”0-9=/…]", c) or c.endswith(" of") and upos != "ADP":
                continue
            # Wiktionary glosses are lowercase unless proper (Russian, Sunday, May): keep case,
            # only undo a capital on a generic leading verb/article phrase ("To ...").
            if c[:3] == "To " and upos in ("VERB", "AUX"):
                c = c[3:]
            out.append(c)
    return out


def load_kaikki():
    t = time.time()
    glosses = defaultdict(list)       # (key, upos) -> [(rank, pos_in_sense, cand)]
    redirects = defaultdict(set)      # (key, upos) -> {target key}
    flags = defaultdict(set)
    path = os.path.join(SRC, "kaikki-sh.jsonl")
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d.get("lang_code") != "sh":
                continue
            word = d.get("word", "")
            if not word or any("Ѐ" <= ch <= "ӿ" for ch in word):
                continue
            upos = KAIKKI_POS.get(d.get("pos"))
            if not upos:
                continue
            if upos == "CCONJ":
                pass
            key = normalize_key(word)
            n += 1
            for si, s in enumerate(d.get("senses", [])):
                tags = set(s.get("tags", []))
                targets = [x.get("word") for x in (s.get("form_of") or []) + (s.get("alt_of") or []) if x.get("word")]
                if targets:
                    for tw in targets:
                        if tw:
                            redirects[(key, upos)].add(normalize_key(tw))
                    continue
                if "form-of" in tags or "alt-of" in tags:
                    continue
                rank = si
                if tags & DEMOTE:
                    rank += 100
                if tags & PROMOTE:
                    rank -= 10
                if "uncountable" in tags and "countable" not in tags:
                    flags[(key, upos)].add("uncountable")
                if "plural-only" in tags or "in-plural" in tags:
                    flags[(key, upos)].add("plural_only")
                for g in s.get("glosses", [])[:1]:
                    for pi, c in enumerate(clean_gloss(g, upos)):
                        glosses[(key, upos)].append((rank, pi, c))
    out = {}
    for k, lst in glosses.items():
        lst.sort(key=lambda x: (x[0], x[1]))
        seen, cands = set(), []
        for _, _, c in lst:
            if c.lower() not in seen:
                seen.add(c.lower())
                cands.append(c)
            if len(cands) >= 5:
                break
        if cands:
            out[k] = cands
    print(f"kaikki: {n} entries, {len(out)} glossed (key,upos), {len(redirects)} redirects  [{time.time()-t:.1f}s]")
    return out, redirects, flags


APERTIUM_POS = {"n": "NOUN", "np": "PROPN", "vblex": "VERB", "vbser": "VERB", "vbmod": "VERB",
                "vbhaver": "VERB", "adj": "ADJ", "adv": "ADV", "prn": "PRON", "det": "DET",
                "num": "NUM", "pr": "ADP", "cnjcoo": "CCONJ", "cnjsub": "SCONJ", "cnjadv": "SCONJ",
                "ij": "INTJ", "preadv": "ADV"}
_DIX_RE = re.compile(r'<l>(.*?)<s n="([^"]+)"/>.*?</l>\s*<r>(.*?)<s n="([^"]+)"/>.*?</r>')


def load_apertium():
    out = defaultdict(list)
    path = os.path.join(SRC, "apertium-hbs-eng.hbs-eng.dix")
    with open(path, encoding="utf-8") as f:
        for line in f:
            if 'r="RL"' in line:
                continue
            m = _DIX_RE.search(line)
            if not m:
                continue
            l, lpos, r, _ = m.groups()
            upos = APERTIUM_POS.get(lpos)
            if not upos or upos == "PROPN":
                continue
            l = re.sub(r"<[^>]+>", " ", l).strip()
            r = re.sub(r"<g>|</g>", "", r)
            r = re.sub(r"<b/>", " ", r)
            r = re.sub(r"<[^>]+>", "", r).strip()
            if not l or not r or " " in l or len(r.split()) > 3:
                continue
            key = normalize_key(l)
            if r not in out[(key, upos)]:
                out[(key, upos)].append(r)
    print(f"apertium: {len(out)} pairs")
    return out


def load_curated():
    rows, forms, lemmas = [], {}, set()
    with open(os.path.join(ROOT, "data", "curated", "core.tsv"), encoding="utf-8") as f:
        for i, line in enumerate(f):
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 4:
                print("bad curated row", i, line)
                continue
            lemma, upos, pat, eng = parts[:4]
            fl = parts[4] if len(parts) > 4 else ""
            if upos == "FORM":
                forms[normalize_key(lemma)] = eng
                continue
            rows.append((normalize_key(lemma), upos, pat, eng, fl, i))
            lemmas.add((normalize_key(lemma), upos))
    print(f"curated: {len(rows)} rows, {len(forms)} form overrides")
    return rows, forms, lemmas


def ijekavian_variants(key: str) -> list[str]:
    vs = []
    if key.endswith("eo"):
        vs.append(key[:-2] + "io")
    for i, ch in enumerate(key):
        if ch == "e" and i > 0:
            vs.append(key[:i] + "ije" + key[i + 1:])
            vs.append(key[:i] + "je" + key[i + 1:])
        if len(vs) >= 8:
            break
    return vs


# ---------------------------------------------------------------------------
def main():
    t0 = time.time()
    kaikki, redirects, kflags = load_kaikki()
    apertium = load_apertium()
    curated, form_over, curated_lemmas = load_curated()
    curated_lemma_keys = {k for k, _ in curated_lemmas}

    def lookup_family(table, key, upos):
        for u in FAMILY.get(upos, (upos,)):
            v = table.get((key, u))
            if v:
                return v, u
        return None, None

    def adj_variants(key):
        vs = []
        for a, b in (("an", "ni"), ("ak", "ki"), ("ao", "li"), ("en", "eni"), ("in", "ini"), ("ov", "ovi"), ("ev", "evi")):
            if key.endswith(a):
                vs.append(key[: -len(a)] + b)
        vs.append(key + "i")
        return vs

    def direct(key, upos, depth=0):
        g, u = lookup_family(kaikki, key, upos)
        if g:
            return g, "kaikki", kflags.get((key, u), set())
        for u2 in FAMILY.get(upos, (upos,)):
            for tgt in redirects.get((key, u2), ()):
                if depth < 2 and tgt != key:
                    r = direct(tgt, upos, depth + 1)
                    if r[0]:
                        return r
        return None, None, set()

    def find_gloss(key, upos):
        keys = [key] + ijekavian_variants(key)
        if upos == "ADJ":
            for v in adj_variants(key):
                keys += [v] + ijekavian_variants(v)
        for k in keys:
            r = direct(k, upos)
            if r[0]:
                return r[0], r[1] if k == key else r[1] + "-var", r[2]
        g, _ = lookup_family(apertium, key, upos)
        if g:
            return g, "apertium", set()
        # Derivations from a glossed verb.
        verb_keys, kind = [], None
        if upos == "NOUN" and key.endswith("nje"):
            stem = key[:-3]
            verb_keys = [stem + "ti"]
            if key.endswith("enje"):
                s2 = key[:-4]
                for a, b in (("đ", "d"), ("š", "s"), ("ž", "z"), ("č", "k"), ("ć", "t"), ("lj", "l"), ("nj", "n"), ("vlj", "v"), ("blj", "b"), ("plj", "p"), ("mlj", "m")):
                    if s2.endswith(a):
                        verb_keys += [s2[: -len(a)] + b + "iti"]
                verb_keys += [s2 + "iti", s2 + "eti"]
            kind = "ger"
        elif upos == "ADV" and key.endswith(("ti", "ći")):
            verb_keys, kind = [key], "ger"
        elif upos == "ADJ" and key.endswith(("ti", "ći")):
            verb_keys, kind = [key], "pp"
        for vk in verb_keys:
            for k in [vk] + ijekavian_variants(vk):
                g, _, _ = direct(k, "VERB")
                if not g:
                    g = apertium.get((k, "VERB"))
                if g:
                    tag = "VBG" if kind == "ger" else "VBN"
                    return [_head_verb(c, tag) for c in g[:3]], "derived-" + kind, {"fixed"}
        return None, None, set()

    # --- pass 1: srLex lemmas ------------------------------------------------
    t = time.time()
    lemma_freq = defaultdict(int)
    msds = {}
    srlex = os.path.join(SRC, "srLex_v1.3.gz")
    with gzip.open(srlex, "rt", encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 7:
                continue
            form, lemma, msd, _, upos, feats, freq = p[:7]
            if upos == "PUNCT" or upos == "SYM":
                continue
            lemma_freq[(normalize_key(lemma), upos)] += int(freq)
            if msd not in msds:
                msds[msd] = (upos, feats)
    print(f"srLex pass 1: {len(lemma_freq)} lemmas, {len(msds)} MSDs  [{time.time()-t:.1f}s]")

    lemma_rows = {}  # (key,upos) -> (id, glosses, source, flags)
    glossed_freq = total_freq = 0
    unglossed = []
    for (lk, upos), fr in lemma_freq.items():
        total_freq += fr
        g, src, fl = find_gloss(lk, upos)
        cur = (lk, upos) in curated_lemmas or (lk, "*") in curated_lemmas
        if g or cur:
            glossed_freq += fr
            lemma_rows[(lk, upos)] = (len(lemma_rows) + 1, g or [], src or "curated", sorted(fl))
        else:
            unglossed.append((fr, lk, upos))
    unglossed.sort(reverse=True)
    print(f"glossed lemmas: {len(lemma_rows)}/{len(lemma_freq)}  token coverage {100*glossed_freq/max(1,total_freq):.1f}%")

    # --- English forms ---------------------------------------------------------
    from english_forms import inflect_all  # noqa: E402  (build venv)
    en_needed = defaultdict(set)
    for (lk, upos), (_, g, _, _) in lemma_rows.items():
        for c in g:
            en_needed[c].add(upos)
    for r in curated:
        en_needed[r[3]].add(r[1] if r[1] != "*" else "X")
    en_rows = {}
    for base, uposes in en_needed.items():
        en_rows[base] = inflect_all(base, uposes)
    print(f"english forms: {len(en_rows)}")

    # --- write DB ----------------------------------------------------------------
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = OUT + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript("""
    PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA page_size=4096;
    CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE msd(id INTEGER PRIMARY KEY, msd TEXT, upos TEXT, feats TEXT);
    CREATE TABLE lemma(id INTEGER PRIMARY KEY, lemma TEXT, upos TEXT, glosses TEXT, source TEXT, flags TEXT);
    CREATE TABLE form(key TEXT PRIMARY KEY, data BLOB) WITHOUT ROWID;
    CREATE TABLE asc(akey TEXT, key TEXT, PRIMARY KEY(akey, key)) WITHOUT ROWID;
    CREATE TABLE en(base TEXT PRIMARY KEY, forms TEXT) WITHOUT ROWID;
    CREATE TABLE curated(ord INTEGER PRIMARY KEY, lemma TEXT, upos TEXT, pat TEXT, english TEXT, flags TEXT);
    CREATE INDEX curated_lemma ON curated(lemma);
    CREATE TABLE form_override(key TEXT PRIMARY KEY, english TEXT) WITHOUT ROWID;
    """)
    msd_ids = {m: i + 1 for i, m in enumerate(sorted(msds))}
    db.executemany("INSERT INTO msd VALUES (?,?,?,?)",
                   [(i, m, msds[m][0], msds[m][1]) for m, i in msd_ids.items()])
    db.executemany("INSERT INTO lemma VALUES (?,?,?,?,?,?)",
                   [(i, lk, upos, json.dumps(g, ensure_ascii=False), src, ",".join(fl))
                    for (lk, upos), (i, g, src, fl) in lemma_rows.items()])
    db.executemany("INSERT INTO en VALUES (?,?)",
                   [(b, json.dumps(f, ensure_ascii=False)) for b, f in en_rows.items()])
    db.executemany("INSERT INTO curated VALUES (?,?,?,?,?,?)",
                   [(o, lk, u, p, e, fl) for lk, u, p, e, fl, o in curated])
    db.executemany("INSERT INTO form_override VALUES (?,?)", list(form_over.items()))

    # --- pass 2: forms -----------------------------------------------------------
    # Every form is kept (the tagger needs candidates for context words); a form's
    # analyses point at lemma id 0 when the lemma has no gloss.
    t = time.time()
    unk_lemma = {}
    forms = defaultdict(dict)  # key -> {(lemma_id, msd_id): freq}
    with gzip.open(srlex, "rt", encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 7:
                continue
            form, lemma, msd, _, upos, feats, freq = p[:7]
            if upos in ("PUNCT", "SYM"):
                continue
            key = normalize_key(form)
            lk = normalize_key(lemma)
            row = lemma_rows.get((lk, upos))
            lid = row[0] if row else 0
            if lid == 0 and lk[:1].isalpha() and upos == "PROPN":
                pass
            k2 = (lid, msd_ids[msd])
            d = forms[key]
            d[k2] = d.get(k2, 0) + int(freq)
    print(f"srLex pass 2: {len(forms)} distinct forms  [{time.time()-t:.1f}s]")

    def pack(d):
        items = sorted(d.items(), key=lambda kv: -kv[1])[:48]
        return b"".join(struct.pack("<IHI", lid, mid, min(fr, 0xFFFFFFFF)) for (lid, mid), fr in items)

    batch = []
    asc = []
    for key, d in forms.items():
        batch.append((key, pack(d)))
        if has_diacritics(key) and any(lid for lid, _ in d):
            for ak in ascii_fold_key(key):
                if ak != key:
                    asc.append((ak, key))
        if len(batch) >= 200000:
            db.executemany("INSERT INTO form VALUES (?,?)", batch)
            batch.clear()
    db.executemany("INSERT INTO form VALUES (?,?)", batch)
    db.executemany("INSERT OR IGNORE INTO asc VALUES (?,?)", asc)

    report = {
        "lemmas_total": len(lemma_freq), "lemmas_glossed": len(lemma_rows),
        "token_coverage_pct": round(100 * glossed_freq / max(1, total_freq), 2),
        "forms": len(forms), "top_unglossed": [f"{lk}/{u}:{fr}" for fr, lk, u in unglossed[:500]],
    }
    db.executemany("INSERT INTO meta VALUES (?,?)", [
        ("version", "1"), ("built", time.strftime("%Y-%m-%dT%H:%M:%S")),
        ("report", json.dumps(report, ensure_ascii=False)),
    ])
    db.commit()
    db.execute("VACUUM")
    db.close()
    os.replace(tmp, OUT)
    with open(os.path.join(OUT_DIR, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(f"wrote {OUT} ({os.path.getsize(OUT)/1e6:.1f} MB) in {time.time()-t0:.0f}s")
    print("top unglossed:", ", ".join(report["top_unglossed"][:40]))


if __name__ == "__main__":
    main()
