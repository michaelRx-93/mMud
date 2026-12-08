"""Profile storage for mMud.

A profile is a saved connection definition: transport, host, port, MUD
character credentials, optional SSH tunnel credentials, auto-login
settings (including the captured login prompts) and the output background
color.  Stored as JSON in a per-user config directory so nothing ends up
next to the code.
"""

from __future__ import annotations

import dataclasses
import json
import os
import sys
from dataclasses import dataclass, field


@dataclass
class Profile:
    """One saved connection definition."""

    id: str = ""
    title: str = ""
    character: str = ""  # MUD login name (validated inside the tunnel)
    password: str = ""  # MUD login password
    transport: str = "telnet"
    host: str = ""
    port: int = 23
    ssh_username: str = ""  # optional: SSH tunnel may need no credentials
    ssh_password: str = ""
    ssh_key_file: str = ""
    comments: str = ""
    auto_login: bool = False
    login_prompts: list = field(default_factory=list)
    background: str = "#000000"


def config_dir() -> str:
    """Per-user config directory (%APPDATA% on Windows, ~/.config else)."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    path = os.path.join(base, "mMud")
    os.makedirs(path, exist_ok=True)
    return path


def profiles_path() -> str:
    return os.path.join(config_dir(), "profiles.json")


def load_profiles() -> list[Profile]:
    """Read stored profiles; a missing or corrupt file yields ``[]``."""
    try:
        with open(profiles_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    known = {f.name for f in dataclasses.fields(Profile)}
    profiles: list[Profile] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict):
            profiles.append(
                Profile(**{k: v for k, v in item.items() if k in known})
            )
    return profiles


def save_profiles(profiles: list[Profile]) -> None:
    """Write *profiles* as JSON (best effort; never raises)."""
    try:
        with open(profiles_path(), "w", encoding="utf-8") as handle:
            json.dump(
                [dataclasses.asdict(p) for p in profiles], handle, indent=2
            )
    except OSError:
        pass


# -- hotkeys & keyword quick responses ---------------------------------------

#: Default hotkey names (1-9, 0); users may rename them.
DEFAULT_HOTKEY_NAMES = [str(i) for i in range(1, 10)] + ["0"]


def default_hotkeys() -> list[dict[str, str]]:
    return [{"name": name, "command": ""} for name in DEFAULT_HOTKEY_NAMES]


def hotkeys_path() -> str:
    return os.path.join(config_dir(), "hotkeys.json")


def load_hotkeys() -> list[dict[str, str]]:
    """Read hotkey entries [{name, command}, ...].

    The old ``{label: command}`` dict format is migrated transparently.
    """
    try:
        with open(hotkeys_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return default_hotkeys()
    if isinstance(raw, dict):
        return [
            {"name": str(k), "command": str(v)} for k, v in raw.items()
        ]
    if isinstance(raw, list):
        entries = [
            {"name": str(item.get("name", "")),
             "command": str(item.get("command", ""))}
            for item in raw
            if isinstance(item, dict)
        ]
        if entries:
            return entries
    return default_hotkeys()


def save_hotkeys(entries: list[dict[str, str]]) -> None:
    try:
        with open(hotkeys_path(), "w", encoding="utf-8") as handle:
            json.dump(entries, handle, indent=2)
    except OSError:
        pass


def keywords_path() -> str:
    return os.path.join(config_dir(), "keywords.json")


def load_keywords() -> list[list[str]]:
    """Read [keyword, response] pairs (missing file = [])."""
    try:
        with open(keywords_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    pairs = []
    for item in raw:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            pairs.append([str(item[0]), str(item[1])])
    return pairs


def save_keywords(pairs: list[list[str]]) -> None:
    try:
        with open(keywords_path(), "w", encoding="utf-8") as handle:
            json.dump(pairs, handle, indent=2)
    except OSError:
        pass