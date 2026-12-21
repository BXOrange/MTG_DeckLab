from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Printed "four or more quest counters on this enchantment".
QUEST_COUNTERS_REQUIRED = 4


def _quest_for_renewal() -> list[AbilitySpec]:
    """Whenever a creature you control becomes tapped, you may put a quest counter on this enchantment.
    As long as there are four or more quest counters on this enchantment, untap all creatures you control during each
    other player's untap step.

    -- PAR-342. The counter trigger is the parser's own claim (a ``TAPPED`` event, which a creature put onto the
    battlefield tapped never fires: official ruling 2010-03-01). The static is Unwinding Clock's
    `untap_each_untap_step` (RULE 502.3, read by the untap step of every player but the controller) scoped to the
    controller's creatures and gated by the RULE 613.6 ``source_counters`` condition on the Quest's own counters
    (`continuous.untaps_in_every_untap_step` honours the gate, read live at each untap step).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("add_counters", {"count": 1, "kind": "quest"})],
            trigger={"event": EventType.TAPPED,
                     "condition": {"subject": "group", "controller": "you", "other": False, "type": "creature"}},
            optional=True,
            raw_text="whenever a creature you control becomes tapped, you may put a quest counter on ~.",
        ),
        AbilitySpec(
            "static",
            [EffectSpec("untap_each_untap_step", {
                "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}},
                "active_if": {"kind": "source_counters", "counter": "quest", "min": QUEST_COUNTERS_REQUIRED},
            })],
            raw_text="as long as there are 4 or more quest counters on ~, untap all creatures you control during each "
                     "other player's untap step.",
        ),
    ]


register("Quest for Renewal", _quest_for_renewal)
