"""Everything which reads or changes the items in the game."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from mods_base import ENGINE, get_pc
from unrealsdk import logging
from unrealsdk.hooks import prevent_hooking_direct_calls
from unrealsdk.unreal import UObject, WeakPointer

from .expansions import WEAPONS, expansion_parts, load_object
from .legit import RE_MAYHEM, Catalog, PartInfo, Slot, leaf_of
from .serials import GENERICS, ItemData, category_of, encode, is_known, paths_in
from .ticks import run_later, wait_for

ROLE_AUTHORITY = 3
CAN_DROP_AND_SELL = 0

# How long to wait for the game to add or drop an item, in seconds
INVENTORY_TIMEOUT = 5.0
EQUIP_TIMEOUT = 1.5
# When to put the skin back on after equipping something
SKIN_DELAYS = (0.1, 0.75)

# The game stores these as a single number
FLAG_SEEN = 1
FLAG_FAVORITE = 2
FLAG_JUNK = 4

# Everything else we support is a weapon
GEAR_CATEGORIES = {
    "BPInvPart_Artifact_C",
    "BPInvPart_ClassMod_C",
    "BPInvPart_GrenadeMod_C",
    "BPInvPart_Shield_C",
}

# Guns made just for the intro, or for enemies
RE_NO_MAYHEM = re.compile(r"FirstGun|PlayableIntro|_AI$", re.IGNORECASE)
# The game only needs one augment on this, even though its data says three
RE_HARDCODED_MIN = re.compile(r"Shield.*_Ward$", re.IGNORECASE)
RE_EVENT_COPY = re.compile(r"/BloodyHarvest/GPart_G_(\w+)\.", re.IGNORECASE)

KEPT_ORIGINAL = "The game wouldn't let go of your original item, so you now have both."

# What the component holding an item's parts is called, which depends on what's holding the item
STATE_FIELDS = (
    "BalanceStateComponent",
    "InventoryBalanceState",
    "CachedInventoryBalanceComponent",
)


@dataclass
class Gear:
    """An item in your inventory."""

    handle: int
    state: WeakPointer
    item: ItemData
    name: str
    equipped: bool
    can_replace: bool


def path_of(obj: UObject | None) -> str:
    return "" if obj is None else str(obj._path_name())


def _address_of(obj: UObject | None) -> int:
    return 0 if obj is None else obj._get_address()


# ---------------------------------------------------------------------------------------------------
# Player
# ---------------------------------------------------------------------------------------------------
def get_character() -> UObject | None:
    pc = get_pc(possibly_loading=True)
    if pc is None:
        return None
    try:
        return pc.OakCharacter
    except AttributeError:  # On the main menu
        return None


def is_host() -> bool:
    try:
        return int(get_pc().Role) == ROLE_AUTHORITY
    except AttributeError:
        return True


def _entries() -> list[Any]:
    character = get_character()
    component = None if character is None else character.GetInventoryComponent()
    return [] if component is None else list(component.InventoryList.Items)


def handle_of(entry: Any) -> int:
    """Gets the number out of an entry's handle, which is a struct holding just that."""
    return int(entry.Handle.Handle)


def _entry_with(handle: int) -> Any | None:
    return next((x for x in _entries() if handle_of(x) == handle), None)


def actor_with(handle: int) -> UObject | None:
    entry = _entry_with(handle)
    return None if entry is None else entry.StoredActor


def slot_with(handle: int) -> Any | None:
    """Gets the slot an item's equipped in, if it is."""
    actor = actor_with(handle)
    return None if actor is None else _slot_holding(actor)


def is_in_inventory(gear: Gear) -> bool:
    return _entry_with(gear.handle) is not None


def is_full() -> bool:
    character = get_character()
    return character is not None and bool(character.GetInventoryComponent().IsInventoryFull())


