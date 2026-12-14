"""MEC-183: "can't be sacrificed" scoped per permanent (RULE 701.21a, 101.2): self, equipped, control-but-not-own,
token subtype, and the "during your end step" gate, refused as a cost and skipped by a sacrifice effect."""
import pytest

from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.test_par290_restrictions import _bear, _engine, _named, _put

_STEAL_COST_PLAYER = "p2"


def _card(name, oracle, type_line="Creature — Bear", creature=True, **extra):
    return Card(id=name, name=name, type_line=type_line, oracle_text=oracle, is_creature=creature,
                power=2 if creature else None, toughness=2 if creature else None, **extra)


def _specs(oracle, type_line="Creature — Bear"):
    return parse_oracle(_card("Probe", oracle, type_line)).specs


def _prohibition(oracle, type_line="Creature — Bear"):
    (spec,) = [s for a in _specs(oracle, type_line) for s in a.effects if s.type == "sacrifice_prohibition"]
    return spec.params


def _outlet(eng, controller="p1"):
    """A creature with the printed cost "Sacrifice a creature"; its activation is the cost probe."""
    return _put(eng, _card("Outlet", "Sacrifice a creature: You gain 1 life."), controller)


def _sac_actions(eng, player, outlet):
    return [a for a in eng.legal_actions(player)
            if a["type"] == "activate_ability" and a["instance_id"] == outlet.instance_id]


def _main(eng):
    eng.state.active_player_index = 0
    eng.state.current_step = "main1"
    eng.state.current_phase = "precombat_main"
    eng.recompute_continuous_effects()
    return eng.state.active_player


def _token(eng, subtype, controller="p1"):
    card = Card(id=f"tok-{subtype}", name=subtype, type_line=f"Token Creature — {subtype}", is_creature=True,
                power=1, toughness=1)
    obj = GameObject(card, owner_id=controller, zone=Zone.BATTLEFIELD, is_token=True)
    obj.controller_id = controller
    obj.summoning_sick = False
    eng.state.add_to_battlefield(obj)
    eng.recompute_continuous_effects()
    return obj


def _edict(eng, victim_player, what="creature"):
    eng.rules.sacrifice(eng.state.player_by_id(victim_player), what, 1)
    eng.resolve_until_stable()


# --- parser rows ----------------------------------------------------------------------------------------------------

def test_zurgo_is_modeled_and_gated_to_your_end_step():
    card = _named("Zurgo, Thunder's Decree")
    assert parse_oracle(card).modeled
    params = _prohibition(card.oracle_text, card.type_line)
    assert params["affects"]["filter"] == {"subtype": "warrior", "token": True}
    assert params["active_if"]["conditions"] == [{"kind": "your_turn"}, {"kind": "during_step", "step": "end"}]


@pytest.mark.parametrize("oracle,affects", [
    ("~ can't be sacrificed.", "self"),
    ("Equipped creature gets +2/+2 and can't be sacrificed.", "attached_permanent"),
    ("~ attacks each combat if able, can't be sacrificed, and can't attack its owner.", "self"),
])
def test_scoped_rows(oracle, affects):
    assert _prohibition(oracle)["affects"] == affects


def test_control_but_not_own_scope():
    affects = _prohibition("Creatures you control but don't own can't be sacrificed.")["affects"]
    assert affects["of"] == "you" and affects["filter"] == {"card_type": "creature", "controlled_not_owned": True}


def test_unreadable_companion_fails_closed():
    # An unclaimed companion predicate leaves the whole clause (and so the card) unmodeled rather than dropping it.
    assert not parse_oracle(_card("Probe", "~ levitates wildly and can't be sacrificed.")).modeled


# --- engine: cost and effect ----------------------------------------------------------------------------------------

