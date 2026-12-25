"""Shows an icon on an item when we block dropping it, in place of the "dropped" graphic."""

import time
import traceback
from dataclasses import dataclass, field
from typing import Any

import unrealsdk
from mods_base import hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import UObject, WeakPointer

# How long to keep the "dropped" graphic hidden, which needs to be longer than its animation
HIDE_TIME = 2.0

# Every item in the inventory has the same "not allowed" icon as when you can't sell something, it's
# just not normally used
ICON_CLIP = "invalidSlot"
ICON_SHOWN = "on"
# In the backpack, the picture of the item is a bit above the middle
BACKPACK_ICON_Y = -16.7
# Copied from the vending machine
ICON_TIME = 1.0
FADE_TIME = 0.13


@dataclass
class Blocked:
    """Everything we've changed in the menu, after blocking a drop."""

    start: float = field(default_factory=time.monotonic)
    # The "dropped" graphics, and if they were visible beforehand
    hidden: list[tuple[WeakPointer, bool]] = field(default_factory=list)
    # The item which has the icon on it, and which frame its icon was on beforehand
    item: WeakPointer = field(default_factory=WeakPointer)
    icon_frame: int | None = None


blocked: Blocked | None = None


def get_inventory_menu(pc: UObject) -> UObject | None:
    """Gets the inventory menu, if it's open."""
    if (stack := pc.MenuStack) is None:
        return None
    cls = unrealsdk.find_class("GFxInventoryMenu")
    for entry in stack.MenuStack:
        if entry is not None and (menu := entry.MenuObject) is not None and menu.Class._inherits(cls):
            return menu
    return None


# ==== Icon ====


def find_icon(item: UObject) -> UObject | None:
    """Finds the icon on an item's widget."""
    # In the backpack, everything's inside another clip
    grid_item = item.GetMemberValue("gridItem").AsObject
    for parent in (grid_item, item, item.AppearanceFrameClip):
        if parent is not None and (icon := parent.GetMemberValue(ICON_CLIP).AsObject) is not None:
            return icon
    return None


def set_alpha(icon: UObject, alpha: float) -> None:
    """Sets how visible the icon is."""
    as_number = unrealsdk.find_enum("EASType").Number
    icon.SetMemberValue("alpha", unrealsdk.make_struct("ASValue", ASType=as_number, AsNumber=alpha))


def show_icon(state: Blocked, item: UObject) -> None:
    """Starts showing the icon on an item."""
    if (icon := find_icon(item)) is None:
        logging.warning(f"[My Favorite Mod] Couldn't find the icon on {item}")
        return
    state.icon_frame = int(icon.GetMemberValue("currentFrame").ASInt)
    state.item = WeakPointer(item)
    set_alpha(icon, 0)
    if item.OwningList is not None:
        icon.SetPosition(0, BACKPACK_ICON_Y)
    icon.GotoAndStop(ICON_SHOWN)


def update_icon(state: Blocked) -> None:
    """Fades the icon in and out."""
    if state.icon_frame is None:
        return
    age = time.monotonic() - state.start
    if age >= ICON_TIME:
        hide_icon(state)
    elif (item := state.item()) is not None and (icon := find_icon(item)) is not None:
        set_alpha(icon, min(1, age / FADE_TIME, (ICON_TIME - age) / FADE_TIME))


def hide_icon(state: Blocked) -> None:
    """Puts the icon back how it was."""
    frame, state.icon_frame = state.icon_frame, None
    if frame is None or (item := state.item()) is None or (icon := find_icon(item)) is None:
        return
    icon.GotoAndStopI(frame)
    icon.SetPosition(0, 0)
    set_alpha(icon, 1)


# ==== Dropped graphic ====


def hide_dropped(state: Blocked) -> None:
    """Hides the graphic. The game shows it after we block the drop, so this repeats every frame."""
    for pointer, _ in state.hidden:
        if (widget := pointer()) is not None:
            widget.SetVisible(False)


def restore_dropped(state: Blocked) -> None:
    """Lets the graphic show up again."""
    for pointer, was_visible in state.hidden:
        if (widget := pointer()) is not None:
            widget.SetVisible(was_visible)


# ==== Both ====


def show_blocked(pc: UObject) -> None:
    """Called when we've just blocked a drop. The drop stays blocked even if this fails."""
    global blocked
    stop()
    try:
        if (menu := get_inventory_menu(pc)) is None:
            return
        blocked = Blocked()
        for widget in (menu.PaperDollFeedbackWidget, menu.BackpackFeedbackWidget):
            if widget is not None:
                blocked.hidden.append((WeakPointer(widget), bool(widget.GetVisible())))
        hide_dropped(blocked)

        item = menu.LastFocusedButton
        if item is not None and item.Class._inherits(
            unrealsdk.find_class("GFxInventoryItemWidget"),
        ):
            show_icon(blocked, item)
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def stop() -> None:
    """Puts everything back how it was."""
    global blocked
    state, blocked = blocked, None
    if state is None:
        return
    for func in (hide_icon, restore_dropped):
        try:
            func(state)
        except Exception:  # noqa: BLE001
            traceback.print_exc()


def update() -> None:
    """Runs every frame."""
    if blocked is None:
        return
    if time.monotonic() - blocked.start > HIDE_TIME:
        stop()
        return
    try:
        hide_dropped(blocked)
        update_icon(blocked)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        stop()


# At least one of these runs every frame, even if the hud's hidden
@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST_UNCONDITIONAL)
def on_draw_hud(*_: Any) -> None:  # noqa: D103
    update()


@hook("/Script/Engine.PlayerCameraManager:BlueprintUpdateCamera", Type.POST_UNCONDITIONAL)
def on_update_camera(*_: Any) -> None:  # noqa: D103
    update()
