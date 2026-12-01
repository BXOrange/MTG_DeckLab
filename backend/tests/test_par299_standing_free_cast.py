"""PAR-299: the unlimited standing "You may cast [<kind>] spells [from your hand] without paying their mana costs."
(Omniscience, Dracogenesis) as a `free_cast_permission` static without the once-per-turn cap (the capped Vision /
Zaffai form is covered by test_par299_granted_alt_costs).

Official rulings checked (understand-card ``rulings``): Omniscience and Dracogenesis (a spell cast this way has no mana
cost paid; additional costs are still paid; timing restrictions still apply; X is 0).
Omnipresence ("mana value less than or equal to the number of creatures you control") stays unclaimed: the permission
has no dynamic mana-value bound yet."""

from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.catalogue.alt_cost_grant import parse_granted_free_cast
from tests.support.deck_batch import card, game, main_phase


def test_parse_forms():
    [spec] = parse_granted_free_cast("you may cast spells from your hand without paying their mana costs.")
    assert spec.params == {"from_hand": True}
    [spec] = parse_granted_free_cast("you may cast dragon spells without paying their mana costs.")
    assert spec.params == {"spell_criteria": {"type": "dragon"}}
    [spec] = parse_granted_free_cast("once during each of your turns, you may cast an instant spell from your hand "
                                     "without paying its mana cost.")
    assert spec.params["once_per_turn"] and spec.params["from_hand"]
    # the once-per-turn forms name the hand; an unlimited form with a mana-value bound is not modelled
    assert parse_granted_free_cast("once each turn, you may cast creature spells without paying its mana cost") is None
    assert parse_granted_free_cast("you may cast spells with mana value less than or equal to the number of creatures "
                                   "you control from your hand without paying their mana costs.") is None


def _setup(permanent, spell):
    engine = game()
    main_phase(engine)
    card(engine, permanent)
    return engine, engine.state.player_by_id("p1"), card(engine, spell, zone=Zone.HAND)


def test_omniscience_casts_from_hand_for_free_and_only_for_its_controller():
    engine, p1, bears = _setup("Omniscience", "Grizzly Bears")
    assert not engine.can_cast(p1, bears)                      # no mana, no permission applied by the plain path
    assert engine.can_cast(p1, bears, free=True)
    engine.cast_spell(p1, bears, free=True)
    engine.resolve_until_stable()
    assert bears.zone == Zone.BATTLEFIELD
    other = card(engine, "Grizzly Bears", player="p2", zone=Zone.HAND)
    assert not engine.can_cast(engine.state.player_by_id("p2"), other, free=True)   # a permission of p1's only
    gy = card(engine, "Grizzly Bears", zone=Zone.GRAVEYARD)
    assert not engine.can_cast(p1, gy, free=True)              # "from your hand" only


def test_dracogenesis_covers_dragon_spells_only():
    engine, p1, dragon = _setup("Dracogenesis", "Shivan Dragon")
    bears = card(engine, "Grizzly Bears", zone=Zone.HAND)
    assert engine.can_cast(p1, dragon, free=True)
    assert not engine.can_cast(p1, bears, free=True)
