"""PAR-339 batch 6 -- "this spell costs {N} less to cast <gate>" and the other cost changes of the remaining cards.

RULE 601.2f: the total cost is determined after the targets (601.2c) and the optional costs (601.2b) are chosen. Every card
runs real oracle text on a real `GameEngine`; the pool is emptied first and funded with exactly the discounted price, so a
missing discount leaves the spell uncastable and a wrong one leaves mana behind.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.test_par339_additional_cast_costs import _card, _engine, _offer, _pool, _put, _resolve


def _price(eng, p1, spell, targets=None, **kw):
    return eng.effective_cast_cost(p1, spell, targets=targets, **kw).render()


def _cast_exact(eng, p1, spell, targets, **mana):
    _pool(p1, **mana)
    eng.cast_spell(p1, spell, targets=targets)
    assert spell.zone == Zone.STACK and p1.mana_pool.total() == 0


def _cannot_cast(eng, p1, spell, targets, **mana):
    _pool(p1, **mana)
    with pytest.raises(Exception):
        eng.cast_spell(p1, spell, targets=targets)
    assert spell.zone != Zone.STACK and p1.mana_pool.total() == sum(mana.values())


GATED = ("Bitter Downfall", "Brush Off", "Dire Downdraft", "Lullmage's Domination", "No One Left Behind",
         "Revoke Demise", "Roadside Blowout")


@pytest.mark.parametrize("name", GATED)
def test_target_gated_cards_are_modeled(name):
    assert parse_oracle(_card(name)).modeled is True


def _on_stack(eng, name, caster="p2", **mana):
    """A real spell of ``caster`` on the stack (its own targets: the other player)."""
    spell = _put(eng, name, controller=caster, zone=Zone.HAND)
    player = eng.state.player_by_id(caster)
    _pool(player, **mana)
    other = eng.state.player_by_id("p1" if caster == "p2" else "p2")
    eng.cast_spell(player, spell, targets=[other] if name in ("Lightning Bolt", "Shock") else None)
    assert spell.zone == Zone.STACK
    return spell


class TestTargetGates:
    """RULE 601.2c precedes 601.2f: the chosen target decides; the offer shows the best case."""

    def test_bitter_downfall_needs_a_creature_dealt_damage_this_turn(self):
        eng, p1 = _engine()
        spell = _put(eng, "Bitter Downfall", zone=Zone.HAND)
        bear = _put(eng, "Grizzly Bears", controller="p2")
        other = _put(eng, "Grizzly Bears", controller="p2")
        eng.rules.deal_damage(bear, 1, source=other)
        assert _price(eng, p1, spell, [bear]) == "{B}"
        assert _price(eng, p1, spell, [other]) == "{3}{B}"
        assert _price(eng, p1, spell) == "{B}"  # no target chosen yet: the offer's best case
        _cannot_cast(eng, p1, spell, [other], B=1)
        _cast_exact(eng, p1, spell, [bear], B=1)

    def test_dire_downdraft_wants_an_attacking_or_tapped_creature(self):
        eng, p1 = _engine()
        spell = _put(eng, "Dire Downdraft", zone=Zone.HAND)
        idle = _put(eng, "Grizzly Bears", controller="p2")
        tapped = _put(eng, "Grizzly Bears", controller="p2", tapped=True)
        attacker = _put(eng, "Grizzly Bears", controller="p2")
        attacker.attacking = True
        assert _price(eng, p1, spell, [idle]) == "{3}{U}"
        _cannot_cast(eng, p1, spell, [idle], U=1, C=2)
        assert _price(eng, p1, spell, [tapped]) == "{2}{U}"
        assert _price(eng, p1, spell, [attacker]) == "{2}{U}"
        _cast_exact(eng, p1, spell, [tapped], U=1, C=2)

    def test_lullmages_domination_reads_the_targets_controller_graveyard(self):
        eng, p1 = _engine()
        spell = _put(eng, "Lullmage's Domination", zone=Zone.HAND)
        bear = _put(eng, "Grizzly Bears", controller="p2")
        p2 = eng.state.player_by_id("p2")
        for _ in range(7):
            _put(eng, "Grizzly Bears", controller="p2", zone=Zone.GRAVEYARD)
        short = eng.effective_cast_cost(p1, spell, x=4, targets=[bear])
        _put(eng, "Grizzly Bears", controller="p2", zone=Zone.GRAVEYARD)  # the eighth card
        assert len(p2.graveyard) == 8
        full = eng.effective_cast_cost(p1, spell, x=4, targets=[bear])
        assert short.resolved_value - full.resolved_value == 3 and full.resolved_value == 4  # {4}{U}{U}{U} - {3}
        _pool(p1, U=3)  # X=2 (the bear's mana value): {2}{U}{U}{U} with all the generic taken off
        eng.cast_spell(p1, spell, x=2, targets=[bear])
        assert spell.zone == Zone.STACK and p1.mana_pool.total() == 0
        # the *caster's* own graveyard does not count: the gate names the target's controller
        mine = _put(eng, "Grizzly Bears", controller="p1")
        assert eng.effective_cast_cost(p1, spell, x=4, targets=[mine]).resolved_value == short.resolved_value

    def test_no_one_left_behind_and_revoke_demise_want_a_cheap_creature_card(self):
        for name, full, cheap, pool_cheap in (
            ("No One Left Behind", "{4}{B}", "{1}{B}", {"B": 1, "C": 1}),
            ("Revoke Demise", "{4}{B}", "{2}{B}", {"B": 1, "C": 2}),
        ):
            eng, p1 = _engine()
            spell = _put(eng, name, zone=Zone.HAND)
            small = _put(eng, "Grizzly Bears", zone=Zone.GRAVEYARD)  # mana value 2
            big = _put(eng, "Hill Giant", zone=Zone.GRAVEYARD)  # mana value 4
            assert _price(eng, p1, spell, [small]) == cheap
            assert _price(eng, p1, spell, [big]) == full
            _cannot_cast(eng, p1, spell, [big], **pool_cheap)
            _cast_exact(eng, p1, spell, [small], **pool_cheap)

    def test_roadside_blowout_wants_a_permanent_of_mana_value_one(self):
        eng, p1 = _engine()
        spell = _put(eng, "Roadside Blowout", zone=Zone.HAND)
        one = _put(eng, "Llanowar Elves", controller="p2")
        two = _put(eng, "Grizzly Bears", controller="p2")
        assert _price(eng, p1, spell, [one]) == "{U}"
        assert _price(eng, p1, spell, [two]) == "{2}{U}"
        _cannot_cast(eng, p1, spell, [two], U=1)
        _cast_exact(eng, p1, spell, [one], U=1)

    def test_brush_off_wants_an_instant_or_sorcery_spell_and_takes_a_coloured_pip_off(self):
        eng, p1 = _engine()
        spell = _put(eng, "Brush Off", zone=Zone.HAND)
        bolt = _on_stack(eng, "Lightning Bolt", R=1)
        assert _price(eng, p1, spell, [bolt]) == "{1}{U}"  # {2}{U}{U} - {1}{U}
        _cast_exact(eng, p1, spell, [bolt], U=1, C=1)

    def test_brush_off_pays_full_for_a_creature_spell(self):
        eng, p1 = _engine()
        spell = _put(eng, "Brush Off", zone=Zone.HAND)
        bears = _put(eng, "Grizzly Bears", zone=Zone.HAND)
        _pool(p1, G=1, C=1)
        eng.cast_spell(p1, bears)
        assert bears.zone == Zone.STACK
        assert _price(eng, p1, spell, [bears]) == "{2}{U}{U}"
        _cannot_cast(eng, p1, spell, [bears], U=1, C=1)


class TestBargained:
    """RULE 601.2b: bargaining is chosen before the cost is determined (601.2f), so the discount belongs to the bargained cast."""

    @pytest.mark.parametrize("name, full, cheap, pool_cheap", [
        ("Hamlet Glutton", "{5}{G}{G}", "{3}{G}{G}", {"G": 2, "C": 3}),
        ("Ice Out", "{1}{U}{U}", "{U}{U}", {"U": 2}),
        ("Johann's Stopgap", "{3}{U}", "{1}{U}", {"U": 1, "C": 1}),
    ])
    def test_the_discount_belongs_to_the_bargained_cast(self, name, full, cheap, pool_cheap):
        eng, p1 = _engine()
        spell = _put(eng, name, zone=Zone.HAND)
        victim = _put(eng, "Memnite")  # an artifact to sacrifice
        target = _put(eng, "Grizzly Bears", controller="p2")
        targets = {"Hamlet Glutton": None, "Ice Out": "stack", "Johann's Stopgap": [target]}[name]
        if targets == "stack":  # a counterspell needs a spell to counter
            targets = [_on_stack(eng, "Lightning Bolt", R=1)]
        assert _price(eng, p1, spell) == full
        assert _price(eng, p1, spell, bargained=True) == cheap
        # the discounted pool does not pay for the plain cast ...
        _cannot_cast(eng, p1, spell, targets, **pool_cheap)
        assert victim.zone == Zone.BATTLEFIELD
        # ... and pays for the bargained one, which sacrificed the artifact as a cost
        _pool(p1, **pool_cheap)
        eng.cast_spell(p1, spell, targets=targets, bargained=True)
        assert spell.zone == Zone.STACK and p1.mana_pool.total() == 0
        assert victim.zone == Zone.GRAVEYARD and spell.bargained is True

    def test_the_offer_prices_each_variant_on_its_own(self):
        eng, p1 = _engine()
        spell = _put(eng, "Hamlet Glutton", zone=Zone.HAND)
        _put(eng, "Memnite")
        _pool(p1, G=2, C=5)
        offers = {bool(a.get("bargained")): a for a in eng.legal_actions(p1)
                  if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id}
        assert "effective_cost" not in offers[False] or offers[False]["effective_cost"] == "{5}{G}{G}"
        assert offers[True]["effective_cost"] == "{3}{G}{G}"


class TestColouredAmountPerCount:
    """RULE 601.2f: "{G} less ... for each green creature" removes one green pip per unit and never touches generic mana."""

    def test_khalni_hydra_loses_one_green_pip_per_green_creature(self):
        eng, p1 = _engine()
        hydra = _put(eng, "Khalni Hydra", zone=Zone.HAND)
        assert _price(eng, p1, hydra) == "{G}" * 8
        for _ in range(3):
            _put(eng, "Elvish Mystic", tapped=True)
        _put(eng, "Memnite", tapped=True)  # colourless: not counted
        _put(eng, "Elvish Mystic", controller="p2", tapped=True)  # an opponent's: not counted
        assert _price(eng, p1, hydra) == "{G}" * 5
        _cannot_cast(eng, p1, hydra, None, G=4)
        _cast_exact(eng, p1, hydra, None, G=5)

    def test_the_discount_is_a_coloured_one(self):
        eng, p1 = _engine()
        hydra = _put(eng, "Khalni Hydra", zone=Zone.HAND)
        for _ in range(2):
            _put(eng, "Elvish Mystic", tapped=True)
        _cannot_cast(eng, p1, hydra, None, R=6)  # six mana of the wrong colour pay for nothing


class TestTwoReductionsInOneSentence:
    """Two independent "{1} less to cast if ..." modifiers add up; each needs its own condition."""

    def test_assassins_ink_counts_the_artifact_and_the_enchantment_separately(self):
        eng, p1 = _engine()
        ink = _put(eng, "Assassin's Ink", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears", controller="p2")
        printed = eng.rules.mana_cost_of(ink.card).resolved_value
        assert eng.effective_cast_cost(p1, ink, targets=[target]).resolved_value == printed
        _put(eng, "Memnite", tapped=True)
        assert eng.effective_cast_cost(p1, ink, targets=[target]).resolved_value == printed - 1
        _put(eng, "Nyxborn Brute", tapped=True)  # an enchantment creature
        assert eng.effective_cast_cost(p1, ink, targets=[target]).resolved_value == printed - 2
        _cannot_cast(eng, p1, ink, [target], B=1, C=2)  # {B}{B} is left: two black pips cannot be paid with one
        _cast_exact(eng, p1, ink, [target], B=2)

    def test_geistlight_snare_counts_the_spirit_and_the_enchantment_separately(self):
        eng, p1 = _engine()
        snare = _put(eng, "Geistlight Snare", zone=Zone.HAND)
        bolt = _on_stack(eng, "Lightning Bolt", R=1)
        printed = eng.rules.mana_cost_of(snare.card).resolved_value
        assert eng.effective_cast_cost(p1, snare, targets=[bolt]).resolved_value == printed
        _put(eng, "Gnarled Mass", tapped=True)
        assert eng.effective_cast_cost(p1, snare, targets=[bolt]).resolved_value == printed - 1
        _put(eng, "Nyxborn Brute", tapped=True)
        assert eng.effective_cast_cost(p1, snare, targets=[bolt]).resolved_value == printed - 2
        _cannot_cast(eng, p1, snare, [bolt], C=2)  # {U} is left: generic mana cannot pay a blue pip
        _cast_exact(eng, p1, snare, [bolt], U=1)


def _advance_to(eng, player_id, step):
    for _ in range(200):
        if eng.state.active_player.id == player_id and eng.state.current_step == step:
            return
        eng.advance_step()
    raise AssertionError(f"did not reach {player_id}'s {step}")


def _delta(eng, p1, spell, **kw):
    """How much cheaper than the printed mana value the spell is right now."""
    return eng.rules.mana_cost_of(spell.card).resolved_value - eng.effective_cast_cost(p1, spell, **kw).resolved_value


class TestThisTurnCounts:
    """RULE 601.2f: the amount counts what happened this turn, re-read each time the cost is determined."""

    def test_hollow_one_counts_cards_cycled_or_discarded(self):
        eng, p1 = _engine()
        hollow = _put(eng, "Hollow One", zone=Zone.HAND)
        assert _delta(eng, p1, hollow) == 0
        victim = _put(eng, "Grizzly Bears", zone=Zone.HAND)
        eng.rules.discard_specific(victim)
        assert _delta(eng, p1, hollow) == 2  # one discard
        cycler = _put(eng, "Hollow One", zone=Zone.HAND)
        _pool(p1, C=2)
        eng.activate_ability(p1, cycler, 0)  # cycling {2}: discard this card, draw a card
        _resolve(eng)
        assert cycler.zone == Zone.GRAVEYARD and _delta(eng, p1, hollow) == 4
        _put(eng, "Grizzly Bears", controller="p2", zone=Zone.HAND)
        eng.rules.discard_specific(eng.state.player_by_id("p2").hand[-1])  # an opponent's discard does not count
        assert _delta(eng, p1, hollow) == 4
        _cannot_cast(eng, p1, hollow, None, C=0)  # {5} less 4: one mana is still owed
        _cast_exact(eng, p1, hollow, None, C=1)

    def test_thrasta_counts_every_other_spell_cast_this_turn(self):
        eng, p1 = _engine()
        thrasta = _put(eng, "Thrasta, Tempest's Roar", zone=Zone.HAND)
        assert _delta(eng, p1, thrasta) == 0
        _on_stack(eng, "Lightning Bolt", R=1)  # an opponent's spell counts too
        assert _delta(eng, p1, thrasta) == 3
        own = _put(eng, "Shock", zone=Zone.HAND)
        _pool(p1, R=1)
        eng.cast_spell(p1, own, targets=[eng.state.player_by_id("p2")])
        assert _delta(eng, p1, thrasta) == 6

    def test_delightful_discovery_counts_only_opponents_spells(self):
        eng, p1 = _engine()
        discovery = _put(eng, "Delightful Discovery", zone=Zone.HAND)
        own = _put(eng, "Shock", zone=Zone.HAND)
        _pool(p1, R=1)
        eng.cast_spell(p1, own, targets=[eng.state.player_by_id("p2")])
        assert _delta(eng, p1, discovery) == 0  # your own spell is not an opponent's
        _on_stack(eng, "Lightning Bolt", R=1)
        _on_stack(eng, "Shock", R=1)
        assert _delta(eng, p1, discovery) == 2
        printed = eng.rules.mana_cost_of(discovery.card).resolved_value
        _cannot_cast(eng, p1, discovery, None, U=1, C=printed - 4)  # one short of {printed - 2}
        _cast_exact(eng, p1, discovery, None, U=1, C=printed - 3)

    def test_the_balrog_counts_permanents_sacrificed_by_anyone(self):
        eng, p1 = _engine()
        balrog = _put(eng, "The Balrog, Durin's Bane", zone=Zone.HAND)
        assert _delta(eng, p1, balrog) == 0
        _put(eng, "Memnite", tapped=True)
        eng.rules.sacrifice(p1, "permanent", 1)
        assert _delta(eng, p1, balrog) == 1
        _put(eng, "Memnite", controller="p2", tapped=True)
        eng.rules.sacrifice(eng.state.player_by_id("p2"), "permanent", 1)
        assert _delta(eng, p1, balrog) == 2
        _advance_to(eng, "p2", "main1")
        assert _delta(eng, eng.state.player_by_id("p2"), balrog) == 0  # a new turn: the tally restarts

    def test_ertais_scorn_needs_two_opponent_spells(self):
        eng, p1 = _engine()
        scorn = _put(eng, "Ertai's Scorn", zone=Zone.HAND)
        bolt = _on_stack(eng, "Lightning Bolt", R=1)
        assert _price(eng, p1, scorn, [bolt]) == "{1}{U}{U}"  # one opponent spell: the printed price
        _on_stack(eng, "Shock", R=1)
        assert _price(eng, p1, scorn, [bolt]) == "{1}{U}"
        _cannot_cast(eng, p1, scorn, [bolt], C=2)  # the discount is a blue pip: generic mana cannot pay the one left
        _cast_exact(eng, p1, scorn, [bolt], U=1, C=1)


class TestThisTurnConditions:
    def test_macabre_reconstruction_needs_a_creature_card_put_into_your_graveyard(self):
        eng, p1 = _engine()
        spell = _put(eng, "Macabre Reconstruction", zone=Zone.HAND)
        printed = eng.rules.mana_cost_of(spell.card).resolved_value
        assert _delta(eng, p1, spell) == 0
        eng.rules.discard_specific(_put(eng, "Shock", zone=Zone.HAND))  # a non-creature card does not count
        assert _delta(eng, p1, spell) == 0
        theirs = _put(eng, "Grizzly Bears", controller="p2", zone=Zone.HAND)
        eng.rules.discard_specific(theirs)  # the opponent's graveyard is not yours
        assert _delta(eng, p1, spell) == 0
        eng.rules.discard_specific(_put(eng, "Grizzly Bears", zone=Zone.HAND))  # "from anywhere": the hand counts
        assert _delta(eng, p1, spell) == 2
        _cannot_cast(eng, p1, spell, None, B=0, C=printed - 3)
        _cast_exact(eng, p1, spell, None, B=1, C=printed - 3)

    def test_avenge_needs_an_attack_against_you_in_their_last_turn(self):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        avenge = _put(eng, "Avenge", zone=Zone.HAND)
        attacker = _put(eng, "Grizzly Bears", controller="p2")
        _advance_to(eng, "p2", "declare_attackers")
        eng.declare_attackers(p2, [{"attacker": attacker, "defender": p1}])
        _advance_to(eng, "p1", "main1")
        assert _delta(eng, p1, avenge) == 2
        printed = eng.rules.mana_cost_of(avenge.card).resolved_value
        _cannot_cast(eng, p1, avenge, None, W=2, C=printed - 5)  # one mana short of the discounted price
        _cast_exact(eng, p1, avenge, None, W=2, C=printed - 4)

    def test_avenge_is_not_discounted_when_the_attack_was_not_at_you(self):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        avenge = _put(eng, "Avenge", zone=Zone.HAND)
        _advance_to(eng, "p2", "declare_attackers")  # p2 attacks no one
        _advance_to(eng, "p1", "main1")
        assert _delta(eng, p1, avenge) == 0
        assert p2 is not None


def _engine_players(n):
    """A real game of ``n`` players, positioned in player one's first main phase (the shared helper has two)."""
    from mtg_analyzer.game.game_engine import GameEngine

    filler = _card("Grizzly Bears")
    eng = GameEngine.new_game([(f"p{i + 1}", f"P{i + 1}", [filler] * 10) for i in range(n)], starting_hand=0)
    while eng.state.current_phase != "precombat_main":
        eng.advance_step()
    return eng, eng.state.player_by_id("p1")


