from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _descendants_path() -> list[AbilitySpec]:
    """At the beginning of your upkeep, reveal the top card of your library. If it's a creature card that shares a creature type with a creature you control, you may cast it without paying its mana cost. If you don't cast it, put it on the bottom of your library.

    PAR-353. RULE 701.20: the top card is revealed and stays on top when it doesn't qualify (official ruling 2012-05-01:
    only a qualifying card is bottomed). The gate is `revealed_shares_creature_type_with_yours` (a creature card, RULE
    205.3m: a Kindred card has creature types but isn't one; Changeling shares with everything). The cast is the ordinary
    free cast from the library (RULE 118.9, 601.2; X is 0, additional costs are paid) offered through the resolution
    play, which puts the card on the bottom when the offer closes without a cast (`bottom_if_not_cast`).
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("reveal_top", {"whose": "you"}),
                EffectSpec("if_else", {
                    "condition": {"kind": "revealed_shares_creature_type_with_yours"},
                    "then": [{"type": "cast_revealed_free", "params": {"bottom_if_not_cast": True}}],
                    "else": [],
                }),
            ],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
            raw_text="at the beginning of your upkeep, reveal the top card of your library. if it's a creature card that "
                     "shares a creature type with a creature you control, you may cast it without paying its mana "
                     "cost. if you don't cast it, put it on the bottom of your library.",
        ),
    ]


register("Descendants' Path", _descendants_path)
