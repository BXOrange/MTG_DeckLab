"""PAR-299: a card's own "You may cast this card from your graveyard [by <cost> in addition to paying its other costs]
[, but not from anywhere else]" permission (RULE 601.2b/601.3).

Official rulings checked (understand-card ``rulings``): none returned a rule narrower than 601.2b (additional costs are
paid on top of the normal cost) and 601.3 (a permission names its zone; casting still obeys the timing rules)."""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.library_permission import parse_graveyard_cast_permission
from mtg_analyzer.parser.oracle.gate import parse_oracle

DISCARD_ONE = "you may cast this card from your graveyard by discarding a card in addition to paying its other costs."


def _card(name, text, type_line="Creature — Robot", cost="{1}{R}"):
    return Card(id=name, name=name, type_line=type_line, oracle_text=text, is_creature="Creature" in type_line,
                is_sorcery="Sorcery" in type_line, power=2 if "Creature" in type_line else None,
                toughness=2 if "Creature" in type_line else None, converted_mana_cost=2, mana_cost_string=cost)


def _setup(text, zone=Zone.GRAVEYARD, type_line="Creature — Robot"):
    eng = GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_life=20, starting_hand=0)
    eng.begin_turn()
    eng.state.current_step = "main1"
    p1 = eng.state.player_by_id("p1")
    obj = GameObject(_card("Subject", text, type_line), owner_id="p1", controller_id="p1", zone=zone)
    bind_from_catalogue(obj)
    {Zone.GRAVEYARD: p1.graveyard, Zone.HAND: p1.hand, Zone.EXILE: p1.exile}[zone].append(obj)
    p1.mana_pool.add_many({"R": 1, "G": 1})
    return eng, p1, obj


def _fodder(p1, name="Fodder"):
    c = GameObject(_card(name, "", "Creature — Bear"), owner_id="p1", zone=Zone.HAND)
    p1.hand.append(c)
    return c


@pytest.mark.parametrize("text, params", [
    (DISCARD_ONE, {"zones": ["graveyard"], "additional_cost": "discard 1 card"}),
    ("you may cast this card from your graveyard by paying 3 life and discarding a card in addition to paying its other costs.",
     {"zones": ["graveyard"], "additional_cost": "pay 3 life, discard 1 card"}),
    ("you may cast this card from your graveyard by discarding 2 cards in addition to paying its other costs.",
     {"zones": ["graveyard"], "additional_cost": "discard 2 cards"}),
    ("you may cast this card from your graveyard by exiling another creature card from your graveyard in addition to paying its other costs.",
     {"zones": ["graveyard"], "additional_cost": "exile another creature card from your graveyard"}),
    ("you may cast this card from your graveyard by removing 6 counters from among creatures you control in addition to paying its other costs.",
     {"zones": ["graveyard"], "additional_cost": "remove 6 counters from among creatures you control"}),
    ("you may cast this card from your graveyard by paying 2 life and sacrificing an artifact or creature in addition to paying its other costs.",
     {"zones": ["graveyard"], "additional_cost": "pay 2 life, sacrifice an artifact or creature"}),
    ("you may cast this card from your graveyard, but not from anywhere else.",
     {"zones": ["graveyard"], "exclusive": True}),
])
def test_parse(text, params):
    [spec] = parse_graveyard_cast_permission(text)
    assert spec.type == "self_graveyard_or_exile_cast_permission" and spec.params == params


@pytest.mark.parametrize("text", [
    "you may cast this card from your graveyard by tapping an untapped goblin in addition to paying its other costs.",
    "you may cast this card from your graveyard by discarding a card rather than paying its other costs.",
])
def test_unknown_cost_stays_unclaimed(text):
    assert parse_graveyard_cast_permission(text) is None


def test_spell_card_claims_the_line():
    result = parse_oracle(_card("Legion", "Gain 1 life.\n" + DISCARD_ONE.capitalize(), "Sorcery"))
    assert result.modeled


def test_graveyard_cast_pays_the_extra_discard():
    eng, p1, obj = _setup(DISCARD_ONE)
    assert not eng.can_cast(p1, obj)            # nothing to discard: the additional cost is unpayable (601.2b)
    fodder = _fodder(p1)
    assert eng.can_cast(p1, obj)
    eng.cast_spell(p1, obj)
    eng.resolve_until_stable()
    assert obj in eng.state.battlefield and fodder in p1.graveyard and not p1.hand


