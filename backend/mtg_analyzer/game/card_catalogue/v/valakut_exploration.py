from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "cards exiled with ~" (RULE 607.2a): the cards of the source's linked exile pool still in exile.
_CARDS_EXILED_WITH_SOURCE = {"zone": "exile", "of": "any", "linked_exile": True}


def _valakut_exploration() -> list[AbilitySpec]:
    """Landfall — Whenever a land you control enters, exile the top card of your library. You may play that card for as long as it remains exiled.
    At the beginning of your end step, if there are cards exiled with this enchantment, put them into their owner's graveyard, then this enchantment deals that much damage to each opponent.

    — PAR-336. The landfall line is the parser's own claim. The end-step line is one intervening-if trigger (RULE 603.4:
    cards are still linked at resolution, `control_count` over the linked-exile pool) whose body binds the pool's size
    first (``bind`` ``n``, RULE 608.2h: "that much" is the number of cards put into the graveyard, counted before they
    move), then moves every linked card (`linked_exile_move`, RULE 607.2a) and deals ``$n`` damage to each opponent.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("exile_top_of_library", {"face_down": False, "player_selector": "controller", "count": 1,
                                                 "position": "top"}),
             EffectSpec("cast_window_exiled_pool", {"standing": True})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD,
                     "condition": {"subject": "group", "controller": "you", "other": False, "type": "land"}},
            raw_text="whenever a land you control enters, exile the top card of your library. you may play that card "
                     "for as long as it remains exiled.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("bind", {
                "name": "n",
                "amount": {"kind": "count_selector", "selector": dict(_CARDS_EXILED_WITH_SOURCE)},
                "effects": [
                    {"type": "linked_exile_move", "params": {"destination": "graveyard", "all_cards": True}},
                    {"type": "damage", "params": {"amount": "$n", "selector": "each_opponent"}},
                ],
            })],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}, "phase_relation": "you",
                     "active_if": {"kind": "control_count", "selector": dict(_CARDS_EXILED_WITH_SOURCE), "min": 1}},
            raw_text="at the beginning of your end step, if there are cards exiled with ~, put them into their owner's "
                     "graveyard, then ~ deals that much damage to each opponent.",
        ),
    ]


register("Valakut Exploration", _valakut_exploration)
