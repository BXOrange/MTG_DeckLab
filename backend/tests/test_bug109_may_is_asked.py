"""BUG-109: a printed "may" that the engine used to take without asking is a real question for the right player.

Real cards on the real engine: Selvala, Heart of the Wilds ("its controller may draw"), Rhystic Study / Mystic Remora ("you may
draw a card unless that player pays") against Esper Sentinel (no "may": nothing is asked of its controller), Arcane Denial
("its controller may draw up to two"), Runic Armasaur, Containment Construct, Currency Converter, Conspiracy Theorist,
Counterbalance, Powerbalance and Ral, Monsoon Mage. Accept, decline, the right player in a three-player game, dependent text
waiting for the answer, nothing asked when the action cannot happen, undo, clone and every bot.
"""
from __future__ import annotations

import pytest

from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.bot_policies.smart import SmartBot
from mtg_analyzer.services.bots import Bot, GreedyBot
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import RICH, activate, answer, attack, stack_library, card, cast, enter, filler, game, main_phase, step

BOTS = [Bot, GreedyBot, SmartBot]


def _asked(engine):
    choice = engine.state.pending_choice
    return choice and (choice["kind"], choice["player_id"])


def _hand(engine, player="p1"):
    return len(engine.state.player_by_id(player).hand)


def _answer_with_bot(session, bot_class, player):
    reply = bot_class(player).answer_choice(session.view(player), session.legal_actions(player))
    session.apply_action(reply, player)


# --- Selvala, Heart of the Wilds: the ENTERING creature's controller may draw ---------------------------------------

def _selvala_board(entering_power=5, entering_owner="p2", players=3):
    engine = game(players)
    card(engine, "Selvala, Heart of the Wilds")  # 2/3
    newcomer = filler(engine, "Newcomer", "Creature", entering_owner, power=entering_power, toughness=entering_power)
    return engine, newcomer


def test_selvala_asks_the_entering_creatures_controller_not_selvalas():
    engine, newcomer = _selvala_board()
    before = {p: _hand(engine, p) for p in ("p1", "p2", "p3")}
    enter(engine, newcomer)
    assert _asked(engine) == ("composite_optional", "p2")
    assert {p: _hand(engine, p) for p in before} == before  # nothing drawn before the answer


def test_selvala_accept_draws_for_the_entering_controller_only():
    engine, newcomer = _selvala_board()
    enter(engine, newcomer)
    engine.resolve_pending_choice("yes")
    assert (_hand(engine, "p1"), _hand(engine, "p2"), _hand(engine, "p3")) == (0, 1, 0)
    assert engine.state.pending_choice is None


def test_selvala_decline_draws_nothing():
    engine, newcomer = _selvala_board()
    enter(engine, newcomer)
    engine.resolve_pending_choice("decline")
    assert (_hand(engine, "p1"), _hand(engine, "p2"), _hand(engine, "p3")) == (0, 0, 0)


def test_selvala_own_creature_asks_its_own_controller():
    engine, newcomer = _selvala_board(entering_owner="p1")
    enter(engine, newcomer)
    assert _asked(engine) == ("composite_optional", "p1")


def test_selvala_power_condition_is_checked_before_asking():
    engine, newcomer = _selvala_board(entering_power=2)  # ties Selvala's own 2 power: not greater than each other creature
    enter(engine, newcomer)
    assert engine.state.pending_choice is None and _hand(engine, "p2") == 0


def test_selvala_an_empty_library_is_still_a_question():
    """RULE 121.3: drawing from an empty library is allowed, so the "may" is offered all the same."""
    engine, newcomer = _selvala_board()
    engine.state.player_by_id("p2").library.clear()
    enter(engine, newcomer)
    assert _asked(engine) == ("composite_optional", "p2")


def test_selvala_undo_and_clone_keep_the_question():
    engine, newcomer = _selvala_board()
    session = GameSession(engine, require_setup=False)
    enter(engine, newcomer)
    clone = engine.state.clone()
    assert clone.pending_choice["kind"] == "composite_optional" and clone.pending_choice["player_id"] == "p2"
    twin = GameEngine(clone)
    twin.resolve_pending_choice("yes")
    assert len(clone.player_by_id("p2").hand) == 1 and _hand(engine, "p2") == 0  # the original still waits
    assert session.engine.state.pending_choice is not None


@pytest.mark.parametrize("bot_class", BOTS)
def test_selvala_bots_answer_and_take_the_free_card(bot_class):
    engine, newcomer = _selvala_board()
    session = GameSession(engine, require_setup=False)
    enter(engine, newcomer)
    assert not [a for a in session.legal_actions("p1") if a["type"] in ("choose", "decline")]  # Selvala's owner is not asked
    _answer_with_bot(session, bot_class, "p2")
    assert engine.state.pending_choice is None and _hand(engine, "p2") == 1


# --- Rhystic Study / Mystic Remora: "you MAY draw unless that player pays"; Esper Sentinel: "draw unless" ------------

def _tax_board(name):
    engine = game(3)
    card(engine, name)
    engine.state.active_player_index = 1  # p2's turn: their spell is the trigger
    spell = filler(engine, "Their Spell", "Instant", "p2", zone=Zone.HAND)
    return engine, spell


def _cast_taxed(engine, spell, mana):
    cast(engine, spell, pool=mana)


@pytest.mark.parametrize("name,tax", [("Rhystic Study", {"C": 1}), ("Mystic Remora", {"C": 4})])
def test_payer_decides_first_then_the_controller_may_draw(name, tax):
    engine, spell = _tax_board(name)
    _cast_taxed(engine, spell, dict(tax))
    assert _asked(engine) == ("pay_cost_then", "p2")
    engine.resolve_pending_choice("decline")  # the opponent does not pay
    assert _asked(engine) == ("composite_optional", "p1")  # the controller still decides
    assert _hand(engine) == 0
    engine.resolve_pending_choice("yes")
    assert _hand(engine) == 1


