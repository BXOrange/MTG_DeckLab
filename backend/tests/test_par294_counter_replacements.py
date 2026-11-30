"""PAR-294: standing counter-placement modifiers over an open recipient phrase (RULE 614.1, 616.1, 122.6).

Parse tests pin the specs; execute tests bind the parsed spec onto a real permanent and put real counters on real
objects through `RulesEngine.add_counters` / `add_player_counters`, with the scope true, false, and outside it.
"""

from __future__ import annotations

from mtg_analyzer.game.effects.core import ReplacementRegistry
from mtg_analyzer.game.rules_engine import RulesEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.game.game_state import GameState
from mtg_analyzer.models.game.player import Player
from mtg_analyzer.parser.oracle.catalogue.replacements import replacement_clause_specs

MAUHUR = ("if 1 or more +1/+1 counters would be put on an army, goblin, or orc you control, "
          "that many plus 1 +1/+1 counters are put on it instead")
MOWU = "if 1 or more +1/+1 counters would be put on ~, that many plus 1 +1/+1 counters are put on it instead"
LOADING_ZONE = ("if 1 or more counters would be put on a creature, spacecraft, or planet you control, twice that many "
                "of each of those kinds of counters are put on it instead")
VIZIER = ("if 1 or more -1/-1 counters would be put on a creature you control, that many -1/-1 counters minus 1 are "
          "put on it instead")
HALVING = ("if an opponent would put 1 or more counters on a permanent or player, they put half that many of each of "
           "those kinds of counters on that permanent or player instead, rounded down")


def _specs(text):
    specs = replacement_clause_specs(text)
    assert specs is not None and len(specs) == 1, text
    return specs[0]


def _board(text):
    p1, p2 = Player(id="p1", name="A", life=20), Player(id="p2", name="B", life=20)
    state = GameState(players=[p1, p2])
    host = _perm(state, "Host", "p1", "Creature — Bear")
    spec = _specs(text)
    effect = ReplacementRegistry.create(spec.type, spec.params)
    effect.source = host
    host.replacement_effects.append(effect)
    return state, host, RulesEngine(state)


def _perm(state, name, controller, type_line):
    obj = GameObject(Card(id=name, name=name, type_line=type_line, is_creature="Creature" in type_line,
                          power=1 if "Creature" in type_line else None,
                          toughness=9 if "Creature" in type_line else None), owner_id=controller, zone=Zone.BATTLEFIELD)
    state.add_to_battlefield(obj)
    return obj


def _counters(obj, kind="+1/+1"):
    return obj.counters.get(kind, 0)


def test_parse_shapes():
    assert _specs(MAUHUR).params == {"recipient_filter": {"subtype_any": ["army", "goblin", "orc"]},
                                     "kind": "+1/+1", "plus": 1}
    assert _specs(MOWU).params == {"self_only": True, "kind": "+1/+1", "plus": 1}
    assert _specs(LOADING_ZONE).params["recipient_filter"]["any_of"][1] == {"subtype": "spacecraft"}
    assert "kind" not in _specs(LOADING_ZONE).params
    assert _specs(VIZIER).params == {"recipient_filter": {"card_type": "creature"}, "kind": "-1/-1", "minus": 1}
    assert _specs(HALVING).params == {"opponent_effects_only": True, "half": "down"}
    # An opponent's permanent is never "you control" -> not a standing row.
    assert replacement_clause_specs(MAUHUR.replace("you control", "an opponent controls")) is None


def test_mauhur_scopes_by_subtype_and_controller():
    state, _host, engine = _board(MAUHUR)
    orc = _perm(state, "Orc", "p1", "Creature — Orc")
    bear = _perm(state, "Bear", "p1", "Creature — Bear")
    foe_orc = _perm(state, "FoeOrc", "p2", "Creature — Orc")
    for obj in (orc, bear, foe_orc):
        engine.add_counters(obj, 2, "+1/+1")
    assert (_counters(orc), _counters(bear), _counters(foe_orc)) == (3, 2, 2)


def test_mowu_applies_to_itself_only():
    state, host, engine = _board(MOWU)
    other = _perm(state, "Other", "p1", "Creature — Bear")
    engine.add_counters(host, 1, "+1/+1")
    engine.add_counters(other, 1, "+1/+1")
    engine.add_counters(host, 1, "charge")
    assert (_counters(host), _counters(other), _counters(host, "charge")) == (2, 1, 1)


def test_loading_zone_doubles_every_kind_on_listed_types():
    state, _host, engine = _board(LOADING_ZONE)
    ship = _perm(state, "Ship", "p1", "Artifact — Spacecraft")
    relic = _perm(state, "Relic", "p1", "Artifact")
    engine.add_counters(ship, 2, "charge")
    engine.add_counters(relic, 2, "charge")
    assert (_counters(ship, "charge"), _counters(relic, "charge")) == (4, 2)


