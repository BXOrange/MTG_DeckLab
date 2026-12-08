from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_EACH_CREATURE = {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}


def _galadriel_s_dismissal() -> list[AbilitySpec]:
    """Kicker {2}{W}
    Target creature phases out. If this spell was kicked, each creature target player controls phases out instead.

    — PAR-336. Kicker is the keyword catalogue's. One `if_else` over the kicked flag (RULE 702.33): the plain branch
    phases out a targeted creature, the kicked one every creature of a targeted player (`phase_out` ``group_player``,
    RULE 702.26). The two branches announce different targets, so `IfElseEffect.target_specs` takes the branch the cast
    already decided (RULE 601.2c, `announced_state`): a kicked cast targets only the player, an unkicked one only the
    creature.
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("if_else", {
            "condition": {"kind": "kicked", "min": 1},
            "then": [{"type": "phase_out", "params": {"selector": dict(_EACH_CREATURE), "group_player": "player"}}],
            "else": [{"type": "phase_out", "params": {"target_kind": "creature"}}],
        })]),
    ]


register("Galadriel's Dismissal", _galadriel_s_dismissal)
