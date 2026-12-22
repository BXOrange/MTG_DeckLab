"""MEC-198 residue: landwalk of a chosen land type (RULE 702.14, 305.6, 613.1f, 608.2d, 601.2b).

Rulings checked (understand-card `rulings`): Giant Slug (the activating player picks at their next upkeep even if the Slug
changed controllers; the pick is made when the delayed ability resolves), Illusionary Presence (only existing land types,
no snow), Traveler's Cloak (any existing land type, basic or not), Barbarian Guides (snow land of the chosen subtype)."""

from __future__ import annotations

from mtg_analyzer.game import combat
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, card, cast, filler, game, pick_label, step


def _lands(eng, player, *names):
    return [filler(eng, f"{n}-{player}", f"Land — {n}", player=player) for n in names]


def _walks(obj):
    """The specific ``<type>walk`` slugs; the bare family word ``landwalk`` (printed in the cards' own text) never matches a land."""
    return combat._landwalk_slugs(obj) - {combat.LANDWALK_FAMILY}


def _activate(eng, source, targets=None):
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    activate(eng, source, targets=targets)


def _blocked_by(eng, attacker, blocker):
    attacker.attacking = True
    attacker.combat_defender = {"kind": "player", "id": "p2"}
    eng.recompute_continuous_effects()
    return not eng.can_block(eng.state.player_by_id("p2"), blocker, attacker)


def test_giant_slug_picks_at_the_next_upkeep_and_walks_that_turn_only():
    eng = game()
    slug = card(eng, "Giant Slug")
    _lands(eng, "p2", "Swamp")
    wall = filler(eng, "Wall", player="p2", power=0, toughness=4)
    _activate(eng, slug)
    assert eng.state.pending_choice is None and not _walks(slug)  # nothing chosen yet (RULE 603.7)
    step(eng, "upkeep")
    answer(eng, pick_label("Swamp"))
    assert _walks(slug) == {"swampwalk"}
    assert _blocked_by(eng, slug, wall)  # defending player controls a Swamp: unblockable
    eng._step_cleanup()  # RULE 514.2: "until end of turn" effects end
    assert not _walks(slug)


def test_giant_slug_only_offers_the_five_basic_types():
    eng = game()
    slug = card(eng, "Giant Slug")
    _activate(eng, slug)
    step(eng, "upkeep")
    ids = [o["id"] for o in eng.state.pending_choice["options"]]
    assert ids == ["Plains", "Island", "Swamp", "Mountain", "Forest"]


def test_giant_slug_chosen_by_the_activator_after_a_control_change():
    eng = game()
    slug = card(eng, "Giant Slug")
    _activate(eng, slug)
    slug.controller_id = "p2"  # the 2004 ruling: the activating player still chooses at their next upkeep
    step(eng, "upkeep", player="p1")
    assert eng.state.pending_choice["player_id"] == "p1"


def test_illusionary_presence_offers_every_land_type_including_nonbasic_and_no_snow():
    eng = game()
    presence = card(eng, "Illusionary Presence")
    _lands(eng, "p2", "Locus")
    wall = filler(eng, "Wall", player="p2", power=0, toughness=4)
    step(eng, "upkeep")
    ids = [o["id"] for o in eng.state.pending_choice["options"]]
    assert {"Locus", "Forest", "Urza's", "Power-Plant"} <= set(ids) and "Snow" not in ids
    answer(eng, pick_label("Locus"))
    assert _walks(presence) == {"locuswalk"}
    assert _blocked_by(eng, presence, wall)


def test_illusionary_presence_walk_is_for_the_chosen_type_only():
    eng = game()
    presence = card(eng, "Illusionary Presence")
    _lands(eng, "p2", "Island")
    wall = filler(eng, "Wall", player="p2", power=0, toughness=4)
    step(eng, "upkeep")
    answer(eng, pick_label("Swamp"))
    assert not _blocked_by(eng, presence, wall)


def test_travelers_cloak_stores_the_type_as_it_enters_and_grants_it_to_the_host():
    eng = game()
    host = filler(eng, "Host", power=2, toughness=2)
    _lands(eng, "p2", "Gate")
    wall = filler(eng, "Wall", player="p2", power=0, toughness=4)
    cloak = card(eng, "Traveler's Cloak", zone=Zone.HAND)
    cast(eng, cloak, targets=[host])
    answer(eng, pick_label("Gate"))
    assert cloak.zone == Zone.BATTLEFIELD and cloak.chosen_land_type == "Gate"
    assert _walks(host) == {"gatewalk"}
    assert _blocked_by(eng, host, wall)
    assert len(eng.state.player_by_id("p1").hand) == 1  # "When this Aura enters, draw a card."


def test_travelers_cloak_walk_ends_with_the_aura():
    eng = game()
    host = filler(eng, "Host", power=2, toughness=2)
    cloak = card(eng, "Traveler's Cloak", zone=Zone.HAND)
    cast(eng, cloak, targets=[host])
    answer(eng, pick_label("Forest"))
    assert _walks(host) == {"forestwalk"}
    eng.state.battlefield.remove(cloak)
    eng.state.player_by_id("p1").graveyard.append(cloak)
    cloak.zone = Zone.GRAVEYARD
    eng.recompute_continuous_effects()
    assert not _walks(host)


def test_barbarian_guides_snow_walk_needs_a_snow_land_and_the_creature_returns_at_end_step():
    eng = game()
    guides = card(eng, "Barbarian Guides")
    guides.summoning_sick = False
    friend = filler(eng, "Friend", power=2, toughness=2)
    plain_island, = _lands(eng, "p2", "Island")
    wall = filler(eng, "Wall", player="p2", power=0, toughness=4)
    _activate(eng, guides, targets=[friend])
    answer(eng, pick_label("Island"))
    assert _walks(friend) == {"snowislandwalk"}
    assert not _blocked_by(eng, friend, wall)  # a non-snow Island does not stop blocks (RULE 702.14c, 205.4)
    plain_island.card.type_line = "Snow Land — Island"
    eng.recompute_continuous_effects()
    assert _blocked_by(eng, friend, wall)
    step(eng, "end")
    assert friend.zone == Zone.HAND


def test_a_second_pick_is_not_polluted_by_the_first():
    eng = game()
    slug = card(eng, "Giant Slug")
    _activate(eng, slug)
    step(eng, "upkeep")
    answer(eng, pick_label("Swamp"))
    assert _walks(slug) == {"swampwalk"}
    eng._step_cleanup()
    _activate(eng, slug)
    step(eng, "upkeep")
    answer(eng, pick_label("Island"))
    assert _walks(slug) == {"islandwalk"}
