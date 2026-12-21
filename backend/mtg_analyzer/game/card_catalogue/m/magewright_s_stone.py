from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _magewright_s_stone() -> list[AbilitySpec]:
    """{1}, {T}: Untap target creature that has an activated ability with {T} in its cost.

    -- PAR-342. The parser's own "{1}, {T}: untap target creature with <qualifier>" shape (one announced creature
    target, then an untapping `tap` over it) with the qualifier as the ``has_tap_cost_ability`` creature filter
    (`combat.matches_object_filter`, RULE 602.1 / 107.5): printed, granted and mana abilities all count (official
    ruling 2006-05-01), while "tap an untapped creature you control" costs do not ({T} is the symbol only).
    """
    return [AbilitySpec(
        "activated",
        [EffectSpec("seq", {"effects": [
            {"type": "choose_targets", "params": {
                "kinds": ["creature"], "count": 1, "optional": False,
                "creature_filter": {"card_type": "creature", "has_tap_cost_ability": True}}},
            {"type": "for_each", "params": {"over": {"targets": True, "simultaneous": True}, "effects": [
                {"type": "tap", "params": {
                    "target_kind": {"pools": [{
                        "object": "permanent", "zone": "battlefield",
                        "honours": ["color", "mana_value", "creature_filter"], "emit_controller": True,
                        "terms": [{"types": ["creature"]}]}]},
                    "untap": True}}]}},
        ]})],
        cost={"text": "{1}, {t}"},
        raw_text="{1}, {t}: untap target creature that has an activated ability with {t} in its cost.",
    )]


register("Magewright's Stone", _magewright_s_stone)
