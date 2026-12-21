from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _hisoka_s_guard() -> list[AbilitySpec]:
    """You may choose not to untap this creature during your untap step.
    {1}{U}, {T}: Target creature you control other than this creature has shroud for as long as this creature remains tapped. (It can't be the target of spells or abilities.)

    PAR-342. The untap line is the parser's own reading. The grant is a floating layer-6 shroud (`grant_until`) whose
    RULE 611.2b duration ends the moment the Guard untaps (``source_tapped``); the Guard is tapped as the cost, so the
    effect is live as it resolves. "Other than this creature" is the ``not_reference`` target filter.
    """
    return [
        AbilitySpec("static", [EffectSpec("no_untap_optional", {})]),
        AbilitySpec(
            "activated",
            [EffectSpec("grant_until", {
                "static": {"type": "grant_keyword", "params": {"keywords": ["shroud"]}},
                "duration": "end_of_turn",  # replaced by the `condition` below (for as long as)
                "target_kind": "creature_you_control", "creature_filter": {"not_reference": True},
                "condition": {"kind": "source_tapped"},
            })],
            cost={"text": "{1}{U}, {T}"},
        ),
    ]


register("Hisoka's Guard", _hisoka_s_guard)
