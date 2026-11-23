# 03 — Lexicon and Grammar

## 1. Pipeline overview

```mermaid
flowchart LR
  A["srLex 1.3<br/>form·lemma·MSD·UPOS·feats·freq"] --> N
  B["Wiktextract (kaikki)<br/>Serbo-Croatian JSONL"] --> G
  C["apertium-hbs-eng<br/>bilingual .dix"] --> G
  D["curated/core.tsv<br/>curated/rules.toml"] --> J
  E["English inflection data<br/>(lemminflect/AGID + irregular.tsv)"] --> F
  U["UD_Serbian-SET<br/>CoNLL-U"] --> T
  N["Normalise forms<br/>(Latin, NFC, digraphs)"] --> J["Join lemma+UPOS → gloss candidates<br/>(ekavian/ijekavian, form_of)"]
  G["Gloss extraction<br/>→ ≤5 single equivalents"] --> J
  J --> R["Rank + curated override"]
  R --> F["Precompute English forms<br/>per gloss"]
  T["Train perceptron tagger<br/>(lexicon-constrained)"] --> O
  F --> O["Emit: lexicon.bin · forms.fst ·<br/>forms_ascii.fst · tagger.bin · report.json"]
```

All steps are in `crates/lexicon-build` (Rust) except English inflection extraction, which is a small Python script producing a TSV (`tools/english_forms.py`). The build is deterministic: same inputs (sha256 pinned in `data/sources.toml`) → byte-identical outputs.

## 2. Sources (pin exact versions + sha256 at build time)

| Id | Source | Get it | Licence | Used for |
|---|---|---|---|---|
| `srlex` | srLex 1.3, CLARIN.SI handle `11356/1233` | download the TSV from the repository page | CC BY-SA 4.0 | forms → lemma + MSD + UD feats + frequency |
| `kaikki_sh` | Wiktextract English-Wiktionary extract, language `Serbo-Croatian` (`lang_code: "sh"`) | per-language JSONL on kaikki.org [VERIFY filename]; fallback: the full raw extract filtered to `lang_code == "sh"` | CC BY-SA 4.0 + GFDL | main English glosses; Cyrillic/Latin forms; `form_of`/`alt_of` links |
| `apertium` | `apertium-hbs-eng` (GitHub apertium org), file `apertium-hbs-eng.hbs-eng.dix` | git clone at a pinned commit | GPL-3.0 | secondary lemma pairs |
| `ud_sr` | UD_Serbian-SET (UniversalDependencies GitHub), latest release tag | git clone at tag | CC BY-SA 4.0 | tagger training (train/dev/test splits) |
| `ud_hr` (optional) | UD_Croatian-SET | same | CC BY-SA 4.0 | extra tagger training data (flag `--with-hr`) |
| `en_infl` | `lemminflect` package data [VERIFY licence: expected MIT] or AGID | pip in a venv at build | permissive | English plural/past/participle/3sg/-ing/comparative forms |
| `curated` | this repo | — | project data licence | overrides, function words |

**Compiled data licence**: because Apertium data is GPL-3.0 and the rest is CC BY-SA 4.0 (one-way compatible into GPLv3), the compiled files in `data/generated/` are distributed under **GPL-3.0** with attribution in `data/licenses/ATTRIBUTION.md`. Build flag `--no-apertium` produces a CC BY-SA 4.0 build. Code stays MIT/Apache-2.0. (Not legal advice; re-check before public release.)

## 3. Normalisation (shared by build and runtime — one Rust function `normalize_key`)

1. NFC.
2. Map digraph code points: `Ǆ ǅ ǆ Ǉ ǈ ǉ Ǌ ǋ ǌ` → `DŽ Dž dž LJ Lj lj NJ Nj nj`.
3. Cyrillic → Latin (lossless table): а a, б b, в v, г g, д d, ђ đ, е e, ж ž, з z, и i, ј j, к k, л l, љ lj, м m, н n, њ nj, о o, п p, р r, с s, т t, ћ ć, у u, ф f, х h, ц c, ч č, џ dž, ш š (+ uppercase; uppercase `Љ` → `Lj` or `LJ` depending on neighbouring case).
4. Strip **prosodic accents only**: NFD, remove U+0300 (grave), U+0301 (acute), U+0302 (circumflex — only over vowels), U+0303 (tilde), U+0304 (macron), U+030F (double grave), U+0311 (inverted breve); then NFC. **Do not** remove U+030C (caron) or U+0301 when it sits on `c`/`C` (that is `ć`): implement as "remove listed marks unless the base+mark composes to one of č ć š ž đ Č Ć Š Ž Đ". Test with `kȕća`→`kuća`, `ćȁo`→`ćao`, `šȅst`→`šest`.
5. Lowercase (Unicode, locale-independent).
6. Typographic apostrophes `’ʼ` → `'`; strip soft hyphen U+00AD and zero-width chars.

