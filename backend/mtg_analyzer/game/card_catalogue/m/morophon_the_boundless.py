from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _morophon_the_boundless() -> list[AbilitySpec]:
    """Changeling
    As Morophon enters, choose a creature type.
    Spells of the chosen type you cast cost {W}{U}{B}{R}{G} less to cast. This effect reduces only the amount of colored mana you pay.
    Other creatures you control of the chosen type get +1/+1.

    -- PAR-336. The choice and the anthem are the parser's own claims. The discount is `cost_reduction` over
    the controller's spells of the chosen type (`spell_filter: subtype_from_source`, read fresh at each cast) with the
    coloured channel `continuous.cost_reduction_for` returns (RULE 601.2f): one pip of each colour comes off and
    the generic part is untouched ("reduces only the amount of colored mana you pay"): ``colored_only`` turns off
    the RULE 118.7b/c spill every other coloured reduction has, so ``generic`` stays 0.
    """
    return [
        AbilitySpec(
            "enter_replacement",
            [EffectSpec("choose_creature_type_on_enter", {})],
            raw_text="as ~ enters, choose a creature type.",
        ),
        AbilitySpec("static", [EffectSpec("cost_reduction", {
            "affects": "your_spells", "generic": 0, "spell_filter": {"subtype_from_source": True},
            "colored": {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}, "colored_only": True,
        })]),
        AbilitySpec(
            "static",
            [EffectSpec("anthem", {
                "power": 1, "toughness": 1,
                "affects": {"zone": "battlefield", "of": "you", "filter": {
                    "card_type": "creature", "not_reference": True, "subtype_from_source": True}},
            })],
            raw_text="other creatures you control of the chosen type get +1/+1.",
        ),
    ]


register("Morophon, the Boundless", _morophon_the_boundless)
