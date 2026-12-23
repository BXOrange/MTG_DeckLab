"""MEC-205: an Aura card put onto the battlefield without being cast is attached as it enters to an object its controller
chooses (RULE 303.4f, not a target), or it stays where it is when nothing can be enchanted (RULE 303.4g)."""
from mtg_analyzer.models.game.game_state import Zone
from tests.support.deck_batch import RICH, activate, attack, card, cast, game, put_on_battlefield


def _host_choice(eng):
    choice = eng.state.pending_choice
    assert choice is not None and choice["kind"] == "hand_entry_attachment"
    return choice


def _choose(eng, host):
    eng.resolve_pending_choice(str(host.instance_id))
    eng.resolve_until_stable()


def test_retether_attaches_each_aura_to_a_creature_chosen_on_entry_and_leaves_the_rest():
    eng = game(library=3)
    bear = put_on_battlefield(eng, "Grizzly Bears")
    land = put_on_battlefield(eng, "Forest")
    pacifism = card(eng, "Pacifism", zone=Zone.GRAVEYARD)  # Enchant creature
    wild_growth = card(eng, "Wild Growth", zone=Zone.GRAVEYARD)  # Enchant land: never a creature
    retether = card(eng, "Retether", zone=Zone.HAND)
    cast(eng, retether)
    choice = _host_choice(eng)
    assert {o["instance_id"] for o in choice["options"] if "instance_id" in o} == {bear.instance_id}  # creatures only
    assert not any("player_id" in o for o in choice["options"])
    _choose(eng, bear)
    assert pacifism.zone == Zone.BATTLEFIELD and pacifism.attached_to == bear.instance_id
    assert wild_growth.zone == Zone.GRAVEYARD and land.attached_to is None  # RULE 303.4g: it can't enchant a creature


def test_retether_without_a_creature_returns_nothing():
    eng = game(library=3)
    pacifism = card(eng, "Pacifism", zone=Zone.GRAVEYARD)
    cast(eng, card(eng, "Retether", zone=Zone.HAND))
    assert eng.state.pending_choice is None and pacifism.zone == Zone.GRAVEYARD


def test_nomad_mythmaker_offers_only_your_creatures_and_the_aura_is_not_targeted():
    eng = game(library=3)
    mine = put_on_battlefield(eng, "Grizzly Bears")
    theirs = put_on_battlefield(eng, "Grizzly Bears", player="p2")
    theirs.intrinsic_keywords.add("hexproof")
    aura = card(eng, "Pacifism", player="p2", zone=Zone.GRAVEYARD)  # any graveyard
    maker = put_on_battlefield(eng, "Nomad Mythmaker")
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    activate(eng, maker, targets=[aura])
    choice = _host_choice(eng)
    assert {o["instance_id"] for o in choice["options"]} == {mine.instance_id, maker.instance_id}
    _choose(eng, mine)
    assert aura.zone == Zone.BATTLEFIELD and aura.attached_to == mine.instance_id and aura.controller_id == "p1"


def _songbirds(aura="Pacifism", library=4):
    eng = game(library=library)
    bear = put_on_battlefield(eng, "Grizzly Bears")
    blessing = card(eng, "Songbirds' Blessing")
    blessing.attached_to = bear.instance_id
    found = card(eng, aura, zone=Zone.LIBRARY)  # the top card: the first one revealed
    return eng, bear, found


def test_songbirds_blessing_may_put_the_revealed_aura_onto_the_battlefield_attached_to_a_chosen_object():
    eng, bear, found = _songbirds()
    other = put_on_battlefield(eng, "Grizzly Bears", player="p2")
    other.intrinsic_keywords.add("hexproof")  # attaching is not targeting (RULE 303.4f)
    attack(eng, [bear])
    eng.resolve_until_stable()
    assert eng.state.pending_choice["kind"] == "dig_hit_entry"
    eng.resolve_pending_choice("battlefield")
    choice = _host_choice(eng)
    assert {o["instance_id"] for o in choice["options"]} >= {bear.instance_id, other.instance_id}
    _choose(eng, other)
    assert found.zone == Zone.BATTLEFIELD and found.attached_to == other.instance_id


def test_songbirds_blessing_declining_puts_the_aura_into_hand():
    eng, bear, found = _songbirds()
    attack(eng, [bear])
    eng.resolve_until_stable()
    eng.resolve_pending_choice("hand")
    eng.resolve_until_stable()
    assert found.zone == Zone.HAND and found in eng.state.player_by_id("p1").hand
    assert eng.state.pending_choice is None


def test_songbirds_blessing_an_aura_with_nothing_to_enchant_goes_to_hand_without_a_question():
    eng, bear, found = _songbirds("Wild Growth")  # Enchant land, and no land is in play
    attack(eng, [bear])
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None and found.zone == Zone.HAND  # RULE 303.4g


def _ouphe(x):
    eng = game(library=6)
    bear = put_on_battlefield(eng, "Grizzly Bears")
    first = card(eng, "Pacifism", zone=Zone.LIBRARY)
    second = card(eng, "Pacifism", zone=Zone.LIBRARY)  # on top: revealed first
    ouphe = card(eng, "Knickknack Ouphe", zone=Zone.HAND)
    cast(eng, ouphe, x=x)
    return eng, bear, ouphe, first, second


def _inspect_answer(eng, option_id):
    eng.resolve_pending_choice(option_id)
    eng.resolve_until_stable()


def test_knickknack_ouphe_puts_any_number_of_revealed_auras_onto_the_battlefield_each_attached_as_it_enters():
    eng, bear, ouphe, first, second = _ouphe(3)
    _inspect_answer(eng, "done")  # acknowledge the revealed top three
    for aura in (second, first):
        _inspect_answer(eng, str(aura.instance_id))
    _choose(eng, bear)
    _choose(eng, ouphe)  # each Aura picks its own host, not a target
    assert second.zone == Zone.BATTLEFIELD and first.zone == Zone.BATTLEFIELD
    assert {first.attached_to, second.attached_to} == {bear.instance_id, ouphe.instance_id}
    library = eng.state.player_by_id("p1").library
    assert len(library) == 6 and first not in library and second not in library  # the rest went to the bottom


def test_knickknack_ouphe_x_caps_both_the_pool_and_the_mana_value():
    eng, bear, ouphe, first, second = _ouphe(1)  # Pacifism has mana value 2: not eligible with X = 1
    _inspect_answer(eng, "done")
    assert eng.state.pending_choice is None
    assert first.zone == Zone.LIBRARY and second.zone == Zone.LIBRARY and not first.attached_to


def test_knickknack_ouphe_declining_leaves_the_auras_in_the_library():
    eng, bear, ouphe, first, second = _ouphe(3)
    _inspect_answer(eng, "done")
    _inspect_answer(eng, "decline")
    assert first.zone == Zone.LIBRARY and second.zone == Zone.LIBRARY and eng.state.pending_choice is None
