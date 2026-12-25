"""
Adds to the prompts along the bottom of the inventory.

We can see what the game's own ones are, but only the game can add to them. So instead, these get drawn
to look the same, and go just before them.
"""

from __future__ import annotations

import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import unrealsdk
from mods_base import get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

from . import dialog
from .glyphs import Glyph, forget_glyph, get_glyph
from .inventory import is_supported
from .selection import get_highlighted, get_inventory_menu, is_using_controller

FONT_PATH = "/Game/UI/_Shared/Fonts/OAK_BODY.OAK_BODY"
# The font's drawn at this size then scaled down, since scaling up makes it blurry
FONT_SIZE_INCREASE = 30

# Measured from the game's own prompts, as if the screen's 1080 pixels tall. X is from the center.
BASE_HEIGHT = 1080
# Where the text of the game's last prompt ends
HINTS_END = 835
# How far it is from the start of one of the game's keys to the start of its text
HINT_KEY_WIDTH = 36.5
# If we can't tell what the game's prompts are, leave room for the most it ever has
DEFAULT_EDGE = 0
BAR_TOP = 989
BAR_HEIGHT = 39
BAR_FADE = 260
CENTER_Y = 1009
KEY_HEIGHT = 21
GLYPH_HEIGHT = 22.4
KEY_PADDING = 6
KEY_TEXT_SIZE = 21
TEXT_SIZE = 31
KEY_GAP = 14
PROMPT_GAP = 33

# What the game's last prompt does
LAST_ACTION = "gbxmenu_backout"

HIGHLIGHT_INTERVAL = 0.2
# How often to look at the game's prompts
HINTS_INTERVAL = 0.05
# How many times in a row drawing can go wrong before giving up
MAX_ERRORS = 100
NOTE_TIME = 3.0

type Color = tuple[float, float, float, float]
WHITE: Color = (0.85, 0.85, 0.85, 1)
SHADOW: Color = (0, 0, 0, 0.6)
KEY_BORDER: Color = (0.04, 0.2, 0.42, 1)
KEY_FILL: Color = (0.006, 0.04, 0.12, 1)
BAR_COLOR = (0.012, 0.035, 0.06)
BAR_ALPHA = 0.55
BAR_STEPS = 24

# These are only for if the game doesn't have an icon
KEY_NAMES = {
    "Gamepad_FaceButton_Bottom": "A",
    "Gamepad_FaceButton_Right": "B",
    "Gamepad_FaceButton_Left": "X",
    "Gamepad_FaceButton_Top": "Y",
    "Gamepad_LeftThumbstick": "LS",
    "Gamepad_RightThumbstick": "RS",
    "Gamepad_LeftShoulder": "LB",
    "Gamepad_RightShoulder": "RB",
    "Gamepad_LeftTrigger": "LT",
    "Gamepad_RightTrigger": "RT",
    "Gamepad_Special_Left": "View",
    "Gamepad_Special_Right": "Menu",
    "Escape": "Esc",
    "LeftControl": "L-Ctl",
    "LeftAlt": "L-Alt",
    "LeftShift": "L-Shift",
    "RightControl": "R-Ctl",
    "RightAlt": "R-Alt",
    "RightShift": "R-Shift",
    "SpaceBar": "Space",
}


@dataclass
class Prompt:
    """One of our prompts."""

    # Empty if it's just text
    key: str
    text: str


@dataclass(frozen=True)
class Hint:
    """One of the game's own prompts."""

    text: str
    actions: tuple[str, ...]


