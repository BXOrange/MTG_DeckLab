"""MEC-204 (RULE 702.148): cleave is an alternative cost; cast with it, the bracketed words are removed."""
import pytest

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.support.deck_batch import answer, attack, card, filler, game, main_phase, pick_label

POOL = {"W": 8, "U": 8, "B": 8, "R": 8, "G": 8, "C": 8}


def _setup(name, pool=None):
    eng = game()
    main_phase(eng)
    player, opponent = eng.state.players
    spell = card(eng, name, zone=Zone.HAND)
    assert parse_oracle(spell.card).modeled
    player.mana_pool.add_many(pool or POOL)
    return eng, player, opponent, spell


def _offers(eng, player, spell):
    return {a.get("face", "front"): a for a in eng.legal_actions(player) if a.get("instance_id") == spell.instance_id}


def _cast(eng, player, spell, face, **kw):
    eng.cast_spell(player, spell, **({} if face == "front" else {"face": face}), **kw)
    eng.resolve_until_stable()


def test_both_casts_are_offered_with_their_own_cost():
    eng, player, _, spell = _setup("Fierce Retribution")
    bear = filler(eng, "Bear", power=2, toughness=2, player="p2")
    offers = _offers(eng, player, spell)
    assert offers["front"]["effective_cost"] == "{1}{W}" and offers["cleave"]["effective_cost"] == "{5}{W}"
    # RULE 702.148b: only the cleave cast may target a creature that is not attacking.
    assert offers["front"]["locked"] and not offers["cleave"].get("locked")
    assert [o["instance_id"] for o in offers["cleave"]["targets"][0]["options"]] == [bear.instance_id]


def test_cleave_is_an_alternative_cost_paid_instead_of_the_mana_cost():
    eng, player, _, spell = _setup("Fierce Retribution", {"W": 5})
    bear = filler(eng, "Bear", power=2, toughness=2, player="p2")
    assert not eng.can_cast(player, spell, face="cleave")  # {5}{W} is six mana
    player.mana_pool.add("W", 1)
    _cast(eng, player, spell, "cleave", targets=[bear])
    assert bear.zone == Zone.GRAVEYARD and spell.zone == Zone.GRAVEYARD and player.mana_pool.total() == 0


def test_normal_cast_keeps_the_bracketed_words():
    eng, player, _, spell = _setup("Fierce Retribution")
    bear = filler(eng, "Bear", power=2, toughness=2)
    with pytest.raises(ValueError):
        eng.cast_spell(player, spell, targets=[bear])
    attack(eng, [bear])
    _cast(eng, player, spell, "front", targets=[bear])
    assert bear.zone == Zone.GRAVEYARD and spell.zone == Zone.GRAVEYARD


def _search_options(eng):
    return {o["label"] for o in eng.state.pending_choice["options"]}


@pytest.mark.parametrize("face, finds_nonbasic", (("front", False), ("cleave", True)))
def test_dig_up_searches_for_any_card_only_when_cleaved(face, finds_nonbasic):
    eng, player, _, spell = _setup("Dig Up")
    filler(eng, "Odd Land", type_line="Land", zone=Zone.LIBRARY)
    eng.cast_spell(player, spell, **({} if face == "front" else {"face": face}))
    eng.resolve_until_stable()
    assert ("Odd Land" in _search_options(eng)) is finds_nonbasic and "Forest" in _search_options(eng)
    answer(eng, pick_label("Forest"))
    assert [o.name for o in player.hand] == ["Forest"] and spell.zone == Zone.GRAVEYARD


def test_dread_fugue_takes_any_nonland_card_only_when_cleaved():
    for face, takes_big in (("front", False), ("cleave", True)):
        eng, player, opponent, spell = _setup("Dread Fugue")
        big = filler(eng, "Big", type_line="Creature", mv=5, zone=Zone.HAND, player="p2")
        small = filler(eng, "Small", type_line="Creature", mv=2, zone=Zone.HAND, player="p2")
        eng.cast_spell(player, spell, targets=[opponent], **({} if face == "front" else {"face": face}))
        eng.resolve_until_stable()
        assert ("Big" in _search_options(eng)) is takes_big and "Small" in _search_options(eng)
        answer(eng, pick_label("Big" if takes_big else "Small"))
        assert (big if takes_big else small).zone == Zone.GRAVEYARD


def _targets_of(offers, face):
    return [o["instance_id"] for o in offers[face]["targets"][0]["options"]]


def test_lunar_rejection_cleaved_returns_any_creature_and_still_draws():
    eng, player, opponent, spell = _setup("Lunar Rejection")
    bear = filler(eng, "Bear", type_line="Creature — Bear", power=2, toughness=2, player="p2")
    offers = _offers(eng, player, spell)
    assert offers["front"]["locked"] and _targets_of(offers, "cleave") == [bear.instance_id]
    hand = len(player.hand)
    _cast(eng, player, spell, "cleave", targets=[bear])
    assert bear.zone == Zone.HAND and len(player.hand) == hand - 1 + 1  # the spell left, a card was drawn


