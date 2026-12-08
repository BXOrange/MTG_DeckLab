from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _caged_sun() -> list[AbilitySpec]:
    """As this artifact enters, choose a color.
    Creatures you control of the chosen color get +1/+1.
    Whenever a land's ability causes you to add one or more mana of the chosen color, add an additional one mana of
    that color.

    -- PAR-336. The choice and the anthem are the parser's own claims. The mana line is a triggered mana ability
    (RULE 605.1b, Crypt Ghast's shape) on `TAPPED_FOR_MANA` for a land you control, gated by
    ``mana_produced_includes: chosen_color`` (the tap produced the color this artifact chose, read live), adding one
    more mana of that color (`color_from_source_chosen_color`). One extra mana however many were produced, as printed.
    """
    return [
        AbilitySpec(
            "enter_replacement",
            [EffectSpec("choose_color_on_enter", {})],
            raw_text="as ~ enters, choose a color.",
        ),
        AbilitySpec(
            "static",
            [EffectSpec("anthem", {"power": 1, "toughness": 1, "affects": {
                "zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "color_from_source": True}}})],
            raw_text="creatures you control of the chosen color get +1/+1.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("add_mana", {"color_from_source_chosen_color": True})],
            trigger={
                "event": EventType.TAPPED_FOR_MANA,
                "condition": {"subject": "group", "type": "land", "controller": "you"},
                "mana_produced_includes": "chosen_color", "mana_ability": True,
            },
        ),
    ]


register("Caged Sun", _caged_sun)