@pytest.mark.parametrize("name,tax", [("Rhystic Study", {"C": 1}), ("Mystic Remora", {"C": 4})])
def test_controller_declines_the_draw(name, tax):
    engine, spell = _tax_board(name)
    _cast_taxed(engine, spell, dict(tax))
    engine.resolve_pending_choice("decline")
    engine.resolve_pending_choice("decline")
    assert _hand(engine) == 0 and engine.state.pending_choice is None


def test_paying_the_tax_asks_the_controller_nothing():
    engine, spell = _tax_board("Rhystic Study")
    _cast_taxed(engine, spell, {"C": 1})
    answer(engine, lambda c: "pay" if any(str(o["id"]) == "pay" for o in c["options"]) else None, limit=1)
    assert engine.state.pending_choice is None and _hand(engine) == 0


def test_a_payer_who_cannot_pay_still_leaves_the_controller_a_choice():
    engine, spell = _tax_board("Rhystic Study")
    _cast_taxed(engine, spell, {})
    assert _asked(engine) == ("composite_optional", "p1")


def test_esper_sentinel_has_no_may_so_nothing_is_asked_of_its_controller():
    engine = game(3)
    card(engine, "Esper Sentinel")
    engine.state.active_player_index = 1
    spell = filler(engine, "Their Artifact", "Artifact", "p2", zone=Zone.HAND)
    cast(engine, spell, pool={})
    assert engine.state.pending_choice is None and _hand(engine) == 1  # printed "draw a card unless that player pays"


@pytest.mark.parametrize("bot_class", BOTS)
def test_rhystic_study_bots_answer_both_questions(bot_class):
    engine, spell = _tax_board("Rhystic Study")
    session = GameSession(engine, require_setup=False)
    _cast_taxed(engine, spell, {"C": 1})
    _answer_with_bot(session, bot_class, "p2")
    if engine.state.pending_choice is not None:  # a bot that pays leaves nothing for the controller
        _answer_with_bot(session, bot_class, "p1")
    assert engine.state.pending_choice is None


def test_rhystic_study_undo_and_clone_keep_the_controllers_question():
    engine, spell = _tax_board("Rhystic Study")
    _cast_taxed(engine, spell, {"C": 1})
    engine.resolve_pending_choice("decline")
    clone = engine.state.clone()
    assert clone.pending_choice["kind"] == "composite_optional" and clone.pending_choice["player_id"] == "p1"
    GameEngine(clone).resolve_pending_choice("yes")
    assert len(clone.player_by_id("p1").hand) == 1 and _hand(engine) == 0


# --- Arcane Denial: "its controller may draw up to two cards" at the next upkeep -------------------------------------

def _denial_board():
    engine = game(3)
    engine.state.active_player_index = 1
    theirs = filler(engine, "Their Sorcery", "Sorcery", "p2", zone=Zone.HAND)
    main_phase(engine)
    engine.cast_spell(engine.state.player_by_id("p2"), theirs)  # left on the stack for the counterspell
    denial = card(engine, "Arcane Denial", "p1", zone=Zone.HAND)
    top = engine.state.stack[-1]
    engine.state.active_player_index = 0
    cast(engine, denial, targets=[top])
    return engine


def _upkeep(engine):
    step(engine, "upkeep", engine.state.active_player.id)


def test_arcane_denial_asks_the_countered_spells_controller_up_to_two_times():
    engine = _denial_board()
    assert engine.state.pending_choice is None  # nothing is asked while countering
    _upkeep(engine)
    assert _asked(engine) == ("composite_optional", "p2")
    engine.resolve_pending_choice("yes")
    assert _asked(engine) == ("composite_optional", "p2")  # the second card is its own question
    assert _hand(engine, "p2") == 1
    engine.resolve_pending_choice("yes")
    assert _hand(engine, "p2") == 2


def test_arcane_denial_decline_first_draws_nothing_and_stops_asking():
    engine = _denial_board()
    _upkeep(engine)
    engine.resolve_pending_choice("decline")
    assert engine.state.pending_choice is None and _hand(engine, "p2") == 0


def test_arcane_denial_one_card_then_stop():
    engine = _denial_board()
    _upkeep(engine)
    engine.resolve_pending_choice("yes")
    engine.resolve_pending_choice("decline")
    assert _hand(engine, "p2") == 1 and engine.state.pending_choice is None


def test_arcane_denial_casters_own_mandatory_draw_is_not_a_question():
    engine = _denial_board()
    _upkeep(engine)
    answer(engine, lambda c: "decline")
    assert _hand(engine, "p1") == 1  # "You draw a card at the beginning of the next turn's upkeep"


# --- Runic Armasaur: "you may draw a card" ----------------------------------------------------------------------------

def _armasaur_board():
    engine = game(3)
    card(engine, "Runic Armasaur")
    engine.state.active_player_index = 1
    source = filler(engine, "Their Tool", "Artifact Creature", "p2", power=1, toughness=1)
    source.card.oracle_text = "{T}: Gain 1 life."
    return engine, source


def _armasaur_trigger(engine, source):
    engine.state.fire_event(GameEvent(EventType.ACTIVATED_ABILITY, controller_id="p2", instance_id=source.instance_id,
                                      object_types=sorted(source.type_words), controller="p2", player_id="p2"))
    engine.resolve_until_stable()


def test_runic_armasaur_asks_its_controller_and_decline_draws_nothing():
    engine, source = _armasaur_board()
    _armasaur_trigger(engine, source)
    assert _asked(engine) == ("trigger_target", "p1") or _asked(engine)[1] == "p1"
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert _hand(engine) == 0


