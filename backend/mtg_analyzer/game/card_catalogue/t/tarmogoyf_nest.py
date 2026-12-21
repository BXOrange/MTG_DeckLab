from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _tarmogoyf_nest() -> list[AbilitySpec]:
    """Enchant land
    Enchanted land has "{1}{G}, {T}: Create a Tarmogoyf token." (It's a {1}{G} Lhurgoyf creature with "Tarmogoyf's power is equal to the number of card types among cards in all graveyards and its toughness is equal to that number plus 1.")

    PAR-342. `grant_activated_ability` on the attached land (its ``taps_self`` taps the land, not the Aura); the body is
    `create_token_copy_of_named` for the real Tarmogoyf card (RULE 111.10: a token with the named card's
    characteristics, so the characteristic-defining P/T comes with it).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "enchant", "quality": "land"}, raw_text="Enchant land"),
        AbilitySpec("static", [EffectSpec("grant_activated_ability", {
            "affects": "attached_permanent",
            "cost": {"mana": "{1}{G}", "taps_self": True},
            "grant_effects": [{"type": "create_token_copy_of_named", "params": {"card_name": "Tarmogoyf"}}],
        })]),
    ]


register("Tarmogoyf Nest", _tarmogoyf_nest)
