"""RULE 606.3: how many loyalty abilities of each planeswalker a player may activate in a turn."""
from __future__ import annotations

#: RULE 606.3: a planeswalker's controller may activate only one of its loyalty abilities each turn, unless an effect
#: says otherwise.
BASE_LOYALTY_ACTIVATIONS = 1
#: The ``ability_kind`` of an `extra_land_drop` static / `extra_land_play` effect that raises the loyalty limit.
LOYALTY_KIND = "loyalty"


def static_extra_loyalty_activations(state, player) -> int:
    """Oath of Teferi's "twice each turn rather than only once": a standing rule that sets the limit, not a count
    added per source, so two Oaths still allow two (Oath of Teferi ruling 2018-04-27). The largest grant wins."""
    from . import continuous, static_conditions  # function-scoped: continuous imports the effects package

    best = 0
    for ability in continuous._battlefield_static_abilities(state):
        if ability.layer != "extra_land_drop" or ability.params.get("ability_kind") != LOYALTY_KIND:
            continue
        if continuous._static_ability_ceased(ability):
            continue
        gate = ability.params.get("active_if")
        if gate and not static_conditions.condition_holds(gate, state, ability.source, ability.source.controller_id):
            continue
        if ability.affects == "each_player" or getattr(ability.source, "controller_id", None) == player.id:
            best = max(best, int(ability.params.get("count", 1)))
    return best


def loyalty_activation_limit(state, player) -> int:
    """RULE 606.3: loyalty activations ``player`` may make this turn for each planeswalker they control. The Chain
    Veil's resolutions each add one more and stack with each other and with the static (its 2014-07-18 rulings); the
    limit is read at activation, so a planeswalker that arrives later in the turn gets it too."""
    return (BASE_LOYALTY_ACTIVATIONS + static_extra_loyalty_activations(state, player)
            + player.extra_loyalty_activations_this_turn)
