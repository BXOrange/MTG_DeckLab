from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _homarid_warrior() -> list[AbilitySpec]:
    """{U}: This creature gains shroud until end of turn and doesn't untap during your next untap step. Tap it. (A creature with shroud can't be the target of spells or abilities.)

    PAR-342. Three untargeted clauses on the source: a layer-6 shroud grant until end of turn (`grant_until`,
    ``self_subject``), the `skip_next_untap` stamp (RULE 502.3) and the tap. It taps when the ability resolves even if
    it was already tapped, which is a no-op then (official ruling); a Tap is not a cost here.
    """
    return [AbilitySpec(
        "activated",
        [
            EffectSpec("grant_until", {
                "static": {"type": "grant_keyword", "params": {"keywords": ["shroud"]}},
                "duration": "end_of_turn", "target_kind": None, "self_subject": True,
            }),
            EffectSpec("skip_next_untap", {"target_kind": None}),
            EffectSpec("tap", {"target_kind": "source", "untap": False}),
        ],
        cost={"text": "{U}"},
    )]


register("Homarid Warrior", _homarid_warrior)