def test_self_protected_creature_cannot_pay_a_sacrifice_cost():
    eng = _engine()
    outlet = _outlet(eng)
    rope = _put(eng, _card("Rope", "~ can't be sacrificed."))
    player = _main(eng)
    assert rope.cant_be_sacrificed_this_turn and not outlet.cant_be_sacrificed_this_turn
    assert _sac_actions(eng, player, outlet)  # the unprotected outlet itself can still be the payment

    eng2 = _engine()
    only = _put(eng2, _card("Outlet2", "Sacrifice a creature: You gain 1 life.\n~ can't be sacrificed."))
    player2 = _main(eng2)
    assert only.cant_be_sacrificed_this_turn
    assert not _sac_actions(eng2, player2, only)  # its only possible payment is protected: cost unpayable


def test_edict_skips_the_protected_creature():
    eng = _engine()
    protected = _put(eng, _card("Rope", "~ can't be sacrificed."))
    plain = _put(eng, _bear("Plain"))
    _edict(eng, "p1")
    assert protected.zone == Zone.BATTLEFIELD and plain.zone != Zone.BATTLEFIELD
    _edict(eng, "p1")  # only the protected one is left: nothing to sacrifice
    assert protected.zone == Zone.BATTLEFIELD


def test_equipped_creature_is_protected_only_while_equipped():
    eng = _engine()
    gear = _put(eng, _card("Gear", "Equipped creature can't be sacrificed.", "Artifact — Equipment", creature=False))
    bear = _put(eng, _bear("Host"))
    other = _put(eng, _bear("Other"))
    assert not bear.cant_be_sacrificed_this_turn
    assert eng.rules.attach_to_target(gear, bear)
    eng.recompute_continuous_effects()
    assert bear.cant_be_sacrificed_this_turn and not other.cant_be_sacrificed_this_turn
    eng.rules.attach_to_target(gear, other)
    eng.recompute_continuous_effects()
    assert other.cant_be_sacrificed_this_turn and not bear.cant_be_sacrificed_this_turn


def test_control_but_not_own_scope_boundary():
    eng = _engine()
    _put(eng, _card("Warden", "Creatures you control but don't own can't be sacrificed."))
    mine = _put(eng, _bear("Mine"))
    stolen = _put(eng, _bear("Stolen"))
    stolen.owner_id = "p2"
    foreign_controlled_by_foe = _put(eng, _bear("Theirs"), "p2")
    foreign_controlled_by_foe.owner_id = "p2"
    eng.recompute_continuous_effects()
    assert stolen.cant_be_sacrificed_this_turn
    assert not mine.cant_be_sacrificed_this_turn
    assert not foreign_controlled_by_foe.cant_be_sacrificed_this_turn  # "you control": the foe's own creatures stay free
    # The stolen creature is skipped by an edict while the owned one goes.
    _edict(eng, "p1")
    assert stolen.zone == Zone.BATTLEFIELD


def test_zurgo_protects_your_warrior_tokens_only_during_your_end_step():
    eng = _engine()
    _put(eng, _named("Zurgo, Thunder's Decree"))
    warrior = _token(eng, "Warrior")
    goblin = _token(eng, "Goblin")
    foe_warrior = _token(eng, "Warrior", "p2")
    outlet = _outlet(eng)
    for step, protected in (("main1", False), ("end", True)):
        eng.state.active_player_index = 0
        eng.state.current_step = step
        eng.recompute_continuous_effects()
        assert warrior.cant_be_sacrificed_this_turn is protected, step
        assert not goblin.cant_be_sacrificed_this_turn and not foe_warrior.cant_be_sacrificed_this_turn
    # During the opponent's end step the bar is off even for the controller's tokens.
    eng.state.active_player_index = 1
    eng.recompute_continuous_effects()
    assert not warrior.cant_be_sacrificed_this_turn
    # End step of your turn: the Warrior is refused as an edict victim while the Goblin goes.
    eng.state.active_player_index = 0
    eng.recompute_continuous_effects()
    outlet.tapped = False
    _edict(eng, "p1", "token")
    assert warrior.zone == Zone.BATTLEFIELD
