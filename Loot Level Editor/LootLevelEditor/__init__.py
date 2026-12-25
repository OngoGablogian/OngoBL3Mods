# Loot Level Editor (Borderlands 3)
#
# This program is free software: you can redistribute it and/or modify it under the terms of the GNU
# General Public License as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
from __future__ import annotations

import traceback
from collections.abc import Callable

from keybinds.raw_keybinds import RawKeybind
from mods_base import EInputEvent, Game, KeybindType, build_mod
from unrealsdk import logging
from unrealsdk.hooks import Block
from unrealsdk.unreal import UObject

if Game.get_current() is not Game.BL3:
    raise RuntimeError("Loot Level Editor only supports Borderlands 3")

from . import actions, dialog, menu_feedback, rebinding, settings, ticks
from .diagnostics import dump_command
from .keys import is_duplicate
from .level_dialog import level_dialog
from .prompts import draw_prompts, prompts
from .selection import get_highlighted, get_inventory_menu, on_backpack_selection

__version__: str
__version_info__: tuple[int, ...]


class InventoryKeybind(KeybindType):
    """A keybind which only works while in your inventory, so it can share keys with gameplay."""

    _raw: RawKeybind | None = None

    def _on_press(self) -> type[Block] | None:
        # This gets called no matter what's open
        try:
            if dialog.is_open() or (menu := get_inventory_menu()) is None:
                return None
        except Exception as ex:  # noqa: BLE001
            logging.dev_warning(f"[Loot Level Editor] couldn't check what menu's open: {ex!r}")
            return None
        if is_duplicate(self.key, EInputEvent.IE_Pressed):  # type: ignore
            return Block
        # Give the game a chance to finish with the key press first
        ticks.run_later(lambda: self.callback(menu))  # type: ignore
        return Block

    def _set_raw(self, key: str | None) -> None:
        if self._raw is not None:
            self._raw.disable()
            self._raw = None
        # Without a key, it'd get called for every single one
        if key is not None:
            self._raw = RawKeybind(key, EInputEvent.IE_Pressed, self._on_press)
            self._raw.enable()

    # Deliberately don't call the originals, since those are what make it work during gameplay
    def _enable(self) -> None:
        self._set_raw(self.key)

    def _disable(self) -> None:
        self._set_raw(None)

    def _rebind(self, new_key: str | None) -> None:
        if self.is_enabled:
            self._set_raw(new_key)


def _run_safely(callback: Callable[[UObject], object]) -> Callable[[UObject], None]:
    def inner(menu: UObject) -> None:
        try:
            callback(menu)
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            dialog.show_message("Something Went Wrong", str(ex))

    return inner


def _bind(
    identifier: str,
    name: str,
    key: str,
    callback: Callable[[UObject], object],
) -> InventoryKeybind:
    return InventoryKeybind(
        f"loot_level_editor_{identifier}",
        key,
        _run_safely(callback),  # type: ignore
        display_name=name,
        event_filter=EInputEvent.IE_Pressed,
    )


def _edit_item(menu: UObject) -> bool:
    # The game remembers the last thing you had highlighted, even if nothing is any more
    if not prompts.has_item(menu) or (state := get_highlighted(menu)) is None:
        return False
    actions.edit_item(state)
    return True


def _edit_or_paste(menu: UObject) -> None:
    if not _edit_item(menu):
        actions.paste_code()


edit_bind = _bind("edit", "Edit Item", "F9", _edit_item)
paste_bind = _bind("paste", "Paste Code", "F10", lambda _: actions.paste_code())
# There aren't enough buttons for both of these
pad_bind = _bind("pad", "Edit Item (Controller)", "Gamepad_Special_Left", _edit_or_paste)
keybinds = [edit_bind, paste_bind, pad_bind]


def _get_key(has_item: bool, controller: bool) -> str | None:
    if controller:
        return pad_bind.key
    return edit_bind.key if has_item else paste_bind.key


prompts.get_key = _get_key


def on_enable() -> None:
    rebinding.enable({x.identifier for x in keybinds})


def on_disable() -> None:
    level_dialog.close()
    menu_feedback.clear()
    prompts.clear()
    actions.clear()
    dialog.forget()
    ticks.clear()
    rebinding.disable()


mod = build_mod(
    options=settings.options,
    keybinds=keybinds,
    hooks=[on_backpack_selection, draw_prompts],
    commands=[dump_command],
    on_enable=on_enable,
    on_disable=on_disable,
)

logging.info(f"{mod.name} {mod.version} loaded")
