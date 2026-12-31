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
import uuid
from dataclasses import dataclass, field


@dataclass
class Profile:
    """One saved connection definition."""

    uid: str = ""  # internal unique key (random, never shown to the user)
    title: str = ""  # user-facing profile name
    character: str = ""  # MUD login name (validated inside the tunnel)
    password: str = ""  # MUD login password
    transport: str = "telnet"
    host: str = ""
    port: int = 23
    ssh_username: str = ""  # optional: SSH tunnel may need no credentials
    ssh_password: str = ""
    ssh_key_file: str = ""
    # v0.4.0: explicit "authenticate the SSH tunnel" switch (the dialog's
    # checkbox).  Off = connect without SSH credentials (auth_none tunnel).
    # Legacy profiles migrate: credentials present -> on (see load_profiles).
    ssh_auth: bool = False
    comments: str = ""
    auto_login: bool = False
    # zMUD-style: retry every 15 s after an unexpected drop (the
    # profile-dialog checkbox is the opt-out).
    auto_reconnect: bool = True
    # v0.4.0: the hotkey keypad belongs to the profile - each character
    # carries its own nine {name, command} entries (empty = the defaults).
    hotkeys: list = field(default_factory=list)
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


def write_private_json(path: str, data) -> None:
    """Write *data* as JSON to *path*, owner-only (0600) where supported.

    Config files can hold credentials (profiles), so every writer goes
    through here.  ``os.chmod`` is best-effort: it is a near-no-op on
    Windows and may raise on network shares - the write still happens.
    """
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def profiles_path() -> str:
    return os.path.join(config_dir(), "profiles.json")


def new_uid() -> str:
    """A fresh internal profile key: random, unique, never shown."""
    return uuid.uuid4().hex


def load_profiles() -> list[Profile]:
    """Read stored profiles; a missing or corrupt file yields ``[]``.

    Every profile gets a unique internal ``uid`` - the key profiles are
    matched by - so two profiles can never overwrite each other again.
    Older files are migrated transparently: the removed user-facing
    ``id`` label becomes the title when no title was set, and a ``uid``
    is generated for profiles that predate the field.
    """
    try:
        with open(profiles_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    known = {f.name for f in dataclasses.fields(Profile)}
    profiles: list[Profile] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        data = {k: v for k, v in item.items() if k in known}
        # Migrate the old "id" label into the title when none was set.
        if not str(data.get("title", "")).strip():
            legacy = str(item.get("id", "")).strip()
            if legacy:
                data["title"] = legacy
        # Migrate the SSH-credential switch: profiles saved before v0.4.0
        # have no ssh_auth key, so derive it - saved credentials mean the
        # tunnel authenticates (keeping those profiles working unchanged).
        if "ssh_auth" not in data:
            data["ssh_auth"] = bool(
                data.get("ssh_username")
                or data.get("ssh_password")
                or data.get("ssh_key_file")
            )
        profiles.append(Profile(**data))
    _ensure_uids(profiles)
    return profiles


def _ensure_uids(profiles: list[Profile]) -> None:
    """Give every profile a unique, non-empty internal uid (in place)."""
    seen: set[str] = set()
    for profile in profiles:
        uid = profile.uid.strip()
        if not uid or uid in seen:
            uid = new_uid()
            while uid in seen:  # uuid4 is unique; belt-and-braces anyway
                uid = new_uid()
        profile.uid = uid
        seen.add(uid)


def save_profiles(profiles: list[Profile]) -> None:
    """Write *profiles* as JSON (best effort; never raises)."""
    try:
        write_private_json(
            profiles_path(), [dataclasses.asdict(p) for p in profiles]
        )
    except OSError:
        pass


# -- hotkey & keyword quick responses -----------------------------------------

#: Default hotkey names (1-9): the v0.4.0 phone-keypad grid.  Each
#: profile carries its own nine entries; the old global hotkeys.json is
#: retired (load_hotkeys/save_hotkeys are gone).
DEFAULT_HOTKEY_NAMES = [str(i) for i in range(1, 10)]

#: How many hotkey keys the keypad shows (the phone-keypad grid size).
HOTKEY_COUNT = 9


def default_hotkeys() -> list[dict[str, str]]:
    return [{"name": name, "command": ""} for name in DEFAULT_HOTKEY_NAMES]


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
        write_private_json(keywords_path(), pairs)
    except OSError:
        pass