"""Shows the game's own dialog boxes."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping

import unrealsdk
from bl3_mod_menu import DialogBox, DialogBoxChoice
from unrealsdk import logging
from unrealsdk.unreal import UObject

from .selection import get_menus, is_using_controller
from .ticks import run_later, wait_for

DIALOG_CLASS = "GbxGFxDialogBox"

_num_open = 0
_opened_at = 0.0

# How long to give a dialog to show up
OPEN_TIME = 2.0
HIGHLIGHT_TIMEOUT = 1.0


def is_open() -> bool:
    return _num_open > 0


def forget() -> None:
    """Forgets about any open dialogs, in case something else got rid of them."""
    global _num_open
    _num_open = 0


def expire() -> None:
    """Called when there should be a dialog open, but it's not there."""
    if time.monotonic() - _opened_at > OPEN_TIME:
        forget()


def find_open() -> UObject | None:
    """Gets the dialog box which is currently open."""
    cls = unrealsdk.find_class(DIALOG_CLASS)
    for menu in get_menus():
        if menu.Class._inherits(cls):
            return menu
        active = getattr(menu, "ActiveDialog", None)
        if active is not None and active.Class._inherits(cls):
            return active
    return None


def ask(
    title: str,
    message: str,
    options: Mapping[str, Callable[[], None] | None],
    on_close: Callable[[], None] | None = None,
    on_cancel: Callable[[], None] | None = None,
) -> None:
    """
    Asks a question. Backing out of it does nothing.

    Args:
        title: The question's title.
        message: The question's message.
        options: A map of button names to what to do when they're picked.
        on_close: Called before that, no matter how the dialog was closed.
        on_cancel: Called when backing out of the question.
    """
    global _num_open, _opened_at

    def on_press(choice: DialogBoxChoice) -> None:
        global _num_open
        _num_open = max(_num_open - 1, 0)
        if on_close is not None:
            on_close()
        if (callback := options.get(choice.label, on_cancel)) is not None:
            callback()

    DialogBox(
        title,
        [DialogBoxChoice(x) for x in options],
        message,
        dont_show=True,
        on_press=on_press,
    ).show()
    _num_open += 1
    _opened_at = time.monotonic()
    # The game only does this itself when using a controller
    if not is_using_controller():
        run_later(lambda: wait_for(_highlight_first, lambda _: None, HIGHLIGHT_TIMEOUT))


def _highlight_first() -> bool | None:
    """Highlights the first button, so you can use the keyboard. Returns True once it's done."""
    if not is_open():
        return True
    if (box := find_open()) is None or box.ContentPanel is None:
        return None
    cell = next((x.Cell for x in box.ContentPanel.AllCells if x.Cell is not None), None)
    if cell is None:
        return None
    # If you've already picked something yourself, leave it
    if box.GetFocusedWidget() is None:
        box.SetFocusedWidget(cell, False)
    return True if box.GetFocusedWidget() is not None else None


def show_message(title: str, message: str) -> None:
    message = message[:1].upper() + message[1:]
    logging.info(f"[Loot Level Editor] {title}: {message}")
    ask(title, message, {"OK": None})
