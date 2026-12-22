from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _lizard_connors_s_curse() -> list[AbilitySpec]:
    """Trample
    Lizard Formula — When Lizard, Connors's Curse enters, up to one other target creature loses all abilities and becomes a green Lizard creature with base power and toughness 4/4.

    PAR-342. Trample is the keyword catalogue's. The enters trigger is Oko's Elk template: three chained `grant_until`
    effects at ``rest_of_game`` (RULE 611.2a, no duration printed) on the one optional ("up to one", RULE 115.1a)
    other target creature, the later two reusing the first's pick (``previous_subject``). Layer 6 loses the abilities,
    layer 4 sets the creature type to Lizard with base 4/4 (RULE 613.4b), layer 5 sets the colour to green.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "trample"}, raw_text="Trample"),
        AbilitySpec("triggered", [
            EffectSpec("grant_until", {
                "target_kind": "other_creature", "optional": True, "duration": "rest_of_game",
                "static": {"type": "remove_all_abilities", "params": {}},
            }),
            EffectSpec("grant_until", {
                "previous_subject": True, "duration": "rest_of_game",
                "static": {"type": "type_change", "params": {"set_subtypes": ["Lizard"], "power": 4, "toughness": 4}},
            }),
            EffectSpec("grant_until", {
                "previous_subject": True, "duration": "rest_of_game",
                "static": {"type": "color_change", "params": {"colors": ["G"], "set": True}},
            }),
        ], trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
    ]


register("Lizard, Connors's Curse", _lizard_connors_s_curse)
