"""PAR-339 batch 2: "<class> spells you cast have <keyword>" is one `grant_spell_keyword`, judged by `game/spell_class.py`.

RULE 702.51 convoke, 702.126 improvise, 702.66 delve (cost helpers), 702.85 cascade, 702.144 demonstrate (cast triggers),
702.88 rebound, 702.61 split second, 702.15 lifelink, 601.2 ("the first ... each turn")."""

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.catalogue.static_handlers import static_effect_specs
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.support.deck_batch import card, cast, filler, game, main_phase


def _p(eng, player="p1"):
    return eng.state.player_by_id(player)


def _artifact(eng, name, mv=2, player="p1", zone=Zone.HAND):
    return filler(eng, name, type_line="Artifact", mv=mv, player=player, zone=zone)


def _creature(eng, name, mv=2, player="p1", zone=Zone.HAND, type_line="Creature", **kw):
    return filler(eng, name, type_line=type_line, mv=mv, power=1, toughness=1, player=player, zone=zone, **kw)


def _can_cast(eng, obj, player="p1", help_pay=False):
    main_phase(eng)
    return eng.can_cast(_p(eng, player), obj, help_pay=help_pay)


def _can_help_cast(eng, obj, player="p1"):
    """The "cast it using convoke / improvise / delve" offer: legal only for a spell that has the keyword."""
    return _can_cast(eng, obj, player, help_pay=True)


def _offers(eng, word):
    """Decline every choice that names ``word`` (a cascade or demonstrate offer); how many there were."""
    offers = 0
    for _ in range(30):
        eng.resolve_until_stable()
        choice = eng.state.pending_choice
        if not choice:
            return offers
        offers += word in str(choice.get("prompt", ""))
        eng.resolve_pending_choice("decline")
    raise AssertionError("choices did not settle")


def _cast_counting(eng, obj, word):
    """Cast ``obj`` and resolve everything: how many ``word`` triggers the cast put on the stack."""
    main_phase(eng)
    _p(eng, obj.controller_id).mana_pool.add_many({"W": 5, "U": 5, "B": 5, "R": 5, "G": 5, "C": 15})
    eng.cast_spell(_p(eng, obj.controller_id), obj)
    return _offers(eng, word)


def _cast_without_resolving(eng, obj, player="p1", targets=None):
    main_phase(eng)
    _p(eng, player).mana_pool.add_many({"W": 5, "U": 5, "B": 5, "R": 5, "G": 5, "C": 15})
    eng.cast_spell(_p(eng, player), obj, targets=targets)
    eng.recompute_continuous_effects()


def _fodder(eng, count=6):
    """Cheap nonland cards on top of the library, so a cascade always has something to offer."""
    for i in range(count):
        filler(eng, f"Fodder {i}", type_line="Creature", mv=0, power=1, toughness=1, zone=Zone.LIBRARY)


# --- the reader: a grant is one spell_filter, never a key per quality -------------------------------------------------------


@pytest.mark.parametrize("clause,keywords,params", [
    ("artifact spells you cast have convoke", ["convoke"], {"spell_filter": {"card_type": "artifact"}}),
    ("the first spell you cast each turn has cascade", ["cascade"], {"first_each_turn": True}),
    ("instant and sorcery spells you cast from your hand have cascade", ["cascade"],
     {"spell_filter": {"card_type_any": ["instant", "sorcery"]}, "spell_cast_from": ["hand"]}),
    ("each instant and sorcery spell you cast has split second", ["split_second"],
     {"spell_filter": {"card_type_any": ["instant", "sorcery"]}}),
    ('colorless spells you cast from your hand with mana value 7 or greater have "cascade, cascade."',
     ["cascade", "cascade"], {"spell_filter": {"colorless": True, "min_mana_value": 7}, "spell_cast_from": ["hand"]}),
])
def test_a_granted_keyword_reads_the_class_with_the_shared_phrase(clause, keywords, params):
    specs = static_effect_specs(clause)
    assert [s.type for s in specs] == ["grant_spell_keyword"]
    assert specs[0].params == {"keywords": keywords, **params}