`ascii_fold_key` (for the diacritic-less index): after `normalize_key`, `č ć → c`, `š → s`, `ž → z`, `đ → dj` *and* `d` (index both), `dž → dz`.

## 4. Gloss extraction (kaikki)

For each JSONL entry with `lang_code == "sh"`:
- Key = `normalize_key(word)` (the page title has no accent marks; accents appear only in `forms`/`head_templates`).
- Skip entries whose `word` is Cyrillic (Latin pages carry the same content); keep Cyrillic forms only for the translit test set.
- POS map: `noun→NOUN`, `name→PROPN`, `verb→VERB`, `adj→ADJ`, `adv→ADV`, `pron→PRON`, `det→DET`, `num→NUM`, `prep→ADP`, `postp→ADP`, `conj→CCONJ|SCONJ`, `particle→PART`, `intj→INTJ`, `contraction→*`.
- Senses: if a sense has `form_of` or `alt_of` (e.g. ekavian page pointing to ijekavian lemma, or "plural of") → record a **redirect** to the target lemma instead of glosses.
- Tags demoting a sense (rank +100): `archaic, obsolete, dialectal, rare, regional, Croatia, Bosnia, slang, vulgar`. Tags `Serbia` / `ekavian` promote (rank −10).
- For each gloss string:
  1. Remove `(...)`, `[...]`, and text after `—` or `:`.
  2. Split on `;`, then on `,` → candidates, trimmed.
  3. VERB: strip a leading `to `. Record `reflexive` if the head term includes `se`.
  4. Reject candidates with > 3 words, or containing: `used`, `indicat`, `denot`, `form of`, `plural of`, `alternative`, `spelling`, `abbreviation`, `synonym`, `one who`, `something`, `someone`, `that which`, quotes, or digits.
  5. Keep ≤ 5 candidates per (lemma, UPOS), ordered by (sense rank, position in sense).

## 5. Join and rank

For every distinct (lemma, UPOS) in srLex:
1. Exact key match in kaikki (same UPOS family).
2. Follow redirects (max depth 2).
3. **Ekavian → ijekavian**: generate variants by replacing one `e` in the stem with `ije` and with `je` (each position, max 6 variants), plus known patterns (`-eo` ↔ `-io`, `ре-`); first existing kaikki key wins.
4. Apertium pairs for (lemma, UPOS).
5. No gloss → lemma is "unglossed" (form still analysable, display nothing).

Ranking within candidates: curated override > kaikki (sense order) > apertium. Store `gloss_flags`: `plural_only` (English gloss is already plural, e.g. *pantalone* → "trousers"), `uncountable` (from curated or English data), `phrasal` (multi-word), `reflexive`.

Coverage report (`report.json`, also printed): % of srLex lemmas glossed weighted by frequency; % of tokens in UD test set glossed; list of top-500 unglossed lemmas by frequency (feeds curation).

## 6. Grammar: tagger

### 6.1 Why a tagger
Serbian forms are highly ambiguous (*kuće* = gen. sg. / nom. pl. / acc. pl.; *je* = "is" / "her"; *mi* = "we" / "me"). Choosing the English form needs the sentence. A lexicon-constrained tagger is small, fast and deterministic.

### 6.2 Model
- Averaged perceptron, greedy left-to-right, predicting the **full MSD** (MULTEXT-East tag, as in UD_Serbian-SET XPOS).
- Candidate set per token: MSDs that srLex lists for the token's form (after MSD-tagset mapping, §6.4); unknown forms → all MSDs seen in training with matching suffix class (top 20 by suffix frequency).
- Features: bias; lowercased word; suffixes 1–4; prefix 1–3; is-capitalised; has-digit; previous/next word (lowercased); previous 2 predicted MSDs; previous MSD + current suffix-3; next word suffix-3.
- Training: 10 epochs over UD_Serbian-SET train (+ `ud_hr` if flag), early stop on dev. Implemented in `crates/lexicon` behind feature `train` so feature extraction is one implementation for training and inference.
- Output per token: best MSD, margin to the second best, and the **per-feature** decision (Number, Case, Person, Tense, VerbForm, Mood, Degree, Gender) with confidence = 1 if all candidates within margin < τ agree on that feature, else the share of score mass.
- Targets on UD test: MSD accuracy ≥ 90 %, UPOS ≥ 96 %, Number ≥ 95 %. Report them in `report.json`.
- Size < 5 MB; inference < 0.3 ms per 30-token sentence.

