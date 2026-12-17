"""PAR-339 batch 5 -- "<effect> unless <player> pays <cost>" (RULE 118.12, 608.2b, 601.2c, 101.4).

One composition: an effect body plus an "unless" payment slot. The payer is the controller of the object the body acts on
(an announced target, the object a trigger or an iteration names, the object an earlier clause chose), "you", or "any
player" (asked in turn order, one payment ends it). Every card runs real oracle text on a real `GameEngine`; each payer
kind is shown paid, declined and unable to pay, with the exact mana left behind, and pools are emptied first so leftover
mana cannot make a test pass.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.card_registry import is_card_covered, is_registered
from mtg_analyzer.game.control import gain_control
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.parser.oracle.segmenter import parse_effect_body
from mtg_analyzer.services.game_session import GameRefusal, GameSession, MULTIPLAYER
from tests.test_par339_additional_cast_costs import _card, _engine, _put

CARDS = (
    "Cut the Tethers", "Erratic Portal", "Goblin Flotilla", "Icy Prison", "Nakaya Shade", "Plague Fiend",
    "Rhystic Deluge", "Rhystic Shield", "Vaporous Djinn", "Warping Wurm", "Wild Might", "Withdraw",
)

#: The pending-choice kinds the two payment nodes open.
SINGLE_PAYER = "pay_cost_then"
ANY_PLAYER = "all_decline_or"


@pytest.mark.parametrize("name", [n for n in CARDS if n != "Goblin Flotilla"])
def test_every_parsed_card_is_modeled(name):
    assert parse_oracle(_card(name)).modeled is True


def test_goblin_flotilla_is_hand_authored():
    # One shape, one card: the "unless" gates a grant that only this card prints (RULE 118.12 + 603.7).
    assert is_card_covered(_card("Goblin Flotilla")) and is_registered("Goblin Flotilla")


# --- helpers ---------------------------------------------------------------------------------------------------------


def _empty(eng):
    """RULE 106.4: nothing carries over -- every pool starts empty so only the mana a test adds can pay."""
    for player in eng.state.players:
        player.mana_pool.empty()
        assert player.mana_pool.total() == 0


def _fund(player, **mana):
    for colour, amount in mana.items():
        player.mana_pool.add("C" if colour == "generic" else colour, amount)


def _prompt(eng):
    pending = eng.state.pending_choice
    return None if pending is None else (pending["kind"], pending["player_id"])


def _settle(eng):
    """Resolve the stack until empty or until a player has a choice to make."""
    for _ in range(40):
        eng.resolve_until_stable()
        if eng.state.pending_choice or not eng.state.stack:
            return
        eng.rules.resolve_top_of_stack()


def _answer(eng, option):
    eng.resolve_pending_choice(option)
    _settle(eng)


def _cast(eng, player, name, targets, **mana):
    spell = _put(eng, name, controller=player.id, zone=Zone.HAND)
    _fund(player, **mana)
    eng.cast_spell(player, spell, targets=targets)
    _settle(eng)
    return spell


def _activate(eng, player, source, targets=None, index=0):
    eng.activate_ability(player, source, index, targets=targets)
    _settle(eng)


def _upkeep(eng, active="p1"):
    eng.state.active_player_index = 0 if active == "p1" else 1
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep", phase="beginning"))
    eng.rules.put_triggers_on_stack()
    _settle(eng)


def _bears(eng, controller):
    return _put(eng, "Grizzly Bears", controller=controller)


def _players(eng):
    return eng.state.player_by_id("p1"), eng.state.player_by_id("p2")


# --- the parser shape -------------------------------------------------------------------------------------------------


class TestShape:
    def test_a_targeted_body_announces_its_target_and_names_the_targets_controller(self):
        (spec,) = parse_effect_body("tap target creature unless its controller pays {1}")
        assert spec.type == "pay_cost_then"
        assert spec.params["payer"] == "target_controller" and spec.params["unless"] is True
        assert spec.params["effects"] == [] and spec.params["else_effects"][0]["type"] == "tap"

    def test_you_is_the_controller_and_needs_no_payer(self):
        (spec,) = parse_effect_body("~ phases out unless you pay {u}{u}")
        assert spec.type == "pay_cost_then" and "payer" not in spec.params and "unless" not in spec.params

    def test_any_player_is_the_sweep_node(self):
        (spec,) = parse_effect_body("sacrifice ~ unless any player pays {3}")
        assert spec.type == "all_players_decline_or" and spec.params["cost"] == "{3}"

    def test_the_unconditional_sentence_stays_unconditional(self):
        first, second = parse_effect_body(
            "target creature gets +1/+1 until end of turn. that creature gets an additional +4/+4 until end of turn "
            "unless any player pays {2}")
        assert first.type == "pump" and first.params["power"] == 1
        assert second.type == "all_players_decline_or"
        assert second.params["effects"][0]["params"]["power"] == 4

    def test_an_x_cost_or_a_player_target_stays_unclaimed(self):
        # {X} needs an announcement, and a player target is paid by that player directly (a different node).
        assert parse_effect_body("tap target creature unless its controller pays {x}") is None
        assert parse_effect_body("~ deals 2 damage to target player unless that player pays {1}") is None


# --- single payer: the controller of the targeted object (Erratic Portal, Rhystic Deluge, Withdraw) -----------------------


class TestTargetControllerPays:
    def _portal(self, victim_controller="p2"):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        portal = _put(eng, "Erratic Portal")
        victim = _bears(eng, victim_controller)
        _empty(eng)
        return eng, p1, p2, portal, victim

    def test_paid_with_exactly_the_mana_asked_keeps_the_creature(self):
        eng, p1, p2, portal, victim = self._portal()
        _fund(p1, generic=1)  # the activation's {1}
        _fund(p2, generic=1)
        _activate(eng, p1, portal, [victim])
        assert _prompt(eng) == (SINGLE_PAYER, "p2")  # its controller is asked, not the activator
        _answer(eng, "pay")
        assert victim.zone == Zone.BATTLEFIELD
        assert p2.mana_pool.total() == 0 and p1.mana_pool.total() == 0  # exactly {1} was taken

    def test_extra_mana_is_left_in_the_pool(self):
        eng, p1, p2, portal, victim = self._portal()
        _fund(p1, generic=1)
        _fund(p2, generic=3)
        _activate(eng, p1, portal, [victim])
        _answer(eng, "pay")
        assert victim.zone == Zone.BATTLEFIELD and p2.mana_pool.total() == 2

    def test_declined_returns_it_and_keeps_the_mana(self):
        eng, p1, p2, portal, victim = self._portal()
        _fund(p1, generic=1)
        _fund(p2, generic=1)
        _activate(eng, p1, portal, [victim])
        _answer(eng, "decline")
        assert victim.zone == Zone.HAND and p2.mana_pool.total() == 1

    def test_unable_to_pay_is_not_asked_and_the_effect_happens(self):
        eng, p1, p2, portal, victim = self._portal()
        _fund(p1, generic=1)
        _activate(eng, p1, portal, [victim])
        assert _prompt(eng) is None and victim.zone == Zone.HAND

    def test_the_activators_own_creature_asks_the_activator(self):
        eng, p1, p2, portal, victim = self._portal(victim_controller="p1")
        _fund(p1, generic=2)  # {1} to activate, {1} left to pay with
        _fund(p2, generic=5)  # the opponent's mana is irrelevant
        _activate(eng, p1, portal, [victim])
        assert _prompt(eng) == (SINGLE_PAYER, "p1")
        _answer(eng, "pay")
        assert victim.zone == Zone.BATTLEFIELD and p1.mana_pool.total() == 0 and p2.mana_pool.total() == 5

    def test_a_target_that_became_illegal_asks_nobody(self):
        eng, p1, p2, portal, victim = self._portal()
        _fund(p1, generic=1)
        _fund(p2, generic=1)
        eng.activate_ability(p1, portal, 0, targets=[victim])
        eng.rules.put_into_graveyard(victim)  # in response: the only target is gone (RULE 608.2b)
        _settle(eng)
        assert _prompt(eng) is None and p2.mana_pool.total() == 1

    def test_a_hexproof_creature_cannot_be_chosen_at_all(self):
        eng, p1, p2, portal, victim = self._portal()
        shade = _put(eng, "Gladecover Scout", controller="p2")  # hexproof
        _fund(p1, generic=1)
        with pytest.raises(Exception):
            eng.activate_ability(p1, portal, 0, targets=[shade])

    def test_rhystic_deluge_taps_unless_its_controller_pays(self):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        deluge = _put(eng, "Rhystic Deluge")
        victim = _bears(eng, "p2")
        for pays, expected in ((True, False), (False, True)):
            _empty(eng)
            victim.tapped = False
            _fund(p1, U=1)
            _fund(p2, generic=1)
            _activate(eng, p1, deluge, [victim])
            assert _prompt(eng) == (SINGLE_PAYER, "p2")
            _answer(eng, "pay" if pays else "decline")
            assert victim.tapped is expected
            assert p2.mana_pool.total() == (0 if pays else 1)

    def test_rhystic_deluge_unable_to_pay_taps_without_asking(self):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        deluge = _put(eng, "Rhystic Deluge")
        victim = _bears(eng, "p2")
        _empty(eng)
        _fund(p1, U=1)
        _activate(eng, p1, deluge, [victim])
        assert _prompt(eng) is None and victim.tapped


class TestWithdraw:
    def _setup(self, mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        first, second = _bears(eng, "p2"), _bears(eng, "p2")
        _empty(eng)
        _fund(p2, generic=mana)
        _cast(eng, p1, "Withdraw", [first, second], U=2)
        return eng, p1, p2, first, second

    def test_the_first_target_always_returns_and_the_second_is_paid_for(self):
        eng, p1, p2, first, second = self._setup(1)
        assert first.zone == Zone.HAND  # the first sentence is unconditional
        assert _prompt(eng) == (SINGLE_PAYER, "p2")
        _answer(eng, "pay")
        assert second.zone == Zone.BATTLEFIELD and p2.mana_pool.total() == 0

    def test_declined_returns_the_second_too(self):
        eng, p1, p2, first, second = self._setup(1)
        _answer(eng, "decline")
        assert first.zone == second.zone == Zone.HAND and p2.mana_pool.total() == 1

    def test_unable_to_pay_returns_both_without_asking(self):
        eng, p1, p2, first, second = self._setup(0)
        assert _prompt(eng) is None and first.zone == second.zone == Zone.HAND

    def test_each_target_belongs_to_its_own_controller(self):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        mine, theirs = _bears(eng, "p1"), _bears(eng, "p2")
        _empty(eng)
        _fund(p1, generic=1)
        _cast(eng, p1, "Withdraw", [theirs, mine], U=2)
        assert theirs.zone == Zone.HAND
        assert _prompt(eng) == (SINGLE_PAYER, "p1")  # the second target is the caster's own creature
        _answer(eng, "pay")
        assert mine.zone == Zone.BATTLEFIELD and p1.mana_pool.total() == 0

    def test_an_illegal_second_target_asks_nobody_and_the_first_still_returns(self):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        first, second = _bears(eng, "p2"), _bears(eng, "p2")
        _empty(eng)
        _fund(p2, generic=1)
        spell = _put(eng, "Withdraw", controller="p1", zone=Zone.HAND)
        _fund(p1, U=2)
        eng.cast_spell(p1, spell, targets=[first, second])
        eng.rules.put_into_graveyard(second)
        _settle(eng)
        assert first.zone == Zone.HAND and _prompt(eng) is None and p2.mana_pool.total() == 1


# --- single payer: the object a trigger names (Plague Fiend) ------------------------------------------------------------


class TestTriggerObjectControllerPays:
    def _fight(self, mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        fiend = _put(eng, "Plague Fiend")
        victim = _put(eng, "Grizzly Bears", controller="p2")
        victim.toughness_boost = 0
        _empty(eng)
        while eng.state.current_step != "declare_attackers":
            eng.advance_step()
        eng.declare_attackers(p1, [fiend])
        eng.advance_step()
        eng.declare_blockers(p2, [{"blocker": victim, "attacker": fiend}])
        _empty(eng)  # pools empty between steps (RULE 500.4): fund only now, as combat damage is about to be dealt
        _fund(p2, generic=mana)
        eng.rules.deal_combat_damage([(victim, 1, fiend)])  # RULE 510.2: the fiend hurts the creature blocking it
        _settle(eng)
        return eng, p1, p2, fiend, victim

    def test_the_damaged_creatures_controller_is_asked(self):
        eng, p1, p2, fiend, victim = self._fight(2)
        assert _prompt(eng) == (SINGLE_PAYER, "p2")

    def test_paid_exactly_keeps_the_creature(self):
        eng, p1, p2, fiend, victim = self._fight(2)
        _answer(eng, "pay")
        eng.rules.check_state_based_actions()
        assert victim.zone == Zone.BATTLEFIELD and p2.mana_pool.total() == 0

    def test_declined_destroys_it(self):
        eng, p1, p2, fiend, victim = self._fight(2)
        _answer(eng, "decline")
        assert victim.zone == Zone.GRAVEYARD and p2.mana_pool.total() == 2

    def test_one_mana_short_cannot_pay_and_is_not_asked(self):
        eng, p1, p2, fiend, victim = self._fight(1)
        assert _prompt(eng) is None and victim.zone == Zone.GRAVEYARD and p2.mana_pool.total() == 1


# --- single payer: for each (Cut the Tethers) ---------------------------------------------------------------------------


class TestCutTheTethers:
    """RULE 608.2c / 101.4: "for each Spirit ... unless that player pays {3}" is one separate question per Spirit, asked of
    that Spirit's own controller."""

    def _setup(self, p1_spare, p2_mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        not_a_spirit = _bears(eng, "p1")
        mine = _put(eng, "Kami of Ancient Law", controller="p1")
        theirs = _put(eng, "Kami of Ancient Law", controller="p2")
        also_theirs = _put(eng, "Kami of Ancient Law", controller="p2")
        _empty(eng)
        _fund(p2, generic=p2_mana)
        _cast(eng, p1, "Cut the Tethers", [], U=2, generic=2 + p1_spare)  # {2}{U}{U}, plus what is left to pay with
        return eng, p1, p2, mine, theirs, also_theirs, not_a_spirit

    def test_every_spirit_controller_is_asked_once_per_spirit(self):
        eng, p1, p2, mine, theirs, also_theirs, other = self._setup(p1_spare=3, p2_mana=6)
        asked = []
        while _prompt(eng) is not None:
            asked.append(_prompt(eng))
            _answer(eng, "decline")
        assert asked == [(SINGLE_PAYER, "p1"), (SINGLE_PAYER, "p2"), (SINGLE_PAYER, "p2")]
        assert mine.zone == theirs.zone == also_theirs.zone == Zone.HAND
        assert other.zone == Zone.BATTLEFIELD  # a Bear is not a Spirit

    def test_each_controller_decides_for_their_own_spirit_and_pays_exactly_three(self):
        eng, p1, p2, mine, theirs, also_theirs, other = self._setup(p1_spare=3, p2_mana=3)
        assert _prompt(eng) == (SINGLE_PAYER, "p1")
        _answer(eng, "pay")  # the caster keeps their Spirit with the spare {3}
        assert mine.zone == Zone.BATTLEFIELD and p1.mana_pool.total() == 0
        assert _prompt(eng) == (SINGLE_PAYER, "p2")
        _answer(eng, "pay")  # the opponent can afford {3} once ...
        assert theirs.zone == Zone.BATTLEFIELD and p2.mana_pool.total() == 0
        assert also_theirs.zone == Zone.HAND  # ... so the second Spirit, with nothing left to pay, is returned unasked
        assert _prompt(eng) is None

    def test_a_player_who_cannot_pay_is_not_asked_and_their_spirit_returns(self):
        eng, p1, p2, mine, theirs, also_theirs, other = self._setup(p1_spare=0, p2_mana=0)
        assert _prompt(eng) is None
        assert mine.zone == theirs.zone == also_theirs.zone == Zone.HAND


# --- single payer: you (Vaporous Djinn, Warping Wurm) ---------------------------------------------------------------------


class TestControllerPays:
    @pytest.mark.parametrize("name, mana", (("Vaporous Djinn", {"U": 2}), ("Warping Wurm", {"generic": 2, "G": 1, "U": 1})))
    def test_paid_in_full_stays_phased_in_and_spends_exactly_the_cost(self, name, mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        creature = _put(eng, name)
        _empty(eng)
        _fund(p1, **mana)
        self._upkeep(eng)
        assert _prompt(eng) == (SINGLE_PAYER, "p1")
        _answer(eng, "pay")
        assert not creature.phased_out and p1.mana_pool.total() == 0

    @pytest.mark.parametrize("name, mana", (("Vaporous Djinn", {"U": 2}), ("Warping Wurm", {"generic": 2, "G": 1, "U": 1})))
    def test_declined_phases_out_and_keeps_the_mana(self, name, mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        creature = _put(eng, name)
        _empty(eng)
        _fund(p1, **mana)
        self._upkeep(eng)
        _answer(eng, "decline")
        assert creature.phased_out and p1.mana_pool.total() == sum(mana.values())

    @pytest.mark.parametrize("name, mana", (("Vaporous Djinn", {"U": 1}), ("Warping Wurm", {"generic": 2, "G": 1})))
    def test_one_pip_short_phases_out_without_a_question(self, name, mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        creature = _put(eng, name)
        _empty(eng)
        _fund(p1, **mana)
        self._upkeep(eng)
        assert _prompt(eng) is None and creature.phased_out

    def test_the_opponents_upkeep_does_not_ask(self):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        creature = _put(eng, "Vaporous Djinn")
        _empty(eng)
        _fund(p1, U=2)
        self._upkeep(eng, active="p2")
        assert _prompt(eng) is None and not creature.phased_out

    @staticmethod
    def _upkeep(eng, active="p1"):
        """The beginning of ``active``'s upkeep (RULE 503.1): the step event fires and its triggers resolve."""
        _upkeep(eng, active)


# --- any player (Nakaya Shade, Icy Prison, Wild Might, Rhystic Shield) ---------------------------------------------------


def _stats(eng, *objects):
    eng.recompute_continuous_effects()
    return [(o.power, o.toughness) for o in objects]


class TestAnyPlayerPays:
    """RULE 118.12 + 101.4: every player in turn order may pay; one payment stops the effect; a player who cannot pay is not
    asked; with no payment the effect happens."""

    def _shade(self, p1_mana, p2_mana, active="p1"):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        shade = _put(eng, "Nakaya Shade")
        _empty(eng)
        eng.state.active_player_index = 0 if active == "p1" else 1
        _fund(p1, B=1, generic=p1_mana)
        _fund(p2, generic=p2_mana)
        _activate(eng, p1, shade)
        return eng, p1, p2, shade

    def test_the_active_player_is_asked_first_and_one_payment_ends_it(self):
        eng, p1, p2, shade = self._shade(2, 2)
        assert _prompt(eng) == (ANY_PLAYER, "p1")
        _answer(eng, "pay")
        assert _prompt(eng) is None  # the opponent is never asked: one payment is enough
        assert _stats(eng, shade) == [(1, 1)]
        assert p1.mana_pool.total() == 0 and p2.mana_pool.total() == 2

    def test_a_decline_passes_the_question_on_and_the_opponent_can_pay(self):
        eng, p1, p2, shade = self._shade(2, 2)
        _answer(eng, "decline")
        assert _prompt(eng) == (ANY_PLAYER, "p2")
        _answer(eng, "pay")
        assert _stats(eng, shade) == [(1, 1)]
        assert p1.mana_pool.total() == 2 and p2.mana_pool.total() == 0  # only the opponent paid, exactly {2}

    def test_everyone_declining_lets_the_effect_happen(self):
        eng, p1, p2, shade = self._shade(2, 2)
        _answer(eng, "decline")
        _answer(eng, "decline")
        assert _prompt(eng) is None and _stats(eng, shade) == [(2, 2)]
        assert p1.mana_pool.total() == 2 and p2.mana_pool.total() == 2

    def test_only_a_player_who_can_pay_is_asked(self):
        eng, p1, p2, shade = self._shade(1, 2)  # the controller holds {1} of the {2}
        assert _prompt(eng) == (ANY_PLAYER, "p2")
        _answer(eng, "decline")
        assert _stats(eng, shade) == [(2, 2)]

    def test_nobody_able_to_pay_means_no_question_and_the_effect(self):
        eng, p1, p2, shade = self._shade(1, 1)
        assert _prompt(eng) is None and _stats(eng, shade) == [(2, 2)]

    def test_turn_order_starts_with_the_active_player_even_when_it_is_the_opponent(self):
        eng, p1, p2, shade = self._shade(2, 2, active="p2")
        assert _prompt(eng) == (ANY_PLAYER, "p2")
        _answer(eng, "decline")
        assert _prompt(eng) == (ANY_PLAYER, "p1")


class TestIcyPrison:
    def _upkeep_with(self, p1_mana, p2_mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        prison = _put(eng, "Icy Prison")
        _empty(eng)
        _fund(p1, generic=p1_mana)
        _fund(p2, generic=p2_mana)
        _upkeep(eng)
        return eng, p1, p2, prison

    def test_the_opponent_can_pay_to_keep_it_and_pays_exactly_three(self):
        eng, p1, p2, prison = self._upkeep_with(0, 4)
        assert _prompt(eng) == (ANY_PLAYER, "p2")  # the controller cannot pay, so only the opponent is asked
        _answer(eng, "pay")
        assert prison.zone == Zone.BATTLEFIELD and p2.mana_pool.total() == 1

    def test_the_controller_can_pay_themselves(self):
        eng, p1, p2, prison = self._upkeep_with(3, 3)
        assert _prompt(eng) == (ANY_PLAYER, "p1")
        _answer(eng, "pay")
        assert prison.zone == Zone.BATTLEFIELD and p1.mana_pool.total() == 0 and p2.mana_pool.total() == 3

    def test_nobody_paying_sacrifices_it(self):
        eng, p1, p2, prison = self._upkeep_with(3, 3)
        _answer(eng, "decline")
        _answer(eng, "decline")
        assert prison.zone == Zone.GRAVEYARD and p1.mana_pool.total() == 3 and p2.mana_pool.total() == 3

    def test_nobody_able_to_pay_sacrifices_it_unasked(self):
        eng, p1, p2, prison = self._upkeep_with(2, 2)
        assert _prompt(eng) is None and prison.zone == Zone.GRAVEYARD


class TestWildMight:
    def _cast_on(self, controller, p1_spare, p2_mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        bear = _bears(eng, controller)
        _empty(eng)
        _fund(p2, generic=p2_mana)
        spell = _cast(eng, p1, "Wild Might", [bear], generic=1 + p1_spare, G=1)
        return eng, p1, p2, bear, spell

    def test_the_unconditional_pump_stays_and_the_extra_one_is_paid_off(self):
        eng, p1, p2, bear, spell = self._cast_on("p2", 0, 2)
        assert _prompt(eng) == (ANY_PLAYER, "p2")
        _answer(eng, "pay")
        assert _stats(eng, bear) == [(3, 3)]  # Grizzly Bears 2/2 +1/+1 and not the additional +4/+4
        assert p2.mana_pool.total() == 0

    def test_nobody_paying_adds_the_four_on_top_of_the_one(self):
        eng, p1, p2, bear, spell = self._cast_on("p2", 0, 2)
        _answer(eng, "decline")
        assert _stats(eng, bear) == [(7, 7)]

    def test_the_effect_lands_on_the_target_not_on_the_caster(self):
        eng, p1, p2, bear, spell = self._cast_on("p2", 2, 2)
        mine = _bears(eng, "p1")
        _answer(eng, "decline")  # the caster is asked first and declines
        _answer(eng, "decline")
        assert _stats(eng, bear, mine) == [(7, 7), (2, 2)]

    def test_nobody_able_to_pay_gives_the_full_pump_unasked(self):
        eng, p1, p2, bear, spell = self._cast_on("p2", 0, 1)
        assert _prompt(eng) is None and _stats(eng, bear) == [(7, 7)]

    def test_a_target_that_became_illegal_asks_nobody(self):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        bear = _bears(eng, "p2")
        _empty(eng)
        _fund(p2, generic=2)
        spell = _put(eng, "Wild Might", controller="p1", zone=Zone.HAND)
        _fund(p1, generic=1, G=1)
        eng.cast_spell(p1, spell, targets=[bear])
        eng.rules.put_into_graveyard(bear)
        _settle(eng)
        assert _prompt(eng) is None and p2.mana_pool.total() == 2


class TestRhysticShield:
    def _cast(self, p2_mana):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        mine = [_bears(eng, "p1"), _bears(eng, "p1")]
        theirs = _bears(eng, "p2")
        _empty(eng)
        _fund(p2, generic=p2_mana)
        _cast(eng, p1, "Rhystic Shield", [], W=1, generic=1)
        return eng, p1, p2, mine, theirs

    def test_paid_leaves_only_the_guaranteed_toughness(self):
        eng, p1, p2, mine, theirs = self._cast(2)
        assert _prompt(eng) == (ANY_PLAYER, "p2")
        _answer(eng, "pay")
        assert _stats(eng, *mine, theirs) == [(2, 3), (2, 3), (2, 2)]

    def test_declined_gives_the_additional_toughness_to_the_same_creatures(self):
        eng, p1, p2, mine, theirs = self._cast(2)
        _answer(eng, "decline")
        assert _stats(eng, *mine, theirs) == [(2, 5), (2, 5), (2, 2)]
# --- Goblin Flotilla: "unless you pay {R}" gates a grant that lasts until end of combat -------------------------------------


class TestGoblinFlotilla:
    """RULE 118.12 + 603.7: not paying {R} at the beginning of combat is what grants the first strike."""

    def _combat(self, red, flotilla_attacks=True):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        flotilla = _put(eng, "Goblin Flotilla")
        flotilla.summoning_sick = False
        bear = _bears(eng, "p2" if flotilla_attacks else "p2")
        bear.summoning_sick = False
        _empty(eng)
        eng.advance_step()  # beginning of combat: the trigger asks the controller
        _empty(eng)
        return eng, p1, p2, flotilla, bear

    def _fight(self, eng, p1, p2, flotilla, bear, *, flotilla_attacks):
        eng.advance_step()
        if flotilla_attacks:
            eng.declare_attackers(p1, [flotilla])
            eng.advance_step()
            eng.declare_blockers(p2, [{"blocker": bear, "attacker": flotilla}])
        else:
            eng.state.active_player_index = 1
            eng.declare_attackers(p2, [bear])
            eng.advance_step()
            eng.declare_blockers(p1, [{"blocker": flotilla, "attacker": bear}])
        eng.rules.put_triggers_on_stack()
        _settle(eng)
        eng.recompute_continuous_effects()

    def _at_beginning_of_combat(self, red):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        flotilla = _put(eng, "Goblin Flotilla")
        flotilla.summoning_sick = False
        bear = _bears(eng, "p2")
        bear.summoning_sick = False
        _empty(eng)
        # RULE 500.4: pools empty as a step ends, so the mana the trigger can use is added as the step begins.
        eng.interactive_priority = True  # the trigger waits on the stack, so mana can be added after the step began
        eng.advance_step()
        assert eng.state.current_step == "begin_combat" and len(eng.state.stack) == 1
        _fund(p1, R=red)
        _settle(eng)
        return eng, p1, p2, flotilla, bear

    def test_the_controller_is_asked_to_pay_red(self):
        eng, p1, p2, flotilla, bear = self._at_beginning_of_combat(1)
        assert _prompt(eng) == (SINGLE_PAYER, "p1")

    def test_unpaid_the_blocking_creature_gains_first_strike_when_it_blocks_the_flotilla(self):
        eng, p1, p2, flotilla, bear = self._at_beginning_of_combat(1)
        _answer(eng, "decline")
        assert p1.mana_pool.total() == 1
        self._fight(eng, p1, p2, flotilla, bear, flotilla_attacks=True)
        assert "first_strike" in bear.granted_keywords and "first_strike" not in flotilla.granted_keywords

    def test_unpaid_the_attacker_gains_first_strike_when_the_flotilla_blocks_it(self):
        eng, p1, p2, flotilla, bear = self._at_beginning_of_combat(1)
        _answer(eng, "decline")
        self._fight(eng, p1, p2, flotilla, bear, flotilla_attacks=False)
        assert "first_strike" in bear.granted_keywords

    def test_paid_exactly_grants_nothing(self):
        eng, p1, p2, flotilla, bear = self._at_beginning_of_combat(1)
        _answer(eng, "pay")
        assert p1.mana_pool.total() == 0
        self._fight(eng, p1, p2, flotilla, bear, flotilla_attacks=True)
        assert "first_strike" not in bear.granted_keywords

    def test_unable_to_pay_grants_it_without_a_question(self):
        eng, p1, p2, flotilla, bear = self._at_beginning_of_combat(0)
        assert _prompt(eng) is None
        self._fight(eng, p1, p2, flotilla, bear, flotilla_attacks=True)
        assert "first_strike" in bear.granted_keywords

    def test_the_grant_ends_with_the_combat(self):
        eng, p1, p2, flotilla, bear = self._at_beginning_of_combat(0)
        assert eng.state.floating_statics
        for _ in range(8):  # through the combat steps (RULE 511.3: the grant ends as the combat phase does)
            eng.advance_step()
            if eng.state.current_phase != "combat":
                break
        assert eng.state.current_phase == "postcombat_main"
        assert not eng.state.floating_statics


# --- the payer is not the controller: through the session API, undo and a bot -----------------------------------------------


class TestPayerThroughTheSession:
    def _portal_prompt(self):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        portal = _put(eng, "Erratic Portal")
        victim = _bears(eng, "p2")
        _empty(eng)
        _fund(p1, generic=1)
        _fund(p2, generic=1)
        session = GameSession(eng, mode=MULTIPLAYER)
        _activate(eng, p1, portal, [victim])
        assert _prompt(eng) == (SINGLE_PAYER, "p2")
        return eng, session, p2, victim

    def test_only_the_payer_is_offered_the_answer_and_only_the_payer_may_give_it(self):
        eng, session, p2, victim = self._portal_prompt()
        assert session.legal_actions("p1") == []
        assert {a["option_id"] if a["type"] == "choose" else a["type"] for a in session.legal_actions("p2")} == {"pay", "decline"}
        with pytest.raises(GameRefusal):
            session.apply_action({"type": "choose", "option_id": "decline"}, "p1")  # the activator cannot answer for them
        session.apply_action({"type": "choose", "option_id": "pay"}, "p2")
        assert victim.zone == Zone.BATTLEFIELD and p2.mana_pool.total() == 0

    def test_hidden_information_the_choice_is_redacted_for_everyone_else(self):
        eng, session, p2, victim = self._portal_prompt()
        assert session.view("p1")["pending_choice"] is None  # the activator learns only that a choice is awaited
        assert session.view("p1")["state"].get("waiting_on_choice")
        assert session.view("p2")["pending_choice"]["player_id"] == "p2"

    def test_the_question_survives_undo_with_the_payer_still_asked(self):
        eng, session, p2, victim = self._portal_prompt()
        session.apply_action({"type": "choose", "option_id": "decline"}, "p2")
        assert [o.name for o in session.engine.state.player_by_id("p2").hand] == ["Grizzly Bears"]  # declined: returned
        session.rewind(1)
        pending = session.engine.state.pending_choice
        assert pending is not None and pending["player_id"] == "p2" and pending["kind"] == SINGLE_PAYER
        session.apply_action({"type": "choose", "option_id": "pay"}, "p2")
        assert any(o.name == "Grizzly Bears" for o in session.engine.state.battlefield)  # paid after the rewind: kept

    def test_the_any_player_sweep_asks_the_payers_through_the_same_api(self):
        eng, p1 = _engine()
        p1, p2 = _players(eng)
        shade = _put(eng, "Nakaya Shade")
        _empty(eng)
        _fund(p1, B=1)
        _fund(p2, generic=2)
        session = GameSession(eng, mode=MULTIPLAYER)
        _activate(eng, p1, shade)
        assert _prompt(eng) == (ANY_PLAYER, "p2")  # the activator holds only {B}, so only the opponent can pay
        assert session.legal_actions("p1") == []
        with pytest.raises(GameRefusal):
            session.apply_action({"type": "choose", "option_id": "pay"}, "p1")
        session.apply_action({"type": "choose", "option_id": "pay"}, "p2")
        assert _stats(eng, shade) == [(1, 1)] and p2.mana_pool.total() == 0

    @pytest.mark.parametrize("policy", ["base", "smart2"])
    def test_a_bot_payer_can_answer_the_prompt_from_its_own_view(self, policy):
        from mtg_analyzer.services.bot_policies.base import Bot
        from mtg_analyzer.services.bot_policies.smart2 import SmartBot2

        eng, session, p2, victim = self._portal_prompt()
        answers = [a for a in session.legal_actions("p2") if a["type"] in ("choose", "decline")]
        bot = (Bot if policy == "base" else SmartBot2)("p2")
        picked = bot.answer_choice(session.view(perspective="p2"), answers)
        assert picked in answers
        session.apply_action(picked, "p2")
        assert eng.state.pending_choice is None


@pytest.mark.parametrize("text, payer", [
    ("you skip your next turn unless you pay {3}", None),
    ("remove a counter from target permanent unless its controller pays {1}", "target_controller"),
])
def test_older_near_misses_now_read_through_the_unless_row(text, payer):
    """Clauses older tests pinned as fail-closed, now claimed by the one row (the payer is not the one the effect hits)."""
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
    specs = match_clause(text)
    assert specs and specs[0].type == "pay_cost_then"
    assert specs[0].params.get("payer") == payer


def test_counter_bodies_stay_with_their_own_rows():
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
    assert match_clause("counter target activated ability unless its controller pays {1}") is None


# --- the owner is not the controller: Cut the Tethers' "that player" ---------------------------------------------------


class TestCutTheTethersOwner:
    """RULE 108.3 / 118.12: "return it to its owner's hand unless that player pays {3}" asks the *owner* named just before,
    even while another player controls the Spirit."""

    def _setup(self, p1_mana, p2_mana):
        eng, _ = _engine()
        p1, p2 = _players(eng)
        spirit = _put(eng, "Kami of Ancient Law", controller="p1")
        gain_control(eng.state, spirit, "p2")  # p1 owns it, p2 controls it (RULE 108.3: the owner never changes)
        _empty(eng)
        _fund(p2, generic=p2_mana)
        _cast(eng, p1, "Cut the Tethers", [], U=2, generic=2 + p1_mana)  # {2}{U}{U}, plus what is left to pay with
        return eng, p1, p2, spirit

    def test_the_owner_is_asked_and_not_the_controller(self):
        eng, p1, p2, spirit = self._setup(3, 3)
        assert _prompt(eng) == (SINGLE_PAYER, "p1")

    def test_owner_pays_exactly_and_the_spirit_stays(self):
        eng, p1, p2, spirit = self._setup(3, 3)
        _answer(eng, "pay")
        assert spirit.zone == Zone.BATTLEFIELD and p1.mana_pool.total() == 0 and p2.mana_pool.total() == 3

    def test_owner_declines_and_it_returns_to_the_owners_hand(self):
        eng, p1, p2, spirit = self._setup(3, 3)
        _answer(eng, "decline")
        assert spirit.zone == Zone.HAND and spirit in p1.hand

    def test_owner_unable_to_pay_is_not_asked_even_if_the_controller_could(self):
        eng, p1, p2, spirit = self._setup(2, 9)
        assert _prompt(eng) is None
        assert spirit.zone == Zone.HAND and spirit in p1.hand

    def test_its_controller_cards_stay_on_the_controller(self):
        assert "previous_target_owner" in repr(parse_oracle(_card("Cut the Tethers")).specs)
        for name in ("Erratic Portal", "Withdraw"):
            assert "previous_target_owner" not in repr(parse_oracle(_card(name)).specs)



# --- the cards that became MODELED through the same row (Power Taint, Seizures, Heroism, Rush of Inspiration) -------------

STARTING_LIFE = 40  # Commander life total


def _aura(eng, name, host, controller="p1"):
    aura = _put(eng, name, controller=controller)
    aura.attached_to = host.instance_id
    return aura


class TestPowerTaint:
    """RULE 118.12 + 603.2: "at the beginning of the upkeep of enchanted enchantment's controller, that player loses 2 life
    unless they pay {2}" -- the player who controls the *enchanted* enchantment is asked and hurt, not Power Taint's."""

    def _setup(self, mana):
        eng, _ = _engine()
        p1, p2 = _players(eng)
        host = _put(eng, "Propaganda", controller="p2")
        _aura(eng, "Power Taint", host, controller="p1")
        _empty(eng)
        _fund(p2, generic=mana)
        _fund(p1, generic=9)  # the aura's own controller could pay anything and must still not be asked
        _upkeep(eng, active="p2")
        return eng, p1, p2

    def test_the_enchanted_enchantments_controller_is_asked(self):
        eng, p1, p2 = self._setup(2)
        assert _prompt(eng) == (SINGLE_PAYER, "p2")

    def test_paid_exactly_costs_no_life(self):
        eng, p1, p2 = self._setup(2)
        _answer(eng, "pay")
        assert p2.life == STARTING_LIFE and p2.mana_pool.total() == 0 and p1.life == STARTING_LIFE

    def test_declined_loses_two_life_for_that_player_only(self):
        eng, p1, p2 = self._setup(2)
        _answer(eng, "decline")
        assert p2.life == STARTING_LIFE - 2 and p1.life == STARTING_LIFE and p2.mana_pool.total() == 2

    def test_one_mana_short_is_not_asked_and_loses_the_life(self):
        eng, p1, p2 = self._setup(1)
        assert _prompt(eng) is None and p2.life == STARTING_LIFE - 2 and p1.life == STARTING_LIFE

    def test_the_auras_controllers_own_upkeep_does_nothing(self):
        eng, _ = _engine()
        p1, p2 = _players(eng)
        host = _put(eng, "Propaganda", controller="p2")
        _aura(eng, "Power Taint", host, controller="p1")
        _empty(eng)
        _upkeep(eng, active="p1")
        assert _prompt(eng) is None and p1.life == p2.life == STARTING_LIFE


class TestSeizures:
    """RULE 118.12 + 608.2h: "deals 3 damage to that creature's controller unless that player pays {3}"."""

    def _setup(self, mana, *, leave_before_resolving=False):
        eng, _ = _engine()
        p1, p2 = _players(eng)
        host = _put(eng, "Grizzly Bears", controller="p2")
        _aura(eng, "Seizures", host, controller="p1")
        _empty(eng)
        _fund(p2, generic=mana)
        _fund(p1, generic=9)
        if leave_before_resolving:
            eng.interactive_priority = True  # the trigger waits on the stack, so the creature can leave first
        eng.rules.set_tapped(host, True)
        if leave_before_resolving:
            eng.rules.put_triggers_on_stack()
            assert eng.state.stack, "the trigger must be waiting on the stack"
            eng.rules.destroy(host) if hasattr(eng.rules, "destroy") else eng.rules.move_to_graveyard(host)
            eng.interactive_priority = False
            assert host.zone != Zone.BATTLEFIELD
        _settle(eng)
        return eng, p1, p2, host

    def test_the_creatures_controller_is_asked_not_the_auras(self):
        eng, p1, p2, host = self._setup(3)
        assert _prompt(eng) == (SINGLE_PAYER, "p2")

    def test_paid_exactly_takes_no_damage(self):
        eng, p1, p2, host = self._setup(3)
        _answer(eng, "pay")
        assert p2.life == STARTING_LIFE and p2.mana_pool.total() == 0 and p1.life == STARTING_LIFE

    def test_declined_takes_three(self):
        eng, p1, p2, host = self._setup(3)
        _answer(eng, "decline")
        assert p2.life == STARTING_LIFE - 3 and p1.life == STARTING_LIFE

    def test_two_mana_short_is_not_asked_and_takes_three(self):
        eng, p1, p2, host = self._setup(2)
        assert _prompt(eng) is None and p2.life == STARTING_LIFE - 3 and p1.life == STARTING_LIFE

    def test_a_departed_creature_still_asks_its_last_controller_and_hurts_them(self):
        # RULE 608.2h: the damage is to a player, so the creature's last-known controller is used once it is gone.
        eng, p1, p2, host = self._setup(3, leave_before_resolving=True)
        assert _prompt(eng) == (SINGLE_PAYER, "p2")
        _answer(eng, "decline")
        assert p2.life == STARTING_LIFE - 3 and p1.life == STARTING_LIFE

    def test_a_departed_creature_whose_controller_pays_takes_nothing(self):
        eng, p1, p2, host = self._setup(3, leave_before_resolving=True)
        _answer(eng, "pay")
        assert p2.life == STARTING_LIFE and p2.mana_pool.total() == 0


class TestHeroism:
    """RULE 118.12 + 608.2c: "for each attacking red creature, prevent all combat damage that would be dealt by that creature
    this turn unless its controller pays {2}{R}" is one question per creature; only an unpaid one is stopped."""

    def _setup(self, **mana):
        eng, _ = _engine()
        p1, p2 = _players(eng)
        heroism = _put(eng, "Heroism")
        lions = _put(eng, "Savannah Lions")
        while not (eng.state.active_player.id == "p2" and eng.state.current_step == "declare_attackers"):
            eng.advance_step()
        reds = [_put(eng, "Goblin Piker", controller="p2") for _ in range(2)]
        bears = _put(eng, "Grizzly Bears", controller="p2")
        for attacker in (*reds, bears):
            attacker.summoning_sick = False
        eng.declare_attackers(p2, [*reds, bears])
        _empty(eng)
        _fund(p2, **mana)
        _activate(eng, p1, heroism)
        assert lions.zone == Zone.GRAVEYARD  # the white creature was sacrificed as the cost
        return eng, p1, p2, reds, bears

    def _hit(self, eng, p1, attackers):
        before = p1.life
        eng.rules.deal_combat_damage([(p1, 2, attacker) for attacker in attackers])
        return before - p1.life

    def test_each_red_attackers_controller_is_asked_once_per_creature(self):
        eng, p1, p2, reds, bears = self._setup(R=6, generic=6)
        asked = []
        while _prompt(eng) is not None:
            asked.append(_prompt(eng))
            _answer(eng, "decline")
        assert asked == [(SINGLE_PAYER, "p2")] * 2  # two red creatures; the green one is not asked

    def test_only_the_unpaid_red_creature_is_stopped(self):
        eng, p1, p2, reds, bears = self._setup(R=1, generic=2)
        _answer(eng, "pay")  # the first red creature is paid for with exactly {2}{R} ...
        assert p2.mana_pool.total() == 0
        assert _prompt(eng) is None  # ... leaving nothing to be asked about for the second
        assert self._hit(eng, p1, [*reds, bears]) == 2 + 2  # the paid red one and the green one hit; the other is stopped

    def test_declining_for_both_stops_both_red_creatures_but_not_the_green_one(self):
        eng, p1, p2, reds, bears = self._setup(R=6, generic=6)
        _answer(eng, "decline")
        _answer(eng, "decline")
        assert self._hit(eng, p1, [*reds, bears]) == 2

    def test_paying_for_both_stops_neither(self):
        eng, p1, p2, reds, bears = self._setup(R=2, generic=4)
        _answer(eng, "pay")
        _answer(eng, "pay")
        assert p2.mana_pool.total() == 0
        assert self._hit(eng, p1, reds) == 4

    def test_unable_to_pay_is_not_asked_and_both_are_stopped(self):
        eng, p1, p2, reds, bears = self._setup(generic=2)  # no red mana
        assert _prompt(eng) is None
        assert self._hit(eng, p1, [*reds, bears]) == 2


class TestRushOfInspiration:
    """RULE 118.12: "draw two cards, then discard a card at random unless you pay {E}{E}" -- the caster pays the energy."""

    def _setup(self, energy):
        eng, _ = _engine()
        p1, p2 = _players(eng)
        if energy:
            p1.add_counters("energy", energy)
        _empty(eng)
        hand_before = len(p1.hand)
        _cast(eng, p1, "Rush of Inspiration // Crackling Falls", [], U=2, R=2, generic=4)
        return eng, p1, hand_before

    def test_the_caster_is_asked_and_paying_two_energy_keeps_both_cards(self):
        eng, p1, hand_before = self._setup(2)
        assert _prompt(eng) == (SINGLE_PAYER, "p1")
        _answer(eng, "pay")
        assert p1.counters.get("energy", 0) == 0 and len(p1.hand) == hand_before + 2

    def test_declining_discards_one_of_the_drawn_cards(self):
        eng, p1, hand_before = self._setup(2)
        _answer(eng, "decline")
        assert p1.counters.get("energy", 0) == 2 and len(p1.hand) == hand_before + 1

    def test_one_energy_short_is_not_asked_and_discards(self):
        eng, p1, hand_before = self._setup(1)
        assert _prompt(eng) is None
        assert p1.counters.get("energy", 0) == 1 and len(p1.hand) == hand_before + 1


def test_plague_fiend_asks_nobody_when_the_damaged_creature_is_already_gone():
    """The reverse of Seizures: "destroy that creature" acts on the object itself, so a departed object means no question."""
    eng, _ = _engine()
    p1, p2 = _players(eng)
    fiend = _put(eng, "Plague Fiend")
    victim = _put(eng, "Grizzly Bears", controller="p2")
    _empty(eng)
    while eng.state.current_step != "declare_attackers":
        eng.advance_step()
    eng.declare_attackers(p1, [fiend])
    eng.advance_step()
    eng.declare_blockers(p2, [{"blocker": victim, "attacker": fiend}])
    _empty(eng)
    _fund(p2, generic=2)
    eng.interactive_priority = True
    eng.rules.deal_combat_damage([(victim, 1, fiend)])
    eng.rules.put_triggers_on_stack()
    assert eng.state.stack
    eng.rules.destroy(victim)
    eng.rules.check_state_based_actions()
    eng.interactive_priority = False
    _settle(eng)
    assert _prompt(eng) is None and p2.mana_pool.total() == 2