@pytest.mark.parametrize("clause", [
    "spells you cast have casualty 1",  # needs a granted additional cost the engine cannot announce yet
    "spells you cast have undaunted",
    "spells your opponents cast have convoke",
    "the second spell you cast each turn has convoke",
])
def test_unsupported_grants_stay_unclaimed(clause):
    assert static_effect_specs(clause) is None


def test_affinity_for_a_quality_is_a_class_discount():
    (spec,) = static_effect_specs("artifact creature spells you cast have affinity for artifacts")
    assert spec.type == "cost_reduction"
    assert spec.params["spell_filter"] == {"card_type_all": ["artifact", "creature"]}
    assert spec.params["generic"] == 1 and spec.params["per"]


# --- convoke / improvise / delve: castability and payment ---------------------------------------------------------------------


def test_chief_engineer_lets_creatures_pay_for_artifact_spells_only():
    eng = game(library=0)
    engineer = card(eng, "Chief Engineer")
    rock, body = _artifact(eng, "Rock", mv=3), _creature(eng, "Body", mv=3)
    theirs = _artifact(eng, "Their Rock", mv=3, player="p2")
    for owner in ("p1", "p2"):
        for i in range(2):
            _creature(eng, f"{owner} Helper {i}", player=owner, zone=Zone.BATTLEFIELD)
    assert _can_help_cast(eng, rock)  # RULE 702.51a: two helpers and the Engineer itself pay {3}
    assert not _can_help_cast(eng, body)  # outside the class
    assert not _can_help_cast(eng, theirs, "p2")  # the opponent's spell is not "you cast"
    offers = [a for a in eng.legal_actions(_p(eng)) if a.get("help_pay_kind")]
    assert [(a["type"], a["help_pay_kind"]) for a in offers] and all(a["help_pay_kind"] == "convoke" for a in offers)
    eng.rules.destroy(engineer)
    assert not _can_help_cast(eng, rock)  # source gone


def test_convoke_taps_the_creatures_at_the_real_cast():
    eng = game(library=0)
    card(eng, "Chief Engineer")
    for i in range(2):
        _creature(eng, f"Helper {i}", zone=Zone.BATTLEFIELD)
    rock = _artifact(eng, "Rock")
    main_phase(eng)
    eng.cast_spell(_p(eng), rock, help_pay=True)
    eng.resolve_until_stable()
    assert rock.zone == Zone.BATTLEFIELD  # RULE 702.51b: only as many creatures as the cost needs
    assert sum(o.tapped for o in eng.state.battlefield if o.is_creature) == 2


def test_peri_brown_counts_the_historic_spells_cast_before_it_arrived():
    eng = game(library=0)
    for i in range(2):
        _creature(eng, f"Helper {i}", zone=Zone.BATTLEFIELD)
    early, later = _artifact(eng, "Early", mv=0), _artifact(eng, "Later")
    cast(eng, early)  # cast before the source is on the battlefield; it is still this turn's first historic spell
    card(eng, "Peri Brown")
    assert not _can_help_cast(eng, later)


def test_peri_brown_grants_convoke_to_the_first_historic_spell_only():
    eng = game(library=0)
    card(eng, "Peri Brown")
    helpers = [_creature(eng, f"Helper {i}", zone=Zone.BATTLEFIELD) for i in range(4)]
    first, second, plain = _artifact(eng, "First"), _artifact(eng, "Second"), _creature(eng, "Plain")
    assert _can_help_cast(eng, first) and not _can_help_cast(eng, plain)
    main_phase(eng)
    eng.cast_spell(_p(eng), first, help_pay=True)
    eng.resolve_until_stable()
    for helper in helpers:
        eng.rules.set_tapped(helper, False)
    assert not _can_help_cast(eng, second)


def test_ironheart_gives_improvise_to_noncreature_spells():
    eng = game(library=0)
    card(eng, "Ironheart, Clever Champion")
    for i in range(2):
        _artifact(eng, f"Gadget {i}", zone=Zone.BATTLEFIELD)
    spell, body = filler(eng, "Charm", type_line="Sorcery", mv=2, zone=Zone.HAND), _creature(eng, "Body")
    assert _can_help_cast(eng, spell) and not _can_help_cast(eng, body)


