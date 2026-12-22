"""MEC-196: turning a permanent on the battlefield face down in place (RULE 708.2a-b) -- Skittish Valesk, Backslide,
Cyber Conversion, Ixidron, Master of the Veil, Mischievous Quanar, Wall of Deceit. Each card is played in a real engine."""
import pytest

from mtg_analyzer.game import face_down
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from tests.test_par290_restrictions import _bear, _engine, _put, _real


def _hand(eng, name, owner="p1"):
    from tests.test_par290_restrictions import _named

    obj = GameObject(_named(name), owner_id=owner, zone=Zone.HAND)
    bind_from_catalogue(obj)
    eng.state.player_by_id(owner).add_to_zone(obj, Zone.HAND)
    return obj


def _pay(eng, **pips):
    for color, amount in pips.items():
        eng.state.player_by_id("p1").mana_pool.add(color.upper(), amount)


def _setup():
    eng = _engine()
    eng.state.current_step = "main1"
    eng.state.current_phase = "main1"
    return eng


def _cast(eng, obj, targets=None):
    eng.cast_spell(eng.state.player_by_id("p1"), obj, targets=targets)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()


def _is_blank_2_2(obj):
    return (obj.face_down, obj.name, obj.power, obj.toughness) == (True, face_down.FACE_DOWN_NAME, 2, 2)


def test_the_primitive_is_a_no_op_on_an_already_face_down_permanent():
    """RULE 708.2b."""
    eng = _setup()
    obj = _real(eng, "Wall of Deceit")
    assert eng.rules.turn_permanent_face_down(obj) is True
    snapshot = obj._face_up_snapshot
    assert eng.rules.turn_permanent_face_down(obj, "manifest", ("Artifact",), ("Cyberman",)) is False
    assert obj.face_down_kind == "morph" and obj._face_up_snapshot is snapshot
    assert "Artifact" not in obj.card.type_line


def test_a_double_faced_permanent_cannot_be_turned_face_down():
    eng = _setup()
    dfc = _real(eng, "Delver of Secrets // Insectile Aberration")
    assert eng.rules.turn_permanent_face_down(dfc) is False
    assert dfc.face_down is False


def test_wall_of_deceit_turns_itself_face_down_for_three_and_back_up_for_its_morph_cost():
    eng = _setup()
    wall = _real(eng, "Wall of Deceit")
    player = eng.state.player_by_id("p1")
    _pay(eng, c=3)
    eng.activate_ability(player, wall, 0)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert _is_blank_2_2(wall)
    assert wall.activated_abilities == [] and wall.triggered_abilities == []
    # RULE 702.37e: its morph cost {U} turns it face up again.
    _pay(eng, u=1)
    assert [a["cost_label"] for a in eng.turn_face_up_actions(player, wall)] == ["{U}"]
    eng.turn_face_up(player, wall, 0)
    assert (wall.face_down, wall.name) == (False, "Wall of Deceit")


def test_wall_of_deceit_cannot_activate_while_face_down():
    eng = _setup()
    wall = _real(eng, "Wall of Deceit")
    eng.rules.turn_permanent_face_down(wall)
    assert wall.activated_abilities == []


def test_face_down_state_stays_hidden_from_the_opponent_view():
    from mtg_analyzer.services.game_session import GameSession  # noqa: F401  (import guard: the view layer exists)

    eng = _setup()
    wall = _real(eng, "Wall of Deceit")
    eng.rules.turn_permanent_face_down(wall)
    payload = wall.to_dict()
    assert payload["face_down"] is True
    assert payload["name"] == face_down.FACE_DOWN_NAME
    assert "Wall" not in payload["type_line"] and "Defender" not in (payload.get("oracle_text") or "")


def test_backslide_turns_a_creature_with_a_morph_ability_face_down():
    eng = _setup()
    quanar = _real(eng, "Mischievous Quanar", "p2")
    bear = _put(eng, _bear(), "p2")
    spell = _hand(eng, "Backslide")
    _pay(eng, u=2, c=1)
    from mtg_analyzer.game.targeting import legal_targets  # noqa: F401

    _cast(eng, spell, targets=[quanar])
    assert _is_blank_2_2(quanar)
    assert bear.face_down is False