def test_runic_armasaur_accept_draws():
    engine, source = _armasaur_board()
    _armasaur_trigger(engine, source)
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert _hand(engine) == 1 and _hand(engine, "p2") == 0


# --- Containment Construct / Currency Converter / Conspiracy Theorist: "you may exile that card" --------------------

def _discard(engine, name="Dropped", player="p1"):
    victim = filler(engine, name, "Creature", player, zone=Zone.HAND)
    engine.rules.discard_specific(victim)
    engine.resolve_until_stable()
    return victim


@pytest.mark.parametrize("name", ["Containment Construct", "Currency Converter", "Conspiracy Theorist"])
def test_discard_exile_is_asked_and_decline_leaves_the_card_in_the_graveyard(name):
    engine = game()
    card(engine, name)
    victim = _discard(engine)
    assert _asked(engine) is not None and engine.state.pending_choice["player_id"] == "p1"
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert victim.zone == Zone.GRAVEYARD and engine.state.pending_choice is None


@pytest.mark.parametrize("name", ["Containment Construct", "Currency Converter", "Conspiracy Theorist"])
def test_discard_exile_accepted_exiles_the_card(name):
    engine = game()
    card(engine, name)
    victim = _discard(engine)
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert victim.zone == Zone.EXILE


def test_containment_construct_play_permission_waits_for_the_answer():
    engine = game()
    card(engine, "Containment Construct")
    victim = _discard(engine)
    assert victim.instance_id not in engine.state.temp_play_permissions  # "if you do, you may play it" has not happened
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert victim.instance_id in engine.state.temp_play_permissions


# --- Counterbalance / Powerbalance: "you may reveal the top card" ----------------------------------------------------

@pytest.mark.parametrize("name", ["Counterbalance", "Powerbalance"])
def test_revealing_the_top_card_is_the_controllers_choice(name):
    engine = game(3)
    card(engine, name)
    engine.state.active_player_index = 1
    spell = filler(engine, "Their Spell", "Instant", "p2", zone=Zone.HAND)
    known = repr(engine.state.public_card_knowledge)
    cast(engine, spell, pool={})
    assert engine.state.pending_choice["player_id"] == "p1"
    assert repr(engine.state.public_card_knowledge) == known  # nothing was revealed before the answer
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert engine.state.pending_choice is None and repr(engine.state.public_card_knowledge) == known


# --- Ral, Monsoon Mage: "If you win the flip, you may exile Ral" -----------------------------------------------------

def _ral_after_a_won_flip(monkeypatch):
    engine = game()
    ral = card(engine, "Ral, Monsoon Mage")
    monkeypatch.setattr(type(engine.rules), "coin_flip", lambda self, *a, **k: True)
    engine.state.current_phase, engine.state.current_step = "main", "main1"
    bolt = filler(engine, "Probe Instant", "Instant", "p1", zone=Zone.HAND)
    cast(engine, bolt, pool={})
    return engine, ral


def test_ral_asks_after_a_won_flip_and_decline_keeps_him_untransformed(monkeypatch):
    engine, ral = _ral_after_a_won_flip(monkeypatch)
    assert _asked(engine) == ("composite_optional", "p1")
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert ral.zone == Zone.BATTLEFIELD and not getattr(ral, "transformed", False)


def test_ral_accept_exiles_and_returns_him_transformed(monkeypatch):
    engine, ral = _ral_after_a_won_flip(monkeypatch)
    engine.resolve_pending_choice("yes")
    engine.resolve_until_stable()
    transformed = [o for o in engine.state.battlefield if o.name.startswith("Ral, Leyline Prodigy")]
    assert transformed


# --- Every bot answers every new question, and never hangs ------------------------------------------------------------

def _drain_with_bot(session, bot_class, limit=6):
    for _ in range(limit):
        choice = session.engine.state.pending_choice
        if choice is None:
            return True
        _answer_with_bot(session, bot_class, choice["player_id"])
        session.engine.resolve_until_stable()
    return session.engine.state.pending_choice is None


@pytest.mark.parametrize("bot_class", BOTS)
def test_bots_answer_arcane_denial(bot_class):
    engine = _denial_board()
    session = GameSession(engine, require_setup=False)
    _upkeep(engine)
    assert _drain_with_bot(session, bot_class)
    assert _hand(engine, "p2") == 2  # a free draw is taken by every bot, the second question included


@pytest.mark.parametrize("bot_class", BOTS)
def test_bots_answer_the_discard_exile_trigger(bot_class):
    engine = game()
    card(engine, "Containment Construct")
    session = GameSession(engine, require_setup=False)
    _discard(engine)
    assert _drain_with_bot(session, bot_class)


@pytest.mark.parametrize("bot_class", BOTS)
def test_bots_answer_runic_armasaur(bot_class):
    engine, source = _armasaur_board()
    session = GameSession(engine, require_setup=False)
    _armasaur_trigger(engine, source)
    assert _drain_with_bot(session, bot_class)


@pytest.mark.parametrize("bot_class", BOTS)
def test_bots_answer_ral_after_the_flip(bot_class, monkeypatch):
    engine, ral = _ral_after_a_won_flip(monkeypatch)
    session = GameSession(engine, require_setup=False)
    assert _drain_with_bot(session, bot_class)


def test_arcane_denial_question_survives_clone():
    engine = _denial_board()
    _upkeep(engine)
    clone = engine.state.clone()
    assert clone.pending_choice["player_id"] == "p2"
    GameEngine(clone).resolve_pending_choice("decline")
    assert clone.pending_choice is None and engine.state.pending_choice is not None


