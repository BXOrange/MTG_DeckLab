from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "an opponent draws a card": the draw the chosen opponent takes (the `chosen_player` referent, as Intellectual Offering).
_CHOSEN_OPPONENT = {"of": "chosen_player"}


def _baleful_mastery() -> list[AbilitySpec]:
    """You may pay {1}{B} rather than pay this spell's mana cost.
    If the {1}{B} cost was paid, an opponent draws a card.
    Exile target creature or planeswalker.

    RULE 118.9: the alternative cost is the parser's own `alt_cost`. "If the {1}{B} cost was paid" reads the spell's
    ``alternative_cost_paid`` flag (stamped by `GameEngine.cast_spell`, kept by a copy, RULE 707.10). "An opponent draws"
    is not a target (RULE 608.2d: the spell's controller chooses on resolution): `_request_choose_player` with
    ``opponents_only`` (a lone opponent is taken without a prompt) and the draw read back through ``chosen_player``.
    The exile is the parser's reading of the last sentence.
    """
    return [
        AbilitySpec("spell_effect", [], alt_cost={"mana": "{1}{b}"}),
        AbilitySpec("spell_effect", [
            EffectSpec("_request_choose_player", {"opponents_only": True, "then_effects": [
                {"type": "draw", "params": {"count": 1, "player": dict(_CHOSEN_OPPONENT)}},
            ]}, condition={"kind": "flag", "flag": "alternative_cost_paid"}),
            EffectSpec("exile", {"target_kind": {"pools": [{
                "object": "permanent", "zone": "battlefield", "honours": ["mana_value"],
                "terms": [{"types": ["creature", "planeswalker"]}],
            }]}}),
        ]),
    ]


register("Baleful Mastery", _baleful_mastery)
