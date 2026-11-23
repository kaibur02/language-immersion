#!/usr/bin/env python3
"""Run the read-only lookup commands shown in the install demo and save their real output.

Each command is run exactly as displayed, inside a pseudo-terminal (util-linux `script`)
so jq colours its output the way it does in a real terminal. The result goes to
captured.json, which extension/tests/demo-install.mjs injects into terminal.html verbatim.

Usage: python3 docs/demo-src/capture.py
"""
import json
import pathlib
import subprocess

HERE = pathlib.Path(__file__).resolve().parent

# (scene, command) -- the command string is what the animation types on screen.
COMMANDS = [
    ("lookup", """immersion lookup "Juče sam pisao pismo prijatelju." pisao | jq '{english, lemma, upos, construction: .debug.construction}'"""),
    ("words", """immersion lookup "Vidim kuće." kuće | jq -r '"kuće → \\(.english)"'"""),
    ("words", """immersion lookup "Ovo je najlepši grad." najlepši | jq -r '"najlepši → \\(.english)"'"""),
    ("words", """immersion lookup "Idem prekosutra." prekosutra | jq -r '"prekosutra → \\(.english)"'"""),
    ("words", """immersion lookup "Pisaću ti sutra." Pisaću | jq -r '"Pisaću → \\(.english)"'"""),
]


def run(cmd: str) -> str:
    # `script` gives the command a tty (so jq colours like it would interactively).
    r = subprocess.run(["script", "-qefc", cmd, "/dev/null"], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin:" + str(pathlib.Path.home() / ".local/bin"),
                            "HOME": str(pathlib.Path.home()), "TERM": "xterm-256color",
                            "LANG": "en_US.UTF-8"})
    if r.returncode != 0:
        raise SystemExit(f"command failed ({r.returncode}): {cmd}\n{r.stderr}")
    return r.stdout.replace("\r\n", "\n")


out = [{"scene": scene, "cmd": cmd, "out": run(cmd)} for scene, cmd in COMMANDS]
for item in out:
    for bad in ("/home/", str(pathlib.Path.home())):
        assert bad not in item["out"], f"private path in output of {item['cmd']}"
(HERE / "captured.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
for item in out:
    print("$", item["cmd"])
    print(item["out"], end="")
