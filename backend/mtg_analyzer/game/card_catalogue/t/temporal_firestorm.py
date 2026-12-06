from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Temporal Firestorm's printed damage to each creature and each planeswalker.
_FIRESTORM_DAMAGE = 5


def _temporal_firestorm() -> list[AbilitySpec]:
    """Kicker {1}{W} and/or {1}{U} (the RULE 702 catalogue folds the keyword in).

    Choose up to X creatures and/or planeswalkers you control, where X is the number of times this spell was kicked.
    Those permanents phase out. ~ deals 5 damage to each creature and each planeswalker.

    RULE 608.2d: the permanents are chosen as the spell resolves (they are not targets); X is `source_kicker_count`
    (RULE 702.33d, each of the two kicker costs paid counts once). RULE 702.26b: a phased-out permanent is treated as
    though it does not exist, so the damage that follows skips it."""
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("choose_objects", {
                    "action": "phase_out", "what": "permanent", "card_types_any": ["creature", "planeswalker"],
                    "optional": True,
                    "count_amount": {"kind": "count_selector", "selector": "source_kicker_count"},
                }),
                EffectSpec("damage", {
                    "group": {"zone": "battlefield", "of": "any",
                              "filter": {"card_type_any": ["creature", "planeswalker"]}},
                    "amount": _FIRESTORM_DAMAGE,
                }),
            ],
            raw_text=(
                "choose up to x creatures and/or planeswalkers you control, where x is the number of times this spell "
                "was kicked. those permanents phase out. ~ deals 5 damage to each creature and each planeswalker."
            ),
        ),
    ]


register("Temporal Firestorm", _temporal_firestorm)
