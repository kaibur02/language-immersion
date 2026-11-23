import sys, time
import os; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from immersion.lexicon import Lexicon
lex = Lexicon(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'generated'))
tests = [
 ("Vidim kuće.", "kuće", "houses"), ("Kuća je velika.", "Kuća", "House"), ("Kuća je velika.", "je", "is"),
 ("Kuća je velika.", "velika", "big"), ("Juče sam pisao pismo.", "sam", "have"), ("Juče sam pisao pismo.", "pisao", "written"),
 ("Ja ću doći.", "ću", "will"), ("Ja ću doći.", "doći", "come"), ("Pisaću sutra.", "Pisaću", "Will write"),
 ("Ja bih išao.", "bih", "would"), ("Ja bih išao.", "išao", "go"), ("On nije ovde.", "nije", "isn't"),
 ("On nije ovde.", "ovde", "here"), ("Daj mi knjigu.", "mi", "me"), ("Mi smo ovde.", "Mi", "We"), ("Mi smo ovde.", "smo", "are"),
 ("Ovaj grad je veći.", "veći", "bigger"), ("Ona je najlepša.", "najlepša", "most beautiful"),
 ("Видим куће.", "куће", "houses"), ("Ovo je kuca.", "kuca", "house"), ("KUĆA", "KUĆA", "HOUSE"), ("Ljubav je sve.", "Ljubav", "Love"),
 ("Marko je došao.", "Marko", None), ("Ona piše pismo.", "piše", "writes"), ("Hoću da idem kući.", "idem", "go"),
 ("Deca se igraju u parku.", "Deca", "Children"), ("Ljudi rade mnogo.", "rade", "work"), ("Vidim ljude.", "ljude", "people"),
 ("Bio sam u Beogradu.", "Beogradu", "Belgrade"), ("Idem u školu.", "u", "to"), ("Prekosutra idemo.", "Prekosutra", "Day after tomorrow"),
 ("Molim vas, sedite.", "Molim", "Please"), ("Rešavanje problema traje dugo.", "Rešavanje", "Solving"), ("Juče sam pisao pismo.", "pismo", "letter"), ("Srpski jezik je lep.", "Srpski", "Serbian"),
]
ok=0
for s, w, exp in tests:
    i = s.index(w); t=time.perf_counter()
    r = lex.resolve(s, i, i+len(w), debug=True)
    dt=(time.perf_counter()-t)*1000
    got = r.english if r else None
    ok += got == exp
    print(("OK " if got==exp else "XX ")+f"{s!r:38} {w:12} -> {got!r:22} exp {exp!r:20} {dt:5.1f}ms", "" if got==exp else (r and (r.debug.get('msd'), r.debug.get('lemma'), r.debug.get('construction'), r.debug.get('probs')[:2])))
print(ok, "/", len(tests))
