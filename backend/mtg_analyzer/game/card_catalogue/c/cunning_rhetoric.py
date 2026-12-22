from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _cunning_rhetoric() -> list[AbilitySpec]:
    """Whenever an opponent attacks you and/or one or more planeswalkers you control, exile the top card of that player's library. You may play that card for as long as it remains exiled, and you may spend mana as though it were mana of any color to cast it.

    — PAR-353 batch 5. One trigger per attack declaration (RULE 508.1; "and/or" means attacking both you and your
    planeswalkers is still a single event) by a player who is not you (``ATTACKERS_DECLARED`` group, ``controller:
    not_you``) whose defended players (RULE 506.3: the player attacked or the controller of the attacked planeswalker)
    include this ability's controller (``declaration_defends_you``). "That player" is the attacker (``event_player``). The
    exile is `exile_top_of_library` over that player's library, the play permission `cast_window_exiled_pool` ``standing``
    ("for as long as it remains exiled", RULE 400.7: a new object if it leaves exile) with the ``color`` mana wildcard
    (RULE 609.4) for spells.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("exile_top_of_library", {"face_down": False, "player": {"of": "event_player", "as": "self"},
                                                 "count": 1, "position": "top"}),
             EffectSpec("cast_window_exiled_pool", {"standing": True, "mana_wildcard": "color"})],
            trigger={"event": EventType.ATTACKERS_DECLARED,
                     "condition": {"subject": "group", "controller": "not_you"},
                     "declaration_defends_you": True},
        ),
    ]


register("Cunning Rhetoric", _cunning_rhetoric)
