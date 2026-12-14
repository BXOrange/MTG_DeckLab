"""MEC-181: per-combat attacker/blocker count caps and the defender bars (RULE 508.1c, 509.1b, 506.2)."""
import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.test_par290_restrictions import _bear, _engine, _named, _put, _real


def _attack_step(eng, seat=0):
    eng.state.active_player_index = seat
    eng.state.current_step = "declare_attackers"
    eng.recompute_continuous_effects()
    return eng.state.active_player


def _offers(eng, player):
    return {a["instance_id"]: a for a in eng.legal_actions(player) if a["type"] == "attack"}


def _defender_ids(action):
    return {d.get("id") or d.get("instance_id") for d in action["legal_defenders"]}


@pytest.mark.parametrize("name", ["Silent Arbiter", "Crawlspace", "Port Razer"])
def test_cards_are_modeled(name):
    assert parse_oracle(_named(name)).modeled


def test_silent_arbiter_caps_attackers_globally_and_blockers():
    eng = _engine()
    _real(eng, "Silent Arbiter", "p2")
    bears = [_put(eng, _bear(f"Bear {n}")) for n in range(2)]
    player = _attack_step(eng)
    assert set(_offers(eng, player)) >= {b.instance_id for b in bears}
    with pytest.raises(ValueError, match="how many creatures can attack"):
        eng.declare_attackers(player, bears)
    assert not any(b.attacking for b in bears)
    eng.declare_attackers(player, [bears[0]])
    # Additive: the cap counts the creature already declared, and the offer for a second one is gone.
    assert bears[1].instance_id not in _offers(eng, player)
    with pytest.raises(ValueError, match="how many creatures can attack"):
        eng.declare_attackers(player, [bears[1]])

    # Blockers: one creature in total, across every defending player.
    eng2 = _engine(3)
    _real(eng2, "Silent Arbiter", "p1")
    attackers = [_put(eng2, _bear(f"Raider {n}"), "p2") for n in range(2)]
    blockers = [_put(eng2, _bear(f"Wall {n}"), "p3") for n in range(2)]
    for a in attackers:
        a.attacking = True
        a.attacked_this_turn = True
        a.combat_defender = {"kind": "player", "id": "p3", "label": "p3"}
    eng2.state.active_player_index = 1
    eng2.state.current_step = "declare_blockers"
    eng2.recompute_continuous_effects()
    defender = eng2.state.player_by_id("p3")
    with pytest.raises(ValueError, match="too many creatures would block"):
        eng2.declare_blockers(defender, [(blockers[0], attackers[0]), (blockers[1], attackers[1])])
    eng2.declare_blockers(defender, [(blockers[0], attackers[0])])
    assert blockers[0].blocking == attackers[0].instance_id
    assert not [a for a in eng2.legal_actions(defender) if a["type"] == "declare_blockers"]


def test_crawlspace_caps_only_attackers_at_its_controller():
    eng = _engine(3)
    _real(eng, "Crawlspace", "p2")
    bears = [_put(eng, _bear(f"Bear {n}")) for n in range(3)]
    player = _attack_step(eng)
    at_p2 = {"kind": "player", "id": "p2", "label": "p2"}
    at_p3 = {"kind": "player", "id": "p3", "label": "p3"}
    with pytest.raises(ValueError, match="how many creatures can attack"):
        eng.declare_attackers(player, [{"attacker": b, "defender": at_p2} for b in bears])
    # Two at the Crawlspace player, a third at someone else: legal.
    eng.declare_attackers(player, [{"attacker": b, "defender": at_p2} for b in bears[:2]])
    offer = _offers(eng, player)[bears[2].instance_id]
    assert _defender_ids(offer) == {"p3"}  # the full cap removes only the capped defender
    eng.declare_attackers(player, [{"attacker": bears[2], "defender": at_p3}])
    assert all(b.attacking for b in bears)


def test_crawlspace_does_not_cap_attacks_on_its_controllers_planeswalker():
    eng = _engine()
    _real(eng, "Crawlspace", "p2")
    walker = _put(eng, Card(id="Walker", name="Walker", type_line="Planeswalker — Test", oracle_text="",
                            loyalty=4), "p2")
    bears = [_put(eng, _bear(f"Bear {n}")) for n in range(3)]
    player = _attack_step(eng)
    spec = {"kind": "planeswalker", "instance_id": walker.instance_id, "label": "Walker"}
    eng.declare_attackers(player, [{"attacker": b, "defender": spec} for b in bears])
    assert all(b.attacking for b in bears)


