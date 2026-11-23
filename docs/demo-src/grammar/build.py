#!/usr/bin/env python3
"""Builds grammar.html (the source of docs/media/grammar.png) from the raw lookup JSON.

Every English string on the card comes from lookups/*.json, written by lookups.sh with
`immersion lookup "<sentence>" <word>`. Nothing English is typed into this file.
"""
import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (sentence, [(word, lookup slug), ...], tag)
ROWS = [
    ("Vidim kuće.", [("kuće", "plural")], "plural"),
    ("Juče sam pisao pismo.", [("sam", "perf-aux"), ("pisao", "perf-part")], "perfect tense"),
    ("Pisaću ti sutra.", [("Pisaću", "future")], "future"),
    ("Ovaj grad je veći.", [("veći", "cmp")], "comparative"),
    ("Ona je najlepša.", [("najlepša", "sup")], "superlative"),
    ("On nije ovde.", [("nije", "neg")], "copula negation"),
    ("Видим куће.", [("куће", "cyr")], "Cyrillic input"),
    ("Marko je došao.", [("Marko", "name")], "name: left untouched"),
]
FOOTER_SLUG = ("Ona je najlepša.", "najlepša", "sup")


def load(slug):
    d = json.loads((HERE / "lookups" / f"{slug}.json").read_text())
    return d or {}  # the CLI prints `null` when nothing would be shown


def sentence_html(sentence, words):
    out, i = [], 0
    marks = sorted((sentence.index(w), w) for w, _ in words)
    for pos, w in marks:
        out.append(html.escape(sentence[i:pos]))
        out.append(f'<span class="hl">{html.escape(w)}</span>')
        i = pos + len(w)
    out.append(html.escape(sentence[i:]))
    return "".join(out)


def result_html(words):
    res = [(w, load(slug)) for w, slug in words]
    if all(r.get("english") is None for _, r in res):
        return '<div class="none">nothing shown</div>', None
    modes = {r.get("mode_hint") for _, r in res}
    parts = []
    for w, r in res:
        en = html.escape(r["english"])
        if len(res) > 1:
            parts.append(f'<div class="pair"><span class="en">{en}</span><span class="src">{html.escape(w)}</span></div>')
        else:
            parts.append(f'<span class="en">{en}</span>')
    sep = '<span class="plus">+</span>'
    # Placement is decided by the extension at render time (content.js): English containing a
    # space always goes above the line; a single word goes in place only if it fits the Serbian
    # word's width, otherwise it is lifted above too. So only the multi-word case is stated, and
    # every other note shows the dictionary form (lemma) the daemon resolved the word to.
    lemmas = " + ".join(dict.fromkeys(r["lemma"] for _, r in res))
    multi = any(" " in r["english"].strip() for _, r in res)
    note = f"from {html.escape(lemmas)}" + (" · above the line" if multi else "")
    return sep.join(parts), note


rows_html = []
for sentence, words, tag in ROWS:
    res, note = result_html(words)
    note_html = f'<div class="note">{note}</div>' if note else '<div class="note">names, numbers: no overlay</div>'
    rows_html.append(f"""
    <div class="row">
      <div class="sr">{sentence_html(sentence, words)}</div>
      <div class="arrow">&rarr;</div>
      <div class="res">{res}</div>
      <div class="tagcol"><span class="tag">{html.escape(tag)}</span>{note_html}</div>
    </div>""")

fs, fw, fslug = FOOTER_SLUG
fd = load(fslug)
footer_cmd = f'<span class="prompt">$</span> immersion lookup "{html.escape(fs)}" {html.escape(fw)}'
raw = (HERE / "lookups" / f"{fslug}.json").read_text().splitlines()
def _fl(l):
    t = html.escape(l).replace(" ", "&nbsp;")
    return f'<span class="v">{t}</span>' if '"english"' in l else t
footer_out = "<br>".join(_fl(l) for l in raw[:5]) + '<br><span class="more">&nbsp;&nbsp;…</span>'

