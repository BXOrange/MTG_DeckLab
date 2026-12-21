from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kill_switch() -> list[AbilitySpec]:
    """{2}, {T}: Tap all other artifacts. They don't untap during their controllers' untap steps for as long as this
    artifact remains tapped.

    RULE 611.2b: the tapped artifacts are a group fixed as the ability resolves (`lock_group`); the `no_untap`
    lock ends for good once the Switch untaps (``source_tapped`` duration condition), like Hedge Whisperer's.
    """
    others = {"zone": "battlefield", "of": "any", "filter": {"card_type": "artifact", "not_reference": True}}
    return [
        AbilitySpec(
            "activated",
            [
                EffectSpec("tap", {"selector": others, "untap": False}),
                EffectSpec("grant_until", {
                    "duration": "end_of_turn", "target_kind": None, "lock_group": True,
                    "condition": {"kind": "source_tapped"},
                    "static": {"type": "no_untap", "params": {"affects": others}},
                }),
            ],
            cost={"text": "{2}, {T}"},
        ),
    ]


register("Kill Switch", _kill_switch)