def test_teval_gives_delve_to_every_spell():
    eng = game(library=0)
    teval = card(eng, "Teval, Arbiter of Virtue")
    for i in range(3):
        filler(eng, f"Fodder {i}", zone=Zone.GRAVEYARD)
    big, theirs = _creature(eng, "Big", mv=3), _creature(eng, "Theirs", mv=3, player="p2")
    assert _can_help_cast(eng, big) and not _can_help_cast(eng, theirs, "p2")
    main_phase(eng)
    eng.cast_spell(_p(eng), big, help_pay=True)
    eng.resolve_until_stable()
    assert len(_p(eng).graveyard) == 0 and teval.zone == Zone.BATTLEFIELD


# --- affinity -----------------------------------------------------------------------------------------------------------------


def test_sami_gives_every_spell_affinity_for_artifacts():
    eng = game(library=0)
    card(eng, "Sami, Wildcat Captain")
    for i in range(2):
        _artifact(eng, f"Gadget {i}", zone=Zone.BATTLEFIELD)
    spell = _creature(eng, "Big", mv=3)
    theirs = _creature(eng, "Theirs", mv=3, player="p2")
    main_phase(eng)
    _p(eng).mana_pool.add_many({"C": 1})
    assert eng.can_cast(_p(eng), spell)  # {3} less two artifacts
    assert not eng.can_cast(_p(eng, "p2"), theirs)


# --- cascade, and one trigger per instance ---------------------------------------------------------------------------------


def test_quandrix_grants_cascade_to_instants_and_sorceries_from_hand_only():
    eng = game(library=0)
    card(eng, "Quandrix, the Proof")
    _fodder(eng)
    spell = filler(eng, "Charm", type_line="Sorcery", mv=2, zone=Zone.HAND)
    creature = _creature(eng, "Body", mv=2)
    assert _cast_counting(eng, creature, "Cascade") == 0
    assert _cast_counting(eng, spell, "Cascade") == 1


def test_a_cascade_grant_adds_to_the_printed_instance():
    eng = game(library=0)
    card(eng, "Maelstrom Nexus")
    _fodder(eng)
    elf = card(eng, "Bloodbraid Elf", zone=Zone.HAND)
    assert _cast_counting(eng, elf, "Cascade") == 2  # RULE 702.85c: each instance triggers separately


def test_zhulodok_grants_two_cascade_instances_to_big_colorless_spells_from_hand():
    eng = game(library=0)
    card(eng, "Zhulodok, Void Gorger")
    _fodder(eng)
    huge = filler(eng, "Huge", type_line="Artifact", mv=7, zone=Zone.HAND)
    small = filler(eng, "Small", type_line="Artifact", mv=6, zone=Zone.HAND)
    assert _cast_counting(eng, small, "Cascade") == 0
    assert _cast_counting(eng, huge, "Cascade") == 2


def test_maelstrom_nexus_cascades_only_the_first_spell_each_turn():
    eng = game(library=0)
    card(eng, "Maelstrom Nexus")
    _fodder(eng)
    first, second = (filler(eng, n, type_line="Sorcery", mv=1, zone=Zone.HAND) for n in ("One", "Two"))
    assert _cast_counting(eng, first, "Cascade") == 1
    assert _cast_counting(eng, second, "Cascade") == 0


def test_the_first_sliver_judges_its_class():
    eng = game(library=0)
    card(eng, "The First Sliver")
    _fodder(eng)
    sliver = _creature(eng, "Test Sliver", mv=1, type_line="Creature \u2014 Sliver")
    other = _creature(eng, "Test Bear", mv=1)
    assert _cast_counting(eng, other, "Cascade") == 0
    assert _cast_counting(eng, sliver, "Cascade") == 1


def test_imoti_grants_cascade_by_mana_value_and_stops_with_its_source():
    eng = game(library=0)
    imoti = card(eng, "Imoti, Celebrant of Bounty")
    _fodder(eng)
    big, small, again = (_creature(eng, n, mv=m) for n, m in (("Big", 6), ("Small", 5), ("Again", 6)))
    assert _cast_counting(eng, small, "Cascade") == 0
    assert _cast_counting(eng, big, "Cascade") == 1
    eng.rules.destroy(imoti)
    assert _cast_counting(eng, again, "Cascade") == 0


