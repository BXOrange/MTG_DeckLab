from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.catalogue.effect_rows.search_control_attach import ANY_NUMBER_SEARCH_CAP
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "exile up to one target permanent that's one or more colors" -- the parser's own reading of both cast triggers.
_EXILE_COLORED_PERMANENT = {"effects": [
    {"type": "choose_targets", "params": {"kinds": ["permanent"], "count": 1, "optional": True, "creature_filter": {}}},
    {"type": "for_each", "params": {"over": {"targets": True, "simultaneous": True}, "effects": [
        {"type": "exile", "params": {"target_kind": {"pools": [{
            "object": "permanent", "zone": "battlefield", "honours": ["color", "mana_value", "creature_filter"],
            "emit_controller": True, "attach_host": True}]}, "colors": ["W", "U", "B", "R", "G"]}}]}},
]}


def _ugin_eye_of_the_storms() -> list[AbilitySpec]:
    """When you cast this spell, exile up to one target permanent that's one or more colors.
    Whenever you cast a colorless spell, exile up to one target permanent that's one or more colors.
    +2: You gain 3 life and draw a card.
    0: Add {C}{C}{C}.
    −11: Search your library for any number of colorless nonland cards, exile them, then shuffle. Until end of turn, you may cast those cards without paying their mana costs.

    — PAR-336. Everything but the ultimate is the parser's own claim. The ultimate is the library `search` to exile with
    `track_exiled_with` (RULE 607.2a) and, once the search has finished picking, its ``then_specs`` window: the
    `cast_window_exiled_pool` over the cards linked to Ugin, spells only, free (RULE 118.9), this turn. Authored rather
    than parsed because no other card pairs a search-to-exile with a "those cards" window, so a parser row would need a
    search-aware pool referent for one card. A second -11 would also re-open the window on cards a first one left
    exiled; Ugin's ultimate does not repeat in practice.
    """
    return [
        AbilitySpec(
            "triggered", [EffectSpec("seq", dict(_EXILE_COLORED_PERMANENT))],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "self"}},
            raw_text="when you cast this spell, exile up to 1 target permanent that's 1 or more colors.",
        ),
        AbilitySpec(
            "triggered", [EffectSpec("seq", dict(_EXILE_COLORED_PERMANENT))],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "you"}, "spell_filter": {"colorless": True}},
            raw_text="whenever you cast a colorless spell, exile up to 1 target permanent that's 1 or more colors.",
        ),
        AbilitySpec(
            "activated", [EffectSpec("gain_life", {"amount": 3}), EffectSpec("draw", {"count": 1})],
            cost={"loyalty": 2}, raw_text="+2: you gain 3 life and draw a card.",
        ),
        AbilitySpec(
            "activated", [EffectSpec("add_mana", {"colors": ["C", "C", "C"]})],
            cost={"loyalty": 0}, raw_text="0: add {c}{c}{c}.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("search", {
                "criteria": {"color": "colorless", "without_type": ["land"]}, "destination": "exile",
                "count": ANY_NUMBER_SEARCH_CAP, "track_exiled_with": True,
                "then_specs": [{"type": "cast_window_exiled_pool", "params": {
                    "linked": True, "same_turn_only": True, "only_spells": True, "free": True}}],
            })],
            cost={"loyalty": -11},
            raw_text="−11: search your library for any number of colorless nonland cards, exile them, then shuffle. "
                     "until end of turn, you may cast those cards without paying their mana costs.",
        ),
    ]


register("Ugin, Eye of the Storms", _ugin_eye_of_the_storms)
