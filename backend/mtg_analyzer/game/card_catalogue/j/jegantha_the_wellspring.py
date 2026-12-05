from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec
from ...card_registry.core import register


def _jegantha_the_wellspring() -> list[AbilitySpec]:
    """Companion — No card in your starting deck has more than one of the same mana symbol in its mana cost. (If this card is your chosen companion, you may put it into your hand from outside the game for {3} as a sorcery.)
    {T}: Add {W}{U}{B}{R}{G}. This mana can't be spent to pay generic mana costs.

    The mana ability is read off the oracle text by `game/mana_abilities.py`, so there is no spec to register.
    Companion functions only outside the game (RULE 702.139a): in a starting deck it does nothing. Designating
    a companion is not modelled (MEC-144).
    """
    return []


register("Jegantha, the Wellspring", _jegantha_the_wellspring)
