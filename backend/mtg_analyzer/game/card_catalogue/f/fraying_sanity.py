from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _fraying_sanity() -> list[AbilitySpec]:
    """Enchant player
    At the beginning of each end step, enchanted player mills X cards, where X is the number of cards put into their
    graveyard from anywhere this turn.

    -- PAR-342. "Enchant player" is the Aura's cast-time keyword. The trigger is any player's ``end`` step-begin
    (no ``phase_relation``: "each end step"). A `bind` measures X as the ability resolves (official ruling 2017-07-14:
    X is determined only on resolution, so a second Fraying Sanity counts the first one's milled cards) with
    `event_count` over the turn's `PUT_INTO_GRAVEYARD` events whose owner is ``of: enchanted_player`` (Cruel
    Calculations' per-player graveyard tally, RULE 109.5): cards that have since left the graveyard still count, and
    a token never was a card (``nontoken``). The mill is the new ``enchanted_player`` selector of `MillEffect`.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("bind", {
                "name": "n",
                "amount": {"kind": "event_count", "of": "enchanted_player", "trigger": {
                    "event": "PUT_INTO_GRAVEYARD",
                    "condition": {"subject": "group", "controller": "you", "other": False, "nontoken": True}}},
                "effects": [{"type": "mill", "params": {"count": "$n", "selector": "enchanted_player"}}],
            })],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}},
            raw_text="at the beginning of each end step, enchanted player mills x cards, where x is the number of "
                     "cards put into their graveyard from anywhere this turn.",
        ),
    ]


register("Fraying Sanity", _fraying_sanity)
