"""Everything in the mod's options menu."""

from __future__ import annotations

from mods_base import BoolOption

legit_only = BoolOption(
    "Legit Codes Only",
    True,
    description=(
        "Only lets you paste or duplicate items which the game could have created itself."
    ),
)
options = (legit_only,)
