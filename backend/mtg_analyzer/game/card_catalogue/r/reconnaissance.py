from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _reconnaissance() -> list[AbilitySpec]:
    """{0}: Remove target attacking creature you control from combat and untap it. (If you activate during end of
    combat, the creature will untap after it deals combat damage.)

    -- PAR-336. The parser already claims "{0}: untap target attacking creature you control" as a `tap` with
    ``untap`` over a creature-you-control pool filtered to attackers; this adds ``remove_from_combat`` (RULE 506.4)
    to the same effect, so one target is removed from combat and untapped in one resolution.
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("tap", {
                "target_kind": {"pools": [{
                    "object": "permanent", "zone": "battlefield", "scope": "you",
                    "honours": ["color", "creature_filter"], "terms": [{"types": ["creature"]}],
                }]},
                "untap": True, "remove_from_combat": True, "creature_filter": {"attacking": True},
            })],
            cost={"text": "{0}"},
            raw_text="{0}: remove target attacking creature you control from combat and untap it.",
        ),
    ]


register("Reconnaissance", _reconnaissance)