page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Grammar card</title>
<style>
  :root {{
    --bg: #14161b; --surface: #1a1d23; --line: #262a32; --text: #ece9e2; --muted: #8d939e;
    --dim: #5f6570; --warm: #e8b04b; --cool: #6cb8e6;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ background: var(--bg); }}
  body {{ width: 880px; font-family: "Adwaita Sans", Inter, system-ui, sans-serif; color: var(--text);
         -webkit-font-smoothing: antialiased; }}
  #card {{ padding: 46px 48px 40px; background: var(--bg); }}
  .eyebrow {{ font-size: 12px; letter-spacing: .14em; text-transform: uppercase; color: var(--cool); font-weight: 600; }}
  h1 {{ font-size: 31px; font-weight: 650; letter-spacing: -.015em; margin-top: 10px; }}
  h1 em {{ font-style: normal; color: var(--warm); }}
  .lede {{ color: var(--muted); font-size: 15px; line-height: 1.55; margin-top: 10px; max-width: 640px; }}
  .legend {{ display: flex; gap: 22px; margin-top: 18px; font-size: 12.5px; color: var(--muted); }}
  .legend i {{ display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 7px; vertical-align: 0; }}
  .table {{ margin-top: 26px; border: 1px solid var(--line); border-radius: 14px; background: var(--surface); overflow: hidden; }}
  .head, .row {{ display: grid; grid-template-columns: 262px 28px 1fr 196px; align-items: center; column-gap: 14px; padding: 0 24px; }}
  .head {{ height: 38px; font-size: 11px; letter-spacing: .12em; text-transform: uppercase; color: var(--dim); font-weight: 600;
           border-bottom: 1px solid var(--line); }}
  .row {{ min-height: 66px; padding-top: 12px; padding-bottom: 12px; }}
  .row + .row {{ border-top: 1px solid var(--line); }}
  .sr {{ margin-left: -6px; font-family: "Noto Serif", Georgia, serif; font-size: 20px; color: #d9d6cf; white-space: nowrap; }}
  .hl {{ color: var(--cool); background: rgba(108,184,230,.13); border-radius: 5px; padding: 1px 5px; margin: 0 1px;
         box-shadow: inset 0 -2px 0 rgba(108,184,230,.55); }}
  .arrow {{ color: var(--dim); font-size: 18px; text-align: center; }}
  .res {{ display: flex; align-items: center; gap: 10px; }}
  .en {{ color: var(--warm); font-size: 20px; font-weight: 600; letter-spacing: -.005em; white-space: nowrap; }}
  .pair {{ display: flex; flex-direction: column; line-height: 1.15; }}
  .pair .src {{ font-size: 11.5px; color: var(--cool); opacity: .85; margin-top: 3px; font-family: "Noto Serif", serif; }}
  .plus {{ color: var(--dim); font-size: 15px; }}
  .none {{ color: var(--muted); font-style: italic; font-size: 15px; }}
  .none::before {{ content: "—  "; font-style: normal; color: var(--dim); }}
  .tagcol {{ display: flex; flex-direction: column; align-items: flex-start; gap: 5px; }}
  .tag {{ font-size: 12px; font-weight: 600; color: var(--text); border: 1px solid #343944; background: #20242b;
          border-radius: 999px; padding: 3px 10px; white-space: nowrap; }}
  .note {{ font-size: 11.5px; color: var(--dim); padding-left: 2px; }}
  .foot {{ margin-top: 22px; font-family: "JetBrainsMono NF", "JetBrains Mono", ui-monospace, monospace; font-size: 12.5px;
           line-height: 1.7; background: #0f1115; border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; color: #c9c6bf; }}
  .foot .prompt {{ color: var(--dim); }}
  .foot .k {{ color: #9aa3b0; }} .foot .v {{ color: var(--warm); }}
  .foot .out {{ color: var(--muted); }}
  .foot .more {{ color: var(--dim); font-family: "Adwaita Sans", Inter, sans-serif; font-size: 15px; letter-spacing: .1em; }}
  .cap {{ margin-top: 12px; font-size: 12.5px; color: var(--dim); }}
  .cap code {{ font-family: "JetBrainsMono NF", ui-monospace, monospace; color: var(--muted); font-size: 12px; }}
</style></head>
<body><div id="card">
  <div class="eyebrow">Grammar-aware</div>
  <h1>It reads the <em>sentence</em>, not just the word</h1>
  <p class="lede">A part-of-speech tagger looks at the whole sentence before choosing the English, so the
  same dictionary word comes out as a plural, a tense or a comparison.</p>
  <div class="legend"><span><i style="background:var(--cool)"></i>word under the pointer</span>
    <span><i style="background:var(--warm)"></i>English that fades in</span></div>
  <div class="table">
    <div class="head"><div>Serbian</div><div></div><div>Shown</div><div>What it handled</div></div>
    {''.join(rows_html)}
  </div>
  <div class="foot">{footer_cmd}<br><span class="out">{footer_out}</span></div>
  <p class="cap">Every result above is real output of <code>immersion lookup "&lt;sentence&gt;" &lt;word&gt;</code> against the installed lexicon.</p>
</div></body></html>
"""
(HERE / "grammar.html").write_text(page)
print("wrote", HERE / "grammar.html")
