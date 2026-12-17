"""ENG-76: statics over a class of spells read the cast triggers' phrase grammar and judge the spell being cast.

RULE 601.2f (cost modifiers), 601.3a (cast limits), 101.2 ("can't be countered"), 708.4 (face-down spells)."""

import pytest

from mtg_analyzer.game import continuous
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.catalogue.spell_phrase import parse_spell_class
from mtg_analyzer.parser.oracle.catalogue.static_handlers import static_effect_specs
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.support.deck_batch import card, cast, filler, game


def _discount(engine, spell, player="p1", targets=None):
    return continuous.cost_reduction_for(engine.state, engine.state.player_by_id(player), spell, targets=targets)[0]


@pytest.mark.parametrize("phrase,caster,spell_filter", [
    ("creature spells with flying you cast", "you", {"card_type": "creature", "keyword": "flying"}),
    ("instant and sorcery spells your opponents cast", "opponents", {"card_type_any": ["instant", "sorcery"]}),
    ("red creature spells and green creature spells", "all",
     {"any_of": [{"color": "R", "card_type": "creature"}, {"color": "G", "card_type": "creature"}]}),
    ("multicolored spells you cast", "you", {"multicolored": True}),
])
def test_a_spell_class_is_one_filter(phrase, caster, spell_filter):
    spells = parse_spell_class(phrase)
    assert (spells.caster, spells.spell_filter) == (caster, spell_filter)


@pytest.mark.parametrize("clause", [
    "sparkly spells you cast cost {1} less to cast",
    "spells your opponents cast cost {1} more to cast for each artifact you control",  # counted for the wrong player
])
def test_unread_parts_fail_the_whole_clause(clause):
    assert static_effect_specs(clause) is None


def test_a_kicked_class_is_read_for_cost_changes_only():
    # RULE 601.2b: the kicker is announced before the total cost is determined (601.2f), so a cost change can judge it; every
    # other consumer of a spell class (a cast limit, "can't be countered") judges the spell before that choice.
    (spec,) = static_effect_specs("kicked spells you cast cost {1} less to cast")
    assert spec.params["spell_filter"] == {"kicked": True}
    assert parse_spell_class("kicked spells you cast") is None


def test_animar_discounts_creature_spells_per_counter():
    eng = game(library=0)
    animar = card(eng, "Animar, Soul of Elements")
    bear, rock = card(eng, "Grizzly Bears", zone=Zone.HAND), card(eng, "Sol Ring", zone=Zone.HAND)
    assert _discount(eng, bear) == 0
    animar.counters["+1/+1"] = 3
    eng.recompute_continuous_effects()
    assert _discount(eng, bear) == 3 and _discount(eng, rock) == 0


def test_hinata_counts_the_chosen_targets_for_both_sides():
    eng = game(library=0)
    card(eng, "Hinata, Dawn-Crowned")
    one, two = filler(eng, "One", player="p2"), filler(eng, "Two", player="p2")
    bolt, theirs = card(eng, "Lightning Bolt", zone=Zone.HAND), card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    assert _discount(eng, bolt, targets=[one, two]) == 2
    assert _discount(eng, bolt, targets=[]) == 0
    assert _discount(eng, theirs, player="p2", targets=[one]) == -1
    assert _discount(eng, theirs, player="p2") == 0  # RULE 601.2c: no targets chosen yet, so no tax is promised


def test_a_colored_increase_is_paid_in_that_color():
    eng = game(library=0)
    card(eng, "Jade Leech")
    bears, player = card(eng, "Grizzly Bears", zone=Zone.HAND), eng.state.player_by_id("p1")
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    player.mana_pool.add_many({"G": 1, "C": 1})
    assert not eng.can_cast(player, bears)
    cast(eng, bears, pool={"G": 1})  # {1}{G} plus {G}
    assert bears.zone == Zone.BATTLEFIELD and player.mana_pool.total() == 0


def test_kadena_discounts_only_the_first_face_down_creature_spell():
    eng = game(library=5)
    card(eng, "Kadena, Slinking Sorcerer")
    first, second = card(eng, "Battering Craghorn", zone=Zone.HAND), card(eng, "Battering Craghorn", zone=Zone.HAND)
    assert _discount(eng, first) == 0  # face up it is an ordinary creature spell
    player = eng.state.player_by_id("p1")
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    assert eng.can_cast(player, first, face="face_down")
    eng.cast_spell(player, first, face="face_down")  # RULE 702.37c: {3} less {3}
    eng.resolve_until_stable()
    assert first.zone == Zone.BATTLEFIELD and first.face_down
    assert not eng.can_cast(player, second, face="face_down")


