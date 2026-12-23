from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _starfall_invocation() -> list[AbilitySpec]:
    """Gift a card (You may promise an opponent a gift as you cast this spell. If you do, they draw a card before its other
    effects.)
    Destroy all creatures. If the gift was promised, return a creature card put into your graveyard this way to the
    battlefield under your control.

    PAR-353 batch 8. Gift a card is the keyword catalogue's (RULE 702.174; the opponent's draw happens first, at
    resolution, ruling 2024-07-26). The body is Necromantic Selection's shape: `destroy` over every creature records what it
    destroyed (RULE 608.2c "this way"), then `return_from_graveyard` with ``pick`` + ``moved_pool`` lets the controller
    choose one creature card from exactly those, restricted to the caster's own graveyard (``graveyard_creature``, so
    "put into your graveyard": an opponent's destroyed creatures, tokens and survivors are never offered) and puts it onto
    the battlefield under their control. Gated on ``gift_promised`` (RULE 608.2c); the choice is made as the spell
    resolves with no priority in between (ruling).
    """
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("destroy", {"group": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature"}}}),
                EffectSpec("return_from_graveyard", {
                    "target_kind": "graveyard_creature", "destination": "battlefield", "under_your_control": True,
                    "pick": True, "moved_pool": True,
                }, condition={"gift_promised": True}),
            ],
        ),
    ]


register("Starfall Invocation", _starfall_invocation)
