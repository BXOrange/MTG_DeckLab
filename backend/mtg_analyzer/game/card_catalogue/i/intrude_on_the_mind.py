from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Reveal the top five cards of your library."
_REVEALED = 5


def _intrude_on_the_mind() -> list[AbilitySpec]:
    """Reveal the top five cards of your library and separate them into two piles. An opponent chooses one of those piles.
    Put that pile into your hand and the other into your graveyard. Create a 0/0 colorless Thopter artifact creature token
    with flying, then put a +1/+1 counter on it for each card put into your graveyard this way.

    Rulings (2024-02-02): the controller picks which opponent chooses; one pile may take every card and leave the other
    empty. The piles are `reveal_split_piles` (controller divides); the token is its ``then_specs`` tail, counted from the
    cards the graveyard fate actually moved (PAR-330)."""
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("reveal_split_piles", {
                "count": _REVEALED, "reveal": True, "divider": "you",
                "then_specs": [{"type": "create_token", "params": {
                    "count": 1, "power": 0, "toughness": 0, "colors": [], "subtypes": ["Thopter"],
                    "keywords": ["flying"], "token_name": "Thopter", "is_artifact": True,
                    "extra_counters": {"kind": "+1/+1", "count_from_context": "cards_put_into_graveyard_this_way"}}}],
            }),
        ]),
    ]


register("Intrude on the Mind", _intrude_on_the_mind)
