"""
Settings access that cannot throw on a type mismatch.

Kodi's Addon.getSettingString / getSettingBool / getSettingInt dispatch on the
setting's declared type and raise `TypeError: Invalid setting type` when you
use the wrong one — a `number` setting read with getSettingString throws, and an
`enum` setting returns an integer index, not its label. Getting this wrong
crashes the add-on at import time before a single line of UI runs.

Every read goes through kodi_getting_* helpers below, which call the
type-appropriate getter and fall back to a default instead of raising.
"""

from __future__ import annotations

import xbmcaddon

ADDON = xbmcaddon.Addon()

DEFAULTS = {
    "server_url": "http://127.0.0.1:8700",
    "timeout": 20,
    "default_route": 0,
    "route_fallback": True,
    "inputstream_hls": 0,
    "prefer_local": True,
    "yt_plugin_id": "plugin.video.youtube",
    "play_count": 50,
    "short_stats": True,
}


def _raw(key: str):
    try:
        return ADDON.getSetting(key)
    except Exception:
        return None


def get_str(key: str, default=None):
    default = DEFAULTS.get(key, default)
    value = _raw(key)
    if value is None or value == "":
        return str(default) if default is not None else ""
    return str(value)


def get_int(key: str, default=None) -> int:
    default = DEFAULTS.get(key, default)
    try:
        return int(float(_raw(key)))
    except (TypeError, ValueError):
        return int(default or 0)


def get_bool(key: str, default=None) -> bool:
    default = DEFAULTS.get(key, default)
    value = _raw(key)
    if value is None or value == "":
        return bool(default)
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes", "on")


def get_enum(key: str, default=None) -> int:
    """Enum settings store an integer index into their values list."""
    return get_int(key, DEFAULTS.get(key, default if default is not None else 0))


def server_url() -> str:
    return get_str("server_url").rstrip("/")


def timeout() -> int:
    return max(1, get_int("timeout"))


def per_page() -> int:
    """0 or unset means 'everything' — mapped to a large limit by callers."""
    n = get_int("play_count", 0)
    return n if n > 0 else 100000


def short_stats() -> bool:
    return get_bool("short_stats")


def yt_plugin_id() -> str:
    return get_str("yt_plugin_id") or "plugin.video.youtube"
