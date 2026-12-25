import ctypes
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mods_base import (
    ENGINE,
    BoolOption,
    ButtonOption,
    HiddenOption,
    NestedOption,
    SliderOption,
    build_mod,
    hook,
)
from unrealsdk import logging
from unrealsdk.hooks import Type, add_hook, remove_hook
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

from .backup import (
    BackupError,
    BackupResult,
    list_backups,
    make_backup,
    wait_until_stable,
)
from .clipboard import read_clipboard_text

try:
    from bl3_mod_menu import DialogBox, DialogBoxChoice
except ImportError:
    DialogBox = None  # type: ignore
    DialogBoxChoice = None  # type: ignore

__version__: str
__version_info__: tuple[int, ...]

MOD_NAME = "Saves Backuper"


# ---------------------------------------------------------------------------------------------------
# Default folders
# ---------------------------------------------------------------------------------------------------


def get_documents_dir() -> Path:
    """
    Gets the user's real Documents folder from Windows, so a Documents folder that's been moved
    (e.g. redirected into OneDrive or to another drive) is still found.
    """
    try:
        CSIDL_PERSONAL = 5  # noqa: N806
        SHGFP_TYPE_CURRENT = 0  # noqa: N806
        buf = ctypes.create_unicode_buffer(260)
        result = ctypes.windll.shell32.SHGetFolderPathW(  # type: ignore
            None,
            CSIDL_PERSONAL,
            None,
            SHGFP_TYPE_CURRENT,
            buf,
        )
        if result == 0 and buf.value:
            return Path(buf.value)
    except Exception:  # noqa: BLE001
        pass
    return Path(os.path.expanduser("~")) / "Documents"


def get_game_user_dir() -> Path:
    return get_documents_dir() / "My Games" / "Borderlands 3"


def default_save_dir() -> Path:
    # Documents\My Games\Borderlands 3\Saved\SaveGames, on both Steam and Epic. This holds one
    # folder per account, and each of those holds that account's characters and profile.sav.
    return get_game_user_dir() / "Saved" / "SaveGames"


def default_backup_dir() -> Path:
    # Outside the game's own Saved folder, so neither the game nor cloud saves ever see the zips
    return get_game_user_dir() / "SaveGames Backups"


# ---------------------------------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------------------------------

custom_save_dir: HiddenOption[str] = HiddenOption("custom_save_dir", "")
custom_backup_dir: HiddenOption[str] = HiddenOption("custom_backup_dir", "")


def get_save_dir() -> Path:
    return Path(custom_save_dir.value) if custom_save_dir.value else default_save_dir()


def get_backup_dir() -> Path:
    return Path(custom_backup_dir.value) if custom_backup_dir.value else default_backup_dir()


def show_message(title: str, message: str) -> None:
    """Shows a dialog if possible, and always writes to the console/log."""
    logging.info(f"[{MOD_NAME}] {title}: {message}")
    if DialogBox is None:
        return
    try:
        DialogBox(f"{MOD_NAME}: {title}", [DialogBoxChoice("OK")], message)
    except Exception as ex:  # noqa: BLE001
        logging.dev_warning(f"[{MOD_NAME}] Couldn't show a dialog: {ex!r}")


def describe_result(result: BackupResult) -> str:
    if result.skipped_unchanged:
        assert result.latest_existing is not None
        return (
            "Your saves haven't changed since the last backup, so no new one was made.\n\n"
            f"Latest backup: {result.latest_existing.name}"
        )

    assert result.path is not None
    s = "" if result.file_count == 1 else "s"
    msg = f"Backed up {result.file_count} file{s} to:\n{result.path}"
    if result.deleted:
        n = len(result.deleted)
        msg += (
            f"\n\nMoved {n} old backup{'' if n == 1 else 's'} to the Recycle Bin"
            f" (keeping {int(keep_count.value)})."
        )
    if result.delete_errors:
        msg += "\n\nCouldn't remove some old backups (they were left in place):\n"
        msg += "\n".join(result.delete_errors)
    return msg


