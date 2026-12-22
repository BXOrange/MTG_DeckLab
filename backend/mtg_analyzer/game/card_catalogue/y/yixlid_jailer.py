from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _yixlid_jailer() -> list[AbilitySpec]:
    """Cards in graveyards lose all abilities.

    MEC-197. The layer-6 `remove_all_abilities` (RULE 613.1f) aimed at the graveyard zone of every player. A graveyard
    card is not run through the battlefield layers, so `continuous._apply_graveyard_ability_loss` stamps
    `GameObject.loses_all_abilities` on it, the one predicate flashback/escape (`_graveyard_cast_keyword`), dredge,
    unearth and graveyard-functioning triggers already read. Abilities that grant a cast from the graveyard stay
    (the ruling: only the card's own flashback is stopped), and a card keeps what it has on the battlefield.
    """
    return [AbilitySpec("static", [EffectSpec("remove_all_abilities", {
        "affects": {"zone": "graveyard", "of": "any", "filter": {}},
    })], raw_text="cards in graveyards lose all abilities.")]


register("Yixlid Jailer", _yixlid_jailer)
