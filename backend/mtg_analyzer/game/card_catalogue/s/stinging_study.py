from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 903.3: the only two places the printed "a commander you own on the battlefield or in the command zone" looks.
_COMMANDER_ZONES = ["battlefield", "command"]


def _stinging_study() -> list[AbilitySpec]:
    """You draw X cards and you lose X life, where X is the mana value of a commander you own on the battlefield or in
    the command zone.

    PAR-353 batch 7. Rulings (2021-04-16): a commander you own counts even while another player controls it, and with
    several commanders you choose one as the spell resolves. A `choose_objects` over the owned battlefield permanents and
    command zone (``pool_zones``) filtered to ``is_commander`` picks it (no prompt with a single candidate, RULE 608.2d),
    then the picked commander is the follow-up's ``previous_subject`` and X is its mana value for both the draw and the
    life loss (RULE 107.3 / 202.3). With no commander, nothing is chosen and X = 0, so nothing happens.
    """
    return [AbilitySpec("spell_effect", [EffectSpec("choose_objects", {
        "action": "select_referent", "what": "permanent", "count": 1, "pool_zones": _COMMANDER_ZONES,
        "permanent_filter": {"is_commander": True}, "prompt": "Commander wählen",
        "then": [{"type": "bind", "params": {
            "name": "n",
            "amount": {"kind": "characteristic", "characteristic": "mana_value", "of": "previous_subject"},
            "effects": [
                {"type": "draw", "params": {"count": "$n"}},
                {"type": "lose_life", "params": {"amount": "$n"}},
            ],
        }}],
    })])]


register("Stinging Study", _stinging_study)
