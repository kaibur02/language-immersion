"""English generation: constructions (perfect, future, conditional, copula, da+present)
and per-POS inflection, with a confidence gate that falls back to the base form."""
from __future__ import annotations

CLAUSE_BREAK_PUNCT = set(",;:.!?()\"„“”«»–—")
CLAUSE_BREAK_WORDS = {"i", "a", "ali", "ili", "da", "što", "jer", "ako", "kad", "kada", "dok",
                      "koji", "koja", "koje", "kojeg", "kojem", "kojoj", "kojima", "kojih", "kojim",
                      "gde", "kako", "pa", "nego", "već", "iako", "mada", "čim", "pošto"}
NEG_BITI = {"nisam", "nisi", "nije", "nismo", "niste", "nisu"}
NEG_HTETI = {"neću", "nećeš", "neće", "nećemo", "nećete", "necu", "neces", "nece", "necemo", "necete"}
MOTION = {"ići", "doći", "otići", "ući", "ulaziti", "dolaziti", "odlaziti", "putovati", "krenuti",
          "stići", "voziti", "trčati", "poći", "vratiti", "preći", "seliti", "preseliti"}


def _clause(toks, ti):
    """Index range [a, b) of the clause containing token ti."""
    a = ti
    while a > 0:
        p = toks[a - 1]
        if p.raw in CLAUSE_BREAK_PUNCT or (p.key in CLAUSE_BREAK_WORDS and a - 1 != ti):
            break
        a -= 1
    b = ti + 1
    while b < len(toks):
        p = toks[b]
        if p.raw in CLAUSE_BREAK_PUNCT or p.key in CLAUSE_BREAK_WORDS:
            break
        b += 1
    # a clause-opening conjunction belongs to the clause it opens
    return a, b


def _is_lpart(t):
    f = t.feats
    return f.get("VerbForm") == "Part" and f.get("Tense") == "Past" and f.get("Voice", "Act") == "Act"


def _is_biti_pres_aux(t):
    return t.lemma == "biti" and t.feats.get("Tense") == "Pres" and t.feats.get("Mood", "Ind") == "Ind"


def _is_cnd(t):
    return t.lemma == "biti" and t.feats.get("Mood") == "Cnd"


def _form(lex, base, key):
    if not key:
        return base
    return lex.en.get(base, {}).get(key, base if key not in ("pl",) else None) or base


def _copula(f, neg):
    p, n = f.get("Person", "3"), f.get("Number", "Sing")
    if n == "Plur" or p == "2":
        return "aren't" if neg else "are"
    if p == "1":
        return "am not" if neg else "am"
    return "isn't" if neg else "is"


def _curated(lex, lemma, upos, feats):
    for u, pat, eng, fl in lex.curated.get(lemma, ()):
        if u not in ("*", upos):
            continue
        if all(feats.get(k) == v for k, v in pat.items()):
            return eng, fl
    return None, None