def test_extra_cost_is_not_charged_from_hand():
    eng, p1, obj = _setup(DISCARD_ONE, zone=Zone.HAND)
    assert obj.additional_cast_cost is None
    assert eng.can_cast(p1, obj)                 # no other card in hand, still castable normally
    eng.cast_spell(p1, obj)
    eng.resolve_until_stable()
    assert obj in eng.state.battlefield


def test_timing_still_applies_to_the_graveyard_cast():
    eng, p1, obj = _setup(DISCARD_ONE)
    _fodder(p1)
    eng.state.current_step = "end"               # a creature spell stays sorcery speed (601.3a)
    assert not eng.can_cast(p1, obj)


def test_exclusive_permission_forbids_the_hand():
    eng, p1, obj = _setup("you may cast this card from your graveyard, but not from anywhere else.", zone=Zone.HAND)
    assert not eng.can_cast(p1, obj)
    p1.hand.remove(obj)
    obj.zone = Zone.GRAVEYARD
    p1.graveyard.append(obj)
    assert eng.can_cast(p1, obj)


def test_exclusive_permission_ends_in_exile():
    eng, p1, obj = _setup("you may cast this card from your graveyard, but not from anywhere else.")
    p1.graveyard.remove(obj)
    obj.zone = Zone.EXILE                         # RULE 400.7: a new visit, and the permission names only the graveyard
    p1.exile.append(obj)
    assert not eng.can_cast(p1, obj)


def test_life_and_exile_another_graveyard_card_are_paid():
    text = ("you may cast this card from your graveyard by paying 3 life and exiling another creature card from your "
            "graveyard in addition to paying its other costs.")
    eng, p1, obj = _setup(text)
    assert not eng.can_cast(p1, obj)             # no other creature card to exile
    other = GameObject(_card("Other", "", "Creature — Bear"), owner_id="p1", zone=Zone.GRAVEYARD)
    p1.graveyard.append(other)
    assert eng.can_cast(p1, obj)
    eng.cast_spell(p1, obj)
    eng.resolve_until_stable()
    assert p1.life == 17 and other in p1.exile and obj in eng.state.battlefield


# --- RULE 601.2b / 601.3: the extra cost belongs to the cast that uses the card's own permission only -------------

def _grant_yawgmoth(eng, p1):
    p1.graveyard_play_permission_until_turn = eng.state.internal_turn.number


def test_other_graveyard_permission_pays_no_extra_cost():
    eng, p1, obj = _setup(DISCARD_ONE)
    _grant_yawgmoth(eng, p1)                      # Yawgmoth's Will-style grant: not this card's own permission
    assert eng.can_cast(p1, obj)                  # no card to discard, yet castable through the other permission
    assert obj.additional_cast_cost is None
    eng.cast_spell(p1, obj)
    eng.resolve_until_stable()
    assert obj in eng.state.battlefield


def test_own_permission_still_pays_when_no_other_applies():
    eng, p1, obj = _setup(DISCARD_ONE)
    assert not eng.can_cast(p1, obj)
    assert obj.additional_cast_cost is not None   # the stash names the extra discard
    fodder = _fodder(p1)
    eng.cast_spell(p1, obj)
    eng.resolve_until_stable()
    assert fodder in p1.graveyard


def test_cast_permission_cost_survives_the_state_clone():
    eng, p1, obj = _setup(DISCARD_ONE)
    _fodder(p1)
    eng.cast_spell(p1, obj)                       # the spell now waits on the stack, its stash set by the cast
    assert obj.zone == Zone.STACK and obj.cast_permission_cost is not None
    clone = eng.state.clone()                     # what GameSession's undo snapshots
    [twin] = [o for item in clone.stack for o in (getattr(item, "source", None), getattr(item, "obj", None), item)
              if getattr(o, "instance_id", None) == obj.instance_id][:1]
    assert twin.cast_permission_cost is not None and twin.additional_cast_cost is not None
    eng.resolve_until_stable()
    assert obj.cast_permission_cost is None       # RULE 400.7: the stash ends with the stack
