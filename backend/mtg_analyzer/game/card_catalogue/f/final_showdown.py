from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _final_showdown() -> list[AbilitySpec]:
    """Spree (Choose one or more additional costs.)
    + {1} — All creatures lose all abilities until end of turn.
    + {1} — Choose a creature you control. It gains indestructible until end of turn.
    + {3}{W}{W} — Destroy all creatures.

    PAR-353 batch 8. RULE 702.172 Spree: a modal spell where every mode prices itself (`modes["mode_costs"]`, the Return the
    Favor shape: choose one or more, each paid on top of the printed {W}), executed in printed order (ruling 2024-04-12).
    Mode 1 is a `grant_until` of `remove_all_abilities` with ``lock_group``: only the creatures on the battlefield as it
    resolves lose their abilities (RULE 611.2c), so an ability granted afterwards survives (ruling 2). Mode 2 is not a
    target (ruling 1): a resolution-time `choose_objects` ``select_only`` among creatures you control (RULE 608.2d) whose pick
    gains indestructible until end of turn through a `pump` on that previous subject. Mode 3 is `destroy` over every creature.
    """
    all_creatures = {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature"}}
    return [
        AbilitySpec(
            "spell_effect",
            [],
            modes={
                "choose": 1,
                "at_least": True,
                "mode_costs": ["{1}", "{1}", "{3}{W}{W}"],
                "options": [
                    [EffectSpec("grant_until", {
                        "duration": "end_of_turn", "target_kind": None, "lock_group": True,
                        "static": {"type": "remove_all_abilities", "params": {"affects": all_creatures}}})],
                    [EffectSpec("choose_objects", {
                        "action": "select_only", "what": "creature", "count": 1,
                        "then": [{"type": "pump", "params": {
                            "power": 0, "toughness": 0, "keywords": ["indestructible"], "previous_subject": True}}],
                        "prompt": "Kreatur wählen, die unzerstörbar wird"})],
                    [EffectSpec("destroy", {"group": all_creatures})],
                ],
                "descriptions": [
                    "All creatures lose all abilities until end of turn.",
                    "Choose a creature you control. It gains indestructible until end of turn.",
                    "Destroy all creatures.",
                ],
            },
        ),
    ]


register("Final Showdown", _final_showdown)
