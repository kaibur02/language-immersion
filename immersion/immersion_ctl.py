"""Immersion mode: switch the session (new apps) to Serbian Latin and back, exactly.

on:  snapshot -> environment.d file -> systemd/dbus activation env -> ~/.config/locale.conf
off: restore every value from the snapshot, delete our files.
Never touches /etc and never kills apps; running apps keep their language until restarted.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time

from .config import HOME, STATE_DIR

STATE_FILE = os.path.join(STATE_DIR, "immersion.json")
ENV_FILE = os.path.join(HOME, ".config", "environment.d", "90-language-immersion.conf")
LOCALE_CONF = os.path.join(HOME, ".config", "locale.conf")
LOCALE_BACKUP = os.path.join(STATE_DIR, "locale.conf.orig")
VARS = ("LANG", "LANGUAGE")


def state() -> dict:
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"state": "off"}


def _save(st):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_FILE)


def _run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10)


def session_env() -> dict:
    out = _run("systemctl", "--user", "show-environment").stdout
    env = {}
    for line in out.splitlines():
        k, _, v = line.partition("=")
        env[k] = v
    return env


def locale_available(lang: str) -> bool:
    want = lang.lower().replace("utf-8", "utf8")
    have = _run("locale", "-a").stdout.lower().split()
    return want in have


def locale_gen_commands(lang: str) -> str:
    entry = "sr_RS@latin UTF-8" if "@latin" in lang else "sr_RS UTF-8"
    return (f"sudo sed -i -E 's/^#\\s*({entry})/\\1/' /etc/locale.gen\n"
            "sudo locale-gen")


def _set_env(values: dict, unset: list[str]):
    # D-Bus activation env first (it cannot unset, only set empty) ...
    args = [f"{k}={v}" for k, v in values.items()] + [f"{k}=" for k in unset]
    if args:
        _run("dbus-update-activation-environment", *args)
    # ... then systemd, which can truly unset (uwsm/omarchy launches read this one)
    if values:
        _run("systemctl", "--user", "set-environment", *[f"{k}={v}" for k, v in values.items()])
    if unset:
        _run("systemctl", "--user", "unset-environment", *unset)


def stale_apps(lang: str) -> list[str]:
    """Hyprland clients whose process still runs with another LANG."""
    from . import hypr
    names = []
    try:
        for c in hypr.jreq("clients"):
            pid = c.get("pid")
            try:
                with open(f"/proc/{pid}/environ", "rb") as f:
                    env = dict(x.split(b"=", 1) for x in f.read().split(b"\0") if b"=" in x)
            except OSError:
                continue
            if env.get(b"LANG", b"").decode() != lang:
                n = c.get("class") or c.get("title") or str(pid)
                if n not in names:
                    names.append(n)
    except Exception:
        pass
    return names


def _hypr_env(values: dict, unset: list[str]):
    """Hyprland's own environment (what bindings and the Omarchy launcher pass on),
    the same way omarchy-language does it. Unset vars become empty (gettext ignores
    an empty LANGUAGE); _set_env runs afterwards and truly unsets them in systemd."""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and not os.path.isdir(
            os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "hypr")):
        return
    for k, v in list(values.items()) + [(k, "") for k in unset]:
        _run("hyprctl", "eval", f'hl.env("{k}", "{v}", true)')


def _restart_session_services():
    """The Omarchy shell (bar, launcher, polkit agent) and the file-picker portals were
    started at login; restart them so they and what they launch use the new language."""
    if shutil.which("omarchy-restart-shell"):
        subprocess.Popen(["omarchy-restart-shell"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    _run("systemctl", "--user", "try-restart", "xdg-desktop-portal-gtk.service", "xdg-desktop-portal.service")


FF_MARK = "// language-immersion:website-languages"


def firefox_profiles() -> list[str]:
    out = []
    for base in (os.path.join(HOME, ".mozilla", "firefox"), os.path.join(HOME, ".config", "mozilla", "firefox")):
        ini = os.path.join(base, "profiles.ini")
        if not os.path.exists(ini):
            continue
        for line in open(ini, encoding="utf-8", errors="ignore"):
            if line.startswith("Path="):
                p = line[5:].strip()
                p = p if os.path.isabs(p) else os.path.join(base, p)
                if os.path.isdir(p) and p not in out:
                    out.append(p)
    return out


def _firefox_pref_value(prof: str):
    try:
        for line in open(os.path.join(prof, "prefs.js"), encoding="utf-8", errors="ignore"):
            if '"intl.accept_languages"' in line:
                return line.split(",", 1)[1].rsplit(")", 1)[0].strip().strip('"')
    except OSError:
        pass
    return None


def _firefox_website_languages(value_for):
    """Firefox's website-language list (intl.accept_languages) drives navigator.languages,
    which many sites use instead of the HTTP header. Written as one marked user.js line,
    read when Firefox starts."""
    changed = []
    for prof in firefox_profiles():
        uj = os.path.join(prof, "user.js")
        lines = open(uj, encoding="utf-8").read().splitlines(True) if os.path.exists(uj) else []
        lines = [l for l in lines if FF_MARK not in l]
        value = value_for(prof)
        if value is not None:
            lines.append(f'user_pref("intl.accept_languages", "{value}"); {FF_MARK}\n')
        with open(uj, "w", encoding="utf-8") as f:
            f.writelines(lines)
        changed.append(prof)
    return changed


SINGLE_INSTANCE = {"org.gnome.Nautilus": "Files (quit it fully: nautilus -q)"}


def _advice(apps):
    names = [SINGLE_INSTANCE.get(a, a) for a in apps if a not in ("language-immersion",)]
    parts = []
    if names:
        parts.append("Restart to switch: " + ", ".join(names[:8]) + ".")
    parts.append("Firefox picks up the website language on its next start.")
    return " ".join(parts)


def _notify(title, body):
    try:
        _run("notify-send", "-a", "Language immersion", title, body)
    except Exception:
        pass


def turn_on(cfg) -> dict:
    icfg = cfg["immersion"]
    lang = icfg["lang"]
    language = icfg["language"]
    if icfg.get("allow_cyrillic_fallback") and not language.endswith(":sr"):
        language += ":sr"
    st = state()
    if st.get("state") == "on":
        return {"ok": True, "output": "immersion already on"}
    if not locale_available(lang):
        return {"ok": False, "output": f"The {lang} locale is not generated yet. Run once in a terminal:\n"
                                       + locale_gen_commands(lang)}
    env = session_env()
    snapshot = {
        "env": {k: env.get(k) for k in VARS},
        "locale_conf": os.path.exists(LOCALE_CONF),
        "firefox_accept_languages": {p: _firefox_pref_value(p) for p in firefox_profiles()},
        "taken": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    st = {"state": "switching", "direction": "on", "snapshot": snapshot, "journal": []}
    _save(st)
    os.makedirs(os.path.dirname(ENV_FILE), exist_ok=True)
    with open(ENV_FILE, "w") as f:
        f.write("# Managed by language-immersion (`immersion off` removes this file).\n"
                f"LANG={lang}\nLANGUAGE={language}\n")
    st["journal"].append("env_file")
    _save(st)
    _hypr_env({"LANG": lang, "LANGUAGE": language}, [])
    _set_env({"LANG": lang, "LANGUAGE": language}, [])
    st["journal"].append("session_env")
    web = cfg.get("browser", {}).get("firefox_languages", "sr-Latn-RS, sr-Latn, en")
    _firefox_website_languages(lambda prof: web)
    st["journal"].append("firefox_languages")
    _save(st)
    if os.path.exists(LOCALE_CONF) and not os.path.exists(LOCALE_BACKUP):
        shutil.copy2(LOCALE_CONF, LOCALE_BACKUP)
    with open(LOCALE_CONF, "w") as f:
        f.write(f"LANG={lang}\nLANGUAGE={language}\n")
    st["journal"].append("locale_conf")
    st["state"] = "on"
    _save(st)
    _restart_session_services()
    apps = stale_apps(lang)
    msg = "New apps open in Serbian (Latin). " + _advice(apps)
    _notify("Immersion on", msg)
    return {"ok": True, "output": msg, "data": {"stale_apps": apps}}


def turn_off(cfg=None) -> dict:
    st = state()
    if st.get("state") == "off":
        return {"ok": True, "output": "immersion already off"}
    snap = st.get("snapshot") or {}
    st["state"], st["direction"] = "switching", "off"
    _save(st)
    env = snap.get("env") or {}
    restore = {k: v for k, v in env.items() if v is not None}
    unset = [k for k, v in env.items() if v is None]
    _hypr_env(restore, unset)
    _set_env(restore, unset)
    saved = snap.get("firefox_accept_languages") or {}
    # restore the user's own list, or English (what an en-US Firefox uses by default)
    _firefox_website_languages(lambda prof: saved.get(prof) or "en-US, en")
    try:
        os.remove(ENV_FILE)
    except FileNotFoundError:
        pass
    if os.path.exists(LOCALE_BACKUP):
        shutil.move(LOCALE_BACKUP, LOCALE_CONF)
    elif not snap.get("locale_conf", False):
        try:
            os.remove(LOCALE_CONF)
        except FileNotFoundError:
            pass
    _save({"state": "off"})
    _restart_session_services()
    lang = restore.get("LANG", "")
    apps = stale_apps(lang) if lang else []
    msg = "New apps open in your normal language. " + _advice(apps)
    _notify("Immersion off", msg)
    return {"ok": True, "output": msg}


def recover(cfg) -> dict:
    st = state()
    if st.get("state") != "switching":
        return {"ok": True, "output": f"nothing to recover (state: {st.get('state')})"}
    # roll back to the snapshot: the safe direction
    st["state"] = "on"
    _save(st)
    return turn_off(cfg)
