"""PAR-342 hand-authored batch B: one-off cards whose wording no other open card shares, each executed on the real engine
with its real cached card.

RULE 611.2b (durations), 613 (layers), 306.5b (loyalty), 702.139a (companion), 100.2a (deck construction).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, attack, card, cast, filler, game, main_phase, pick_label, stack_library, step


def _recompute(eng):
    eng.recompute_continuous_effects()


def _make_active(eng, player_id):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


def _next_turn_begins(eng):
    eng.begin_turn()


# -- Nazgûl -------------------------------------------------------------------------------------------------------------

def test_nazgul_ring_temptation_puts_a_counter_on_each_wraith_you_control_and_the_deck_line_is_inert():
    eng = game()
    other = filler(eng, "Barrow Wraith", "Creature — Wraith", power=1, toughness=1)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    nazgul = card(eng, "Nazgûl", zone=Zone.HAND)
    cast(eng, nazgul)
    answer(eng)  # choose a Ring-bearer
    assert nazgul.zone == Zone.BATTLEFIELD
    assert nazgul.counters.get("+1/+1") == 1  # the Nazgûl is a Wraith: the Ring tempted you as it entered
    assert other.counters.get("+1/+1") == 1 and not bear.counters.get("+1/+1")
    assert "deathtouch" in combat._obj_keywords(nazgul)


# -- Kaito, Bane of Nightmares ------------------------------------------------------------------------------------------

def test_kaito_is_a_3_4_hexproof_ninja_creature_only_on_your_turn_while_it_has_loyalty():
    eng = game()
    kaito = card(eng, "Kaito, Bane of Nightmares")
    kaito.counters["loyalty"] = 4
    _make_active(eng, "p1")
    _recompute(eng)
    assert kaito.is_creature and kaito.has_subtype("Ninja") and (kaito.power, kaito.toughness) == (3, 4)
    assert "hexproof" in combat._obj_keywords(kaito) and "planeswalker" in {t.lower() for t in kaito.type_words}
    _make_active(eng, "p2")  # not your turn
    _recompute(eng)
    assert not kaito.is_creature and "hexproof" not in combat._obj_keywords(kaito)
    _make_active(eng, "p1")
    kaito.counters["loyalty"] = 0  # no loyalty counters: no longer a creature (and it would die as a planeswalker)
    _recompute(eng)
    assert not kaito.is_creature


# -- Kaheera, the Orphanguard -------------------------------------------------------------------------------------------

def test_kaheera_lord_pumps_only_other_listed_creature_types_you_control_and_the_companion_line_is_inert():
    eng = game()
    kaheera = card(eng, "Kaheera, the Orphanguard", without=True)
    cat = filler(eng, "Cat", "Creature — Cat", power=1, toughness=1)
    dino = filler(eng, "Dino", "Creature — Dinosaur", power=2, toughness=2)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Their Cat", "Creature — Cat", player="p2", power=1, toughness=1)
    _recompute(eng)
    assert (cat.power, cat.toughness) == (2, 2) and (dino.power, dino.toughness) == (3, 3)
    assert "vigilance" in combat._obj_keywords(cat) and "vigilance" in combat._obj_keywords(dino)
    assert (bear.power, bear.toughness) == (2, 2) and "vigilance" not in combat._obj_keywords(bear)
    assert (theirs.power, theirs.toughness) == (1, 1)
    assert (kaheera.power, kaheera.toughness) == (3, 2)  # "each other": Kaheera is a Cat Beast and gets nothing


# -- Dune Chanter -------------------------------------------------------------------------------------------------------

def test_dune_chanter_makes_your_lands_and_your_off_battlefield_land_cards_deserts_but_not_creature_cards_or_opponents():
    eng = game()
    chanter = card(eng, "Dune Chanter")
    land = filler(eng, "Wasteland", "Land")
    theirs = filler(eng, "Their Land", "Land", player="p2")
    in_hand = filler(eng, "Hand Land", "Land", zone=Zone.HAND)
    in_graveyard = filler(eng, "Yard Land", "Land", zone=Zone.GRAVEYARD)
    creature_card = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2, zone=Zone.HAND)
    opp_hand = filler(eng, "Their Hand Land", "Land", player="p2", zone=Zone.HAND)
    _recompute(eng)
    assert land.has_subtype("Desert") and in_hand.has_subtype("Desert") and in_graveyard.has_subtype("Desert")
    assert not theirs.has_subtype("Desert") and not opp_hand.has_subtype("Desert")  # "you control" / "you own"
    assert not creature_card.has_subtype("Desert") and not chanter.has_subtype("Desert")
    # RULE 613.6: the grant disappears the moment the Chanter leaves the battlefield.
    chanter.zone = Zone.GRAVEYARD
    eng.state.battlefield[:] = [o for o in eng.state.battlefield if o is not chanter]
    _recompute(eng)
    assert not land.has_subtype("Desert") and not in_hand.has_subtype("Desert")


def test_dune_chanter_mills_two_and_gains_life_per_land_milled():
    eng = game(library=0)
    chanter = card(eng, "Dune Chanter")
    p1 = eng.state.player_by_id("p1")
    stack_library(eng, "p1",
                  filler(eng, "Top Spell", "Creature — Bear", power=1, toughness=1, zone=Zone.LIBRARY),
                  filler(eng, "Top Land", "Land", zone=Zone.LIBRARY))
    life = p1.life
    activate(eng, chanter)
    assert len(p1.graveyard) == 2 and p1.life == life + 1


# -- Exponential Growth -------------------------------------------------------------------------------------------------

def _cast_exponential_growth(eng, target, x):
    growth = card(eng, "Exponential Growth", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, growth, targets=[target], x=x)
    eng.resolve_until_stable()
    answer(eng)


def test_exponential_growth_doubles_the_power_sequentially_x_times_recomputing_between_passes():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    _cast_exponential_growth(eng, bear, 3)
    _recompute(eng)
    assert (bear.power, bear.toughness) == (16, 2)  # 2 -> 4 -> 8 -> 16, the official ruling's own example


def test_exponential_growth_with_x_zero_does_nothing_and_a_negative_power_goes_further_negative():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    _cast_exponential_growth(eng, bear, 0)
    _recompute(eng)
    assert bear.power == 2
    eng2 = game()
    weak = filler(eng2, "Weak", "Creature — Bear", power=-2, toughness=5)
    _cast_exponential_growth(eng2, weak, 1)
    _recompute(eng2)
    assert weak.power == -4  # RULE 701.10: a power below 0 gets -X/-0, X = how much below 0


# -- Marina Vendrell's Grimoire -----------------------------------------------------------------------------------------

def _hand_cards(eng, n, player="p1"):
    return [filler(eng, f"Card {i}", "Creature", player=player, zone=Zone.HAND) for i in range(n)]


def test_grimoire_has_no_maximum_hand_size_and_ignores_zero_life_but_not_other_losses():
    control = game()
    control.state.player_by_id("p1").life = 0
    control.rules.check_state_based_actions()
    assert control.state.player_by_id("p1").has_lost  # control: without the Grimoire, 0 life loses
    eng = game()
    card(eng, "Marina Vendrell's Grimoire")
    p1 = eng.state.player_by_id("p1")
    assert continuous.has_no_maximum_hand_size(eng.state, p1)
    p1.life = 0
    eng.rules.check_state_based_actions()
    assert not p1.has_lost  # RULE 704.5a is the only loss the static covers
    eng.rules._player_loses(p1, "effect")  # any other way of losing the game still applies (RULE 104.3b "for having 0 or less life")
    eng.resolve_until_stable()
    assert p1.has_lost


def test_grimoire_draws_that_many_cards_when_you_gain_life():
    eng = game(library=10)
    card(eng, "Marina Vendrell's Grimoire")
    p1 = eng.state.player_by_id("p1")
    before = len(p1.hand)
    eng.rules.gain_life(p1, 3)
    eng.resolve_until_stable()
    assert len(p1.hand) == before + 3


def test_grimoire_discards_that_many_cards_when_you_lose_life_and_you_survive_with_cards_left():
    eng = game()
    card(eng, "Marina Vendrell's Grimoire")
    p1 = eng.state.player_by_id("p1")
    _hand_cards(eng, 3)
    eng.rules.lose_life(p1, 2)
    eng.resolve_until_stable()
    answer(eng)
    assert len(p1.hand) == 1 and not p1.has_lost
    assert p1.life == 18


def test_grimoire_loses_you_the_game_when_the_discard_empties_your_hand():
    eng = game()
    card(eng, "Marina Vendrell's Grimoire")
    p1 = eng.state.player_by_id("p1")
    _hand_cards(eng, 2)
    eng.rules.lose_life(p1, 5)  # discard that many: your whole hand goes
    eng.resolve_until_stable()
    answer(eng)
    eng.resolve_until_stable()
    assert not p1.hand and p1.has_lost


def test_grimoire_losing_life_with_an_already_empty_hand_loses_the_game():
    eng = game()
    card(eng, "Marina Vendrell's Grimoire")
    p1 = eng.state.player_by_id("p1")
    eng.rules.lose_life(p1, 1)
    eng.resolve_until_stable()
    assert p1.has_lost  # "Then if you have no cards in hand": checked after the (impossible) discard


# -- TARDIS ---------------------------------------------------------------------------------------------------------------

def _crewed_tardis(eng):
    tardis = card(eng, "TARDIS")
    crew = filler(eng, "Crew Member", "Creature — Human", power=2, toughness=2)
    activate(eng, tardis, 0)  # Crew 2: the Vehicle becomes an artifact creature until end of turn (RULE 702.122)
    answer(eng)
    _recompute(eng)
    assert crew.tapped and tardis.is_creature
    return tardis


def test_tardis_grants_the_next_spell_cascade_only_if_you_control_a_time_lord():
    for time_lord in (True, False):
        eng = game()
        tardis = _crewed_tardis(eng)
        if time_lord:
            filler(eng, "The Doctor", "Legendary Creature — Time Lord Doctor", power=2, toughness=2)
        _make_active(eng, "p1")
        eng.state.next_spell_cascade_grants.clear()
        attack(eng, [tardis])
        answer(eng, pick=lambda c: "decline" if any(o["id"] == "decline" for o in c.get("options") or []) else None)
        grants = [g for g in eng.state.next_spell_cascade_grants if g["player_id"] == "p1"]
        assert bool(grants) is time_lord  # RULE 603.4: no Time Lord, no trigger


def test_tardis_cascade_applies_to_the_next_spell_you_cast_and_is_used_up_by_it():
    eng = game()
    tardis = _crewed_tardis(eng)
    filler(eng, "The Doctor", "Legendary Creature — Time Lord Doctor", power=2, toughness=2)
    _make_active(eng, "p1")
    attack(eng, [tardis])
    answer(eng, pick=pick_label("Nein", "No", "decline"))  # decline the (Planechase-only) planeswalk
    assert eng.state.next_spell_cascade_grants
    prize = filler(eng, "Cascade Prize", "Creature — Bear", mv=1, power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", prize)
    spell = filler(eng, "Big Spell", "Creature — Giant", mv=3, power=3, toughness=3, zone=Zone.HAND)
    cast(eng, spell)
    choice = eng.state.pending_choice
    assert choice["kind"] == "play_during_resolution" and choice["instance_ids"] == [prize.instance_id]
    eng.play_resolution_card(eng.state.player_by_id("p1"), prize)  # cast the exiled card without paying
    eng.resolve_until_stable()
    assert prize.zone == Zone.BATTLEFIELD and spell.zone == Zone.BATTLEFIELD
    assert not eng.state.next_spell_cascade_grants


# -- Ray of Frost -------------------------------------------------------------------------------------------------------

def _enchant(eng, aura, host):
    aura.attached_to = host.instance_id
    if hasattr(host, "attachments") and aura.instance_id not in host.attachments:
        host.attachments.append(aura.instance_id)
    _recompute(eng)


def test_ray_of_frost_strips_abilities_only_while_the_enchanted_creature_is_red_in_the_same_recompute_as_a_recolor():
    eng = game()
    elves = card(eng, "Llanowar Elves")
    ray = card(eng, "Ray of Frost")
    _enchant(eng, ray, elves)
    assert not elves.loses_all_abilities and "G" in elves.colors  # green: the static is off
    sky = card(eng, "Shifting Sky")
    sky.chosen_color = "R"
    _recompute(eng)  # ONE recompute: the layer-5 recolor and the layer-6 gate that reads it (RULE 613.8)
    assert set(elves.colors) == {"R"} and elves.loses_all_abilities
    sky.chosen_color = "U"
    _recompute(eng)
    assert not elves.loses_all_abilities  # no longer red: abilities are back
    sky.chosen_color = "R"
    _recompute(eng)
    eng.state.battlefield[:] = [o for o in eng.state.battlefield if o is not ray]
    ray.attached_to = None
    _recompute(eng)
    assert not elves.loses_all_abilities


def test_ray_of_frost_taps_a_red_enchanted_creature_as_it_enters_and_keeps_it_tapped():
    eng = game()
    goblin = card(eng, "Goblin Guide")
    ray = card(eng, "Ray of Frost", zone=Zone.HAND)
    cast(eng, ray, targets=[goblin])
    answer(eng)
    assert ray.zone == Zone.BATTLEFIELD and ray.attached_to == goblin.instance_id
    assert goblin.tapped and goblin.loses_all_abilities
    other = card(eng, "Llanowar Elves")
    ray2 = card(eng, "Ray of Frost", zone=Zone.HAND)
    cast(eng, ray2, targets=[other])
    answer(eng)
    assert not other.tapped and not other.loses_all_abilities  # green: neither the tap nor the loss applies
