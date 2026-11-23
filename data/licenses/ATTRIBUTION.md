# Data sources and licences

The compiled lexicon (`data/generated/lexicon.sqlite`) and tagger (`tagger.pkl`) are built from:

| Source | Licence | Used for |
|---|---|---|
| srLex 1.3 — Ljubešić, Klubička, Agić, Jazbec; CLARIN.SI repository, handle 11356/1233 | CC BY-SA 4.0 | Serbian forms → lemma, morphosyntax, frequency |
| English Wiktionary via Wiktextract / kaikki.org (Serbo-Croatian extract) | CC BY-SA 4.0 and GFDL | Main English glosses |
| apertium-hbs-eng bilingual dictionary (Apertium project) | GPL-3.0 | Secondary lemma pairs |
| UD_Serbian-SET r2.19 (Universal Dependencies) | CC BY-SA 4.0 | Tagger training/evaluation |
| LemmInflect (build-time only) | MIT | English plural/past/participle/comparative forms |
| `data/curated/core.tsv` (this project) | same as code | Function words, pronouns, overrides |

Because Apertium data is GPL-3.0 and the rest is CC BY-SA 4.0 (one-way compatible into
GPLv3), the compiled data files are distributed under **GPL-3.0**. The code is MIT OR Apache-2.0.
For private use on this machine no redistribution happens. Not legal advice.