def test_eternal_wanderer_cap_counts_only_attackers_aimed_at_her():
    eng = _engine(3)
    # The real card stays UNMODELED for its separate +1 / -4, so its cap clause is exercised on a planeswalker that
    # prints exactly that clause (the real clause is asserted claimed below).
    wanderer = _put(eng, Card(id="Cap Walker", name="Cap Walker", type_line="Planeswalker — Test", loyalty=4,
                              oracle_text="No more than one creature can attack ~ each combat."), "p2")
    assert not any("no more than" in line.lower() for line in parse_oracle(_named("The Eternal Wanderer")).unclaimed)
    assert combat.combat_restrictions(wanderer, "max_attackers")[0]["defender_kind"] == "planeswalker"
    bears = [_put(eng, _bear(f"Bear {n}")) for n in range(3)]
    player = _attack_step(eng)
    spec = {"kind": "planeswalker", "instance_id": wanderer.instance_id, "label": "The Eternal Wanderer"}
    at_p2 = {"kind": "player", "id": "p2", "label": "p2"}
    with pytest.raises(ValueError, match="how many creatures can attack"):
        eng.declare_attackers(player, [{"attacker": b, "defender": spec} for b in bears[:2]])
    eng.declare_attackers(player, [{"attacker": bears[0], "defender": spec},
                                   {"attacker": bears[1], "defender": at_p2},
                                   {"attacker": bears[2], "defender": at_p2}])
    assert all(b.attacking for b in bears)


def test_port_razer_cannot_attack_a_player_it_already_attacked_this_turn():
    eng = _engine(3)
    razer = _real(eng, "Port Razer")
    player = _attack_step(eng)
    at_p2 = {"kind": "player", "id": "p2", "label": "p2"}
    eng.declare_attackers(player, [{"attacker": razer, "defender": at_p2}])
    # A second combat the same turn: attacking is cleared, the memory is not.
    razer.attacking = False
    razer.tapped = False
    eng.state.current_step = "declare_attackers"
    offer = _offers(eng, player)[razer.instance_id]
    assert _defender_ids(offer) == {"p3"}
    with pytest.raises(ValueError, match="cannot attack"):
        eng.declare_attackers(player, [{"attacker": razer, "defender": at_p2}])
    eng.declare_attackers(player, [{"attacker": razer, "defender": {"kind": "player", "id": "p3", "label": "p3"}}])
    assert razer.attacking


def test_port_razer_may_still_attack_a_planeswalker_of_an_attacked_player():
    eng = _engine()
    razer = _real(eng, "Port Razer")
    walker = _put(eng, Card(id="Walker", name="Walker", type_line="Planeswalker — Test", oracle_text="",
                            loyalty=4), "p2")
    player = _attack_step(eng)
    eng.declare_attackers(player, [{"attacker": razer, "defender": {"kind": "player", "id": "p2", "label": "p2"}}])
    razer.attacking = False
    razer.tapped = False
    eng.state.current_step = "declare_attackers"
    spec = {"kind": "planeswalker", "instance_id": walker.instance_id, "label": "Walker"}
    eng.declare_attackers(player, [{"attacker": razer, "defender": spec}])
    assert razer.attacking


def test_alexios_style_bar_forbids_attacking_the_owner_only():
    eng = _engine()
    card = Card(id="Owner Bar", name="Owner Bar", type_line="Creature — Human", oracle_text="~ can't attack its owner.",
                is_creature=True, power=3, toughness=3)
    assert parse_oracle(card).modeled
    # Owned by p2 but controlled by p1: its owner is the opponent it would otherwise attack.
    obj = _put(eng, card, "p1")
    obj.owner_id = "p2"
    walker = _put(eng, Card(id="Walker", name="Walker", type_line="Planeswalker — Test", oracle_text="",
                            loyalty=4), "p2")
    player = _attack_step(eng)
    at_p2 = {"kind": "player", "id": "p2", "label": "p2"}
    assert obj.instance_id in _offers(eng, player)
    assert _defender_ids(_offers(eng, player)[obj.instance_id]) == {walker.instance_id}
    with pytest.raises(ValueError, match="cannot attack"):
        eng.declare_attackers(player, [{"attacker": obj, "defender": at_p2}])
    eng.declare_attackers(player, [{"attacker": obj, "defender": {
        "kind": "planeswalker", "instance_id": walker.instance_id, "label": "Walker"}}])
    assert obj.attacking


