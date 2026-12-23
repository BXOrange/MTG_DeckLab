from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _alexios_deimos_of_kosmos() -> list[AbilitySpec]:
    """Trample
    Alexios attacks each combat if able, can't be sacrificed, and can't attack its owner.
    At the beginning of each player's upkeep, that player gains control of Alexios, untaps it, and puts a +1/+1 counter on it.
    It gains haste until end of turn.

    PAR-353 batch 8. Trample is the keyword catalogue's; the static line is the parser's three claims (attacks each combat if
    able, `sacrifice_prohibition`, `cant_attack_owner`). The upkeep trigger fires at *every* player's upkeep (no
    ``phase_relation``) and is one sequence resolved in printed order: `gain_control_until_eot` on the source itself
    (``self_subject``) to the active player (``new_controller: active_player``, the hook added with this card, RULE 500.1:
    "that player" is the upkeep's player), ``duration: permanent`` (RULE 611.2: no duration stated, so it stays until the next
    upkeep or until the owner-side effects end, ruling 2024-07-05), which also untaps it (``untap``) and grants haste until end of
    turn (``haste``, a `temp_keywords` entry cleared at cleanup); then a +1/+1 counter on it.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "trample"}),
        AbilitySpec(
            "static",
            [EffectSpec("grant_keyword", {"keywords": ["attacks_if_able"], "affects": "self"}),
             EffectSpec("combat_restriction", {"kind": "cant_attack_owner", "affects": "self"}),
             EffectSpec("sacrifice_prohibition", {"affects": "self"})],
            raw_text="~ attacks each combat if able, can't be sacrificed, and can't attack its owner.",
        ),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("gain_control_until_eot", {
                    "self_subject": True, "target_kind": None, "new_controller": "active_player",
                    "duration": "permanent", "untap": True, "haste": True}),
                EffectSpec("add_counters", {"count": 1, "kind": "+1/+1", "target_kind": None}),
            ],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}},
        ),
    ]


register("Alexios, Deimos of Kosmos", _alexios_deimos_of_kosmos)