# Stops two backups (e.g. a quit-to-menu backup and Back Up Now) from running at the same time
_backup_lock = threading.Lock()


def run_backup(show_dialog: bool, only_if_changed: bool = False) -> None:
    save_dir = get_save_dir()
    backup_dir = get_backup_dir()
    try:
        with _backup_lock:
            result = make_backup(
                save_dir,
                backup_dir,
                skip_unchanged=only_if_changed or skip_unchanged.value,
                keep=int(keep_count.value) if delete_old.value else None,
            )
    except BackupError as ex:
        if show_dialog:
            show_message("Backup Failed", str(ex))
        else:
            logging.warning(f"[{MOD_NAME}] Backup failed: {ex}")
        return
    except Exception as ex:  # noqa: BLE001
        if show_dialog:
            show_message("Backup Failed", f"{type(ex).__name__}: {ex}")
        else:
            logging.error(f"[{MOD_NAME}] Backup failed: {type(ex).__name__}: {ex}")
        logging.dev_warning(repr(ex))
        return

    message = describe_result(result)
    if show_dialog:
        show_message("Backup Complete", message)
    else:
        logging.info(f"[{MOD_NAME}] {message}")


def on_backup_now(_: ButtonOption) -> None:
    run_backup(show_dialog=True)


def on_open_backup_folder(_: ButtonOption) -> None:
    backup_dir = get_backup_dir()
    if not backup_dir.is_dir():
        show_message(
            "Folder Not Found",
            f"The backup folder doesn't exist yet. It's created on the first backup.\n\n{backup_dir}",
        )
        return
    try:
        os.startfile(backup_dir)  # type: ignore  # noqa: S606
    except OSError as ex:
        show_message("Couldn't Open Folder", f"{ex}\n\n{backup_dir}")


def on_show_folders(_: ButtonOption) -> None:
    save_dir = get_save_dir()
    backup_dir = get_backup_dir()
    count = len(list_backups(backup_dir))
    show_message(
        "Folders",
        f"Save folder ({'custom' if custom_save_dir.value else 'default'}"
        f"{'' if save_dir.is_dir() else ', NOT FOUND'}):\n{save_dir}\n\n"
        f"Backup folder ({'custom' if custom_backup_dir.value else 'default'}):\n{backup_dir}\n\n"
        f"Backups in folder: {count}",
    )


def read_clipboard_path() -> Path | None:
    try:
        text = read_clipboard_text()
    except OSError as ex:
        show_message("Clipboard Unavailable", f"Couldn't read the clipboard.\n\n{ex}")
        return None
    text = text.strip().strip('"').strip()
    if not text:
        show_message(
            "Clipboard Empty",
            "Copy a folder path first (in File Explorer: right-click the folder, Copy as path), "
            "then press this again.",
        )
        return None
    path = Path(os.path.expandvars(text))
    if not path.is_absolute():
        show_message("Invalid Path", f"Not a full folder path:\n{text}")
        return None
    return path


def on_set_save_dir(_: ButtonOption) -> None:
    path = read_clipboard_path()
    if path is None:
        return
    if not path.is_dir():
        show_message("Folder Not Found", f"Save folder wasn't changed. Couldn't find:\n{path}")
        return
    custom_save_dir.value = str(path)
    custom_save_dir.save()
    show_message("Save Folder Set", str(path))


def on_set_backup_dir(_: ButtonOption) -> None:
    path = read_clipboard_path()
    if path is None:
        return
    if not path.parent.is_dir():
        show_message(
            "Folder Not Found",
            f"Backup folder wasn't changed. Its parent folder doesn't exist:\n{path.parent}",
        )
        return
    if os.path.normcase(os.path.abspath(path)) == os.path.normcase(
        os.path.abspath(get_save_dir()),
    ):
        show_message("Invalid Folder", "The backup folder can't be the same as the save folder.")
        return
    custom_backup_dir.value = str(path)
    custom_backup_dir.save()
    show_message("Backup Folder Set", f"{path}\n\nCreated on the next backup if it doesn't exist.")


