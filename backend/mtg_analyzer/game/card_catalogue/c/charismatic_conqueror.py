from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _charismatic_conqueror() -> list[AbilitySpec]:
    """Vigilance
    Whenever an artifact or creature an opponent controls enters untapped, they may tap that permanent. If they
    don't, you create a 1/1 white Vampire creature token with lifelink.

    -- PAR-336. Vigilance is the keyword catalogue's. The head is an ``ENTERS_BATTLEFIELD`` group trigger over an
    opponent's artifacts and creatures with ``entered_untapped`` (now read off the entering permanent for a group
    head, RULE 614.1d). The body is Gix's ask-the-subject's-controller shape: `pay_cost_then` with
    ``payer: trigger_subject_controller`` and a free cost (a plain yes/no, RULE 118.12's "may"), whose accepted branch
    taps the entering permanent (`tap` ``trigger_subject``) and whose declined branch creates the token for *this*
    ability's controller (``effects_as_payer`` stays off, so "you" is the Conqueror's controller).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("pay_cost_then", {
                "cost": "", "payer": "trigger_subject_controller",
                "effects": [{"type": "tap", "params": {"target_kind": "trigger_subject"}}],
                "else_effects": [{"type": "create_token", "params": {
                    "count": 1, "power": 1, "toughness": 1, "colors": ["W"], "subtypes": ["Vampire"],
                    "keywords": ["lifelink"], "token_name": "Vampire", "creators": "source_controller"}}],
            })],
            trigger={
                "event": EventType.ENTERS_BATTLEFIELD,
                "condition": {"subject": "group", "controller": "not_you", "other": False, "type": ["artifact", "creature"]},
                "entered_untapped": True,
            },
        ),
    ]


register("Charismatic Conqueror", _charismatic_conqueror)