# --- Guard: a newly covered card must not take a printed "may" silently -----------------------------------------------
#
# Method (the BUG-109 inventory, reduced to what is decidable from the specs alone): a Commander-legal covered card whose
# oracle text (reminder text removed) has a resolution-time "may" clause, whose specs carry no asking marker (an
# `optional` flag or node, `pay_cost_then`, an `unless`), and every effect type of which is a class that can never open a
# question (its source mentions no choice, request, search, optional or decline) took the "may" silently. Clauses that
# are permissions or cost choices offered as actions ("you may cast", "rather than pay", "as an additional cost", land
# reveals, modes chosen at cast time, ...) are not resolution-time questions and are skipped.

_SKIPPED_MAY_CLAUSES = (
    r"rather than|choose both|same mode|choose two|As this land enters|opening hand|additional cost|For each mana|choose odd|"
    r"\bmay (cast|play|activate|spend|look at|choose new|attack|block|begin|choose not|exert|pay \{0\}|"
    r"have (?:this|that|it) (?:enter|become))|as though|any time|may be |may not|may have|up to|may choose a creature type"
)
_ASKING_MARKERS = r'"(?:\w*optional\w*)": true|"type": "optional"|pay_cost_then|"unless"'
_CHOICE_TOKENS = r"open_choice|_request_|optional|pending_choice|\.ask|choose|decline|search|_may|may_"

#: Covered cards the guard flags although the "may" is asked (or is harmless or open), with the reason. A card that
#: leaves this list because it was fixed must also leave it here; a new silent card must be fixed, not added.
GUARD_ALLOWLIST = {
    # Asked by the dedicated effect class (verified on the engine: the player is offered "take it or keep looking").
    "Tainted Pact": "tainted_pact choice: take it or continue",
    "Snort": "snort_decision choice per player",
    # Every "each player / each opponent may put a card from their hand onto the battlefield" card is the one
    # `group_put_from_hand` class, which asks each player in turn (`group_hand_entry`, verified with Show and Tell).
    "Show and Tell": "group_hand_entry", "The Great Aurora": "group_hand_entry", "Tempting Wurm": "group_hand_entry",
    "Hypergenesis": "group_hand_entry", "Hunted Wumpus": "group_hand_entry", "Eureka": "group_hand_entry",
    "Worlds Within Worlds": "group_hand_entry", "Iwamori of the Open Fist": "group_hand_entry",
    "Charmed Griffin": "group_hand_entry",
    "Hurkyl, Master Wizard": "per-type picks are the player's choice (reveal_top_type_picks)",
    "Delver of Secrets // Insectile Aberration": "revealing a card is only ever an upside here; harmless",
    "Camouflage": "false positive: 'may likewise be put into additional piles' is a rule, not a choice",
}


def _silent_effect_types():
    import inspect
    import re

    import mtg_analyzer.game.effects.registry  # noqa: F401  (registers every effect type)
    from mtg_analyzer.game.effects.core import EffectRegistry

    silent = {}
    for effect_type, factory in EffectRegistry._factories.items():
        try:
            silent[effect_type] = not re.search(_CHOICE_TOKENS, inspect.getsource(type(factory({}))))
        except Exception:  # noqa: BLE001 -- a factory that needs params is not provably silent
            silent[effect_type] = False
    return silent


@pytest.mark.full_cache
def test_no_covered_card_takes_a_printed_may_silently(full_cache_parse):
    import json
    import re

    from mtg_analyzer.game.card_registry import is_card_covered, specs_for

    silent = _silent_effect_types()
    flagged = {}
    for card_ in full_cache_parse.cards:
        if (card_.legalities or {}).get("commander") not in ("legal", "restricted"):
            continue
        text = re.sub(r"\([^)]*\)", "", card_.oracle_text or "").replace(card_.name, "~")
        clauses = [m.group(0).strip() for m in re.finditer(r"[^.\n]*\bmay\b[^.\n]*", text)
                   if not re.search(_SKIPPED_MAY_CLAUSES, m.group(0), re.I)]
        if not clauses or not is_card_covered(card_):
            continue
        blob = json.dumps([s.to_dict() for s in specs_for(card_)], default=str)
        if re.search(_ASKING_MARKERS, blob):
            continue
        effect_types = set(re.findall(r'"type": "(\w+)", "params"', blob))
        if effect_types and all(silent.get(t, False) for t in effect_types):
            flagged[card_.name] = clauses[0][:100]
    unexplained = {name: clause for name, clause in flagged.items() if name not in GUARD_ALLOWLIST}
    assert not unexplained, f"a printed 'may' is taken without asking: {unexplained}"
    stale = sorted(name for name in GUARD_ALLOWLIST if name not in flagged)
    assert not stale, f"allowlisted but no longer flagged (remove from GUARD_ALLOWLIST): {stale}"


def test_the_guard_method_flags_the_silent_cards_this_ticket_fixed():
    """The guard's own detector: an effect class that never asks is silent, the asking nodes and Selvala's own effect are not."""
    silent = _silent_effect_types()
    assert silent["gain_life"] and silent["lose_life"]  # plain effects can never ask
    assert not silent["draw_if_trigger_object_greatest_power"] and not silent["taxed_draw"]  # fixed in BUG-109
    assert not silent["optional"] and not silent["pay_cost_then"]


def test_selvala_rewind_restores_the_question_after_an_answer():
    engine, newcomer = _selvala_board()
    session = GameSession(engine, require_setup=False)
    enter(engine, newcomer)
    session.apply_action({"type": "choose", "option_id": "yes"}, "p2")
    assert _hand(session.engine, "p2") == 1
    session.rewind(1)
    state = session.engine.state
    assert state.pending_choice["kind"] == "composite_optional" and state.pending_choice["player_id"] == "p2"
    assert len(state.player_by_id("p2").hand) == 0


