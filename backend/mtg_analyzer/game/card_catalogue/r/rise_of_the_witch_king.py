from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _rise_of_the_witch_king() -> list[AbilitySpec]:
    """Each player sacrifices a creature of their choice. If you sacrificed a creature this way, you may return another permanent card from your graveyard to the battlefield.

    PAR-353 batch 1. `mark_event_log` opens the "this way" window (RULE 608.2c); the mass `sacrifice` (``each_player``)
    is the simultaneous edict (RULE 101.4 / 701.17: choices in APNAP order, then all the creatures leave together).
    The rider is gated by the `this_way_pool` condition over the ``sacrificed`` pool narrowed to creatures *you*
    (``of: you``) sacrificed, and picks a permanent card of your graveyard on resolution (RULE 608.2g, after the
    sacrifice), never the card sacrificed this way (``exclude_sacrificed``, "another"). It is a "may".
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("mark_event_log", {}),
            EffectSpec("sacrifice", {"selector": "each_player", "what": "creature", "count": 1}),
            EffectSpec("return_from_graveyard", {
                "target_kind": "graveyard_permanent", "destination": "battlefield", "pick": True, "optional": True,
                "exclude_sacrificed": True,
            }, condition={"kind": "this_way_pool", "pool": "sacrificed", "card_type": "creature", "of": "you"}),
        ]),
    ]


register("Rise of the Witch-king", _rise_of_the_witch_king)
