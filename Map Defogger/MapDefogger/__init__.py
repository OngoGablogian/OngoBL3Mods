from typing import Any

import unrealsdk
from mods_base import build_mod, hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

ZONE_MAP_GLOBALS = "/Game/GameData/ZoneMap/ZoneMapGlobals.ZoneMapGlobals"

# Same properties and value as Novenic's hotfix
UNFOG_VALUE = 999999999999.9
UNFOG_PROPERTIES = (
    "PlayerUnfogRadius",
    "VehicleUnfogRadius",
    "DefaultUnfogHeight",
    "DefaultVehicleUnfogHeight",
)

# The game's own values, so they can be put back when the mod is disabled
original_values: dict[str, float] = {}


def find_globals() -> UObject | None:
    try:
        # This also matches subclasses, so there's no need to name the exact class
        return unrealsdk.find_object("Object", ZONE_MAP_GLOBALS)
    except ValueError:
        return None


def apply_unfog() -> bool:
    # Look the object up each time rather than holding a reference which could go stale
    if (zone_map := find_globals()) is None:
        return False

    for prop in UNFOG_PROPERTIES:
        # Only the first value seen is kept, so reapplying never overwrites the real original
        original_values.setdefault(prop, getattr(zone_map, prop))
        setattr(zone_map, prop, UNFOG_VALUE)
    return True


# If the mod is enabled automatically during startup, the object may not be loaded yet. The hotfix
# was applied at the main menu, so apply it there too.
@hook("/Script/OakGame.GFxFrontendMenu:OnMenuStackChanged", Type.POST)
def on_main_menu(_1: UObject, _2: WrappedStruct, _3: Any, _4: BoundFunction) -> None:
    if not apply_unfog():
        logging.error(f"[Map Defogger] Couldn't find {ZONE_MAP_GLOBALS}")


@hook("/Script/OakGame.OakPlayerController:OnLevelChanged", Type.POST)
def on_level_changed(_1: UObject, _2: WrappedStruct, _3: Any, _4: BoundFunction) -> None:
    apply_unfog()


def on_enable() -> None:
    apply_unfog()


def on_disable() -> None:
    if (zone_map := find_globals()) is None:
        return
    for prop, value in original_values.items():
        setattr(zone_map, prop, value)


build_mod()
