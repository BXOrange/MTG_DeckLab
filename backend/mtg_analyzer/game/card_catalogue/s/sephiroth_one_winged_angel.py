from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "target opponent": the same player pool the parser reads for the front face's drain.
_TARGET_OPPONENT = {"pools": [{"object": "player", "zone": None, "scope": "not_you",
                               "honours": ["active_player", "player_relation"]}]}


def _sephiroth_one_winged_angel() -> list[AbilitySpec]:
    """Flying
    Super Nova — As this creature transforms into Sephiroth, One-Winged Angel, you get an emblem with "Whenever a creature dies, target opponent loses 1 life and you gain 1 life."
    Whenever Sephiroth attacks, you may sacrifice any number of other creatures. If you do, draw that many cards.

    The back face of Sephiroth, Fabled SOLDIER (RULE 712.8b: a transform card's back half binds as its own card, so it is
    registered under its own name; the front is parser `MODELED`). Flying is the keyword catalogue's. The emblem
    (RULE 114.2) is created by a `TRANSFORMED` self trigger instead of at the instant of the turn-over: the printed "as
    this creature transforms" is a static instruction no replacement here models, and the emblem is the same either way. The
    emblem's own ability is the front face's drain with a "a creature dies" head. The attack trigger is God-Eternal
    Bontu's `sacrifice_chosen_then` (RULE 701.21: any number, zero included, others only) feeding `draw` the number
    actually sacrificed.
    """
    drain = [
        {"type": "lose_life", "params": {"amount": 1, "target_kind": _TARGET_OPPONENT}},
        {"type": "gain_life", "params": {"amount": 1}},
    ]
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("create_emblem", {"ability": {
                "ability_kind": "triggered",
                "trigger": {
                    "event": "DIES",
                    "condition": {"subject": "group", "controller": "any", "other": False, "type": "creature"},
                },
                "effects": drain,
                "raw_text": "whenever a creature dies, target opponent loses 1 life and you gain 1 life.",
            }})],
            trigger={"event": EventType.TRANSFORMED, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("sacrifice_chosen_then", {
                "what": "creature", "count": "any", "excludes_source": True, "optional": True,
                "effects": [{"type": "draw", "params": {"count": "x"}}],
            })],
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}},
        ),
    ]


register("Sephiroth, One-Winged Angel", _sephiroth_one_winged_angel)
