from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register, register_ability_line

#: The quoted ability the token copy gains (RULE 707.9a: an exact line, rebound on later copies of the token).
DRAW_ON_DEATH_LINE = "When this token dies, draw a card."


def _draw_on_death() -> list[AbilitySpec]:
    return [AbilitySpec("triggered", [EffectSpec("draw", {"count": 1})],
                        trigger={"event": EventType.DIES, "condition": {"subject": "self"}},
                        raw_text="when ~ dies, draw a card.")]


def _jaxis_the_troublemaker() -> list[AbilitySpec]:
    """{R}, {T}, Discard a card: Create a token that's a copy of another target creature you control. It gains haste and "When this token dies, draw a card." Sacrifice it at the beginning of the next end step. Activate only as a sorcery.
    Blitz {1}{R} (If you cast this spell for its blitz cost, it gains haste and "When this creature dies, draw a card." Sacrifice it at the beginning of the next end step.)

    Blitz is the keyword catalogue's. The ability is the parser's own reading of the copy-with-haste-and-sacrifice template
    (`copy_permanent` over another creature you control, a delayed end-step `sacrifice_specific` of what was created)
    plus Firion's ``add_ability_lines`` for the quoted dies trigger, registered as an exact line. The cost is mana, tap and
    a discard, at sorcery speed (RULE 602.5d).
    """
    return [
        AbilitySpec(
            "activated",
            [
                EffectSpec("copy_permanent", {
                    "target_kind": "other_creature_you_control", "haste": True,
                    "add_ability_lines": [DRAW_ON_DEATH_LINE],
                }),
                EffectSpec("create_delayed_trigger", {
                    "step": "end", "scope": "any", "capture": "created_objects",
                    "effects": [{"type": "sacrifice_specific", "params": {}}],
                }),
            ],
            cost={"mana": "{R}", "taps_self": True, "discard": 1, "sorcery_speed_only": True},
        ),
    ]


register_ability_line(DRAW_ON_DEATH_LINE, _draw_on_death)
register("Jaxis, the Troublemaker", _jaxis_the_troublemaker)
