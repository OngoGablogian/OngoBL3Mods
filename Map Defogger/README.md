# Map Defogger

A **Borderlands 3** mod for the [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) that uncovers the entire map when you visit a location.

This is a port of Novenic's hotfix mod [Map De-fogger](https://www.nexusmods.com/borderlands3/mods/261), so it doesn't need a hotfix loader like B3HM or OpenHotfixLoader.

## Features

### Map Defogger
- Uncovers a location's whole map as soon as you visit it, on foot or in a vehicle.
- There are no options to configure, just turn it on or off from the **Mods** menu.
- If you enable it mid-game, leave the area you're in and come back to uncover its map.
- Disabling it brings back the normal fog in new areas. Areas you've already uncovered are expected to stay uncovered, because the game stores map discovery in your save.
- Like the original, it doesn't reveal crew challenges, fast travel stations or map transition points.

## Requirements

- Borderlands 3
- [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) (the Python SDK)

## Installation

1. Download [`MapDefogger.sdkmod`](https://github.com/OngoGablogian/OngoBL3Mods/raw/refs/heads/main/Map%20Defogger/MapDefogger.sdkmod) from this repository.
2. Copy it into the `sdk_mods` folder inside your Borderlands 3 install folder.
3. If you use the hotfix version, disable or remove it in your hotfix loader.
4. Start the game and open **Mods** from the main menu.
5. Choose **Map Defogger** and make sure it's enabled.

## Co-op
- Not tested in co-op yet.

## Credits
- **Novenic** for the original [Map De-fogger](https://www.nexusmods.com/borderlands3/mods/261) hotfix mod ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)). This port rewrites it as a Python SDK mod, and is shared under the same license.