def equipped_slots() -> list[Any]:
    """Gets every slot you can equip gear in."""
    character = get_character()
    if character is None:
        return []
    slots = character.EquippedInventory.InventorySlots
    # Depending on where it's from, this may have another struct around it
    return list(getattr(slots, "InventorySlots", slots))


def _equipped_actors() -> set[int]:
    character = get_character()
    out: set[int] = set()
    if character is None:
        return out
    try:
        out |= {_address_of(x.EquippedInventory) for x in equipped_slots()}
        out |= {_address_of(x.AttachedWeapon) for x in character.ActiveWeapons.WeaponSlots}
    except AttributeError as ex:
        logging.dev_warning(f"[Loot Level Editor] couldn't read what's equipped: {ex}")
    out.discard(0)
    return out


# ---------------------------------------------------------------------------------------------------
# Reading items
# ---------------------------------------------------------------------------------------------------
def state_of(holder: UObject | None) -> UObject | None:
    """Gets the component which stores what parts an item has."""
    if holder is None:
        return None
    for name in STATE_FIELDS:
        try:
            state = getattr(holder, name)
        except AttributeError:
            continue
        if state is not None:
            return state
    return None


def read_item(state: UObject) -> ItemData:
    return ItemData(
        balance=path_of(state.GetInventoryBalanceData()),
        inventory_data=path_of(state.GetInventoryData()),
        manufacturer=path_of(state.GetManufacturer()),
        level=int(state.GetGameStage()),
        parts=tuple(path_of(x) for x in state.GetPartList() if x is not None),
        generics=tuple(path_of(x) for x in state.GetGenericPartList() if x is not None),
        additional=tuple(int(x) for x in state.AdditionalData),
    )


def name_of(state: UObject) -> str:
    try:
        if name := str(state.GetDisplayName()).strip():
            return name
        names = [str(x.PartName).strip() for x in state.NamePartList if x is not None]
        if name := " ".join(dict.fromkeys(x for x in names if x)):
            return name
    except AttributeError:
        pass
    return str(state.GetInventoryBalanceData().Name).split("_", 1)[-1].replace("_", " ")


def category_for(state: UObject, item: ItemData) -> str | None:
    """Gets what category an item's parts are in, or None if we don't support it."""
    category = category_of(item.balance)
    if category is None:
        # Items added by mods won't be in our list, but the categories are just the part's class
        part = next((x for x in state.GetPartList() if x is not None), None)
        if part is None:
            return None
        category = str(part.Class.Name)
        if not is_known(category, path_of(part)):
            return None
    if not category.startswith("BPInvPart_") or "Customization" in category:
        return None
    return category


def is_supported(state: UObject) -> bool:
    try:
        return state.GetInventoryBalanceData() is not None and (
            category_for(state, read_item(state)) is not None
        )
    except AttributeError:
        return False


def list_gear() -> list[Gear]:
    """Gets everything in your inventory which can be edited, with equipped items first."""
    equipped = _equipped_actors()
    out: list[Gear] = []
    for entry in _entries():
        actor = entry.StoredActor
        state = state_of(actor)
        if state is None:
            continue
        try:
            if not is_supported(state):
                continue
            out.append(
                Gear(
                    handle=handle_of(entry),
                    state=WeakPointer(state),
                    item=read_item(state),
                    name=name_of(state),
                    equipped=_address_of(actor) in equipped,
                    can_replace=int(entry.PlayerDroppability) == CAN_DROP_AND_SELL,
                ),
            )
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[Loot Level Editor] couldn't read {actor}: {ex!r}")
    out.sort(key=lambda x: (not x.equipped, x.name.lower(), -x.item.level))
    return out


def gear_for(state: UObject) -> Gear | None:
    """Finds the inventory entry for an item, if it's in your inventory."""
    owner = state.GetOwner()
    for gear in list_gear():
        other = gear.state()
        if other is not None and (
            other == state or (owner is not None and other.GetOwner() == owner)
        ):
            return gear
    # The menu may be showing us a copy. Only go by the parts if there's exactly one match.
    item = read_item(state)
    matches = [x for x in list_gear() if x.item == item]
    return matches[0] if len(matches) == 1 else None


