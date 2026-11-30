"""PAR-294: "<base>. If this spell was <cast from a graveyard / bargained / ...>, <body> instead" (RULE 608.2c).

Not a RULE 614 replacement: the spell checks its own cast-time record as it resolves and runs either the base text or
the "instead" text, never both. Cards are cast through the real `GameEngine.cast_spell` path.
"""
import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.parser.oracle.segmenter import parse_effect_body

PLUNDER = "draw a card. if this spell was cast from a graveyard, draw 2 cards instead."
TWINNED = "draw a card. if this spell wasn't cast from your hand, draw 2 cards instead."


def _engine():
    eng = GameEngine.new_game([("p1", "P1", []), ("p2", "P2", [])], starting_hand=0)
    eng.begin_turn()
    eng.state.current_step = "main1"
    for player in eng.state.players:
        for i in range(10):
            card = GameObject(Card(id=f"{player.id}{i}", name=f"L{player.id}{i}", type_line="Land"),
                              owner_id=player.id, zone=Zone.LIBRARY)
            player.add_to_zone(card, Zone.LIBRARY)
    return eng


def _spell(eng, zone, oracle, type_line="Sorcery"):
    p1 = eng.state.players[0]
    obj = GameObject(Card(id="spell", name="Test Spell", type_line=type_line, is_sorcery=True,
                          mana_cost_string="{U}", converted_mana_cost=1, oracle_text=oracle + "\nFlashback {U}", keywords=["Flashback", "Bargain"] if "Bargain" in oracle else ["Flashback"]), owner_id="p1", zone=zone)
    obj.controller_id = "p1"
    bind_from_catalogue(obj)
    obj.parametric_keywords = {**(obj.parametric_keywords or {}), "flashback": {"cost": "{U}"}}
    {Zone.HAND: p1.hand, Zone.GRAVEYARD: p1.graveyard}[zone].append(obj)
    return obj


def _cast(eng, obj, **kwargs):
    p1 = eng.state.players[0]
    p1.mana_pool.add_many({"U": 3, "C": 3})
    eng.cast_spell(p1, obj, **kwargs)  # a graveyard card goes through its flashback permission (RULE 702.34a)
    eng.resolve_until_stable()


def test_cast_from_graveyard_row_parses_the_if_else():
    [spec] = parse_effect_body(PLUNDER)
    assert spec.type == "if_else"
    assert spec.params["condition"] == {"kind": "flag", "flag": "was_cast_from_graveyard"}
    [spec] = parse_effect_body(TWINNED)
    assert spec.params["condition"] == {"kind": "not", "condition": {"kind": "flag", "flag": "was_cast_from_hand"}}


@pytest.mark.parametrize("zone,draws", [(Zone.HAND, 1), (Zone.GRAVEYARD, 2)])
def test_plunder_draws_two_only_from_a_graveyard(zone, draws):
    eng = _engine()
    p1 = eng.state.players[0]
    spell = _spell(eng, zone, PLUNDER)
    _cast(eng, spell)
    assert len(p1.hand) == draws


@pytest.mark.parametrize("zone,draws", [(Zone.HAND, 1), (Zone.GRAVEYARD, 2)])
def test_twinned_vision_draws_two_when_not_cast_from_hand(zone, draws):
    eng = _engine()
    p1 = eng.state.players[0]
    spell = _spell(eng, zone, TWINNED)
    _cast(eng, spell)
    assert len(p1.hand) == draws


def test_investigate_twice_instead_from_a_graveyard():
    text = "investigate. if this spell was cast from a graveyard, investigate twice instead."
    clues = []
    for zone in (Zone.HAND, Zone.GRAVEYARD):
        eng = _engine()
        _cast(eng, _spell(eng, zone, text))
        clues.append(sum(1 for o in eng.state.battlefield if o.card.name == "Clue"))
    assert clues == [1, 2]


def test_foretold_token_instead_keeps_the_base_keywords():
    [spec] = parse_effect_body(
        "create a 4/4 white angel warrior creature token with flying and vigilance. "
        "if this spell was foretold, create x of those tokens instead.")
    assert spec.params["then"][0]["params"]["keywords"] == ["flying", "vigilance"]
    assert spec.params["else"][0]["params"]["count"] == 1


def test_kellan_lightblades_destroys_instead_when_bargained():
    text = ("~ deals 3 damage to target attacking or blocking creature. "
            "if this spell was bargained, destroy that creature instead.")
    [spec] = parse_effect_body(text)
    assert spec.type == "if_else"
    assert spec.params["condition"] == {"kind": "flag", "flag": "bargained"}
    assert spec.params["then"][0]["type"] == "destroy" and spec.params["else"][0]["type"] == "damage"
    assert spec.params["then"][0]["params"]["target_kind"] == "attacking_or_blocking_creature"


def _creature(eng, controller, name, power=1, toughness=5):
    obj = GameObject(Card(id=name, name=name, type_line="Creature", is_creature=True, power=power,
                          toughness=toughness), owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.controller_id = controller
    eng.state.add_to_battlefield(obj)
    return obj


@pytest.mark.parametrize("bargained,destroyed", [(False, False), (True, True)])
def test_kellan_lightblades_engine_damage_or_destroy(bargained, destroyed):
    eng = _engine()
    p1 = eng.state.players[0]
    victim = _creature(eng, "p2", "Wall")
    victim.attacking = True  # target must be attacking or blocking
    fodder = GameObject(Card(id="fodder", name="Fodder Token", type_line="Artifact"),
                        owner_id="p1", zone=Zone.BATTLEFIELD)
    fodder.controller_id = "p1"
    eng.state.add_to_battlefield(fodder)
    text = ("Bargain\n~ deals 3 damage to target attacking or blocking creature. "
            "If this spell was bargained, destroy that creature instead.")
    spell = _spell(eng, Zone.HAND, text)
    p1.mana_pool.add_many({"U": 3})
    eng.cast_spell(p1, spell, targets=[victim], bargained=bargained)
    eng.resolve_until_stable()
    assert (victim.zone == Zone.GRAVEYARD) is destroyed  # 3 damage does not kill a x/5; destroy does


@pytest.mark.parametrize("zone,draws", [(Zone.HAND, 0), (Zone.GRAVEYARD, 1)])
def test_additive_rider_runs_only_when_cast_from_graveyard(zone, draws):
    # The same row serves the non-"instead" form (Ruthless Negotiation): a gated second clause, not a replacement.
    eng = _engine()
    p1 = eng.state.players[0]
    spell = _spell(eng, zone, "you gain 1 life. if this spell was cast from a graveyard, draw a card.")
    _cast(eng, spell)
    assert len(p1.hand) == draws
