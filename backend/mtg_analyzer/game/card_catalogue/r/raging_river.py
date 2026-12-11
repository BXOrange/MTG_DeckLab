from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _raging_river() -> list[AbilitySpec]:
    """Whenever one or more creatures you control attack, each defending player divides all creatures without flying they
    control into a "left" pile and a "right" pile. Then, for each attacking creature you control, choose "left" or "right."
    That creature can't be blocked this combat except by creatures with flying and creatures in a pile with the chosen label.

    Rulings (2008-05-01): a creature that enters afterwards cannot block a creature that was attacking when the ability
    resolved (it is in no pile); a creature put onto the battlefield attacking afterwards is unrestricted. The `separate_piles`
    flow with the ``block_labels`` fate: each defending player separates, then the controller labels each attacker
    (`GameState.attacker_block_limits_this_combat`, checked in `GameEngine.can_block`) (PAR-330)."""
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("separate_piles", {"set": "creatures_without_flying", "owners": "defending_players",
                                           "separator": "owner", "chooser": "you", "chosen_fate": "block_labels"})],
            trigger={"event": EventType.ATTACKERS_DECLARED, "condition": {"subject": "you"}},
        ),
    ]


register("Raging River", _raging_river)
