# Language immersion — common tasks
PY ?= python3
.PHONY: all data lexicon tagger extension install uninstall test test-browser doctor

all: data extension

data: lexicon tagger                      ## build lexicon + tagger (needs data/sources, see tools/fetch-data.sh)
lexicon:
	PYTHONPATH=build .buildvenv/bin/python build/build_lexicon.py
tagger:
	$(PY) build/train_tagger.py

extension:                                ## dist/firefox (MV2) + dist/chromium (MV3)
	cd extension && node build.mjs

install: extension                        ## user-level install / update (no root)
	$(PY) packaging/install.py
uninstall:
	$(PY) packaging/install.py --uninstall

test:                                     ## golden grammar set
	$(PY) tests/golden.py
test-browser:                             ## headless Chromium + Firefox against the running daemon
	cd extension && node tests/run.mjs && node tests/run-firefox.mjs

doctor:
	immersion doctor
