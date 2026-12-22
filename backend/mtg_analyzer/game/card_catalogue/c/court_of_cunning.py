from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The printed mill counts: "each mill two cards", "mills ten cards instead" while you're the monarch.
BASE_MILL, MONARCH_MILL = 2, 10


def _court_of_cunning() -> list[AbilitySpec]:
    """When this enchantment enters, you become the monarch.
    At the beginning of your upkeep, any number of target players each mill two cards. If you're the monarch, each of
    those players mills ten cards instead.

    -- PAR-353. The monarch trigger is the parser's own. The upkeep trigger is Riverchurn Monument's `mill` with
    ``any_number_of_players`` (the targets, zero included, are announced when the trigger is put on the stack,
    RULE 601.2c / 603.3d) and a count that is an ``if`` amount on ``is_monarch``: "if you're the monarch" is read when
    the trigger resolves (RULE 608.2c, 726.1), the "instead" replacing the two with ten for every chosen player.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("become_monarch", {})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            raw_text="when ~ enters, you become the monarch.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("mill", {
                "target_kind": "player", "any_number_of_players": True,
                "count": {"kind": "if", "condition": {"kind": "is_monarch"}, "then": MONARCH_MILL, "otherwise": BASE_MILL},
            })],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
            raw_text="at the beginning of your upkeep, any number of target players each mill 2 cards. if you're the "
                     "monarch, each of those players mills 10 cards instead.",
        ),
    ]


register('Court of Cunning', _court_of_cunning)
