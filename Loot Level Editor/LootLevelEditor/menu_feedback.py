"""Makes the inventory react to our changes the same way it does to the game's own."""

from __future__ import annotations

from collections import Counter
from typing import Any

from unrealsdk import logging
from unrealsdk.unreal import UObject

from .inventory import slot_with
from .selection import get_backpack_item, get_inventory_menu, is_using_mouse
from .ticks import run_later, wait_for

# What the game calls the sound for moving around a menu
SOUND_MOVE = "Navigate"
# The game won't play the same sound too often, so only give up after it's failed this many times
MAX_SOUND_FAILS = 10

# How long the menu gets to add a new item
ITEM_TIMEOUT = 2.0
# How long it takes to finish sorting its items
SETTLE_DELAY = 0.15
# How long to wait before checking if the right item got highlighted
CHECK_DELAY = 0.1

_sound_fails: Counter[tuple[str, str]] = Counter()


def play_sound(menu: UObject | None, name: str) -> None:
    """Plays one of a menu's own sounds, if it has it."""
    if menu is None:
        return
    key = (str(menu.Class.Name), name)
    if _sound_fails[key] >= MAX_SOUND_FAILS:
        return
    try:
        worked = bool(menu.RunUIEventAudio(name, ""))
    except Exception as ex:  # noqa: BLE001
        logging.dev_warning(f"[Loot Level Editor] couldn't play a sound: {ex!r}")
        worked = False
    _sound_fails[key] = 0 if worked else _sound_fails[key] + 1


# ---------------------------------------------------------------------------------------------------
# Finding things
# ---------------------------------------------------------------------------------------------------
def _find_slot_widget(menu: UObject, handle: int) -> UObject | None:
    if (slot := slot_with(handle)) is None:
        return None
    return next(
        (x.ItemWidget for x in menu.PaperDollSlots if x.SlotInfo.SlotData == slot.SlotData),
        None,
    )


def _find_in_backpack(menu: UObject, handle: int) -> tuple[Any, int] | None:
    """Gets the backpack that's being shown, and where in it an item is."""
    for backpack in (menu.LargeBackpackWidget, menu.SmallBackpackWidget):
        for index, item in enumerate(backpack.Items):
            if int(item.ItemHandle.Handle) == handle and backpack.GridWidget is not None:
                return backpack, index
    return None


def _cell_at(grid: UObject, index: int) -> UObject | None:
    return next(
        (x.Cell for x in grid.AllCells if x.Cell is not None and int(x.Cell.ListIndex) == index),
        None,
    )


def read_marks(handle: int) -> tuple[bool, bool]:
    """Checks if an item's marked as a favorite, and if it's marked as junk."""
    menu = get_inventory_menu()
    if menu is None:
        return False, False
    favorite = junk = False
    widget = _find_slot_widget(menu, handle)
    if widget is None and (found := _find_in_backpack(menu, handle)) is not None:
        backpack, index = found
        item = backpack.Items[index]
        favorite, junk = bool(item.bFavorite), bool(item.bTrash)
        widget = _cell_at(backpack.GridWidget, index)
    # What the menu knows about the item can be out of date, so go by the icon if there is one
    frame = str(getattr(widget, "LastFavoriteTrashFrame", "")).lower()
    if "fav" in frame:
        return True, False
    if "trash" in frame or "junk" in frame:
        return False, True
    return favorite, junk and not favorite


# ---------------------------------------------------------------------------------------------------
# Highlighting
# ---------------------------------------------------------------------------------------------------
# While you're in the backpack, the game focuses the whole list, and the list keeps track of which item
# that is by itself. If you focus an item directly, the list doesn't know, and you can't move up or down.


def _focus_list(menu: UObject, backpack: Any, index: int) -> None:
    grid = backpack.GridWidget
    if menu.GetFocusedWidget() == grid and (cell := _cell_at(grid, index)) is not None:
        # It only does anything if we're coming from somewhere else
        menu.SetFocusedWidget(cell, False)
    # This is what the game goes back to after you've been somewhere else in the menu
    grid.SelectedIndexWhenFocusWasLost = index
    menu.SetFocusedWidget(grid, False)


# Goes up each time we highlight something, so that we never do two at once
_request = 0


def clear() -> None:
    """Stops trying to highlight anything."""
    global _request
    _request += 1


def _highlight_in_backpack(menu: UObject, handle: int, request: int) -> None:
    if (found := _find_in_backpack(menu, handle)) is None:
        return
    _focus_list(menu, *found)

    def check() -> None:
        now = get_inventory_menu()
        if request != _request or now is None or is_using_mouse():
            return
        if (found := _find_in_backpack(now, handle)) is None:
            return
        backpack, index = found
        grid = backpack.GridWidget
        if now.GetFocusedWidget() != grid or int(grid.SelectedIndex) != index:
            # Most likely you've already moved somewhere else
            logging.dev_warning(
                f"[Loot Level Editor] wanted to highlight number {index}, but it's on"
                f" {grid.SelectedIndex}",
            )
            return
        item = backpack.Items[index]
        if get_backpack_item() != item.ItemActor:
            # It was already on this number, but there's a different item there now
            now.OnBackpackSelectionChanged(item, grid)

    run_later(check, CHECK_DELAY)


def highlight(handle: int) -> None:
    """Moves the inventory's highlight to an item, once it shows up."""
    global _request
    # The mouse highlights whatever it's over all by itself
    if is_using_mouse():
        return
    _request += 1
    request = _request

    def find() -> UObject | None:
        menu = get_inventory_menu()
        if menu is None:
            return None
        if _find_slot_widget(menu, handle) is None and _find_in_backpack(menu, handle) is None:
            return None
        return menu

    def on_found(menu: UObject | None) -> None:
        if menu is None or request != _request:
            return
        if (widget := _find_slot_widget(menu, handle)) is not None:
            menu.SetFocusedWidget(widget, False)
        else:
            _highlight_in_backpack(menu, handle, request)

    # Let the menu finish sorting itself first
    run_later(lambda: wait_for(find, on_found, ITEM_TIMEOUT), SETTLE_DELAY)
