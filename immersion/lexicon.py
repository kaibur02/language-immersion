"""Runtime lexicon + resolver: (sentence, word span) -> English gloss."""
from __future__ import annotations

import json
import os
import sqlite3
import struct
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from . import grammar
from .tagger import Tagger
from .text import apply_case, ascii_query_key, is_word, normalize_key, tokenize, to_latin

_REC = struct.Struct("<IHI")


class LRU(OrderedDict):
    def __init__(self, cap):
        super().__init__()
        self.cap = cap

    def get(self, k, default=None):
        if k in self:
            self.move_to_end(k)
            return self[k]
        return default

    def put(self, k, v):
        self[k] = v
        self.move_to_end(k)
        if len(self) > self.cap:
            self.popitem(last=False)


@dataclass
class Analysis:
    lemma_id: int
    msd: str
    upos: str
    feats: dict
    freq: int


@dataclass
class Tok:
    start: int
    end: int
    raw: str
    key: str
    analyses: list = field(default_factory=list)
    low_conf: bool = False
    msd: str = ""
    probs: list = field(default_factory=list)
    upos: str = ""
    feats: dict = field(default_factory=dict)
    lemma: str = ""


@dataclass
class Resolved:
    english: str
    mode_hint: str
    lemma: str
    upos: str
    confidence: float
    low_conf: bool
    debug: dict = field(default_factory=dict)


def parse_feats(s: str) -> dict:
    if not s or s == "_":
        return {}
    return dict(kv.split("=", 1) for kv in s.split("|") if "=" in kv)


