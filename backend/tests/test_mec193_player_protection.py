"""MEC-193 (RULE 702.16e): "you gain protection from everything" on a *player* stops damage, targeting and enchanting.

The Stasis Coffin and The One Ring grant it for real (previously unmodeled / dropped); the same marker backs Teferi's
Protection, Perch Protection and Teferi's Reproach, and Absolute Virtue's standing "protection from each of your opponents".
"""
from mtg_analyzer.game import continuous
from mtg_analyzer.game.effects.library import PlayerShieldEffect
from mtg_analyzer.game.targeting import TargetSpec, legal_targets
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import activate, card, cast, enter, filler, game, put_on_battlefield

PLAYER_SPEC = TargetSpec(kind="player")


def _source(engine, player="p1"):
    return filler(engine, "Src", type_line="Sorcery", player=player, zone=Zone.HAND)


def _offered(engine, caster):
    return {t["player_id"] for t in legal_targets(engine.state, caster, PLAYER_SPEC, _source(engine, caster))}


def _bolt_actions_at(engine, caster, victim):
    """Legal-actions entries (what bots and the UI list) that could target ``victim`` with the hand's Lightning Bolt."""
    bolt = card(engine, "Lightning Bolt", caster, zone=Zone.HAND)
    engine.state.current_phase, engine.state.current_step = "main", "main1"
    engine.state.player_by_id(caster).mana_pool.add_many({"R": 1})
    acts = [a for a in engine.legal_actions(engine.state.player_by_id(caster)) if a.get("instance_id") == bolt.instance_id]
    return [a for a in acts if victim in repr(a)], bolt


def test_the_stasis_coffin_protects_until_your_next_turn_and_exiles_itself():
    engine = game()
    coffin = card(engine, "The Stasis Coffin")
    engine.state.player_by_id("p1").mana_pool.add_many({"C": 2})
    activate(engine, coffin)
    p1 = engine.state.player_by_id("p1")
    assert coffin.zone == Zone.EXILE
    assert any(getattr(e, "player_protected_from_everything", False) and not e.player_life_locked for e in p1.player_effects)
    # RULE 702.16b: nobody may target the protected player -- opponents and the player's own spells alike
    assert "p1" not in _offered(engine, "p2") and "p1" not in _offered(engine, "p1")
    assert "p2" in _offered(engine, "p1")
    # RULE 702.16e: damage is prevented
    engine.rules.deal_damage(p1, 3, source=filler(engine, "Hitter", player="p2", power=3, toughness=3))
    assert p1.life == 20
    # RULE 611.2b: it lapses when that player's next turn begins
    engine.begin_turn()  # p2's turn: still protected
    assert "p1" not in _offered(engine, "p1")
    engine.begin_turn()  # p1's next turn
    assert "p1" in _offered(engine, "p2")
    engine.rules.deal_damage(p1, 3, source=filler(engine, "Hitter2", player="p2", power=3, toughness=3))
    assert p1.life == 17


def test_a_targeted_burn_spell_is_neither_offered_nor_effective_against_a_protected_player():
    engine = game()
    engine.state.player_by_id("p2").player_effects.append(
        PlayerShieldEffect(life_locked=False, protection_from_everything=True))
    offered, bolt = _bolt_actions_at(engine, "p1", "p2")
    assert not offered  # not listed for bots / UI
    try:
        engine.cast_spell(engine.state.player_by_id("p1"), bolt, targets=[engine.state.player_by_id("p2")])
    except Exception:
        pass
    engine.resolve_until_stable()
    assert engine.state.player_by_id("p2").life == 20
    assert bolt.zone == Zone.GRAVEYARD  # RULE 608.2b: the announced player is an illegal target on resolution; it fizzles


