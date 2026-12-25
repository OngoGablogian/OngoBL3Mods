"""
Works out if the game could have created an item itself.

This only deals with the names of parts, and doesn't touch the game at all.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from .serials import ItemData

NONE_LABEL = "None"
MAX_LEVEL = 72
UNLISTED = -1

RE_MAYHEM = re.compile(r"\.Part_WeaponMayhemLevel_(\d+)$", re.IGNORECASE)

# What to call a slot, based on the parts which go in it. The first match wins.
SLOT_LABELS = tuple(
    (re.compile(pattern, re.IGNORECASE), label)
    for pattern, label in (
        (r"_Material|_Mat_|_Mat\d*$", "Material"),
        # Class mods
        (r"_Character_", "Character"),
        (r"_Stat_Primary", "Primary Stat"),
        (r"_Stat_Secondary", "Secondary Stat"),
        (r"_Skill_", "Skill"),
        (r"_Rarity", "Rarity"),
        (r"^ClassMod_Part_Mod_|^ClassMod_Part_\w+_Unique|^(Part_)?CM_", "Class Mod"),
        # Artifacts
        (r"^Artifact_Part_Ability", "Ability"),
        (r"^Artifact_Part_Stat", "Stat"),
        # Shields and grenade mods
        (r"_Manufacturer_", "Manufacturer Part"),
        (r"^GM_Part_Behavior", "Behavior"),
        (r"^Part_GM_Aug|^GM_Part_Aug", "Unique Effect"),
        (r"_Aug_|_Aug$", "Augment"),
        # Weapons
        (r"Second", "Secondary Element"),
        (r"_Ele\w*_Prim|ElemPrimary", "Primary Element"),
        (r"_Ele(ment(al)?|m)?(_|$)", "Element"),
        (r"Under_?barrel_\w+_[A-D](_|$)", "Underbarrel Accessory"),
        (r"Under_?barrel", "Underbarrel"),
        (r"_Barrel_\w+_[A-D](_|$)", "Barrel Accessory"),
        (r"_Barrel", "Barrel"),
        (r"_Body_[A-D](_|$)", "Body Accessory"),
        (r"_Body", "Body"),
        (r"_Fore_?grip", "Foregrip"),
        (r"_Trigger", "Trigger"),
        (r"_Grip_\w+_[A-D](_|$)|_Grip_?Mod", "Grip Accessory"),
        (r"_Grip", "Grip"),
        (r"_Stock_?Mod|_Stock_\w+_[A-D](_|$)", "Stock Accessory"),
        (r"_Stock", "Stock"),
        (r"_Mag(azine)?_\w+_[A-D](_|$)", "Magazine Accessory"),
        (r"_Mag", "Magazine"),
        (r"_Acc(_|$)", "Accessory"),
        (r"_Scope_?Mount", "Sight Mount"),
        (r"_Scope_\w+_[A-D](_|$)", "Sight Accessory"),
        (r"Scope|Sight", "Sight"),
        (r"_Rail", "Rail"),
        (r"_Tracker", "Tracker"),
        (r"_Firing_?Mode|_(Auto|Burst|Single)(_|$)", "Fire Mode"),
        (r"_Type_?Mod", "Type Accessory"),
        (r"_(Bolt|Hammer|Starter|Exhaust|Foot|Accessory|Shield|Pump)", None),
    )
)

RE_PART_WORD = re.compile(r"Part_[A-Za-z]+_[A-Za-z]+_([A-Za-z]{3,})(?=_|$)")


def leaf_of(path: str) -> str:
    return path.rsplit(".", 1)[-1] if path else NONE_LABEL


def _natural_key(text: str) -> tuple[tuple[int, int, str], ...]:
    """Sorts numbers in text by value, so 10 comes after 9."""
    return tuple(
        (0, int(x), "") if x.isdigit() else (1, 0, x.lower()) for x in re.split(r"(\d+)", text) if x
    )


def _kind_of(path: str) -> str | None:
    leaf = leaf_of(path)
    for pattern, label in SLOT_LABELS:
        if (match := pattern.search(leaf)) is not None:
            return label or match.group(1).title()
    return None


def _word_of(path: str) -> str | None:
    """Gets the word describing a part: Part_PS_ATL_Radar_01 -> Radar."""
    match = RE_PART_WORD.match(leaf_of(path))
    return None if match is None else match.group(1).title()


@dataclass
class PartInfo:
    """What the game says about a part."""

    # The part needs at least one of these
    dependencies: frozenset[str] = frozenset()
    # The part can't go with any of these
    excluders: frozenset[str] = frozenset()
    # The name it gives the item, if any
    title: str = ""


@dataclass
class Slot:
    """A type of part, as grouped by the game."""

    options: list[str]
    min_count: int = 0
    max_count: int = 1
    # If the same part can be used as many times as it's listed. Class mods list the same skill once
    # for each point you can get in it.
    can_repeat: bool = False
    label: str = ""
    # The label, before it's been changed to make it unique
    kind: str = field(default="", init=False)

    def __post_init__(self) -> None:
        listed = Counter(x.lower() for x in self.options)
        self._limits = {x: y if self.can_repeat else 1 for x, y in listed.items()}
        self.options = sorted(
            {x.lower(): x for x in self.options}.values(),
            key=lambda x: _natural_key(leaf_of(x)) if x else (),
        )
        if not self.label:
            kinds = Counter(kind for x in self.options if x and (kind := _kind_of(x)))
            if not kinds:
                # Ignore one-offs, those are normally the item's name
                kinds = Counter(word for x in self.options if x and (word := _word_of(x)))
                kinds = Counter({k: v for k, v in kinds.items() if v > 1})
            self.label = kinds.most_common(1)[0][0] if kinds else ""
        self.kind = self.label

    def limit_of(self, path: str) -> int:
        """Gets how many times a part can be used in this slot."""
        return self._limits.get(path.lower(), 0)


@dataclass
class Catalog:
    """Everything the game allows on a specific item."""

    category: str
    slots: list[Slot]
    # Indexed by the lowercase path
    info: Mapping[str, PartInfo] = field(default_factory=dict)
    anointments: list[str] = field(default_factory=list)
    manufacturers: list[str] = field(default_factory=list)
    max_level: int = MAX_LEVEL
    has_mayhem: bool = False
    # Ones which are fine to have, but aren't worth offering
    unlisted_anointments: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.anointments = sorted(
            {x.lower(): x for x in self.anointments if x and not RE_MAYHEM.search(x)}.values(),
            key=lambda x: _natural_key(leaf_of(x)),
        )
        # Make sure every slot has a unique name
        totals = Counter(x.label for x in self.slots if x.label)
        seen: Counter[str] = Counter()
        for idx, slot in enumerate(self.slots, start=1):
            if not slot.label:
                slot.label = f"Part {idx}"
            elif totals[slot.label] > 1:
                seen[slot.label] += 1
                if seen[slot.label] > 1:
                    slot.label += f" (Slot {seen[slot.label]})"

    def info_for(self, path: str) -> PartInfo:
        return self.info.get(path.lower(), PartInfo())

    def name_of(self, path: str) -> str:
        """Gets the name to show for a part."""
        name = re.sub(
            r"^(Part|GPart|GM_Part|ClassMod_Part|Artifact_Part|Shield_Part)_", "", leaf_of(path)
        )
        title = self.info_for(path).title if path else ""
        return f"{name} ({title})" if title else name


@dataclass(eq=False)
class _Token:
    """A single part on the item."""

    slot: int
    path: str


class Checker:
    """Checks an item against what the game allows."""

    def __init__(self, item: ItemData, catalog: Catalog) -> None:
        self.catalog = catalog
        self.level = item.level
        self.manufacturer = item.manufacturer
        self.generics = item.generics
        self._tokens = [_Token(UNLISTED, x) for x in item.parts]
        self._assign_slots(self._tokens)

    def _assign_slots(self, tokens: list[_Token]) -> None:
        """
        Works out which slot each part came from, since items just store a flat list of them.
        """
        slots = self.catalog.slots
        used: Counter[int] = Counter()

        def assign(token: _Token, matches: list[int]) -> None:
            if matches:
                token.slot = next((x for x in matches if used[x] < slots[x].max_count), matches[0])
                used[token.slot] += 1

        listed = [{x.lower() for x in slot.options} for slot in slots]
        for token in tokens:
            assign(token, [i for i, x in enumerate(listed) if token.path.lower() in x])
        # Anything left isn't normally possible on this item, go by name instead
        for token in tokens:
            if token.slot == UNLISTED and (kind := _kind_of(token.path)) is not None:
                assign(
                    token,
                    [i for i, x in enumerate(slots) if x.kind == kind and used[i] < x.max_count],
                )

    def _in_slot(self, slot: int) -> list[_Token]:
        return [x for x in self._tokens if x.slot == slot]

    def _is_valid(self, path: str, ignore: _Token | None) -> bool:
        """Checks if the game would allow a part, given all the others on the item."""
        if not path:
            return True
        info = self.catalog.info_for(path)
        others = {x.path.lower() for x in self._tokens if x is not ignore}
        return (not info.dependencies or not info.dependencies.isdisjoint(others)) and (
            info.excluders.isdisjoint(others)
        )

    def problems(self) -> list[str]:
        """Gets each reason why the game would never create this item itself."""
        out: list[str] = []
        name_of = self.catalog.name_of
        for idx, slot in enumerate(self.catalog.slots):
            paths = [x.path for x in self._in_slot(idx)]
            if len(paths) > slot.max_count:
                out.append(f"Too many {slot.label} parts ({len(paths)})")
            if len(paths) < slot.min_count and "" not in slot.options:
                used = Counter(x.lower() for x in paths)
                if any(
                    self._is_valid(x, None) and used[x.lower()] < slot.limit_of(x)
                    for x in slot.options
                ):
                    out.append(f"Not enough {slot.label} parts")
            for path, count in Counter(paths).items():
                limit = slot.limit_of(path)
                if limit == 0:
                    out.append(f"{name_of(path)} isn't available")
                elif count > limit:
                    out.append(f"{name_of(path)} is used {count} times")
        out += [f"{name_of(x.path)} isn't available" for x in self._tokens if x.slot == UNLISTED]
        out += [
            f"{name_of(x.path)} doesn't go with the other parts"
            for x in self._tokens
            if x.slot != UNLISTED and not self._is_valid(x.path, x)
        ]

        allowed = {
            x.lower() for x in (*self.catalog.anointments, *self.catalog.unlisted_anointments)
        }
        mayhem = [x for x in self.generics if RE_MAYHEM.search(x)]
        anointments = [x for x in self.generics if not RE_MAYHEM.search(x)]
        if len(anointments) > 1:
            out.append(f"It has {len(anointments)} anointments")
        out += [f"{name_of(x)} isn't available" for x in anointments if x.lower() not in allowed]
        if len(mayhem) > 1 or (mayhem and not self.catalog.has_mayhem):
            out.append("It can't have that mayhem level")

        if not 1 <= self.level <= self.catalog.max_level:
            out.append(f"Level {self.level} isn't possible")
        manufacturers = {x.lower() for x in self.catalog.manufacturers}
        if manufacturers and self.manufacturer.lower() not in manufacturers:
            out.append(f"{leaf_of(self.manufacturer)} doesn't make it")
        return out
