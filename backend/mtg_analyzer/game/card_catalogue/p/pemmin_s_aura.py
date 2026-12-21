from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _pemmins_aura() -> list[AbilitySpec]:
    """Enchant creature
    {U}: Untap enchanted creature.
    {U}: Enchanted creature gains flying until end of turn.
    {U}: Enchanted creature gains shroud until end of turn.
    {1}: Enchanted creature gets +1/-1 or -1/+1 until end of turn.

    — Pemmin's Aura. The first three lines already parse; the fourth was the
    "inline two-way modal with no bulleted header" the blocker list named —
    "A or B" in a single sentence, which the RULE 700.2 modal grammar (built
    for the bulleted block) doesn't recognize.

    The fourth line is one ability: RULE 608.2d says the "A or B" instruction is chosen as the ability resolves, so it
    is a single `choose_effect_on_resolution` over the two pumps (the official ruling for the same shape, Liliana of
    the Dark Realms: the choice is made on resolution, not at activation). The Aura's host is not an announced
    target (RULE 303.4), so the effect carries no ``target_kind`` of its own. The oracle-text front-end reads the
    shape the same way (`line_rows_abilities._inline_pt_modal_effects`); this entry stays registered because the
    hand-authored registry always wins for a registered card and the two agree.
    """
    def pump(power: int, toughness: int) -> EffectSpec:
        """One half of the printed "+1/-1 or -1/+1", acting on whatever the
        Aura is currently attached to (RULE 303.4)."""
        return EffectSpec("pump", {
            "power": power, "toughness": toughness,
            "target_kind": "attached_permanent",
        })

    return [
        AbilitySpec(
            "activated",
            [EffectSpec("tap", {"untap": True, "target_kind": "attached_permanent"})],
            cost={"text": "{U}"},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("pump", {
                "power": 0, "toughness": 0, "keywords": ["flying"],
                "target_kind": "attached_permanent",
            })],
            cost={"text": "{U}"},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("pump", {
                "power": 0, "toughness": 0, "keywords": ["shroud"],
                "target_kind": "attached_permanent",
            })],
            cost={"text": "{U}"},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("choose_effect_on_resolution", {
                "options": [[pump(1, -1).to_dict()], [pump(-1, 1).to_dict()]],
                "descriptions": ["+1/-1", "-1/+1"],
            })],
            cost={"text": "{1}"},
        ),
    ]


register("Pemmin's Aura", _pemmins_aura)
