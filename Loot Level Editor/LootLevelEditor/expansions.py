"""Finds the anointments which get added to items by updates and events, instead of by the item itself."""

from __future__ import annotations

import re

import unrealsdk
from unrealsdk import logging
from unrealsdk.unreal import UObject

CLASS = "InventoryGenericPartExpansionData"

WEAPONS = "Weapons"
# What each of these is called depends on the type of item
TYPE_NAMES = {
    WEAPONS: "Weapons",
    "BPInvPart_Shield_C": "Shields",
    "BPInvPart_GrenadeMod_C": "Grenades",
}
RE_TYPE = re.compile(r"_(Weapons|Shields|Grenades)(_|$)", re.IGNORECASE)

# The game's other expansions don't add anything
KNOWN = (
    "/Game/PatchDLC/Raid1/Gear/_GearExtension/GParts/GPartExpansion_{0}_Raid1",
    "/Game/PatchDLC/Event2/Gear/_Design/_GearExtension/GParts/GPartExpansion_{0}_Event2",
    "/Game/PatchDLC/BloodyHarvest/Gear/_Design/_GearExtension/GParts/GPartExpansion_{0}_BloodyHarvest",
)
KNOWN_WEAPONS = ("/Game/PatchDLC/Ixora/Gear/_GearExtension/GParts/GPartExpansion_{0}_Ixora",)


def load_object(cls: str, path: str) -> UObject | None:
    """Finds an object, loading it if nothing's used it yet."""
    package = path.split(".", 1)[0]
    if "." not in path:
        path = f"{path}.{path.rsplit('/', 1)[-1]}"
    for attempt in range(2):
        if attempt == 1:
            try:
                unrealsdk.load_package(package)
            except Exception as ex:  # noqa: BLE001
                logging.dev_warning(f"[Loot Level Editor] couldn't load {path}: {ex!r}")
                return None
        try:
            return unrealsdk.find_object(cls, path)
        except ValueError:
            continue
    return None


def expansion_parts(category: str) -> list[UObject]:
    """
    Gets every extra anointment for a type of item.

    Args:
        category: The category the item's parts are in, or WEAPONS.
    """
    name = TYPE_NAMES.get(category)
    if name is None:
        return []
    paths = (*KNOWN, *(KNOWN_WEAPONS if category == WEAPONS else ()))
    found = [x for path in paths if (x := load_object(CLASS, path.format(name))) is not None]
    if len(found) < len(paths):
        logging.warning(
            f"[Loot Level Editor] only found {len(found)} of {len(paths)} lists of extra anointments",
        )
    # There might be some we don't know about
    for expansion in unrealsdk.find_all(CLASS, exact=False):
        match = RE_TYPE.search(expansion.Name)
        if match and match.group(1).lower() == name.lower() and expansion not in found:
            found.append(expansion)
    return [
        entry.PartData
        for x in found
        for entry in x.GenericParts.Parts
        if entry.PartData is not None
    ]