### 6.3 Confidence gate
A grammatical change (plural, tense, degree, person) is applied only if the tagger's confidence for that feature ≥ `grammar.min_confidence` (default 0.85). Otherwise use the base gloss. Lemma choice uses UPOS confidence; if the top two lemmas tie, use srLex frequency.

### 6.4 Tagset alignment
srLex 1.3 carries MTE MSDs and UD UPOS+features; UD_Serbian-SET XPOS uses MTE (possibly another revision). Build step `align-tagsets` maps both to **UD UPOS + UD features**, which is what the runtime uses. Tagger predicts a (UPOS, feats) string; candidate sets come from srLex's UD columns. This removes any MTE-revision mismatch.

## 7. English generation

### 7.1 Construction detection (clause = tokens between punctuation `, ; : . ! ?` and conjunctions `i, a, ali, ili, da, što, koji…`)
| Construction | Detection | Effect |
|---|---|---|
| Perfect | AUX *biti* clitic present-tense (`sam si je smo ste su`, neg. `nisam…`) + l-participle (VerbForm=Part, Tense=Past) in the same clause | aux → "have"/"has" ("haven't"/"hasn't"); participle → past participle |
| Future I | AUX *hteti* clitic (`ću ćeš će ćemo ćete`) + infinitive, or infinitive before clitic | aux → "will" (neg. `neću…` → "won't"); infinitive → base |
| Synthetic future | single token VERB Tense=Fut (`pisaću`) | "will" + base (multi-word → ABOVE_LINE) |
| Conditional | AUX *biti* Mood=Cnd (`bih bi bismo biste`) | "would"; participle → base |
| Copula | AUX/VERB *biti* present without l-participle | "am/is/are" by person+number (neg. "am not"/"isn't"/"aren't") |
| Passive | *biti* + passive participle | copula rule + past participle |
| `da` + present | SCONJ *da* followed by VERB present in the next 3 tokens | *da* → "to", verb → base |

### 7.2 Per-POS rules (applied to the chosen English candidate)
| UPOS + features | English |
|---|---|
| NOUN Number=Plur | plural form (skip if `plural_only` or `uncountable`) |
| NOUN Number=Sing | base |
| VERB VerbForm=Inf | base ("write") |
| VERB Mood=Ind Tense=Pres Person=3 Number=Sing | 3sg ("writes") |
| VERB Mood=Ind Tense=Pres other | base |
| VERB VerbForm=Part Tense=Past, not in perfect/conditional | simple past ("wrote") |
| VERB in perfect | past participle ("written") |
| VERB in conditional | base |
| VERB Tense=Past (aorist/imperfect) | simple past |
| VERB Mood=Imp | base |
| VERB VerbForm=Conv | -ing ("writing") |
| VERB/ADJ VerbForm=Part Voice=Pass | past participle |
| ADJ/ADV Degree=Cmp | comparative ("bigger" / "more beautiful") |
| ADJ/ADV Degree=Sup | superlative ("biggest" / "most beautiful") |
| PRON/DET personal & possessive | curated table by lemma + Case + Number + Gender (*ja→I, mene/me/meni/mi→me, mi(Nom)→we, nas/nama→us, on→he, njega/ga/njemu/mu→him, ona(Sing)→she, nju/je/ju/njoj/joj→her, ono→it, oni/one/ona(Plur)→they, njih/ih/njima/im→them, moj→my, tvoj→your, njegov→his, njen/njezin→her, naš→our, vaš→your, njihov→their, svoj→own, se/sebe→oneself*) |
| NUM | cardinal/ordinal from curated (1–100, hundreds, thousands); digits ignored |
| ADP | curated: base preposition; rule `u`+Case=Acc after motion verb → "into", `na`+Acc after motion verb → "onto" |
| Negated verbs (*ne* + verb) | *ne* → "not"; verb unchanged |

Person/number of English 3sg and copula come from the verb's own features (Serbian marks them on the verb).

### 7.3 English forms
Precomputed per gloss into `lexicon.bin`: `base, plural, past, past_participle, third_singular, gerund, comparative, superlative`. Source: `lemminflect`-style data or AGID; missing → rules: plural (`-s/-es/-ies`), past (`-ed/-d/-ied`, consonant doubling for CVC stressed one-syllable), comparative (`-er`/"more X" for ≥ 3 syllables or ≥ 2 syllables not ending in -y), plus `curated/english_irregular.tsv` overrides. For multi-word glosses, inflect the head (first word for verbs: "give up" → "gave up"; last word for nouns: "post office" → "post offices").

