from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Loyalty costs of the three abilities.
_PLUS_TWO, _MINUS_TWO, _MINUS_TEN = 2, -2, -10


def _daretti_scrap_savant() -> list[AbilitySpec]:
    """+2: Discard up to two cards, then draw that many cards.
    −2: Sacrifice an artifact. If you do, return target artifact card from your graveyard to the battlefield.
    −10: You get an emblem with "Whenever an artifact is put into your graveyard from the battlefield, return that card to the
    battlefield at the beginning of the next end step."
    Daretti, Scrap Savant can be your commander.

    PAR-353 batch 8. The +2 and the −10 are the parser's (discard up to two, then draw that many; the emblem's trigger).
    The commander line is a deckbuilding permission (RULE 903.3) the card's own text carries. The −2: the target artifact
    card in the graveyard is announced with the activation (RULE 602.2b / 115.1), then at resolution `mark_event_log` opens
    the "this way" window (RULE 608.2c) and a mandatory `choose_objects` ``sacrifice`` of an artifact happens (ruling 2014-11-07: you choose
    which as it resolves and must sacrifice one if you control any); the return is gated on the sacrificed pool containing
    an artifact of yours ("If you do"), so with no artifact to sacrifice nothing returns. The artifact card sacrificed this way
    can't be the target, which was chosen first.
    """
    emblem_trigger = {
        "ability_kind": "triggered",
        "effects": [{"type": "delay_return_dying_subject", "params": {}}],
        "trigger": {"event": "DIES", "condition": {"subject": "group", "type": "artifact", "owner": "you"}},
    }
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("discard", {"count_max": 2, "then_draw_discarded": True})],
            cost={"loyalty": _PLUS_TWO},
            raw_text="+2: discard up to 2 cards, then draw that many cards.",
        ),
        AbilitySpec(
            "activated",
            [
                EffectSpec("mark_event_log", {}),
                EffectSpec("choose_objects", {"action": "sacrifice", "what": "artifact", "count": 1}),
                EffectSpec("return_from_graveyard", {
                    "target_kind": "graveyard_artifact", "destination": "battlefield",
                }, condition={"kind": "this_way_pool", "pool": "sacrificed", "card_type": "artifact", "of": "you"}),
            ],
            cost={"loyalty": _MINUS_TWO},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("create_emblem", {"ability": emblem_trigger})],
            cost={"loyalty": _MINUS_TEN},
            raw_text='−10: you get an emblem with "whenever an artifact is put into your graveyard from the battlefield, '
                     'return that card to the battlefield at the beginning of the next end step."',
        ),
    ]


register("Daretti, Scrap Savant", _daretti_scrap_savant)
