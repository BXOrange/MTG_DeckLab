from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _surge_of_salvation() -> list[AbilitySpec]:
    """You and permanents you control gain hexproof until end of turn. Prevent all damage that black and/or red sources
    would deal to creatures you control this turn.

    PAR-353 batch 6. RULE 611.2c: "permanents you control" is the group fixed as the spell resolves (`lock_group`),
    so a permanent that enters later gets no hexproof. RULE 702.11b: the player half is the existing one-turn player
    hexproof marker. RULE 615: the prevention is the board-wide creature shield (`recipient_creatures_scope`), live
    over "creatures you control this turn" (a creature entering later is covered), filtered to sources that are black
    or red (`color_any`, a multicolored black-and-green source qualifies).
    """
    return [AbilitySpec("spell_effect", [
        EffectSpec("grant_until", {
            "duration": "end_of_turn", "lock_group": True, "target_kind": None,
            "static": {"type": "grant_keyword", "params": {
                "affects": {"zone": "battlefield", "of": "you", "filter": {}}, "keywords": ["hexproof"]}},
        }),
        EffectSpec("grant_player_hexproof_until_eot", {}),
        EffectSpec("prevent_damage_shield", {
            "amount": "all", "recipient_creatures_scope": "you_control",
            "source_filter": {"object_filter": {"color_any": ["B", "R"]}},
        }),
    ])]


register("Surge of Salvation", _surge_of_salvation)
