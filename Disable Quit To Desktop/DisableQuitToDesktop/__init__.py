from collections.abc import Callable
from functools import partial
from typing import Any

import unrealsdk
from bl3_mod_menu import DialogBox, DialogBoxChoice
from bl3_mod_menu.native.outer_menu import get_menu_state
from keybinds.raw_keybinds import RawKeybind
from mods_base import BoolOption, EInputEvent, GroupedOption, build_mod, get_pc, hook
from unrealsdk import logging, make_struct
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

# The names the game gives these buttons in its own quit prompts
QUIT_TO_DESKTOP = "QuitToDesktop"
QUIT_TO_MAIN_MENU = "GbxMenu_Secondary1"
QUIT_TO_TITLE_SCREEN = "GbxMenu_Secondary2"

MAIN_MENU_CLS = unrealsdk.find_class("GFxOakMainMenu")
# The main menu's state while you're on its first page, rather than in one of its submenus
MAIN_MENU_STATE_OUTERMOST = 0

# Backing out of the main menu with one of these also opens the quit prompt
BACK_KEYS = ("Gamepad_FaceButton_Right", "Escape")

block_desktop = BoolOption(
    "Disable Quit To Desktop",
    True,
    "Yes",
    "No",
    description=(
        "Pause menu only.\n\nStops the Quit to Desktop button in the pause menu's quit prompt from"
        " working."
    ),
)
hide_desktop = BoolOption(
    "Hide Quit To Desktop Button",
    True,
    "Yes",
    "No",
    description=(
        "Pause menu only.\n\nRemoves the Quit to Desktop button from the quit prompt while in game."
    ),
)
block_title_screen = BoolOption(
    "Disable Quit To Title Screen",
    False,
    "Yes",
    "No",
    description=(
        "Main menu only.\n\nStops the Quit to Title Screen button in the main menu's quit prompt"
        " from working."
    ),
)
hide_title_screen = BoolOption(
    "Hide Quit To Title Screen Button",
    False,
    "Yes",
    "No",
    description=(
        "Main menu only.\n\nRemoves the Quit to Title Screen button from the main menu's quit"
        " prompt."
    ),
)

# What to do if you confirm our own quit prompt, while it's open. Gets passed the dialog.
on_confirm: Callable[[UObject], None] | None = None


# The game's prompts are built in native code, so a button can't be taken out of them. Instead, stop
# them from opening and show one of our own which never had the button.
def show_prompt(
    message: str,
    label: str,
    action: str,
    callback: Callable[[UObject], None],
) -> None:
    global on_confirm
    DialogBox(
        "Quit",
        [DialogBoxChoice(label, action, controller_default=True), DialogBoxChoice("Cancel")],
        message,
    )
    on_confirm = callback


# All dialogs opened by mods report back here
@hook("/Script/OakGame.OakGameInstance:OnNATHelpChoiceMade", Type.PRE)
def on_prompt_choice_made(
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    global on_confirm
    if on_confirm is None:
        return
    callback = on_confirm
    on_confirm = None

    if args.ChoiceNameId in (QUIT_TO_MAIN_MENU, QUIT_TO_DESKTOP):
        callback(args.SourceDialog)


# ==================================================================================================
# Pause menu


@hook("/Script/OakGame.GFxPauseMenu:OnQuitClicked", Type.PRE)
def on_pause_menu_quit_clicked(
    obj: UObject,
    _args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> type[Block] | None:
    if not hide_desktop.value:
        return None

    weak_menu = WeakPointer(obj)

    def quit_to_main_menu(dialog: UObject) -> None:
        if (menu := weak_menu()) is None:
            logging.error("[Disable Quit To Desktop] The pause menu closed before you could quit")
            return
        # Let the game do the actual quitting, exactly as if its own button was pressed. This also
        # runs any hooks other mods have on it.
        menu.OnQuitChoiceMade(dialog, QUIT_TO_MAIN_MENU, make_struct("GbxMenuInputEvent"))

    show_prompt(
        "Do you want to quit to the main menu?",
        "Quit to Main Menu",
        QUIT_TO_MAIN_MENU,
        quit_to_main_menu,
    )
    return Block


@hook("/Script/OakGame.GFxPauseMenu:OnQuitChoiceMade", Type.PRE)
def on_pause_menu_quit_choice_made(
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> type[Block] | None:
    if block_desktop.value and args.ChoiceNameId == QUIT_TO_DESKTOP:
        return Block
    return None


# ==================================================================================================
# Main menu


def show_main_menu_prompt(menu: UObject) -> None:
    weak_menu = WeakPointer(menu)

    def quit_game(dialog: UObject) -> None:
        if (menu := weak_menu()) is None:
            logging.error("[Disable Quit To Desktop] The main menu closed before you could quit")
            return
        # Let the game do the actual quitting. Unreal's own QuitGame function freezes the game here.
        menu.OnQuitChoiceMade(dialog, QUIT_TO_DESKTOP, make_struct("GbxMenuInputEvent"))

    show_prompt("Do you want to quit the game?", "Quit to Desktop", QUIT_TO_DESKTOP, quit_game)


# Look up the function, rather than hard coding it, since it might be inherited from a parent class
@hook(MAIN_MENU_CLS._find("OnQuitClicked")._path_name(), Type.PRE)
def on_main_menu_quit_clicked(
    obj: UObject,
    _args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> type[Block] | None:
    if not hide_title_screen.value:
        return None

    show_main_menu_prompt(obj)
    return Block


# Gets the main menu, if you're on its first page with nothing else open on top of it
def find_outermost_main_menu() -> UObject | None:
    if (pc := get_pc(possibly_loading=True)) is None or (stack := pc.MenuStack) is None:
        return None
    menu = stack.GetTopMenu()
    if (
        menu is None
        or not menu.Class._inherits(MAIN_MENU_CLS)
        or get_menu_state(menu) != MAIN_MENU_STATE_OUTERMOST
    ):
        return None
    return menu


# The back key which opened our prompt, until it's let go of
held_back_key: str | None = None


# Backing out opens the game's prompt from native code, without calling `OnQuitClicked`, so we need
# to catch the key press before the game sees it
def on_back_key(key: str, event: EInputEvent) -> type[Block] | None:
    global held_back_key

    # Hide the rest of the press too, so that it doesn't go on to close our prompt. In menus,
    # controller presses may also be sent twice.
    if held_back_key == key:
        if event == EInputEvent.IE_Released:
            held_back_key = None
        return Block

    if (
        event != EInputEvent.IE_Pressed
        or not hide_title_screen.value
        or on_confirm is not None
        or (menu := find_outermost_main_menu()) is None
    ):
        return None

    show_main_menu_prompt(menu)
    held_back_key = key
    return Block


back_keybinds = [RawKeybind(key, None, partial(on_back_key, key)) for key in BACK_KEYS]


@hook("/Script/OakGame.GFxOakMainMenu:OnQuitChoiceMade", Type.PRE)
def on_main_menu_quit_choice_made(
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> type[Block] | None:
    if block_title_screen.value and args.ChoiceNameId == QUIT_TO_TITLE_SCREEN:
        return Block
    return None


# ==================================================================================================


def on_enable() -> None:
    for bind in back_keybinds:
        bind.enable()


def on_disable() -> None:
    global on_confirm, held_back_key
    on_confirm = None
    held_back_key = None
    for bind in back_keybinds:
        bind.disable()


build_mod(
    options=[
        GroupedOption("Pause Menu (In Game)", [block_desktop, hide_desktop]),
        GroupedOption("Main Menu", [block_title_screen, hide_title_screen]),
    ],
)
