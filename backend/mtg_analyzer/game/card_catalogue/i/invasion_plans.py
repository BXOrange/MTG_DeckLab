from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _invasion_plans() -> list[AbilitySpec]:
    """All creatures block each combat if able.
    The attacking player chooses how each creature blocks each combat.

    — MEC-182 (RULE 509.1). The first line is the parser's own `must_block_if_able` group static. The second is a global
    `combat_restriction` of kind `attacking_player_chooses_blocks` riding the permanent (like Silent Arbiter's
    `max_blockers_total`): `GameEngine.block_declaration_chooser` hands every defending player's declaration to the active
    player, and the ordinary RULE 509.1a-c validation still applies to what they declare.
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("combat_restriction", {
                "kind": "must_block_if_able",
                "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature"}},
            })],
            raw_text="all creatures block each combat if able.",
        ),
        AbilitySpec(
            "static", [EffectSpec("combat_restriction", {"kind": "attacking_player_chooses_blocks", "affects": "self"})],
            raw_text="the attacking player chooses how each creature blocks each combat.",
        ),
    ]


register("Invasion Plans", _invasion_plans)
