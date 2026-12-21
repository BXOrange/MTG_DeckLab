from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _curse_of_death_s_hold() -> list[AbilitySpec]:
    """Enchant player
    Creatures enchanted player controls get -1/-1.

    PAR-342. "Enchant player" is the Aura's cast-time keyword. The static is an `anthem` over the new ``enchanted_player``
    selector scope (RULE 303.4: the player this Aura is attached to), so it follows the Aura and lapses with it.
    """
    return [
        AbilitySpec("static", [EffectSpec("anthem", {
            "power": -1, "toughness": -1,
            "affects": {"zone": "battlefield", "of": "enchanted_player", "filter": {"card_type": "creature"}}})]),
    ]


register("Curse of Death's Hold", _curse_of_death_s_hold)
