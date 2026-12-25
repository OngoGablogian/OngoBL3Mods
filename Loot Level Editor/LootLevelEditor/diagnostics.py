"""
Writes out how the game's inventory menu is put together.

There's no public documentation for this, so this is how to find out if there's a way to add to the
game's own prompts, or to re-equip items.
"""

from __future__ import annotations

import re
from argparse import Namespace
from collections.abc import Iterator
from typing import Any

import unrealsdk
from mods_base import MODS_DIR, command, get_pc
from unrealsdk import logging
from unrealsdk.unreal import UObject, UStruct

from .inventory import get_character
from .selection import get_inventory_menu, get_menus
from .ticks import run_later, wait_for

DUMP_DELAY = 3.0
DUMP_TIMEOUT = 120.0
DUMP_FILE = MODS_DIR / "loot_level_editor_dump.txt"

RE_CLASSES = re.compile(
    r"^GFxObject$|^GFxMoviePlayer$|^SwfMovie$|^GbxGFx|^GbxMenu|GbxTextField|Hint|Prompt|FooterBar|InventoryMenu|EquippedInventory|StatusMenu|Backpack|InventoryItemWidget|FocusManager"
    r"|EchoMenu|ItemCard|DialogBox",
    re.IGNORECASE,
)
RE_SOUNDS = re.compile(r"UI|Menu", re.IGNORECASE)
RE_STRUCTS = re.compile(
    r"^GbxGFx|^GbxMenu|^GbxScrolling|^SwfMovie|^GFx|Hint|Prompt|InventoryMenu",
    re.IGNORECASE,
)


def _describe_type(prop: Any) -> str:
    kind = str(prop.Class.Name).removesuffix("Property")
    for name in ("PropertyClass", "Struct", "Enum", "Inner"):
        try:
            inner = getattr(prop, name)
        except AttributeError:
            continue
        if inner is not None:
            return f"{kind}<{_describe_type(inner) if name == 'Inner' else inner.Name}>"
    return kind


def _describe_struct(struct: UStruct) -> Iterator[str]:
    parent = struct.SuperField
    yield f"{struct._path_name()} : {None if parent is None else parent.Name}"
    field: Any = struct.Children
    while field is not None:
        if field.Class.Name.endswith("Property"):
            yield f"    {_describe_type(field)} {field.Name}"
        elif field.Class.Name in ("Function", "DelegateFunction"):
            args = ", ".join(f"{_describe_type(x)} {x.Name}" for x in field._properties())
            yield f"    {field.Name}({args}) [{field.FunctionFlags:#x}]"
        field = field.Next


def _describe_values(name: str, holder: Any, struct: UStruct) -> Iterator[str]:
    yield f"{name}:"
    for prop in struct._properties():
        try:
            yield f"    {prop.Name} = {getattr(holder, prop.Name)}"
        except Exception as ex:  # noqa: BLE001
            yield f"    {prop.Name} = <{ex!r}>"


def _matching(kinds: tuple[str, ...], pattern: re.Pattern[str]) -> list[UObject]:
    found = [
        x for kind in kinds for x in unrealsdk.find_all(kind, exact=True) if pattern.search(x.Name)
    ]
    return sorted(found, key=lambda x: x._path_name())


def _dump() -> Iterator[str]:
    character = get_character()
    if character is not None:
        items = list(character.GetInventoryComponent().InventoryList.Items)
        yield f"==== {len(items)} inventory entries ===="
        for idx, entry in enumerate(items[:8]):
            yield from _describe_values(f"Entry {idx}", entry, entry._type)
    yield "==== Menu stack ===="
    stack = get_pc().MenuStack
    yield from _describe_values("Menu stack", stack, stack.Class)
    for menu in get_menus():
        yield from _describe_values(str(menu), menu, menu.Class)
        for name in ("HintBar", "HintBarContainer", "BackpackNextHintClip", "HeaderTextClip"):
            if (obj := getattr(menu, name, None)) is not None:
                yield from _describe_values(f"{menu.Name}.{name}", obj, obj.Class)
    yield "==== Backpack ===="
    menu = get_inventory_menu()
    if menu is not None:
        for name in ("LargeBackpackWidget", "SmallBackpackWidget"):
            backpack = getattr(menu, name)
            yield f"{name}: items {[int(x.ItemHandle.Handle) for x in backpack.Items]}"
            if (grid := backpack.GridWidget) is not None:
                yield f"    selected {grid.SelectedIndex}"
                yield f"    cells {[None if (y := x.Cell) is None else y.ListIndex for x in grid.AllCells]}"
    yield "==== Sounds ===="
    for sound in unrealsdk.find_all("WwiseEvent", exact=False):
        if RE_SOUNDS.search(path := sound._path_name()):
            yield path
    yield "==== Menu types ===="
    for data in unrealsdk.find_all("GbxMenuData", exact=False):
        yield str(data)
    yield "==== Live objects ===="
    seen: set[str] = set()
    holders = [stack, get_pc()]
    holders += [x.MenuObject for x in stack.MenuStack if x is not None]
    if character is not None:
        holders += [character, character.EquippedInventory, character.ActiveWeapons]
    for holder in holders:
        # Some of these may be structs rather than objects
        struct = getattr(holder, "_type", None) or getattr(holder, "Class", None)
        for parent in () if struct is None else struct._superfields():
            path = parent._path_name()
            if path not in seen and path.startswith(("/Script/Oak", "/Script/Gbx")):
                seen.add(path)
                yield from _describe_struct(parent)
    yield "==== Structs ===="
    for struct in _matching(("ScriptStruct",), RE_STRUCTS):
        yield from _describe_struct(struct)
    yield "==== Classes ===="
    for cls in _matching(("Class", "BlueprintGeneratedClass"), RE_CLASSES):
        yield from _describe_struct(cls)


def _write() -> None:
    with DUMP_FILE.open("w", encoding="utf-8") as file:
        try:
            for line in _dump():
                file.write(line + "\n")
        except Exception as ex:  # noqa: BLE001
            file.write(f"STOPPED EARLY: {ex!r}\n")
            logging.error(f"[Loot Level Editor] the dump stopped early: {ex!r}")
    logging.info(f"[Loot Level Editor] wrote {DUMP_FILE}")


@command(
    "loot_level_editor_dump",
    description="Writes info on the game's inventory menu to a file, next time you open it.",
)
def dump_command(_: Namespace) -> None:
    def on_open(menu: UObject | None) -> None:
        if menu is None:
            logging.error("[Loot Level Editor] you didn't open your inventory, nothing was written")
        else:
            # Let it finish showing up
            run_later(_write, DUMP_DELAY)

    logging.info("[Loot Level Editor] now open your inventory, and highlight an item")
    wait_for(get_inventory_menu, on_open, DUMP_TIMEOUT)
