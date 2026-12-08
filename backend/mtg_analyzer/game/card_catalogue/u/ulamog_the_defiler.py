from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "the top half of their library, rounded up": the divisor and the rounding.
_HALF = 2


def _ulamog_the_defiler() -> list[AbilitySpec]:
    """When you cast this spell, target opponent exiles the top half of their library, rounded up.
    Ward—Sacrifice two permanents.
    Ulamog enters with a number of +1/+1 counters on it equal to the greatest mana value among cards in exile.
    Ulamog has annihilator X, where X is the number of +1/+1 counters on it.

    Ward is the keyword catalogue's. The cast trigger is Kozilek, Butcher of Truth's own-spell `SPELL_CAST` head
    (RULE 603.2) over `exile_top_of_library` with a targeted opponent (``player_selector: target``) and a count of half
    that library, rounded up (RULE 107.1a: the ``resource`` amount's ``divide`` + ``round_up``), read when the trigger
    resolves. The entry counters are Boss's Chauffeur's `enters_with_counters_count` over a structured exile selector
    (every player's exile zone, ``aggregate: max`` of ``mana_value``), read as it enters (RULE 614.1c), so the cards
    its own cast trigger just exiled count. Annihilator X is its own attack trigger, not the keyword: RULE 702.86a's
    sacrifice with X bound at resolution to the live +1/+1 counter count (RULE 107.3a), so later counters raise it.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("exile_top_of_library", {
                "player_selector": "target", "target_kind": "opponent", "face_down": False, "position": "top",
                "count": {"kind": "resource", "resource": "library_size", "of": "target",
                          "divide": _HALF, "round_up": True},
            })],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "self"}},
        ),
        AbilitySpec("static", [EffectSpec("enters_with_counters_count", {
            "kind": "+1/+1", "base": 0,
            "count_selector": {"zone": "exile", "of": "any", "aggregate": "max", "value": "mana_value"},
        })]),
        AbilitySpec(
            "triggered",
            [EffectSpec("bind", {
                "name": "n", "amount": {"kind": "counters", "counter": "+1/+1", "of": "source"},
                "effects": [{"type": "sacrifice", "params": {"count": "$n", "selector": "defending_player"}}],
            })],
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}},
        ),
    ]


register("Ulamog, the Defiler", _ulamog_the_defiler)
