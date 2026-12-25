"""Works out if your inventory's open, and which item's highlighted in it."""

from __future__ import annotations

import re
from typing import Any

import unrealsdk
from mods_base import get_pc, hook
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

from .inventory import equipped_slots, state_of

INVENTORY_MENU = "GFxInventoryMenu"
# These are open alongside the inventory. Anything else on top of it covers it up.
ALONGSIDE = re.compile(r"StatusMenu(_C)?$|TextChat")
# The inventory's still there while these are set, but the game's hiding its own prompts
TRANSITIONS = ("bIsInspecting", "bIsPlayingIntro", "bIsPlayingOuttro", "bIsTransitioning")

# The inventory menu, and the item last highlighted in its backpack
_backpack_menu = WeakPointer()
_backpack_item = WeakPointer()


# The two arguments are the item, and the cell it's in
@hook("/Script/OakGame.GFxInventoryMenu:OnBackpackSelectionChanged")
def on_backpack_selection(
    obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    global _backpack_menu, _backpack_item
    _backpack_menu = WeakPointer(obj)
    _backpack_item = WeakPointer(args.Item.ItemActor)


def get_backpack_item() -> UObject | None:
    """Gets the item which was last highlighted in the backpack."""
    return _backpack_item()


def is_using_mouse() -> bool:
    return bool(get_pc().MenuStack.bLastInputFromMouse)


def get_menus() -> list[UObject]:
    """Gets every open menu, starting from the one on top."""
    pc = get_pc(possibly_loading=True)
    if pc is None or (stack := pc.MenuStack) is None:
        return []
    entries = [*reversed(list(stack.MenuStack))]
    # Don't think everything here is always in front, but it's not something to draw over either way
    entries = [*reversed(list(stack.PopupMenus)), *entries]
    return [x.MenuObject for x in entries if x is not None and x.MenuObject is not None]


def get_inventory_menu() -> UObject | None:
    """Gets the inventory menu, if it's what you're currently looking at."""
    for menu in get_menus():
        if menu.Class._inherits(unrealsdk.find_class(INVENTORY_MENU)):
            return None if any(getattr(menu, x, False) for x in TRANSITIONS) else menu
        if ALONGSIDE.search(str(menu.Class.Name)) is None:
            return None
    return None


def is_using_controller() -> bool:
    device = get_pc().MenuStack.GetCurrentInputDevice()
    name = str(getattr(device, "name", device)).lower()
    return "pad" in name or "controller" in name


def _card_state(card: UObject | None) -> UObject | None:
    if card is None:
        return None
    try:
        return card.ItemCardObject.CurrentBalanceComponent
    except AttributeError:
        return None


def _equipped_selection(menu: UObject) -> UObject | None:
    widget = menu.LastFocusedPaperDollWidget
    if widget is not None and widget.SlotData is not None:
        for slot in equipped_slots():
            if slot.SlotData == widget.SlotData:
                return state_of(slot.EquippedInventory)
    return _card_state(menu.LeftItemCard)


def _backpack_selection(menu: UObject) -> UObject | None:
    # Ignore anything left over from last time it was open
    if _backpack_menu() == menu:
        # If there's no item here, then you're on an empty cell
        return state_of(_backpack_item())
    return _card_state(menu.RightItemCard)


def get_highlighted(menu: UObject) -> UObject | None:
    """Gets the item which is highlighted in the inventory."""
    side = str(getattr(menu.FocusSide, "name", menu.FocusSide)).lower()
    if "backpack" in side or "right" in side:
        return _backpack_selection(menu)
    return _equipped_selection(menu)
