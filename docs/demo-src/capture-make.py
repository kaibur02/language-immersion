#!/usr/bin/env python3
"""Assemble the full terminal transcript of `make install` for the install demo.

`make install` runs two recipes (see Makefile), and make echoes each recipe line before it runs:

    install: extension
    extension:  cd extension && node build.mjs     -> prints "built <dir>" per browser
    install:    $(PY) packaging/install.py         -> prints install.out

install.out is the real (redacted) output of packaging/install.py. The extension build is
re-run here for real, but on a throw-away copy of extension/ in a temp dir, so nothing in the
project (or the installed extension) is touched; its absolute paths are then shown as they
would read from a clone at ~/language-immersion. Writes make-install.out next to this file.

Usage: python3 docs/demo-src/capture-make.py
"""
import pathlib
import re
import shutil
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent

makefile = (REPO / "Makefile").read_text()
recipe = lambda target: re.search(rf"^{target}:.*\n\t(.+)$", makefile, re.M).group(1)
py = re.search(r"^PY \?= (\S+)", makefile, re.M).group(1)
ext_cmd = recipe("extension")
inst_cmd = recipe("install").replace("$(PY)", py)

with tempfile.TemporaryDirectory(prefix="immersion-demo-") as tmp:
    clone = pathlib.Path(tmp) / "language-immersion"
    ext = clone / "extension"
    ext.mkdir(parents=True)
    shutil.copy2(REPO / "extension" / "build.mjs", ext)
    for d in ("src", "icons", "keys"):
        shutil.copytree(REPO / "extension" / d, ext / d)
    r = subprocess.run(["sh", "-c", ext_cmd], cwd=clone, capture_output=True, text=True, check=True)
    build_out = r.stdout.replace(str(clone), "~/language-immersion")

transcript = f"{ext_cmd}\n{build_out}{inst_cmd}\n" + (HERE / "install.out").read_text()
for bad in ("/home/", "/mnt/", "/tmp/", str(pathlib.Path.home())):
    assert bad not in transcript, f"private path in transcript: {bad}"
(HERE / "make-install.out").write_text(transcript)
print(transcript, end="")
