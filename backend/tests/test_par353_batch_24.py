"""PAR-353 batch 24: gated entry counters and borrowed activated abilities, each executed on the real engine with real cards.

RULE 614.1c (enters with counters, judged as it enters), 700.4/700.9 (died, modified), 607.2a (exiled with), 113.7c / 613.1f
(an ability gained by another object applies to that object), 605.1 (mana abilities are activated abilities).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.game import continuous, targeting
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (RICH, activate, answer, attack, card, cast, filler, game, main_phase, pick_label,
                                      put_on_battlefield)

PLUS = "+1/+1"


def _counters(obj):
    return obj.counters.get(PLUS, 0)


def _kill_a_creature(eng, owner="p2"):
    victim = filler(eng, "Victim", "Creature — Bear", player=owner, power=1, toughness=1)
    eng.rules.destroy(victim)
    eng.resolve_until_stable()


def _cast_creature(eng, name):
    obj = card(eng, name, zone=Zone.HAND)
    cast(eng, obj)
    assert obj.zone == Zone.BATTLEFIELD
    return obj


# -- the shared shape: "enters with N counters if <condition>" (the new `condition` of enters_with_counters_count) ----------

DIED_CARDS = [("Cackling Slasher", 1), ("Blacksnag Buzzard", 1), ("Gravetiller Wurm", 4), ("Festerhide Boar", 2),
              ("Somberwald Spider", 2)]


@pytest.mark.parametrize("name,amount", DIED_CARDS)
def test_died_gate_gives_counters_only_after_a_creature_died(name, amount):
    eng = game()
    assert _counters(_cast_creature(eng, name)) == 0
    eng2 = game()
    _kill_a_creature(eng2, "p2")  # any player's creature counts (RULE 700.4), not just yours
    assert _counters(_cast_creature(eng2, name)) == amount


def test_died_gate_counts_your_own_dead_creature_too():
    eng = game()
    _kill_a_creature(eng, "p1")
    assert _counters(_cast_creature(eng, "Cackling Slasher")) == 1


def test_heir_of_the_ancient_fang_needs_a_modified_creature_you_control():
    eng = game()
    filler(eng, "Plain", "Creature — Bear", power=2, toughness=2)
    filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2).add_counters(PLUS, 1)
    assert _counters(_cast_creature(eng, "Heir of the Ancient Fang")) == 0  # an opponent's modified creature is not yours
    eng2 = game()
    filler(eng2, "Modified", "Creature — Bear", power=2, toughness=2).add_counters("shield", 1)  # any counter kind
    assert _counters(_cast_creature(eng2, "Heir of the Ancient Fang")) == 1


def test_frontier_mastodon_ferocious_checks_power_four_you_control_and_never_counts_itself():
    eng = game()
    filler(eng, "Small", "Creature — Bear", power=3, toughness=3)
    filler(eng, "Their Big", "Creature — Bear", player="p2", power=5, toughness=5)
    assert _counters(_cast_creature(eng, "Frontier Mastodon")) == 0
    eng2 = game()
    filler(eng2, "Big", "Creature — Bear", power=4, toughness=4)
    assert _counters(_cast_creature(eng2, "Frontier Mastodon")) == 1


# -- Dark Impostor / Patchwork Crawler / Myr Welder / Territory Forge: borrowed activated abilities of linked exiled cards ---

def _borrowed(obj):
    return [a for a in obj._granted_activated_abilities]


def test_dark_impostor_exiles_grows_and_borrows_the_exiled_creatures_activated_ability():
    eng = game()
    impostor = card(eng, "Dark Impostor")
    sorcerer = card(eng, "Prodigal Sorcerer", player="p2")
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    activate(eng, impostor, 0, targets=[sorcerer])
    eng.recompute_continuous_effects()
    assert sorcerer.zone == Zone.EXILE and _counters(impostor) == 1
    gained = _borrowed(impostor)
    assert len(gained) == 1 and gained[0].source is impostor  # RULE 113.7c: the ability is Dark Impostor's own
    sorcerer_total = eng.state.player_by_id("p2").life
    impostor.summoning_sick = False
    activate(eng, impostor, 1, targets=[eng.state.player_by_id("p2")])  # {T}: 1 damage to any target
    assert eng.state.player_by_id("p2").life == sorcerer_total - 1


def test_dark_impostor_borrows_only_from_creature_cards_it_exiled_itself():
    eng = game()
    mine = card(eng, "Dark Impostor")
    theirs = card(eng, "Dark Impostor", player="p2")  # each one has only the cards exiled with that specific one
    target = card(eng, "Prodigal Sorcerer")
    eng.state.player_by_id("p2").mana_pool.add_many(RICH)
    activate(eng, theirs, 0, targets=[target], player="p2")
    eng.recompute_continuous_effects()
    assert target.zone == Zone.EXILE and len(_borrowed(theirs)) == 1 and not _borrowed(mine)


def test_patchwork_crawler_exiles_from_your_graveyard_and_gains_that_abilities():
    eng = game()
    crawler = card(eng, "Patchwork Crawler")
    dead = card(eng, "Prodigal Sorcerer", zone=Zone.GRAVEYARD)
    theirs = card(eng, "Prodigal Sorcerer", player="p2", zone=Zone.GRAVEYARD)
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    legal = {t["instance_id"] for t in targeting.legal_targets(
        eng.state, "p1", targeting.TargetSpec(kind="graveyard_creature"), source=crawler)}
    assert dead.instance_id in legal and theirs.instance_id not in legal  # "from your graveyard"
    activate(eng, crawler, 0, targets=[dead])
    eng.recompute_continuous_effects()
    assert dead.zone == Zone.EXILE and _counters(crawler) == 1 and len(_borrowed(crawler)) == 1


def test_myr_welder_imprints_an_artifact_card_from_any_graveyard_and_gains_its_ability():
    eng = game()
    welder = card(eng, "Myr Welder")
    welder.summoning_sick = False
    bomb = card(eng, "Aether Spellbomb", player="p2", zone=Zone.GRAVEYARD)
    activate(eng, welder, 0, targets=[bomb])
    eng.recompute_continuous_effects()
    assert bomb.zone == Zone.EXILE
    gained = _borrowed(welder)
    assert len(gained) == 2 and all(a.source is welder for a in gained)  # both of Aether Spellbomb's abilities
    # Leaving exile ends the borrowing (ruling: only cards still exiled with it).
    eng.state.player_by_id("p2").add_to_zone(bomb, Zone.HAND)
    bomb.zone = Zone.HAND
    eng.recompute_continuous_effects()
    assert not _borrowed(welder)


def test_territory_forge_exiles_on_a_cast_entry_only_and_borrows_a_lands_abilities():
    eng = game()
    factory = card(eng, "Mishra's Factory", player="p2")
    spec = targeting.TargetSpec(kind="artifact_or_land")
    creature = filler(eng, "Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    offered = {t["instance_id"] for t in targeting.legal_targets(eng.state, "p1", spec)}
    assert factory.instance_id in offered and creature.instance_id not in offered
    forge = card(eng, "Territory Forge", zone=Zone.HAND)
    cast(eng, forge)
    answer(eng, pick_label("Mishra's Factory"))
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert factory.zone == Zone.EXILE
    assert len(_borrowed(forge)) >= 1 and all(a.source is forge for a in _borrowed(forge))
    assert forge._borrowed_mana_abilities  # the land's mana ability is an activated ability too (RULE 605.1)


def test_territory_forge_that_was_not_cast_exiles_nothing():
    eng = game()
    factory = card(eng, "Mishra's Factory", player="p2")
    forge = put_on_battlefield(eng, "Territory Forge")
    answer(eng)
    assert factory.zone == Zone.BATTLEFIELD and not _borrowed(forge)


# -- Rex, Cyber-Hound ---------------------------------------------------------------------------------------------------

def test_rex_hit_mills_the_damaged_player_and_gives_energy_then_brains_a_creature_card():
    eng = game(library=10)
    rex = card(eng, "Rex, Cyber-Hound")
    rex.summoning_sick = False
    library_before = len(eng.state.player_by_id("p2").library)
    attack(eng, [rex])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    assert len(eng.state.player_by_id("p2").library) == library_before - 2  # they mill two
    assert eng.state.player_by_id("p1").counters.get("energy") == 2
    mine = card(eng, "Prodigal Sorcerer", player="p2", zone=Zone.GRAVEYARD)
    eng.state.current_phase = "main"
    eng.state.current_step = "main1"
    eng.state.stack.clear()
    activate(eng, rex, 0, targets=[mine])
    eng.recompute_continuous_effects()
    assert mine.zone == Zone.EXILE and mine.counters.get("brain") == 1
    assert eng.state.player_by_id("p1").counters.get("energy", 0) == 0
    gained = _borrowed(rex)
    assert len(gained) == 1 and gained[0].source is rex


def test_rex_ignores_exiled_cards_without_a_brain_counter():
    eng = game()
    rex = card(eng, "Rex, Cyber-Hound")
    plain = card(eng, "Prodigal Sorcerer", zone=Zone.EXILE)
    eng.recompute_continuous_effects()
    assert plain.zone == Zone.EXILE and not _borrowed(rex)
    plain.counters["brain"] = 1
    eng.recompute_continuous_effects()
    assert len(_borrowed(rex)) == 1


# -- Sharkey, Tyrant of the Shire ----------------------------------------------------------------------------------------

def test_sharkey_locks_opposing_land_abilities_borrows_the_non_mana_ones_and_spends_any_mana_type():
    eng = game()
    sharkey = card(eng, "Sharkey, Tyrant of the Shire")
    factory = card(eng, "Mishra's Factory", player="p2")
    mine = card(eng, "Mishra's Factory", player="p1")
    eng.recompute_continuous_effects()
    # (1) the opponent's land activated abilities are off unless they are mana abilities; mine are untouched.
    assert continuous.activation_prohibited(eng.state, factory)
    assert not continuous.activation_prohibited(eng.state, factory, is_mana_ability=True)
    assert not continuous.activation_prohibited(eng.state, mine)
    # (2) Sharkey has the animate ability of the opposing land, never its mana ability.
    gained = _borrowed(sharkey)
    assert len(gained) == 2 and all(a.source is sharkey for a in gained)  # the animate and the pump, from the opposing Factory only
    assert not sharkey._borrowed_mana_abilities
    # (3) mana of any type pays for Sharkey's abilities, colorless pips included.
    player = eng.state.player_by_id("p1")
    assert continuous.any_color_for_activation(eng.state, player, sharkey) == "type"
    assert continuous.any_color_for_activation(eng.state, player, mine) is None


# -- What Must Be Done ----------------------------------------------------------------------------------------------------

def test_what_must_be_done_mode_one_destroys_every_artifact_and_creature_but_not_lands():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    rock = filler(eng, "Rock", "Artifact")
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    land = card(eng, "Mishra's Factory", player="p2")  # an animated-or-not land stays unless it is an artifact/creature
    spell = card(eng, "What Must Be Done", zone=Zone.HAND)
    cast(eng, spell, mode=[0])
    eng.resolve_until_stable()
    assert bear.zone == theirs.zone == rock.zone == Zone.GRAVEYARD
    assert land.zone == Zone.BATTLEFIELD


def test_what_must_be_done_mode_two_returns_a_historic_card_and_pumps_only_creatures():
    eng = game()
    legend = card(eng, "Prodigal Sorcerer", zone=Zone.GRAVEYARD)
    legend.card.is_legendary = True  # a legendary creature card is historic (RULE 700.6)
    legend.card.type_line = "Legendary Creature — Human Wizard"
    rock = card(eng, "Aether Spellbomb", zone=Zone.GRAVEYARD)
    plain = card(eng, "Grizzly Bears", zone=Zone.GRAVEYARD)
    spell = card(eng, "What Must Be Done", zone=Zone.HAND)
    cast(eng, spell, mode=[1], targets=[legend])  # Grizzly Bears (not historic) is not a legal target
    eng.resolve_until_stable()
    assert plain.zone == Zone.GRAVEYARD
    assert legend.zone == Zone.BATTLEFIELD and _counters(legend) == 2


def test_what_must_be_done_mode_two_gives_a_noncreature_artifact_no_counters():
    eng = game()
    rock = card(eng, "Aether Spellbomb", zone=Zone.GRAVEYARD)
    spell = card(eng, "What Must Be Done", zone=Zone.HAND)
    cast(eng, spell, mode=[1], targets=[rock])
    eng.resolve_until_stable()
    assert rock.zone == Zone.BATTLEFIELD and _counters(rock) == 0