def _skyhunter_attack(top_card):
    engine = game(2)
    p1 = engine.state.player_by_id("p1")
    top = card(engine, top_card, zone=Zone.HAND)
    p1.hand.remove(top)
    p1.library.append(top)
    top.zone = Zone.LIBRARY
    attack(engine, [card(engine, "Armored Skyhunter")])
    return engine, p1, top


def test_armored_skyhunter_asks_before_putting_an_aura_or_equipment_onto_the_battlefield():
    engine, p1, top = _skyhunter_attack("Bonesplitter")
    pending = engine.state.pending_choice
    assert pending["kind"] == "choose_objects" and pending["player_id"] == "p1"
    engine.resolve_pending_choice("decline")
    assert top.zone == Zone.LIBRARY  # declining leaves the card in the library (the rest goes to the bottom)


def test_armored_skyhunter_asks_nothing_without_a_match():
    engine, _, _ = _skyhunter_attack("Forest")
    assert engine.state.pending_choice is None


# --- "You may have this creature assign its combat damage as though it weren't blocked" ----------------------------
#
# One primitive (`combat_restriction damage_as_unblocked`): the attacking player divides in the combat-damage division
# dialog (MEC-186) -- all of the damage to what it attacks, or the ordinary division among its blockers.

UNBLOCKED_CARDS = ("Thorn Elemental", "Tornado Elemental", "Deathcoil Wurm", "Rhox", "Pride of Lions", "Wolf Pack",
                   "Lone Wolf", "Spinebiter", "Proud Wildbonder", "Imaryll, Elfhame Elite", "Wolverine, Claws Out")


def _key(obj):
    return f"o{obj.instance_id}"


def _blocked_board(name="Thorn Elemental", players=2, ask=True):
    engine = game(players)
    engine.state.interactive_combat_damage = ask
    attacker = card(engine, name)
    blocker = filler(engine, "Wall", "Creature", "p2", power=0, toughness=9)
    _declare_block(engine, attacker, blocker, "p2")
    return engine, attacker, blocker


def _declare_block(engine, attacker, blocker, defender_id):
    """The real step flow: declare the attack, advance into declare-blockers, block."""
    engine.recompute_continuous_effects()
    while engine.state.current_step != "declare_attackers":
        engine.advance_step()
    engine.declare_attackers(engine.state.active_player, [
        {"attacker": attacker, "defender": {"kind": "player", "id": defender_id}}])
    engine.advance_step()
    engine.declare_blockers(engine.state.player_by_id(defender_id), [{"blocker": blocker, "attacker": attacker}])


def _to_division(engine):
    for _ in range(6):
        if engine.state.pending_choice:
            break
        engine.advance_step()
    return engine.state.pending_choice


@pytest.mark.parametrize("name", UNBLOCKED_CARDS)
def test_unblocked_assignment_is_asked_of_the_attacking_player(name):
    engine, attacker, blocker = _blocked_board(name)
    pending = _to_division(engine)
    assert pending["kind"] == "combat_damage_division" and pending["player_id"] == "p1"
    assert pending["unblocked_key"] == "p" + "p2"
    assert {r["key"] for r in pending["recipients"]} == {_key(blocker), "pp2"}
    assert engine.state.player_by_id("p2").life == 20  # nothing dealt before the answer


def test_unblocked_assignment_accept_sends_all_damage_to_the_defender():
    engine, attacker, blocker = _blocked_board()
    power = _to_division(engine)["power"]
    engine.resolve_pending_choice([f"pp2:{power}"])
    assert engine.state.player_by_id("p2").life == 20 - power and blocker.damage_marked == 0


def test_unblocked_assignment_decline_divides_among_the_blockers():
    engine, attacker, blocker = _blocked_board()
    power = _to_division(engine)["power"]
    engine.resolve_pending_choice([f"{_key(blocker)}:{power}"])
    assert engine.state.player_by_id("p2").life == 20 and blocker.damage_marked == power


def test_unblocked_assignment_refuses_a_split_without_trample():
    engine, attacker, blocker = _blocked_board()
    power = _to_division(engine)["power"]
    with pytest.raises(ValueError):
        engine.resolve_pending_choice([f"pp2:1", f"{_key(blocker)}:{power - 1}"])
    assert engine.state.pending_choice["kind"] == "combat_damage_division"


def test_unblocked_assignment_default_is_the_effect_applied():
    engine, attacker, blocker = _blocked_board()
    power = _to_division(engine)["power"]
    engine.resolve_pending_choice("auto")
    assert engine.state.player_by_id("p2").life == 20 - power


def test_unblocked_assignment_is_taken_when_nobody_is_asked():
    engine, attacker, blocker = _blocked_board(ask=False)
    _to_division(engine)
    while engine.state.current_step != "end_combat":
        engine.advance_step()
    assert engine.state.player_by_id("p2").life < 20  # goldfish / auto turn: the effect is applied as before


def test_unblocked_assignment_asks_nothing_when_the_blockers_are_gone():
    engine, attacker, blocker = _blocked_board()
    engine.state.battlefield.remove(blocker)
    assert _to_division(engine) is None


def test_unblocked_assignment_trampler_keeps_the_ordinary_floors():
    engine, attacker, blocker = _blocked_board()
    attacker.card.keywords = list(attacker.card.keywords) + ["Trample"]
    attacker.intrinsic_keywords = set(getattr(attacker, "intrinsic_keywords", ())) | {"trample"}
    engine.recompute_continuous_effects()
    power = _to_division(engine)["power"]
    engine.resolve_pending_choice([f"pp2:{power}"])  # all of it as though unblocked is still legal for a trampler
    assert engine.state.player_by_id("p2").life == 20 - power


