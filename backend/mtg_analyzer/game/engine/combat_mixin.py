"""The game engine: turn/phase/step loop, actions, goldfish (docs/02 R4.*).

Reference: docs/requirements/02_MVP_USECASES_REVISED.md R4.1-R4.3 (Game Loop, Priority,
Action Validation), UC3 (Goldfisch), docs/07 PART 1/8.

`RulesEngine` is the toolbox of rules primitives; `GameEngine` is the
loop that drives it: it walks a `TurnSequence`, opens priority windows in
which the stack resolves (RULE 117/608), runs step bodies (untap, draw,
combat damage, cleanup), and exposes validated player actions (play a
land, cast a spell, attack) plus a `legal_actions` query the UI/bot can
ask instead of guessing (docs/02 R4.3 — the frontend has no such check
today). `run_goldfish_turn` wires those together into a solo auto-turn
(UC3).
"""

from __future__ import annotations

from ...models.cards.card_colors import effective_colors

import itertools
from contextlib import contextmanager
from typing import Any, Optional

from ...models.cards.card import Card
from ...models.game.events import EventType, GameEvent, TAP_REASON_ATTACK
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.game.player import Player
from .. import combat, combat_damage_division as division, combat_payments, condition_query, continuous, durations, face_down, variants
from ...models.decks import formats as game_format
from ...models.decks.formats import GameFormat, get_format
from ..costs import (
    DISCARD_HAND,
    PAY_LIFE_X,
    REMOVE_COUNTERS_ANY,
    REMOVE_COUNTERS_X,
    ActivationCost,
    parse_activation_cost,
)
from ..effects.core import ActivatedAbility
from ..mana_abilities import (
    hand_mana_abilities_for,
    mana_abilities_for,
    option_label,
    restriction_predicate_for_activation,
    restriction_predicate_for_cast,
    validate_color_split,
)
from ..phases import GamePhase, GameStep, default_turn_sequence
from ..rules_engine import RulesEngine
from ..targeting import (
    TargetSpec,
    ability_target_specs,
    all_requirements_satisfiable,
    legal_targets,
    partition_targets,
    requirements_with_targets,
    resolved_count,
    spell_target_specs,
)
from ..graveyard_cast import graveyard_cast_grant_for
from ..top_library import (
    may_cast_flash_from_top_of_library,
    may_cast_spell_from_top_of_library,
    may_play_land_from_top_of_library,
    top_library_life_payment_required,
)

#: Maximum hand size enforced at cleanup (RULE 402.2 / 514.1).


def _has_declaration_cost(obj, kind):
    return any(entry.get("payment") or entry.get("amount") for entry in combat.combat_restrictions(obj, kind))


