# Loot Level Editor

A **Borderlands 3** mod for the [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) that lets you change the level of your gear, duplicate it, and copy or paste item codes, right from your inventory.

## Features

### Edit Item
- Highlight a weapon, shield, grenade mod, class mod or artifact in your inventory. There's a new prompt along the bottom, next to the game's own.
- Press it to choose between **Change Level**, **Duplicate** and **Copy Code**.
- With nothing highlighted, like on an empty slot, it changes to **Paste Code**.
- Works with keyboard or controller. New items get highlighted, so you can see them straight away.

### Change Level
- It starts on your own level, so you can accept straight away. Press up or down (or use the scroll wheel) to change it, and hold to go faster. There's also a button for the max level.
- Everything else about the item stays the same, including its skin and whether it's marked as a favorite or junk. If it's equipped, the new version gets equipped in its place, as long as it's not above your level.

### Duplicate
- Adds another of the highlighted item to your backpack, including its skin. The copy isn't marked as a favorite or junk.

### Copy Code
- Copies the highlighted item's `BL3(...)` code to your clipboard, to share or keep.
- The code can look completely different from the one the item came from, even though it's for exactly the same item. Skins and trinkets aren't part of it.

### Paste Code
- Creates a new item in your backpack from the `BL3(...)` code in your clipboard, as used by save editors and Lootlemon. Codes without the `BL3()` around them work too.
- Works with weapons, shields, grenade mods, class mods and artifacts.
- Damaged or incomplete codes are caught before anything's created. Only copy one code at a time.
- Never changes an item you already have.

## Controls
These only work in your inventory, so they don't clash with anything while playing.
- **Edit Item**: default F9.
- **Paste Code**: default F10.
- **Edit Item (Controller)**: default View (Select). Also pastes a code if nothing's highlighted.

When rebinding these, press Escape or B to cancel.

## Options
- **Legit Codes Only**: only lets you paste or duplicate items which the game could have created itself. If a code isn't allowed, you're told why. On by default.

## Known Limits
- Changing a level, duplicating and pasting all need a free backpack slot. If the new level's above yours, the item gets unequipped, since the game doesn't let you use it.
- The level of items the game doesn't let you drop can't be changed.
- Codes for skins, heads, trinkets and other cosmetics aren't supported yet.
- New items don't keep how many times their anointment's been rerolled. The anointment itself stays the same.

## Requirements

- Borderlands 3
- [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) (the Python SDK), v1.11 or newer

## Installation

1. Download [`LootLevelEditor.sdkmod`](https://github.com/OngoGablogian/OngoBL3Mods/raw/refs/heads/main/Loot%20Level%20Editor/LootLevelEditor.sdkmod) from this repository.
2. Copy it into the `sdk_mods` folder inside your Borderlands 3 install folder.
3. Start the game and open **Mods** from the main menu.
4. Choose **Loot Level Editor** and make sure it's enabled.

## Co-op
- Untested. Only the host can change levels, duplicate items or paste codes.

## Credits
- **apocalyptech** for [bl3-cli-saveedit](https://github.com/apocalyptech/bl3-cli-saveedit), which the item code format and part database are from (zlib License).
- **gibbed** for the original part database.