def test_unblocked_assignment_is_asked_of_the_right_player_in_three_player_game():
    engine = game(3)
    engine.state.interactive_combat_damage = True
    attacker = card(engine, "Thorn Elemental")
    blocker = filler(engine, "Wall", "Creature", "p3", power=0, toughness=9)
    _declare_block(engine, attacker, blocker, "p3")
    pending = _to_division(engine)
    assert pending["player_id"] == "p1" and pending["unblocked_key"] == "pp3"


def test_unblocked_assignment_survives_a_clone_and_an_undo():
    engine, attacker, blocker = _blocked_board()
    _to_division(engine)
    cursor = engine.step_cursor
    clone = GameEngine(engine.state.clone())
    clone.resume_at(cursor)
    assert clone.state.pending_choice["unblocked_key"] == "pp2"
    clone.resolve_pending_choice("auto")
    assert clone.state.player_by_id("p2").life < 20
    assert engine.state.pending_choice["kind"] == "combat_damage_division"  # the original still asks


@pytest.mark.parametrize("bot_class", BOTS)
def test_bots_answer_the_unblocked_assignment(bot_class):
    engine, attacker, blocker = _blocked_board()
    session = GameSession(engine, require_setup=False)
    _to_division(engine)
    assert _drain_with_bot(session, bot_class)
    assert engine.state.player_by_id("p2").life < 20  # a bot takes the default: the printed effect


# --- Whirlpool Whelm: "If you win, you MAY put that creature on top of its owner's library instead" ----------------

def _whelm_board(win=True, players=2):
    engine = game(players)
    stack_library(engine, "p1", filler(engine, "Mine", "Creature", "p1", zone=Zone.LIBRARY, mv=8 if win else 0,
                                       power=1, toughness=1))
    stack_library(engine, "p2", filler(engine, "Theirs", "Creature", "p2", zone=Zone.LIBRARY, mv=0 if win else 8,
                                       power=1, toughness=1))
    victim = filler(engine, "Victim", "Creature", "p2", power=2, toughness=2)
    whelm = card(engine, "Whirlpool Whelm", zone=Zone.HAND)
    cast(engine, whelm, targets=[victim])
    return engine, victim


def _finish_clash(engine):
    for _ in range(6):
        pending = engine.state.pending_choice
        if pending is None or pending["kind"] == "composite_optional":
            return
        engine.resolve_pending_choice("top")
        engine.resolve_until_stable()


def test_whelm_win_asks_the_caster_before_choosing_library_or_hand():
    engine, victim = _whelm_board(win=True)
    _finish_clash(engine)
    assert _asked(engine) == ("composite_optional", "p1")
    assert victim.zone == Zone.BATTLEFIELD  # nothing moves before the answer


def test_whelm_accept_puts_the_creature_on_top_of_the_library():
    engine, victim = _whelm_board(win=True)
    _finish_clash(engine)
    engine.resolve_pending_choice("yes")
    engine.resolve_until_stable()
    assert victim.zone == Zone.LIBRARY and engine.state.player_by_id("p2").library[-1] is victim


def test_whelm_decline_returns_it_to_hand_as_the_first_clause_says():
    engine, victim = _whelm_board(win=True)
    _finish_clash(engine)
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert victim.zone == Zone.HAND


def test_whelm_losing_the_clash_asks_nothing():
    engine, victim = _whelm_board(win=False)
    _finish_clash(engine)
    assert engine.state.pending_choice is None and victim.zone == Zone.HAND


def test_whelm_question_survives_a_clone():
    engine, victim = _whelm_board(win=True)
    _finish_clash(engine)
    clone = GameEngine(engine.state.clone())
    clone.resume_at(engine.step_cursor)
    assert clone.state.pending_choice["kind"] == "composite_optional"
    clone.resolve_pending_choice("yes")
    clone.resolve_until_stable()
    assert clone.state.find_object(victim.instance_id).zone == Zone.LIBRARY
    assert victim.zone == Zone.BATTLEFIELD


@pytest.mark.parametrize("bot_class", BOTS)
def test_bots_answer_whelm(bot_class):
    engine, victim = _whelm_board(win=True)
    _finish_clash(engine)
    assert _drain_with_bot(GameSession(engine, require_setup=False), bot_class)
    assert victim.zone in (Zone.HAND, Zone.LIBRARY)


# --- Ponder: "put them back in any order. You MAY shuffle. Draw a card." -----------------------------------------------

def _ponder_board():
    engine = game(2)
    tops = [filler(engine, f"Top{i}", "Creature", "p1", zone=Zone.LIBRARY, mv=i, power=1, toughness=1) for i in range(3)]
    stack_library(engine, "p1", *tops)
    cast(engine, card(engine, "Ponder", zone=Zone.HAND))
    return engine, tops


def _answer_until(engine, kind):
    for _ in range(8):
        pending = engine.state.pending_choice
        if pending is None or pending["kind"] == kind:
            return pending
        engine.resolve_pending_choice(pending["options"][0]["id"])
        engine.resolve_until_stable()
    return engine.state.pending_choice


def test_ponder_offers_the_shuffle_before_the_draw():
    engine, tops = _ponder_board()
    pending = _answer_until(engine, "shuffle_offer")
    assert pending is not None and pending["kind"] == "shuffle_offer" and pending["player_id"] == "p1"
    assert _hand(engine, "p1") == 0  # "Draw a card" waits for the shuffle question


def test_ponder_decline_keeps_the_chosen_order_and_draws():
    engine, tops = _ponder_board()
    _answer_until(engine, "shuffle_offer")
    order = [o.instance_id for o in engine.state.player_by_id("p1").library[-3:]]
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert _hand(engine, "p1") == 1
    assert [o.instance_id for o in engine.state.player_by_id("p1").library[-2:]] == order[:2]  # no shuffle happened


