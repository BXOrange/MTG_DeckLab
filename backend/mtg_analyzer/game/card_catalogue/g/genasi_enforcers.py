from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _genasi_enforcers() -> list[AbilitySpec]:
    """Myriad (Whenever this creature attacks, for each opponent other than defending player, you may create a token copy that's tapped and attacking that player or a planeswalker they control. Exile the tokens at end of combat.)
    {1}{R}: Creatures you control named Genasi Enforcers get +1/+0 until end of turn.

    PAR-342. Myriad is the printed keyword. The activated ability is a group `pump` over the creatures you control
    whose name is exactly Genasi Enforcers (RULE 201.2), resolved at resolution (RULE 611.2c: later arrivals get nothing).
    """
    return [
        AbilitySpec("activated", [EffectSpec("pump", {
            "power": 1, "toughness": 0,
            "selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "name": "Genasi Enforcers"}}})],
            cost={"text": "{1}{R}"}),
    ]


register('Genasi Enforcers', _genasi_enforcers)
