# My Favorite Mod: stops you dropping gear that's marked as a favorite.
# Borderlands 3 port of milo's Borderlands 2 mod of the same name. The original also blocks selling
# favorites, but Borderlands 3 already does that by itself.

import ctypes
from typing import Any

from mods_base import build_mod, get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

from . import feedback
from .feedback import on_draw_hud, on_update_camera

# The seen (bit 0), favorite (bit 1) and junk (bit 2) marks are stored in a byte of each inventory
# entry, which the game doesn't expose as a property. We have to read it straight from memory.
FLAGS_OFFSET = 0x30
FAVORITE_FLAG = 0b010


def is_favorite(item: WrappedStruct) -> bool:
    """Checks if an inventory entry is marked as a favorite."""
    # Make sure the flags are still in the gap after the last known property, in case the game or sdk
    # ever changes the layout.
    last_prop = item._type._find_prop("PlayerDroppability")
    gap_start = last_prop.Offset_Internal + last_prop.ElementSize
    if not gap_start <= FLAGS_OFFSET < item._type._get_struct_size():
        logging.error("[My Favorite Mod] Inventory layout has changed, can't protect favorites!")
        return False

    flags = ctypes.c_uint8.from_address(item._get_address() + FLAGS_OFFSET).value
    return bool(flags & FAVORITE_FLAG)


def play_error_sound(pc: UObject) -> None:
    """Plays the same sound as when the menus refuse to do something."""
    if (echo := pc.OakCharacter.GetEchoDevice()) is not None:
        pc.ClientPlayWwiseEvent(echo.ErrorSound)


@hook("/Script/GbxInventory.InventoryListComponent:ServerDropItem", Type.PRE)
def on_drop(
    obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> type[Block] | None:
    """Blocks dropping an item if it's one of our favorites."""
    pc = get_pc(possibly_loading=True)
    if pc is None or (char := pc.OakCharacter) is None:
        return None
    # When hosting, other players' drops also run on our game. Those aren't ours to block.
    if obj.Outer is None or obj.Outer._get_address() != char._get_address():
        return None

    handle = args.InventoryItemHandle.Handle
    for item in obj.InventoryList.Items:
        if item.Handle.Handle != handle:
            continue
        if not is_favorite(item):
            break
        play_error_sound(pc)
        feedback.show_blocked(pc)
        return Block

    # Make sure we're not still hiding the graphic from last time
    feedback.stop()
    return None


def on_disable() -> None:  # noqa: D103
    feedback.stop()


build_mod(hooks=[on_drop, on_draw_hud, on_update_camera])
