from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _watchdog() -> list[AbilitySpec]:
    """This creature blocks each combat if able.
    As long as this creature is untapped, all creatures attacking you get -1/-0.

    PAR-342. The block requirement is the parser's own reading. The second line is not a trigger (official ruling): an
    `anthem` of -1/-0 over the creatures attacking its controller (``attacking_you``, RULE 506.2), gated by
    ``active_if`` ``source_untapped`` and re-read on every layer pass (RULE 613.4c).
    """
    return [
        AbilitySpec("static", [EffectSpec("combat_restriction", {"kind": "must_block_if_able", "affects": "self"})]),
        AbilitySpec("static", [EffectSpec("anthem", {
            "power": -1, "toughness": 0,
            "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "attacking_you": True}},
            "active_if": {"kind": "source_untapped"},
        })]),
    ]


register("Watchdog", _watchdog)