class CombatMixin:
    """Combat: restrictions/requirements, attacker/blocker declaration, combat damage."""

    @property
    def attackers(self) -> list[GameObject]:
        """Creatures currently declared as attackers (RULE 508).

        Derived from the battlefield rather than stored on the engine, so
        combat survives a rewind: a `GameSession` restores by wrapping a
        *fresh* engine around a cloned `GameState`, which carries each
        object's ``attacking`` flag with it — an engine-side list would be
        lost.
        """
        return [obj for obj in self.state.battlefield if obj.attacking]
    def _record_last_combat(self) -> None:
        """Remember, for each of the active player's permanents, whom it attacked in the combat that is
        ending (none if it did not attack) — "an opponent that ~ didn't attack during your last combat"
        (Territorial Hellkite). Called as a real combat ends, before `_clear_combat` drops the assignments."""
        active = self.state.active_player
        for obj in self.state.permanents_controlled_by(active.id):
            defender = self._defending_player(obj.combat_defender) if obj.attacking else None
            obj.last_combat_attacked_ids = {defender.id} if defender is not None else set()
    def _clear_combat(self) -> None:
        """End combat: no creature is attacking or blocking (RULE 511.3)."""
        for obj in self.state.battlefield:
            obj.attacking = False
            obj.combat_defender = None
            obj.must_attack_player_id = None  # a combat-scoped requirement (RULE 511.3)
            obj.blocking = None
            obj.additional_blocking = []
            obj.blocked_by = []
            obj.is_blocked = False
            obj.dealt_deathtouch_damage = False
            obj.prevent_combat_damage_this_combat = False  # RULE 615 "this combat" shields end with it
        # RULE 509.1a: nobody has "already declared blockers" for a combat
        # that hasn't happened yet — reset alongside the per-object flags
        # above (`GameState.declared_blockers_this_combat`'s own docstring).
        self.state.declared_blockers_this_combat.clear()
        self.state.attacker_block_limits_this_combat.clear()
        self.state.first_strike_step_combatants = None
    def _enforce_attacks_if_able(self) -> None:
        """RULE 508.1a: a creature under an "attacks each combat if able"
        static must be declared as an attacker if it's able to.

        `declare_attackers` is additive (the UI declares one creature at a
        time) and has no "I'm done" signal of its own, so the natural gate is
        here — the moment the caller tries to leave the declare-attackers
        step. Checked against `_can_attack` before anything about this combat
        (blocks, damage) has changed the board, so a creature this flag
        applies to is still evaluated on the same terms `declare_attackers`
        itself would have accepted.
        """
        active = self.state.active_player
        for obj in self.state.permanents_controlled_by(active.id):
            if (
                (combat.has(obj, "attacks_if_able") or combat.is_goaded(obj) or obj.must_attack_player_id or obj.encore_defender_id
                 or combat.combat_restrictions(obj, "attacks_other_player_if_able"))
                and not obj.attacking
                and self._can_attack_without_payment(active, obj)
                and self._has_required_attack_companions(active, obj)
            ):
                # RULE 701.15b's first half: a goaded creature "attacks each
                # combat if able" — the same requirement the flag keyword
                # imposes, so it rides the same check rather than a parallel
                # one. Its second half (*whom* it must attack) is
                # `_enforce_goad_requirements`, since that can only be judged
                # once the whole attack is declared.
                raise ValueError(f"{obj.name} attacks each combat if able")
    def _can_attack_without_payment(self, player, obj):
        defenders = self.legal_defenders_for(player)
        if _has_declaration_cost(obj, "attack_cost"):
            return False
        if not defenders:
            return self._can_attack(player, obj) and not self._attack_tax_for(obj, {"kind": "player"})
        return any(
            self._can_attack(player, obj, self._defending_player(spec), defender_kind=spec["kind"])
            and not self._attack_tax_for(obj, spec)
            for spec in defenders
        )

    def _has_required_attack_companions(self, player, obj):
        if not (combat.combat_restrictions(obj, "companion_attack") or
                combat.combat_restrictions(obj, "cant_attack_alone")):
            return True
        candidates = [other for other in self.state.permanents_controlled_by(player.id)
                      if other is obj or other.attacking or self._can_attack_without_payment(player, other)]
        return combat.can_join_combat_group(obj, candidates, "attack")

    def _attack_tax_for(self, obj, spec):
        defender = self._defending_player(spec)
        defender_id = defender.id if defender else None
        return sum(continuous.attack_tax_per_creature_for(
            self.state, defender_id, spec["kind"], attacker=obj, payment=payment
        ) for payment in ("mana", "life"))

    def _can_redirect_required_attack(self, obj, player, defender, spec):
        kind = spec["kind"]
        return (
            self._attack_conditions_ok(obj, player, defender)
            and not self._attack_tax_for(obj, spec)
            and not continuous.defender_attack_prohibited(self.state, obj, defender.id, kind)
            and not self._creature_defender_barred(obj, defender, kind)
            and (not combat.has_defender(obj) or self._defender_attack_permission(obj, player, defender, kind))
        )

    def _enforce_must_attack_player(self) -> None:
        """"~ attacks that player this combat if able" (Territorial Hellkite): an attacker bound to a named
        defender (`GameObject.must_attack_player_id`) that was declared against someone else violates the
        requirement whenever it could legally have attacked the named player. Judged once the attack is
        declared, like goad's second half (`_enforce_goad_requirements`)."""
        active = self.state.active_player
        for obj in self.state.battlefield:
            wanted = obj.must_attack_player_id or obj.encore_defender_id
            if not wanted or not obj.attacking or obj.controller_id != active.id:
                continue
            attacked = self._defending_player(obj.combat_defender)
            if (attacked is not None and attacked.id == wanted
                    and (not obj.encore_defender_id or (obj.combat_defender or {}).get("kind") == "player")):
                continue
            if any(
                (not obj.encore_defender_id or spec.get("kind") == "player")
                and (defender := self._defending_player(spec)) is not None and defender.id == wanted
                and self._can_redirect_required_attack(obj, active, defender, spec)
                for spec in self.legal_defenders_for(active)
            ):
                raise ValueError(f"{obj.name} must attack {self.state.player_by_id(wanted).name} if able")
    def _enforce_goad_requirements(self) -> None:
        """RULE 701.15b's second half: a goaded creature "attacks a player
        other than the controller of the [goading] permanent, spell, or
        ability if able".

        A requirement about the *chosen defender*, so unlike the "attacks if
        able" half it can only be judged once the attack is declared — hence
        this sits beside `_enforce_attack_alone_restrictions` on the way out
        of the declare-attackers step rather than inside `declare_attackers`.

        "If able" is the whole difficulty. The creature is only in violation
        when a legal *alternative* existed: another defender it could have
        attacked that isn't one of its goaders (or something they control).
        With only the goader attackable — a two-player game, the usual case,
        where "a player other than you" has no answer — attacking them is
        correct and this must stay silent. RULE 701.15c's several goaders are
        handled by requiring the defender to satisfy *every* goad it carries,
        which is the strictest reading and the one that matches "creates
        additional combat requirements".
        """
        active = self.state.active_player
        for obj in self.state.battlefield:
            if not obj.attacking or obj.controller_id != active.id:
                continue
            # RULE 611.2c/508.1d: Kardur's rule modifier includes later arrivals and is not goad.
            for requirement in combat.combat_restrictions(obj, "attacks_other_player_if_able"):
                avoid = requirement.get("avoid_player_id")
                attacked = self._defending_player(obj.combat_defender)
                if (obj.combat_defender or {}).get("kind", "player") == "player" and attacked is not None and attacked.id != avoid:
                    continue
                if any(
                    spec.get("kind", "player") == "player"
                    and (defender := self._defending_player(spec)) is not None and defender.id != avoid
                    and self._can_redirect_required_attack(obj, active, defender, spec)
                    for spec in self.legal_defenders_for(active)
                ):
                    raise ValueError(f"{obj.name} must attack another player if able")
            goaded_by = combat.goaders(obj)
            if not goaded_by:
                continue
            attacked = self._defending_player(obj.combat_defender)
            if attacked is None or attacked.id not in goaded_by:
                continue  # already attacking someone this goad doesn't forbid
            # Attacking a goader — legal only if no permitted defender was
            # available to this creature at all.
            #
            # Asked with `_attack_conditions_ok` rather than `_can_attack`:
            # by now the creature is declared and (without vigilance) tapped,
            # so `_can_attack` would answer "no" for *every* defender — it
            # would be reading the state this very declaration created.
            # Everything it checks beyond the defender-dependent conditions
            # (tapped, summoning sickness, defender, "can't attack") is
            # defender-*independent* and was already satisfied when
            # `declare_attackers` accepted this creature, so the only open
            # question left is the per-defender one.
            alternatives = [
                spec
                for spec in self.legal_defenders_for(active)
                if (defender := self._defending_player(spec)) is not None
                and defender.id not in goaded_by
                and self._can_redirect_required_attack(obj, active, defender, spec)
            ]
            if alternatives:
                raise ValueError(
                    f"{obj.name} is goaded and must attack a player other than "
                    f"{attacked.name} if able"
                )
    def _attack_caps(self) -> list[tuple[GameObject, dict[str, Any]]]:
        """Every standing "no more than N creatures can attack [you] each combat" (RULE 508.1c), as ``(source, entry)``.
        The restriction rides its source permanent (``affects="self"``) but binds every declaration, whoever controls
        the attackers, so the whole battlefield is read rather than the attacking player's side."""
        return [(source, entry) for source in self.state.battlefield
                for entry in combat.combat_restrictions(source, "max_attackers")]

    @staticmethod
    def _attack_cap_covers(source: GameObject, entry: dict[str, Any], spec: Optional[dict[str, Any]]) -> bool:
        """Whether an attacker aimed at ``spec`` counts toward ``entry``'s cap. RULE 506.2 / 508.1b: Crawlspace
        ("attack you") counts the attackers aimed at its controller *as a player* and not at their planeswalkers (its
        ruling), The Eternal Wanderer counts only those aimed at herself; no ``defender_kind`` counts everything."""
        scope = entry.get("defender_kind")
        if scope is None:
            return True
        if spec is None:
            return False
        if scope == "player":
            return spec.get("kind") == "player" and spec.get("id") == source.controller_id
        return spec.get("kind") == "planeswalker" and spec.get("instance_id") == source.instance_id

    def _declared_attack_pairs(self, excluding: set[int] = frozenset()) -> list[tuple[GameObject, Optional[dict[str, Any]]]]:
        """``(attacker, defender spec)`` for every creature already declared this combat (RULE 508.1), skipping
        ``excluding`` and a creature put onto the battlefield attacking (RULE 508.4, never declared)."""
        return [(o, o.combat_defender) for o in self.state.battlefield
                if o.attacking and o.attacked_this_turn and o.instance_id not in excluding]

    def _attack_cap_exceeded(self, projected: list[tuple[GameObject, Optional[dict[str, Any]]]]) -> Optional[GameObject]:
        """The source of the first cap that ``projected`` (the declared-plus-new attackers) exceeds, else None."""
        for source, entry in self._attack_caps():
            covered = sum(1 for _, spec in projected if self._attack_cap_covers(source, entry, spec))
            if covered > int(entry.get("count", 1)):
                return source
        return None

    def _attack_headroom(self, spec: Optional[dict[str, Any]]) -> Optional[int]:
        """How many more creatures a declaration can aim at ``spec`` before a count cap (RULE 508.1c) is exceeded,
        or None when no cap covers that defender. Published on the attack offer so a bot that swings with everything
        can trim its declaration instead of submitting an illegal one."""
        room = [int(entry.get("count", 1)) - sum(1 for _, other in self._declared_attack_pairs()
                                                 if self._attack_cap_covers(source, entry, other))
                for source, entry in self._attack_caps() if self._attack_cap_covers(source, entry, spec)]
        return max(0, min(room)) if room else None

    def _attack_declaration_barred(self, obj: GameObject, spec: Optional[dict[str, Any]]) -> bool:
        """Offer-time form of the MEC-181 declaration bars for one attacker against one defender: a count cap
        already full for that defender (RULE 508.1c), or this creature's own defender bar."""
        defender = self._defending_player(spec)
        if self._creature_defender_barred(obj, defender, (spec or {}).get("kind", "player")):
            return True
        if not self._attack_caps():
            return False
        return self._attack_cap_exceeded(self._declared_attack_pairs({obj.instance_id}) + [(obj, spec)]) is not None

    def _creature_defender_barred(self, obj: GameObject, defender: Optional[Player], defender_kind: str) -> bool:
        """RULE 508.1c: a per-creature bar on whom it may attack. Both name a *player*, so neither bars an attack on
        that player's planeswalker or battle (the cards' rulings)."""
        if defender is None or defender_kind != "player":
            return False
        if combat.combat_restrictions(obj, "cant_attack_owner") and defender.id == obj.owner_id:
            return True
        return bool(combat.combat_restrictions(obj, "cant_attack_attacked_player")
                    and defender.id in self.state.players_attacked_by_this_turn(obj))

    def _enforce_attack_alone_restrictions(self) -> None:
        """RULE 508.1a: "~ can't attack alone." — a restriction on the *whole*
        declared attack, not on one creature in isolation, so like
        `_enforce_attacks_if_able` above it's checked as the caller tries to
        leave the declare-attackers step (the additive, multi-call
        `declare_attackers` has no other "I'm done" signal; rejecting mid-way
        would wrongly bite the first creature declared in a legal pair).
        """
        for obj in self.state.battlefield:
            if not obj.attacking:
                continue
            if combat.combat_restrictions(obj, "cant_attack_alone") and self._attacking_alone(obj):
                raise ValueError(f"{obj.name} can't attack alone")
            if combat.combat_restrictions(obj, "only_attack_alone") and not self._attacking_alone(obj):
                raise ValueError(f"{obj.name} can only attack alone")  # RULE 508.1a
    def _fire_attacks_alone_event(self) -> None:
        """RULE 506.5-adjacent "whenever ~ attacks alone" (`EventType.
        ATTACKS_ALONE`) — an aggregate over the finished attack, for the same
        reason `PLAYER_ATTACKED` is one: `ATTACKS` fires per creature as it's
        declared, so the very first declaration of a two-creature attack
        would always look "alone". Fires at most once per combat, for the
        single attacking creature.
        """
        attacking = [o for o in self.state.battlefield if o.attacking]
        if len(attacking) != 1:
            return
        obj = attacking[0]
        self.state.fire_event(
            GameEvent(
                EventType.ATTACKS_ALONE,
                attacker=obj.name,
                player_id=obj.controller_id,  # RULE 508.1a: the attacker's controller
                instance_id=obj.instance_id,
                object_types=sorted(obj.type_words),
                # RULE 508.1b / 506.2: "attacks alone, defending player ..." names the one player it attacks (PAR-315).
                defending_player_id=getattr(self._defending_player(obj.combat_defender), "id", None),
            )
        )
    def _fire_unblocked_events(self) -> None:
        """RULE 509.1h: every attacking creature no creature blocked is "unblocked" once the
        declare-blockers step is over — the moment "whenever ~ attacks and isn't blocked"
        triggers. One event per such attacker."""
        for obj in list(self.state.battlefield):
            if obj.attacking and not (obj.is_blocked or obj.blocked_by):
                self.state.fire_event(
                    GameEvent(
                        EventType.ATTACKER_UNBLOCKED,
                        attacker=obj.name,
                        player_id=obj.controller_id,
                        instance_id=obj.instance_id,
                        object_types=sorted(obj.type_words),
                        # RULE 508.1b: "defending player discards ..." (PAR-208) names the player this attacker attacks.
                        defending_player_id=getattr(self._defending_player(obj.combat_defender), "id", None),
                    )
                )
    def _fire_player_attacked_events(self) -> None:
        """RULE 506.4's "a player attacks you with one or more creatures" —
        see `EventType.PLAYER_ATTACKED`'s docstring for why this needs its
        own aggregate event rather than reusing `ATTACKS`. Groups every
        currently-attacking creature by (its controller, the player it's
        attacking) and fires one event per group.
        """
        counts: dict[tuple[str, str], int] = {}
        for obj in self.state.battlefield:
            if not obj.attacking:
                continue
            spec = obj.combat_defender
            if not spec or spec.get("kind") != "player":
                continue
            key = (obj.controller_id, spec["id"])
            counts[key] = counts.get(key, 0) + 1
        declared: dict[str, list[int]] = {}
        #: The players each declaration *defends against* — a player attacked, or the controller of an attacked
        #: planeswalker (RULE 508.1b): "when you attack enchanted opponent or a planeswalker they control".
        defended: dict[str, list[str]] = {}
        for obj in self.state.battlefield:
            if obj.attacking and obj.controller_id is not None:
                declared.setdefault(obj.controller_id, []).append(obj.instance_id)
                spec = obj.combat_defender or {}
                if spec.get("kind") == "player":
                    defended.setdefault(obj.controller_id, []).append(spec["id"])
                elif spec.get("kind") == "planeswalker":
                    walker = self.state.find_object(spec.get("instance_id"))
                    if walker is not None and walker.controller_id is not None:
                        defended.setdefault(obj.controller_id, []).append(walker.controller_id)
        for attacker_id, ids in declared.items():
            # The players this declaration attacks (RULE 508.1), for "whenever a player attacks
            # one or more of your opponents" — a planeswalker or battle is not a player.
            defender_ids = list(dict.fromkeys(d for (a, d) in counts if a == attacker_id))
            self.state.fire_event(
                GameEvent(EventType.ATTACKERS_DECLARED, player_id=attacker_id,
                          attacker_ids=list(ids), count=len(ids), defending_player_ids=defender_ids,
                          defended_player_ids=list(dict.fromkeys(defended.get(attacker_id, []))))
            )
        # RULE 508.1b: each attacker is declared against exactly one player, planeswalker or battle, so the attackers of
        # one declaration split into disjoint groups by defender. A quantity-threshold head ("two or more creatures
        # attack a player") is a separate trigger event for each such group (RULE 603.2).
        groups: dict[tuple[str, str, str], list[str]] = {}
        for obj in self.state.battlefield:
            spec = obj.combat_defender
            if not (obj.attacking and spec and obj.controller_id is not None):
                continue
            kind = spec.get("kind")
            defender_id = spec.get("id") if kind == "player" else spec.get("instance_id") or spec.get("id")
            groups.setdefault((obj.controller_id, kind, defender_id), []).append(obj.instance_id)
        for (attacker_id, kind, defender_id), ids in groups.items():
            if kind == "player":
                defending_player_id = defender_id
            else:
                permanent = self.state.find_object(defender_id)
                defending_player_id = getattr(permanent, "controller_id", None)
            self.state.fire_event(
                GameEvent(EventType.ATTACKERS_AT_DEFENDER, player_id=attacker_id, attacker_ids=list(ids),
                          count=len(ids), defender_kind=kind, defender_id=defender_id,
                          defending_player_id=defending_player_id)
            )
        announced: set[str] = set()
        for (attacker_id, defender_id), count in counts.items():
            self.state.fire_event(
                GameEvent(
                    EventType.PLAYER_ATTACKED,
                    attacking_player_id=attacker_id,
                    defending_player_id=defender_id,
                    count=count,
                    # RULE 508.3d / 603.2c: "whenever one or more <group> you control attack" triggers once for the
                    # declaration, so only the first per-defender event of an attacker may fire a group-scoped head.
                    first_of_declaration=attacker_id not in announced,
                )
            )
            announced.add(attacker_id)
    def _can_block_without_payment(self, player, blocker, attacker):
        if not self.can_block(player, blocker, attacker):
            return False
        if attacker.instance_id in combat.blocking_attacker_ids(blocker):
            return True
        return (
            (combat.blocking_attacker_ids(blocker) or not continuous.block_tax_per_creature(self.state))
            and not any(combat.block_cost_applies(self.state, blocker, attacker, entry)
                        for entry in combat.combat_restrictions(blocker, "block_cost")
                        if entry.get("payment") or entry.get("amount"))
        )

    def _required_block_is_possible(self, player, blocker, attacker):
        if not self._can_block_without_payment(player, blocker, attacker):
            return False
        if not (combat.combat_restrictions(blocker, "companion_block") or
                combat.combat_restrictions(blocker, "cant_block_alone")):
            return True
        candidates = [
            other for other in self.state.permanents_controlled_by(player.id)
            if other is blocker or combat.blocking_attacker_ids(other)
            or any(self._can_block_without_payment(player, other, target) for target in self.attackers)
        ]
        return combat.can_join_combat_group(blocker, candidates, "block")

    def _enforce_block_requirements(self) -> None:
        """RULE 509.1c/d: a blocking *requirement* — the mirror image of the
        RULE 509.1a/b restrictions above — constrains the defending player's
        declared blocks. Checked as they try to leave the declare-blockers
        step, mirroring `_enforce_attacks_if_able`'s "leaving
        declare_attackers" hook (`declare_blockers` is additive too, so
        there's no other "I'm done" signal).

        Two shapes, both read off live board state rather than tracked
        separately: the standing attacker-side statics ("~ must be blocked
        if able." / "All creatures able to block ~ do so.", synthetic flag
        keywords exactly like `attacks_if_able`), and the resolve-time
        pairwise "target creature blocks ~ this turn if able." (a
        `must_block_target` `combat_restriction` naming a specific attacker
        by instance id, `GrantCombatRestrictionEffect`'s
        ``restrict_to_source``).

        A requirement only binds a defending creature through `can_block`,
        which already reflects every restriction *and* every remaining
        block capacity (`combat.has_block_capacity`) — so a creature already
        fully committed elsewhere is correctly excused, matching RULE
        509.1c's "obey as many requirements as possible" when two collide,
        without a full requirement-satisfaction optimizer.
        """
        for attacker in self.attackers:
            must_any = combat.has(attacker, "must_be_blocked")
            must_all = combat.has(attacker, "all_must_block")
            # RULE 509.1c: "must be blocked by exactly one creature if able" (Nacatl War-Pride) — a block by
            # none (while some creature could) or by more than one both fail the requirement.
            must_one = combat.has(attacker, "must_be_blocked_by_exactly_one")
            if not must_any and not must_all and not must_one:
                continue
            defender = self._defending_player(attacker.combat_defender)
            if defender is None:
                continue
            candidates = [
                o for o in self.state.permanents_controlled_by(defender.id)
                if self._required_block_is_possible(defender, o, attacker)
            ]
            if must_all:
                for candidate in candidates:
                    if attacker.instance_id not in combat.blocking_attacker_ids(candidate):
                        raise ValueError(f"{candidate.name} must block {attacker.name}")
            elif must_any and candidates and not attacker.blocked_by:
                raise ValueError(f"{attacker.name} must be blocked if able")
            if must_one and (len(attacker.blocked_by) > 1 or (not attacker.blocked_by and candidates)):
                raise ValueError(f"{attacker.name} must be blocked by exactly one creature if able")

        for obj in self.state.permanents():
            # RULE 509.1c: "blocks this turn if able" — blocks any attacker it legally can (one is enough).
            if combat.combat_restrictions(obj, "must_block_if_able") and not combat.blocking_attacker_ids(obj):
                defender = self.state.player_by_id(obj.controller_id)
                for attacker in self.attackers:
                    if self._required_block_is_possible(defender, obj, attacker):
                        raise ValueError(f"{obj.name} must block this turn if able")
            for entry in combat.combat_restrictions(obj, "must_block_target"):
                attacker_id = (entry.get("filter") or {}).get("instance_id")
                if attacker_id is None:
                    continue
                attacker = self.state.find_object(attacker_id)
                if (
                    attacker is None
                    or not attacker.attacking
                    or attacker.instance_id in combat.blocking_attacker_ids(obj)
                ):
                    continue
                defender = self.state.player_by_id(obj.controller_id)
                if self._required_block_is_possible(defender, obj, attacker):
                    raise ValueError(
                        f"{obj.name} must block {attacker.name} this turn if able"
                    )
    def _combat_has_first_strikers(self) -> bool:
        """Whether any attacker or blocker has first or double strike (→ two
        damage steps, RULE 702.7e)."""
        return any(
            combat.has_first_strike(c) or combat.has_double_strike(c)
            for c in self._combat_creatures()
        )

    def _combat_creatures(self) -> list[GameObject]:
        """Every attacking or blocking creature (RULE 510.4's "attacking or
        blocking creature")."""
        return list(self.attackers) + [
            b for b in self.state.battlefield if combat.blocking_attacker_ids(b)
        ]
    def _deals_in_step(self, obj: GameObject, first_strike_step: bool) -> bool:
        """Whether ``obj`` deals damage in this combat-damage step.

        First-strike step: first strike *or* double strike (as the step
        begins). Regular step, RULE 510.4: a creature deals damage if it
        currently has double strike, or if it did *not* take part in the
        first-strike step. That participation is the exact record kept on
        ``GameState.first_strike_step_combatants`` (instance + zone visit, so
        a creature that left and returned is a new object, RULE 400.7), not
        its current keywords: a pure first-striker that lost first strike
        deals nothing more, and an ordinary creature that gained first strike
        since still deals its regular damage. With no first-strike step this
        combat (record ``None``), every combatant is ordinary.
        """
        if first_strike_step:
            return combat.has_first_strike(obj) or combat.has_double_strike(obj)
        if combat.has_double_strike(obj):
            return True
        record = self.state.first_strike_step_combatants
        return record is None or (obj.instance_id, obj.zone_incarnation) not in record
    def _deal_combat_damage_step(self, first_strike_step: bool) -> bool:
        """Assign (RULE 510.1) and deal (RULE 510.2) one combat damage step. Returns True when the step is
        suspended on players dividing their creatures' damage (MEC-186, `combat_damage_division`): nothing is
        dealt until the last division is answered."""
        ask = self.state.interactive_combat_damage
        # RULE 510.1: who assigns how much, and to whom, before anything is dealt. Each plan is
        # (source, power, role, targets): role "blocked" (an attacker with blockers), "blocker" (a blocker's
        # attackers) or "unblocked" (its defender, or nothing for a bare swing).
        plans: list[tuple[GameObject, int, str, list[Any]]] = []
        unblocked_optional: set[int] = set()  # attackers that may assign "as though it weren't blocked" (BUG-109)
        # RULE 510.1: prohibited sources assign nothing, even if damage cannot be prevented.
        for attacker in self.attackers:
            if (getattr(attacker, "temp_assign_no_combat_damage", False)
                    or not self._deals_in_step(attacker, first_strike_step)):
                continue
            power = (
                attacker.toughness or 0
                if combat.combat_restrictions(attacker, "damage_uses_toughness")
                else attacker.power or 0
            )
            if power <= 0:
                continue
            living = [
                b
                for b in (self.state.find_object(i) for i in attacker.blocked_by)
                if b is not None and b in self.state.battlefield
            ]
            # BUG-109: "You may have this creature assign its combat damage as though it weren't blocked." Where players
            # are asked (``ask``) and a blocker is left to divide among, it is the attacking player's choice (RULE 510.1c,
            # decided in ``division.attacker_decision``); otherwise the engine takes it, as it always has.
            as_unblocked = bool(combat.combat_restrictions(attacker, "damage_as_unblocked"))
            optional_unblocked = as_unblocked and ask and bool(living)
            if (attacker.is_blocked or attacker.blocked_by) and (not as_unblocked or optional_unblocked):
                # Blocked (RULE 509.1h: it stays blocked even if every blocker
                # has left) — damage goes to whatever blockers remain, with
                # trample overflow to the defender.
                plans.append((attacker, power, "blocked", living))
                if optional_unblocked:
                    unblocked_optional.add(attacker.instance_id)
            else:
                defender = self._resolve_combat_defender(attacker.combat_defender)
                plans.append((attacker, power, "unblocked", [] if defender is None else [defender]))  # None: bare swing

        # Blockers strike the attacker(s) they're blocking (RULE 510.1c).
        for blocker in self.state.battlefield:
            attacker_ids = combat.blocking_attacker_ids(blocker)
            if (not attacker_ids or getattr(blocker, "temp_assign_no_combat_damage", False)
                    or not self._deals_in_step(blocker, first_strike_step)):
                continue
            power = (
                blocker.toughness or 0
                if combat.combat_restrictions(blocker, "damage_uses_toughness")
                else blocker.power or 0
            )
            if power <= 0:
                continue
            blocked_attackers = [
                a
                for a in (self.state.find_object(i) for i in attacker_ids)
                if a is not None and a in self.state.battlefield
            ]
            plans.append((blocker, power, "blocker", blocked_attackers))

        # RULE 702.19b / 510.1e: lethal damage to a blocker counts what other creatures assign it in this same step.
        # ``possible`` is the most they could assign; the rows that are certain accumulate in ``certain`` as plans
        # without a choice are settled. A trampling creature goes after every other plan so it sees all of those.
        possible: dict[int, list[tuple[int, int, bool]]] = {}  # target id -> (source id, power, deathtouch)
        for source, power, role, targets in plans:
            if role != "unblocked":
                for target in targets:
                    possible.setdefault(target.instance_id, []).append(
                        (source.instance_id, power, combat.has_deathtouch(source)))
            # RULE 702.19c: damage other creatures assign the attacked planeswalker counts toward its loyalty. An
            # unblocked attacker can assign it all of its damage, a blocked one only if it tramples.
            walker = self._attacked_planeswalker(source) if role != "blocker" else None
            if walker is not None and (role == "unblocked" or combat.tramples(source)):
                possible.setdefault(walker.instance_id, []).append(
                    (source.instance_id, power, combat.has_deathtouch(source)))
        # (target, amount, source) gathered before anything is dealt, kept in plan order.
        rows_by_plan: dict[int, list[tuple[Any, int, GameObject]]] = {}
        decisions: list[dict[str, Any]] = []

        def others_to(target: GameObject, source: GameObject, rows: bool) -> list[tuple[int, bool]]:
            if rows:  # certain: what already-settled plans assign it
                return [(amount, combat.has_deathtouch(src)) for plan_rows in rows_by_plan.values()
                        for t, amount, src in plan_rows if t is target and src is not source]
            return [(amount, dt) for sid, amount, dt in possible.get(target.instance_id, []) if sid != source.instance_id]

        def leans_on_others(index: int) -> bool:
            """Whether the division depends on what the other creatures assign: a trampling attacker's blocker floors
            (RULE 702.19b) and a planeswalker's loyalty floor (RULE 702.19c, also for an unblocked attacker)."""
            source, _, role, _ = plans[index]
            return role != "blocker" and combat.tramples(source) and (
                role == "blocked" or combat.has_trample_over_planeswalkers(source))

        for index in sorted(range(len(plans)), key=leans_on_others):  # stable: False (no trample) first
            source, power, role, targets = plans[index]
            if role == "unblocked" and not leans_on_others(index):
                rows_by_plan[index] = [(targets[0], power, source)] if targets else []
            elif role in ("blocked", "unblocked"):
                walker = self._attacked_planeswalker(source)
                reach = targets if role == "blocked" else []  # the blockers; an unblocked attacker has none
                certain = {b.instance_id: others_to(b, source, True) for b in reach}
                if walker is not None:
                    certain[walker.instance_id] = others_to(walker, source, True)
                optional_unblocked = source.instance_id in unblocked_optional
                if optional_unblocked:
                    # The default (what a bot or any automation answers) is the effect applied: all of it to what it attacks.
                    defender = self._resolve_combat_defender(source.combat_defender)
                    auto = [(defender, power, source)] if defender is not None else []
                else:
                    auto = self._assign_blocked_attacker(source, power, reach, certain)
                decision = division.attacker_decision(
                    self, source, power, reach, auto,
                    {t.instance_id: others_to(t, source, False) for t in reach + ([walker] if walker else [])},
                    as_unblocked=optional_unblocked) if ask else None
                if decision is not None:
                    decisions.append(decision)
                    rows_by_plan[index] = []
                else:
                    rows_by_plan[index] = auto
            else:
                auto = self._split_blocker_damage(source, power, targets)
                decision = division.blocker_decision(self, source, power, targets, auto) if ask else None
                if decision is not None:
                    decisions.append(decision)
                    rows_by_plan[index] = []
                else:
                    rows_by_plan[index] = auto
        assignments = [row for index in range(len(plans)) for row in rows_by_plan[index]]

        if decisions:
            division.open_division(self, first_strike_step=first_strike_step, fixed=assignments, decisions=decisions)
            return True
        self._apply_combat_damage(assignments)
        return False

    def _resume_combat_damage_division(self) -> None:
        """Deal the divided step once every division is answered (RULE 510.2), then finish what the suspended
        step still owed: state-based actions, and the regular step of a step-less first-strike pass."""
        pending = self.state.combat_damage_division
        if pending is None or self.state.pending_choice or not pending["ready"]:
            return
        self.state.combat_damage_division = None
        rows = pending["fixed"] + pending["answered"]
        self._apply_combat_damage(division.deserialize_assignments(self.state, rows))
        self.rules.check_state_based_actions()
        if pending["first_strike_step"] and pending["then_regular"]:
            if self._deal_combat_damage_step(first_strike_step=False):
                return
            self.rules.check_state_based_actions()
    def _split_blocker_damage(
        self, blocker: GameObject, power: int, attackers: list[GameObject]
    ) -> list[tuple[Any, int, GameObject]]:
        """Divide ``blocker``'s power among every attacker it's blocking (RULE
        510.1d: "divided as its controller chooses among the attacking
        creatures it's blocking") — the default when nobody chooses (MEC-186): an auto-pick even split (remainder to the
        earliest-blocked attackers), the same non-interactive simplification
        `_sacrifice_candidate` and friends already make elsewhere for a choice
        this engine has no UI to ask interactively. Degenerates to the
        ordinary single-attacker case unchanged (the overwhelming majority):
        the whole ``power`` goes to that one attacker, exactly as before
        RULE 509.1b multi-block grants existed.

        RULE 702.22k reroutes *this* choice to the active player (the
        attacker's controller) whenever Banding is involved — unlike RULE
        702.22j's sibling in `_assign_blocked_attacker`, that reroute has
        no observable effect here: the even-split simplification above is
        already choice-neutral (any chooser reaches the identical split),
        so there's nothing for the active-player-chooses case to change.
        (MEC-88)
        """
        if not attackers:
            return []
        base, extra = divmod(power, len(attackers))
        out: list[tuple[Any, int, GameObject]] = []
        for index, attacker in enumerate(attackers):
            amount = base + (1 if index < extra else 0)
            if amount > 0:
                out.append((attacker, amount, blocker))
        return out
    def _assign_blocked_attacker(
        self, attacker: GameObject, power: int, blockers: list[GameObject],
        shared: Optional[dict[int, list[tuple[int, bool]]]] = None,
    ) -> list[tuple[Any, int, GameObject]]:
        """The default division of a blocked attacker's ``power`` across its blockers, used whenever no player
        divides it (MEC-186: RULE 510.1c has no assignment order, the controller chooses freely): lethal-first
        in block order, trampling the excess onto the defender
        if it has trample (RULE 702.19), else soaking the remainder on the last
        blocker. Deathtouch shrinks "lethal" to 1 (RULE 702.2b) so trample
        needs assign only 1 per blocker before spilling over.

        RULE 702.22j: if ``attacker`` or any of ``blockers`` has Banding,
        this order is chosen by the *defending* player instead of the
        attacker's controller — `_assign_blocked_attacker_evenly` below,
        not this lethal-first order (which is what favours the attacker,
        killing blockers efficiently before anything spills to the
        defender). Single-blocker blocks are unaffected either way: there
        is no order to choose between one recipient. (MEC-88)

        ``shared`` (blocker instance id to the damage other creatures certainly assign it this step) lowers a
        trampler's lethal floor (RULE 702.19b: damage from other creatures assigned during the same combat damage
        step is taken into account), so none of its damage is wasted past lethal.
        """
        shared = shared or {}
        out: list[tuple[Any, int, GameObject]] = []
        trample = combat.tramples(attacker)
        if not blockers:
            # Every blocker gone (RULE 702.19d), or none was ever there (an unblocked attacker that trample over
            # planeswalkers still divides, RULE 702.19c/e): only trample reaches what it attacks.
            return self._assign_trample_excess(attacker, power, shared) if trample else out

        if len(blockers) > 1 and (
            combat.has_banding(attacker) or any(combat.has_banding(b) for b in blockers)
        ):
            return self._assign_blocked_attacker_evenly(attacker, power, blockers)

        remaining = power
        for index, blocker in enumerate(blockers):
            if remaining <= 0:
                break
            last = index == len(blockers) - 1
            lethal = combat.lethal_damage(blocker, attacker)
            if trample:
                lethal = division.uncovered_lethal(lethal, shared.get(blocker.instance_id, []))
                amount = min(remaining, lethal)
            else:
                amount = remaining if last else min(remaining, lethal)
            if amount > 0:
                out.append((blocker, amount, attacker))
                remaining -= amount
        if trample and remaining > 0:
            out += self._assign_trample_excess(attacker, remaining, shared)
        return out

    def _assign_trample_excess(
        self, attacker: GameObject, amount: int, shared: dict[int, list[tuple[int, bool]]]
    ) -> list[tuple[Any, int, GameObject]]:
        """The default division of the ``amount`` a trampling attacker has left past its blockers (RULE 702.19b). What it
        attacks takes it all, except that a planeswalker attacked by a creature with trample over planeswalkers takes
        only the loyalty the other creatures leave (``shared``, RULE 702.19c) and its controller the rest: the one
        division that is always legal and uses the keyword."""
        targets = division.excess_recipients(self, attacker)
        if not targets:
            return []
        first, rest = targets[0][0], targets[1:]
        to_first = amount
        if rest:
            loyalty = max(0, first.counters.get("loyalty", 0))
            to_first = min(amount, division.uncovered_loyalty(loyalty, shared.get(first.instance_id, [])))
        rows = [(first, to_first, attacker)] if to_first > 0 else []
        if rest and amount - to_first > 0:
            rows.append((rest[0][0], amount - to_first, attacker))
        return rows

    def _assign_blocked_attacker_evenly(
        self, attacker: GameObject, power: int, blockers: list[GameObject]
    ) -> list[tuple[Any, int, GameObject]]:
        """RULE 702.22j's defending-player-chosen order: split ``power``
        evenly among ``blockers`` (remainder to the earliest) — the same
        non-interactive even-split idiom `_split_blocker_damage` already
        uses for the symmetric RULE 510.1d choice, applied from the other
        side of the block. Deliberately assigns nothing to the defender
        even if ``attacker`` has trample: RULE 702.19's floor (lethal
        assigned to every blocker first) is a precondition for spillover,
        never an obligation to create it, and a defending player choosing
        this order has no reason to volunteer it just to let damage
        through past their own blockers. (MEC-88)
        """
        base, extra = divmod(power, len(blockers))
        out: list[tuple[Any, int, GameObject]] = []
        for index, blocker in enumerate(blockers):
            amount = base + (1 if index < extra else 0)
            if amount > 0:
                out.append((blocker, amount, attacker))
        return out
    def _apply_combat_damage(
        self, assignments: list[tuple[Any, int, GameObject]]
    ) -> None:
        """Deal one damage step's gathered assignments.

        RULE 120.3f/615.1/616: the *assignments* are only what combat tried to deal. Lifelink
        gain, the deathtouch mark and the aggregate "one or more creatures deal combat damage to
        a player" events (MEC-29/MEC-104, RULE 603.1) are derived from damage receipts written by
        `RulesEngine._finish_damage` -- recipient after redirection, amount after prevention -- and
        settled once per step by `RulesEngine.settle_damage_receipts`, even if a RULE 616.1e
        ordering choice suspends part of the step (the ledger lives on ``GameState``).
        """
        self.rules.deal_combat_damage(assignments)
    def _attacked_planeswalker(self, attacker: GameObject) -> Optional[GameObject]:
        """The planeswalker ``attacker`` is attacking, or None: it attacks a player or a battle, or the planeswalker has
        left combat (RULE 506.4: it left the battlefield or is no longer a planeswalker)."""
        spec = attacker.combat_defender or {}
        if spec.get("kind") != "planeswalker":
            return None
        walker = self._resolve_combat_defender(spec)
        return walker if walker is not None and walker.is_planeswalker else None

    def _resolve_combat_defender(self, spec: Optional[dict[str, Any]]) -> Optional[Any]:
        """Turn a stored ``combat_defender`` spec back into the live target.

        Returns the defending `Player`, the planeswalker or battle
        `GameObject`, or None (a bare swing / a defender that has since
        left). Robust to a rewind having swapped in a fresh state —
        everything is re-looked-up by id, never held by reference.
        """
        if not spec:
            return None
        if spec.get("kind") == "player":
            try:
                player = self.state.player_by_id(spec["id"])
            except KeyError:
                return None
            return None if player.has_lost else player
        if spec.get("kind") in ("planeswalker", "battle"):
            # Both resolve to the permanent itself; what differs is what
            # `RulesEngine.deal_damage` then does with it (loyalty counters
            # vs. RULE 310.6 defense counters), which it decides off the
            # object's own type rather than off this spec.
            obj = self.state.find_object(spec["instance_id"])
            if obj is not None and obj in self.state.battlefield:
                return obj
        return None

    def enlist_options(self, player: Player, attacker: GameObject) -> list[GameObject]:
        # RULE 702.154a: actual haste qualifies; permission to activate as
        # though the creature had haste applies only to activated abilities.
        if not combat.has(attacker, "enlist"):
            return []
        return [
            obj for obj in self.state.permanents_controlled_by(player.id)
            if obj is not attacker and obj.is_creature and not obj.tapped and not obj.attacking
            and (not obj.summoning_sick or combat.has_haste(obj))
        ]

    def declare_attackers(
        self, player: Player, declarations: list[Any], *, cost_choices: tuple[int, ...] = ()
    ) -> None:
        """Declare attackers (RULE 508), each against a chosen defender.

        Each entry is either a bare `GameObject` (the engine picks the
        defender when it is unambiguous) or a ``{"attacker": obj, "defender":
        spec, "exert": bool, "pay_attack_tax": bool, "enlist": list[GameObject]}`` dict, where ``spec`` is one of the entries
        `legal_defenders_for` returns (or None for a bare swing). Declaring is
        *additive* — the UI declares creatures one at a time so each can pick
        its own target below it — so repeated calls accumulate the combat.
        Taps each attacker and fires ATTACKS.

        ``exert=True`` is RULE 702.19a's own declare-time choice — "as it's
        declared as an attacker, its controller may exert it" — not a
        separate priority window or `pending_choice`, since real Magic asks
        it in the same breath as the attack declaration itself. Only legal
        for a creature that actually has exert (`combat.has(obj, "exert")`);
        a client offering it to anything else is a bug, not a choice, so this
        raises rather than silently ignoring it.
        """
        if player is not self.state.active_player:
            raise ValueError("only the active player declares attackers")
        if self.state.current_step != "declare_attackers":
            raise ValueError("not in the declare-attackers step")

        if any(isinstance(entry, dict) and entry.get("enlist") for entry in declarations):
            self.recompute_continuous_effects()
        legal = self.legal_defenders_for(player)
        resolved: list[tuple[GameObject, Optional[dict[str, Any]], bool]] = []
        pay_attack_tax = True
        enlistments: list[tuple[GameObject, GameObject]] = []
        for entry in declarations:
            if isinstance(entry, dict):
                obj = entry["attacker"]
                defender = entry.get("defender")
                exert = bool(entry.get("exert"))
                picks = entry.get("enlist", ())
                if picks and len(picks) > combat.keyword_instances(obj, "enlist"):
                    raise ValueError(f"{obj.name} cannot enlist that many creatures")
                options = self.enlist_options(player, obj) if picks else ()
                for enlisted in picks:
                    if enlisted not in options:
                        raise ValueError(f"{obj.name} cannot enlist that creature")
                    enlistments.append((obj, enlisted))
                # RULE 508.1g is a declaration-time choice. A client can
                # explicitly decline it, which leaves this submitted attack
                # illegal and, crucially, spends none of the player's mana.
                # Omitting the flag preserves the goldfish auto-pay default.
                pay_attack_tax = pay_attack_tax and bool(entry.get("pay_attack_tax", True))
            else:
                obj, defender, exert = entry, None, False
            # RULE 508.1a: a creature is declared as an attacker once per
            # combat — a second declaration of the same (still-untapped,
            # e.g. vigilant) creature must never re-run the declaration
            # (re-tap/re-fire ATTACKS/re-check dethrone). `legal_actions`
            # no longer offers an already-attacking creature at all (bug
            # report, 2026-09-04 — Frodo, Adventurous Hobbit's Vigilance
            # kept it re-offered, and a bot that takes every "attack" offer
            # re-declared it every poll, firing its trigger 953 times); this
            # is the same guard kept here too, for a client that submits a
            # stale offer anyway.
            if obj.attacking:
                raise ValueError(f"{obj.name} is already attacking")
            if exert and not combat.has(obj, "exert"):
                raise ValueError(f"{obj.name} doesn't have exert")
            assigned = self._assign_defender(obj, defender, legal)
            # RULE 508.1a is checked against the *assigned* defender, not just
            # "somebody" — "~ can't attack unless defending player controls an
            # Island" is only legal against the player who actually has one.
            if not self._can_attack(player, obj, self._defending_player(assigned), defender_kind=(assigned or {}).get("kind", "player")):
                raise ValueError(f"{obj.name} cannot attack")
            resolved.append((obj, assigned, exert))

        attacker_ids = {obj.instance_id for obj, _, _ in resolved}
        # RULE 508.1c: a per-combat count cap bounds the declaration from above, so it holds over the creatures
        # already declared plus this call's (declaring is additive) and is checked before anything is paid.
        capped_by = self._attack_cap_exceeded(
            self._declared_attack_pairs(attacker_ids) + [(obj, defender) for obj, defender, _ in resolved])
        if capped_by is not None:
            raise ValueError(f"{capped_by.name} limits how many creatures can attack each combat")
        # RULE 508.1a: "~ can only attack alone" -- the declaration (already declared plus this call's) may hold no other attacker.
        declared = {o.instance_id: o for o, _ in self._declared_attack_pairs(attacker_ids)} | {obj.instance_id: obj for obj, _, _ in resolved}
        if len(declared) > 1:
            lone = next((o for o in declared.values() if combat.combat_restrictions(o, "only_attack_alone")), None)
            if lone is not None:
                raise ValueError(f"{lone.name} can only attack alone")
        enlisted_ids = {obj.instance_id for _, obj in enlistments}
        if len(attacker_ids) != len(resolved):
            raise ValueError("duplicate attacker")
        if attacker_ids & enlisted_ids or len(enlisted_ids) != len(enlistments):
            raise ValueError("an enlisted creature must be a distinct nonattacker")

        combat.validate_combat_companions([obj for obj, _, _ in resolved], "attack")
        entries = [entry for obj, _, _ in resolved for entry in combat.combat_restrictions(obj, "attack_cost")]
        for obj, defender, _ in resolved:
            defending = self._defending_player(defender)
            protected_id = defending.id if defending else None
            tax = continuous.attack_tax_per_creature_for(
                self.state, protected_id, (defender or {}).get("kind", "player"), attacker=obj, payment="life"
            )
            if tax:
                entries.append({"payment": "life", "count": tax})
        draft = {
            "verb": "attack",
            "entries": [{"attacker": obj.instance_id, "defender": defender, "exert": exert,
                         "enlist": [other.instance_id for source, other in enlistments if source is obj],
                         "pay_attack_tax": pay_attack_tax}
                        for obj, defender, exert in resolved],
        }
        life, slots = combat_payments.payment_slots(self, player, entries, attacker_ids | enlisted_ids)
        if (life or slots) and not pay_attack_tax:
            raise ValueError("attack costs declined")
        payments = combat_payments.select_permanents(self, player, slots, draft, cost_choices)
        if payments is None:
            return

        # RULE 508.1g attack tax (Propaganda / Ghostly Prison / Windborn
        # Muse): "creatures can't attack you unless their controller pays {N}
        # for each creature they control that's attacking you." Summed over
        # every taxed defending player in this declaration and auto-paid from
        # the active player's mana (floating first, then an auto-tap plan) —
        # the same "make the cost happen so the card functions" treatment
        # `_auto_tap_for_cast_if_needed` gives spell costs in a solo/goldfish
        # session. If it genuinely can't be paid, the whole declaration is
        # illegal (RULE 508.1g — those attackers are removed from combat).
        tax_total = 0
        for _obj, _defender, _exert in resolved:
            defending = self._defending_player(_defender)
            defender_kind = str((_defender or {}).get("kind", "player"))
            tax_total += continuous.attack_tax_per_creature_for(
                self.state, defending.id if defending else None, defender_kind, attacker=_obj
            )
        # RULE 508.1g: "can't attack unless its controller pays {N}" (Brainwash, Qal Sisma Behemoth) is the declaring
        # player's own cost for that creature, paid in the same declaration as the tax above.
        for _obj, _defender, _exert in resolved:
            tax_total += combat.attack_cost_for(self.state, _obj)
        if tax_total > 0:
            if not pay_attack_tax:
                raise ValueError("attack tax declined; those creatures cannot be declared as attackers")
            tax_cost = ManaCost.parse(f"{{{tax_total}}}")
            if not player.mana_pool.can_pay(tax_cost):
                try:
                    self.auto_tap_for(
                        player, cost=tax_cost,
                        reserved_ids=enlisted_ids | {obj.instance_id for obj, _, _ in resolved
                                                    if not combat.has_vigilance(obj)}
                        | {obj.instance_id for payment, obj in payments if payment == "tap"},
                        reserved_permanents=attacker_ids | enlisted_ids | {o.instance_id for _, o in payments},
                        reserved_life=life,
                    )
                except ValueError:
                    raise ValueError(
                        f"cannot pay the {{{tax_total}}} attack tax to declare these attackers"
                    )
            if not player.mana_pool.can_pay(tax_cost):
                raise ValueError(
                    f"cannot pay the {{{tax_total}}} attack tax to declare these attackers"
                )
            player.mana_pool.pay(tax_cost)


        combat_payments.pay(self, player, life, payments)
        # RULE 508.1k: a selected creature that left to pay a cost never becomes an attacker.
        resolved = [(obj, defender, exert) for obj, defender, exert in resolved
                    if obj.controller_id == player.id and obj in self.state.permanents()]
        surviving = {obj.instance_id for obj, _, _ in resolved}
        enlistments = [(obj, enlisted) for obj, enlisted in enlistments if obj.instance_id in surviving]

        # RULE 508.1: all attackers are declared at once, so every one is "attacking" before any ATTACKS event fires;
        # an "at least one other creature attacks" intervening-if (Glimmer Lens) must see the whole declaration.
        for obj, _defender, _exert in resolved:
            obj.attacking = True
        # RULE 508.1f / 603.2c: the declaration taps every attacker at once, so "one or more permanents become tapped"
        # sees them as one batch. Vigilance (RULE 702.21b): attacking doesn't cause it to tap.
        with self.state.simultaneous():
            for obj, _defender, _exert in resolved:
                if not combat.has_vigilance(obj):
                    # RULE 508.1f: tagged so "becomes tapped, if it isn't being declared as an attacker" (Verity Circle) can tell
                    # the declaration tap from any other tap.
                    self.rules.set_tapped(obj, True, reason=TAP_REASON_ATTACK)
            for _, enlisted in enlistments:
                self.rules.set_tapped(enlisted, True, reason="enlist", tapper_id=player.id)
        if enlistments:
            self.recompute_continuous_effects()
            for attacker, enlisted in enlistments:
                self.rules._queue_enlist(attacker, enlisted)
        for obj, defender, exert in resolved:
            obj.attacking = True
            obj.attacked_this_turn = True  # PAR-28 RULE 702.142a (Boast)
            obj.times_attacked_this_turn += 1
            obj.combat_defender = defender
            self.state.fire_event(
                GameEvent(
                    EventType.ATTACKS,
                    attacker=obj.name,
                    # RULE 400.7 / 603.7: retain the original saddle visits even
                    # if the Mount leaves before its attack ability resolves.
                    zone_incarnation=obj.zone_incarnation,
                    crewed_by_visits=(list(obj.crewed_by_incarnations.items())
                                      if obj.crewed_turn == self.state.internal_turn.number else []),
                    saddled_by_visits=(list(obj.saddled_by_incarnations.items())
                                       if obj.saddled_by[0] == self.state.internal_turn.number else []),
                    player_id=player.id,  # RULE 508.1a: the attacker's controller
                    instance_id=obj.instance_id,
                    object_types=sorted(obj.type_words),
                    # RULE 205.3: the subtypes it had as it was declared ("attacked with a Spacecraft this turn").
                    subtypes=sorted(continuous.derived_subtype_words(obj)),
                    is_token=obj.is_token,  # "attacked with a token" history (Neyali)
                    # RULE 508.1a/Raid: only a *declared* attacker counts as "attacked this
                    # turn" (`GameState.players_attacked_this_turn`); an attacking
                    # entry instead fires the distinct ENTERS_ATTACKING event.
                    declared=True,
                    defender_kind=(defender or {}).get("kind", "player"),
                    # "…destroy target artifact or enchantment defending
                    # player controls." (Kogla, the Titan Ape, MEC-43) — the
                    # already-resolved defending player (`_defending_player`
                    # just above, RULE 508.1a's own legality check reads the
                    # same value), so a per-attacker trigger's own target
                    # can be scoped to it without re-deriving it from
                    # `combat_defender` a second time at resolution.
                    defending_player_id=getattr(self._defending_player(defender), "id", None),
                )
            )
            if exert:
                # RULE 702.19b: "doesn't untap during its controller's next
                # untap step" — a one-time consequence consumed by
                # `_step_untap`, not the sticky `skip_untap` toggle. Shared
                # with an "Exert ~" activation cost (`exert_permanent`), which
                # also snapshots Combat Celebrant's "already exerted" guard.
                self.exert_permanent(player, obj)
            # RULE 702.107: Dethrone's own per-firing dynamic check — see
            # `RulesEngine.check_dethrone` for why this can't go through the
            # ordinary annihilator/afflict/bushido `TriggeredAbility` path.
            self.rules.check_dethrone(obj)
            self.rules._check_myriad(obj)  # RULE 702.116a
    #: RULE 702.49c: an unblocked attacker exists from the declare blockers
    #: step through the end of combat step (BUG-30 keeps combat state until
    #: the end of combat step is left).
    NINJUTSU_STEPS = ("declare_blockers", "first_strike_damage", "combat_damage", "end_combat")

    def ninjutsu_unblocked_attackers(self, player: Player) -> list[GameObject]:
        """RULE 702.49a/c: the attackers ``player`` controls that count as
        unblocked right now (none outside the declare-blockers..end-of-combat
        window, none while a split-second spell is on the stack)."""
        if self.state.current_step not in self.NINJUTSU_STEPS:
            return []
        # RULE 509.1h: no attacker is "unblocked" until blockers are declared.
        if self.state.current_step == "declare_blockers":
            from ..cast_timing import all_blockers_declared  # function-scoped: cast_timing reads engine state

            if not all_blockers_declared(self):
                return []
        if continuous.split_second_active(self.state):  # RULE 702.61b
            return []
        return [
            o for o in self.state.battlefield
            if o.attacking and o.controller_id == player.id and not (o.is_blocked or o.blocked_by)
        ]

    def _commander_ninjutsu_ready(self, player: Player, obj: GameObject) -> bool:
        """RULE 702.49 (commander ninjutsu, Yuriko): ``obj`` is a commander in ``player``'s command zone that carries it."""
        return bool(getattr(obj, "commander_ninjutsu", False) and obj.is_commander and obj in player.command)

    def _ninjutsu_cost(self, obj):
        printed = getattr(obj, "ninjutsu_cost", None)
        granted = continuous.zone_keyword_cost(self.state, obj, "ninjutsu")
        return printed or (ManaCost.parse(granted) if granted is not None else None)

    def ninjutsu(self, player: Player, ninja: GameObject, returned_attacker: GameObject) -> None:
        """RULE 702.49a Ninjutsu: an *activated* ability (RULE 602) that
        functions only while the card is in hand: "[cost], Reveal this card
        from your hand, Return an unblocked attacking creature you control to
        its owner's hand: Put this card onto the battlefield from your hand
        tapped and attacking."

        The costs are paid now (RULE 602.2b); the ability goes on the stack
        and the Ninja enters on resolution (`NinjutsuEffect`), so the
        opponent can respond (RULE 117). It is not a special action, so it
        needs priority (enforced in the session) and split second forbids it
        (RULE 702.61b). The Ninja attacks whatever the returned creature was
        attacking (RULE 702.49d, captured here).
        """
        # PAR-256: "ninjutsu abilities you activate cost {N} less to activate" (Silver-Fur Master).
        cost = self._keyword_cost_adjusted(self._ninjutsu_cost(ninja), "ninjutsu", player, ninja)
        if cost is None:
            raise ValueError(f"{ninja.name} has no ninjutsu")
        # RULE 702.49d / 903.3: "commander ninjutsu" also works from the command zone, for the commander it is printed on.
        from_zone = Zone.COMMAND if self._commander_ninjutsu_ready(player, ninja) else Zone.HAND
        if (ninja not in player.hand and from_zone is Zone.HAND) or ninja.owner_id != player.id:
            raise ValueError(f"{ninja.name} is not in hand")
        if returned_attacker not in self.ninjutsu_unblocked_attackers(player):
            raise ValueError(f"{returned_attacker.name} is not an unblocked attacker you control")
        if not player.mana_pool.can_pay(cost):
            raise ValueError("cannot pay the ninjutsu cost")

        # RULE 602.2b: pay every cost on activation.
        player.mana_pool.pay(cost)
        defender = returned_attacker.combat_defender  # RULE 702.49d, before leaving combat
        self.rules.return_to_hand(returned_attacker)  # RULE 702.49a's own cost
        # RULE 702.49a: reveal as part of paying the cost without moving the card.
        if from_zone is Zone.HAND:
            self.state.reveal_card(ninja, player.id)

        from ..effects.ninjutsu import NinjutsuEffect  # function-scoped: effects import engine types

        item = StackItem(
            kind="ability",
            controller_id=player.id,
            effects=[NinjutsuEffect(ninja.instance_id, player.id, ninja.zone_incarnation, defender, from_zone)],
            description=f"Ninjutsu: put {ninja.name} onto the battlefield tapped and attacking",
            source=ninja,
            category="activated_ability",
        )
        self.state.stack.append(item)
        self.state.fire_event(
            GameEvent(
                EventType.ACTIVATED_ABILITY,
                player_id=player.id, controller_id=player.id,
                instance_id=ninja.instance_id, ability_keyword="ninjutsu",
                object_types=sorted(ninja.type_words),
                stack_id=item.stack_id,
            )
        )
        # RULE 117.3c: taking an action reclaims priority for its taker.
        self.give_priority(player)
    def _assign_defender(
        self, obj: GameObject, defender: Any, legal: list[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        """Validate/normalize an attacker's declared defender (RULE 508.1a).

        With no defender given: auto-assign when exactly one is legal (the
        common two-player case — no need to make the player pick), a bare
        swing when none is legal (solo goldfish), and an error when the
        choice is ambiguous (2+ legal defenders — the UI must pass one).
        """
        if defender is None:
            if not legal:
                return None
            if len(legal) == 1:
                return dict(legal[0])
            raise ValueError(f"{obj.name} must choose which defender to attack")
        spec = self._defender_spec(defender)
        if not any(self._same_defender(spec, cand) for cand in legal):
            raise ValueError(f"{obj.name} cannot attack that defender")
        return spec
    @staticmethod
    def _defender_spec(defender: Any) -> dict[str, Any]:
        """Coerce a Player / planeswalker or battle `GameObject` / spec dict
        → a spec."""
        if isinstance(defender, dict):
            return dict(defender)
        if isinstance(defender, Player):
            return {"kind": "player", "id": defender.id, "label": defender.name}
        if isinstance(defender, GameObject):
            return {
                # RULE 310.5: a battle is its own defender kind — combat
                # damage to it removes defense counters (310.6) rather than
                # loyalty, and its "defending player" is its protector
                # (310.8d), neither of which the planeswalker branch does.
                "kind": "battle" if defender.is_battle else "planeswalker",
                "instance_id": defender.instance_id,
                "label": defender.name,
            }
        raise ValueError(f"invalid defender: {defender!r}")
    @staticmethod
    def _same_defender(a: dict[str, Any], b: dict[str, Any]) -> bool:
        if a.get("kind") != b.get("kind"):
            return False
        if a.get("kind") == "player":
            return a.get("id") == b.get("id")
        return a.get("instance_id") == b.get("instance_id")
    def _can_attack(
        self, player: Player, obj: GameObject, defending_player: Optional[Player] = None, *, defender_kind: str = "player"
    ) -> bool:
        """RULE 508.1a: whether ``obj`` may be declared as an attacker.

        ``defending_player`` is only needed by the *conditional* restrictions
        ("~ can't attack unless defending player controls an Island") — it
        can't be folded into the standing restriction at recompute time
        because it isn't known until a defender is assigned. Passing ``None``
        (the offer-time callers: `legal_actions`, `_enforce_attacks_if_able`)
        asks the weaker question "could this attack *somebody*", so a
        creature stays offered as long as at least one legal defender
        satisfies its condition; `declare_attackers` re-checks against the
        actual chosen defender.
        """
        return (
            player.id not in self.state.players_cant_attack_this_turn
            and self.state.pile_combat_limit_allows("attack", obj)  # PAR-330: only the chosen pile may attack
            and obj.controller_id == player.id
            and obj.is_creature
            and obj in self.state.permanents()  # RULE 702.26c: excludes a phased-out creature
            and not obj.tapped
            # Haste (RULE 702.10b) lets a creature attack the turn it arrives.
            and (not obj.summoning_sick or combat.has_haste(obj))
            # Defender (RULE 702.3b) can never attack — unless something
            # grants "can attack as though it didn't have defender" (RULE
            # 508.1a permission, Colossus of Akros). The keyword itself
            # stays: this lifts the attack restriction only.
            and (
                not combat.has_defender(obj)
                or self._defender_attack_permission(obj, player, defending_player, defender_kind)
            )
            # "~ can't attack." / "enchanted creature can't attack [or
            # block]." — a synthetic layer-6 flag, not a real keyword; see
            # `parser/oracle/catalogue/static_handlers.py`'s combat-
            # restriction family.
            and not combat.has(obj, "cant_attack")
            # RULE 701.35b: a detained permanent can't attack.
            and not combat.is_detained(obj)
            # "~ can't attack unless <condition>." — the parameterized
            # sibling of that flag (`GameObject.combat_restrictions`).
            and self._attack_conditions_ok(obj, player, defending_player)
            # "You can't attack that player this turn." (Call for Aid) —
            # RULE 508.1a, a player-pair bar. Only enforced once a defender
            # is actually assigned (offer-time, with `defending_player`
            # None, stays permissive — the player may still have another
            # legal opponent to swing at).
            and not (
                defending_player is not None
                and (player.id, getattr(defending_player, "id", None))
                in self.state.no_attack_pairs_this_turn
            )
            # "Each creature that's enchanted by an Aura you control can't
            # attack you or planeswalkers you control." (Eriette of the
            # Charmed Apple) / "Inklings can't attack you…" (Combat
            # Calligrapher) — RULE 508.1 standing bar, checked only once a
            # defender is assigned (offer-time stays permissive: the creature
            # may still have another legal opponent to swing at). Passed
            # `defender_kind="player"` here; every real card with this clause
            # also protects that player's planeswalkers (the default
            # ``player_or_planeswalker`` scope), so a `_defending_player`
            # standing in for a planeswalker defender is covered too.
            and not (
                defending_player is not None
                and continuous.defender_attack_prohibited(
                    self.state, obj, defending_player.id, defender_kind
                )
            )
            # MEC-181 (RULE 508.1c): "can't attack its owner" / "can't attack a player it has already attacked".
            and not self._creature_defender_barred(obj, defending_player, defender_kind)
        )
    def _defender_attack_permission(self, obj, player, defending_player, defender_kind):
        candidates = [defending_player] if defending_player is not None else [p for p in self.state.living_players() if p.id != player.id]
        for entry in combat.combat_restrictions(obj, "attacks_as_though_no_defender"):
            if entry.get("defender_kind") not in (None, defender_kind):
                continue
            if not entry.get("condition"):
                return True
            if any(self._combat_condition_met(obj, entry["condition"], opponent, obj) for opponent in candidates):
                return True
        return False

    def _attack_conditions_ok(
        self, obj: GameObject, player: Player, defending_player: Optional[Player]
    ) -> bool:
        """Every ``cant_attack_unless`` restriction on ``obj``, against a known
        defender — or, with none given, against *any* player it could attack
        (see `_can_attack`)."""
        restrictions = combat.combat_restrictions(obj, "cant_attack_unless")
        if not restrictions:
            return True
        if defending_player is not None:
            candidates = [defending_player]
        else:
            candidates = [p for p in self.state.players if p.id != player.id]
        return any(
            self._combat_restrictions_allow(
                obj, "cant_attack_unless", defending_player=candidate, attacker=obj
            )
            for candidate in candidates
        )
    def _combat_restrictions_allow(
        self,
        obj: GameObject,
        kind: str,
        defending_player: Optional[Player],
        attacker: Optional[GameObject] = None,
    ) -> bool:
        """Whether every ``kind`` (``cant_attack_unless``/``cant_block_unless``)
        restriction on ``obj`` has its condition met (RULE 508.1a/509.1a)."""
        for entry in combat.combat_restrictions(obj, kind):
            if not self._combat_condition_met(
                obj, entry.get("condition") or {}, defending_player, attacker
            ):
                return False
        return True
    #: The ``condition`` vocabulary a ``cant_attack_unless``/``cant_block_
    #: unless`` restriction may name — a whitelist, like every other spec
    #: string crossing the parser→engine boundary. Anything else is *not*
    #: silently treated as satisfied: `_combat_condition_met` returns False
    #: (the restriction bites), so a mis-parse fails closed toward "can't
    #: attack" rather than quietly deleting the restriction. These are the
    #: kinds that need a *defending/attacking player* (PAR-282); every other
    #: board/hand/graveyard/history condition is the shared static vocabulary
    #: and is answered by `static_conditions.condition_holds`.
    _COMBAT_CONDITIONS: frozenset[str] = frozenset(
        {
            "defending_player_controls", "not",
            "more_creatures_than_opponent",
            "more_lands_than_opponent",
            "opponent_is_monarch",
            "opponent_is_poisoned",
            "opponent_attacked_you_last_turn",
        }
    )

    def _combat_condition_met(
        self,
        obj: GameObject,
        condition: dict[str, Any],
        defending_player: Optional[Player],
        attacker: Optional[GameObject],
    ) -> bool:
        """Evaluate one ``unless`` condition against live game state.

        "Defending player" is `defending_player` when attacking; when this is
        a *blocking* restriction the printed subject is the attacking player
        instead, so both roles resolve through the same "the other player in
        this combat" reference (`opponent`) — RULE 508/509 phrase them
        symmetrically ("more creatures than defending player" /
        "…than attacking player") and every real card only ever names the
        one it isn't.
        """
        kind = str(condition.get("kind", ""))
        if kind == "did_not_attack_previous_turn":
            return not any(
                event.type == EventType.ATTACKS and event.get("declared")
                and event.get("instance_id") == obj.instance_id
                and event.get("zone_incarnation") == obj.zone_incarnation
                for event in self.state.events_during_players_previous_turn(obj.controller_id)
            )
        if kind in ("as_defending_player", "defending_player_has_more"):
            # PAR-315 / RULE 508.1c + 506.2: at declaration the attacker has no ``combat_defender`` yet, so the shared
            # "you" predicate is read for the candidate defender itself ("can't attack unless defending player has ...");
            # with no defender (or a block restriction) nothing can answer it.
            if defending_player is None or attacker is not obj:
                return False
            from .. import static_conditions  # function-scoped: see below
            return static_conditions._defender_condition_holds(
                condition, self.state, obj, obj.controller_id, None, defending_player.id)
        if kind not in self._COMBAT_CONDITIONS:
            # PAR-282: the shared static vocabulary (``control_count``, hand size, turn history, ...) with the
            # restricted creature as source and its controller as "you" -- unknown kinds fail closed there too.
            from .. import static_conditions  # function-scoped: static_conditions imports engine-side modules
            return static_conditions.condition_holds(
                condition, self.state, source=obj, controller_id=obj.controller_id)
        if kind == 'not':
            # RULE 508.1c/509.1b: "can't ... if C" is "can't ... unless not C".
            # Unknown nested conditions must still fail closed before negation.
            inner = condition.get('condition')
            from .. import static_conditions  # function-scoped: see below
            known = isinstance(inner, dict) and (
                inner.get('kind') in self._COMBAT_CONDITIONS
                or inner.get('kind') in static_conditions.STATIC_CONDITION_KINDS)
            return bool(known and not self._combat_condition_met(obj, inner, defending_player, attacker))
        try:
            controller = self.state.player_by_id(obj.controller_id)
        except KeyError:
            return False
        # The other side of this combat: the defender for an attack
        # restriction, the attacker's controller for a block restriction.
        opponent = defending_player
        if opponent is None and attacker is not None and attacker is not obj:
            opponent = self.state.player_by_id(attacker.controller_id)  # a block restriction
        mine = self.state.permanents_controlled_by(controller.id)

        if kind == "opponent_attacked_you_last_turn":
            return opponent is not None and self.state.attacked_player_during_last_turn(opponent.id, controller.id)
        if kind == "defending_player_controls":
            if opponent is None:
                return False
            return any(
                combat.matches_object_filter(o, condition.get("filter"))
                for o in self.state.permanents_controlled_by(opponent.id)
            )
        if kind in ("more_creatures_than_opponent", "more_lands_than_opponent"):
            if opponent is None:
                return False
            attr = "is_creature" if kind.startswith("more_creatures") else "is_land"
            ours = sum(1 for o in mine if getattr(o, attr, False))
            theirs = sum(
                1 for o in self.state.permanents_controlled_by(opponent.id)
                if getattr(o, attr, False)
            )
            return ours > theirs
        if kind == "opponent_is_monarch":
            return opponent is not None and self.state.monarch_id == opponent.id
        if kind == "opponent_is_poisoned":
            # RULE 122/704.5c's "poisoned" — one or more poison counters.
            return opponent is not None and opponent.poison >= 1
        return False
    def _attacking_alone(self, obj: GameObject) -> bool:
        """RULE 506.5-adjacent "attacking alone": ``obj`` is attacking and no
        other creature is (used by both the "can't attack alone" restriction
        and the `ATTACKS_ALONE` trigger event)."""
        attacking = [o for o in self.state.battlefield if o.attacking]
        return len(attacking) == 1 and attacking[0] is obj
    def _summoning_sick_for_tap(self, obj: GameObject) -> bool:
        """Whether summoning sickness stops ``obj`` paying a {T}/{Q} cost.

        RULE 302.6 / 602.5e: a creature can't activate an ability whose cost
        includes the tap or untap symbol unless its controller has controlled
        it continuously since their most recent turn began (i.e. it isn't
        summoning sick) — and this covers a creature's mana ability just as
        much as any other, since a mana ability *is* an activated ability
        (RULE 605.1a). Haste (RULE 702.10b) lifts the restriction, and
        non-creature permanents (lands, mana rocks) are never affected.
        """
        # PAR-109: "You may activate abilities of creatures you control as though those creatures had haste"
        # (Thousand-Year Elixir, Shang-Chi, Tyvar) lifts the restriction for activations only.
        return (
            obj.is_creature and obj.summoning_sick and not combat.has_haste(obj)
            and not continuous.activates_as_though_haste(self.state, obj)
        )
    def declare_blockers(
        self, player: Player, assignments: list[Any], *, pay_block_tax: bool = True,
        cost_choices: tuple[int, ...] = (), by_piles: bool = False,
    ) -> None:
        """Declare ``player``'s creatures as blockers (RULE 509).

        ``player`` is a *defending* player (not the active/attacking one).
        Each entry is a ``{"blocker": obj, "attacker": obj}`` dict or a
        ``(blocker, attacker)`` pair. A blocker may be assigned to an
        attacker only if that attacker is attacking this player (or a
        planeswalker they control). Additive, like `declare_attackers`.

        Goldfish's passive dummy never blocks, so in solo play this stays
        dormant; it's the engine half of interactive/multiplayer combat.
        """
        if self.state.current_step != "declare_blockers":
            raise ValueError("not in the declare-blockers step")
        if player is self.state.active_player:
            raise ValueError("the attacking player does not declare blockers")
        if self.state.pile_blocks_this_turn and not by_piles:
            # PAR-330 (Camouflage): "instead of declaring blockers" -- the piles replace the declaration. The empty
            # declaration is the one answer a client that cannot build piles may give: every pile empty, no block.
            if assignments:
                raise ValueError("blockers are declared by piles this turn")
            self.declare_block_piles(player, [])
            return
        resolved: list[tuple[GameObject, GameObject]] = []
        for entry in assignments:
            if isinstance(entry, dict):
                blocker, attacker = entry["blocker"], entry["attacker"]
            else:
                blocker, attacker = entry
            if not self.can_block(player, blocker, attacker):
                raise ValueError(f"{blocker.name} cannot block {attacker.name}")
            resolved.append((blocker, attacker))

        assignment_ids = {(b.instance_id, a.instance_id) for b, a in resolved}
        if len(assignment_ids) != len(resolved):
            raise ValueError("duplicate block assignment")
        # Menace (RULE 702.111b): a blocked menacing attacker must be blocked
        # by two or more creatures — and its printed-in-full siblings, "~
        # can't be blocked except by three or more creatures" (a higher
        # floor) and "~ can't be blocked by more than one creature" (a cap),
        # ride the same check via `combat.min_blockers`/`max_blockers`.
        # Validated over the resulting block — counting blockers already
        # assigned plus this call's — *before* any mutation, so an illegal
        # block leaves state untouched. (A whole legal block for one attacker
        # is therefore declared in one call, matching how the UI submits
        # blocks.)
        projected: dict[int, set[int]] = {}
        for blocker, attacker in resolved:
            projected.setdefault(attacker.instance_id, set(attacker.blocked_by)).add(
                blocker.instance_id
            )
        for attacker_id, blocker_ids in projected.items():
            attacker = self.state.find_object(attacker_id)
            if attacker is None:
                continue
            floor = combat.min_blockers(attacker)
            if len(blocker_ids) < floor:
                if combat.has_menace(attacker) and floor == 2:
                    raise ValueError(
                        f"{attacker.name} has menace and must be blocked by two or more creatures"
                    )
                raise ValueError(
                    f"{attacker.name} can't be blocked except by "
                    f"{floor} or more creatures"
                )
            cap = combat.max_blockers(attacker)
            if cap is not None and len(blocker_ids) > cap:
                raise ValueError(
                    f"{attacker.name} can't be blocked by more than {cap} creature(s)"
                )

        # RULE 509.1a: "~ can't block alone." — like its attacking sibling
        # this is a property of the whole block, so it's validated over the
        # projection above rather than per-assignment in `can_block`. Counts
        # every creature this player has blocking *after* this call, since
        # `declare_blockers` is additive too.
        projected_blockers = {b.instance_id for b, _ in resolved} | {
            o.instance_id
            for o in self.state.permanents_controlled_by(player.id)
            if combat.blocking_attacker_ids(o)
        }
        if len(projected_blockers) == 1:
            lone = self.state.find_object(next(iter(projected_blockers)))
            if lone is not None and combat.combat_restrictions(lone, "cant_block_alone"):
                raise ValueError(f"{lone.name} can't block alone")

        # RULE 509.1b: "No more than N creatures can block each combat." (Silent Arbiter) bounds every blocker declared
        # this combat across all defending players; additive like the declaration itself.
        block_caps = [entry for source in self.state.battlefield
                      for entry in combat.combat_restrictions(source, "max_blockers_total")]
        if block_caps:
            declared = {o.instance_id for o in self.state.battlefield if combat.blocking_attacker_ids(o)}
            declared |= {b.instance_id for b, _ in resolved}
            if any(len(declared) > int(entry.get("count", 1)) for entry in block_caps):
                raise ValueError("too many creatures would block this combat")

        # RULE 509.1c block tax ("creatures can't block unless their controller
        # pays {1} for each of those creatures" — Archangel of Tithes): paid
        # up front, auto-tapping like the attack tax, before any block locks
        # in. Per newly declared blocker, so an additive second call only
        # pays for its own blockers.
        new_blockers = {b.instance_id for b, _ in resolved if not combat.blocking_attacker_ids(b)}
        combat.validate_combat_companions(
            [obj for obj in self.state.permanents_controlled_by(player.id)
             if obj.instance_id in projected_blockers], "block"
        )
        cost_entries = {}
        for blocker, attacker in resolved:
            if blocker.instance_id not in new_blockers:
                continue
            for index, entry in enumerate(combat.combat_restrictions(blocker, "block_cost")):
                if combat.block_cost_applies(self.state, blocker, attacker, entry):
                    cost_entries[(blocker.instance_id, index)] = entry
        life, slots = combat_payments.payment_slots(self, player, cost_entries.values(), projected_blockers)
        if (life or slots) and not pay_block_tax:
            raise ValueError("block costs declined")
        draft = {
            "verb": "block", "pay_tax": pay_block_tax,
            "entries": [(b.instance_id, a.instance_id) for b, a in resolved],
        }
        payments = combat_payments.select_permanents(self, player, slots, draft, cost_choices)
        if payments is None:
            return

        block_tax = continuous.block_tax_per_creature(self.state) * len(new_blockers)
        # RULE 509.1c: "can't block unless you pay {N}" (Qal Sisma Behemoth, Hipparion) -- each declared pairing's own cost.
        block_tax += sum(combat.block_cost_for(self.state, b, a) for b, a in resolved)
        if block_tax > 0:
            if not pay_block_tax:
                raise ValueError("block tax declined; those creatures cannot be declared as blockers")
            tax_cost = ManaCost.parse(f"{{{block_tax}}}")
            if not player.mana_pool.can_pay(tax_cost):
                try:
                    self.auto_tap_for(
                        player, cost=tax_cost,
                        reserved_ids={obj.instance_id for payment, obj in payments if payment == "tap"},
                        reserved_permanents=projected_blockers | {o.instance_id for _, o in payments},
                        reserved_life=life,
                    )
                except ValueError:
                    raise ValueError(f"cannot pay the {{{block_tax}}} block tax to declare these blockers")
            if not player.mana_pool.can_pay(tax_cost):
                raise ValueError(f"cannot pay the {{{block_tax}}} block tax to declare these blockers")
            player.mana_pool.pay(tax_cost)

        combat_payments.pay(self, player, life, payments)
        # RULE 509.1g: a selected creature that left to pay a cost never becomes a blocker.
        resolved = [(b, a) for b, a in resolved
                    if b.controller_id == player.id and b in self.state.permanents()]

        # RULE 702.130/702.45/702.23 (afflict/bushido/rampage): capture, before
        # any mutation, which attackers are transitioning from unblocked to
        # blocked this call — BECOMES_BLOCKED fires once per such attacker,
        # never once per blocker, only on that transition (RULE 509.5).
        newly_blocked = [
            attacker
            for attacker in {attacker.instance_id: attacker for _, attacker in resolved}.values()
            if not (attacker.is_blocked or attacker.blocked_by)
        ]

        # RULE 509.3c: "blocks <n> or more creatures" counts everything one blocker took on in this declaration, and
        # is read once per blocker (on its last relation, below).
        blocked_by_blocker: dict[str, list[str]] = {}
        for blocker, attacker in resolved:
            blocked_by_blocker.setdefault(blocker.instance_id, []).append(attacker.instance_id)
        seen_by_blocker: dict[str, int] = {}

        for blocker, attacker in resolved:
            seen_by_blocker[blocker.instance_id] = seen_by_blocker.get(blocker.instance_id, 0) + 1
            # RULE 509.1b multi-block permission: a blocker with room for
            # more than one (`extra_blocks`/`unlimited_blocks`) files every
            # attacker after its first onto `additional_blocking` instead —
            # an ordinary blocker (no such grant) only ever takes this
            # branch once, since `can_block` already refused a second
            # assignment past its capacity.
            if blocker.blocking is None:
                blocker.blocking = attacker.instance_id
            elif attacker.instance_id not in combat.blocking_attacker_ids(blocker):
                blocker.additional_blocking.append(attacker.instance_id)
            attacker.is_blocked = True
            if blocker.instance_id not in attacker.blocked_by:
                attacker.blocked_by.append(blocker.instance_id)
            self.state.fire_event(
                GameEvent(
                    EventType.BLOCKS,
                    instance_zone_incarnation=blocker.zone_incarnation,
                    blocker=blocker.name,
                    player_id=player.id,  # RULE 509.1b: the blocker's controller
                    instance_id=blocker.instance_id,
                    object_types=sorted(blocker.type_words),
                    # "…blocks a creature with flying" — the attacker on the other side.
                    related_ids=[attacker.instance_id],
                    related_incarnations={attacker.instance_id: attacker.zone_incarnation},
                    related_colors={attacker.instance_id: sorted(effective_colors(attacker))},
                    blocked_ids=list(blocked_by_blocker[blocker.instance_id]),
                    final_block=seen_by_blocker[blocker.instance_id] == len(blocked_by_blocker[blocker.instance_id]),
                )
            )

            # RULE 509: "becomes blocked by a creature" triggers per blocker,
            # unlike the aggregate "becomes blocked" transition below.
            self.state.fire_event(GameEvent(EventType.BECOMES_BLOCKED_BY,
                instance_id=attacker.instance_id, instance_zone_incarnation=attacker.zone_incarnation,
                player_id=attacker.controller_id, object_types=sorted(attacker.type_words),
                related_ids=[blocker.instance_id],
                related_incarnations={blocker.instance_id: blocker.zone_incarnation}))

        for attacker in newly_blocked:
            blocker_count = len(attacker.blocked_by)
            self.state.fire_event(
                GameEvent(
                    EventType.BECOMES_BLOCKED,
                    attacker=attacker.name,
                    instance_zone_incarnation=attacker.zone_incarnation,
                    player_id=attacker.controller_id,  # the attacker's own controller
                    # RULE 508.1b: the player the blocked attacker attacks (PAR-208, "defending player discards").
                    defending_player_id=getattr(self._defending_player(attacker.combat_defender), "id", None),
                    instance_id=attacker.instance_id,
                    object_types=sorted(attacker.type_words),
                    blocker_count=blocker_count,
                    # "…becomes blocked by a creature with flying" — the blockers.
                    related_ids=list(attacker.blocked_by),
                    related_incarnations={
                        iid: obj.zone_incarnation for iid in attacker.blocked_by
                        if (obj := self.state.find_object(iid)) is not None
                    },
                    related_colors={
                        iid: sorted(effective_colors(obj)) for iid in attacker.blocked_by
                        if (obj := self.state.find_object(iid)) is not None
                    },
                )
            )
            # RULE 702.23: Rampage's own per-firing dynamic pump — see
            # `RulesEngine.check_rampage` for why this can't go through the
            # ordinary annihilator/afflict/bushido `TriggeredAbility` path.
            self.rules.check_rampage(attacker, blocker_count)
        # RULE 509.1a: "declares no blocks" is itself a complete answer, so
        # this is stamped whether or not `assignments` was empty — the only
        # way `legal_actions_mixin` can tell "this player is done declaring
        # blockers for this combat" apart from "hasn't gone yet" once there's
        # nothing left on the board to mark (`GameState.
        # declared_blockers_this_combat`'s own docstring).
        self.state.declared_blockers_this_combat.add(player.id)
    def block_declaration_chooser(self, defender: Player) -> Player:
        """MEC-182, RULE 509.1: the player who makes ``defender``'s block declaration -- the defender, unless a turn-long
        effect names another chooser ("you choose how those creatures block", Odric / Brutal Hordechief) or a standing
        permanent hands it to the attacking player ("The attacking player chooses how each creature blocks each
        combat", Invasion Plans). A turn-long effect outranks a standing one (it is the newer, more specific instruction);
        a chooser who has left the game no longer chooses. The chooser only moves the *seat* that submits the declaration:
        `declare_blockers` validates it for ``defender`` exactly as if they had made it (RULE 509.1a-c), and the block
        costs are paid by the blockers' controller (RULE 509.1c)."""
        chooser_id = self.state.block_choosers_this_turn.get(defender.id)
        if chooser_id is None and any(
            combat.combat_restrictions(source, "attacking_player_chooses_blocks") for source in self.state.battlefield
        ):
            chooser_id = self.state.active_player.id
        chooser = self.state.player_by_id(chooser_id) if chooser_id else None
        return chooser if chooser is not None and not chooser.has_lost else defender

    def declare_block_piles(self, player: Player, piles: list[list[Any]]) -> None:
        """PAR-330 (Camouflage), RULE 700.3 / 509.1: "each defending player chooses any number of creatures they control and
        divides them into a number of piles equal to the number of attacking creatures for whom that player is the defending
        player ... Assign each pile to a different one of those attacking creatures at random. Each creature in a pile that
        can block the creature that pile is assigned to does so."

        ``piles`` is a list of lists of creatures (ids or objects), one inner list per pile; fewer piles than attackers
        leave the rest empty (a pile may be empty), more is refused. A creature may stand in several piles only up to the
        number of creatures it can block ("may likewise be put into additional piles"). The assignment of piles to
        attackers is a uniformly random permutation from the seeded RNG; a pile whose creatures cannot legally block its
        attacker as a group (menace, a block tax that cannot be paid) simply does not block.
        """
        if self.state.current_step != "declare_blockers":
            raise ValueError("not in the declare-blockers step")
        if not self.state.pile_blocks_this_turn:
            raise ValueError("blockers are not declared by piles this turn")
        if player is self.state.active_player or player.id in self.state.declared_blockers_this_combat:
            raise ValueError("this player does not declare block piles now")
        attackers = [o for o in self.state.battlefield if o.attacking and self._attacker_attacks_player(o, player)]
        if len(piles) > len(attackers):
            raise ValueError(f"at most {len(attackers)} piles")
        resolved_piles: list[list[GameObject]] = []
        uses: dict[int, int] = {}
        for pile in piles:
            members = []
            for entry in pile:
                obj = entry if isinstance(entry, GameObject) else self.state.find_object(entry)
                if (obj is None or obj.controller_id != player.id or not obj.is_creature
                        or obj not in self.state.permanents()):
                    raise ValueError("a pile holds only creatures the defending player controls")
                if obj in members:
                    raise ValueError("a creature is in a pile once")
                uses[obj.instance_id] = uses.get(obj.instance_id, 0) + 1
                cap = combat.max_blocks_for(obj)
                if cap is not None and uses[obj.instance_id] > cap:
                    raise ValueError(f"{obj.name} can block at most {cap} creature(s)")
                members.append(obj)
            resolved_piles.append(members)
        resolved_piles += [[] for _ in range(len(attackers) - len(resolved_piles))]
        order = list(range(len(attackers)))
        for i in range(len(order) - 1, 0, -1):  # Fisher-Yates over the seeded, undo-safe RNG
            j = self.rules.random_int(i + 1)
            order[i], order[j] = order[j], order[i]
        self.state.declared_blockers_this_combat.add(player.id)
        for pile, attacker_index in zip(resolved_piles, order):
            attacker = attackers[attacker_index]
            pairs = [(b, attacker) for b in pile if self.can_block(player, b, attacker)]
            if not pairs:
                continue
            try:
                self.declare_blockers(player, pairs, by_piles=True)
            except ValueError:
                continue  # an illegal group (menace, an unpayable tax) makes no block
        self.state.declared_blockers_this_combat.add(player.id)

    def can_block(self, player: Player, blocker: GameObject, attacker: GameObject) -> bool:
        """RULE 509.1a: an untapped creature ``player`` controls may block an
        attacker that is attacking ``player`` (or a planeswalker they control,
        or a battle they *protect* — RULE 310.8c, which falls out of
        `_attacker_attacks_player` resolving a battle to its protector rather
        than needing its own check here).

        Plus the evasion half (RULE 509.1b): flying can only be blocked by
        flying/reach, protection stops a block by the protected-from quality
        (see `combat.can_block`), and landwalk (RULE 702.14b) makes the
        attacker unblockable while this player controls a land of that type.
        Menace — a *group* requirement — is checked over the whole assignment
        in `declare_blockers`, not here.
        """
        if combat.unblockable_by_landwalk(
            attacker, self._lands_controlled_by(player.id), combat.ignored_landwalk_slugs(self.state.battlefield),
            self._lands_controlled_by(attacker.controller_id),
        ):
            return False
        if getattr(attacker, "temp_unblockable", False):
            # "Target creature can't be blocked this turn" (Rogue's Passage) —
            # a resolve-time grant, unlike landwalk's static evasion above;
            # cleared at cleanup (RULE 514.2) like every other temp_* flag.
            return False
        if combat.has(attacker, "cant_be_blocked"):
            # "~ can't be blocked." / "equipped creature can't be blocked."
            # — the printed-static sibling of `temp_unblockable` above; see
            # `parser/oracle/catalogue/static_handlers.py`'s combat-
            # restriction family.
            return False
        from ..durations import active_statics
        if any(getattr(effect, "prohibits_block", lambda obj: False)(blocker)
               for effect in active_statics(self.state)):
            return False
        if not self.state.pile_combat_limit_allows("block", blocker):
            return False  # PAR-330 / RULE 509.1a: only creatures in the chosen pile may block
        if not self.state.attacker_block_limit_allows(attacker, blocker, combat.has(blocker, "flying")):
            return False  # PAR-330 (Raging River): only flyers and the attacker's chosen pile may block it
        if getattr(blocker, "temp_cant_block", False):
            # "Target creature can't block this turn" (Falter's whole family)
            # — the blocker-side mirror of `temp_unblockable` above, likewise
            # cleared at cleanup (RULE 514.2).
            return False
        if combat.combat_restrictions(attacker, "cant_be_blocked_if_attacking_alone") and (
            self._attacking_alone(attacker)
        ):
            # "~ can't be blocked as long as it's attacking alone." — a
            # conditional evasion, so it's re-asked per block declaration
            # rather than baked in at recompute time.
            return False
        if combat.combat_restrictions(attacker, "cant_be_blocked_unless") and not self._combat_restrictions_allow(
            attacker, "cant_be_blocked_unless", defending_player=player, attacker=attacker
        ):
            # PAR-318 / RULE 509.1b + 506.2: "~ can't be blocked unless defending player controls ..." -- the condition
            # is read for the player whose creature would block, which is the attacker's own defending player, so each
            # attacker (Tanglewalker's whole team) answers for the player it attacks.
            return False
        if not combat.blocker_allowed(attacker, blocker, state=self.state):
            # RULE 509.1b's *qualified* restrictions ("can't be blocked by
            # creatures with power 3 or greater", "…except by Walls", or a
            # dynamic count-selector threshold — Kraken of the Straits).
            return False
        if not combat.blocker_may_block(blocker, attacker):
            # …and their mirror image printed on the blocker instead ("~ can
            # block only creatures with flying" — RULE 509.1a).
            return False
        if not self._combat_restrictions_allow(
            blocker, "cant_block_unless", defending_player=player, attacker=attacker
        ):
            # "~ can't block unless you control another Wolf." (RULE 509.1a)
            return False
        # RULE 701.51a, the Ring emblem's first ability: "Your Ring-bearer
        # is legendary and can't be blocked by creatures with greater
        # power." Read off live designation state rather than any permanent
        # (`continuous.ring_level_of`); its legendary half is layer 4.
        if continuous.ring_level_of(self.state, attacker) >= 1:
            if (blocker.power or 0) > (attacker.power or 0):
                return False
        return (
            blocker.controller_id == player.id
            and blocker.is_creature
            and blocker in self.state.permanents()  # RULE 702.26c: excludes a phased-out creature
            and not blocker.tapped
            # RULE 509.1b: ordinarily one block each — `has_block_capacity`
            # generalizes the old bare "not already blocking" check to honour
            # a "~ can block an additional creature"/"…any number of
            # creatures" grant (`GameObject.additional_blocking`).
            and combat.has_block_capacity(blocker)
            # "~ can't block." / "enchanted creature can't block [or
            # attack]." — a synthetic layer-6 flag, same family as above.
            and not combat.has(blocker, "cant_block")
            # RULE 702.147a / 702.98a: decayed, and unleash with a +1/+1 counter, can't block.
            and not combat.keyword_bars_blocking(blocker)
            # RULE 701.60b: a suspected creature can't block.
            and not combat.is_suspected(blocker)
            # RULE 701.35b: a detained permanent can't block.
            and not combat.is_detained(blocker)
            and attacker.attacking
            and self._attacker_attacks_player(attacker, player)
            and combat.can_block(attacker, blocker)
        )
    def _lands_controlled_by(self, player_id: str) -> list[GameObject]:
        return [
            o for o in self.state.permanents()
            if o.is_land and o.controller_id == player_id
        ]
    def _defending_player(self, defender: Optional[dict[str, Any]]) -> Optional[Player]:
        """The player being attacked by an assigned ``combat_defender`` spec —
        the player themselves, or a defending planeswalker's controller (RULE
        508.1a's "defending player" covers both). ``None`` for a bare swing
        (solo goldfish, no legal defender at all).

        RULE 310.8d: for a **battle** the defending player is its *protector*,
        not its controller — which is the whole reason a Siege can be
        attacked by the player who controls it (310.8b). Everything that asks
        "who is the defending player" (block legality, "~ can't attack unless
        defending player controls…", Dethrone) goes through here, so that
        substitution only has to be made once.
        """
        if not defender:
            return None
        if defender.get("kind") == "player":
            try:
                return self.state.player_by_id(defender.get("id"))
            except KeyError:
                return None
        obj = self.state.find_object(defender.get("instance_id"))
        if obj is None:
            return None
        player_id = obj.protector_id if obj.is_battle else obj.controller_id
        if player_id is None:
            return None
        try:
            return self.state.player_by_id(player_id)
        except KeyError:
            return None
    def _attacker_attacks_player(self, attacker: GameObject, player: Player) -> bool:
        """Whether ``attacker`` is attacking ``player`` — directly, or via a
        permanent they're the defending player for (RULE 508.1a, and RULE
        310.8d for a battle they protect)."""
        defender = attacker.combat_defender
        if not defender:
            return False
        if defender.get("kind") == "player":
            return defender.get("id") == player.id
        return self._defending_player(defender) is player
