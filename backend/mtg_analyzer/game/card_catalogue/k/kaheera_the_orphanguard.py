from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kaheera_the_orphanguard() -> list[AbilitySpec]:
    """Companion — Each creature card in your starting deck is a Cat, Elemental, Nightmare, Dinosaur, or Beast card. (If this card is your chosen companion, you may put it into your hand from outside the game for {3} as a sorcery.)
    Vigilance
    Each other creature you control that's a Cat, Elemental, Nightmare, Dinosaur, or Beast gets +1/+1 and has vigilance.

    The companion line functions only outside the game (RULE 702.139a): in a starting deck it does nothing, and designating
    a companion is not modelled (MEC-144, as for Jegantha). The lord static is the parser's own claim; Vigilance is a keyword.
    """
    group = {'zone': 'battlefield', 'of': 'you', 'filter': {'card_type': 'creature', 'not_reference': True, 'subtype_any': ['Cat', 'Elemental', 'Nightmare', 'Dinosaur', 'Beast']}}
    return [
        AbilitySpec(
            'static',
            [EffectSpec('anthem', {"power": 1, "toughness": 1, "affects": dict(group)}), EffectSpec('grant_keyword', {"keywords": ['vigilance'], "affects": dict(group)})],
            raw_text="each other creature you control that's a cat, elemental, nightmare, dinosaur, or beast gets +1/+1 and has vigilance.",
        ),
    ]


register("Kaheera, the Orphanguard", _kaheera_the_orphanguard)