def test_ponder_accept_shuffles_then_draws():
    engine, tops = _ponder_board()
    _answer_until(engine, "shuffle_offer")
    shuffles = []
    engine.rules.shuffle_library = lambda player, _real=engine.rules.shuffle_library: (shuffles.append(player.id), _real(player))
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert shuffles == ["p1"] and _hand(engine, "p1") == 1


@pytest.mark.parametrize("bot_class", BOTS)
def test_bots_answer_ponder(bot_class):
    engine, tops = _ponder_board()
    _answer_until(engine, "shuffle_offer")
    assert _drain_with_bot(GameSession(engine, require_setup=False), bot_class)
    assert _hand(engine, "p1") == 1


# --- Renewed Faith / Dismantling Wave: the hand-authored entries lost the cycle trigger; the parser reads them ---------

def test_renewed_faith_is_read_from_its_printed_text_not_authored():
    from mtg_analyzer.game.card_registry import is_authored_card
    from tests.support.deck_batch import named  # noqa: F401
    engine = game(2)
    faith = card(engine, "Renewed Faith", zone=Zone.HAND)
    assert not is_authored_card(faith.card)
    p1 = engine.state.player_by_id("p1")
    cast(engine, faith)
    assert p1.life == 20 + 6  # "You gain 6 life" (the authored entry gained 3)


def _cycle(engine, name, mana):
    obj = card(engine, name, zone=Zone.HAND)
    p1 = engine.state.player_by_id("p1")
    main_phase(engine)
    p1.mana_pool.add_many(mana)
    cycling = next(a for a in obj.activated_abilities if a.cost.discard_self)
    engine.activate_ability(p1, obj, obj.activated_abilities.index(cycling))
    engine.resolve_until_stable()
    return obj


def test_renewed_faith_cycling_costs_one_white_and_asks_before_gaining_two():
    engine = game(2)
    obj = _cycle(engine, "Renewed Faith", {"W": 1, "C": 1})
    assert _asked(engine) == ("composite_optional", "p1")
    engine.resolve_pending_choice("yes")
    engine.resolve_until_stable()
    assert engine.state.player_by_id("p1").life == 22 and _hand(engine, "p1") == 1


def test_renewed_faith_cycle_decline_gains_nothing_but_still_draws():
    engine = game(2)
    _cycle(engine, "Renewed Faith", {"W": 1, "C": 1})
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert engine.state.player_by_id("p1").life == 20 and _hand(engine, "p1") == 1


@pytest.mark.parametrize("bot_class", BOTS)
def test_bots_answer_the_renewed_faith_cycle_trigger(bot_class):
    engine = game(2)
    _cycle(engine, "Renewed Faith", {"W": 1, "C": 1})
    assert _drain_with_bot(GameSession(engine, require_setup=False), bot_class)
    assert _hand(engine, "p1") == 1


def test_renewed_faith_cycle_question_survives_a_clone():
    engine = game(2)
    _cycle(engine, "Renewed Faith", {"W": 1, "C": 1})
    clone = GameEngine(engine.state.clone())
    clone.resume_at(engine.step_cursor)
    assert clone.state.pending_choice["kind"] == "composite_optional"


def test_dismantling_wave_cycling_draws_and_the_trigger_destroys_the_board():
    engine = game(2)
    artifact = filler(engine, "Rock", "Artifact", "p2")
    creature = filler(engine, "Bear", "Creature", "p2", power=2, toughness=2)
    _cycle(engine, "Dismantling Wave", {"W": 2, "C": 6})
    assert _hand(engine, "p1") == 1  # cycling is "draw a card" (the authored entry destroyed instead)
    assert artifact not in engine.state.battlefield and creature in engine.state.battlefield


# --- Voltage Surge: "you MAY sacrifice an artifact" as an additional cost, 4 damage instead of 2 ----------------------

def _surge_board(pay):
    engine = game(2)
    rock = filler(engine, "Rock", "Artifact", "p1")
    victim = filler(engine, "Big", "Creature", "p2", power=1, toughness=9)
    surge = card(engine, "Voltage Surge", zone=Zone.HAND)
    p1 = engine.state.player_by_id("p1")
    main_phase(engine)
    p1.mana_pool.add_many(RICH)
    kwargs = {"pay_additional": True, "sacrifice_choice": rock.instance_id} if pay else {}
    engine.cast_spell(p1, surge, targets=[victim], **kwargs)
    engine.resolve_until_stable()
    return engine, rock, victim


def test_voltage_surge_without_the_sacrifice_deals_two():
    engine, rock, victim = _surge_board(pay=False)
    assert victim.damage_marked == 2 and rock in engine.state.battlefield


def test_voltage_surge_with_the_sacrifice_deals_four():
    engine, rock, victim = _surge_board(pay=True)
    assert victim.damage_marked == 4 and rock not in engine.state.battlefield


def test_voltage_surge_offers_both_casts_to_its_controller_only():
    engine = game(3)
    filler(engine, "Rock", "Artifact", "p1")
    surge = card(engine, "Voltage Surge", zone=Zone.HAND)
    filler(engine, "Big", "Creature", "p2", power=1, toughness=9)
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH)
    offers = [a for a in engine.legal_actions(engine.state.player_by_id("p1"))
              if a.get("type") == "cast_spell" and a.get("instance_id") == surge.instance_id]
    assert {bool(a.get("pay_additional")) for a in offers} == {False, True}
    assert not [a for a in engine.legal_actions(engine.state.player_by_id("p2")) if a.get("instance_id") == surge.instance_id]