# ---------------------------------------------------------------------------------------------------
# Reading what parts are available
# ---------------------------------------------------------------------------------------------------
def _part_sets(balance: UObject) -> Iterator[UObject]:
    """Balances can be based on another, get the part set of each of them."""
    seen: set[int] = set()
    current: UObject | None = balance
    while current is not None and (key := _address_of(current)) not in seen:
        seen.add(key)
        if (part_set := current.PartSetData) is not None:
            yield part_set
        current = current.BaseSelectionData


@dataclass
class _Rules:
    """How the game picks parts for a slot."""

    min_count: int
    max_count: int
    uses_weights: bool = True


def _rules_for(balance: UObject, part_type: int) -> _Rules:
    """Works out how many parts can go in a slot."""
    try:
        for part_set in _part_sets(balance):
            for part_list in part_set.ActorPartLists:
                if int(part_list.PartType) != part_type:
                    continue
                # If this list's disabled, then its parts come from the balance this one's based on,
                # but how many get picked still comes from here
                if not part_list.bCanSelectMultipleParts:
                    return _Rules(1, 1)
                limits = part_list.MultiplePartSelectionRange
                low, high = max(int(limits.Min), 0), max(int(limits.Max), 0)
                if RE_HARDCODED_MIN.search(balance.Name):
                    low = min(low, 1)
                return _Rules(
                    min(low, high),
                    high,
                    bool(part_list.bUseWeightWithMultiplePartSelection),
                )
    except (AttributeError, TypeError, ValueError) as ex:
        logging.dev_warning(f"[Loot Level Editor] couldn't read the part limits: {ex}")
    # Don't know if it's needed, so don't insist on it
    return _Rules(0, 1)


def describe_limits(balance: UObject) -> str:
    """Describes how the game picks an item's parts, for working out why we disagree with it."""
    out: list[str] = []
    for part_set in _part_sets(balance):
        lists = ", ".join(
            f"{x.PartType}{'' if x.bEnabled else ' off'}"
            + (
                f" {x.MultiplePartSelectionRange.Min}-{x.MultiplePartSelectionRange.Max}"
                if x.bCanSelectMultipleParts
                else ""
            )
            for x in part_set.ActorPartLists
        )
        out.append(f"{part_set.Name} ({lists})")
    return "; ".join(out)


def _part_info(part: UObject) -> PartInfo:
    info = PartInfo()
    try:
        info.dependencies = frozenset(
            path_of(x).lower() for x in part.Dependencies if x is not None
        )
        info.excluders = frozenset(path_of(x).lower() for x in part.Excluders if x is not None)
    except AttributeError as ex:
        logging.dev_warning(f"[Loot Level Editor] couldn't read the rules for {part}: {ex}")
    try:
        titles = [x for x in part.TitlePartList if x is not None]
        info.title = str(titles[0].PartName).strip() if titles else ""
    except AttributeError:
        pass
    return info


def _has_weight(entry: Any) -> bool:
    try:
        weight = entry.Weight
        return weight.BaseValueScale != 0 and (
            weight.BaseValueConstant != 0
            or weight.BaseValueAttribute is not None
            or weight.AttributeInitializer is not None
            or weight.DataTableValue.DataTable is not None
        )
    except AttributeError:
        return True


def _obtainable(entries: list[Any]) -> list[UObject | None]:
    """Gets each part in a list, leaving out any which the game gives no chance of getting."""
    usable = [x for x in entries if _has_weight(x)]
    # If nothing has a weight, then it doesn't use them
    return [x.PartData for x in usable or entries]