def test_backslide_cannot_target_a_creature_without_morph():
    eng = _setup()
    bear = _put(eng, _bear(), "p2")
    spell = _hand(eng, "Backslide")
    _pay(eng, u=2, c=1)
    with pytest.raises(Exception):
        eng.cast_spell(eng.state.player_by_id("p1"), spell, targets=[bear])


def test_cyber_conversion_makes_a_2_2_cyberman_artifact_creature_until_turned_up():
    eng = _setup()
    quanar = _real(eng, "Mischievous Quanar", "p2")
    quanar.counters["+1/+1"] = 1
    quanar.tapped = True
    spell = _hand(eng, "Cyber Conversion")
    _pay(eng, u=2)
    _cast(eng, spell, targets=[quanar])
    assert quanar.face_down and quanar.name == face_down.FACE_DOWN_NAME
    assert quanar.is_artifact and quanar.is_creature and quanar.has_subtype("Cyberman")
    assert (quanar.power, quanar.toughness) == (3, 3)  # the +1/+1 counter stays, it is the same permanent
    assert quanar.tapped and not quanar.colors
    # Ruling: turning it face up ends the Cyberman effect; it is what is printed.
    eng.rules.turn_face_up(quanar)
    assert quanar.name == "Mischievous Quanar" and not quanar.is_artifact and not quanar.has_subtype("Cyberman")


def test_cyber_conversion_on_a_face_down_creature_changes_nothing():
    """RULE 708.2b: the already-face-down permanent does not become an artifact Cyberman."""
    eng = _setup()
    quanar = _real(eng, "Mischievous Quanar", "p2")
    eng.rules.turn_permanent_face_down(quanar)
    spell = _hand(eng, "Cyber Conversion")
    _pay(eng, u=2)
    _cast(eng, spell, targets=[quanar])
    assert _is_blank_2_2(quanar) and not quanar.is_artifact and not quanar.has_subtype("Cyberman")


def test_ixidron_turns_other_nontoken_creatures_face_down_and_counts_them():
    eng = _setup()
    mine = _put(eng, _bear("Mine"), "p1")
    theirs = _put(eng, _bear("Theirs"), "p2")
    token = _put(eng, _bear("Token"), "p2")
    token.is_token = True
    ixidron = _hand(eng, "Ixidron")
    _pay(eng, u=2, c=3)
    seen = []
    eng.state.subscribe(lambda e: seen.append(e))
    _cast(eng, ixidron)
    assert ixidron.zone == Zone.BATTLEFIELD and not ixidron.face_down
    assert mine.face_down and theirs.face_down and not token.face_down
    assert (ixidron.power, ixidron.toughness) == (2, 2)
    # RULE 708.2a: the creatures are face down before Ixidron is on the battlefield (ruling): no "turned" trigger noise
    # and no turn-face-up event.
    assert not [e for e in seen if e.type == EventType.TURNED_FACE_UP]


def test_ixidron_leaves_an_already_face_down_creature_alone_and_counts_it():
    eng = _setup()
    quanar = _real(eng, "Mischievous Quanar", "p2")
    eng.rules.turn_permanent_face_down(quanar)
    ixidron = _hand(eng, "Ixidron")
    _pay(eng, u=2, c=3)
    _cast(eng, ixidron)
    assert quanar.face_down_kind == "morph"
    assert (ixidron.power, ixidron.toughness) == (1, 1)


def test_ixidron_with_no_other_creatures_is_zero_zero_and_dies():
    eng = _setup()
    ixidron = _hand(eng, "Ixidron")
    _pay(eng, u=2, c=3)
    _cast(eng, ixidron)
    assert ixidron.zone == Zone.GRAVEYARD


def _face_up_master(eng):
    player = eng.state.player_by_id("p1")
    master = _real(eng, "Master of the Veil")
    eng.rules.turn_permanent_face_down(master)
    _pay(eng, u=1, c=2)
    eng.turn_face_up(player, master, 0)
    eng.resolve_until_stable()
    return master


