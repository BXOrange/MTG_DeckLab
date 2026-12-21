from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sygg_s_command() -> list[AbilitySpec]:
    """Choose two —
    • Create a token that's a copy of target Merfolk you control.
    • Creatures target player controls gain lifelink until end of turn.
    • Target player draws a card.
    • Tap target creature. Put a stun counter on it.

    PAR-342. A "choose two" modal sorcery (RULE 700.2d: two different modes). The copy, draw and tap-and-stun modes are
    the parser's own readings; the lifelink mode is a `pump` over the creatures the targeted player controls
    (``group_player``), fixed as it resolves (RULE 611.2c).
    """
    return [
        AbilitySpec("spell_effect", [],
            modes={"or_both": False, "at_least": False, "choose": 2, "options": [
                [EffectSpec("copy_permanent", {"target_kind": "creature_you_control", "creature_filter": {"subtype": "Merfolk"}})],
                [EffectSpec("pump", {"keywords": ["lifelink"], "group_player": "player", "selector": {
                    "zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}})],
                [EffectSpec("draw", {"count": 1, "target_kind": "player"})],
                [EffectSpec("tap", {"target_kind": "creature", "untap": False}),
                 EffectSpec("add_counters", {"count": 1, "kind": "stun", "previous_subject": True})]],
                "descriptions": ["create a token that's a copy of target merfolk you control.",
                                 "creatures target player controls gain lifelink until end of turn.",
                                 "target player draws a card.",
                                 "tap target creature. put a stun counter on it."]}),
    ]


register("Sygg's Command", _sygg_s_command)