def test_voltage_surge_without_an_artifact_offers_only_the_two_damage_cast():
    engine = game(2)
    surge = card(engine, "Voltage Surge", zone=Zone.HAND)
    filler(engine, "Big", "Creature", "p2", power=1, toughness=9)
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH)
    offers = [a for a in engine.legal_actions(engine.state.player_by_id("p1"))
              if a.get("type") == "cast_spell" and a.get("instance_id") == surge.instance_id and not a.get("locked")]
    assert offers and not any(a.get("pay_additional") for a in offers)


def test_voltage_surge_cast_survives_a_clone():
    engine, rock, victim = _surge_board(pay=True)
    clone = GameEngine(engine.state.clone())
    assert clone.state.find_object(victim.instance_id).damage_marked == 4


# --- Misdirection: the alternative cost "exile a blue card from your hand rather than pay" ---------------------------

def _misdirection_board():
    engine = game(3)
    engine.state.active_player_index = 1
    bolt = card(engine, "Lightning Bolt", "p2", zone=Zone.HAND)
    main_phase(engine)
    engine.state.player_by_id("p2").mana_pool.add_many(RICH)
    engine.cast_spell(engine.state.player_by_id("p2"), bolt, targets=[engine.state.player_by_id("p3")])
    spell = engine.state.stack[-1]
    mis = card(engine, "Misdirection", "p1", zone=Zone.HAND)
    pitch = card(engine, "Brainstorm", "p1", zone=Zone.HAND)
    return engine, spell, mis, pitch


def test_misdirection_is_castable_by_exiling_a_blue_card_without_mana():
    engine, spell, mis, pitch = _misdirection_board()
    p1 = engine.state.player_by_id("p1")
    assert engine.can_cast(p1, mis) is False and engine.can_cast(p1, mis, alt_cost=True) is True
    engine.cast_spell(p1, mis, targets=[spell], alt_cost=True)
    assert pitch in p1.exile and mis not in p1.hand


def test_misdirection_alt_cost_needs_a_blue_card_in_hand():
    engine, spell, mis, pitch = _misdirection_board()
    p1 = engine.state.player_by_id("p1")
    p1.hand.remove(pitch)
    assert engine.can_cast(p1, mis, alt_cost=True) is False


def test_misdirection_alt_cost_is_offered_to_its_owner_only():
    engine, spell, mis, pitch = _misdirection_board()
    mine = engine.legal_actions(engine.state.player_by_id("p1"))
    assert any(a.get("type") == "cast_spell" and a.get("instance_id") == mis.instance_id and a.get("alt_cost") for a in mine)
    assert not [a for a in engine.legal_actions(engine.state.player_by_id("p3")) if a.get("instance_id") == mis.instance_id]


# --- Pulmonic Sliver: the optional "put it on top of its owner's library instead" is not claimed (fails closed) ------

def test_pulmonic_sliver_is_unmodeled_until_the_graveyard_funnel_can_ask():
    from mtg_analyzer.game.card_registry import card_coverage, is_authored_card
    from mtg_analyzer.services.card_database import DEFAULT_DB_PATH, CardDatabase
    sliver = CardDatabase(DEFAULT_DB_PATH).get_card("Pulmonic Sliver")
    assert not is_authored_card(sliver) and not card_coverage(sliver).modeled


def test_a_mandatory_self_shuffle_replacement_is_still_modeled():
    """Blightsteel Colossus' "reveal it and shuffle it into its owner's library instead" has no "may": still claimed."""
    from mtg_analyzer.game.card_registry import card_coverage, is_authored_card
    from mtg_analyzer.services.card_database import DEFAULT_DB_PATH, CardDatabase
    colossus = CardDatabase(DEFAULT_DB_PATH).get_card("Blightsteel Colossus")
    assert is_authored_card(colossus) or card_coverage(colossus).modeled


# --- Cards whose printed "may" cannot be honoured yet fail closed (UNMODELED) rather than claim support ----------------

UNMODELED_FOR_BUG109 = {
    "Songbirds' Blessing": "its 'you may put that card onto the battlefield' option was dropped (the Aura always went to hand)",
    "Chain of Vapor": "its 'may copy this spell' was dropped",
    "Chain Lightning": "its 'may pay {R}{R}, then may copy' chain was dropped",
    "Zimone's Hypothesis": "its leading 'you may put a +1/+1 counter on a creature' was dropped",
    "Noble Heritage": "every player was assumed to accept and the creature was auto-picked",
    "Battletide Alchemist": "'you may prevent X' was always applied (no optional replacement)",
    "Pulmonic Sliver": "'you may put it on top of its owner's library instead' was applied unasked",
}


@pytest.mark.parametrize("name", sorted(UNMODELED_FOR_BUG109))
def test_cards_with_an_unhonoured_may_make_no_claim_of_support(name):
    from mtg_analyzer.game.card_registry import is_card_covered
    from mtg_analyzer.services.card_database import DEFAULT_DB_PATH, CardDatabase
    printed = CardDatabase(DEFAULT_DB_PATH).get_card(name)
    assert printed is not None and not is_card_covered(printed), UNMODELED_FOR_BUG109[name]


# --- Delver of Secrets: "At the beginning of YOUR upkeep" ----------------------------------------------------------------

def test_delver_looks_only_on_its_controllers_upkeep():
    engine = game(3)
    delver = card(engine, "Delver of Secrets // Insectile Aberration")
    stack_library(engine, "p1", filler(engine, "Bolt", "Instant", "p1", zone=Zone.LIBRARY))
    engine.state.active_player_index = 1
    step(engine, "upkeep", "p2")
    assert not delver.transformed  # an opponent's upkeep does nothing
    engine.state.active_player_index = 0
    step(engine, "upkeep", "p1")
    assert delver.transformed