def test_master_of_the_veil_turns_another_morph_creature_face_down_when_turned_face_up():
    eng = _setup()
    victim = _real(eng, "Wall of Deceit", "p2")
    bear = _put(eng, _bear(), "p2")
    master = _face_up_master(eng)
    choice = eng.state.pending_choice
    assert choice["kind"] == "trigger_target"
    # Only creatures with a morph ability are offered; the bear is not.
    assert {o["label"] for o in choice["options"]} == {"Master of the Veil", "Wall of Deceit", "Nichts wählen"}
    eng.resolve_pending_choice(str(victim.instance_id))
    eng.resolve_until_stable()
    assert master.face_down is False
    assert _is_blank_2_2(victim) and bear.face_down is False


def test_master_of_the_veil_can_target_itself():
    eng = _setup()
    master = _face_up_master(eng)
    eng.resolve_pending_choice(str(master.instance_id))
    eng.resolve_until_stable()
    assert _is_blank_2_2(master)


def test_master_of_the_veil_may_decline():
    eng = _setup()
    victim = _real(eng, "Wall of Deceit", "p2")
    _face_up_master(eng)
    eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()
    assert victim.face_down is False


@pytest.mark.parametrize("wins", [True, False])
def test_skittish_valesk_turns_face_down_only_when_it_loses_the_flip(monkeypatch, wins):
    eng = _setup()
    valesk = _real(eng, "Skittish Valesk")
    monkeypatch.setattr(eng.rules, "coin_flip", lambda player=None: wins)
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep", player_id="p1", active_player_id="p1"))
    eng.resolve_until_stable()
    assert valesk.face_down is (not wins)
    if not wins:
        assert _is_blank_2_2(valesk)
        assert valesk.triggered_abilities == []  # a face-down creature has no abilities (RULE 708.2)


def test_skittish_valesk_does_not_flip_on_an_opponents_upkeep(monkeypatch):
    eng = _setup()
    valesk = _real(eng, "Skittish Valesk")
    monkeypatch.setattr(eng.rules, "coin_flip", lambda player=None: False)
    eng.state.active_player_index = 1
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep", player_id="p2", active_player_id="p2"))
    eng.resolve_until_stable()
    assert valesk.face_down is False


def test_mischievous_quanar_copies_a_spell_when_turned_face_up_and_can_turn_itself_face_down_again():
    eng = _setup()
    p1 = eng.state.player_by_id("p1")
    quanar = _real(eng, "Mischievous Quanar")
    eng.rules.turn_permanent_face_down(quanar)
    victim = _put(eng, _bear("Victim", toughness=3), "p1")
    bolt = _hand(eng, "Lightning Bolt", "p2")
    eng.state.player_by_id("p2").mana_pool.add("R", 1)
    eng.cast_spell(eng.state.player_by_id("p2"), bolt, targets=[p1])
    life = p1.life
    _pay(eng, u=2, c=1)
    eng.turn_face_up(p1, quanar, 0)
    eng.resolve_until_stable()
    p2 = eng.state.player_by_id("p2")
    eng.resolve_pending_choice(str(bolt.instance_id))  # the trigger's target: the Bolt on the stack
    eng.resolve_until_stable()
    pending = eng.state.pending_choice
    assert pending["kind"] == "copy_targets"  # "You may choose new targets for that copy"
    eng.resolve_pending_choice(f"target-{next(i for i, o in enumerate(pending['options'][2:]) if o.get('player_id') == 'p2')}")
    eng.resolve_until_stable()
    assert quanar.face_down is False
    assert (p1.life, p2.life) == (life - 3, 20 - 3)  # the original hit its target, the copy was redirected to p2
    # {3}{U}{U}: turn it face down again (RULE 708.2a).
    _pay(eng, u=2, c=3)
    eng.activate_ability(p1, quanar, next(i for i, a in enumerate(quanar.activated_abilities)))
    eng.resolve_until_stable()
    assert _is_blank_2_2(quanar)