def read_catalog(balance: UObject, category: str, item: ItemData) -> Catalog:
    """Gets everything the game allows on an item, including any changes from hotfixes."""
    info: dict[str, PartInfo] = {}

    def add(part: UObject | None, part_category: str) -> str | None:
        if part is None:
            return ""
        path = path_of(part)
        if not is_known(part_category, path):
            logging.dev_warning(f"[Loot Level Editor] skipping {path}, it can't be saved")
            return None
        if path.lower() not in info:
            info[path.lower()] = _part_info(part)
        return path

    all_parts = list(balance.RuntimePartList.AllParts)
    slots: list[Slot] = []
    is_weapon = category not in GEAR_CATEGORIES
    for idx, toc in enumerate(balance.RuntimePartList.PartTypeTOC):
        start, count = max(int(toc.StartIndex), 0), int(toc.NumParts)
        rules = _rules_for(balance, idx)
        entries = all_parts[start : start + count]
        found = _obtainable(entries) if rules.uses_weights else [x.PartData for x in entries]
        # Some lists have parts in them, but are set to never pick any
        options = [add(x, category) for x in found] if rules.max_count > 0 else []
        slots.append(
            Slot(
                [x for x in options if x is not None],
                rules.min_count,
                max(rules.max_count, 1),
                # Class mods stack skills, and shields stack augments
                can_repeat=rules.max_count > 1,
            ),
        )
    if not any(slot.options for slot in slots):
        raise RuntimeError("the game doesn't list any parts for it")

    # The item's own parts might not be in the lists
    for path in item.parts:
        info.setdefault(path.lower(), PartInfo())

    # Ignore the weights on these. The game's stopped some from dropping over the years, and only drops
    # others during an event, but they're all still legit.
    generics = [
        path
        for x in balance.RuntimeGenericPartList.PartList
        if (path := add(x.PartData, GENERICS)) and not RE_MAYHEM.search(path)
    ]
    # Not everything can have an anointment
    if generics:
        for part in expansion_parts(category if category in GEAR_CATEGORIES else WEAPONS):
            if path := add(part, GENERICS):
                generics.append(path)
    # There's a second version of each of the event ones, from when it became a permanent toggle. They
    # do the same thing, so there's no point listing both.
    known = {leaf_of(x).lower() for x in generics}
    copies = [
        x
        for x in paths_in(GENERICS)
        if (match := RE_EVENT_COPY.search(x)) and f"gpart_{match.group(1)}".lower() in known
    ]

    manufacturers: list[str] = []
    try:
        manufacturers = [
            path_of(x.ManufacturerData)
            for x in balance.Manufacturers
            if x.ManufacturerData is not None
        ]
    except AttributeError as ex:
        logging.dev_warning(f"[Loot Level Editor] couldn't read the manufacturers: {ex}")

    return Catalog(
        category=category,
        slots=slots,
        info=info,
        anointments=generics,
        unlisted_anointments=copies,
        manufacturers=manufacturers,
        has_mayhem=is_weapon and RE_NO_MAYHEM.search(item.balance) is None,
    )


def find_balance(path: str) -> UObject | None:
    return load_object("InventoryBalanceData", path)


# ---------------------------------------------------------------------------------------------------
# Changing your inventory
# ---------------------------------------------------------------------------------------------------
def same_item(a: ItemData, b: ItemData) -> bool:
    """Checks if two items are the same, ignoring the order of their parts."""

    def key(x: ItemData) -> tuple[Any, ...]:
        return (
            x.balance.lower(),
            x.level,
            Counter(y.lower() for y in x.parts),
            Counter(y.lower() for y in x.generics),
        )

    return key(a) == key(b)


def give_code(code: str, on_done: Callable[[int | None], None]) -> None:
    """
    Creates an item in your backpack.

    Args:
        code: The item's code, without the BL3() around it.
        on_done: Called with the new item's handle, or None if the game didn't add it.
    """
    before = {handle_of(x) for x in _entries()}

    def find_new() -> int | None:
        return next((x for y in _entries() if (x := handle_of(y)) not in before), None)

    get_pc().ServerAddGearToInventory(code, 0)
    wait_for(find_new, on_done, INVENTORY_TIMEOUT)


