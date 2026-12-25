# My Favorite Mod

A **Borderlands 3** mod for the [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) that prevents you from dropping gear that's marked as a favorite.

This is a port of milo's Borderlands 2 mod [My Favorite Mod](https://github.com/ncalvin1/Milo-BL2-SDK-Mods/tree/main/MyFavoriteMod).

## Features

- **Favorites can't be dropped**: trying to drop a favorite from your inventory shows the same "not allowed" icon as when you can't sell something, and plays an error sound.
- **Works on everything in your inventory**: covers both your backpack and your equipped gear.
- **No settings**: to drop a favorite, just remove its favorite mark first.

The original mod also stops you selling favorites. Borderlands 3 already does that by itself, so this port only covers dropping.

## Requirements

- Borderlands 3
- [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) (the Python SDK)

## Installation

1. Download [`MyFavoriteMod.sdkmod`](https://github.com/OngoGablogian/OngoBL3Mods/raw/refs/heads/main/My%20Favorite%20Mod/MyFavoriteMod.sdkmod) from this repository.
2. Copy it into the `sdk_mods` folder inside your Borderlands 3 install folder.
3. Start the game and open **Mods** from the main menu.
4. Choose **My Favorite Mod** and make sure it's enabled.

## Compatibility note

- Favorites are also protected from other mods which drop items the same way the game does, such as the drop keybinds in Bonk Utilities.

## Co-op
- Not tested in co-op yet. It's designed to only affect your own favorites.

## Credits
- **milo** for the original [My Favorite Mod](https://github.com/ncalvin1/Milo-BL2-SDK-Mods/tree/main/MyFavoriteMod).
- **Siggles**, whose [Pickup As Trash](https://github.com/Siggless/oak-sdk-mods/tree/main/PickupAsTrash) documents how Borderlands 3 stores the favorite mark.
