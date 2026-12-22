from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Time counters put on the exiled card ("Put four time counters on the exiled card", RULE 122.1).
_JHOIRA_TIME_COUNTERS = 4


def _jhoira_of_the_ghitu() -> list[AbilitySpec]:
    """{2}, Exile a nonland card from your hand: Put four time counters on the exiled card. If it doesn't have
    suspend, it gains suspend. (At the beginning of your upkeep, remove a time counter. When the last is removed, you
    may cast it without paying its mana cost. If it's a creature, it has haste.)

    — MEC-188 (RULE 702.62a, 118.12 cost / 400.7). The cost is the fixed-count "exile a card from your hand" cost
    narrowed to nonland (`ActivationCost.exile_hand_filter`, the dict key beside ``text``); paying it records the
    exact exile visit of the card, which `time_counters_on_exiled` (``from_cost_exiled``) reads as "the exiled card"
    when the ability resolves, so a card that left exile in response gets nothing.
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("time_counters_on_exiled", {
                "count": _JHOIRA_TIME_COUNTERS, "grant_suspend": True, "from_cost_exiled": True,
            })],
            cost={"text": "{2}, Exile a card from your hand", "exile_hand_filter": "nonland"},
        ),
    ]


register("Jhoira of the Ghitu", _jhoira_of_the_ghitu)