def on_reset_save_dir(_: ButtonOption) -> None:
    custom_save_dir.value = ""
    custom_save_dir.save()
    show_message("Save Folder Reset", str(get_save_dir()))


def on_reset_backup_dir(_: ButtonOption) -> None:
    custom_backup_dir.value = ""
    custom_backup_dir.save()
    show_message("Backup Folder Reset", str(get_backup_dir()))


backup_now = ButtonOption(
    "Back Up Now",
    description="Make a backup of your saves right now.",
    on_press=on_backup_now,
)

open_backup_folder = ButtonOption(
    "Open Backup Folder",
    description="Open the backup folder in File Explorer.",
    on_press=on_open_backup_folder,
)

backup_on_launch = BoolOption(
    "Back Up On Game Launch",
    True,
    "Yes",
    "No",
    description=(
        "Back up your saves each time the game starts, as soon as mods have loaded."
    ),
)

backup_on_quit = BoolOption(
    "Back Up On Quit To Main Menu",
    True,
    "Yes",
    "No",
    description=(
        "When you quit to the main menu, back up your saves if they've changed since the last"
        " backup. Waits for the game to finish saving first."
    ),
)

skip_unchanged = BoolOption(
    "Skip If Unchanged",
    True,
    "Yes",
    "No",
    description=(
        "Don't make a new backup if your saves are identical to the latest backup. Stops repeated"
        " launches from filling the backup limit with copies of the same saves."
    ),
)

delete_old = BoolOption(
    "Delete Old Backups",
    False,
    "Yes",
    "No",
    description=(
        "Off by default: every backup is kept. When on, each new backup moves the oldest backups to"
        " the Recycle Bin until only 'Backups To Keep' remain, at most 2 per new backup so the"
        " history is never wiped in one go. Backups you rename are never touched."
    ),
)

keep_count = SliderOption(
    "Backups To Keep",
    10,
    1,
    100,
    description=(
        "How many backups to keep. Only used when 'Delete Old Backups' is on, and old backups are"
        " only removed after the next successful backup."
    ),
)

folders = NestedOption(
    "Folders",
    children=[
        ButtonOption(
            "Show Current Folders",
            description="Show which save folder and backup folder are being used.",
            on_press=on_show_folders,
        ),
        ButtonOption(
            "Set Save Folder From Clipboard",
            description=(
                "Copy your SaveGames folder (File Explorer: right-click, Copy as path), then press"
                " this. Only needed if your saves aren't in the usual place."
            ),
            on_press=on_set_save_dir,
        ),
        ButtonOption(
            "Reset Save Folder",
            description="Go back to the default save folder.",
            on_press=on_reset_save_dir,
        ),
        ButtonOption(
            "Set Backup Folder From Clipboard",
            description=(
                "Copy a folder path (File Explorer: right-click, Copy as path), then press this to"
                " store backups there instead."
            ),
            on_press=on_set_backup_dir,
        ),
        ButtonOption(
            "Reset Backup Folder",
            description="Go back to the default backup folder.",
            on_press=on_reset_backup_dir,
        ),
    ],
    description="Choose where saves are read from and where backups go.",
)


# ---------------------------------------------------------------------------------------------------
# Background backups
# ---------------------------------------------------------------------------------------------------

_backup_thread: threading.Thread | None = None


def is_background_backup_running() -> bool:
    return _backup_thread is not None and _backup_thread.is_alive()


def _launch_backup_worker() -> None:
    run_backup(show_dialog=False)


def _quit_backup_worker() -> None:
    try:
        if not wait_until_stable(get_save_dir()):
            logging.warning(
                f"[{MOD_NAME}] Saves were still changing after 30 seconds, trying anyway.",
            )
        run_backup(show_dialog=False, only_if_changed=True)
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[{MOD_NAME}] Quit backup failed: {type(ex).__name__}: {ex}")


def start_background_backup(worker: Callable[[], None]) -> None:
    """Runs a backup off the game thread, so waiting on files never freezes the game."""
    global _backup_thread
    if is_background_backup_running():
        return
    _backup_thread = threading.Thread(target=worker, name="SavesBackuper", daemon=True)
    _backup_thread.start()


