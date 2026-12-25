"""
Converts items to and from the BL3(...) codes which save editors use.

These are the game's own item serial numbers, base64 encoded. This doesn't touch the game at all.

The format, and the files in the data folder, are from apocalyptech's bl3-cli-saveedit
(https://github.com/apocalyptech/bl3-cli-saveedit), Copyright (c) 2020-2021 CJ Kucera, under the zlib
license. This is an altered version, not the original software. The database itself was originally
dumped by gibbed.
"""

from __future__ import annotations

import base64
import binascii
import functools
import json
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mods_base import open_in_mod_dir

BALANCES = "InventoryBalanceData"
INVENTORY_DATA = "InventoryData"
MANUFACTURERS = "ManufacturerData"
GENERICS = "InventoryGenericPartData"

# Version 4 only adds how many times the anointment's been rerolled, which there's no known way to
# read in game. The game accepts both.
WRITE_FORMAT = 3
READ_FORMATS = (3, 4)

HEADER_MAGIC = 128
LEVEL_BITS = 7
PART_COUNT_BITS = 6
GENERIC_COUNT_BITS = 4

MAX_PARTS = (1 << PART_COUNT_BITS) - 1
MAX_GENERICS = (1 << GENERIC_COUNT_BITS) - 1

RE_CODE = re.compile(r"\bBL3\(\s*([A-Za-z0-9+/=\s]+?)\s*\)", re.IGNORECASE)
# A code on its own, without the BL3() around it. These always start with the format version.
RE_BARE_CODE = re.compile(r"\s*\(?\s*((?:A[w-z0-9+/]|B[A-P])[A-Za-z0-9+/=\s]{18,}?)\s*\)?\s*")


class CodeError(Exception):
    """Something's wrong with an item code. The message is safe to show the user."""


@dataclass(frozen=True)
class ItemData:
    """Everything which defines an item. All objects are stored as their full path name."""

    balance: str
    inventory_data: str
    manufacturer: str
    level: int
    parts: tuple[str, ...]
    # Anointments and mayhem levels
    generics: tuple[str, ...] = ()
    # Nobody knows what these are for, just keep them as they were
    additional: tuple[int, ...] = field(default=())


# ---------------------------------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------------------------------
def _load_json(name: str) -> Any:
    with open_in_mod_dir(Path(__file__).parent / "data" / name, binary=True) as file:
        return json.loads(file.read())


@functools.cache
def _database() -> dict[str, Any]:
    return _load_json("serial_db.json")


@functools.cache
def _balance_categories() -> dict[str, str]:
    return _load_json("balance_keys.json")


@functools.cache
def _latest_version() -> int:
    return max(x["version"] for category in _database().values() for x in category["versions"])


@functools.cache
def _indexes(category: str) -> dict[str, int]:
    """Maps each object to its index. Index 0 is reserved to mean None."""
    out: dict[str, int] = {}
    for idx, path in enumerate(_database()[category]["assets"], start=1):
        out.setdefault(path.lower(), idx)
    return out


def _bits_for(category: str, version: int) -> int:
    versions = _database()[category]["versions"]
    bits = versions[0]["bits"]
    for entry in versions:
        if entry["version"] > version:
            break
        bits = entry["bits"]
    return bits


def category_of(balance: str) -> str | None:
    """Gets what category an item's parts are in, or None if it's not something we support."""
    category = _balance_categories().get(balance.lower())
    return category if category in _database() else None


def paths_in(category: str) -> list[str]:
    """Gets every object in a category."""
    return list(_database()[category]["assets"])


def is_known(category: str, path: str) -> bool:
    """Checks if an object can be stored in a code."""
    return category in _database() and path.lower() in _indexes(category)


def _index_of(category: str, path: str) -> int:
    try:
        return _indexes(category)[path.lower()]
    except KeyError:
        name = path.rsplit(".", 1)[-1] or "an empty part"
        raise CodeError(f"{name} can't be saved in an item code, it might be from a mod.") from None


def _path_at(category: str, idx: int) -> str:
    assets = _database()[category]["assets"]
    if not 1 <= idx <= len(assets):
        raise CodeError("The code has a part which isn't in the game.")
    return assets[idx - 1]


# ---------------------------------------------------------------------------------------------------
# Bit packing
# ---------------------------------------------------------------------------------------------------
class _BitReader:
    def __init__(self, data: bytes) -> None:
        self._value = int.from_bytes(data, "little")
        self.remaining = len(data) * 8

    def read(self, bits: int) -> int:
        if bits > self.remaining:
            raise CodeError("The code is cut short.")
        out = self._value & ((1 << bits) - 1)
        self._value >>= bits
        self.remaining -= bits
        return out

    def rest_is_padding(self) -> bool:
        return self.remaining < 8 and self._value == 0