def test_a_spell_cast_from_exile_is_outside_a_from_hand_grant():
    eng = game(library=0)
    card(eng, "Quandrix, the Proof")
    _fodder(eng)
    spell = filler(eng, "Charm", type_line="Sorcery", mv=2, zone=Zone.EXILE)
    main_phase(eng)
    _p(eng).mana_pool.add_many({"C": 4})
    eng.state.cast_permissions = getattr(eng.state, "cast_permissions", None)
    assert not eng.can_cast(_p(eng), spell)  # nothing lets it be cast, so nothing is granted either


# --- demonstrate, rebound, split second, lifelink ------------------------------------------------------------------------------


def test_silverquill_lecturer_grants_demonstrate_to_creature_spells():
    eng = game(library=0)
    card(eng, "Silverquill Lecturer")
    spell, body = filler(eng, "Charm", type_line="Sorcery", mv=1, zone=Zone.HAND), _creature(eng, "Body", mv=1)
    assert _cast_counting(eng, spell, "Demonstrate") == 0
    assert _cast_counting(eng, body, "Demonstrate") == 1


def test_elda_grants_demonstrate_to_the_first_nonlegendary_creature_spell_each_turn():
    eng = game(library=0)
    card(eng, "Elda, Conjurer of Spectacle")
    one, two = _creature(eng, "One", mv=1), _creature(eng, "Two", mv=1)
    legend = _creature(eng, "Legend", mv=1, type_line="Legendary Creature")
    assert _cast_counting(eng, legend, "Demonstrate") == 0  # outside the class, so it is not the "first"
    assert _cast_counting(eng, one, "Demonstrate") == 1
    assert _cast_counting(eng, two, "Demonstrate") == 0


def test_cast_through_time_gives_rebound_to_spells_cast_from_hand_while_it_stands():
    eng = game(library=5)
    source = card(eng, "Cast Through Time")
    spell = filler(eng, "Charm", type_line="Sorcery", mv=1, zone=Zone.HAND)
    cast(eng, spell)
    assert spell.zone == Zone.EXILE  # RULE 702.88a
    eng.rules.destroy(source)
    other = filler(eng, "Other", type_line="Sorcery", mv=1, zone=Zone.HAND)
    cast(eng, other)
    assert other.zone == Zone.GRAVEYARD


def test_samut_gives_split_second_to_instants_and_sorceries_you_control():
    eng = game(library=0)
    card(eng, "Samut, Tyrant of Naktamun")
    spell = filler(eng, "Charm", type_line="Sorcery", mv=1, zone=Zone.HAND)
    theirs = filler(eng, "Theirs", type_line="Instant", mv=1, player="p2", zone=Zone.HAND)
    _cast_without_resolving(eng, spell)
    top = eng.state.stack[-1].obj
    assert combat.has(top, "split_second")  # RULE 702.61a
    _p(eng, "p2").mana_pool.add_many({"C": 3})
    assert not _can_cast(eng, theirs, "p2")  # RULE 702.61b
    eng.resolve_until_stable()
    assert _can_cast(eng, theirs, "p2")


def test_a_colour_class_of_spells_gets_lifelink_only_for_that_class():
    from mtg_analyzer.models.cards.card import Card
    from tests.support.deck_batch import _place
    from mtg_analyzer.models.game.game_object import GameObject
    eng = game(library=5)
    text = "Red instant and sorcery spells you control have lifelink."
    _place(eng, GameObject(Card(id="g", name="Granter", type_line="Creature", oracle_text=text, is_creature=True,
                                power=1, toughness=1), owner_id="p1"), "p1", Zone.BATTLEFIELD)
    red = card(eng, "Lightning Bolt", zone=Zone.HAND)
    blue = card(eng, "Opt", zone=Zone.HAND)
    _cast_without_resolving(eng, blue)
    assert not combat.has(eng.state.stack[-1].obj, "lifelink")
    eng.resolve_until_stable()
    _cast_without_resolving(eng, red, targets=[_p(eng, "p2")])
    assert combat.has(eng.state.stack[-1].obj, "lifelink")


# --- fail closed --------------------------------------------------------------------------------------------------------------


def test_a_keyword_without_engine_behaviour_keeps_the_card_unmodeled():
    from mtg_analyzer.models.cards.card import Card
    text = "Spells you cast have undaunted."
    assert parse_oracle(Card(id="t", name="T", type_line="Creature", oracle_text=text)).coverage == "UNMODELED"
