# Disable Quit To Desktop

A **Borderlands 3** mod for the [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) that stops the pause menu's **Quit to Desktop** button from closing the game, so you can't press it by accident.

This feature is split out of Pyrex's [Bonk Utilities](https://github.com/PyrexBLJ/BL3-SDK-Mods/tree/main/BonkUtilities), with added options to hide the button and to do the same for **Quit to Title Screen** on the main menu.

## Features

### Pause Menu (In Game)
- **Disable Quit To Desktop**: stops the **Quit to Desktop** button in the pause menu's quit prompt from working (on by default). Choosing it just closes the prompt, and your game carries on.
- **Hide Quit To Desktop Button**: removes the button from the prompt completely (on by default).

### Main Menu
- **Disable Quit To Title Screen**: stops the **Quit to Title Screen** button in the main menu's quit prompt from working (off by default).
- **Hide Quit To Title Screen Button**: removes the button from the prompt completely (off by default). This also works when you open the prompt by pressing B or Esc on the main menu.
- You can always quit the game from the main menu.

The hide options swap the game's quit prompt for a similar one without the button. The replacement is only in English.

## Requirements

- Borderlands 3
- [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) (the Python SDK)

## Installation

1. Download [`DisableQuitToDesktop.sdkmod`](https://github.com/OngoGablogian/OngoBL3Mods/raw/refs/heads/main/Disable%20Quit%20To%20Desktop/DisableQuitToDesktop.sdkmod) from this repository.
2. Copy it into the `sdk_mods` folder inside your Borderlands 3 install folder.
3. Start the game and open **Mods** from the main menu.
4. Choose **Disable Quit To Desktop** and make sure it's enabled.

## Compatibility note

- Bonk Utilities has its own *Disable Quit to Desktop Btn* option, which is on by default. If you use both mods, the button stays blocked until it's turned off in both.
- Mods which change what the **Quit to Desktop** button does need it to be shown and working, so turn both **Pause Menu** options off when using them.

## Co-op
- Not tested in co-op yet.

## Credits
- **Pyrex** for the original [Bonk Utilities](https://github.com/PyrexBLJ/BL3-SDK-Mods/tree/main/BonkUtilities), and [No QTD](https://github.com/PyrexBLJ/BL3-SDK-Mods/tree/main/noqtd), which the title screen option is based on.
