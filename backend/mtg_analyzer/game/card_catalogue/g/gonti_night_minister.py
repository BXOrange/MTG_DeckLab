from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "its controller" / "that player" / "they": the controller of the creature that dealt the combat damage, resolved off the
#: firing DAMAGE event (RULE 603.2: the object that satisfied the trigger), not Gonti's controller.
_CREATURE_CONTROLLER = {"of": "entering", "as": "controller"}
_DAMAGED_PLAYER = {"of": "damaged_player", "as": "self"}


def _gonti_night_minister() -> list[AbilitySpec]:
    """Whenever a player casts a spell they don't own, that player creates a Treasure token.
    Whenever a creature deals combat damage to one of your opponents, its controller looks at the top card of that opponent's library and exiles it face down. They may play that card for as long as it remains exiled. Mana of any type can be spent to cast a spell this way.

    — PAR-353 batch 5. The first line is a SPELL_CAST trigger for every player's spells (``spell_not_owned``: the spell's owner is not
    its caster, RULE 108.3) whose Treasure is created by the caster (`create_token` ``creators``
    ``trigger_subject_controller``: the spell on the stack is controlled by its caster, RULE 603.2c). The second is a
    DAMAGE trigger for any creature (``recipient_is_opponent``: the damaged player is one of Gonti's controller's
    opponents). `exile_top_of_library` takes the damaged player's library and records the *creature's controller* as the only
    viewer of the face-down card (``exiler``, RULE 406.3); `cast_window_exiled_pool` then grants that same player
    (``holder``) a ``standing`` permission ("for as long as it remains exiled") to play it, with the ``type`` mana wildcard
    (RULE 609.4) for the spell. Neither the permission nor the look depends on Gonti staying on the battlefield.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {"token_name": "Treasure", "count": 1,
                                         "creators": "trigger_subject_controller"})],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "group", "controller": "any"},
                     "spell_not_owned": True},
            raw_text="whenever a player casts a spell they don't own, that player creates a treasure token.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("exile_top_of_library", {"face_down": True, "player": dict(_DAMAGED_PLAYER), "count": 1,
                                                 "position": "top", "exiler": dict(_CREATURE_CONTROLLER)}),
             EffectSpec("cast_window_exiled_pool", {"standing": True, "mana_wildcard": "type", "face_down_pool": True,
                                                    "holder": dict(_CREATURE_CONTROLLER)})],
            trigger={"event": EventType.DAMAGE,
                     "condition": {"subject": "group", "controller": "any", "type": "creature",
                                   "recipient_is_opponent": True},
                     "filter": {"combat": True, "is_player": True}},
            raw_text="whenever a creature deals combat damage to one of your opponents, its controller looks at the "
                     "top card of that opponent's library and exiles it face down. they may play that card for as long "
                     "as it remains exiled. mana of any type can be spent to cast a spell this way.",
        ),
    ]


register("Gonti, Night Minister", _gonti_night_minister)
