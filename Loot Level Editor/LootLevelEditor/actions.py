"""Changes the levels of items, and creates them from codes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from unrealsdk import logging
from unrealsdk.unreal import UObject, WeakPointer

from . import clipboard, dialog
from .inventory import (
    Gear,
    apply_skin,
    category_for,
    describe_limits,
    find_balance,
    gear_for,
    get_character,
    give_code,
    is_full,
    is_host,
    is_supported,
    list_gear,
    name_of,
    path_of,
    read_catalog,
    read_item,
    read_skin,
    replace_gear,
    set_marks,
)
from .legit import MAX_LEVEL, Checker, leaf_of
from .level_dialog import level_dialog
from .menu_feedback import SOUND_MOVE, highlight, play_sound, read_marks
from .prompts import prompts
from .selection import get_inventory_menu
from .serials import CodeError, decode, encode, find_code
from .settings import legit_only
from .ticks import run_later, wait_for

EDIT_TITLE = "Edit Item"
LEVEL_TITLE = "Change Level"
PASTE_TITLE = "Paste Code"
COPY_TITLE = "Copy Code"
DUPLICATE_TITLE = "Duplicate"

# The most problems to list in a dialog, any more get cut off
MAX_LISTED = 3

# How long to wait for a dialog to close, in seconds
CLOSE_TIMEOUT = 2.0
# When to set an item's marks after creating it
MARK_DELAYS = (0.05, 0.6)

# Set while we're waiting for the game to add or remove something
_busy = False


def clear() -> None:
    global _busy
    _busy = False


def _can_change_inventory(title: str) -> bool:
    if _busy:
        return False
    if not is_host():
        dialog.show_message(title, "You can only do this in single player, or as the host.")
    elif is_full():
        dialog.show_message(title, "Your backpack is full. Make room for one more item first.")
    else:
        return True
    return False


def _show_success(note: str, handle: int | None = None) -> None:
    """Shows that something worked, and highlights the new item if there is one."""
    prompts.show_note(note)
    play_sound(get_inventory_menu(), SOUND_MOVE)
    if handle is not None:
        highlight(handle)


def _show_error(title: str, ex: Exception) -> None:
    # Those are just problems with the code itself
    if not isinstance(ex, CodeError):
        logging.error(f"[Loot Level Editor] {title}: {ex!r}")
    dialog.show_message(title, str(ex))


def edit_item(state: UObject) -> None:
    """Asks what to do with an item."""
    pointer = WeakPointer(state)
    gear = gear_for(state)
    # The menu might not know about these any more once a dialog's been open
    marks = (False, False) if gear is None else read_marks(gear.handle)

    def restore() -> None:
        # The game forgets what was highlighted when a dialog closes
        if gear is not None:
            highlight(gear.handle)

    def choice(callback: Callable[[UObject], None]) -> Callable[[], None]:
        def on_menu(menu: UObject | None) -> None:
            if menu is not None and (item := pointer()) is not None:
                callback(item)

        # Some of these open another dialog, so wait for this one to finish closing
        return lambda: run_later(lambda: wait_for(get_inventory_menu, on_menu, CLOSE_TIMEOUT))

    dialog.ask(
        EDIT_TITLE,
        f"{name_of(state)}, level {int(state.GetGameStage())}",
        {
            LEVEL_TITLE: choice(lambda x: change_level(x, marks, restore)),
            DUPLICATE_TITLE: choice(duplicate),
            COPY_TITLE: choice(lambda x: copy_code(x, restore)),
        },
        on_cancel=restore,
    )


# ---------------------------------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------------------------------
def get_player_level() -> int | None:
    character = get_character()
    for name in ("PlayerBalanceState", "PlayerBalanceComponent"):
        try:
            level = int(getattr(character, name).ExperienceLevel)
        except (AttributeError, TypeError):
            continue
        if level > 0:
            return min(level, MAX_LEVEL)
    logging.dev_warning("[Loot Level Editor] couldn't get your level")
    return None


def change_level(
    state: UObject,
    marks: tuple[bool, bool],
    restore: Callable[[], None],
) -> None:
    """
    Asks what level to change an item to.

    Args:
        state: The item.
        marks: If it's marked as a favorite, and if it's marked as junk.
        restore: Called to move the highlight back if nothing changed.
    """
    if not is_supported(state) or not _can_change_inventory(LEVEL_TITLE):
        return
    gear = gear_for(state)
    if gear is None or not gear.can_replace:
        dialog.show_message(LEVEL_TITLE, "The game doesn't let you replace this item.")
        return

    # Most of the time you'll want to be able to use it, so start from there
    current = gear.item.level
    player_level = get_player_level()
    start = min(max(current, 1), MAX_LEVEL) if player_level is None else player_level
    note = "It'll stay equipped, unless it's above your level." if gear.equipped else ""
    level_dialog.show(
        gear.name,
        current,
        start,
        player_level,
        note,
        lambda level: restore() if level in (None, current) else set_level(gear, level, marks),
    )


def set_level(gear: Gear, level: int, marks: tuple[bool, bool]) -> None:
    """
    Changes an item's level.

    Args:
        gear: The item.
        level: The new level.
        marks: If it's marked as a favorite, and if it's marked as junk.
    """
    global _busy
    if not _can_change_inventory(LEVEL_TITLE):
        return
    state = gear.state()
    category = None if state is None else category_for(state, gear.item)
    if category is None:
        dialog.show_message(LEVEL_TITLE, "The item's no longer in your inventory.")
        return

    def on_done(handle: int | None, problem: str) -> None:
        global _busy
        _busy = False
        if handle is not None:
            # The menu can still be busy adding it, and clear them again
            for delay in MARK_DELAYS:
                run_later(lambda: set_marks(handle, favorite=marks[0], junk=marks[1]), delay)
        if handle is None or problem:
            dialog.show_message(LEVEL_TITLE, problem)
            return
        logging.info(f"[Loot Level Editor] {gear.name}: level {gear.item.level} to {level}")
        new = next((x for x in list_gear() if x.handle == handle), None)
        taken_off = gear.equipped and new is not None and not new.equipped
        end = ", and unequipped" if taken_off else ""
        _show_success(f"{gear.name} is now level {level}{end}", handle)

    _busy = True
    try:
        can_use = level <= (get_player_level() or 0)
        replace_gear(gear, replace(gear.item, level=level), category, can_use, on_done)
    except Exception as ex:  # noqa: BLE001
        _busy = False
        _show_error(LEVEL_TITLE, ex)


# ---------------------------------------------------------------------------------------------------
# Codes
# ---------------------------------------------------------------------------------------------------
def _find_problems(code: str) -> list[str]:
    item, category = decode(code)
    balance = find_balance(item.balance)
    if balance is None:
        raise RuntimeError("The game couldn't load that item.")
    problems = Checker(item, read_catalog(balance, category, item)).problems()
    expected = path_of(balance.InventoryData)
    if expected and expected.lower() != item.inventory_data.lower():
        problems.insert(0, "It's stored as the wrong type of item")
    if problems:
        logging.info(
            f"[Loot Level Editor] {leaf_of(item.balance)} isn't legit: {', '.join(problems)}",
        )
        try:
            logging.info(f"[Loot Level Editor] part limits: {describe_limits(balance)}")
        except Exception as ex:  # noqa: BLE001
            logging.dev_warning(f"[Loot Level Editor] couldn't describe the part limits: {ex!r}")
    return problems


def _create(title: str, code: str, on_added: Callable[[int, str], None]) -> None:
    """
    Creates an item from a code, if that's allowed.

    Args:
        title: What to call any dialogs.
        code: The item's code.
        on_added: Called with the new item's handle and name, if it worked.
    """
    global _busy
    try:
        # Always make sure the code can be read, the game doesn't say anything if it can't
        decode(code)
        problems = _find_problems(code) if legit_only.value else []
    except Exception as ex:  # noqa: BLE001
        _show_error(title, ex)
        return
    if problems:
        more = len(problems) - MAX_LISTED
        lines = [*problems[:MAX_LISTED], *([f"...and {more} more"] if more > 0 else [])]
        dialog.show_message(title, "\n".join(["That item isn't legit.", *lines]))
        return

    def on_done(handle: int | None) -> None:
        global _busy
        _busy = False
        if handle is None:
            dialog.show_message(title, "The game didn't accept that item.")
            return
        new = next((x for x in list_gear() if x.handle == handle), None)
        on_added(handle, "Item" if new is None else new.name)

    _busy = True
    try:
        give_code(code, on_done)
    except Exception as ex:  # noqa: BLE001
        _busy = False
        _show_error(title, ex)


def paste_code() -> None:
    """Creates an item from the code in your clipboard. Never changes one you already have."""
    if not _can_change_inventory(PASTE_TITLE):
        return
    try:
        code = find_code(clipboard.paste())
    except Exception as ex:  # noqa: BLE001
        _show_error(PASTE_TITLE, ex)
        return

    def on_added(handle: int, name: str) -> None:
        logging.info(f"[Loot Level Editor] added {name}")
        _show_success(f"{name} added", handle)

    _create(PASTE_TITLE, code, on_added)


def _encode(state: UObject) -> str:
    item = read_item(state)
    category = category_for(state, item)
    if category is None:
        raise CodeError("Only weapons, shields, grenade mods, class mods and artifacts work.")
    return encode(item, category)


def copy_code(state: UObject, restore: Callable[[], None]) -> None:
    """Copies an item's code to your clipboard."""
    try:
        clipboard.copy(f"BL3({_encode(state)})")
    except Exception as ex:  # noqa: BLE001
        _show_error(COPY_TITLE, ex)
        return
    _show_success(f"Copied the code for {name_of(state)}")
    restore()


def duplicate(state: UObject) -> None:
    """Adds another of an item to your backpack."""
    if not _can_change_inventory(DUPLICATE_TITLE):
        return
    try:
        code = _encode(state)
    except Exception as ex:  # noqa: BLE001
        _show_error(DUPLICATE_TITLE, ex)
        return
    skin = read_skin(state)

    def on_added(handle: int, name: str) -> None:
        apply_skin(skin, handle)
        logging.info(f"[Loot Level Editor] duplicated {name}")
        _show_success(f"{name} duplicated", handle)

    _create(DUPLICATE_TITLE, code, on_added)