class Painter:
    """Draws things onto the hud, as if the screen's always the same height."""

    def __init__(self) -> None:
        self._font = WeakPointer()
        self._widths: dict[str, float] = {}
        self._line_height = 1.0

    def start(self, hud: UObject, scale: float) -> None:
        self._hud = hud
        self._scale = scale
        if (font := self._font()) is None:
            cls = unrealsdk.find_class("Font")
            font = unrealsdk.construct_object(
                cls,
                cls.Outer,
                template_obj=unrealsdk.find_object("Font", FONT_PATH),
            )
            font.LegacyFontSize += FONT_SIZE_INCREASE
            self._font = WeakPointer(font)
            self._widths.clear()
            self._line_height = max(float(hud.GetTextSize("Ag", 0, 0, font, 1)[2]), 1)
        self._current_font = font

    def width_of(self, text: str, size: float) -> float:
        if text not in self._widths:
            self._widths[text] = float(self._hud.GetTextSize(text, 0, 0, self._current_font, 1)[1])
        return self._widths[text] * size / self._line_height

    def rect(self, color: Color, x: float, y: float, width: float, height: float) -> None:
        r, g, b, a = color
        # Stick to whole pixels, or there'd be lines where they meet
        left, top = round(x * self._scale), round(y * self._scale)
        self._hud.DrawRect(
            unrealsdk.make_struct("LinearColor", R=r, G=g, B=b, A=a),
            left,
            top,
            round((x + width) * self._scale) - left,
            round((y + height) * self._scale) - top,
        )

    def text(self, text: str, x: float, size: float) -> None:
        y = CENTER_Y - size / 2
        for (r, g, b, a), offset in ((SHADOW, 1.5), (WHITE, 0)):
            self._hud.DrawText(
                text,
                unrealsdk.make_struct("LinearColor", R=r, G=g, B=b, A=a),
                (x + offset) * self._scale,
                (y + offset) * self._scale,
                self._current_font,
                size * self._scale / self._line_height,
                False,
            )

    def key_width(self, key: str) -> float:
        """Gets how far it is from the start of a key to the start of its text."""
        if (glyph := get_glyph(key)) is not None:
            return HINT_KEY_WIDTH + KEY_HEIGHT * (glyph.aspect - 1)
        name = KEY_NAMES.get(key, key)
        return KEY_GAP + max(self.width_of(name, KEY_TEXT_SIZE) + KEY_PADDING * 2, KEY_HEIGHT)

    def key(self, key: str, left: float) -> None:
        if (glyph := get_glyph(key)) is not None:
            try:
                self._glyph(glyph, left + KEY_HEIGHT * glyph.aspect / 2)
            except Exception as ex:  # noqa: BLE001
                logging.warning(f"[Loot Level Editor] couldn't draw the icon for {key}: {ex!r}")
                forget_glyph(key)
            return
        width, top = self.key_width(key) - KEY_GAP, CENTER_Y - KEY_HEIGHT / 2
        self.rect(KEY_BORDER, left, top, width, KEY_HEIGHT)
        self.rect(KEY_FILL, left + 1.5, top + 1.5, width - 3, KEY_HEIGHT - 3)
        name = KEY_NAMES.get(key, key)
        self.text(name, left + (width - self.width_of(name, KEY_TEXT_SIZE)) / 2, KEY_TEXT_SIZE)

    def _glyph(self, glyph: Glyph, middle: float) -> None:
        width, height = GLYPH_HEIGHT * glyph.aspect, GLYPH_HEIGHT
        self._hud.DrawTexture(
            glyph.texture,
            (middle - width / 2) * self._scale,
            (CENTER_Y - height / 2) * self._scale,
            width * self._scale,
            height * self._scale,
            0,
            0,
            1,
            1,
            unrealsdk.make_struct("LinearColor", R=1, G=1, B=1, A=1),
            unrealsdk.find_enum("EBlendMode").BLEND_Translucent,
            1,
            False,
            0,
            unrealsdk.make_struct("Vector2D", X=0, Y=0),
        )