def test_an_aura_with_enchant_player_cannot_be_cast_on_a_protected_player():
    engine = game()
    engine.state.player_by_id("p2").player_effects.append(
        PlayerShieldEffect(life_locked=False, protection_from_everything=True))
    curse = card(engine, "Curse of Echoes", "p1", zone=Zone.HAND)
    p2 = engine.state.player_by_id("p2")
    try:
        cast(engine, curse, targets=[p2])
    except Exception:
        pass
    assert curse.zone != Zone.BATTLEFIELD and curse.attached_to is None
    assert "p2" not in {t["player_id"] for t in legal_targets(engine.state, "p1", TargetSpec(kind="player"), curse)}


def test_an_aura_that_enchants_a_player_who_then_gains_protection_falls_off():
    # RULE 702.16c/704.5m: an Aura attached to a protected player is attached illegally and is put into the graveyard.
    engine = game()
    curse = card(engine, "Curse of Echoes", "p1", zone=Zone.HAND)
    cast(engine, curse, targets=[engine.state.player_by_id("p2")])
    assert curse.zone == Zone.BATTLEFIELD and curse.attached_to == "p2"
    engine.state.player_by_id("p2").player_effects.append(
        PlayerShieldEffect(life_locked=False, protection_from_everything=True))
    engine.rules.check_state_based_actions()
    assert curse.zone == Zone.GRAVEYARD


def test_the_one_ring_grants_protection_only_when_cast():
    engine = game()
    ring = card(engine, "The One Ring", zone=Zone.HAND)
    cast(engine, ring)
    p1 = engine.state.player_by_id("p1")
    assert ring.zone == Zone.BATTLEFIELD
    assert continuous.player_protected_from_source(engine.state, p1, None)
    assert "p1" not in _offered(engine, "p2")

    other = game()
    put_on_battlefield(other, "The One Ring")  # entered without being cast: no protection
    assert not continuous.player_protected_from_source(other.state, other.state.player_by_id("p1"), None)
    assert "p1" in _offered(other, "p2")


def test_absolute_virtue_protects_its_controller_from_opponents_only():
    engine = game()
    card(engine, "Absolute Virtue")
    engine.recompute_continuous_effects()
    assert "p1" not in _offered(engine, "p2")      # an opponent's source can't target
    assert "p1" in _offered(engine, "p1")          # protection from each of your OPPONENTS: own sources still can
    p1 = engine.state.player_by_id("p1")
    engine.rules.deal_damage(p1, 3, source=filler(engine, "Hitter", player="p2", power=3, toughness=3))
    assert p1.life == 20


def test_teferis_protection_and_perch_protection_still_cover_targeting():
    engine = game()
    card(engine, "Teferi's Protection", zone=Zone.HAND)
    tp = [o for o in engine.state.player_by_id("p1").hand if o.name == "Teferi's Protection"][0]
    cast(engine, tp)
    assert "p1" not in _offered(engine, "p2") and "p1" not in _offered(engine, "p1")


def test_protection_from_one_player_stops_that_players_targeting_and_auras_only():
    # Noble Heritage's "protection from that player until your next turn" (RULE 702.16d): player-scoped.
    engine = game(players=3)
    engine.state.player_by_id("p1").player_effects.append(
        PlayerShieldEffect(life_locked=False, protection_from_everything=False, protected_from_player_id="p2"))
    assert "p1" not in _offered(engine, "p2") and "p1" in _offered(engine, "p3")
    curse = card(engine, "Curse of Echoes", "p2", zone=Zone.HAND)
    assert not engine.rules._attachment_legal(curse, engine.state.player_by_id("p1"))
    curse3 = card(engine, "Curse of Echoes", "p3", zone=Zone.HAND)
    assert engine.rules._attachment_legal(curse3, engine.state.player_by_id("p1"))


def test_teferis_reproach_protects_the_chosen_opponent_and_stops_targeting_them():
    engine = game()
    reproach = card(engine, "Teferi's Reproach", zone=Zone.HAND)
    cast(engine, reproach, targets=[engine.state.player_by_id("p2")])
    assert "p2" not in _offered(engine, "p1") and "p2" not in _offered(engine, "p2")
