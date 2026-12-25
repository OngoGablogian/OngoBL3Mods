"""Lets you pick a level, using one of the game's own dialog boxes."""

from __future__ import annotations

from collections.abc import Callable

from keybinds.raw_keybinds import RawKeybind
from mods_base import EInputEvent
from unrealsdk import logging
from unrealsdk.hooks import Block

from . import dialog
from .keys import is_duplicate
from .legit import MAX_LEVEL
from .menu_feedback import SOUND_MOVE, play_sound
from .selection import is_using_controller

# Left and right move between the dialog's buttons
STEPS = {
    "Up": 1,
    "Down": -1,
    "W": 1,
    "S": -1,
    "MouseScrollUp": 1,
    "MouseScrollDown": -1,
    "Gamepad_DPad_Up": 1,
    "Gamepad_DPad_Down": -1,
    "Gamepad_LeftStick_Up": 1,
    "Gamepad_LeftStick_Down": -1,
}
# Holding the key speeds up after this many steps
FAST_AFTER = 8
FAST_STEP = 5


class LevelDialog:
    def __init__(self) -> None:
        self._is_open = False
        self._level = 1
        self._player_level: int | None = None
        self._repeats = 0
        self._raw = RawKeybind(None, None, self._on_key)

    def show(
        self,
        name: str,
        current: int,
        start: int,
        player_level: int | None,
        note: str,
        on_pick: Callable[[int | None], None],
    ) -> None:
        """
        Asks for a level.

        Args:
            name: The item's name.
            current: The item's current level.
            start: The level to start on.
            player_level: Your level, if known.
            note: Anything else worth knowing.
            on_pick: Called with the level, or None if you cancel.
        """
        self.close()
        self._level = start
        self._player_level = player_level

        def pick(get_level: Callable[[], int | None]) -> Callable[[], None]:
            return lambda: on_pick(get_level())

        options: dict[str, Callable[[], None] | None] = {"Accept": pick(lambda: self._level)}
        if current != MAX_LEVEL:
            options[f"Max Level ({MAX_LEVEL})"] = pick(lambda: MAX_LEVEL)
        cancel = options["Cancel"] = pick(lambda: None)

        # Each on its own line, since the longer names would otherwise wrap onto a second one
        keys = "up or down on the D-pad" if is_using_controller() else "Up or Down"
        lines = [f"{name} is level {current}.", f"Press {keys} to change the new level."]
        if note:
            lines.append(note)
        dialog.ask(self._get_title(), "\n".join(lines), options, self.close, cancel)
        self._is_open = True
        self._raw.enable()

    def close(self) -> None:
        self._is_open = False
        self._repeats = 0
        self._raw.disable()

    def _get_title(self) -> str:
        title = f"New Level: {self._level}"
        if self._player_level is not None and self._level > self._player_level:
            title += " (Above Yours)"
        return title

    def _on_key(self, key: str, event: EInputEvent) -> type[Block] | None:
        step = STEPS.get(key)
        # Leave everything else to the dialog itself
        if step is None or not self._is_open or event == EInputEvent.IE_Axis:
            return None
        if is_duplicate(key, event) and not key.startswith("Mouse"):
            return Block
        if event == EInputEvent.IE_Released:
            self._repeats = 0
            return Block
        self._repeats = self._repeats + 1 if event == EInputEvent.IE_Repeat else 0

        old = self._level
        if self._repeats > FAST_AFTER:
            step *= FAST_STEP
        self._level = min(max(old + step, 1), MAX_LEVEL)
        if self._level == old:
            return Block
        try:
            box = dialog.find_open()
            if box is None:
                raise RuntimeError("couldn't find the dialog")  # noqa: TRY301
            box.SetHeaderText(self._get_title(), False)
            play_sound(box, SOUND_MOVE)
        except Exception as ex:  # noqa: BLE001
            # Never use a level which you can't see
            self._level = old
            logging.error(f"[Loot Level Editor] couldn't change the dialog's level: {ex!r}")
        return Block


level_dialog = LevelDialog()