def test_vizier_minus_one_and_zero_cancels():
    state, host, engine = _board(VIZIER)
    foe = _perm(state, "Foe", "p2", "Creature — Bear")
    engine.add_counters(host, 3, "-1/-1")
    engine.add_counters(foe, 3, "-1/-1")
    engine.add_counters(host, 1, "-1/-1")  # 1 minus 1 = 0: nothing is put (RULE 614.6)
    assert (_counters(host, "-1/-1"), _counters(foe, "-1/-1")) == (2, 3)
    engine.add_counters(host, 1, "charge")  # other kinds untouched
    assert _counters(host, "charge") == 1


def test_halving_applies_to_opponent_causers_and_rounds_down():
    state, host, engine = _board(HALVING)
    mine = _perm(state, "Mine", "p1", "Creature — Bear")
    theirs = _perm(state, "Theirs", "p2", "Creature — Bear")
    foe_source = theirs
    engine.add_counters(mine, 5, "+1/+1", source=foe_source)  # an opponent's effect: 5 -> 2
    engine.add_counters(mine, 1, "+1/+1", source=foe_source)  # 1 -> 0
    engine.add_counters(mine, 4, "+1/+1", source=host)        # my own effect: untouched
    engine.add_counters(mine, 4, "+1/+1")                     # no causer: untouched
    assert _counters(mine) == 2 + 4 + 4
    engine.add_player_counters(state.players[0], 3, "poison", source=foe_source)
    assert state.players[0].poison == 1


# --- damage becomes counters ----------------------------------------------------------------------------------

FORCE_BUBBLE = "if damage would be dealt to you, put that many depletion counters on ~ instead"
PHYTOHYDRA = "if damage would be dealt to ~, put that many +1/+1 counters on it instead"
SOUL_SCAR = ("if a source you control would deal noncombat damage to a creature an opponent controls, put that many "
             "-1/-1 counters on that creature instead")


def test_damage_to_counters_parse():
    assert _specs(FORCE_BUBBLE).params == {"to": "you", "kind": "depletion", "counters_on": "host"}
    assert _specs(PHYTOHYDRA).params == {"to": "self", "kind": "+1/+1", "counters_on": "host"}
    assert _specs(SOUL_SCAR).params["counters_on"] == "recipient" and _specs(SOUL_SCAR).params["noncombat_only"]


def test_force_bubble_turns_damage_to_you_into_counters():
    state, host, engine = _board(FORCE_BUBBLE)
    engine.deal_damage(state.players[0], 3, source=host)  # damage to the controller: replaced
    assert state.players[0].life == 20 and _counters(host, "depletion") == 3
    engine.deal_damage(state.players[1], 3, source=host)  # damage to the opponent: untouched
    assert state.players[1].life == 17 and _counters(host, "depletion") == 3


def test_phytohydra_only_for_damage_to_itself():
    state, host, engine = _board(PHYTOHYDRA)
    other = _perm(state, "Other", "p1", "Creature — Bear")
    engine.deal_damage(host, 2, source=other)
    engine.deal_damage(other, 2, source=host)
    assert _counters(host) == 2 and host.damage_marked == 0 and other.damage_marked == 2


def test_soul_scar_mage_noncombat_to_opponent_creature():
    state, host, engine = _board(SOUL_SCAR)
    foe = _perm(state, "Foe", "p2", "Creature — Bear")
    mine = _perm(state, "Mine", "p1", "Creature — Bear")
    engine.deal_damage(foe, 2, source=host, combat=False)
    assert _counters(foe, "-1/-1") == 2 and foe.damage_marked == 0
    engine.deal_damage(foe, 2, source=host, combat=True)  # combat damage is not replaced
    assert foe.damage_marked == 2
    engine.deal_damage(mine, 2, source=host, combat=False)  # my own creature is outside "an opponent controls"
    assert mine.damage_marked == 2


# --- opponent life gain / loss -------------------------------------------------------------------------------

PLAGUE_DRONE = "if an opponent would gain life, that player loses that much life instead"
BLOODLETTER = "if an opponent would lose life during your turn, they lose twice that much life instead"


def test_life_parse():
    assert _specs(PLAGUE_DRONE).params == {"event": "gain"}
    assert _specs(BLOODLETTER).params == {"event": "loss", "during_your_turn": True}
    assert _specs(BLOODLETTER.replace(" during your turn", "")).params["during_your_turn"] is False


def test_plague_drone_inverts_only_opponent_gain():
    state, _host, engine = _board(PLAGUE_DRONE)
    me, foe = state.players
    engine.gain_life(foe, 4)
    engine.gain_life(me, 4)
    assert (foe.life, me.life) == (16, 24)


def test_bloodletter_doubles_opponent_loss_on_my_turn_only():
    state, _host, engine = _board(BLOODLETTER)
    me, foe = state.players
    assert state.active_player.id == me.id
    engine.lose_life(foe, 3)  # my turn: doubled
    engine.lose_life(me, 3)   # my own loss: untouched
    assert (foe.life, me.life) == (14, 17)
    state.active_player_index = 1  # the opponent's turn: untouched
    engine.lose_life(foe, 3)
    assert foe.life == 11
