from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "deals 2 damage to target creature with flying", "You gain 3 life", "up to four target cards".
_FLIER_DAMAGE = 2
_LIFE_GAINED = 3
_MAX_CARDS_BOTTOMED = 4


def _bow_of_nylea() -> list[AbilitySpec]:
    """Attacking creatures you control have deathtouch.
    {1}{G}, {T}: Choose one —
    • Put a +1/+1 counter on target creature.
    • Bow of Nylea deals 2 damage to target creature with flying.
    • You gain 3 life.
    • Put up to four target cards from your graveyard on the bottom of your library in any order.

    PAR-353 batch 8. The deathtouch grant is the parser's static. The activated ability is a RULE 700.2 modal ability
    (the Umezawa's Jitte shape): one mode is chosen as it is put on the stack, before its targets. Mode 1 is `add_counters` on a
    creature, mode 2 `damage` to a creature with flying (``creature_filter: keyword flying``, checked on announcement and
    again on resolution, RULE 608.2b), mode 3 plain `gain_life`. Mode 4 is `return_to_library` at the ``bottom`` of up to
    four target cards of your own graveyard (``graveyard_card``, ``optional`` for "up to") with ``any_order`` (the hook added
    with this card, RULE 401.4: once they are all there the player arranges them).
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("grant_keyword", {
                "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "attacking": True}},
                "keywords": ["deathtouch"]})],
            raw_text="attacking creatures you control have deathtouch.",
        ),
        AbilitySpec(
            "activated",
            [],
            cost={"mana": "{1}{G}", "taps_self": True},
            modes={
                "choose": 1,
                "options": [
                    [EffectSpec("add_counters", {"target_kind": "creature", "kind": "+1/+1", "count": 1})],
                    [EffectSpec("damage", {"amount": _FLIER_DAMAGE, "target_kind": "creature",
                                           "creature_filter": {"keyword": "flying"}})],
                    [EffectSpec("gain_life", {"amount": _LIFE_GAINED})],
                    [EffectSpec("return_to_library", {
                        "target_kind": "graveyard_card", "position": "bottom", "count": _MAX_CARDS_BOTTOMED,
                        "optional": True, "any_order": True})],
                ],
                "descriptions": [
                    "Put a +1/+1 counter on target creature.",
                    "Bow of Nylea deals 2 damage to target creature with flying.",
                    "You gain 3 life.",
                    "Put up to four target cards from your graveyard on the bottom of your library in any order.",
                ],
            },
        ),
    ]


register("Bow of Nylea", _bow_of_nylea)
