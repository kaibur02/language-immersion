"""`immersion doctor`: check every moving part and say how to fix what is missing."""
from __future__ import annotations

import json
import os
import shutil
import subprocess

from . import config as cfgmod

OK, WARN, BAD = "\033[32m✓\033[0m", "\033[33m!\033[0m", "\033[31m✗\033[0m"
GECKO_ID = "language-immersion-sr@omarchy.local"


def _status():
    try:
        from .__main__ import send
        r = send({"t": "cmd", "name": "status"}, timeout=3)
        return r.get("data") if r else None
    except SystemExit:
        return None


def run():
    cfg, warns = cfgmod.load()
    problems = 0

    def line(mark, text, fix=None):
        nonlocal problems
        if mark is BAD:
            problems += 1
        print(f" {mark} {text}")
        if fix and mark is not OK:
            for f in fix.splitlines():
                print(f"     {f}")

    print("Language immersion — doctor")
    for w in warns:
        line(WARN, w)
    st = _status()
    if st:
        line(OK, f"daemon running (v{st['version']}, lexicon {st['lexicon']})")
        clients = st.get("clients", {})
        line(OK if clients.get("overlay") else BAD, "desktop overlay connected",
             "systemctl --user restart immersion-overlay")
        line(OK if clients.get("browser") else WARN,
             f"browser extension connected ({clients.get('browser', 0)} browser(s))",
             "Install/enable the extension (see README), then restart the browser.")
        line(OK if st.get("atspi") else WARN, "AT-SPI desktop text provider")
    else:
        line(BAD, "daemon not running", "systemctl --user enable --now immersion immersion-overlay")
    for tool in ("quickshell", "grim", "hyprctl"):
        line(OK if shutil.which(tool) else BAD, f"{tool} available", f"omarchy pkg add {tool}")
    # hold key
    try:
        binds = json.loads(subprocess.run(["hyprctl", "binds", "-j"], capture_output=True, text=True, timeout=3).stdout)
        bound = [b for b in binds if (b.get("description") or "").startswith("Immersion:")]
    except Exception:
        bound = []
    key = cfg["input"]["hold_key"]
    line(OK if len(bound) >= 2 else BAD, f"hold key bound in Hyprland ({key or 'none'})", "immersion install-binds")
    # locale
    from .immersion_ctl import locale_available, locale_gen_commands
    lang = cfg["immersion"]["lang"]
    line(OK if locale_available(lang) else WARN, f"locale {lang} generated (needed for `immersion on`)",
         "Run once in a terminal:\n" + locale_gen_commands(lang))
    # Latin catalogs for programs that only ship Cyrillic Serbian (system-level, opt-in)
    latin = os.path.exists("/usr/local/lib/language-immersion/latinize_mo.py")
    line(OK if latin else WARN, "Latin catalogs for Cyrillic-only programs (coreutils, bash, sudo, ...)",
         "Without them terminal messages mix Cyrillic into Serbian. Install once:\n"
         f"sudo {cfgmod.SHARE_DIR}/system/install-latin-catalogs.sh")
    # native messaging
    nm_paths = [os.path.expanduser(p + "/com.language_immersion.host.json") for p in
                ("~/.mozilla/native-messaging-hosts", "~/.config/mozilla/native-messaging-hosts")]
    line(OK if any(os.path.exists(p) for p in nm_paths) else BAD, "Firefox native-messaging host registered", "python3 packaging/install.py")
    # firefox add-on installed?
    found = False
    for base in (os.path.expanduser("~/.mozilla/firefox"), os.path.expanduser("~/.config/mozilla/firefox")):
        if os.path.isdir(base):
            for prof in os.listdir(base):
                ej = os.path.join(base, prof, "extensions.json")
                if os.path.exists(ej) and GECKO_ID in open(ej, encoding="utf-8", errors="ignore").read():
                    found = True
    line(OK if found else WARN, "Firefox add-on installed",
         "Sign + install it (README: 'Firefox'), or load it temporarily from about:debugging.")
    data = os.path.join(cfgmod.SHARE_DIR, "data", "lexicon.sqlite")
    line(OK if os.path.exists(data) else WARN, "installed lexicon data", "python3 packaging/install.py")
    print("\nAll good." if problems == 0 else f"\n{problems} problem(s) found.")
    return 0 if problems == 0 else 1
