from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...targeting import KICKER_X_BOUND

#: "Kicker {X}. X can't be 0.": the announced kicker X is at least one (RULE 107.1b / 702.33a).
_MINIMUM_KICKER_X = 1


def _thieving_skydiver() -> list[AbilitySpec]:
    """Kicker {X}. X can't be 0. (You may pay an additional {X} as you cast this spell.)
    Flying
    When this creature enters, if it was kicked, gain control of target artifact with mana value X or less. If that artifact
    is an Equipment, attach it to this creature.

    PAR-353 batch 8. Flying is the keyword catalogue's. Kicker {X} is restated with ``min_x`` (RULE 107.1b, the hook added
    with this card: `can_cast` refuses a kicked announcement with a smaller X), so "X can't be 0" holds. The trigger carries
    "if it was kicked" as its RULE 603.4 intervening-if (``active_if: kicked``), so an unkicked Skydiver puts nothing on the
    stack and no target is asked for. X in "mana value X or less" is Kicker's own X, read off the source as targets are
    offered (``max_mana_value: kicker_x``, `targeting.KICKER_X_BOUND`) and again on resolution (RULE 608.2b); the target may be
    an artifact the caster already controls (ruling 2020-09-25). `gain_control_until_eot` with ``duration: permanent``
    (RULE 611.2, no duration stated) takes it for good, with no untap or haste. If it is an Equipment, the second clause
    attaches it to the Skydiver (RULE 301.5, 701.3); the control change came first, so the equip control check holds.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "kicker", "cost": "{X}", "min_x": _MINIMUM_KICKER_X}),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("gain_control_until_eot", {
                    "target_kind": "artifact", "max_mana_value": KICKER_X_BOUND, "duration": "permanent",
                    "haste": False, "untap": False}),
                EffectSpec("attach", {"target_kind": "source", "mover": "target"},
                           condition={"kind": "is_subtype", "subtype": "Equipment", "of": "target"}),
            ],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"},
                     "active_if": {"kind": "kicked", "min": 1}},
        ),
    ]


register("Thieving Skydiver", _thieving_skydiver)
