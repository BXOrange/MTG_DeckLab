from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "the top two cards of your library"
_TOP_CARDS = 2


def _become_anonymous() -> list[AbilitySpec]:
    """Exile target nontoken creature you own and the top two cards of your library in a face-down pile, shuffle that pile,
    then cloak those cards. They enter tapped.

    Rulings (2024-07-05): the pile is shuffled to disguise which card is which; the cloaked cards are 2/2 face-down creatures
    with ward {2} that the controller may look at. `face_down_pile` with a RULE 115 target (the Jeskai Infiltrator shape),
    ``kind: cloak`` and the tapped battlefield destination (PAR-330)."""
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("face_down_pile", {"from_zone": "library", "count": _TOP_CARDS, "target_kind": "nontoken_creature_you_own",
                                          "destination": "battlefield_tapped", "kind": "cloak"}),
        ]),
    ]


register("Become Anonymous", _become_anonymous)