class Lexicon:
    def __init__(self, data_dir: str, min_confidence: float = 0.85, grammar_enabled: bool = True):
        path = os.path.join(data_dir, "lexicon.sqlite")
        self.db = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True, check_same_thread=False)
        self.db.execute("PRAGMA mmap_size=268435456")
        self.db.execute("PRAGMA cache_size=-32000")
        self.lock = threading.Lock()
        self.min_conf = min_confidence
        self.grammar_enabled = grammar_enabled
        self.msd = {}
        for i, m, u, f in self.db.execute("SELECT id, msd, upos, feats FROM msd"):
            self.msd[i] = (m, u, parse_feats(f))
        self.msd_by_name = {m: (u, f) for m, u, f in self.msd.values()}
        self.lemmas = {}
        for i, lem, u, g, src, fl in self.db.execute("SELECT id, lemma, upos, glosses, source, flags FROM lemma"):
            self.lemmas[i] = (lem, u, json.loads(g), set(filter(None, fl.split(","))))
        self.en = {b: json.loads(f) for b, f in self.db.execute("SELECT base, forms FROM en")}
        self.curated = {}
        for _, lem, u, pat, eng, fl in self.db.execute("SELECT * FROM curated ORDER BY ord"):
            self.curated.setdefault(lem, []).append((u, parse_feats(pat) if pat != "*" else {}, eng, set(fl.split(","))))
        self.form_override = dict(self.db.execute("SELECT key, english FROM form_override"))
        meta = dict(self.db.execute("SELECT k, v FROM meta"))
        self.build_id = meta.get("built", "?")
        tpath = os.path.join(data_dir, "tagger.pkl")
        self.tagger = Tagger.load(tpath) if os.path.exists(tpath) else None
        self._forms = LRU(50000)
        self._tags = LRU(256)
        self._results = LRU(4096)

    # --- data access ------------------------------------------------------
    def analyses(self, key: str) -> list[Analysis]:
        hit = self._forms.get(key)
        if hit is not None:
            return hit
        with self.lock:
            row = self.db.execute("SELECT data FROM form WHERE key=?", (key,)).fetchone()
        out = []
        if row:
            b = row[0]
            for off in range(0, len(b), _REC.size):
                lid, mid, fr = _REC.unpack_from(b, off)
                m, u, f = self.msd[mid]
                out.append(Analysis(lid, m, u, f, fr))
        self._forms.put(key, out)
        return out

    def ascii_keys(self, key: str) -> list[str]:
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT key FROM asc WHERE akey=?", (key,))]

    def token(self, start, end, raw) -> Tok:
        key = normalize_key(raw)
        t = Tok(start, end, raw, key)
        if not is_word(raw):
            return t
        t.analyses = self.analyses(key)
        if key.isascii() and len(key) > 1:
            # Text typed without diacritics ("kuca" for "kuća"): prefer the diacritic
            # form when it is far more frequent than the literal ASCII form.
            own = max((a.freq for a in t.analyses if a.lemma_id), default=-1)
            alt = []
            for k in self.ascii_keys(ascii_query_key(raw)):
                if k != key:
                    alt += [a for a in self.analyses(k) if a.lemma_id]
            if alt and max(a.freq for a in alt) > 5 * max(own, 0) + 50:
                alt.sort(key=lambda a: -a.freq)
                t.analyses = alt
                t.low_conf = True
        return t

    # --- tagging ------------------------------------------------------------
    def tag(self, toks: list[Tok]):
        words = [t.key for t in toks]
        raw = [t.raw for t in toks]
        ck = "\x00".join(raw)
        hit = self._tags.get(ck)
        if hit is None:
            cands = []
            for t in toks:
                ms = list(dict.fromkeys(a.msd for a in t.analyses)) if t.analyses else None
                cands.append(ms or (self.tagger.unknown_cands(t.key, t.raw) if self.tagger else ["X"]))
            if self.tagger:
                hit = self.tagger.tag(words, raw, cands)
            else:  # frequency fallback
                hit = []
                for t, cs in zip(toks, cands):
                    if t.analyses:
                        best = max(t.analyses, key=lambda a: a.freq).msd
                    else:
                        best = cs[0]
                    hit.append((best, [(best, 1.0)]))
            self._tags.put(ck, hit)
        for t, (msd, probs) in zip(toks, hit):
            t.msd, t.probs = msd, probs
            u, f = self.msd_by_name.get(msd, ("X", {}))
            t.upos, t.feats = u, f
            lem = self._pick_lemma(t, msd)
            t.lemma = self.lemmas[lem.lemma_id][0] if lem and lem.lemma_id else ""

    def _pick_lemma(self, t: Tok, msd: str):
        best = None
        for a in t.analyses:
            if a.msd == msd and (best is None or (a.lemma_id and not best.lemma_id) or
                                 (bool(a.lemma_id) == bool(best.lemma_id) and a.freq > best.freq)):
                best = a
        return best

    def feature_conf(self, t: Tok, feat: str) -> float:
        """Probability mass of candidates agreeing with the chosen value of `feat`."""
        val = t.feats.get(feat)
        mass = 0.0
        for m, p in t.probs:
            if self.msd_by_name.get(m, ("", {}))[1].get(feat) == val:
                mass += p
        return mass

    # --- resolve ----------------------------------------------------------------
    def resolve(self, sentence: str, ws: int, we: int, debug: bool = False):
        ck = (sentence, ws, we)
        hit = self._results.get(ck)
        if hit is not None and not debug:
            return hit or None
        r = self._resolve(sentence, ws, we, debug)
        self._results.put(ck, r or False)
        return r

    def _resolve(self, sentence, ws, we, debug):
        if not (0 <= ws < we <= len(sentence)):
            return None
        word = sentence[ws:we]
        if not is_word(word) or any(c.isdigit() for c in word):
            return None
        # forced boundaries at the client's word span
        spans = [(s, e, x) for s, e, x in tokenize(sentence[:ws])]
        spans.append((ws, we, word))
        spans += [(s + we, e + we, x) for s, e, x in tokenize(sentence[we:])]
        ti = next(i for i, sp in enumerate(spans) if sp[0] == ws)
        lo, hi = max(0, ti - 20), min(len(spans), ti + 21)
        spans = spans[lo:hi]
        ti -= lo
        toks = [self.token(*sp) for sp in spans]
        target = toks[ti]
        if target.key in self.form_override:
            eng = apply_case(word, self.form_override[target.key])
            return Resolved(eng, "multi" if " " in eng else "single", target.key, "X", 1.0, False)
        if not any(a.lemma_id for a in target.analyses):
            return None
        self.tag(toks)
        # make sure the target's chosen analysis has a gloss; else best glossed alternative
        chosen = self._pick_lemma(target, target.msd)
        if not chosen or not chosen.lemma_id:
            ref_freq = chosen.freq if chosen else 0
            for m, _p in target.probs:
                a = self._pick_lemma(target, m)
                # only switch to a glossed reading the context still allows, or one
                # that is more frequent than the unglossed reading the tagger chose
                if a and a.lemma_id and _p < 0.15 and a.freq <= ref_freq:
                    continue
                if a and a.lemma_id:
                    target.msd = m
                    target.upos, target.feats = self.msd_by_name[m]
                    chosen = a
                    break
            else:
                return None
        target.lemma = self.lemmas[chosen.lemma_id][0]
        lemma, lupos, glosses, lflags = self.lemmas[chosen.lemma_id]
        if lupos == "PROPN" and not self.curated.get(lemma):
            # Proper names: only places/organisations with a real English gloss
            if not glosses or glosses[0].lower() == lemma:
                return None
        eng, conf, dbg = grammar.english_for(self, toks, ti, chosen, lemma, lupos, glosses, lflags)
        if not eng:
            return None
        eng = apply_case(to_latin(word), eng)
        upos_conf = sum(p for m, p in target.probs if self.msd_by_name.get(m, ("",))[0] == target.upos)
        res = Resolved(eng, "multi" if " " in eng.strip() else "single", lemma, target.upos,
                       round(min(conf, upos_conf), 3), target.low_conf)
        if debug:
            res.debug = {"msd": target.msd, "feats": target.feats, "lemma": lemma,
                         "probs": target.probs[:4], **dbg,
                         "tags": [(t.raw, t.msd) for t in toks]}
        return res