def english_for(lex, toks, ti, chosen, lemma, lupos, glosses, lflags):
    t = toks[ti]
    f = t.feats
    upos = t.upos
    gate = lex.min_conf
    dbg = {}
    conf = 1.0
    a, b = _clause(toks, ti)
    clause = toks[a:b]
    dbg["clause"] = [x.raw for x in clause]

    def ok(feat):
        nonlocal conf
        c = lex.feature_conf(t, feat)
        conf = min(conf, c)
        return c >= gate

    # ---- auxiliaries -------------------------------------------------------
    if lemma == "biti":
        neg = t.key in NEG_BITI
        if f.get("Mood") == "Cnd":
            return "would", conf, dbg
        if f.get("VerbForm") == "Inf":
            return "be", conf, dbg
        if f.get("Tense") == "Fut":
            return "will be", conf, dbg
        if f.get("VerbForm") == "Part":
            perfect = any(_is_biti_pres_aux(x) for x in clause if x is not t)
            if perfect:
                return "been", conf, dbg
            return ("were" if f.get("Number") == "Plur" else "was"), conf, dbg
        if f.get("Tense") == "Pres":
            lpart = [x for x in clause if x is not t and _is_lpart(x) and x.lemma != "biti"]
            if lpart and upos == "AUX":
                dbg["construction"] = "perfect"
                p, n = f.get("Person", "3"), f.get("Number", "Sing")
                has = p == "3" and n == "Sing"
                if neg:
                    return ("hasn't" if has else "haven't"), conf, dbg
                return ("has" if has else "have"), conf, dbg
            dbg["construction"] = "copula"
            return _copula(f, neg), conf, dbg
        if f.get("Tense") in ("Past", "Imp"):
            return ("were" if f.get("Number") == "Plur" else "was"), conf, dbg
        return "be", conf, dbg

    if lemma == "hteti" and upos == "AUX":
        dbg["construction"] = "future"
        return ("won't" if t.key in NEG_HTETI else "will"), conf, dbg

    # ---- curated rows -------------------------------------------------------
    eng, cfl = _curated(lex, lemma, upos, f)
    fixed = False
    flags = set(lflags)
    if eng is not None:
        flags |= cfl
        fixed = "fixed" in cfl
        dbg["source"] = "curated"
    elif glosses:
        eng = glosses[0]
        fixed = "fixed" in flags
        dbg["source"] = "lexicon"
    else:
        return None, 0, dbg
    # ---- context rules --------------------------------------------------------
    if upos == "ADP" and lemma in ("u", "na"):
        case = f.get("Case")
        for x in toks[ti + 1:ti + 4]:  # the governed word decides the case
            if x.upos in ("NOUN", "PROPN", "PRON", "ADJ", "DET", "NUM") and "Case" in x.feats:
                case = x.feats["Case"]
                break
        if case == "Acc" and any(x.lemma in MOTION for x in clause):
            return "to", conf, dbg

    if not lex.grammar_enabled or fixed:
        return eng, conf, dbg

    # ---- verbs ------------------------------------------------------------------
    if upos in ("VERB", "AUX"):
        vf, tense, mood = f.get("VerbForm"), f.get("Tense"), f.get("Mood")
        if vf == "Inf":
            return eng, conf, dbg
        if vf == "Conv":
            return _form(lex, eng, "ger"), conf, dbg
        if vf == "Part" and f.get("Voice") == "Pass":
            return _form(lex, eng, "pp"), conf, dbg
        if vf == "Part" and tense == "Past":
            if any(_is_cnd(x) for x in clause):
                dbg["construction"] = "conditional"
                return eng, conf, dbg
            if any(_is_biti_pres_aux(x) for x in clause):
                dbg["construction"] = "perfect"
                return _form(lex, eng, "pp"), conf, dbg
            if not ok("Tense"):
                return eng, conf, dbg
            return _form(lex, eng, "past"), conf, dbg
        if tense == "Fut":
            dbg["construction"] = "synthetic-future"
            return "will " + eng, conf, dbg
        if mood == "Imp":
            return eng, conf, dbg
        if tense in ("Past", "Imp") and vf == "Fin":
            return (_form(lex, eng, "past") if ok("Tense") else eng), conf, dbg
        if tense == "Pres":
            # da + present ("hoću da pišem") -> base; also after modal hteti/moći/morati
            for j in range(max(0, ti - 3), ti):
                if toks[j].key == "da" and toks[j].upos == "SCONJ":
                    dbg["construction"] = "da+present"
                    return eng, conf, dbg
            if any(x.lemma == "hteti" and x.upos == "AUX" for x in clause):
                dbg["construction"] = "future"
                return eng, conf, dbg
            if f.get("Person") == "3" and f.get("Number") == "Sing" and ok("Person") and ok("Number"):
                return _form(lex, eng, "3sg"), conf, dbg
            return eng, conf, dbg
        return eng, conf, dbg

    # ---- nouns --------------------------------------------------------------------
    if upos in ("NOUN", "PROPN"):
        if (f.get("Number") == "Plur" and not ({"plural_only", "uncountable"} & flags)
                and ok("Number")):
            return _form(lex, eng, "pl"), conf, dbg
        return eng, conf, dbg

    # ---- adjectives / adverbs -----------------------------------------------------
    if upos in ("ADJ", "ADV", "DET"):
        d = f.get("Degree")
        if d == "Cmp" and ok("Degree"):
            return _form(lex, eng, "cmp"), conf, dbg
        if d == "Sup" and ok("Degree"):
            return _form(lex, eng, "sup"), conf, dbg
        if f.get("VerbForm") == "Part":
            return _form(lex, eng, "pp"), conf, dbg
        return eng, conf, dbg

    return eng, conf, dbg
