from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 702.150 / ability word "delirium": four or more card types among the cards in your graveyard.
_DELIRIUM_CARD_TYPES = 4


def _demonic_counsel() -> list[AbilitySpec]:
    """Search your library for a Demon card, reveal it, put it into your hand, then shuffle.
    Delirium — If there are four or more card types among cards in your graveyard, instead search your library for any card, put it into your hand, then shuffle.

    RULE 608.2c: the delirium check is made once as the spell resolves ("instead"), so it is an `if_else` over the two
    searches; the condition is the static `card_types_in_graveyard_at_least` Delirium row.
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("if_else", {
            "condition": {"kind": "card_types_in_graveyard_at_least", "amount": _DELIRIUM_CARD_TYPES},
            "then": [{"type": "search", "params": {"criteria": "", "destination": "hand", "reveal": True}}],
            "else": [{"type": "search", "params": {"criteria": {"type": "Demon"}, "destination": "hand",
                                                    "reveal": True}}],
        })]),
    ]


register("Demonic Counsel", _demonic_counsel)
