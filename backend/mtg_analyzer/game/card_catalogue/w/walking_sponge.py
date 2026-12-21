from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _walking_sponge() -> list[AbilitySpec]:
    """{T}: Target creature loses your choice of flying, first strike, or trample until end of turn.

    RULE 608.2d: the controller picks the keyword as the ability resolves (not on casting), and the target loses
    only that one (`keyword_options_removed`).
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("pump", {
                "keyword_options": ["flying", "first_strike", "trample"], "keyword_options_removed": True,
                "target_kind": "creature",
            })],
            cost={"text": "{T}"},
        ),
    ]


register("Walking Sponge", _walking_sponge)
