"""Deals with the game sending us the same key press more than once."""

from __future__ import annotations

import time

from mods_base import EInputEvent

# On a controller, every press inside of a menu comes through twice. Nobody can press this fast.
REPEAT_WINDOW = 0.03

_last: dict[tuple[str, EInputEvent], float] = {}


def is_duplicate(key: str, event: EInputEvent) -> bool:
    """Checks if this is the same key press we've only just been told about."""
    now = time.monotonic()
    last = _last.get((key, event))
    if last is not None and now - last < REPEAT_WINDOW:
        return True
    _last[key, event] = now
    return False
