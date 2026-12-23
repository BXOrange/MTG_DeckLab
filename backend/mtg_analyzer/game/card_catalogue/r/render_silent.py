from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _render_silent() -> list[AbilitySpec]:
    """Counter target spell. Its controller can't cast spells this turn.

    PAR-353 batch 6. `counter` then a floating `cast_prohibition` (Silence's shape) bound to one player: the static's
    ``player_id: {"kind": "previous_target_controller"}`` (a sentinel the grant resolves) names the countered spell's controller (RULE 608.2h: its controller as
    it last existed on the stack). An uncounterable target is still a legal target, so the prohibition applies even when
    the counter does nothing (ruling 2013-04-15). It stops casting only; abilities and land plays stay legal (RULE 601).
    """
    return [AbilitySpec("spell_effect", [EffectSpec("seq", {"effects": [
        {"type": "counter", "params": {}},
        {"type": "grant_until", "params": {
            "duration": "end_of_turn", "target_kind": None,
            "static": {"type": "cast_prohibition", "params": {
                "scope": "all", "player_id": {"kind": "previous_target_controller"}}},
        }},
    ]})])]


register("Render Silent", _render_silent)
