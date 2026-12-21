from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _gisa_glorious_resurrector() -> list[AbilitySpec]:
    """If a creature an opponent controls would die, exile it instead.
    At the beginning of your upkeep, put all creature cards exiled with Gisa onto the battlefield under your control.
    They gain decayed.

    -- PAR-342. The replacement is the parser's `die_to_exile` (opponents' creatures) with ``track_exiled_with``: the
    exile is linked to Gisa (RULE 607.2a, "exiled with Gisa"; a creature exiled by any other effect is not linked,
    official ruling 2021-09-24). The upkeep trigger is the parser's `linked_exile_move` over all linked creature cards
    onto the battlefield under Gisa's controller, with ``keywords: ["decayed"]`` granted to exactly the cards that
    entered, for the rest of the game (RULE 611.2c: no duration printed). Decayed itself (can't block; sacrifice at end
    of combat when it attacks) is the keyword's, and it grants no haste (rulings 2021-09-24).
    """
    return [
        AbilitySpec("replacement", [EffectSpec("die_to_exile", {"subject": "opponents_control", "track_exiled_with": True})],
                    raw_text="if a creature an opponent controls would die, exile it instead."),
        AbilitySpec(
            "triggered",
            [EffectSpec("linked_exile_move", {
                "destination": "battlefield", "card_filter": {"card_type": "creature"}, "all_cards": True,
                "under_your_control": True, "keywords": ["decayed"]})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
            raw_text="at the beginning of your upkeep, put all creature cards exiled with ~ onto the battlefield "
                     "under your control. they gain decayed.",
        ),
    ]


register("Gisa, Glorious Resurrector", _gisa_glorious_resurrector)