class _BitWriter:
    def __init__(self) -> None:
        self._value = 0
        self._size = 0

    def write(self, value: int, bits: int) -> None:
        if not 0 <= value < (1 << bits):
            raise CodeError(f"{value} is too large for an item code.")
        self._value |= value << self._size
        self._size += bits

    def to_bytes(self) -> bytes:
        return self._value.to_bytes((self._size + 7) // 8, "little")


# ---------------------------------------------------------------------------------------------------
# Obfuscation
# ---------------------------------------------------------------------------------------------------
def _xor(data: bytes, seed: int) -> bytes:
    if seed == 0:
        return data
    xor = (seed >> 5) & 0xFFFFFFFF
    out = bytearray()
    for byte in data:
        xor = (xor * 0x10A860C1) % 0xFFFFFFFB
        out.append((byte ^ xor) & 0xFF)
    return bytes(out)


def _checksum(header: bytes, payload: bytes) -> bytes:
    crc = binascii.crc32(header + b"\xff\xff" + payload)
    return struct.pack(">H", ((crc >> 16) ^ crc) & 0xFFFF)


def _unwrap(serial: bytes) -> tuple[int, bytes]:
    """Gets the format version and payload out of a serial."""
    if len(serial) < 8 or serial[0] not in READ_FORMATS:
        raise CodeError("That's not a Borderlands 3 item code.")
    header = serial[:5]
    (seed,) = struct.unpack(">i", header[1:])
    data = _xor(serial[5:], seed)
    steps = (seed & 0x1F) % len(data)
    if steps:
        data = data[-steps:] + data[:-steps]
    if data[:2] != _checksum(header, data[2:]):
        raise CodeError("The code is corrupt, make sure you copied all of it.")
    return serial[0], data[2:]


def _wrap(payload: bytes) -> bytes:
    # A seed of 0 means it's not obfuscated, which the game's fine with
    header = struct.pack(">Bi", WRITE_FORMAT, 0)
    return header + _checksum(header, payload) + payload


# ---------------------------------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------------------------------
def encode(item: ItemData, category: str) -> str:
    """
    Converts an item to base64, without the BL3() around it, as the game expects.

    Args:
        item: The item to convert.
        category: The category the item's parts are in.
    """
    if len(item.parts) > MAX_PARTS or len(item.generics) > MAX_GENERICS:
        raise CodeError("The item has too many parts for an item code.")
    version = _latest_version()
    writer = _BitWriter()
    writer.write(HEADER_MAGIC, 8)
    writer.write(version, 7)
    for name, path in (
        (BALANCES, item.balance),
        (INVENTORY_DATA, item.inventory_data),
        (MANUFACTURERS, item.manufacturer),
    ):
        writer.write(_index_of(name, path), _bits_for(name, version))
    writer.write(item.level, LEVEL_BITS)

    for name, paths, count_bits in (
        (category, item.parts, PART_COUNT_BITS),
        (GENERICS, item.generics, GENERIC_COUNT_BITS),
    ):
        writer.write(len(paths), count_bits)
        for path in paths:
            writer.write(_index_of(name, path), _bits_for(name, version))

    writer.write(len(item.additional), 8)
    for value in item.additional:
        writer.write(value, 8)
    # The number of customization parts. Skins and trinkets used to go here, but are now stored
    # elsewhere in the save.
    writer.write(0, 4)
    return base64.b64encode(_wrap(writer.to_bytes())).decode("ascii")


def decode(code: str) -> tuple[ItemData, str]:
    """
    Reads an item back out of its base64.

    Returns:
        A tuple of the item, and the category its parts are in.
    """
    try:
        serial = base64.b64decode("".join(code.split()), validate=True)
    except (binascii.Error, ValueError):
        raise CodeError("The code is corrupt, make sure you copied all of it.") from None
    fmt, payload = _unwrap(serial)

    reader = _BitReader(payload)
    if reader.read(8) != HEADER_MAGIC:
        raise CodeError("That's not a Borderlands 3 item code.")
    version = reader.read(7)
    if version > _latest_version():
        raise CodeError("The code is from a newer version of the game.")

    balance, inventory_data, manufacturer = (
        _path_at(name, reader.read(_bits_for(name, version)))
        for name in (BALANCES, INVENTORY_DATA, MANUFACTURERS)
    )
    level = reader.read(LEVEL_BITS)

    category = category_of(balance)
    if category is None or not category.startswith("BPInvPart_") or "Customization" in category:
        raise CodeError(
            "Only weapons, shields, grenade mods, class mods and artifacts are supported.",
        )

    parts, generics = (
        tuple(
            _path_at(name, reader.read(_bits_for(name, version)))
            for _ in range(reader.read(count_bits))
        )
        for name, count_bits in ((category, PART_COUNT_BITS), (GENERICS, GENERIC_COUNT_BITS))
    )
    additional = tuple(reader.read(8) for _ in range(reader.read(8)))
    if reader.read(4) != 0:
        raise CodeError("The code has customizations in it, which aren't supported.")
    if fmt >= 4:
        reader.read(8)  # Times rerolled
    if not reader.rest_is_padding():
        raise CodeError("The code has unknown data on the end.")

    return ItemData(
        balance, inventory_data, manufacturer, level, parts, generics, additional
    ), category


def find_code(text: str) -> str:
    """Finds the base64 of the item code in some text, e.g. what's in the clipboard."""
    codes = RE_CODE.findall(text)
    if not codes and (bare := RE_BARE_CODE.fullmatch(text)) is not None:
        codes = [bare[1]]
    if not codes:
        raise CodeError("Your clipboard doesn't contain a BL3(...) item code.")
    if len(codes) > 1:
        raise CodeError(f"Your clipboard has {len(codes)} item codes in it. Copy just one.")
    return "".join(codes[0].split())