class TestOtherCounts:
    def test_astral_confrontation_counts_only_the_opponents_you_are_attacking(self):
        eng, p1 = _engine_players(3)
        spell = _put(eng, "Astral Confrontation", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears", controller="p2")
        assert _delta(eng, p1, spell, targets=[target]) == 0
        attacker = _put(eng, "Grizzly Bears")
        _advance_to(eng, "p1", "declare_attackers")
        eng.declare_attackers(p1, [{"attacker": attacker, "defender": eng.state.player_by_id("p2")}])
        assert _delta(eng, p1, spell, targets=[target]) == 1  # p2 only; p3 is not attacked
        _cannot_cast(eng, p1, spell, [target], W=1, C=2)  # {4}{W} less {1}: {3}{W}
        _cast_exact(eng, p1, spell, [target], W=1, C=3)

    def test_astral_confrontation_ignores_attacks_by_other_players(self):
        eng, p1 = _engine_players(3)
        spell = _put(eng, "Astral Confrontation", zone=Zone.HAND)
        attacker = _put(eng, "Grizzly Bears", controller="p2")
        _advance_to(eng, "p2", "declare_attackers")
        eng.declare_attackers(eng.state.player_by_id("p2"), [{"attacker": attacker, "defender": p1}])
        assert _delta(eng, p1, spell, targets=[attacker]) == 0  # p1 is being attacked, not attacking

    def test_avatar_of_growth_counts_each_opponent(self):
        for players in (2, 3):
            eng, p1 = _engine_players(players)
            avatar = _put(eng, "Avatar of Growth", zone=Zone.HAND)
            assert _delta(eng, p1, avatar) == players - 1
        _cannot_cast(eng, p1, avatar, None, G=2, C=1)  # three players: {4}{G}{G} less {2}
        _cast_exact(eng, p1, avatar, None, G=2, C=2)

    def test_lumbering_megasloth_counts_counters_on_permanents_and_players(self):
        eng, p1 = _engine()
        sloth = _put(eng, "Lumbering Megasloth", zone=Zone.HAND)
        assert _delta(eng, p1, sloth) == 0
        bears = _put(eng, "Grizzly Bears", controller="p2", tapped=True)
        bears.add_counters("+1/+1", 2)
        assert _delta(eng, p1, sloth) == 2
        eng.state.player_by_id("p2").add_counters("poison", 3)
        p1.add_counters("energy", 1)
        assert _delta(eng, p1, sloth) == 6
        _cannot_cast(eng, p1, sloth, None, G=2, C=3)  # {10}{G}{G} less {6}: {4}{G}{G}
        _cast_exact(eng, p1, sloth, None, G=2, C=4)

    def test_obsidian_charmaw_counts_opponents_colourless_lands(self):
        eng, p1 = _engine()
        charmaw = _put(eng, "Obsidian Charmaw", zone=Zone.HAND)
        _put(eng, "Wastes", tapped=True)  # your own: not counted
        _put(eng, "Plains", controller="p2", tapped=True)  # cannot make {C}
        assert _delta(eng, p1, charmaw) == 0
        _put(eng, "Wastes", controller="p2", tapped=True)
        _put(eng, "Wastes", controller="p2", tapped=True)
        assert _delta(eng, p1, charmaw) == 2
        _cannot_cast(eng, p1, charmaw, None, R=2)  # {3}{R}{R} less {2}: {1}{R}{R}
        _cast_exact(eng, p1, charmaw, None, R=2, C=1)

    def test_sailors_bane_counts_your_instants_sorceries_and_adventure_cards_in_two_zones(self):
        eng, p1 = _engine()
        bane = _put(eng, "Sailors' Bane", zone=Zone.HAND)
        assert _delta(eng, p1, bane) == 0
        _put(eng, "Shock", zone=Zone.GRAVEYARD)
        _put(eng, "Divination", zone=Zone.EXILE)
        _put(eng, "Bonecrusher Giant", zone=Zone.GRAVEYARD)  # an Adventure card
        _put(eng, "Grizzly Bears", zone=Zone.GRAVEYARD)  # none of the three kinds
        _put(eng, "Shock", controller="p2", zone=Zone.GRAVEYARD)  # not yours
        assert _delta(eng, p1, bane) == 3
        _cannot_cast(eng, p1, bane, None, U=2, C=3)  # {7}{U}{U} less {3}
        _cast_exact(eng, p1, bane, None, U=2, C=4)

    def test_hearth_elemental_counts_only_the_graveyard(self):
        eng, p1 = _engine()
        elemental = _put(eng, "Hearth Elemental // Stoke Genius", zone=Zone.HAND)
        _put(eng, "Shock", zone=Zone.GRAVEYARD)
        _put(eng, "Divination", zone=Zone.EXILE)  # exile is not the graveyard
        _put(eng, "Bonecrusher Giant", zone=Zone.GRAVEYARD)
        assert _delta(eng, p1, elemental) == 2
        _cannot_cast(eng, p1, elemental, None, R=1, C=2)  # {5}{R} less {2}: {3}{R}
        _cast_exact(eng, p1, elemental, None, R=1, C=3)

    def test_shadow_of_mortality_scales_with_the_missing_life(self):
        eng, p1 = _engine()
        shadow = _put(eng, "Shadow of Mortality", zone=Zone.HAND)
        assert _delta(eng, p1, shadow) == 0
        p1.life = p1.starting_life + 5  # above the starting total: nothing is reduced
        assert _delta(eng, p1, shadow) == 0
        p1.life = p1.starting_life - 3
        assert _delta(eng, p1, shadow) == 3
        _cannot_cast(eng, p1, shadow, None, B=2, C=9)  # {13}{B}{B} less {3}: {10}{B}{B}
        _cast_exact(eng, p1, shadow, None, B=2, C=10)


class TestTimedTaxes:
    """RULE 601.2f + 611.2: "until your next turn, <spells> cost {N} more" is a floating cost static."""

    def test_tax_collector_taxes_the_opponents_spells_until_my_next_turn(self):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        collector = _put(eng, "Tax Collector", zone=Zone.HAND)
        _pool(p1, W=1, C=1)
        eng.cast_spell(p1, collector)
        assert p1.mana_pool.total() == 0
        eng.resolve_until_stable()
        eng.resolve_pending_choice("0")  # the Tax mode
        _resolve(eng)
        theirs = _put(eng, "Lightning Bolt", controller="p2", zone=Zone.HAND)
        mine = _put(eng, "Lightning Bolt", zone=Zone.HAND)
        assert _price(eng, p2, theirs) == "{1}{R}"
        assert _price(eng, p1, mine) == "{R}"  # only the opponents' spells
        _advance_to(eng, "p2", "main1")
        assert _price(eng, p2, theirs) == "{1}{R}"  # still on the opponent's own turn
        _advance_to(eng, "p1", "main1")
        assert _price(eng, p2, theirs) == "{R}"  # my next turn began: the effect ended

    def test_elspeth_conquers_death_chapter_two_taxes_noncreature_spells_only(self):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        saga = _put(eng, "Elspeth Conquers Death")
        saga.counters["lore"] = 1
        bolt = _put(eng, "Lightning Bolt", controller="p2", zone=Zone.HAND)
        bears = _put(eng, "Grizzly Bears", controller="p2", zone=Zone.HAND)
        assert _price(eng, p2, bolt) == "{R}"
        for _ in range(60):  # to the next precombat main phase of p1: the lore counter is added, chapter II triggers
            eng.advance_step()
            if eng.state.active_player.id == "p1" and eng.state.current_step == "main1":
                break
        _resolve(eng)
        assert saga.counters.get("lore") == 2
        assert _price(eng, p2, bolt) == "{2}{R}"
        assert _price(eng, p2, bears) == "{1}{G}"
        _pool(p2, R=1, C=1)
        with pytest.raises(Exception):
            eng.cast_spell(p2, bolt, targets=[p1])
        assert bolt.zone != Zone.STACK and p2.mana_pool.total() == 2
        _advance_to(eng, "p2", "main1")
        assert _price(eng, p2, bolt) == "{2}{R}"
        _advance_to(eng, "p1", "main1")
        assert _price(eng, p2, bolt) == "{R}"


class TestClassCostChanges:
    """RULE 601.2f: a battlefield static that changes the cost of a class of spells."""

    def test_mistform_warchief_discounts_creature_spells_sharing_a_type_with_it(self):
        eng, p1 = _engine()
        _put(eng, "Mistform Warchief")
        shares = _put(eng, "Mistform Ultimus", zone=Zone.HAND)  # {3}{U} Illusion
        other = _put(eng, "Grizzly Bears", zone=Zone.HAND)  # Bear only
        assert _price(eng, p1, shares) == "{2}{U}"
        assert _price(eng, p1, other) == "{1}{G}"
        _cannot_cast(eng, p1, other, None, G=1)
        _cast_exact(eng, p1, shares, None, U=1, C=2)

    def test_locket_of_yesterdays_counts_same_named_cards_in_my_graveyard(self):
        eng, p1 = _engine()
        _put(eng, "Locket of Yesterdays")
        spell = _put(eng, "Hill Giant", zone=Zone.HAND)  # {3}{R}
        other = _put(eng, "Grizzly Bears", zone=Zone.HAND)
        _put(eng, "Hill Giant", zone=Zone.GRAVEYARD)
        _put(eng, "Hill Giant", controller="p2", zone=Zone.GRAVEYARD)  # not my graveyard
        _put(eng, "Grizzly Bears", zone=Zone.GRAVEYARD)
        assert _price(eng, p1, spell) == "{2}{R}"
        _put(eng, "Hill Giant", zone=Zone.GRAVEYARD)
        assert _price(eng, p1, spell) == "{1}{R}"
        assert _price(eng, p1, other) == "{G}"  # one Grizzly Bears in the graveyard
        _cannot_cast(eng, p1, spell, None, R=1, C=0)
        _cast_exact(eng, p1, spell, None, R=1, C=1)

    def test_cemetery_prowler_counts_each_shared_card_type_once(self):
        eng, p1 = _engine()
        bear = _put(eng, "Grizzly Bears", controller="p2", zone=Zone.GRAVEYARD)
        prowler = _put(eng, "Cemetery Prowler", zone=Zone.HAND)
        _pool(p1, G=2, C=1)
        eng.cast_spell(p1, prowler)
        assert p1.mana_pool.total() == 0
        eng.resolve_until_stable()
        eng.resolve_pending_choice(str(bear.instance_id))  # "exile a card from a graveyard"
        _resolve(eng)
        giant = _put(eng, "Hill Giant", zone=Zone.HAND)
        bolt = _put(eng, "Lightning Bolt", zone=Zone.HAND)
        divination = _put(eng, "Divination", zone=Zone.HAND)
        assert _price(eng, p1, giant) == "{2}{R}"  # the exiled creature card shares "creature"
        assert _price(eng, p1, divination) == "{2}{U}"  # sorcery: shares nothing
        second = _put(eng, "Grizzly Bears", controller="p2", zone=Zone.GRAVEYARD)
        eng.rules.exile(second)
        eng.state.track_exiled_with(prowler, second)
        assert _price(eng, p1, giant) == "{2}{R}"  # two creature cards, still one shared type
        _cannot_cast(eng, p1, giant, None, R=1, C=1)
        _cast_exact(eng, p1, giant, None, R=1, C=2)
        assert _price(eng, p1, bolt) == "{R}"

    def test_font_of_magic_counts_my_commander_casts_for_instants_and_sorceries(self):
        eng, p1 = _engine()
        _put(eng, "Font of Magic")
        sorcery = _put(eng, "Divination", zone=Zone.HAND)  # {2}{U}
        creature = _put(eng, "Hill Giant", zone=Zone.HAND)
        assert _price(eng, p1, sorcery) == "{2}{U}"
        p1.commander_casts = {7: 1, 8: 1}  # two casts from the command zone this game
        assert _price(eng, p1, sorcery) == "{U}"
        assert _price(eng, p1, creature) == "{3}{R}"
        _cannot_cast(eng, p1, sorcery, None, C=2)
        _cast_exact(eng, p1, sorcery, None, U=1)

    def test_hum_of_the_radix_taxes_each_casters_artifact_spells_by_their_own_artifacts(self):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        _put(eng, "Hum of the Radix")
        mine = _put(eng, "Mind Stone", zone=Zone.HAND)  # {2}
        theirs = _put(eng, "Mind Stone", controller="p2", zone=Zone.HAND)
        for _ in range(2):
            _put(eng, "Ornithopter", controller="p2")
        assert _price(eng, p1, mine) == "{2}"
        assert _price(eng, p2, theirs) == "{4}"
        _put(eng, "Ornithopter")
        assert _price(eng, p1, mine) == "{3}"  # Ornithopter is an artifact; my own spell is taxed too
        _cannot_cast(eng, p1, mine, None, C=2)
        _cast_exact(eng, p1, mine, None, C=3)

    def test_vine_gecko_discounts_only_the_first_kicked_spell_each_turn(self):
        eng, p1 = _engine()
        _put(eng, "Vine Gecko")
        first = _put(eng, "Skizzik", zone=Zone.HAND)  # {3}{R}, kicker {R}
        second = _put(eng, "Skizzik", zone=Zone.HAND)
        assert _price(eng, p1, first) == "{3}{R}"  # unkicked: not a kicked spell
        assert _price(eng, p1, first, kicked=1) == "{2}{R}{R}"
        _pool(p1, R=2, C=2)
        eng.cast_spell(p1, first, kicked=1)
        assert first.zone == Zone.STACK and p1.mana_pool.total() == 0
        assert _price(eng, p1, second, kicked=1) == "{3}{R}{R}"  # no longer the first kicked spell this turn

    def test_vine_gecko_does_not_count_an_unkicked_cast_as_the_first(self):
        eng, p1 = _engine()
        _put(eng, "Vine Gecko")
        plain = _put(eng, "Skizzik", zone=Zone.HAND)
        later = _put(eng, "Skizzik", zone=Zone.HAND)
        _pool(p1, R=1, C=3)
        eng.cast_spell(p1, plain)  # unkicked
        assert p1.mana_pool.total() == 0
        assert _price(eng, p1, later, kicked=1) == "{2}{R}{R}"  # still the first kicked spell

    def test_eluge_takes_a_blue_pip_off_first_then_generic_for_each_flooded_land(self):
        eng, p1 = _engine()
        _put(eng, "Eluge, the Shoreless Sea")
        divination = _put(eng, "Divination", zone=Zone.HAND)  # {2}{U}
        counterspell = _put(eng, "Counterspell", zone=Zone.HAND)  # {U}{U}
        creature = _put(eng, "Hill Giant", zone=Zone.HAND)
        assert _price(eng, p1, divination) == "{2}{U}"
        flooded = [_put(eng, "Island", tapped=True) for _ in range(3)]
        for land in flooded[:2]:
            land.counters["flood"] = 1
        assert _price(eng, p1, divination) == "{1}"  # {U} for the first land, {1} for the second
        assert eng.effective_cast_cost(p1, counterspell).resolved_value == 0  # both {U} pips go
        assert _price(eng, p1, creature) == "{3}{R}"  # not an instant or sorcery
        _cannot_cast(eng, p1, divination, None)  # {1} is still owed
        _cast_exact(eng, p1, divination, None, C=1)

    def test_eluge_discounts_only_the_first_instant_or_sorcery_each_turn(self):
        eng, p1 = _engine()
        _put(eng, "Eluge, the Shoreless Sea")
        land = _put(eng, "Island", tapped=True)
        land.counters["flood"] = 1
        first = _put(eng, "Divination", zone=Zone.HAND)
        second = _put(eng, "Divination", zone=Zone.HAND)
        _cast_exact(eng, p1, first, None, C=2)  # {2}{U} less {U}
        assert _price(eng, p1, second) == "{2}{U}"


class TestLifeAndStackCosts:
    def test_phyrexian_purge_costs_three_life_for_each_target(self):
        eng, p1 = _engine()
        spell = _put(eng, "Phyrexian Purge", zone=Zone.HAND)
        bears = [_put(eng, "Grizzly Bears", controller="p2") for _ in range(2)]
        mana = {"B": 1, "R": 1, "C": 2}
        life = p1.life
        _cast_exact(eng, p1, spell, bears, **mana)
        assert p1.life == life - 6  # two targets
        eng2, q1 = _engine()
        spell2 = _put(eng2, "Phyrexian Purge", zone=Zone.HAND)
        bear = _put(eng2, "Grizzly Bears", controller="p2")
        _cast_exact(eng2, q1, spell2, [bear], **mana)
        assert q1.life == 40 - 3

    def test_phyrexian_purge_cannot_be_cast_with_too_little_life(self):
        eng, p1 = _engine()
        spell = _put(eng, "Phyrexian Purge", zone=Zone.HAND)
        bears = [_put(eng, "Grizzly Bears", controller="p2") for _ in range(2)]
        p1.life = 5  # two targets need 6 life, one needs 3
        _cannot_cast(eng, p1, spell, bears, B=1, R=1, C=2)
        assert p1.life == 5
        _cast_exact(eng, p1, spell, bears[:1], B=1, R=1, C=2)  # one target: 3 life is payable
        assert p1.life == 2

    def test_kaervek_torch_taxes_spells_that_target_it_only_while_it_is_on_the_stack(self):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        torch = _put(eng, "Kaervek's Torch", zone=Zone.HAND)
        counter = _put(eng, "Counterspell", controller="p2", zone=Zone.HAND)  # {U}{U}, targets a spell
        other = _put(eng, "Counterspell", controller="p2", zone=Zone.HAND)
        assert _price(eng, p2, counter) == "{U}{U}"  # the Torch is not on the stack yet
        _pool(p1, R=1)
        eng.cast_spell(p1, torch, x=0, targets=[p2])
        assert torch.zone == Zone.STACK
        assert _price(eng, p2, counter, targets=[torch]) == "{2}{U}{U}"
        decoy = _on_stack(eng, "Lightning Bolt", caster="p1", R=1)
        assert _price(eng, p2, other, targets=[decoy]) == "{U}{U}"  # only spells that target the Torch itself
        _pool(p2, U=2)
        with pytest.raises(Exception):
            eng.cast_spell(p2, counter, targets=[torch])
        assert counter.zone != Zone.STACK and p2.mana_pool.total() == 2
        p2.mana_pool.empty()
        _cast_exact(eng, p2, counter, [torch], U=2, C=2)


class TestRhysticScrying:
    """RULE 118.12 / 608.2c: "Then if any player pays {2}, discard three cards." -- the payoff runs only when someone pays."""

    def _cast(self, opponent_mana):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        spell = _put(eng, "Rhystic Scrying", zone=Zone.HAND)
        _cast_exact(eng, p1, spell, None, U=2, C=2)
        if opponent_mana:
            _pool(p2, C=opponent_mana)
        eng.resolve_until_stable()
        eng.rules.resolve_top_of_stack()
        return eng, p1, p2

    def test_a_payment_makes_the_controller_discard_three_cards(self):
        eng, p1, p2 = self._cast(2)
        assert len(p1.hand) == 3  # the three drawn cards
        assert eng.state.pending_choice["kind"] == "all_decline_or" and eng.state.pending_choice["player_id"] == "p2"
        eng.resolve_pending_choice("pay")
        eng.resolve_until_stable()
        assert p2.mana_pool.total() == 0
        assert len(p1.hand) == 0 and len(p1.graveyard) == 4  # three discards + the spell itself

    def test_declining_keeps_the_cards_and_the_mana(self):
        eng, p1, p2 = self._cast(2)
        eng.resolve_pending_choice("decline")
        eng.resolve_until_stable()
        assert p2.mana_pool.total() == 2
        assert len(p1.hand) == 3 and len(p1.graveyard) == 1

    def test_nobody_who_can_pay_means_no_discard(self):
        eng, p1, p2 = self._cast(1)  # {1} cannot pay {2}
        assert eng.state.pending_choice is None
        assert len(p1.hand) == 3 and len(p1.graveyard) == 1


class TestRepercussion:
    """RULE 608.2h: the damaged creature died, so "that creature's controller" is the one it last had (the damage event's
    ``target_controller_id``, not the zone-change event's ``controller_id``)."""

    def test_lethal_damage_still_reaches_the_creatures_last_controller(self):
        eng, p1 = _engine()
        _put(eng, "Repercussion")
        victim = _put(eng, "Grizzly Bears", controller="p2")  # 2/2
        p2 = eng.state.player_by_id("p2")
        life = p2.life
        eng.rules.deal_damage(victim, 3, source=_put(eng, "Hill Giant"))
        _resolve(eng)
        assert victim.zone == Zone.GRAVEYARD
        assert p2.life == life - 3  # "that much damage" to its controller, even though it died

    def test_a_surviving_creature_hurts_its_controller_too(self):
        eng, p1 = _engine()
        _put(eng, "Repercussion")
        victim = _put(eng, "Hill Giant", controller="p2")  # 3/3
        p2 = eng.state.player_by_id("p2")
        life = p2.life
        eng.rules.deal_damage(victim, 1, source=_put(eng, "Hill Giant"))
        _resolve(eng)
        assert victim.zone == Zone.BATTLEFIELD and p2.life == life - 1


class TestBloodthornFlail:
    """RULE 702.6a: "Equip--Pay {3} or discard a card." -- the activator pays either one."""

    def _setup(self):
        eng, p1 = _engine()
        flail = _put(eng, "Bloodthorn Flail")
        bear = _put(eng, "Grizzly Bears")
        return eng, p1, flail, bear

    def test_it_is_two_equip_abilities_one_paid_with_mana_and_one_with_a_discard(self):
        eng, p1, flail, bear = self._setup()
        costs = [(str(a.cost.mana), a.cost.discard) for a in flail.activated_abilities]
        assert costs == [("ManaCost('{3}')", 0), ("ManaCost('')", 1)]

    def test_paying_three_attaches_without_a_discard(self):
        eng, p1, flail, bear = self._setup()
        card = _put(eng, "Hill Giant", zone=Zone.HAND)
        _pool(p1, C=3)
        eng.activate_ability(p1, flail, 0, targets=[bear])
        _resolve(eng)
        assert flail.attached_to == bear.instance_id and p1.mana_pool.total() == 0 and card.zone == Zone.HAND

    def test_discarding_a_card_attaches_without_mana(self):
        eng, p1, flail, bear = self._setup()
        card = _put(eng, "Hill Giant", zone=Zone.HAND)
        assert p1.mana_pool.total() == 0
        eng.activate_ability(p1, flail, 1, targets=[bear], discard_choices=[card.instance_id])
        _resolve(eng)
        assert flail.attached_to == bear.instance_id and card.zone == Zone.GRAVEYARD

    def test_with_no_card_to_discard_and_no_mana_it_cannot_be_activated(self):
        eng, p1, flail, bear = self._setup()
        assert not p1.hand and p1.mana_pool.total() == 0
        with pytest.raises(Exception):
            eng.activate_ability(p1, flail, 1, targets=[bear])
        with pytest.raises(Exception):
            eng.activate_ability(p1, flail, 0, targets=[bear])
        assert flail.attached_to is None


class TestSideEffectCards:
    """Cards the batch's shared grammar claimed without being on its list: each runs on a real engine."""

    def test_gavel_of_the_righteous_equips_for_three_or_by_removing_a_counter(self):
        eng, p1 = _engine()
        gavel = _put(eng, "Gavel of the Righteous")
        bear = _put(eng, "Grizzly Bears")
        assert [(str(a.cost.mana), a.cost.remove_counters) for a in gavel.activated_abilities] == [
            ("ManaCost('{3}')", None), ("ManaCost('')", ("*", 1))]
        with pytest.raises(Exception):  # no counter and no mana: neither payment is available
            eng.activate_ability(p1, gavel, 1, targets=[bear])
        assert gavel.attached_to is None
        gavel.counters["charge"] = 2
        eng.activate_ability(p1, gavel, 1, targets=[bear])
        _resolve(eng)
        assert gavel.attached_to == bear.instance_id and gavel.counters["charge"] == 1 and p1.mana_pool.total() == 0

    def test_frantic_firebolt_counts_instants_sorceries_and_adventure_cards_in_my_graveyard(self):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        spell = _put(eng, "Frantic Firebolt", zone=Zone.HAND)
        victim = _put(eng, "Colossus of Sardia", controller="p2")  # 9/9: survives, so the marked damage shows X
        _put(eng, "Lightning Bolt", zone=Zone.GRAVEYARD)
        _put(eng, "Divination", zone=Zone.GRAVEYARD)
        _put(eng, "Bonecrusher Giant", zone=Zone.GRAVEYARD)  # has an Adventure
        _put(eng, "Grizzly Bears", zone=Zone.GRAVEYARD)  # a creature card without one: not counted
        _put(eng, "Shock", controller="p2", zone=Zone.GRAVEYARD)  # not my graveyard
        _cast_exact(eng, p1, spell, [victim], R=1, C=2)
        _resolve(eng)
        assert victim.damage_marked == 5  # X = 2 + (Lightning Bolt, Divination, Bonecrusher Giant)

    def test_titanic_brawl_is_cheaper_only_when_the_target_has_a_counter(self):
        eng, p1 = _engine()
        spell = _put(eng, "Titanic Brawl", zone=Zone.HAND)
        plain = _put(eng, "Grizzly Bears")
        grown = _put(eng, "Grizzly Bears")
        grown.counters["+1/+1"] = 1
        enemy = _put(eng, "Hill Giant", controller="p2")
        assert _price(eng, p1, spell, [plain, enemy]) == "{1}{G}"
        assert _price(eng, p1, spell, [grown, enemy]) == "{G}"
        _cannot_cast(eng, p1, spell, [plain, enemy], G=1)
        _cast_exact(eng, p1, spell, [grown, enemy], G=1)


class TestColouredReductionsSpill:
    """RULE 118.7b/c: "{U} less" takes the blue pips and the excess (or all of it, with no blue pip) comes off the generic
    part; only "This effect reduces only the amount of colored mana you pay" keeps the colour-only reading."""

    def test_a_reduction_by_a_colour_the_cost_lacks_reduces_generic_118_7b(self):
        eng, p1 = _engine()
        _put(eng, "Eluge, the Shoreless Sea")
        for _ in range(2):
            _put(eng, "Island", tapped=True).counters["flood"] = 1
        lava_axe = _put(eng, "Lava Axe", zone=Zone.HAND)  # {4}{R}: no blue pip at all
        p2 = eng.state.player_by_id("p2")
        assert _price(eng, p1, lava_axe, [p2]) == "{2}{R}"
        _cannot_cast(eng, p1, lava_axe, [p2], R=1, C=1)
        _cast_exact(eng, p1, lava_axe, [p2], R=1, C=2)

    def test_the_excess_over_the_colour_reduces_generic_118_7c(self):
        eng, p1 = _engine()
        _put(eng, "Eluge, the Shoreless Sea")
        for _ in range(2):
            _put(eng, "Island", tapped=True).counters["flood"] = 1
        divination = _put(eng, "Divination", zone=Zone.HAND)  # {2}{U}: {U}, then the second unit off the generic
        assert _price(eng, p1, divination) == "{1}"
        _put(eng, "Island", tapped=True).counters["flood"] = 1
        assert _price(eng, p1, divination) == "{0}" or eng.effective_cast_cost(p1, divination).resolved_value == 0
        _cast_exact(eng, p1, divination, None)  # a {0} cost still has to be cast, and pays nothing

    def test_a_spells_own_coloured_reduction_spills_too(self):
        from mtg_analyzer.game.binding.core import bind_from_catalogue
        from mtg_analyzer.models.cards.card import Card
        from mtg_analyzer.models.game.game_object import GameObject

        eng, p1 = _engine()
        card = Card(id="Test Wave", name="Test Wave", type_line="Sorcery", mana_cost_string="{3}{R}{U}",
                    oracle_text="This spell costs {U} less to cast for each Island you control.")
        spell = GameObject(card, owner_id="p1", zone=Zone.HAND)
        bind_from_catalogue(spell)
        p1.add_to_zone(spell, Zone.HAND)
        assert _price(eng, p1, spell) == "{3}{R}{U}"
        _put(eng, "Island")
        assert _price(eng, p1, spell) == "{3}{R}"  # the {U} pip
        _put(eng, "Island")
        assert _price(eng, p1, spell) == "{2}{R}"  # 118.7c: the excess comes off the generic part
        for _ in range(3):
            _put(eng, "Island")
        assert _price(eng, p1, spell) == "{R}"

    def test_a_coloured_ability_reduction_spills_too(self):
        import dataclasses

        from mtg_analyzer.models.mana.mana_cost import ManaCost

        eng, p1 = _engine()
        crown = _put(eng, "Hylda's Crown of Winter")
        base = crown.activated_abilities[0].cost
        for dynamic, mana, expected in (
            ({"colored": {"U": 1}, "generic_per": 0}, "{2}{U}{U}", "{2}{U}"),   # a {U} pip comes off
            ({"colored": {"U": 1}, "generic_per": 0}, "{3}{R}", "{2}{R}"),      # 118.7b: no {U}: one generic
            ({"colored": {"U": 3}, "generic_per": 0}, "{2}{U}{U}", "{1}"),      # 118.7c: {U}{U}, then one generic
        ):
            cost = dataclasses.replace(base, mana=ManaCost.parse(mana), dynamic_reduction=dynamic)
            charged = eng._reduced_activation_mana(crown, cost.mana, cost, targets=None, activating_player_id="p1")
            assert charged.render() == expected, (dynamic, mana)

    def test_edgewalker_reduces_only_the_coloured_mana(self):
        eng, p1 = _engine()
        _put(eng, "Edgewalker")
        # "Cleric spells cost {W}{B} less. This effect reduces only the amount of colored mana you pay."
        matron = _put(eng, "Abbey Matron", zone=Zone.HAND)  # {2}{W}, a Cleric
        assert _price(eng, p1, matron) == "{2}"  # {W} off; the {B} has nothing to take and must not touch the {2}
        _cannot_cast(eng, p1, matron, None, C=1)
        _cast_exact(eng, p1, matron, None, C=2)
        bear = _put(eng, "Grizzly Bears", zone=Zone.HAND)  # not a Cleric
        assert _price(eng, p1, bear) == "{1}{G}"

    def test_morophon_does_not_spill_into_generic_either(self):
        eng, p1 = _engine()
        morophon = _put(eng, "Morophon, the Boundless")
        morophon.chosen_type = "Cleric"
        spell = _put(eng, "Abbey Matron", zone=Zone.HAND)  # {2}{W}: five coloured pips named, only the {W} is there
        assert _price(eng, p1, spell) == "{2}"


class TestReductionsReachTheTotalCost:
    """RULE 601.2f: the mana cost, plus the additional costs and increases, minus the reductions, then the floors."""

    def test_vine_gecko_discounts_the_generic_mana_of_the_kicker(self):
        eng, p1 = _engine()
        _put(eng, "Vine Gecko")
        bolt = _put(eng, "Burst Lightning", zone=Zone.HAND)  # {R}, kicker {4}
        p2 = eng.state.player_by_id("p2")
        assert _price(eng, p1, bolt) == "{R}"
        assert eng.effective_cast_cost(p1, bolt, kicked=1).resolved_value == 4  # {R} + {4} - {1}
        assert _price(eng, p1, bolt, kicked=1) == "{R}{3}"
        _pool(p1, R=1, C=2)
        with pytest.raises(Exception):
            eng.cast_spell(p1, bolt, targets=[p2], kicked=1)
        assert bolt.zone != Zone.STACK
        _pool(p1, R=1, C=3)
        eng.cast_spell(p1, bolt, targets=[p2], kicked=1)
        assert bolt.zone == Zone.STACK and p1.mana_pool.total() == 0

    def test_goblin_electromancer_discounts_a_kicked_spell(self):
        eng, p1 = _engine()
        _put(eng, "Goblin Electromancer")
        bolt = _put(eng, "Burst Lightning", zone=Zone.HAND)
        assert _price(eng, p1, bolt) == "{R}"  # nothing generic to take from the unkicked cost
        assert _price(eng, p1, bolt, kicked=1) == "{R}{3}"
        _pool(p1, R=1, C=3)
        eng.cast_spell(p1, bolt, targets=[eng.state.player_by_id("p2")], kicked=1)
        assert bolt.zone == Zone.STACK and p1.mana_pool.total() == 0

    def test_a_kicked_spell_without_a_discount_is_unchanged(self):
        eng, p1 = _engine()
        bolt = _put(eng, "Burst Lightning", zone=Zone.HAND)
        assert _price(eng, p1, bolt, kicked=1) == "{R}{4}"
        _pool(p1, R=1, C=3)
        with pytest.raises(Exception):
            eng.cast_spell(p1, bolt, targets=[eng.state.player_by_id("p2")], kicked=1)
        _pool(p1, R=1, C=4)
        eng.cast_spell(p1, bolt, targets=[eng.state.player_by_id("p2")], kicked=1)
        assert bolt.zone == Zone.STACK and p1.mana_pool.total() == 0

    def test_buyback_is_reduced_with_the_rest(self):
        eng, p1 = _engine()
        _put(eng, "Goblin Electromancer")
        _put(eng, "Baral, Chief of Compliance")
        capsize = _put(eng, "Capsize", zone=Zone.HAND)  # {1}{U}{U}, buyback {3}
        target = _put(eng, "Grizzly Bears", controller="p2")
        assert _price(eng, p1, capsize) == "{U}{U}"  # {1} + {1} less: the second has no generic left
        assert _price(eng, p1, capsize, buyback=True) == "{U}{U}{2}"  # {1}{U}{U} + {3} - {1} - {1}
        _pool(p1, U=2, C=1)
        with pytest.raises(Exception):
            eng.cast_spell(p1, capsize, targets=[target], buyback=True)
        _pool(p1, U=2, C=2)
        eng.cast_spell(p1, capsize, targets=[target], buyback=True)
        assert capsize.zone == Zone.STACK and p1.mana_pool.total() == 0

    def test_a_commander_tax_is_discounted_with_the_rest(self):
        eng, p1 = _engine()
        _put(eng, "Ruby Medallion")  # red spells cost {1} less
        commander = _put(eng, "Mogg Fanatic", zone=Zone.COMMAND)  # {R}
        commander.is_commander = True
        assert _price(eng, p1, commander) == "{R}"
        p1.commander_casts[commander.instance_id] = 1  # {2} tax
        assert _price(eng, p1, commander) == "{1}{R}"
        _cannot_cast(eng, p1, commander, None, R=1)
        _cast_exact(eng, p1, commander, None, R=1, C=1)

    def test_trinisphere_comes_after_the_reduction_and_the_kicker(self):
        eng, p1 = _engine()
        _put(eng, "Trinisphere")
        bolt = _put(eng, "Burst Lightning", zone=Zone.HAND)
        assert _price(eng, p1, bolt) == "{2}{R}"  # {R} is raised to three mana
        assert eng.effective_cast_cost(p1, bolt, kicked=1).resolved_value == 5  # the kicker already makes five
        _put(eng, "Goblin Electromancer")
        divination = _put(eng, "Divination", zone=Zone.HAND)  # {2}{U}
        assert eng.effective_cast_cost(p1, divination).resolved_value == 3  # {1}{U}, floored back to three
        assert eng.effective_cast_cost(p1, bolt, kicked=1).resolved_value == 4  # {R}{4} - {1}: over the floor, so unchanged by it

    def test_an_evoked_commander_pays_its_tax(self):
        eng, p1 = _engine()
        shriekmaw = _put(eng, "Shriekmaw", zone=Zone.COMMAND)  # evoke {1}{B}
        shriekmaw.is_commander = True
        assert eng.effective_cast_cost(p1, shriekmaw, evoke=True).resolved_value == 2
        p1.commander_casts[shriekmaw.instance_id] = 1
        assert eng.effective_cast_cost(p1, shriekmaw, evoke=True).resolved_value == 4  # {1}{B} + {2} tax


class TestVodalianWarMachine:
    """RULE 602.2b / 400.7: the Merfolk tapped this turn to pay for the Machine's abilities are destroyed when it dies."""

    def _setup(self):
        eng, p1 = _engine()
        machine = _put(eng, "Vodalian War Machine")
        paid = _put(eng, "Coral Merfolk")
        idle = _put(eng, "Coral Merfolk")
        elsewhere = _put(eng, "Coral Merfolk")
        return eng, p1, machine, paid, idle, elsewhere

    def test_only_the_merfolk_tapped_to_pay_for_its_abilities_are_destroyed(self):
        eng, p1, machine, paid, idle, elsewhere = self._setup()
        elsewhere.tapped = True  # tapped, but not to pay for the Machine
        eng.activate_ability(p1, machine, 1, tap_choices=[paid.instance_id])  # +2/+1
        _resolve(eng)
        assert paid.tapped and machine.power == 2  # 0/6 with +2/+1
        eng.rules.destroy(machine)
        _resolve(eng)
        assert machine.zone == Zone.GRAVEYARD and paid.zone == Zone.GRAVEYARD
        assert idle.zone == Zone.BATTLEFIELD and elsewhere.zone == Zone.BATTLEFIELD

    def test_both_abilities_count_and_a_merfolk_that_left_and_returned_is_a_new_object(self):
        eng, p1, machine, paid, idle, elsewhere = self._setup()
        eng.activate_ability(p1, machine, 0, tap_choices=[paid.instance_id])  # may attack
        _resolve(eng)
        eng.activate_ability(p1, machine, 1, tap_choices=[idle.instance_id])
        _resolve(eng)
        eng.rules.blink(paid)  # RULE 400.7: the creature that comes back is a new object
        eng.rules.destroy(machine)
        _resolve(eng)
        assert idle.zone == Zone.GRAVEYARD
        assert paid.zone == Zone.BATTLEFIELD  # RULE 400.7: not the object that was tapped
        assert elsewhere.zone == Zone.BATTLEFIELD

    def test_what_was_tapped_last_turn_is_forgotten(self):
        eng, p1, machine, paid, idle, elsewhere = self._setup()
        eng.activate_ability(p1, machine, 1, tap_choices=[paid.instance_id])
        _resolve(eng)
        assert eng.state.tapped_to_pay_this_turn
        turn = eng.state.internal_turn.number
        while eng.state.internal_turn.number == turn:
            eng.advance_step()
        assert not eng.state.tapped_to_pay_this_turn
        eng.rules.destroy(machine)
        _resolve(eng)
        assert machine.zone == Zone.GRAVEYARD and paid.zone == Zone.BATTLEFIELD

    def test_a_machine_that_was_never_paid_for_destroys_nothing(self):
        eng, p1, machine, paid, idle, elsewhere = self._setup()
        eng.rules.destroy(machine)
        _resolve(eng)
        assert machine.zone == Zone.GRAVEYARD
        assert all(m.zone == Zone.BATTLEFIELD for m in (paid, idle, elsewhere))


class TestNotOfThisWorld:
    """RULE 601.2c / 601.2f: the discount asks what the targeted spell or ability itself targets."""

    def _board(self):
        eng, p1 = _engine()
        giant = _put(eng, "Colossus of Sardia")  # a 9/9 creature I control
        small = _put(eng, "Grizzly Bears")
        notw = _put(eng, "Not of This World", zone=Zone.HAND)
        return eng, p1, giant, small, notw

    def _bolt_at(self, eng, target, controller="p2"):
        spell = _put(eng, "Lightning Bolt", controller=controller, zone=Zone.HAND)
        player = eng.state.player_by_id(controller)
        _pool(player, R=1)
        eng.cast_spell(player, spell, targets=[target])
        assert spell.zone == Zone.STACK
        return spell

    def test_the_card_is_modeled(self):
        assert parse_oracle(_card("Not of This World")).modeled is True

    def test_a_spell_that_targets_my_power_seven_creature_makes_it_free(self):
        eng, p1, giant, small, notw = self._board()
        bolt = self._bolt_at(eng, giant)
        assert _price(eng, p1, notw, [bolt]) == "{0}" or eng.effective_cast_cost(p1, notw, targets=[bolt]).resolved_value == 0
        _cast_exact(eng, p1, notw, [bolt])
        _resolve(eng)
        assert bolt.zone == Zone.GRAVEYARD  # countered

    def test_a_spell_that_targets_a_small_creature_does_not(self):
        eng, p1, giant, small, notw = self._board()
        bolt = self._bolt_at(eng, small)
        assert eng.effective_cast_cost(p1, notw, targets=[bolt]).resolved_value == 7
        _cannot_cast(eng, p1, notw, [bolt], C=6)
        _cast_exact(eng, p1, notw, [bolt], C=7)

    def test_a_spell_that_targets_the_opponents_big_creature_or_a_player_does_not(self):
        eng, p1, giant, small, notw = self._board()
        foe = _put(eng, "Colossus of Sardia", controller="p2")
        assert eng.effective_cast_cost(p1, notw, targets=[self._bolt_at(eng, foe)]).resolved_value == 7  # not mine
        assert eng.effective_cast_cost(p1, notw, targets=[self._bolt_at(eng, p1)]).resolved_value == 7  # a player

    def test_an_ability_that_targets_my_power_seven_creature_counts_too(self):
        eng, p1, giant, small, notw = self._board()
        sorcerer = _put(eng, "Prodigal Sorcerer", controller="p2")
        p2 = eng.state.player_by_id("p2")
        eng.activate_ability(p2, sorcerer, 0, targets=[giant])
        item = eng.state.stack[-1]
        assert item.kind == "ability"
        assert eng.effective_cast_cost(p1, notw, targets=[item]).resolved_value == 0
        _cast_exact(eng, p1, notw, [item])
        _resolve(eng)
        assert giant.damage_marked == 0  # the ability was countered

    def test_the_offer_before_a_target_is_chosen_shows_the_best_case(self):
        eng, p1, giant, small, notw = self._board()
        assert eng.effective_cast_cost(p1, notw).resolved_value == 0


class TestDrought:
    """RULE 601.2b / 601.2f: every spell and activated ability costs one more "sacrifice a Swamp" per black symbol."""

    def _board(self, swamps=3):
        eng, p1 = _engine()
        _put(eng, "Drought")
        lands = [_put(eng, "Swamp", tapped=True) for _ in range(swamps)]
        return eng, p1, lands

    def test_the_card_is_modeled(self):
        assert parse_oracle(_card("Drought")).modeled is True

    def test_a_spell_with_one_black_symbol_sacrifices_one_swamp_of_the_casters_choice(self):
        eng, p1, swamps = self._board()
        doom = _put(eng, "Doom Blade", zone=Zone.HAND)  # {1}{B}
        foe = _put(eng, "Grizzly Bears", controller="p2")
        _pool(p1, B=1, C=1)
        eng.cast_spell(p1, doom, targets=[foe], sacrifice_choices=[swamps[1].instance_id])
        assert doom.zone == Zone.STACK and p1.mana_pool.total() == 0
        assert [s.zone for s in swamps] == [Zone.BATTLEFIELD, Zone.GRAVEYARD, Zone.BATTLEFIELD]

    def test_a_spell_with_two_black_symbols_sacrifices_two_swamps(self):
        eng, p1, swamps = self._board()
        nighthawk = _put(eng, "Vampire Nighthawk", zone=Zone.HAND)  # {1}{B}{B}
        _pool(p1, B=2, C=1)
        eng.cast_spell(p1, nighthawk, sacrifice_choices=[swamps[0].instance_id, swamps[2].instance_id])
        assert nighthawk.zone == Zone.STACK
        assert [s.zone for s in swamps] == [Zone.GRAVEYARD, Zone.BATTLEFIELD, Zone.GRAVEYARD]

    def test_a_spell_cannot_be_cast_without_enough_swamps_and_nothing_is_paid_then(self):
        eng, p1, swamps = self._board(swamps=1)
        nighthawk = _put(eng, "Vampire Nighthawk", zone=Zone.HAND)
        _cannot_cast(eng, p1, nighthawk, None, B=2, C=1)
        assert swamps[0].zone == Zone.BATTLEFIELD
        eng2, q1 = _engine()
        _put(eng2, "Drought")
        doom = _put(eng2, "Doom Blade", zone=Zone.HAND)
        foe = _put(eng2, "Grizzly Bears", controller="p2")
        _cannot_cast(eng2, q1, doom, [foe], B=1, C=1)  # no Swamp at all

    def test_a_spell_without_a_black_symbol_is_untouched(self):
        eng, p1, swamps = self._board(swamps=0)
        bolt = _put(eng, "Lightning Bolt", zone=Zone.HAND)
        _cast_exact(eng, p1, bolt, [eng.state.player_by_id("p2")], R=1)

    def test_the_offer_shows_the_cost_and_locks_when_it_cannot_be_paid(self):
        eng, p1, swamps = self._board(swamps=1)
        doom = _put(eng, "Doom Blade", zone=Zone.HAND)
        _put(eng, "Grizzly Bears", controller="p2")
        _pool(p1, B=1, C=1)
        [offer] = [a for a in eng.legal_actions(p1) if a.get("type") == "cast_spell" and a.get("instance_id") == doom.instance_id]
        assert offer.get("additional_cost_label") and not offer.get("locked")
        eng.rules.exile(swamps[0])  # no Swamp left to sacrifice
        offers = [a for a in eng.legal_actions(p1) if a.get("type") == "cast_spell" and a.get("instance_id") == doom.instance_id]
        assert not offers or all(o.get("locked") for o in offers)

    def test_it_adds_to_the_spells_own_sacrifice_cost(self):
        eng, p1, swamps = self._board(swamps=2)
        rites = _put(eng, "Village Rites", zone=Zone.HAND)  # {B}: sacrifice a creature, draw two
        fodder = _put(eng, "Grizzly Bears")
        _pool(p1, B=1)
        eng.cast_spell(p1, rites, sacrifice_choice=fodder.instance_id, sacrifice_choices=[swamps[0].instance_id])
        assert rites.zone == Zone.STACK and fodder.zone == Zone.GRAVEYARD and swamps[0].zone == Zone.GRAVEYARD
        assert swamps[1].zone == Zone.BATTLEFIELD

    def test_an_activated_ability_with_a_black_symbol_sacrifices_a_swamp(self):
        eng, p1, swamps = self._board()
        shade = _put(eng, "Dread Shade")  # {B}: +1/+1 until end of turn
        _pool(p1, B=1)
        eng.activate_ability(p1, shade, 0, sacrifice_choice=swamps[2].instance_id)
        _resolve(eng)
        assert swamps[2].zone == Zone.GRAVEYARD and swamps[0].zone == Zone.BATTLEFIELD
        assert p1.mana_pool.total() == 0 and shade.power == 4

    def test_an_activated_ability_with_no_black_symbol_or_no_swamp_is_unaffected_or_refused(self):
        eng, p1, swamps = self._board(swamps=0)
        sorcerer = _put(eng, "Prodigal Sorcerer")
        eng.activate_ability(p1, sorcerer, 0, targets=[eng.state.player_by_id("p2")])  # {T}: no black symbol
        _resolve(eng)
        shade = _put(eng, "Dread Shade")
        _pool(p1, B=1)
        with pytest.raises(Exception):
            eng.activate_ability(p1, shade, 0)  # {B} needs a Swamp to sacrifice and there is none
        assert shade.power == 3

    def test_every_black_symbol_of_an_ability_counts(self):
        from mtg_analyzer.game import continuous
        from mtg_analyzer.game.costs import parse_activation_cost

        eng, p1, swamps = self._board()
        shade = _put(eng, "Dread Shade")
        two = parse_activation_cost("{1}{B}{B}")
        assert continuous.additional_activation_costs(eng.state, shade, cost=two) == [{"sacrifice": "swamp", "count": 2}]
        none = parse_activation_cost("{2}")
        assert continuous.additional_activation_costs(eng.state, shade, cost=none) == []

    def test_an_ability_with_two_black_symbols_sacrifices_two_swamps(self):
        eng, p1, swamps = self._board()
        knight = _put(eng, "Knight of Stromgald")  # {B}{B}: +1/+0 until end of turn (its second activated ability)
        _pool(p1, B=2)
        [offer] = [a for a in eng.legal_actions(p1)
                   if a.get("type") == "activate_ability" and a.get("instance_id") == knight.instance_id
                   and a.get("ability_index") == 1]
        assert len(offer["sacrifice_cost"]["slots"]) == 2  # the board picks one Swamp per slot
        eng.activate_ability(p1, knight, 1, tap_choices=[swamps[0].instance_id, swamps[1].instance_id])
        _resolve(eng)
        assert [s.zone for s in swamps] == [Zone.GRAVEYARD, Zone.GRAVEYARD, Zone.BATTLEFIELD]
        assert p1.mana_pool.total() == 0 and knight.power == 3

    def test_without_drought_nothing_is_added(self):
        eng, p1 = _engine()
        swamp = _put(eng, "Swamp", tapped=True)
        doom = _put(eng, "Doom Blade", zone=Zone.HAND)
        foe = _put(eng, "Grizzly Bears", controller="p2")
        _cast_exact(eng, p1, doom, [foe], B=1, C=1)
        assert swamp.zone == Zone.BATTLEFIELD
