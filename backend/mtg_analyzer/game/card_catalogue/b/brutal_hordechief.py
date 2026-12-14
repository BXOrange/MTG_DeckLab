from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _brutal_hordechief() -> list[AbilitySpec]:
    """Whenever a creature you control attacks, defending player loses 1 life and you gain 1 life.
    {3}{R/W}{R/W}: Creatures your opponents control block this turn if able, and you choose how those creatures block.

    — MEC-182 (RULE 509.1, 509.1c). The trigger is the parser's own. The ability grants every opponent creature
    `must_block_if_able` for the turn (`combat_restriction_this_turn`'s group form) and installs
    `choose_blocks_this_turn`, so the controller declares each opponent's blocks; the requirement is enforced against
    that declaration when the step ends.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("lose_life", {"amount": 1, "player": {"of": "attacked_player"}}), EffectSpec("gain_life", {"amount": 1})],
            trigger={"event": EventType.ATTACKS,
                     "condition": {"subject": "group", "controller": "you", "other": False, "type": "creature"}},
            raw_text="whenever a creature you control attacks, defending player loses 1 life and you gain 1 life.",
        ),
        AbilitySpec(
            "activated",
            [
                EffectSpec("combat_restriction_this_turn", {
                    "selector": {"zone": "battlefield", "of": "opponents", "filter": {"card_type": "creature"}},
                    "restriction": {"kind": "must_block_if_able"},
                }),
                EffectSpec("choose_blocks_this_turn", {}),
            ],
            cost={"text": "{3}{R/W}{R/W}"},
        ),
    ]


register("Brutal Hordechief", _brutal_hordechief)
