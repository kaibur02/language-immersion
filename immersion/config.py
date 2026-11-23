"""Configuration: ~/.config/language-immersion/config.toml (missing keys -> defaults)."""
from __future__ import annotations

import copy
import os
import tomllib

HOME = os.path.expanduser("~")
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config")), "language-immersion")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.toml")
STATE_DIR = os.path.join(os.environ.get("XDG_STATE_HOME", os.path.join(HOME, ".local", "state")), "language-immersion")
SHARE_DIR = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.join(HOME, ".local", "share")), "language-immersion")
RUNTIME_DIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"), "language-immersion")
SOCKET_PATH = os.path.join(RUNTIME_DIR, "daemon.sock")

DEFAULTS = {
    "input": {
        "hold_key": "ALT_L",          # Hyprland keysym
        "hold_key_dom": "AltLeft",    # KeyboardEvent.code for in-page detection
        "in_page_key": True,
        "max_hold_s": 60,
        "pointer_poll_hz": 120,
    },
    "display": {
        "fade_in_ms": 160,
        "fade_out_ms": 120,
        "reduce_motion": False,
        "wide_single_word": "above",  # "above" | "overflow"
        "min_x_scale": 0.80,
        "above_line_underline": True,
        "show_low_confidence": True,
        "skip_code_elements": True,
    },
    "grammar": {"enabled": True, "min_confidence": 0.85},
    "providers": {
        "atspi": True,
        "ocr": False,
        "ocr_languages": "srp_latn",
        "browser_classes": ["firefox", "chromium", "Chromium", "google-chrome", "brave-browser",
                            "zen", "librewolf", "^chrome-.*"],
        "terminal_classes": ["foot", "Alacritty", "kitty", "com.mitchellh.ghostty"],
        "atspi_timeout_ms": 60,
        "ocr_timeout_ms": 400,
    },
    "immersion": {
        "lang": "sr_RS.UTF-8@latin",
        "language": "sr_RS@latin:sr@latin",   # sr_RS@latin first: see packaging/system
        "allow_cyrillic_fallback": False,
    },
    "browser": {
        # no bare "sr": it invites Cyrillic pages; English is the fallback instead
        "accept_language": "sr-Latn-RS,sr-Latn;q=0.9,en;q=0.5",
        "firefox_languages": "sr-Latn-RS, sr-Latn, en",
    },
    "debug": {"log_text": False},
}

TEMPLATE = """# Language immersion — Serbian -> English hold-to-translate.
# Missing keys use built-in defaults. Apply changes with:  immersion reload
# (after changing hold_key also run:  immersion install-binds)

[input]
hold_key     = "ALT_L"    # Hyprland keysym held to translate (ALT_L = Left Alt)
hold_key_dom = "AltLeft"  # same key as a browser KeyboardEvent.code
in_page_key  = true       # browsers also detect the key themselves (fastest path)
max_hold_s   = 60

[display]
fade_in_ms       = 160
fade_out_ms      = 120
reduce_motion    = false
wide_single_word = "above"  # "above" | "overflow" when one English word is too wide

[grammar]
enabled        = true
min_confidence = 0.85

[providers]
atspi = true    # desktop apps that expose text through accessibility (GTK, Qt)
ocr   = false   # experimental: terminals etc. (needs tesseract srp_latn data)

[immersion]
lang     = "sr_RS.UTF-8@latin"
language = "sr_RS@latin:sr@latin"

[debug]
log_text = false   # never log hovered words unless true
"""


def _merge(base, over, path="", warnings=None):
    for k, v in over.items():
        if k not in base:
            if warnings is not None:
                warnings.append(f"unknown config key {path}{k}")
            continue
        if isinstance(base[k], dict) and isinstance(v, dict):
            _merge(base[k], v, f"{path}{k}.", warnings)
        else:
            base[k] = v
    return base


def load(path: str = CONFIG_PATH):
    cfg = copy.deepcopy(DEFAULTS)
    warnings = []
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = tomllib.load(f)
        _merge(cfg, data, "", warnings)
    return cfg, warnings


def client_subset(cfg) -> dict:
    """What clients (extension, overlay) need to know."""
    return {
        "input": {k: cfg["input"][k] for k in ("hold_key_dom", "in_page_key", "max_hold_s")},
        "display": cfg["display"],
        "browser": cfg["browser"],
    }