### 7.4 What the grammar layer does not do (fall back to base)
Articles, word order, aspect pairs (*pisati/napisati* both "write"), case meanings beyond the rules above, idioms and multi-word Serbian expressions (each word glossed separately), gender agreement (English has none), politeness *Vi*.

### 7.5 Context sense choice
v1.0: first ranked candidate + curated per-lemma context rules in `rules.toml` (e.g. `put`: if next/prev token ∈ {dug, kratak, …} → "journey" else "road" / "way"). No ML sense disambiguation (optional later behind a flag, async, never blocking).

### 7.6 Casing and punctuation
- Source all-caps (≥ 2 letters, all uppercase) → English uppercase.
- Source initial capital (first letter upper, rest not all upper; digraph-aware: `Lj`, `Nj`, `Dž` count as one capital) → capitalise the first letter of the English.
- Else lowercase English (proper-noun glosses like "Belgrade" keep their own capitals).
- Punctuation is never part of the word target, so it remains visible on the page.

## 8. Runtime resolver algorithm

```
resolve(sentence, word_start, word_end) -> Option<Resolved>
  1. tokens = tokenize(sentence) with forced boundaries at word_start/word_end
     (hyphenated compounds kept as one token; clitic-splitting not needed in Serbian Latin)
  2. t = token covering [word_start, word_end); key = normalize_key(t.text)
  3. if key has no letters → None
  4. cands = forms.fst[key]; if empty: cands = forms_ascii.fst[ascii_fold_key] (flag low_conf); if empty → None
  5. tags = tagger.tag(tokens) (cached per (sentence hash))
  6. analysis = argmax over cands of tagger score (tie → srLex freq)
  7. constructions = detect(tokens, tags)   // §7.1
  8. if curated rule matches (lemma, UPOS, feats, context) → english = rule output
     else gloss = top candidate for (analysis.lemma, analysis.upos); if none → None
          english = inflect(gloss, analysis.feats, constructions, confidence)   // §7.2–7.3
  9. english = apply_case(t.text, english)                                     // §7.6
 10. return { english, mode_hint: if english contains ' ' {multi} else {single},
              lemma, upos, confidence, low_conf }
```

Caches: per-sentence tag cache (LRU 256), per (sentence hash, word span) result cache (LRU 4 096). Budget: p99 < 1 ms after warm-up.

## 9. Binary format (`lexicon.bin`, little-endian, mmapped)

```
Header { magic "SRLX", version u16, build_hash [u8;32], section_count u16, sections[(id u16, offset u64, len u64)] }
Sections:
  STRINGS     : concatenated UTF-8, referenced by (u32 offset, u16 len)
  LEMMAS      : [ { str: StrRef, upos: u8, gloss_start: u32, gloss_count: u8, flags: u8 } ]
  ANALYSES    : [ { lemma_id: u32, feats_id: u32, freq: u32 } ]       // sorted per form group
  FEATS       : [ StrRef ]   // UD feature strings, interned
  GLOSSES     : [ { en_forms_id: u32, source: u8, rank: u8, flags: u8 } ]
  EN_FORMS    : [ { base, plural, past, past_part, third_sg, gerund, cmp, sup : StrRef } ]
  CURATED     : serialized rules (bincode) loaded at start
forms.fst       : Map key → (analysis_start u32 << 8 | count u8) packed in u64
forms_ascii.fst : Map ascii key → index into ASCII_GROUPS section (list of normalized keys)
tagger.bin      : weights (feature hash → [f32; n_classes] sparse), class table, version
```
Integrity: `build_hash` = sha256 of all input hashes + build tool version; the daemon logs it; `doctor` checks files' sha256 against `data/generated/manifest.json`.

## 10. Curated data (authored during the build)

`core.tsv` columns: `lemma, upos, feats_pattern, context_rule_id, english, flags, note`.
Authoring procedure (part of the build, step L6 in `05`): generate the top 600 lemmas by srLex frequency with their current best gloss → review each → correct glosses, fill function words, pronouns, auxiliaries, prepositions, conjunctions, particles, numbers. **A Serbian speaker should spot-check this file before release.** Required minimum rows: everything listed in §7.1 and §7.2 tables; particles *li* (main-clause question → "?"; in *da li* embedded → "whether"), *zar* → "really", *baš* → "just", *ipak* → "still", *već* → "already", *još* → "still"/"more" (rule: *još* + comparative → "even"), *samo* → "only", *čak* → "even", *evo/eto* → "here"/"there".

Policy: every Serbian function word has a curated display; nothing returns empty for a known Serbian word unless it is a personal name.
