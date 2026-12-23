from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Abilities you activate ... cost {2} less to activate."
_ACTIVATION_DISCOUNT = 2
#: "This effect can't reduce the mana in that cost to less than one mana." (RULE 601.2f: a reduction never takes the
#: total mana in the cost below this; an already one-mana or free cost is unaffected.)
_MINIMUM_MANA_AFTER_DISCOUNT = 1


def _zirda_the_dawnwaker() -> list[AbilitySpec]:
    """Companion — Each permanent card in your starting deck has an activated ability. (If this card is your chosen
    companion, you may put it into your hand from outside the game for {3} as a sorcery.)
    Abilities you activate that aren't mana abilities cost {2} less to activate. This effect can't reduce the mana in
    that cost to less than one mana.
    {1}, {T}: Target creature can't block this turn.

    PAR-353 batch 7. The companion line (RULE 702.139a) is a deckbuilding restriction and does nothing in a starting deck,
    as for the other companions in the catalogue (designating a companion is MEC-144, not part of a card). The discount is
    the activation-scoped `cost_reduction` static: every ability its controller activates (``activator: you``) except
    mana abilities (``except_mana_abilities``), {2} off the generic part of the cost, with ``min_total`` 1 as the floor
    (rulings 2020-04-17: {2} becomes {1}, {1}{R} becomes {R}, a cost of one mana or less is unchanged, so Zirda's own
    {1} ability stays {1}). The last ability is the parser's `cant_block_this_turn`.
    """
    return [
        AbilitySpec("static", [EffectSpec("cost_reduction", {
            "scope": "activation", "activator": "you", "generic": _ACTIVATION_DISCOUNT,
            "min_total": _MINIMUM_MANA_AFTER_DISCOUNT, "except_mana_abilities": True})]),
        AbilitySpec("activated", [EffectSpec("cant_block_this_turn", {"target_kind": "creature"})],
                    cost={"text": "{1}, {t}"}),
    ]


register("Zirda, the Dawnwaker", _zirda_the_dawnwaker)
