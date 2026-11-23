"""`immersion` command line. Imports are lazy so `immersion hold down` stays fast."""
from __future__ import annotations

import json
import os
import socket
import sys


def _sock():
    rt = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return os.path.join(rt, "language-immersion", "daemon.sock")


def send(msg: dict, wait_reply=True, timeout=10.0):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(_sock())
    except OSError:
        print("immersion daemon is not running (systemctl --user start immersion)", file=sys.stderr)
        sys.exit(2)
    s.sendall((json.dumps({"v": 1, "t": "hello", "role": "ctl", "pid": os.getpid()}) + "\n").encode())
    s.sendall((json.dumps({"v": 1, **msg}) + "\n").encode())
    if not wait_reply:
        s.close()
        return None
    f = s.makefile("rb")
    while True:
        line = f.readline()
        if not line:
            return None
        m = json.loads(line)
        if m.get("t") in ("cmd_result", "error"):
            return m


def cmd(name, **args):
    r = send({"t": "cmd", "name": name, "args": args})
    if r is None:
        sys.exit(1)
    if r.get("output"):
        print(r["output"])
    return r


USAGE = """usage: immersion <command>

  daemon                    run the daemon (systemd runs this)
  status                    show daemon state
  on | off                  immersion mode: switch new apps to Serbian (Latin) / back
  recover                   finish or roll back an interrupted on/off
  lookup "<sentence>" WORD  show how a word resolves (lemma, tags, construction, English)
  hold down|up              send a hold event (the Hyprland bind normally does this)
  reload                    re-read ~/.config/language-immersion/config.toml
  install-binds             (re)write the Hyprland hold-key module from the config
  doctor                    check the installation
  debug overlay-state       list overlay items (tests)
"""


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    prog = os.path.basename(argv[0])
    if prog.startswith("immersion-nm-host") or (len(argv) > 1 and argv[1] == "nm-host"):
        from .nmhost import main as nm
        return nm()
    args = argv[1:]
    if not args or args[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    c = args[0]
    if c == "daemon":
        from .daemon import main as dmain
        return dmain()
    if c == "hold":
        send({"t": "hold", "state": "down" if args[1:2] == ["down"] else "up", "source": "ctl"}, wait_reply=False)
        return 0
    if c == "status":
        r = cmd("status")
        print(json.dumps(r.get("data"), indent=1, ensure_ascii=False))
        return 0
    if c in ("on", "off", "reload"):
        r = cmd(c)
        return 0 if r.get("ok") else 1
    if c == "recover":
        from . import config, immersion_ctl
        print(immersion_ctl.recover(config.load()[0])["output"])
        return 0
    if c == "lookup":
        if len(args) < 3:
            print('usage: immersion lookup "<sentence>" WORD|INDEX')
            return 1
        sent, w = args[1], args[2]
        if w.isdigit():
            from .text import tokenize
            toks = [t for t in tokenize(sent) if any(ch.isalpha() for ch in t[2])]
            s, e, _ = toks[int(w)]
        else:
            s = sent.index(w)
            e = s + len(w)
        try:
            r = send({"t": "cmd", "name": "lookup", "args": {"sentence": sent, "word_start": s, "word_end": e}})
            data = r.get("data")
        except SystemExit:
            from .lexicon import Lexicon
            from .daemon import Daemon
            lex = Lexicon(Daemon().data_dir())
            res = lex.resolve(sent, s, e, debug=True)
            data = res.__dict__ if res else None
        print(json.dumps(data, indent=1, ensure_ascii=False))
        return 0
    if c == "install-binds":
        from . import config, hyprbinds
        cfg = config.load()[0]
        err = hyprbinds.install(cfg["input"]["hold_key"])
        print(f"wrote {hyprbinds.MODULE} (hold key: {cfg['input']['hold_key'] or 'none'})")
        if err:
            print("hyprctl configerrors:\n" + err)
            return 1
        return 0
    if c == "doctor":
        from .doctor import run
        return run()
    if c == "debug" and args[1:2] == ["overlay-state"]:
        r = cmd("overlay_state")
        print(json.dumps(r.get("data"), indent=1, ensure_ascii=False))
        return 0
    print(USAGE)
    return 1


if __name__ == "__main__":
    sys.exit(main() or 0)
