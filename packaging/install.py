#!/usr/bin/env python3
"""User-level installer for language immersion (no root needed).

Installs into ~/.local, registers native-messaging hosts for Firefox and Chromium-family
browsers, enables two systemd user services, writes the Hyprland hold-key module and
loads the extension into Chromium. Re-running it updates an existing install.

  python3 packaging/install.py            install / update
  python3 packaging/install.py --uninstall
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.expanduser("~")
SHARE = os.path.join(HOME, ".local", "share", "language-immersion")
BIN = os.path.join(HOME, ".local", "bin")
UNITS = os.path.join(HOME, ".config", "systemd", "user")
CONF_DIR = os.path.join(HOME, ".config", "language-immersion")
HOST_NAME = "com.language_immersion.host"
GECKO_ID = "language-immersion-sr@omarchy.local"
# Firefox 147+ may keep its data under ~/.config/mozilla (XDG); register in both places.
FF_HOST_DIRS = [os.path.join(HOME, ".mozilla", "native-messaging-hosts"),
                os.path.join(HOME, ".config", "mozilla", "native-messaging-hosts")]
CHROMIUM_CONFIGS = ["chromium", "google-chrome", "google-chrome-beta", "google-chrome-unstable",
                    "BraveSoftware/Brave-Browser", "BraveSoftware/Brave-Browser-Beta", "vivaldi",
                    "microsoft-edge", "thorium", "helium"]
CHROMIUM_FLAGS = os.path.join(HOME, ".config", "chromium-flags.conf")
UNIT_NAMES = ("immersion.service", "immersion-overlay.service")


def say(msg):
    print(f"  • {msg}")


def run(*cmd, check=False):
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def chromium_id():
    with open(os.path.join(ROOT, "extension", "keys", "chromium.id")) as f:
        return f.read().strip()


def firefox_profiles():
    out = []
    for base in (os.path.join(HOME, ".mozilla", "firefox"), os.path.join(HOME, ".config", "mozilla", "firefox")):
        ini = os.path.join(base, "profiles.ini")
        if not os.path.exists(ini):
            continue
        for m in re.finditer(r"^Path=(.+)$", open(ini).read(), re.M):
            p = m.group(1).strip()
            p = p if os.path.isabs(p) else os.path.join(base, p)
            if os.path.isdir(p) and p not in out:
                out.append(p)
    return out


# ---------------------------------------------------------------------------- install
def install():
    print("Installing language immersion")
    gen = os.path.join(ROOT, "data", "generated")
    for f in ("lexicon.sqlite", "tagger.pkl"):
        if not os.path.exists(os.path.join(gen, f)):
            sys.exit(f"missing data/generated/{f}: run `make data` first")
    if not os.path.exists(os.path.join(ROOT, "extension", "dist", "firefox", "manifest.json")):
        run("node", os.path.join(ROOT, "extension", "build.mjs"), check=True)

    # files
    os.makedirs(SHARE, exist_ok=True)
    for sub, src in (("lib/immersion", "immersion"), ("overlay", "overlay"),
                     ("extension/firefox", "extension/dist/firefox"),
                     ("extension/chromium", "extension/dist/chromium"),
                     ("tools", "tools"), ("system", "packaging/system")):
        dst = os.path.join(SHARE, sub)
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(os.path.join(ROOT, src), dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    data = os.path.join(SHARE, "data")
    os.makedirs(data, exist_ok=True)
    for f in ("lexicon.sqlite", "tagger.pkl", "report.json"):
        src = os.path.join(gen, f)
        if os.path.exists(src):
            tmp = os.path.join(data, f + ".tmp")
            shutil.copy2(src, tmp)
            os.replace(tmp, os.path.join(data, f))
    lic = os.path.join(ROOT, "data", "licenses")
    if os.path.isdir(lic):
        shutil.rmtree(os.path.join(data, "licenses"), ignore_errors=True)
        shutil.copytree(lic, os.path.join(data, "licenses"))
    for doc in ("README.md",):
        if os.path.exists(os.path.join(ROOT, doc)):
            shutil.copy2(os.path.join(ROOT, doc), os.path.join(SHARE, doc))
    say(f"files -> {SHARE}")

    # launcher
    os.makedirs(BIN, exist_ok=True)
    launcher = os.path.join(BIN, "immersion")
    with open(launcher, "w") as f:
        f.write("#!/usr/bin/python3 -I\n"
                "# language-immersion launcher (installed by packaging/install.py)\n"
                "import sys\n"
                f"sys.path.insert(0, {os.path.join(SHARE, 'lib')!r})\n"
                "from immersion.__main__ import main\n"
                "sys.exit(main() or 0)\n")
    os.chmod(launcher, 0o755)
    nm = os.path.join(BIN, "immersion-nm-host")
    if os.path.lexists(nm):
        os.remove(nm)
    os.symlink("immersion", nm)
    say(f"commands -> {launcher}, {nm}")

    # native messaging hosts
    base = {"name": HOST_NAME, "description": "Language immersion bridge", "path": nm, "type": "stdio"}
    for d in FF_HOST_DIRS:
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, HOST_NAME + ".json"), "w") as f:
            json.dump({**base, "allowed_extensions": [GECKO_ID]}, f, indent=2)
    cid = chromium_id()
    done = []
    for c in CHROMIUM_CONFIGS:
        cfgdir = os.path.join(HOME, ".config", c)
        if os.path.isdir(cfgdir):
            d = os.path.join(cfgdir, "NativeMessagingHosts")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, HOST_NAME + ".json"), "w") as f:
                json.dump({**base, "allowed_origins": [f"chrome-extension://{cid}/"]}, f, indent=2)
            done.append(c)
    say(f"native messaging host -> Firefox + {', '.join(done) or 'no Chromium browsers'}")

    # config
    os.makedirs(CONF_DIR, exist_ok=True)
    cfg = os.path.join(CONF_DIR, "config.toml")
    if not os.path.exists(cfg) or os.path.getsize(cfg) == 0:
        sys.path.insert(0, ROOT)
        from immersion.config import TEMPLATE
        with open(cfg, "w") as f:
            f.write(TEMPLATE)
        say(f"config -> {cfg}")
    else:  # migrate an untouched old default: sr@latin first leaks Cyrillic (see packaging/system)
        txt = open(cfg).read()
        new_txt = txt.replace('language = "sr@latin:sr_RS@latin"', 'language = "sr_RS@latin:sr@latin"')
        if new_txt != txt:
            with open(cfg, "w") as f:
                f.write(new_txt)
            say("config: immersion language order updated (Latin catalogs first)")

    # Chromium: load the unpacked extension via the flags file Omarchy already uses
    ext = os.path.join(SHARE, "extension", "chromium")
    if os.path.exists(CHROMIUM_FLAGS):
        src = open(CHROMIUM_FLAGS).read()
        lines = src.splitlines()
        found = False
        for i, line in enumerate(lines):
            if line.startswith("--load-extension="):
                found = True
                paths = [p for p in line[len("--load-extension="):].split(",") if p]
                if ext not in paths:
                    paths.append(ext)
                lines[i] = "--load-extension=" + ",".join(paths)
        if not found:
            lines.append("--load-extension=" + ext)
        new = "\n".join(lines) + "\n"
        if new != src:
            shutil.copy2(CHROMIUM_FLAGS, CHROMIUM_FLAGS + f".bak.language-immersion-{int(time.time())}")
            with open(CHROMIUM_FLAGS, "w") as f:
                f.write(new)
        say("Chromium: extension added to --load-extension (restart Chromium / web apps)")

    # Firefox: a bare Alt tap must not open the menu bar
    for prof in firefox_profiles():
        uj = os.path.join(prof, "user.js")
        line = 'user_pref("ui.key.menuAccessKeyFocuses", false); // language-immersion: hold Left Alt without opening the menu bar\n'
        cur = open(uj).read() if os.path.exists(uj) else ""
        if "language-immersion" not in cur:
            with open(uj, "a") as f:
                f.write(("\n" if cur and not cur.endswith("\n") else "") + line)
    say("Firefox: Alt no longer opens the menu bar (after a Firefox restart)")

    # systemd
    os.makedirs(UNITS, exist_ok=True)
    for u in UNIT_NAMES:
        shutil.copy2(os.path.join(ROOT, "packaging", "systemd", u), os.path.join(UNITS, u))
    run("systemctl", "--user", "daemon-reload")
    run("systemctl", "--user", "enable", *UNIT_NAMES)
    run("systemctl", "--user", "restart", *UNIT_NAMES)
    say("services enabled: " + ", ".join(UNIT_NAMES))

    # Hyprland
    r = run(launcher, "install-binds")
    say(r.stdout.strip().splitlines()[0] if r.stdout.strip() else "install-binds ran")
    if r.returncode:
        print(r.stdout, r.stderr)
    print("\nDone. Hold Left Alt over a Serbian word. Check with:  immersion doctor")


# ---------------------------------------------------------------------------- uninstall
def uninstall():
    print("Removing language immersion")
    if shutil.which("immersion") or os.path.exists(os.path.join(BIN, "immersion")):
        run(os.path.join(BIN, "immersion"), "off")
    run("systemctl", "--user", "disable", "--now", *UNIT_NAMES)
    for u in UNIT_NAMES:
        try:
            os.remove(os.path.join(UNITS, u))
        except FileNotFoundError:
            pass
    run("systemctl", "--user", "daemon-reload")
    sys.path.insert(0, ROOT)
    from immersion import hyprbinds
    hyprbinds.uninstall()
    for d in FF_HOST_DIRS + [os.path.join(HOME, ".config", c, "NativeMessagingHosts") for c in CHROMIUM_CONFIGS]:
        try:
            os.remove(os.path.join(d, HOST_NAME + ".json"))
        except FileNotFoundError:
            pass
    ext = os.path.join(SHARE, "extension", "chromium")
    if os.path.exists(CHROMIUM_FLAGS):
        lines = open(CHROMIUM_FLAGS).read().splitlines()
        out = []
        for line in lines:
            if line.startswith("--load-extension="):
                paths = [p for p in line[len("--load-extension="):].split(",") if p and p != ext]
                if not paths:
                    continue
                line = "--load-extension=" + ",".join(paths)
            out.append(line)
        with open(CHROMIUM_FLAGS, "w") as f:
            f.write("\n".join(out) + "\n")
    for prof in firefox_profiles():
        uj = os.path.join(prof, "user.js")
        if os.path.exists(uj):
            kept = [l for l in open(uj).read().splitlines(True) if "language-immersion" not in l]
            with open(uj, "w") as f:
                f.writelines(kept)
    for p in (os.path.join(BIN, "immersion"), os.path.join(BIN, "immersion-nm-host")):
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    shutil.rmtree(SHARE, ignore_errors=True)
    print("Removed. Your config (~/.config/language-immersion) and state were kept; delete them if you like.")
    print("Firefox: remove the add-on in about:addons.")


if __name__ == "__main__":
    if "--uninstall" in sys.argv:
        uninstall()
    else:
        install()
