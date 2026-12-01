"""PAR-299: "[Your opponents and] creatures | permanents your opponents control with hexproof can be the targets of
spells and abilities you control as though they didn't have hexproof." (Glaring Spotlight, Kaya, Bane of the Dead,
Detection Tower) -- RULE 702.11b hexproof, RULE 609.4 "as though".

Official rulings checked (understand-card ``rulings``): Detection Tower (hexproof is not lost, only ignored for the
controller's own targeting; "hexproof from <quality>" is ignored too; the affected set is re-read all turn, so
creatures arriving later are covered), Glaring Spotlight (hexproof is not lost; the sacrifice ability is separate),
Kaya, Bane of the Dead (if Kaya leaves while a spell or ability that targeted a hexproof opponent / permanent is on the
stack, the target becomes illegal)."""

from __future__ import annotations

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.game.targeting import TargetSpec, legal_targets
from mtg_analyzer.parser.oracle.gate import MODELED, parse_oracle
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import CardDatabase, DB_PATH, card, filler, game, main_phase


def _targets(engine, controller="p1", kind="creature"):
    """Legal targets for a spell controlled by ``controller`` (a source is needed for hexproof to be judged)."""
    source = filler(engine, "Probe", "Instant", player=controller, zone=Zone.HAND)
    return {t.get("instance_id") for t in legal_targets(engine.state, controller, TargetSpec(kind=kind), source)}


def _hexproof_creature(engine, owner="p2"):
    return card(engine, "Gladecover Scout", player=owner)


@pytest.mark.parametrize("name", ["Detection Tower", "Glaring Spotlight", "Kaya, Bane of the Dead"])
def test_the_cards_are_modeled(name):
    assert parse_oracle(CardDatabase(DB_PATH).get_card(name)).coverage == MODELED


def test_without_a_permission_hexproof_stops_the_opponents_targeting():
    engine = game()
    scout = _hexproof_creature(engine)
    assert scout.instance_id not in _targets(engine)
    assert scout.instance_id in _targets(engine, "p2")        # its own controller can


def test_glaring_spotlight_exposes_only_the_controllers_targeting_and_only_creatures():
    engine = game()
    scout = _hexproof_creature(engine)
    card(engine, "Glaring Spotlight", player="p1")
    assert scout.instance_id in _targets(engine, "p1")
    assert combat.has_hexproof(scout)                         # hexproof is not lost (ruling)
    # the other player's spells and abilities still can't target a hexproof creature of p1's opponent-side
    mine = card(engine, "Gladecover Scout", player="p1")
    assert mine.instance_id not in _targets(engine, "p2")


def test_glaring_spotlight_does_not_cover_players_or_noncreature_permanents():
    engine = game()
    card(engine, "Glaring Spotlight", player="p1")
    from mtg_analyzer.game import continuous
    state = engine.state
    opponent = state.player_by_id("p2")
    assert not continuous.hexproof_ignored_for(state, "p1", opponent)
    artifact = filler(engine, "Hex Rock", "Artifact", player="p2")
    assert not continuous.hexproof_ignored_for(state, "p1", artifact)


def test_kaya_covers_hexproof_opponents_and_any_permanent_and_ends_when_she_leaves():
    engine = game()
    from mtg_analyzer.game import continuous
    kaya = card(engine, "Kaya, Bane of the Dead", player="p1")
    state = engine.state
    opponent = state.player_by_id("p2")
    artifact = filler(engine, "Hex Rock", "Artifact", player="p2")
    assert continuous.hexproof_ignored_for(state, "p1", opponent)
    assert continuous.hexproof_ignored_for(state, "p1", artifact)
    assert not continuous.hexproof_ignored_for(state, "p2", state.player_by_id("p1"))   # only Kaya's controller
    assert not continuous.hexproof_ignored_for(state, "p1", state.player_by_id("p1"))   # never your own side
    engine.rules.destroy(kaya)
    engine.resolve_until_stable()
    assert not continuous.hexproof_ignored_for(state, "p1", opponent)


def test_player_hexproof_is_ignored_for_the_permission_holder_only():
    engine = game()
    from mtg_analyzer.game import continuous
    card(engine, "Kaya, Bane of the Dead", player="p1")
    card(engine, "Shalai, Voice of Plenty", player="p2")      # "You ... have hexproof"
    engine.recompute_continuous_effects()
    assert continuous.player_has_hexproof(engine.state, "p2")
    spec = TargetSpec(kind="player")
    probe1 = filler(engine, "Probe1", "Instant", player="p1", zone=Zone.HAND)
    probe2 = filler(engine, "Probe2", "Instant", player="p2", zone=Zone.HAND)
    assert any(t.get("player_id") == "p2" for t in legal_targets(engine.state, "p1", spec, probe1))
    card(engine, "Shalai, Voice of Plenty", player="p1")
    engine.recompute_continuous_effects()
    assert not any(t.get("player_id") == "p1" for t in legal_targets(engine.state, "p2", spec, probe2))


def test_detection_tower_is_turn_scoped_and_covers_late_arrivals():
    engine = game()
    tower = card(engine, "Detection Tower", player="p1")
    p1 = engine.state.player_by_id("p1")
    main_phase(engine)
    assert _hexproof_creature(engine).instance_id not in _targets(engine)
    p1.mana_pool.add_many({"C": 2})
    engine.activate_ability(p1, tower, 0)
    engine.resolve_until_stable()
    early = _hexproof_creature(engine)                        # arrives after the ability resolved
    assert early.instance_id in _targets(engine)
    assert early.instance_id in _targets(engine, "p2")        # p2's own creature, as ever
    engine._step_cleanup()
    assert early.instance_id not in _targets(engine)          # until end of turn


def _bolt_the_scout(permission):
    engine = game()
    scout = _hexproof_creature(engine)
    p1 = engine.state.player_by_id("p1")
    main_phase(engine)
    if permission:
        card(engine, "Glaring Spotlight", player="p1")
    bolt = card(engine, "Lightning Bolt", zone=Zone.HAND)
    p1.mana_pool.add_many({"R": 2})
    engine.cast_spell(p1, bolt, targets=[scout])
    engine.resolve_until_stable()
    return scout


def test_a_real_spell_resolves_against_the_hexproof_creature_only_with_the_permission():
    # RULE 608.2b: without the permission the target is illegal on resolution and the spell does nothing.
    assert _bolt_the_scout(permission=False).zone == Zone.BATTLEFIELD
    assert _bolt_the_scout(permission=True).zone == Zone.GRAVEYARD    # 3 damage kills the 2/1
