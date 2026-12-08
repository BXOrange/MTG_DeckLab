from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from . import chandra_torch_of_defiance_runtime  # noqa: F401  (registers this card's runtime effect type)


def _chandra_torch_of_defiance() -> list[AbilitySpec]:
    """+1: Exile the top card of your library. You may cast that card. If you don't, Chandra deals 2 damage to each opponent.
    +1: Add {R}{R}.
    −3: Chandra deals 4 damage to target creature.
    −7: You get an emblem with "Whenever you cast a spell, this emblem deals 5 damage to any target."

    — PAR-336. Three of the four loyalty abilities are the parser's own claim. The first +1 is one runtime effect: it
    exiles the top card and offers the cast during the resolution (RULE 608.2g, paid normally), and the new
    ``if_not_cast_specs`` of `RulesEngine._request_resolution_play` run the burn when the offer closes uncast, including
    when the card is a land or cannot be paid for. Authored rather than parsed because the cast-or-else shape belongs to
    this card (and Vaan, Street Thief), so a parser row would add a type or key for one card.
    """
    return [
        AbilitySpec(
            "activated", [EffectSpec("chandra_exile_cast_or_burn", {})], cost={"loyalty": 1},
            raw_text="+1: exile the top card of your library. you may cast that card. if you don't, ~ deals 2 damage to each opponent.",
        ),
        AbilitySpec(
            "activated", [EffectSpec("add_mana", {"colors": ["R", "R"]})], cost={"loyalty": 1},
            raw_text="+1: add {r}{r}.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("damage", {"amount": 4, "target_kind": {"pools": [{
                "object": "permanent", "zone": "battlefield", "honours": ["color", "mana_value", "creature_filter"],
                "emit_controller": True, "terms": [{"types": ["creature"]}]}]}})],
            cost={"loyalty": -3}, raw_text="−3: ~ deals 4 damage to target creature.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("create_emblem", {"ability": {
                "ability_kind": "triggered",
                "effects": [{"type": "damage", "params": {"amount": 5, "target_kind": {"pools": [
                    {"object": "permanent", "zone": "battlefield", "honours": ["color", "creature_filter"],
                     "terms": [{"types": ["creature"]}]},
                    {"object": "permanent", "zone": "battlefield",
                     "terms": [{"types": ["planeswalker", "battle"], "not_types": ["creature"]}]},
                    {"object": "player", "zone": None, "honours": ["color"]}]}}}],
                "trigger": {"event": "SPELL_CAST", "condition": {"subject": "you"}},
                "cost": None, "target": None, "keyword": None, "modes": None, "additional_cost": None,
                "additional_cost_optional": False, "conditional_flash": None, "cast_timing_restriction": None,
                "cast_condition": None, "flash_extra_cost": None, "free_cast_condition": None, "optional": False,
                "raw_text": "whenever you cast a spell, ~ deals 5 damage to any target.",
                "parser": {"version": "nested", "source": "rule:oracle", "confidence": 1.0}}})],
            cost={"loyalty": -7},
            raw_text='−7: you get an emblem with "whenever you cast a spell, this emblem deals 5 damage to any target."',
        ),
    ]


register("Chandra, Torch of Defiance", _chandra_torch_of_defiance)
