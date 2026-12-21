from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _scarwood_bandits() -> list[AbilitySpec]:
    """Forestwalk (This creature can't be blocked as long as defending player controls a Forest.)
    {2}{G}, {T}: Unless an opponent pays {2}, gain control of target artifact for as long as this creature remains on the battlefield.

    PAR-342. Forestwalk is the keyword catalogue's. The ability is the "unless any opponent pays" sweep
    (`all_players_decline_or` with ``opponents_only``, RULE 118.12): the target artifact is announced with the ability,
    each opponent in turn order may pay {2}, the first payment ends it, and only if everyone declines is control taken
    (RULE 611.2b ``on_battlefield`` window). The controller is never asked.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "forestwalk"}, raw_text="Forestwalk"),
        AbilitySpec(
            "activated",
            [EffectSpec("all_players_decline_or", {
                "cost": "{2}", "opponents_only": True, "unless": True,
                "effects": [{"type": "gain_control_until_eot", "params": {
                    "target_kind": "artifact", "duration": "permanent", "haste": False, "untap": False,
                    "while_source": "on_battlefield"}}],
            })],
            cost={"text": "{2}{G}, {T}"},
        ),
    ]


register("Scarwood Bandits", _scarwood_bandits)
