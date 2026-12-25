"""Runs things a moment later, since the game can't handle everything from inside a menu's callback."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from mods_base import hook
from unrealsdk import logging
from unrealsdk.hooks import Type

# How long run_later waits
SETTLE_TIME = 0.05


class _Job:
    def __init__(self, check: Callable[[], bool], due: float) -> None:
        self.check = check
        self.due = due


_jobs: list[_Job] = []


def _run_jobs(*_: Any) -> None:
    now = time.monotonic()
    for job in tuple(_jobs):
        if now < job.due or job not in _jobs:
            continue
        # Take it off the list first, so nothing can run it twice
        _jobs.remove(job)
        try:
            finished = job.check()
        except Exception as ex:  # noqa: BLE001
            logging.error(f"[Loot Level Editor] something went wrong: {ex!r}")
            finished = True
        if not finished:
            _jobs.append(job)
    if not _jobs:
        for x in _hooks:
            x.disable()


# These run every frame. The hud may be hidden while in a menu, but there's always a camera.
@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST_UNCONDITIONAL)
def _on_draw_hud(*_: Any) -> None:
    _run_jobs()


@hook("/Script/Engine.PlayerCameraManager:BlueprintUpdateCamera", Type.POST_UNCONDITIONAL)
def _on_update_camera(*_: Any) -> None:
    _run_jobs()


_hooks = (_on_draw_hud, _on_update_camera)


def _add(job: _Job) -> None:
    _jobs.append(job)
    for x in _hooks:
        x.enable()


def run_later(callback: Callable[[], None], delay: float = SETTLE_TIME) -> None:
    """Runs a callback in a moment."""

    def check() -> bool:
        callback()
        return True

    _add(_Job(check, time.monotonic() + delay))


def wait_for[T](
    get_result: Callable[[], T | None],
    callback: Callable[[T | None], None],
    timeout: float,
) -> None:
    """
    Waits for something to happen.

    Args:
        get_result: Called every frame until it returns something. Tried straight away first.
        callback: Called with the result, or None if we gave up.
        timeout: How many seconds to wait before giving up.
    """
    deadline = time.monotonic() + timeout

    def check() -> bool:
        result = get_result()
        if result is None and time.monotonic() < deadline:
            return False
        callback(result)
        return True

    if not check():
        _add(_Job(check, 0))


def clear() -> None:
    """Forgets about everything we're waiting for."""
    _jobs.clear()
    for x in _hooks:
        x.disable()
