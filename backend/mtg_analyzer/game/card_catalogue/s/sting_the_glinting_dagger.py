from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sting_the_glinting_dagger() -> list[AbilitySpec]:
    """Equipped creature gets +1/+1 and has haste.
    At the beginning of each combat, untap equipped creature.
    Equipped creature has first strike as long as it's blocking or blocked by a Goblin or Orc.
    Equip {2}

    — PAR-336. The first two lines are the parser's own claim. The first strike is a `grant_keyword` on the host gated
    by `source_in_combat_with` (RULE 509.1a / 509.3: the other side of the host's block, read off the host, ``of:
    attached``), whose ``filter`` is the Goblin-or-Orc subtype pair.
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("anthem", {"power": 1, "toughness": 1, "affects": "attached_permanent"}),
             EffectSpec("grant_keyword", {"affects": "attached_permanent", "keywords": ["haste"]})],
            raw_text="equipped creature gets +1/+1 and has haste.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("tap", {"target_kind": "attached_permanent", "untap": True})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "begin_combat"}},
            raw_text="at the beginning of each combat, untap equipped creature.",
        ),
        AbilitySpec(
            "static",
            [EffectSpec("grant_keyword", {
                "affects": "attached_permanent", "keywords": ["first_strike"],
                "active_if": {"kind": "source_in_combat_with", "of": "attached",
                              "filter": {"subtype_any": ["Goblin", "Orc"]}},
            })],
            raw_text="equipped creature has first strike as long as it's blocking or blocked by a goblin or orc.",
        ),
    ]


register("Sting, the Glinting Dagger", _sting_the_glinting_dagger)