def test_lunar_rejection_normal_cast_needs_a_wolf_or_werewolf():
    eng, player, opponent, spell = _setup("Lunar Rejection")
    wolf = filler(eng, "Wolf", type_line="Creature — Wolf", power=2, toughness=2, player="p2")
    filler(eng, "Bear", type_line="Creature — Bear", power=2, toughness=2, player="p2")
    offers = _offers(eng, player, spell)
    assert _targets_of(offers, "front") == [wolf.instance_id]
    _cast(eng, player, spell, "front", targets=[wolf])
    assert wolf.zone == Zone.HAND


@pytest.mark.parametrize("face, hits_nonhuman", (("front", False), ("cleave", True)))
def test_parasitic_grasp_human_restriction_is_the_bracket(face, hits_nonhuman):
    eng, player, opponent, spell = _setup("Parasitic Grasp")
    ogre = filler(eng, "Ogre", type_line="Creature — Ogre", power=1, toughness=4, player="p2")
    offers = _offers(eng, player, spell)
    assert (not offers[face].get("locked")) is hits_nonhuman
    if hits_nonhuman:
        _cast(eng, player, spell, face, targets=[ogre])
        assert ogre.damage_marked == 3 and player.life == 23
    else:
        human = filler(eng, "Human", type_line="Creature — Human", power=1, toughness=4, player="p2")
        _cast(eng, player, spell, face, targets=[human])
        assert human.damage_marked == 3 and player.life == 23


@pytest.mark.parametrize("face, survivors", (("front", {"Big"}), ("cleave", set())))
def test_path_of_peril_destroys_everything_only_when_cleaved(face, survivors):
    eng, player, opponent, spell = _setup("Path of Peril")
    small = filler(eng, "Small", type_line="Creature", mv=2, power=1, toughness=1)
    big = filler(eng, "Big", type_line="Creature", mv=5, power=5, toughness=5, player="p2")
    _cast(eng, player, spell, face)
    assert small.zone == Zone.GRAVEYARD
    assert {o.name for o in (big,) if o.zone == Zone.BATTLEFIELD} == survivors


@pytest.mark.parametrize("face, drawn", (("front", 1), ("cleave", 3)))
def test_winged_portent_counts_all_creatures_only_when_cleaved(face, drawn):
    eng, player, opponent, spell = _setup("Winged Portent")
    filler(eng, "Bird", type_line="Creature — Bird", power=1, toughness=1, keywords=["Flying"])
    filler(eng, "Bear", type_line="Creature — Bear", power=1, toughness=1)
    filler(eng, "Ox", type_line="Creature — Ox", power=1, toughness=1)
    before = len(player.hand)
    _cast(eng, player, spell, face)
    assert len(player.hand) - before + 1 == drawn


@pytest.mark.parametrize("face, any_nonland", (("front", False), ("cleave", True)))
def test_alchemists_retrieval_target_breadth(face, any_nonland):
    eng, player, opponent, spell = _setup("Alchemist's Retrieval")
    foe = filler(eng, "Foe Artifact", type_line="Artifact", player="p2")
    mine = filler(eng, "Mine", type_line="Artifact")
    offers = _offers(eng, player, spell)
    options = set(_targets_of(offers, face))
    assert (foe.instance_id in options) is any_nonland and mine.instance_id in options
    _cast(eng, player, spell, face, targets=[foe if any_nonland else mine])
    assert (foe if any_nonland else mine).zone == Zone.HAND


def test_a_copy_of_a_cleaved_spell_keeps_the_cleaved_text():
    eng, player, opponent, spell = _setup("Path of Peril")
    big = filler(eng, "Big", type_line="Creature", mv=5, power=5, toughness=5, player="p2")
    eng.cast_spell(player, spell, face="cleave")
    copies = eng.rules.copy_spell(spell, player.id)  # RULE 707.10: the copy has the cleaved text
    assert len(copies) == 1 and copies[0].obj.card.oracle_text == "Destroy all creatures."
    eng.resolve_until_stable()
    assert big.zone == Zone.GRAVEYARD


def test_lantern_flare_normal_cast_counts_creatures_and_cleave_pays_x():
    eng, player, opponent, spell = _setup("Lantern Flare")
    target = filler(eng, "Wall", type_line="Creature", power=0, toughness=9, player="p2")
    filler(eng, "A", type_line="Creature", power=1, toughness=1)
    filler(eng, "B", type_line="Creature", power=1, toughness=1)
    offers = _offers(eng, player, spell)
    assert not offers["front"].get("has_x") and offers["cleave"]["has_x"] and offers["cleave"]["max_x"] >= 4
    _cast(eng, player, spell, "front", targets=[target])
    assert target.damage_marked == 2 and player.life == 22  # X = the two creatures you control
    eng2, player2, _, spell2 = _setup("Lantern Flare")
    wall = filler(eng2, "Wall", type_line="Creature", power=0, toughness=9, player="p2")
    _cast(eng2, player2, spell2, "cleave", targets=[wall], x=4)  # RULE 702.148b: X is paid in the cleave cost
    assert wall.damage_marked == 4 and player2.life == 24
