from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _forgotten_monument() -> list[AbilitySpec]:
    """{T}: Add {C}.
    Other Caves you control have "{T}, Pay 1 life: Add one mana of any color."

    PAR-342. The printed {T}: Add {C} is read from the card by `mana_abilities.py`. The grant is `grant_mana_ability` with
    a non-{T}-only cost (Goldspan Dragon's shape, RULE 605.1a: a mana ability with no target), over the Caves (a *land*
    subtype, RULE 205.3i) you control other than this land.
    """
    return [AbilitySpec("static", [EffectSpec("grant_mana_ability", {
        "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "land", "subtype": "Cave", "not_reference": True}},
        "cost": {"text": "{T}, Pay 1 life"},
        "mana": [{color: 1} for color in ("W", "U", "B", "R", "G")],
    })])]


register("Forgotten Monument", _forgotten_monument)
