"""PAR-353 batch 6: hand-authored cards, each executed on the real engine with its real cached card.

RULE 611.2c (locked groups), 702.11b (hexproof), 615 (prevention), 601 (casting), 602.2b / 608.2h (cost referents).
"""
from __future__ import annotations

from mtg_analyzer.game import combat
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, card, cast, filler, game, pick_label, put_on_battlefield


# -- Surge of Salvation ---------------------------------------------------------------------------------------------------

def test_surge_of_salvation_hexproofs_you_and_your_permanents_and_stops_black_red_damage_to_your_creatures():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    red = card(eng, "Goblin Piker", player="p2")
    green = card(eng, "Grizzly Bears", player="p2")
    surge = card(eng, "Surge of Salvation", zone=Zone.HAND)
    cast(eng, surge)
    eng.recompute_continuous_effects()
    assert combat.has_hexproof(mine)
    from mtg_analyzer.game import continuous
    assert continuous.player_has_hexproof(eng.state, "p1") and not continuous.player_has_hexproof(eng.state, "p2")
    late = filler(eng, "Late", "Creature — Bear", power=2, toughness=2)
    eng.recompute_continuous_effects()
    assert not combat.has_hexproof(late)  # RULE 611.2c: the group was fixed on resolution
    eng.rules.deal_damage(mine, 3, source=red)
    eng.rules.deal_damage(late, 3, source=red)  # "creatures you control this turn": live, so a late arrival is covered
    eng.rules.deal_damage(mine, 1, source=green)
    assert mine.damage_marked == 1 and late.damage_marked == 0


# -- Witch's Oven ---------------------------------------------------------------------------------------------------------

def _foods(eng):
    return [o for o in eng.state.battlefield if o.name == "Food"]


def test_witch_s_oven_makes_one_food_for_a_small_creature_and_two_for_toughness_four_or_more():
    eng = game()
    oven = card(eng, "Witch's Oven")
    small = filler(eng, "Small", "Creature — Bear", power=1, toughness=3)
    activate(eng, oven, 0)
    answer(eng)
    assert small.zone != Zone.BATTLEFIELD and len(_foods(eng)) == 1
    oven.tapped = False
    big = filler(eng, "Big", "Creature — Bear", power=1, toughness=4)
    activate(eng, oven, 0)
    answer(eng)
    assert big.zone != Zone.BATTLEFIELD and len(_foods(eng)) == 3  # 1 + 2 "instead", not 1 + 1 + 2


# -- Render Silent --------------------------------------------------------------------------------------------------------

def test_render_silent_counters_the_spell_and_bars_its_controller_from_casting_for_the_turn():
    eng = game()
    victim = card(eng, "Shock", player="p2", zone=Zone.HAND)
    p2 = eng.state.player_by_id("p2")
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    p2.mana_pool.add_many(RICH)
    eng.cast_spell(p2, victim)
    silent = card(eng, "Render Silent", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, silent, targets=[victim])
    eng.resolve_until_stable()
    assert victim.zone == Zone.GRAVEYARD
    other = card(eng, "Shock", player="p2", zone=Zone.HAND)
    mine = card(eng, "Shock", zone=Zone.HAND)
    p2.mana_pool.add_many(RICH)
    p1.mana_pool.add_many(RICH)
    assert not eng.can_cast(p2, other) and eng.can_cast(p1, mine)


# -- Lunar Convocation ----------------------------------------------------------------------------------------------------

def _bats(eng):
    return [o for o in eng.state.battlefield if o.name == "Bat"]


def test_lunar_convocation_makes_a_bat_only_when_you_both_gained_and_lost_life():
    from tests.support.deck_batch import step
    eng = game()
    card(eng, "Lunar Convocation")
    eng.rules.gain_life(eng.state.player_by_id("p1"), 2)
    step(eng, "end")
    answer(eng)
    assert _bats(eng) == [] and eng.state.player_by_id("p2").life == 19  # gained only: the drain, no Bat
    eng2 = game()
    card(eng2, "Lunar Convocation")
    me = eng2.state.player_by_id("p1")
    eng2.rules.gain_life(me, 2)
    eng2.rules.lose_life(me, 1)
    step(eng2, "end")
    answer(eng2)
    bats = _bats(eng2)
    assert len(bats) == 1 and (bats[0].power, bats[0].toughness) == (1, 1) and "flying" in combat._obj_keywords(bats[0])


