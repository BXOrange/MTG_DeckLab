from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _gift_of_the_deity() -> list[AbilitySpec]:
    """Enchant creature
    As long as enchanted creature is black, it gets +1/+1 and has deathtouch. (Any amount of damage it deals to a creature is enough to destroy that creature.)
    As long as enchanted creature is green, it gets +1/+1 and all creatures able to block it do so.

    PAR-342. Each colour clause is its own static gated by ``active_if`` on the host's colour (RULE 613.1e, read live), so
    a black-green host gets both bonuses (official ruling). The lure is the keyword-like ``all_must_block`` grant
    (Lure's own reading).
    """
    def while_color(color: str, keywords: list[str]) -> AbilitySpec:
        gate = {"kind": "is_color", "color": color, "of": "attached"}
        return AbilitySpec("static", [
            EffectSpec("anthem", {"power": 1, "toughness": 1, "affects": "attached_permanent", "active_if": gate}),
            EffectSpec("grant_keyword", {"affects": "attached_permanent", "keywords": keywords, "active_if": gate}),
        ])

    return [
        AbilitySpec("keyword", [], keyword={"name": "enchant", "quality": "creature"}, raw_text="Enchant creature"),
        while_color("B", ["deathtouch"]),
        while_color("G", ["all_must_block"]),
    ]


register("Gift of the Deity", _gift_of_the_deity)
