from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _extraplanar_lens() -> list[AbilitySpec]:
    """Imprint — When this artifact enters, you may exile target land you control.
    Whenever a land with the same name as the exiled card is tapped for mana, its controller adds one mana of any type that land produced.

    The imprint is the parser's own optional exile of a target land you control, with ``remember`` so the exiled card is
    recorded against this artifact's visit (RULE 607.2a, as Oblivion Ring). The payoff is Mana Flare's
    `mirror_produced_mana` for the tapping player over any player's land: the new ``same_name_as_imprinted`` filter key
    (RULE 201.2) compares the tapped land's name with the remembered card's, so it reaches every player's copies of
    that land, not just the Lens's controller's. Which type is added is limited to what that land produced.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("exile", {
                "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield", "scope": "you",
                                           "honours": ["color", "creature_filter"], "terms": [{"types": ["land"]}]}]},
                "remember": True,
            })],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            optional=True,
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("mirror_produced_mana", {"count": 1, "player": {"of": "event_player", "as": "controller"}})],
            trigger={
                "event": EventType.TAPPED_FOR_MANA,
                "condition": {"subject": "group", "type": "land", "filter": {"same_name_as_imprinted": True}},
                "mana_ability": True,
            },
        ),
    ]


register("Extraplanar Lens", _extraplanar_lens)