# -- Pippin, Guard of the Citadel -----------------------------------------------------------------------------------------

def test_pippin_gives_another_creature_protection_from_the_chosen_card_type_and_offers_types_not_colours():
    from mtg_analyzer.game import combat as combat_mod
    eng = game()
    pippin = card(eng, "Pippin, Guard of the Citadel")
    ally = filler(eng, "Ally", "Creature — Bear", power=2, toughness=2)
    bolt = card(eng, "Shock", player="p2", zone=Zone.HAND)
    activate(eng, pippin, 0, targets=[ally])
    choice = eng.state.pending_choice
    ids = {o["id"] for o in choice["options"]}
    assert "creatures" in ids and "artifacts" in ids and "W" not in ids  # card types only
    eng.resolve_pending_choice("instants")
    assert combat_mod.is_protected_from(ally, bolt)  # an instant spell is a source of that type
    assert not combat_mod.is_protected_from(pippin, bolt)
    assert "instants" in ally.temp_protections


# -- Roxanne, Starfall Savant ---------------------------------------------------------------------------------------------

def test_roxanne_adds_a_second_mana_of_the_type_an_artifact_token_produced_but_not_for_a_nontoken_artifact():
    eng = game()
    put_on_battlefield(eng, "Roxanne, Starfall Savant")
    answer(eng, limit=4)  # Meteorite's enters trigger asks for its damage target
    eng.resolve_until_stable()
    meteorite = next(o for o in eng.state.battlefield if o.name == "Meteorite")
    assert meteorite.is_token and meteorite.tapped
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.empty()
    meteorite.tapped = False
    eng.tap_for_mana(p1, meteorite)
    answer(eng, pick=pick_label("Rot", "Red", "R"), limit=6)
    eng.resolve_until_stable()
    answer(eng, limit=4)
    assert p1.mana_pool.total() == 2  # one from the token, one more of a type that token produced
    p1.mana_pool.empty()
    ring = card(eng, "Sol Ring")
    eng.tap_for_mana(p1, ring)
    eng.resolve_until_stable()
    assert p1.mana_pool.total() == 2  # Sol Ring is no token: only its own {C}{C}


# -- One Ring to Rule Them All --------------------------------------------------------------------------------------------

