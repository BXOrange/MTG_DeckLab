from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...source_relative_filter import LANDWALK_OF_CHOSEN_TYPE


def _barbarian_guides() -> list[AbilitySpec]:
    """{2}{R}, {T}: Choose a land type. Target creature you control gains snow landwalk of the chosen type until end of
    turn. Return that creature to its owner's hand at the beginning of the next end step.

    MEC-198. The target is announced with the activation (RULE 602.2b); the land type is chosen as the ability resolves
    (RULE 608.2d, 2014 ruling), then the creature gains ``landwalk_granted`` of it with the ``snow`` supertype (RULE 205.4:
    blocked only if the defender controls a *snow* land of that type) until end of turn. The return is a delayed trigger
    (RULE 603.7) fixed on that creature, "the next end step", whoever's turn it is.
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("seq", {"effects": [
                {"type": "choose_for_source", "params": {"kind": "land_type"}},
                {"type": "combat_restriction_this_turn", "params": {
                    "target_kind": "creature_you_control",
                    "restriction": {"kind": "landwalk_granted", "landwalk": LANDWALK_OF_CHOSEN_TYPE,
                                    "filter": {"supertype": "snow"}}}},
                {"type": "create_delayed_trigger", "params": {
                    "step": "end", "scope": "any", "capture": "previous_targets",
                    "effects": [{"type": "return_to_hand", "params": {"target_kind": "creature"}}],
                    "description": "Barbarian Guides: Kreatur im nächsten Endsegment auf die Hand zurück",
                }},
            ]})],
            cost={"text": "{2}{R}, {T}"},
        ),
    ]


register("Barbarian Guides", _barbarian_guides)
