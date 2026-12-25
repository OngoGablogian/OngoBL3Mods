"""
Changes which button cancels rebinding our keys.

The mod menu uses View for this, which would make it impossible to pick that button. This only affects
our own keys, everything else is passed on to the mod menu.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from bl3_mod_menu import DialogBox, options_callbacks
from bl3_mod_menu.options_setup import refresh_current_options_menu
from keybinds import raw_keybinds
from mods_base import EInputEvent, KeybindOption, get_pc
from unrealsdk.hooks import Block
from unrealsdk.unreal import UObject

CANCEL_KEYS = ("Escape", "Gamepad_FaceButton_Right")

# The identifiers of our keys
_ours: set[str] = set()
_original: Callable[[UObject, KeybindOption], None] | None = None


def _rebind(options_menu: UObject, option: KeybindOption) -> None:
    raw_keybinds.push()
    pressed: str | None = None

    def on_key(key: str, event: EInputEvent) -> type[Block] | None:
        nonlocal pressed
        if event == EInputEvent.IE_Axis:
            return None
        if event == EInputEvent.IE_Pressed and pressed is None:
            pressed = key
        elif event == EInputEvent.IE_Released and key == pressed:
            # Wait until it's let go of, so that the options menu doesn't see any of it
            finish(key)
        elif event == EInputEvent.IE_Released:
            # Whatever opened this
            return None
        return Block

    def finish(key: str) -> None:
        raw_keybinds.pop()
        if key not in CANCEL_KEYS:
            option.value = None if key == option.value else key
        if (stack := get_pc().MenuStack).GetTopMenu() != options_menu:
            stack.Pop()
        refresh_current_options_menu(options_menu)

    raw_keybinds.add(None, None, on_key)
    DialogBox(
        f'Rebind "{option.display_name}"',
        [],
        "Press a new key or button to use, or the current one to clear it."
        "\n\nPress Escape or B to cancel.",
        may_cancel=False,
    )


def _on_press(options_menu: UObject, option: KeybindOption) -> Any:
    if option.identifier in _ours and option.is_rebindable:
        return _rebind(options_menu, option)
    assert _original is not None
    return _original(options_menu, option)


def enable(identifiers: set[str]) -> None:
    global _original
    _ours.update(identifiers)
    if _original is None:
        _original = options_callbacks.handle_keybind_press
        options_callbacks.handle_keybind_press = _on_press


def disable() -> None:
    global _original
    # If something else changed it after us, it still needs us to be there
    if _original is not None and options_callbacks.handle_keybind_press is _on_press:
        options_callbacks.handle_keybind_press = _original
        _original = None
    _ours.clear()
