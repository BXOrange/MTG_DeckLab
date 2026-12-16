from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _ugin_the_ineffable() -> list[AbilitySpec]:
    """Colorless spells you cast cost {2} less to cast.
    +1: Exile the top card of your library face down and look at it. Create a 2/2 colorless Spirit creature token. When that token leaves the battlefield, put the exiled card into your hand.
    −3: Destroy target permanent that's one or more colors.

    — MEC-184 (RULE 603.7c, 607.2a). The static and the -3 are the parser's own claims. The +1 is a face-down
    `exile_top_of_library` (the owner sees a face-down exile, RULE 406.3, which is "look at it") that links the card to
    this resolution (`track_exiled_with`), then `create_token`, then a `create_turn_trigger` with ``created_subject``:
    its trigger watches only the token this resolution made, for that one battlefield visit, and its body
    (`return_all_exiled_with`, destination hand) reads the pool captured when it was created, so a second activation
    has its own link and a card that already left exile is not fetched (RULE 400.7).
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("cost_reduction", {"generic": 2, "increase": False, "spell_filter": {"colorless": True}})],
            raw_text="colorless spells you cast cost {2} less to cast.",
        ),
        AbilitySpec(
            "activated",
            [
                EffectSpec("exile_top_of_library", {"count": 1, "face_down": True, "track_exiled_with": True}),
                EffectSpec("create_token", {
                    "count": 1, "power": 2, "toughness": 2, "colors": [], "subtypes": ["Spirit"],
                    "token_name": "Spirit",
                }),
                EffectSpec("create_turn_trigger", {
                    "trigger": {"event": EventType.LEAVES_BATTLEFIELD, "condition": {"subject": "self"}},
                    "effects": [{"type": "return_all_exiled_with", "params": {"destination": "hand"}}],
                    "created_subject": True, "once": True,
                    "description": "Ugin, the Ineffable: Die exilierte Karte auf die Hand nehmen",
                }),
            ],
            cost={"loyalty": 1},
            raw_text="+1: exile the top card of your library face down and look at it. create a 2/2 colorless "
                     "spirit creature token. when that token leaves the battlefield, put the exiled card into your hand.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("destroy", {
                "target_kind": {"pools": [{
                    "object": "permanent", "zone": "battlefield", "honours": ["color", "mana_value", "creature_filter"],
                    "emit_controller": True, "attach_host": True}]},
                "colors": ["W", "U", "B", "R", "G"],
            })],
            cost={"loyalty": -3},
            raw_text="−3: destroy target permanent that's 1 or more colors.",
        ),
    ]


register("Ugin, the Ineffable", _ugin_the_ineffable)