def replace_gear(
    old: Gear,
    new: ItemData,
    category: str,
    can_use: bool,
    on_done: Callable[[int | None, str], None],
) -> None:
    """
    Swaps an item for a different version of it.

    The new item's always created and checked first, so nothing gets lost if something goes wrong.

    Args:
        old: The item to replace.
        new: What to replace it with.
        category: The category the item's parts are in.
        can_use: If you're a high enough level for the new version.
        on_done: Called when finished, with the handle of the new item, or None if there isn't one,
                 and a message for the user if anything didn't go to plan.
    """
    entry = _entry_with(old.handle)
    state = None if entry is None else state_of(entry.StoredActor)
    if state is None or not same_item(read_item(state), old.item):
        on_done(None, "The item's no longer in your inventory, so nothing was changed.")
        return

    def on_given(handle: int | None) -> None:
        if handle is None:
            on_done(
                None,
                "The game didn't add the new version, so your original was left alone."
                " Is your backpack full?",
            )
            return
        new_entry = _entry_with(handle)
        new_state = None if new_entry is None else state_of(new_entry.StoredActor)
        if new_state is None or not same_item(read_item(new_state), new):
            on_done(
                handle,
                "The new version didn't come out the same as your original, so your original was"
                " left alone. You now have both.",
            )
            return
        skin = read_skin(state)
        apply_skin(skin, handle)

        def after_swap() -> None:
            if old.equipped:
                # Equipping it sets up the weapon from scratch, which takes a moment and loses the skin
                for delay in SKIN_DELAYS:
                    run_later(lambda: apply_skin(skin, handle), delay)
            _remove(old, lambda message: on_done(handle, message))

        _swap_equipped(old, handle, can_use, after_swap)

    give_code(encode(new, category), on_given)


def read_skin(state: UObject) -> UObject | None:
    """Gets the skin on an item, if it has one."""
    # Only weapons have this
    if (current := getattr(state, "CurrentSkinPart", None)) is not None:
        return current
    try:
        skins = [
            x
            for x in state.GetCustomizationPartList()
            if x is not None and "WeaponSkin" in str(x.Class.Name)
        ]
    except AttributeError as ex:
        logging.warning(f"[Loot Level Editor] couldn't read the skin: {ex}")
        return None
    if len(skins) > 1:
        logging.dev_warning(f"[Loot Level Editor] there's more than one skin: {skins}")
    return skins[-1] if skins else None


def apply_skin(skin: UObject | None, handle: int) -> None:
    """Puts a skin onto an item. They're not part of its code."""
    character, entry = get_character(), _entry_with(handle)
    if skin is None or character is None or entry is None:
        return
    try:
        character.GetInventoryComponent().ServerSetEquippedWeaponSkin(entry.Handle, skin)
    except Exception as ex:  # noqa: BLE001
        # It's still unlocked, so you can just put it back on
        logging.warning(f"[Loot Level Editor] couldn't copy the skin: {ex!r}")


def set_marks(handle: int, *, favorite: bool, junk: bool) -> None:
    character, entry = get_character(), _entry_with(handle)
    if character is None or entry is None or not (favorite or junk):
        return
    flags = FLAG_SEEN | (FLAG_FAVORITE if favorite else FLAG_JUNK)
    character.GetInventoryComponent().ServerSetItemUIFlags(
        entry.Handle,
        flags,
        FLAG_SEEN | FLAG_FAVORITE | FLAG_JUNK,
    )


def _slot_holding(actor: UObject) -> Any | None:
    return next((x for x in equipped_slots() if x.EquippedInventory == actor), None)