def test_deafening_silence_counts_only_noncreature_spells():
    eng = game(library=0)
    card(eng, "Deafening Silence")
    ring, other, bears = (card(eng, name, zone=Zone.HAND) for name in ("Sol Ring", "Mind Stone", "Grizzly Bears"))
    cast(eng, ring)
    player = eng.state.player_by_id("p1")
    limits = lambda obj: continuous.cast_limit_reached(eng.state, player, obj, obj.card)  # noqa: E731
    assert limits(other) and not limits(bears)


@pytest.mark.parametrize("source,spell,player,protected", [
    ("Gaea's Herald", "Grizzly Bears", "p2", True),       # every player's creature spells
    ("Prowling Serpopard", "Grizzly Bears", "p2", False),  # only its controller's
    ("Prowling Serpopard", "Grizzly Bears", "p1", True),
    ("Prowling Serpopard", "Sol Ring", "p1", False),
])
def test_uncounterable_classes(source, spell, player, protected):
    eng = game(library=0)
    card(eng, source)
    obj = card(eng, spell, player=player, zone=Zone.HAND)
    assert eng.rules._is_cant_be_countered(obj) is protected


def test_a_class_by_chosen_type_needs_the_choice_to_be_read():
    """Stenn chooses a *card* type, which ``subtype_from_source`` does not judge: the card must stay open."""
    text = "As Test enters, choose a card type other than creature or land.\nSpells you cast of the chosen type cost {1} less to cast."
    assert parse_oracle(Card(id="t", name="Test", type_line="Legendary Creature", oracle_text=text)).coverage == "UNMODELED"


# --- PAR-339, first batch: the gates of "this spell costs ..." ------------------------------------------------------------


def _self_discount(engine, spell, targets=None):
    return continuous.self_cost_reduction_for(spell, engine.state, caster_id="p1", targets=targets)


def test_avatar_gates_read_the_board_before_and_after_the_condition_holds():
    eng = game(library=0)
    might, will, hope = (card(eng, f"Avatar of {name}", zone=Zone.HAND) for name in ("Might", "Will", "Hope"))
    in_hand = filler(eng, "Held", player="p2", zone=Zone.HAND)
    assert [_self_discount(eng, spell)[0] for spell in (might, will, hope)] == [0, 0, 0]
    filler(eng, "Mine")
    for i in range(4):
        filler(eng, f"Theirs {i}", player="p2")
    assert _self_discount(eng, might)[0] == 0  # 4 against 1 is only three more
    filler(eng, "Theirs 4", player="p2")
    eng.state.player_by_id("p2").hand.remove(in_hand)
    eng.state.player_by_id("p1").life = 3
    assert [_self_discount(eng, spell)[0] for spell in (might, will, hope)] == [6, 6, 6]


def test_stormwing_entity_drops_generic_and_blue():
    eng = game(library=5)
    entity = card(eng, "Stormwing Entity", zone=Zone.HAND)  # {3}{U}{U}
    player = eng.state.player_by_id("p1")
    assert eng.effective_cast_cost(player, entity).converted_mana_cost == 5
    cast(eng, card(eng, "Opt", zone=Zone.HAND))
    cost = eng.effective_cast_cost(player, entity)
    assert repr(cost) == "ManaCost('{1}{U}')"


def test_vanish_into_eternity_taxes_only_a_creature_target():
    eng = game(library=0)
    vanish = card(eng, "Vanish into Eternity", zone=Zone.HAND)
    creature, rock = filler(eng, "Bear", player="p2"), card(eng, "Sol Ring", player="p2")
    assert _self_discount(eng, vanish, targets=[creature])[0] == -3
    assert _self_discount(eng, vanish, targets=[rock])[0] == 0


def test_an_unread_gate_leaves_the_discount_unclaimed():
    assert static_effect_specs("this spell costs {2} less to cast if the moon is full") is None
    assert static_effect_specs("during a full moon, this spell costs {2} less to cast") is None


def test_anywhere_other_than_your_hand_includes_the_command_zone():
    eng = game(library=0)
    card(eng, "Sage of the Beyond")
    in_hand = card(eng, "Grizzly Bears", zone=Zone.HAND)
    in_exile, commander = (card(eng, "Grizzly Bears", zone=zone) for zone in (Zone.EXILE, Zone.COMMAND))
    assert [_discount(eng, spell) for spell in (in_hand, in_exile, commander)] == [0, 2, 2]


def test_a_coloured_reduction_is_read_and_spills_unless_only_colored_mana_is_reduced():
    # RULE 118.7b/c: the spill into generic is the default; the sentence turns it off (``colored_only``).
    [plain] = static_effect_specs("spells you cast cost {u}{u} less to cast")
    assert plain.params["colored"] == {"U": 2} and "colored_only" not in plain.params
    [only] = static_effect_specs(
        "cleric spells you cast cost {w}{b} less to cast. this effect reduces only the amount of colored mana you pay")
    assert only.params["colored"] == {"W": 1, "B": 1} and only.params["colored_only"] is True
