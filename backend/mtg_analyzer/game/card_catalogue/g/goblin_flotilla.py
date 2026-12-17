from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 702.14 Islandwalk and its slug as the parser spells them for the keyword line.
_LANDWALK_QUALITIES = ("Island", "island")

#: RULE 509.1a / 509.3c: the creature on the other side of a block is the one that gains first strike.
_FIRST_STRIKE = ["first_strike"]


def _goblin_flotilla() -> list[AbilitySpec]:
    """Islandwalk
    At the beginning of each combat, unless you pay {R}, whenever this creature blocks or becomes blocked by a creature this combat, that creature gains first strike until end of turn.

    PAR-339 batch 5 (RULE 118.12, 603.7): the "unless you pay" is the shared `pay_cost_then` with the grant as its declined
    branch, so a controller who cannot pay {R} gets the grant outright. The grant is `grant_until` on the source for
    ``end_of_combat`` (RULE 511.3): two granted triggers, one for each side of the block. "Becomes blocked by a creature"
    is the BLOCKS event of the blocker with this creature as its related object (Extraction Integrant's shape), so the
    event's own subject is the creature that gains first strike; "blocks a creature" is this creature's own BLOCKS event,
    whose related attacker is read through `trigger_related_referent` (RULE 509.3d).
    """
    become_blocked = {
        "type": "grant_triggered_ability",
        "params": {
            "affects": "attached_permanent", "trigger_event": "BLOCKS", "related_to_source": True,
            "grant_effects": [{"type": "pump", "params": {"keywords": _FIRST_STRIKE, "trigger_subject": True}}],
        },
    }
    blocks = {
        "type": "grant_triggered_ability",
        "params": {
            "affects": "attached_permanent", "trigger_event": "BLOCKS",
            "grant_effects": [{"type": "trigger_related_referent", "params": {
                "related_filter": {},
                "effects": [{"type": "pump", "params": {"keywords": _FIRST_STRIKE, "previous_subject": True}}],
            }}],
        },
    }
    return [
        *(AbilitySpec("keyword", [], keyword={"name": "landwalk", "quality": quality}) for quality in _LANDWALK_QUALITIES),
        AbilitySpec(
            "triggered",
            [EffectSpec("pay_cost_then", {
                "cost": "{R}", "effects": [],
                "else_effects": [{"type": "grant_until", "params": {
                    "self_subject": True, "target_kind": None, "duration": "end_of_combat",
                    "static": become_blocked, "extra_statics": [blocks],
                }}],
            })],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "begin_combat"}},
        ),
    ]


register('Goblin Flotilla', _goblin_flotilla)
