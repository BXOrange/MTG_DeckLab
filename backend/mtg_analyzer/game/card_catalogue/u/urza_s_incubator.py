from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _urza_s_incubator() -> list[AbilitySpec]:
    """As this artifact enters, choose a creature type.
    Creature spells of the chosen type cost {2} less to cast.

    — PAR-336. The choice is the parser's own claim (`choose_creature_type_on_enter`, stamping
    `GameObject.chosen_type`). The discount is `cost_reduction` over every player's spells (RULE 601.2f, unscoped
    "creature spells ...", unlike Herald's Horn's "you cast") with ``spell_filter: subtype_from_source``, which reads the
    chosen type fresh at each cast; authored rather than parsed because it is the only unscoped chosen-type
    discount, so a parser row would add a parser-emitted param key for one card.
    """
    return [
        AbilitySpec(
            "enter_replacement",
            [EffectSpec("choose_creature_type_on_enter", {})],
            raw_text="as ~ enters, choose a creature type.",
        ),
        AbilitySpec("static", [EffectSpec("cost_reduction", {
            "affects": "all_spells", "generic": 2, "spell_filter": {"card_type": "creature", "subtype_from_source": True},
        })]),
    ]


register("Urza's Incubator", _urza_s_incubator)
