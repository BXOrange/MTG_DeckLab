from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _due_respect() -> list[AbilitySpec]:
    """Permanents enter tapped this turn.
    Draw a card.

    RULE 614.1c / 611.2b: a floating `enters_tapped_static` over every permanent until end of turn. Permanents that
    entered before this resolved are untouched (official ruling 2011-06-01): the effect only reads entries.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("grant_until", {
                "duration": "end_of_turn", "target_kind": None,
                "static": {"type": "enters_tapped_static",
                           "params": {"affects": {"zone": "battlefield", "of": "any", "filter": {}}}},
            }),
            EffectSpec("draw", {"count": 1}),
        ]),
    ]


register("Due Respect", _due_respect)
