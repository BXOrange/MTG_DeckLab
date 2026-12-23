from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _command_bridge() -> list[AbilitySpec]:
    """This land enters tapped.
    When this land enters, sacrifice it unless you tap an untapped permanent you control.
    {T}: Add one mana of any color.

    PAR-353 batch 7. The tapped entry and the mana ability come from the printed text outside the catalogue. The trigger
    is an optional `choose_objects` ``tap`` over untapped permanents you control (RULE 701.26: tapping is the "do",
    chosen as the trigger resolves, not a target); declining it, or having no untapped permanent, runs ``else_effects``,
    which sacrifices the land (the "unless" branch, RULE 608.2c). The land entered tapped, so it is never its own pick.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("choose_objects", {
                "action": "tap", "what": "permanent", "count": 1, "optional": True, "require_untapped": True,
                "else_effects": [{"type": "sacrifice_self", "params": {}}],
                "prompt": "Unberührtes Permanent tappen (sonst Opfer)",
            })],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Command Bridge", _command_bridge)
