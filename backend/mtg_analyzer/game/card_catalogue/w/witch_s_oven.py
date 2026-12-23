from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "If the sacrificed creature's toughness was 4 or greater" threshold, and the Food counts either side of it.
BIG_TOUGHNESS = 4
FOOD_BIG = 2
FOOD_SMALL = 1


def _witch_s_oven() -> list[AbilitySpec]:
    """{T}, Sacrifice a creature: Create a Food token. If the sacrificed creature's toughness was 4 or greater, create
    two Food tokens instead.

    PAR-353 batch 6. RULE 602.2b / 608.2h: the sacrifice is a cost, so the creature's last-known toughness is stamped
    (`sacrificed_cost_toughness`, Geralf's shape) and the token count is one `if` amount comparing it to 4 -- an
    "instead" override, not an extra token.
    """
    return [AbilitySpec(
        "activated",
        [EffectSpec("create_token", {
            "token_name": "Food",
            "count": {"kind": "if", "condition": {
                "kind": "amount_compare", "op": "ge",
                "left": {"kind": "count_selector", "selector": "sacrificed_cost_toughness"}, "right": BIG_TOUGHNESS},
                "then": FOOD_BIG, "otherwise": FOOD_SMALL},
        })],
        cost={"text": "{T}, Sacrifice a creature"},
    )]


register("Witch's Oven", _witch_s_oven)