class Prompts:
    def __init__(self) -> None:
        # Gets the key for our prompt, given if there's an item and if you're using a controller. Filled in once it exists.
        self.get_key: Callable[[bool, bool], str | None] = lambda *_: None
        self._note = ""
        self._note_end = 0.0
        self._has_item = False
        self._next_check = 0.0
        self._last_hints: list[Hint] = []
        self._last_complete: list[Hint] = []
        self._next_read = 0.0
        self.num_errors = 0
        self._painter = Painter()

    def show_note(self, text: str) -> None:
        """Shows some text in place of the prompts for a moment."""
        self._note = text
        self._note_end = time.monotonic() + NOTE_TIME

    def clear(self) -> None:
        self._note_end = 0

    def _get_hints(self, menu: UObject) -> list[Hint]:
        """
        Gets the game's own prompts, from left to right.

        Returns:
            The prompts, or an empty list if we can't tell what they are.
        """
        now = time.monotonic()
        if now < self._next_read:
            return self._last_complete
        self._next_read = now + HINTS_INTERVAL
        try:
            bar = menu.HintBar
            hints = [
                Hint(str(x.HelpText).strip(), tuple(str(y).lower() for y in x.InputActions))
                for x in (() if bar is None else bar.HintInfos)
                # The rest are elsewhere, like the arrows for switching tabs
                if not x.bStagePlaced
            ]
        except AttributeError as ex:
            logging.dev_warning(f"[Loot Level Editor] couldn't read the game's prompts: {ex}")
            self._last_complete = []
            return []
        except Exception:  # noqa: BLE001
            # If the game's halfway through changing them, they can have garbage in them
            return self._last_complete
        # Whenever these change, the game starts from nothing and adds them back over a few frames. The
        # one to close the menu's always last, so until that's there stick with what we had.
        if any(LAST_ACTION in x.actions for x in hints):
            self._last_complete = [x for x in hints if x.text]
        return self._last_complete

    def has_item(self, menu: UObject, hints: list[Hint] | None = None) -> bool:
        """Checks if there's an item highlighted which we can change."""
        if hints is None:
            hints = self._get_hints(menu)
        if hints:
            # The game only has prompts for these while there is
            names = {
                str(getattr(menu.Config, x)).lower()
                for x in ("InputAction_Drop", "InputAction_Inspect", "InputAction_TrashFavorite")
            }
            if not any(names.intersection(x.actions) for x in hints):
                return False
        state = get_highlighted(menu)
        return state is not None and is_supported(state)

    def _get_prompts(self, menu: UObject, hints: list[Hint]) -> list[Prompt]:
        now = time.monotonic()
        have_changed = hints != self._last_hints
        if have_changed:
            self._last_hints = hints
        if now >= self._next_check or have_changed:
            self._next_check = now + HIGHLIGHT_INTERVAL
            self._has_item = self.has_item(menu, hints)
        if now < self._note_end:
            return [Prompt("", self._note)]
        key = self.get_key(self._has_item, is_using_controller())
        if key is None:
            return []
        return [Prompt(key, "Edit Item" if self._has_item else "Paste Code")]

    def draw(self, hud: UObject, width: int, height: int) -> None:
        menu = get_inventory_menu()
        if menu is None:
            return
        if dialog.is_open():
            if dialog.find_open() is None:
                dialog.expire()
            return
        hints = self._get_hints(menu)
        scale = height / BASE_HEIGHT
        painter = self._painter
        painter.start(hud, scale)

        # Lay it out from the right, so it always ends just before the game's own
        right = float(DEFAULT_EDGE)
        if hints:
            widths = [HINT_KEY_WIDTH + painter.width_of(x.text, TEXT_SIZE) for x in hints]
            right = HINTS_END - sum(widths) - PROMPT_GAP * len(hints)
        right += width / scale / 2
        prompts = self._get_prompts(menu, hints)
        if not prompts:
            return
        x = right
        texts: list[tuple[str, float]] = []
        keys: list[tuple[str, float]] = []
        for prompt in reversed(prompts):
            x -= painter.width_of(prompt.text, TEXT_SIZE)
            texts.append((prompt.text, x))
            if prompt.key:
                x -= painter.key_width(prompt.key)
                keys.append((prompt.key, x))
            x -= PROMPT_GAP

        # Fades in from the left, then back out into the start of the game's own bar
        start, end = x - BAR_FADE + PROMPT_GAP, right + PROMPT_GAP
        step = BAR_FADE / BAR_STEPS
        for i in range(BAR_STEPS):
            alpha = BAR_ALPHA * (i + 0.5) / BAR_STEPS
            painter.rect((*BAR_COLOR, alpha), start + i * step, BAR_TOP, step, BAR_HEIGHT)
            painter.rect((*BAR_COLOR, BAR_ALPHA - alpha), end + i * step, BAR_TOP, step, BAR_HEIGHT)
        middle = end - start - BAR_FADE
        painter.rect((*BAR_COLOR, BAR_ALPHA), start + BAR_FADE, BAR_TOP, middle, BAR_HEIGHT)

        for key, left in keys:
            painter.key(key, left)
        for text, left in texts:
            painter.text(text, left, TEXT_SIZE)


prompts = Prompts()


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST_UNCONDITIONAL)
def draw_prompts(obj: UObject, args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    # Don't show up in other players' screens in split screen
    if (pc := get_pc(possibly_loading=True)) is None or obj.PlayerOwner != pc:
        return
    try:
        prompts.draw(obj, int(args.SizeX), int(args.SizeY))
        prompts.num_errors = 0
    except Exception as ex:  # noqa: BLE001
        # Something may have just been in the middle of changing, but don't spam the log if it's not
        prompts.num_errors += 1
        if prompts.num_errors == 1:
            traceback.print_exc()
        if prompts.num_errors >= MAX_ERRORS:
            logging.error(f"[Loot Level Editor] giving up on drawing the prompts: {ex!r}")
            prompts.clear()
            draw_prompts.disable()
