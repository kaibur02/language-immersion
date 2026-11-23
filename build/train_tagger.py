#!/usr/bin/env python3
"""Train the MSD tagger on UD_Serbian-SET, constrained by srLex candidates.

Writes data/generated/tagger.pkl and prints accuracy on the UD test split.
"""
from __future__ import annotations

import os
import random
import sys
import time
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from immersion.lexicon import Lexicon  # noqa: E402
from immersion.tagger import Tagger, Trainer, token_features  # noqa: E402
from immersion.text import normalize_key  # noqa: E402

UD = os.path.join(ROOT, "data", "sources", "ud_sr")
GEN = os.path.join(ROOT, "data", "generated")


def read_conllu(path):
    sents, cur = [], []
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line:
            if cur:
                sents.append(cur)
                cur = []
            continue
        if line.startswith("#"):
            continue
        p = line.split("\t")
        if "-" in p[0] or "." in p[0]:
            continue
        cur.append((p[1], p[4], p[3], p[5]))  # form, xpos, upos, feats
    if cur:
        sents.append(cur)
    return sents


def main():
    lex = Lexicon(GEN)
    train = read_conllu(os.path.join(UD, "sr_set-ud-train.conllu"))
    dev = read_conllu(os.path.join(UD, "sr_set-ud-dev.conllu"))
    test = read_conllu(os.path.join(UD, "sr_set-ud-test.conllu"))

    suffix = defaultdict(Counter)
    for s in train:
        for form, msd, _, _ in s:
            k = normalize_key(form)
            if not lex.analyses(k):
                for n in (1, 2, 3, 4):
                    suffix[k[-n:]][msd] += 1
    suffix_cands = {sfx: [m for m, _ in c.most_common(12)] for sfx, c in suffix.items() if sum(c.values()) >= 2}
    tmp = Tagger(suffix_cands=suffix_cands)

    def prep(sents, add_gold):
        out = []
        miss = total = 0
        for s in sents:
            raw = [w for w, _, _, _ in s]
            words = [normalize_key(w) for w in raw]
            gold = [m for _, m, _, _ in s]
            cands = []
            for w, r, g in zip(words, raw, gold):
                cs = list(dict.fromkeys(a.msd for a in lex.analyses(w)))
                if not cs:
                    cs = list(tmp.unknown_cands(w, r))
                total += 1
                if g not in cs:
                    miss += 1
                    if add_gold:
                        cs.append(g)
                cands.append(cs)
            out.append((words, raw, gold, cands))
        return out, miss / max(1, total)

    tr, miss_tr = prep(train, True)
    dv, miss_dv = prep(dev, False)
    te, miss_te = prep(test, False)
    print(f"gold not in candidates: train {miss_tr:.1%} dev {miss_dv:.1%} test {miss_te:.1%}")

    trainer = Trainer()
    best = (0, None)
    t0 = time.time()
    for ep in range(10):
        random.Random(ep).shuffle(tr)
        for words, raw, gold, cands in tr:
            p1 = p2 = "<s>"
            for i in range(len(words)):
                feats = token_features(words, raw, i, p1, p2)
                guess = trainer.predict(feats, cands[i]) if len(cands[i]) > 1 else cands[i][0]
                trainer.update(feats, gold[i], guess)
                p2, p1 = p1, guess
        tg = Tagger(trainer.averaged(), suffix_cands)
        acc = evaluate(tg, dv)[0]
        print(f"epoch {ep+1}: dev MSD {acc:.2%}  [{time.time()-t0:.0f}s]")
        if acc > best[0]:
            best = (acc, tg)
        elif ep >= 4:
            break
    tg = best[1]
    tg.temperature = calibrate(tg, dv, lex)
    acc, upos_acc, num_acc = evaluate(tg, te, lex)
    print(f"TEST: MSD {acc:.2%}  UPOS {upos_acc:.2%}  Number {num_acc:.2%}  T={tg.temperature}")
    tg.save(os.path.join(GEN, "tagger.pkl"))
    print("saved", os.path.getsize(os.path.join(GEN, "tagger.pkl")) / 1e6, "MB")


def evaluate(tg, data, lex=None):
    n = ok = ok_u = ok_n = n_n = 0
    for words, raw, gold, cands in data:
        res = tg.tag(words, raw, cands)
        for (m, _), g in zip(res, gold):
            n += 1
            ok += m == g
            if lex:
                pu, pf = lex.msd_by_name.get(m, ("?", {}))
                gu, gf = lex.msd_by_name.get(g, ("??", {}))
                ok_u += pu == gu or m[:1] == g[:1]
                if "Number" in gf:
                    n_n += 1
                    ok_n += pf.get("Number") == gf.get("Number")
    return ok / n, ok_u / max(1, n), ok_n / max(1, n_n)


def calibrate(tg, data, lex):
    """Pick the softmax temperature whose confidence>=0.85 bucket is >=95% correct on Number."""
    best_t = 1.0
    for T in (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0):
        tg.temperature = T
        hi = hi_ok = 0
        for words, raw, gold, cands in data:
            res = tg.tag(words, raw, cands)
            for (m, probs), g in zip(res, gold):
                gf = lex.msd_by_name.get(g, ("", {}))[1]
                if "Number" not in gf or len(probs) < 2:
                    continue
                val = lex.msd_by_name.get(m, ("", {}))[1].get("Number")
                mass = sum(p for mm, p in probs if lex.msd_by_name.get(mm, ("", {}))[1].get("Number") == val)
                if mass >= 0.85:
                    hi += 1
                    hi_ok += val == gf.get("Number")
        prec = hi_ok / max(1, hi)
        print(f"  T={T}: conf>=0.85 covers {hi} ambiguous tokens, precision {prec:.2%}")
        if prec >= 0.955:
            return T  # smallest T that is still precise -> most coverage at the gate
    return best_t


if __name__ == "__main__":
    main()
