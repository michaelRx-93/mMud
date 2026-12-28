"""User preferences for mMud's GUI (settings.json).

One small JSON document shared by every feature that has to remember a
choice - the GUI language (:mod:`i18n`) and the right-click-paste toggle
today.  The file is written owner-only (0600) like the other config
files, because the same directory holds connection profiles with
credentials.  Unknown keys in the file are preserved on write.
"""

from __future__ import annotations

import json
import os
from typing import Any, Optional

from profiles import config_dir, write_private_json

#: Known preferences and their defaults; other keys are kept as-is.
DEFAULTS: dict[str, Any] = {
    "language": "en",
    "right_click_paste": False,
    "speedwalk_ms": 250,
    "session_log": False,  # log every session to <config>/logs/ on connect
    "log_timestamps": True,  # prefix each logged line with its local time
    "log_raw": False,  # False: log ANSI-stripped text (matches the screen)
    "background_image": "",  # v0.3.0: wallpaper behind the session pane
    "background_fit": "fill",  # fill (cover+crop) / fit / stretch
    "terminal_transparency": 95,  # 0-95%, clamped to a readable range
}

_cache: Optional[dict[str, Any]] = None


def settings_path() -> str:
    return os.path.join(config_dir(), "settings.json")


def _data() -> dict[str, Any]:
    """The merged preference map, read from disk once per process."""
    global _cache
    if _cache is None:
        raw: Any = {}
        try:
            with open(settings_path(), encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError):
            raw = {}
        merged = dict(DEFAULTS)
        if isinstance(raw, dict):
            merged.update(raw)
        _cache = merged
    return _cache


def get_setting(key: str) -> Any:
    """Current value of *key* (its default when never set)."""
    return _data().get(key, DEFAULTS.get(key))


def set_setting(key: str, value: Any) -> None:
    """Store *value* under *key* and persist the whole map.

    ``_data()`` returns the cache object itself, so the mutation above
    is immediately visible to later :func:`get_setting` calls.
    """
    data = _data()
    data[key] = value
    write_private_json(settings_path(), data)