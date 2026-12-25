"""Gets the game's own icons for keys and buttons."""

from __future__ import annotations

from dataclasses import dataclass

import unrealsdk
from mods_base import get_pc
from unrealsdk import logging
from unrealsdk.unreal import UObject

GLYPH_MAP = "/Game/UI/_Shared/_Design/OakInputToGlyphMap.OakInputToGlyphMap"

KEYBOARD = "KeyboardMouseGlyphBrush"
XBOX = "XboxOneGlyphBrush"
GENERIC = "GenericGamepadGlyphBrush"
# What the game calls each type of controller in its settings
CONTROLLERS = {
    "PS": "PS4GlyphBrush",
    "Playstation": "PS4GlyphBrush",
    "Switch": "SwitchProGlyphBrush",
    "Stadia": "StadiaGlyphBrush",
}


@dataclass
class Glyph:
    texture: UObject
    # How wide it is, compared to its height
    aspect: float


_cache: dict[tuple[str, str], Glyph | None] = {}


def _get_style(key: str) -> str:
    if not key.startswith("Gamepad_"):
        return KEYBOARD
    mode = getattr(get_pc(), "CachedGlyphMode", None)
    name = str(getattr(mode, "name", mode)).lower()
    return next((v for k, v in CONTROLLERS.items() if k.lower() in name), XBOX)


def _find(key: str, style: str) -> Glyph | None:
    for entry in unrealsdk.find_object("GbxInputToGlyphMap", GLYPH_MAP).InputMap:
        if str(entry.Key.KeyName) != key:
            continue
        for field in (style, *(() if style == KEYBOARD else (XBOX, GENERIC))):
            brush = getattr(entry, field)
            if (texture := brush.ResourceObject) is None:
                continue
            width, height = float(brush.ImageSize.X), float(brush.ImageSize.Y)
            logging.dev_warning(
                f"[Loot Level Editor] icon for {key}: {texture}, {width:g}x{height:g}",
            )
            return Glyph(texture, width / height if width > 0 and height > 0 else 1)
    logging.dev_warning(f"[Loot Level Editor] the game doesn't have an icon for {key}")
    return None


def get_glyph(key: str) -> Glyph | None:
    """Gets the icon for a key, or None if the game doesn't have one."""
    index = (key, _get_style(key))
    if index not in _cache:
        try:
            _cache[index] = _find(*index)
        except Exception as ex:  # noqa: BLE001
            logging.warning(f"[Loot Level Editor] couldn't get the icon for {key}: {ex!r}")
            _cache[index] = None
    return _cache[index]


def forget_glyph(key: str) -> None:
    """Stops using the icon for a key, if it turns out it can't be drawn."""
    _cache[key, _get_style(key)] = None