def test_one_ring_to_rule_them_all_chapter_one_mills_each_player_by_your_ring_bearers_power():
    eng = game(library=12)
    bearer = filler(eng, "Bearer", "Creature — Bear", power=3, toughness=3)
    ring = card(eng, "One Ring to Rule Them All", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.ring_bearer_id = bearer.instance_id  # the Ring tempts you: this is the only creature, so it is chosen
    before = {pid: len(eng.state.player_by_id(pid).library) for pid in ("p1", "p2")}
    cast(eng, ring)
    answer(eng, limit=6)
    eng.resolve_until_stable()
    after = {pid: len(eng.state.player_by_id(pid).library) for pid in ("p1", "p2")}
    assert before["p1"] - after["p1"] == 3 and before["p2"] - after["p2"] == 3  # each player mills the power: 3


# -- Jin-Gitaxias // The Great Synthesis ----------------------------------------------------------------------------------

def _lore(eng, saga):
    eng.rules.add_counters(saga, 1, "lore")
    eng.resolve_until_stable()


def test_jin_gitaxias_flips_into_the_great_synthesis_which_draws_bounces_non_phyrexians_and_flips_back():
    eng = game(library=20)
    jin = card(eng, "Jin-Gitaxias // The Great Synthesis")
    p1 = eng.state.player_by_id("p1")
    for _ in range(7):
        card(eng, "Forest", zone=Zone.HAND)
    bear = filler(eng, "Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    phyrexian = filler(eng, "Phyrexian", "Creature — Phyrexian Horror", player="p2", power=2, toughness=2)
    p1.mana_pool.add_many(RICH)
    activate(eng, jin, 0)  # {3}{U}, only with seven or more cards in hand: flips and the Saga enters with chapter I
    answer(eng, limit=4)
    assert len(p1.hand) == 14  # drew cards equal to the seven in hand
    saga = next(o for o in eng.state.battlefield if o.name == "The Great Synthesis")
    assert saga.counters.get("lore") == 1
    _lore(eng, saga)  # chapter II: every non-Phyrexian creature returns to its owner's hand
    assert bear.zone == Zone.HAND and phyrexian.zone == Zone.BATTLEFIELD
    _lore(eng, saga)  # chapter III: free casts (declined), then it returns front face up
    answer(eng, pick=lambda c: "decline", limit=4)
    back = next(o for o in eng.state.battlefield if o.name.startswith("Jin-Gitaxias"))
    assert back.controller_id == "p1"


# -- Clive, Ifrit's Dominant // Ifrit, Warden of Inferno -----------------------------------------------------------------

def test_clive_flips_into_ifrit_which_fights_then_adds_rrrr_and_returns_on_the_third_chapter():
    eng = game()
    clive = card(eng, "Clive, Ifrit's Dominant // Ifrit, Warden of Inferno")
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    activate(eng, clive, 0)  # {4}{R}{R}, {T}: exile and return transformed; chapter I fights up to one other creature
    answer(eng, limit=6)
    saga = next(o for o in eng.state.battlefield if o.name == "Ifrit, Warden of Inferno")
    assert victim.zone != Zone.BATTLEFIELD  # Ifrit is a 9/9: the fight killed the 2/2
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.empty()
    _lore(eng, saga)  # chapter II: {R}{R}{R}{R}, two lore counters so it stays
    assert p1.mana_pool.total() == 4 and saga.zone == Zone.BATTLEFIELD
    _lore(eng, saga)  # chapter III: three lore counters, so it returns front face up
    assert p1.mana_pool.total() == 8
    front = next(o for o in eng.state.battlefield if o.name.startswith("Clive"))
    assert front.controller_id == "p1" and not any(o.name == "Ifrit, Warden of Inferno" for o in eng.state.battlefield)


# -- Eowyn, Fearless Knight -----------------------------------------------------------------------------------------------

def test_eowyn_exiles_a_greater_power_creature_and_gives_legendary_creatures_protection_from_its_colors():
    from mtg_analyzer.game import combat as combat_mod
    eng = game()
    eowyn = card(eng, "Éowyn, Fearless Knight", zone=Zone.HAND)  # 3/4
    wurm = card(eng, "Craw Wurm", player="p2")  # green 6/4: greater power
    elves = card(eng, "Llanowar Elves", player="p2")  # 1/1: not a legal target
    ally = filler(eng, "Ally", "Legendary Creature — Bear", power=1, toughness=1)
    plain = filler(eng, "Plain", "Creature — Bear", power=1, toughness=1)
    green_spell = card(eng, "Giant Growth", player="p2", zone=Zone.HAND)
    red_spell = card(eng, "Shock", player="p2", zone=Zone.HAND)
    cast(eng, eowyn, groups=None)
    choice = eng.state.pending_choice
    if choice is not None:
        offered = " ".join(str(o.get("label")) for o in choice.get("options", []))
        assert "Llanowar" not in offered and "Craw" in offered
        answer(eng, pick=pick_label("Craw"))
    eng.recompute_continuous_effects()
    assert wurm.zone == Zone.EXILE and elves.zone == Zone.BATTLEFIELD
    assert combat_mod.is_protected_from(ally, green_spell)  # the exiled creature was green
    assert not combat_mod.is_protected_from(ally, red_spell)
    assert not combat_mod.is_protected_from(plain, green_spell)  # only legendary creatures
    assert combat_mod.is_protected_from(eowyn, green_spell)  # Eowyn herself is a legendary creature you control
