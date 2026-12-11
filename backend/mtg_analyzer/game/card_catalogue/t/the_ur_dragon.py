from __future__ import annotations

from ....models.cards.card_query import PERMANENT_CARD_TYPES
from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The printed discount, in generic mana.
_DISCOUNT = 1


def _the_ur_dragon() -> list[AbilitySpec]:
    """Eminence — As long as The Ur-Dragon is in the command zone or on the battlefield, other Dragon spells you cast cost {1} less to cast.
    Flying
    Whenever one or more Dragons you control attack, draw that many cards, then you may put a permanent card from your hand onto the battlefield.

    Eminence is a ``cost_reduction`` carrying ``from_command_zone`` (RULE 112.6: `continuous._battlefield_static_abilities`
    collects the marked ability from the command zone) and ``other_spells``, filtered by ``spell_subtype`` (the Ur-Sphinx
    shape). The attack trigger is the parser's own reading: a `bind` of the attackers-declared count (RULE 508.1) feeding
    ``draw`` and an "up to one" pick from hand. The parser's own criteria ``{"type": "permanent"}`` matches no card
    (``permanent`` is not a type-line word), so the pick uses the RULE 110.4 permanent types, as Anticausal Vestige.
    """
    return [
        AbilitySpec("static", [EffectSpec("cost_reduction", {
            "generic": _DISCOUNT, "spell_subtype": "dragon", "from_command_zone": True, "other_spells": True,
        })]),
        AbilitySpec(
            "triggered",
            [EffectSpec("bind", {"name": "attack_count", "amount": {"kind": "attackers_declared"}, "effects": [
                {"type": "draw", "params": {"count": "$attack_count"}},
                {"type": "put_from_hand_onto_battlefield", "params": {"criteria": {"type": sorted(PERMANENT_CARD_TYPES)}, "count": 1}},
            ]})],
            trigger={"event": EventType.ATTACKERS_DECLARED, "condition": {"subject": "you"},
                     "attackers_declared": {"filter": {"subtype": "dragon"}, "min": 1}},
        ),
    ]


register("The Ur-Dragon", _the_ur_dragon)
