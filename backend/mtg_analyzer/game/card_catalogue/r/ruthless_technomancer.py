from __future__ import annotations

from ....models.game.events import EventType
from ...costs import SACRIFICE_COUNT_X
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "X can't be 0": the announced X (the number of artifacts sacrificed) is at least one (RULE 107.1b / 602.2b).
MINIMUM_X = 1


def _ruthless_technomancer() -> list[AbilitySpec]:
    """When this creature enters, you may sacrifice another creature you control. If you do, create a number of
    Treasure tokens equal to that creature's power.
    {2}{B}, Sacrifice X artifacts: Return target creature card with power X or less from your graveyard to the
    battlefield. X can't be 0.

    -- PAR-353. The trigger is `sacrifice_chosen_then` (Disciple of Bolas' shape, here ``optional``): the sacrificed
    creature's power is read before it leaves the battlefield (RULE 608.2h, last known information) and the Treasures
    follow only "if you do". The activated ability announces X as the number of artifacts sacrificed
    (`SACRIFICE_COUNT_X`, Grim Hireling) with ``minimum_x`` 1 -- "X can't be 0" is enforced at announcement, so the
    ability cannot be activated for zero artifacts; the target's "power X or less" is the existing
    ``max_power_from_source_x`` creature filter read against that announced X (RULE 107.3), checked again on
    resolution (RULE 608.2b).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("sacrifice_chosen_then", {
                "what": "creature", "count": 1, "optional": True, "excludes_source": True, "measure": "power",
                "effects": [{"type": "create_token", "params": {"count": "x", "token_name": "Treasure"}}],
            })],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            raw_text="when ~ enters, you may sacrifice another creature you control. if you do, create a number of "
                     "treasure tokens equal to that creature's power.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("return_from_graveyard", {
                "target_kind": "graveyard_creature", "destination": "battlefield",
                "creature_filter": {"max_power_from_source_x": True},
            })],
            cost={"text": "{2}{B}", "sacrifice_count": (SACRIFICE_COUNT_X, "artifact"), "minimum_x": MINIMUM_X},
            raw_text="{2}{b}, sacrifice x artifacts: return target creature card with power x or less from your "
                     "graveyard to the battlefield. x can't be 0.",
        ),
    ]


register('Ruthless Technomancer', _ruthless_technomancer)