# ---------------------------------------------------------------------------------------------------
# Quitting to the main menu
# ---------------------------------------------------------------------------------------------------

MENU_MAP = "MenuMap_P"

# Set once the player has been in game, so the next time the main menu opens they must have just
# left it. This skips the main menu that opens when the game first starts (that's covered by Back Up
# On Game Launch), as well as going in and out of submenus on the main menu.
_left_main_menu: bool = False


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_world_loaded(
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    global _left_main_menu
    if MENU_MAP not in str(args.WorldPackageName):
        _left_main_menu = True


# Also covers the mod being enabled after a map was already loaded
@hook("/Script/OakGame.GFxPauseMenu:OnQuitChoiceMade")
def on_pause_menu_quit(*_: Any) -> None:
    global _left_main_menu
    _left_main_menu = True


def on_returned_to_main_menu() -> None:
    global _left_main_menu
    if not _left_main_menu:
        return
    _left_main_menu = False
    if backup_on_quit.value:
        start_background_backup(_quit_backup_worker)


# The end of the main menu map's fade in
@hook("/Game/Maps/MenuMap/MenuMap_P.MenuMap_P_C:FadeDownBlackScreen__FinishedFunc", Type.POST)
def on_main_menu_faded_in(*_: Any) -> None:
    on_returned_to_main_menu()


@hook("/Script/OakGame.GFxFrontendMenu:OnMenuStackChanged", Type.POST)
def on_menu_stack_changed(
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    if (menu := args.ActiveMenu) is None or ENGINE.GameViewport.World.Name != MENU_MAP:
        return
    hook_main_menu_quit(menu)
    on_returned_to_main_menu()


# ---------------------------------------------------------------------------------------------------
# Letting a backup finish before the main menu's Quit closes the game
# ---------------------------------------------------------------------------------------------------

# If the backup somehow never finishes, let the game quit anyway after this long
MAX_QUIT_DELAY = 15.0

QUIT_HOOK_ID = "SavesBackuper:main_menu_quit"

# The function the main menu's Quit entry calls. Read off the menu itself rather than hard-coded, so
# it doesn't matter which class the game defines it on.
_quit_func: str | None = None


def on_main_menu_quit(*_: Any) -> None:
    if _backup_thread is None or not _backup_thread.is_alive():
        return
    logging.info(f"[{MOD_NAME}] Waiting for the save backup to finish before quitting...")
    _backup_thread.join(MAX_QUIT_DELAY)
    if _backup_thread.is_alive():
        logging.warning(f"[{MOD_NAME}] Backup still running after {MAX_QUIT_DELAY:.0f}s, quitting.")


def hook_main_menu_quit(menu: UObject) -> None:
    global _quit_func
    if _quit_func is not None:
        return
    try:
        _quit_func = menu.OnQuitClicked.func._path_name()
    except AttributeError:
        # A submenu, not the main menu itself
        return
    add_hook(_quit_func, Type.PRE, QUIT_HOOK_ID, on_main_menu_quit)


def unhook_main_menu_quit() -> None:
    global _quit_func
    if _quit_func is not None:
        remove_hook(_quit_func, Type.PRE, QUIT_HOOK_ID)
        _quit_func = None


def on_enable() -> None:
    global _left_main_menu
    _left_main_menu = False
    # When the mod was left enabled, this runs while the game is starting up
    if backup_on_launch.value:
        start_background_backup(_launch_backup_worker)


def on_disable() -> None:
    unhook_main_menu_quit()


build_mod(
    options=[
        backup_now,
        open_backup_folder,
        backup_on_launch,
        backup_on_quit,
        skip_unchanged,
        delete_old,
        keep_count,
        folders,
        custom_save_dir,
        custom_backup_dir,
    ],
    hooks=[
        on_world_loaded,
        on_pause_menu_quit,
        on_main_menu_faded_in,
        on_menu_stack_changed,
    ],
    on_enable=on_enable,
    on_disable=on_disable,
)