def test_attached_planeswalker_cant_be_attacked_only_while_attached():
    eng = _engine()
    card = Card(id="Aether Walker", name="Aether Walker", type_line="Legendary Artifact Planeswalker — Equipment",
                oracle_text="As long as ~ is attached to a creature, ~ can't be attacked.",
                loyalty=4)
    assert parse_oracle(card).modeled
    walker = _put(eng, card, "p2")
    host = _put(eng, _bear("Host"), "p2")
    attacker = _put(eng, _bear("Raider"))
    player = _attack_step(eng)
    assert walker.instance_id in _defender_ids(_offers(eng, player)[attacker.instance_id])
    walker.attached_to = host.instance_id
    eng.recompute_continuous_effects()
    assert walker.instance_id not in _defender_ids(_offers(eng, player)[attacker.instance_id])
    with pytest.raises(ValueError, match="cannot attack that defender"):
        eng.declare_attackers(player, [{"attacker": attacker, "defender": {
            "kind": "planeswalker", "instance_id": walker.instance_id, "label": "x"}}])
    walker.attached_to = None
    eng.recompute_continuous_effects()
    assert walker.instance_id in _defender_ids(_offers(eng, player)[attacker.instance_id])


def _view(eng, player):
    return {"state": {"current_step": eng.state.current_step, "stack": [],
                      "players": [{"id": p.id, "life": 20} for p in eng.state.players]},
            "setup": {"complete": True}}


def test_bots_trim_their_swing_to_the_published_headroom():
    from mtg_analyzer.services.bot_policies.base import Bot
    from mtg_analyzer.services.bot_policies.greedy import GreedyBot

    eng = _engine()
    _real(eng, "Silent Arbiter", "p2")
    bears = [_put(eng, _bear(f"Bear {n}")) for n in range(3)]
    player = _attack_step(eng)
    actions = eng.legal_actions(player)
    assert all(a["attack_headroom"] == [1] for a in actions if a["type"] == "attack")
    bot = GreedyBot(player_id=player.id)
    swing = Bot._trim_attack(bot.play(_view(eng, player), actions), actions)
    assert len(swing["instance_ids"]) == 1
    eng.declare_attackers(player, [{"attacker": eng.state.find_object(swing["instance_ids"][0]),
                                    "defender": swing["defender"]}])  # legal: no ValueError
    assert sum(b.attacking for b in bears) == 1


def test_bot_block_is_trimmed_to_the_published_block_headroom():
    from mtg_analyzer.services.bot_policies.base import Bot

    offers = [{"type": "declare_blockers", "block_headroom": 1}]
    trimmed = Bot._trim_blocks([{"blocker": 1, "attacker": 7}, {"blocker": 2, "attacker": 8},
                                {"blocker": 1, "attacker": 9}], offers)
    assert {e["blocker"] for e in trimmed} == {1}


def test_the_aetherspark_is_authored_and_cannot_be_attacked_only_while_attached():
    from mtg_analyzer.game.card_registry import specs_for

    card = _named("The Aetherspark")
    assert {s.ability_kind for s in specs_for(card)} == {"activated", "static", "triggered"}
    eng = _engine()
    walker = _put(eng, card, "p2")
    host = _put(eng, _bear("Host"), "p2")
    attacker = _put(eng, _bear("Raider"))
    player = _attack_step(eng)
    assert walker.instance_id in _defender_ids(_offers(eng, player)[attacker.instance_id])
    walker.attached_to = host.instance_id
    eng.recompute_continuous_effects()
    assert walker.instance_id not in _defender_ids(_offers(eng, player)[attacker.instance_id])
    with pytest.raises(ValueError, match="cannot attack that defender"):
        eng.declare_attackers(player, [{"attacker": attacker, "defender": {
            "kind": "planeswalker", "instance_id": walker.instance_id, "label": "The Aetherspark"}}])
    # An attack already underway is unaffected (ruling): the bar only shapes new declarations.


def test_tomik_grants_planeswalkers_the_cap_on_attackers_aimed_at_them():
    """Tomik, Orzhov Lawmage: "Planeswalkers you control have 'No more than one creature can attack ~ each combat.'"
    is claimed (MODELED) and the granted cap binds a planeswalker the card's controller controls."""
    assert parse_oracle(_named("Tomik, Orzhov Lawmage")).modeled
    eng = _engine(3)
    _real(eng, "Tomik, Orzhov Lawmage", "p2")
    walker = _put(eng, Card(id="Plain Walker", name="Plain Walker", type_line="Planeswalker — Test", loyalty=4,
                            oracle_text=""), "p2")
    bears = [_put(eng, _bear(f"Bear {n}")) for n in range(2)]
    player = _attack_step(eng)
    spec = {"kind": "planeswalker", "instance_id": walker.instance_id, "label": "Plain Walker"}
    with pytest.raises(ValueError, match="how many creatures can attack"):
        eng.declare_attackers(player, [{"attacker": b, "defender": spec} for b in bears])
    eng.declare_attackers(player, [{"attacker": bears[0], "defender": spec}])
    assert bears[0].attacking