def _swap_equipped(
    old: Gear,
    handle: int,
    can_use: bool,
    on_done: Callable[[], None],
) -> None:
    """If an item's equipped, equips its new version in its place. Otherwise takes it off."""
    character = get_character()
    old_entry, new_entry = _entry_with(old.handle), _entry_with(handle)
    if not old.equipped or character is None or old_entry is None or new_entry is None:
        on_done()
        return
    old_actor = old_entry.StoredActor
    slot = _slot_holding(old_actor)
    if slot is None:
        logging.warning(f"[Loot Level Editor] couldn't find which slot {old.name} is in")
        on_done()
        return
    slot_data = slot.SlotData

    def is_new_equipped() -> bool | None:
        entry = _entry_with(handle)
        return entry is not None and _slot_holding(entry.StoredActor) is not None or None

    def is_old_off() -> bool | None:
        return None if _address_of(old_actor) in _equipped_actors() else True

    def equip(callback: Callable[[bool | None], None]) -> None:
        if (entry := _entry_with(handle)) is None:
            callback(None)
            return
        character.ServerEquipInventorySlot(slot_data, entry.Handle, False)  # type: ignore
        wait_for(is_new_equipped, callback, EQUIP_TIMEOUT)

    def take_off(callback: Callable[[bool | None], None]) -> None:
        character.ServerUnequipInventorySlot(slot_data)  # type: ignore
        wait_for(is_old_off, callback, EQUIP_TIMEOUT)

    def finish(worked: bool | None) -> None:
        if not worked:
            logging.warning(f"[Loot Level Editor] the game wouldn't re-equip {old.name}")
        # It may still be putting the old weapon away
        wait_for(is_old_off, lambda _: on_done(), EQUIP_TIMEOUT)

    def after_equip(worked: bool | None) -> None:
        if worked:
            finish(True)
        else:
            # Try again with the slot empty
            take_off(lambda _: equip(finish))

    # The slot's trinket belongs to the slot itself, so there's no need to do anything with it
    if can_use:
        equip(after_equip)
    else:
        take_off(lambda _: on_done())


def _remove(gear: Gear, on_done: Callable[[str], None]) -> None:
    """Deletes an item from your inventory."""
    entry = _entry_with(gear.handle)
    character = get_character()
    if entry is None or character is None:
        on_done("")
        return
    if _address_of(entry.StoredActor) in _equipped_actors():
        # It wouldn't come off normally, but dropping it also takes care of that
        _drop_and_destroy(gear, character, entry, on_done)
        return

    character.GetInventoryComponent().ServerRemoveItem(entry.Handle)
    wait_for(
        lambda: None if is_in_inventory(gear) else True,
        lambda removed: on_done("" if removed else KEPT_ORIGINAL),
        INVENTORY_TIMEOUT,
    )


def _drop_and_destroy(
    gear: Gear,
    character: UObject,
    entry: Any,
    on_done: Callable[[str], None],
) -> None:
    game_state = ENGINE.GameViewport.World.GameState
    before = {_address_of(x) for x in game_state.PickupList}

    def find_dropped() -> UObject | None:
        for pickup in game_state.PickupList:
            if pickup is None or _address_of(pickup) in before:
                continue
            state = state_of(pickup)
            # Be very sure it's the right one
            if state is not None and same_item(read_item(state), gear.item):
                return pickup
        return None

    def on_found(pickup: UObject | None) -> None:
        if pickup is not None:
            pickup.K2_DestroyActor_DEPRECATED()
            on_done("")
        elif is_in_inventory(gear):
            on_done(KEPT_ORIGINAL)
        else:
            on_done("Your original item was dropped on the ground next to you.")

    # Mods like My Favorite Mod block dropping favorites, but this one's about to be replaced
    with prevent_hooking_direct_calls():
        character.GetInventoryComponent().ServerDropItem(
            entry.Handle,
            character.K2_GetActorLocation(),
            get_pc().K2_GetActorRotation(),
        )
    wait_for(find_dropped, on_found, INVENTORY_TIMEOUT)
