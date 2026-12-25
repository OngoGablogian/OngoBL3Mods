if True:
    # Needed for `on_change_while_enabled`
    assert __import__("mods_base").__version_info__ >= (1, 12), "Please update the SDK"

import unrealsdk
from mods_base import SliderOption, build_mod
from unrealsdk.unreal import UObject

CONSOLE_FONT = "/Engine/EngineFonts/Roboto.Roboto"

# The size before this mod changed it, so it can be put back when the mod is disabled
original_size: int | None = None


def find_font() -> UObject:
    return unrealsdk.find_object("Font", CONSOLE_FONT)


# This runs just before the option's value is updated, so make sure to use the new value
def on_font_size_change(_: SliderOption, new_value: float) -> None:
    find_font().LegacyFontSize = int(new_value)


font_size = SliderOption(
    "Console Font Size",
    10,
    1,
    64,
    description="How big the text in the console is.",
    on_change_while_enabled=on_font_size_change,
)


def on_enable() -> None:
    global original_size
    font = find_font()
    original_size = font.LegacyFontSize
    font.LegacyFontSize = int(font_size.value)


def on_disable() -> None:
    if original_size is not None:
        find_font().LegacyFontSize = original_size


build_mod()
