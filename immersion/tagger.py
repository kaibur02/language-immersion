"""Lexicon-constrained averaged-perceptron MSD tagger.

One feature implementation serves training (build/train_tagger.py) and runtime,
so they can never drift apart. Candidates for each token come from srLex; unknown
words get the MSDs most often seen with their suffix in training.
"""
from __future__ import annotations

import math
import pickle
from collections import defaultdict


def token_features(words: list[str], raw: list[str], i: int, p1: str, p2: str) -> list[str]:
    w = words[i]
    prev = words[i - 1] if i > 0 else "<s>"
    nxt = words[i + 1] if i + 1 < len(words) else "</s>"
    prev2 = words[i - 2] if i > 1 else "<s>"
    nxt2 = words[i + 2] if i + 2 < len(words) else "</s>"
    s3 = w[-3:]
    f = [
        "b",
        "w=" + w,
        "s1=" + w[-1:],
        "s2=" + w[-2:],
        "s3=" + s3,
        "s4=" + w[-4:],
        "p3=" + w[:3],
        "pw=" + prev,
        "nw=" + nxt,
        "p2w=" + prev2,
        "n2w=" + nxt2,
        "t1=" + p1,
        "t12=" + p1 + "|" + p2,
        "t1s3=" + p1 + "|" + s3,
        "ns3=" + nxt[-3:],
        "ps3=" + prev[-3:],
        "pw_w=" + prev + "|" + w,
        "w_nw=" + w + "|" + nxt,
    ]
    r = raw[i]
    if r[:1].isupper():
        f.append("cap" if i > 0 else "cap0")
    if any(c.isdigit() for c in r):
        f.append("dig")
    if not any(c.isalpha() for c in r):
        f.append("punct=" + r)
    return f


class Tagger:
    def __init__(self, weights=None, suffix_cands=None, temperature=1.0):
        self.weights: dict[str, dict[str, float]] = weights or {}
        self.suffix_cands: dict[str, list[str]] = suffix_cands or {}
        self.temperature = temperature

    # --- persistence ---
    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            d = pickle.load(f)
        return cls(d["weights"], d["suffix_cands"], d.get("temperature", 1.0))

    def save(self, path):
        with open(path, "wb") as f:
            pickle.dump({"weights": self.weights, "suffix_cands": self.suffix_cands,
                         "temperature": self.temperature}, f, protocol=pickle.HIGHEST_PROTOCOL)

    def unknown_cands(self, word: str, raw: str) -> list[str]:
        if not any(c.isalpha() for c in raw):
            return ["Z"] if not any(c.isdigit() for c in raw) else ["Mdc"]
        for n in (4, 3, 2, 1):
            c = self.suffix_cands.get(word[-n:])
            if c:
                return c
        return ["Ncmsn"]

    def scores(self, feats: list[str], cands: list[str]) -> list[float]:
        sc = [0.0] * len(cands)
        W = self.weights
        for f in feats:
            wf = W.get(f)
            if wf is None:
                continue
            for j, c in enumerate(cands):
                v = wf.get(c)
                if v:
                    sc[j] += v
        return sc

    def tag(self, words: list[str], raw: list[str], cands: list[list[str]]):
        """Greedy decode. Returns [(best_msd, [(msd, prob), ...])] per token."""
        out = []
        p1 = p2 = "<s>"
        T = self.temperature
        for i in range(len(words)):
            cs = cands[i]
            if len(cs) == 1:
                out.append((cs[0], [(cs[0], 1.0)]))
                p2, p1 = p1, cs[0]
                continue
            sc = self.scores(token_features(words, raw, i, p1, p2), cs)
            m = max(sc)
            ex = [math.exp((s - m) / T) for s in sc]
            z = sum(ex)
            probs = sorted(((c, e / z) for c, e in zip(cs, ex)), key=lambda x: -x[1])
            best = probs[0][0]
            out.append((best, probs))
            p2, p1 = p1, best
        return out


class Trainer:
    """Averaged perceptron trainer."""

    def __init__(self):
        self.w = defaultdict(lambda: defaultdict(float))
        self.totals = defaultdict(float)
        self.stamps = defaultdict(int)
        self.i = 0

    def _upd(self, f, c, v):
        key = (f, c)
        self.totals[key] += (self.i - self.stamps[key]) * self.w[f][c]
        self.stamps[key] = self.i
        self.w[f][c] += v

    def update(self, feats, truth, guess):
        self.i += 1
        if truth == guess:
            return
        for f in feats:
            self._upd(f, truth, 1.0)
            self._upd(f, guess, -1.0)

    def predict(self, feats, cands):
        best, bs = cands[0], -1e18
        for c in cands:
            s = 0.0
            for f in feats:
                wf = self.w.get(f)
                if wf:
                    s += wf.get(c, 0.0)
            if s > bs:
                best, bs = c, s
        return best

    def averaged(self, prune=1e-3):
        out = {}
        for f, wf in self.w.items():
            d = {}
            for c, v in wf.items():
                key = (f, c)
                tot = self.totals[key] + (self.i - self.stamps[key]) * v
                a = tot / max(1, self.i)
                if abs(a) > prune:
                    d[c] = round(a, 4)
            if d:
                out[f] = d
        return out
