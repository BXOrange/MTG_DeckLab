from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _varragoth_bloodsky_sire() -> list[AbilitySpec]:
    """Deathtouch
    Boast — {1}{B}: Target player searches their library for a card, then shuffles and puts that card on top.
    (Activate only if this creature attacked this turn and only once each turn.)

    Deathtouch is the keyword catalogue's. The boast shell is the parser's own (RULE 702.142a: an
    `activation_condition_marker` ``source_attacked_this_turn`` plus the once-per-turn marker, as Tuskeri Firewalker
    claims it); the body is Scheming Symmetry's targeted `search` (RULE 701.19a: the targeted player, who may be the
    controller, searches and answers) with the found card put on top of that library after the shuffle.
    """
    return [
        AbilitySpec(
            "activated",
            [
                EffectSpec("search", {
                    "criteria": "", "destination": "library_top", "player_from_target": True,
                    "target_any_player": True, "target_searches": True, "optional": False,
                }),
                EffectSpec("activation_condition_marker", {"condition": {"kind": "source_attacked_this_turn"}}),
                EffectSpec("once_per_turn_marker", {"keyword": "boast"}),
            ],
            cost={"text": "{1}{B}"},
            raw_text="boast — {1}{b}: target player searches their library for a card, then shuffles and puts that "
                     "card on top.",
        ),
    ]


register("Varragoth, Bloodsky Sire", _varragoth_bloodsky_sire)
