"""RULE 613.6 conditional static abilities — one whitelisted vocabulary for
"as long as `<condition>`, …", shared by every static that has a condition.

Why this module exists
----------------------
Conditional statics arrived one card at a time, and each one added its own
parameter to `continuous.group_selector_objects`: ``active_player_only``
("during your turn"), ``min_level``/``max_level`` (a Class/Leveler's own
counters), ``min_count_selector``/``min_count`` (Metalcraft). Each is a
separate ``if`` returning ``[]`` when inactive, and each needed its own key
in `effects._SELECTOR_KEYS`, which is exactly the trap that silently drops a
new selector param. "As long as" is not a rare shape — it leads ~250 clauses
in the card cache, across at least five families (the source's own state, an
attached permanent's characteristics, a board count, the turn, a player's
life/hand) — so the next dozen would have been the next dozen parameters.

This is the single evaluation path instead. A condition is a small clamped
dict ``{"kind": <whitelisted name>, …}`` carried in a static's ``active_if``
param and evaluated **live, every recompute**, against the ability's own
source and controller. It never caches: that is what makes "as long as ~ is
untapped" turn itself off the moment the permanent taps, with no event, no
trigger and no bookkeeping.

``active_if``, not ``condition``, because a ``combat_restriction`` static
already carries a ``condition`` of its own in the same params dict ("~ can't
attack **unless** defending player controls an Island") drawn from the
separate combat-time vocabulary below — one key holding two vocabularies
would make each fail closed on the other's dicts.

The legacy parameters above still work and are still spelled the same way in
every shipped `AbilitySpec` — `condition_from_legacy_params` translates them
into this vocabulary so there is one implementation, not two.

Fail-closed, like every other card-text-derived vocabulary in this package:
an unrecognized ``kind`` (or a malformed param) makes the condition *false*,
so an unmodeled static simply doesn't apply. It never raises, because it runs
inside the layer engine on every recompute.

Not to be confused with:

* `game/condition_query.py` — a *cast/activation legality* gate (RULE 702.8b
  flash, 606.3 loyalty timing), which must work for a card in hand and so
  can't be a battlefield-static concept;
* `parser/oracle/spec.py`'s ``_ALLOWED_CONDITION_KEYS`` — whether an
  already-resolving *one-shot* effect applies (RULE 702.33b "if kicked");
* `GameEngine._combat_condition_met` — "~ can't attack **unless** `<board
  condition>`", evaluated at combat time against a *defending player*, which
  no recompute-time condition can see.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from . import kicker_costs
from .phases import default_turn_sequence

if TYPE_CHECKING:  # models must not be imported at runtime (module boundary)
    from ..models.game.game_object import GameObject
    from ..models.game.game_state import GameState


#: The steps of a turn in order (RULE 500.1), read off the engine's own default sequence so "before the <step> step"
#: cannot drift from the turn loop.
TURN_STEP_ORDER: tuple[str, ...] = tuple(
    step.name for _phase, step in default_turn_sequence().iter_steps()
)

#: The steps of the combat phase (RULE 506.1), read off the same default sequence.
COMBAT_STEPS: frozenset[str] = frozenset(
    step.name for phase, step in default_turn_sequence().iter_steps() if phase.name == "combat"
)

#: Every recognized ``kind``. A condition naming anything else is false.
STATIC_CONDITION_KINDS: frozenset[str] = frozenset(
    {
        # -- The *subject*'s own state (the largest family by card count).
        # Historically these read the ability's own source and are still
        # spelled ``source_*`` in every shipped spec; which object they
        # actually read is now chosen by the condition's ``of`` key (see
        # `CONDITION_SUBJECTS`), defaulting to the source.
        # PAR-135: "Do this only once each turn." — true while this ability's action (``key``) hasn't been
        # performed yet this turn (`GameObject.action_turns`, stamped by `ActionStampEffect`).
        "action_unused_this_turn",
        "source_tapped",  # "as long as ~ is tapped"
        "crewed_by_filter",
        "is_chosen_type",
        "you_have_most",
        # RULE 107.1: "if a player has / controls more <X> than each other player" (Sokenzan Renegade, Wild Mammoth) -- some
        # one living player holds a strictly larger ``selector`` count than every other living player.
        "any_player_has_most",
        # PAR-252: "if an opponent has more cards in hand than you" (Joined Researchers) -- some other living player
        # holds strictly more cards in hand than the controller (RULE 402).
        "opponent_has_more_cards_in_hand",
        # PAR-283: "if you have more cards in hand than each opponent" (Akuta, Death of a Thousand Stings) -- strictly more
        # cards in hand than every other living player (RULE 402).
        "you_have_most_cards_in_hand",
        "you_have_fewest",
        "source_controlled_since_turn_begin",
        "source_untapped",  # "as long as ~ is untapped"
        "source_monstrous",  # RULE 701.37b
        "source_harnessed",  # MEC-79 / RULE 701.64b — the Infinity Stones' ∞
        "source_prepared",  # PAR-252 / RULE 723.3a — the subject holds the "prepared" designation
        "is_licid_aura",  # MEC-47 — this Licid is currently an Aura
        "not_licid_aura",  # MEC-47 — this Licid is still a creature
        "source_blocked",
        "source_blocked_or_was_blocked_by_color_this_turn",
        "you_were_attacked_this_step",
        "opponent_damaged_by_legendary_creature_this_turn",
        "defending_player_permanent_count",
        "graveyard_cards_above",
        "source_attacking",  # "as long as ~ is attacking"
        # PAR-28: RULE 702.142a Boast — "Activate only if this creature
        # attacked this turn." A per-object flag set in declare-attackers,
        # reset each untap step (unlike ``source_attacking``, which clears
        # the instant combat ends, RULE 511.3).
        "source_attacked_this_turn",
        # PAR-62: Raid's player-scoped declaration history, not Boast's
        # source-only flag.
        "you_attacked_this_turn",
        # PAR-299: "during any turn you attacked with <3 or more creatures / a token / ~>" -- the declaration history
        # filtered by a qualifier (RULE 508.1a), judged against the holder of an exile play permission.
        "you_attacked_with_this_turn",
        "any_player_at_half_starting_life",
        "at_half_starting_life",
        "library_top_matches",
        "most_common_permanent_color",
        "subject_modified",
        # PAR-28: RULE 702.169b/720.3b Solved — "As long as this Case is
        # solved, …" (and its activate-/trigger-only siblings). A permanent
        # designation that persists until the Case leaves the battlefield.
        "source_solved",
        # PAR-28: RULE 702.178a Max Speed — "As long as your speed is 4, …".
        # Reads the *controller*'s speed (RULE 702.179), no ``of`` subject.
        "your_speed_is_max",
        "completed_dungeon",
        # PAR-28: RULE 702.57b Forecast — "Activate only during the upkeep
        # step of the card's owner." Used as an ``activation_condition`` only.
        "your_upkeep",
        # "…if it's your main phase" (Moraug, Fury of Akoum): the controller's own precombat or postcombat main phase.
        "your_main_phase",
        # "…if it's your combat phase" (Great Train Heist): any step of the controller's own combat phase (RULE 506.1).
        "your_combat_phase",
        "source_blocking",
        "source_has_blockers",  # PAR-176: "at least one creature is blocking ~"
        # PAR-336: "as long as it's blocking or blocked by a Goblin or Orc" (Sting) -- some creature on the other side of
        # the subject's block (an attacker it blocks, or a blocker of it) matches ``filter``. RULE 509.1a / 509.3.
        "source_in_combat_with",  # + ``filter``
        "source_paired",  # RULE 702.94b soulbond
        "source_attached_to_affected",
        "source_attached",  # "as long as ~ is attached to a creature"
        "source_equipped",  # "as long as ~ is equipped" (+ ``min`` / ``max`` attachment count)
        "source_enchanted",  # "as long as ~ is enchanted" (+ ``min`` / ``max`` attachment count)
        "source_counters",  # + ``counter``/``min``/``max``
        # "As ~ enters, choose Khans or Dragons." (Siege cycle) — the source's own
        # stored ``chosen_mode`` label slug equals ``mode``.
        "chosen_mode",
        # "for as long as you control ~" / "…as long as ~ remains on the
        # battlefield" — the lock-down family's own duration (PAR-11): the
        # effect lasts while its *source* is still around, which is not
        # automatic, since a RULE 611 continuous effect otherwise outlives its
        # source (611.2b).
        "source_on_battlefield",
        "source_controlled_by_you",
        # -- The subject's *characteristics* (RULE 109.3), as opposed to its
        # state above. Printed almost exclusively about an attached permanent
        # ("as long as enchanted permanent is a creature"/"…is red"/"…is a
        # Vehicle"), i.e. with ``of="attached"`` — but the kinds themselves
        # are subject-agnostic like every other row here.
        "stat_relation",  # same-object derived P/T comparison (RULE 208/613)
        "is_card_type",  # + ``card_type``
        "is_double_faced",
        # RULE 111.1: a token is an object created by an effect rather than a card; "if ~ isn't a token" is the
        # ``not`` combinator over this (RULE 603.4 intervening-if of the token-copy upkeep/dies triggers).
        "is_token",
        "is_color",  # + ``color`` (a WUBRG letter)
        "is_subtype",  # + ``subtype``
        # PAR-117 (conditional-wrapper residue): RULE 205.4a's legendary
        # supertype, read off `GameObject.is_legendary` (the printed
        # supertype *or* a granted one) rather than `is_card_type`/
        # `is_subtype`, neither of which covers a supertype. "that creature
        # is legendary" (Ringwraiths) is the only printed phrasing so far —
        # no ``of`` default beyond the usual "source".
        "is_supertype", "controls_own_commander",
        "is_legendary",
        # RULE 205.4a's basic supertype, off the printed type line (a `Card`
        # has no flag for it) — "a basic land card" (Rowen, PAR-120).
        "is_basic",
        # PAR-117: "that creature wasn't dealt damage this turn" (Faller's
        # Faithful) — RULE 514.2 only clears `GameObject.damage_marked` at
        # cleanup, so nonzero marked damage at any other point in the same
        # turn is exactly "dealt damage this turn", with no separate
        # per-turn tracker needed.
        "was_dealt_damage_this_turn",
        # -- Whose turn it is (RULE 613.6's commonest non-board gate).
        "your_turn",
        "not_your_turn",
        # "This spell costs {X} less to cast **this way**" (the Visions flashback cycle): the card is being cast from its
        # owner's graveyard, which for these cards is only ever its flashback.
        "source_in_graveyard",
        "zone_visit",
        # -- The board.
        "control_count",  # + ``selector``/``min``/``max`` — Metalcraft-shaped
        # "as long as you control a permanent of each color" (Spirit of
        # Resistance, PAR-78) — a devotion-shaped five-colour AND, not a
        # single-selector count.
        "control_permanent_of_each_color",
        "control_named",  # + ``name`` — "as long as you control a <card>"
        # "…only if you control three or more lands with the same name." (Endless Atlas) — the largest group of
        # same-named permanents of one card type ``card_type`` the controller controls reaches ``min``.
        "control_same_name_at_least",
        # "as long as an opponent has N or more cards in their graveyard" —
        # `control_count`'s opponent-scoped sibling: true when *any one*
        # opponent satisfies it, which is what "an opponent" means.
        "opponent_count",  # + ``selector``/``min``/``max``
        # -- The controller's own resources.
        "life_at_least",  # + ``amount``
        "life_over_starting_at_least",  # + ``amount`` — RULE 103.4, "N life more than your starting life total"
        "life_at_most",
        # "while you have the most life or are tied for most life" (Preacher of the Schism, PAR-353): the controller's life
        # total is at least that of every other player still in the game.
        "life_most_or_tied",
        # "as long as an opponent has N or less life" (Bloodghast, PAR-60) —
        # true when any one opponent satisfies it. + ``amount``.
        "opponent_life_at_most",
        "card_types_in_graveyard_at_least",  # Delirium; evaluated against distinct RULE 205.2a card types.
        "cards_in_hand_at_least",
        "cards_in_hand_at_most",
        # RULE 508.1a (Ensnaring Bridge): "creatures with power greater than the number of cards in your hand can't
        # attack" -- the subject creature's power is at most the card count of ``player_id``'s hand (stamped from the
        # static's own controller by `continuous._apply_post_layer_combat_restrictions_and_goad`; default "you").
        "power_at_most_cards_in_hand",
        # RULE 107.14 / 122.1 (Izzet Generatorium): "if you've paid or lost N or more {E} this turn" -- the controller's energy
        # removed (cost or effect) this turn, summed from the logged COUNTERS_REMOVED events of kind energy. + ``amount``.
        "energy_paid_or_lost_this_turn_at_least",
        # "when a player has no cards in hand" (Veiled Crocodile, RULE 603.8): any player, the controller included. + ``amount``.
        "any_player_cards_in_hand_at_most",
        # PAR-299 (Howltooth Hollow): "each player has no cards in hand" -- every living player. + ``amount``.
        "each_player_cards_in_hand_at_most",
        # Cryptolith Fragment: "if each player has N or less life" -- every living player's life total. + ``amount``.
        "each_player_life_at_most",
        # PAR-299 (Shelldock Isle): "a library has N or fewer cards in it" -- any player's library. + ``amount``.
        "any_library_cards_at_most",
        # "at the beginning of each opponent's upkeep, if that player has N or
        # fewer cards in hand, …" (Davriel/Hellfire Mongrel/Shrieking
        # Affliction, PAR-120) — "that player" is whoever's step just began
        # (RULE 502.1's active player), not this ability's own controller;
        # `cards_in_hand_at_most`'s ``player = _controller(state,
        # controller_id)`` read would answer the wrong player's hand size for
        # this per-opponent trigger shape.
        "active_player_cards_in_hand_at_most",
        # PAR-283 / RULE 502.1: a per-player phase trigger's "if that player ..." -- the wrapped condition, read as if the
        # player whose step it is were "you" (their hand, life, board, turn history).
        "as_active_player",
        # PAR-342 / RULE 303.4 + 301.5: "as long as its controller controls another creature" (an Aura's or Equipment's
        # host) -- the wrapped condition, read as if the controller of the permanent the source is attached to were "you",
        # with that host as the source ("another" excludes it). Fails closed while the source is unattached.
        "as_attached_controller",
        # PAR-313 / RULE 506.2 + 508.5: "if defending player ..." -- the wrapped condition, read as if the player the
        # source is attacking were "you". Fails closed while the source is not attacking anyone.
        "as_defending_player",
        # PAR-313: "defending player has more cards in hand / controls more lands than you" -- the defending player's
        # count of a structured ``selector`` exceeds the controller's by at least ``margin`` (default 1).
        "defending_player_has_more",
        # PAR-313 / RULE 122.1f: "you are poisoned" / "you have N or more poison counters" (``amount`` default 1).
        "poison_at_least",
        # PAR-313: "you have a rad counter" (``amount`` default 1) -- `Player.counters["rad"]`.
        "rad_counters_at_least",
        # "if you gained life this turn" (PAR-60) — reads
        # `GameState.life_gained_this_turn`; optional ``amount`` (default 1).
        "gained_life_this_turn",
        # "if you faced a dilemma this turn" (RULE 700.17, The Caretaker) — reads
        # `GameState.dilemmas_faced_this_turn`; optional ``amount`` (default 1).
        "faced_dilemma_this_turn",
        # "if you descended this turn" (RULE 700.11 — a permanent card was put into your
        # graveyard from anywhere: died, discarded or milled here; a countered spell is not seen) — reads `GameState.permanent_card_to_graveyard_this_turn`.
        "descended_this_turn",
        # "if a card left your graveyard this turn" (Primary Research, Relic
        # Retriever, PAR-60) — reads `GameState.cards_left_graveyard_this_turn`.
        "card_left_graveyard_this_turn",
        # "if an opponent controls more lands than you" (Land Tax,
        # Archaeomancer's Map, Claim Jumper, PAR-60) — true when any one
        # opponent's land count exceeds the controller's.
        "opponent_controls_more_lands",
        # "…if an opponent controls four or more nonbasic lands" (Razorlash Transmogrant) — some one opponent's
        # permanents matching a `combat.matches_object_filter` ``filter`` number at least ``min`` (default 1).
        "opponent_controls_at_least",
        # PAR-120: the general form — some one opponent's count of a structured
        # ``selector`` exceeds the controller's ("an opponent controls more
        # creatures than you"). `opponent_controls_more_lands` is its special case.
        "opponent_has_more",  # + ``selector``
        # PAR-208: the mirror, "if you have more life than an opponent" -- some one opponent's count of the
        # ``selector`` is below the controller's.
        "opponent_has_fewer",  # + ``selector``
        # ENG-47: "…happened this turn" — how many events of the current turn match a
        # trigger-shaped ``trigger`` dict (the same ``event`` / ``condition`` /
        # ``filter`` keys a triggered ability of that shape carries), read off the
        # turn-stamped `GameState.event_log`. + ``min``/``max``. Replaces one
        # hand-kept `*_this_turn` tracker per phrase.
        "event_this_turn",
        # "if there are N or more <type> and/or <type> cards in your
        # graveyard" (Lorehold Archivist, PAR-60). + ``types`` + ``amount``.
        "graveyard_card_type_count_at_least",
        "distinct_mana_values_in_graveyard_at_least",
        # "if a player has one or fewer cards in hand" (Naktamun Lorespinner,
        # PAR-60) — any player. + ``amount``.
        "any_player_cards_in_hand_at_most",
        # "if you control no creatures with decayed" (Jadar, PAR-60). +
        # ``keyword``.
        "control_no_creatures_with_keyword",
        # PAR-30: "as long as there's a `<subtype>` card in your graveyard"
        # (the Avatar: TLA "Lesson" cards — Aang A Lot to Learn, Fire Nation
        # Cadets, First-Time Flyer, Platypus-Bear). + ``subtype`` (a
        # lowercase word matched against each graveyard card's type line,
        # the same `graveyard_has_type` `EffectSpec.condition` uses) and an
        # optional ``min`` (default 1). The always-active-player "you" read,
        # like every other resource row here.
        "subtype_in_graveyard",  # + ``types`` (ENG-70: type-line words, formerly ``subtype``)
        # MEC-46: "if another `<subtype>` entered the battlefield under your
        # control this turn" (Galadriel, Elven-Queen's RULE 603.4
        # intervening-if). + ``subtype`` — a live scan of the controller's
        # battlefield for a permanent other than the source whose type line
        # carries the word and that entered this turn (`GameObject.
        # turn_entered == state.internal_turn.number`, the same read
        # `condition_query.entered_this_turn` makes). No per-turn tracker
        # needed — the per-object entry flag already exists.
        "another_subtype_entered_this_turn",  # + ``types``
        "drawn_cards_at_least",  # + ``amount``; optional ``scope`` (you/opponents)
        "mana_color_spent_to_cast_at_least",  # + ``color`` + ``amount`` (Adamant)
        "treasure_mana_spent_to_cast",  # actual source-tagged mana payment
        "treasure_mana_spent_to_activate",  # the same, for the last activation
        # "…you've cast an instant or sorcery spell this turn" (PAR-10) —
        # `GameState.cast_instant_or_sorcery_this_turn`, reset for *every*
        # player each `begin_turn` (unlike `spells_cast_this_turn`'s
        # active-player-only reset) since this is read for a non-active
        # controller too (Leapfrog's granted flying, Haunting Figment's
        # evasion) as well as the always-active-player activation-condition
        # use (Hall of Oracles/Jin-Gitaxias — only reachable at sorcery speed
        # anyway, but the state itself must stay correct regardless).
        "cast_instant_or_sorcery_this_turn",
        "cast_noncreature_spell_this_turn",
        "opponent_cast_spell_this_turn",
        "power_parity",
        "cast_spell_this_turn",  # "As long as you've cast a spell this turn" (Fortune Teller's Talent)
        "control_legendary_subtype",
        # PAR-32 phase-trigger intervening-ifs (Cloakwood Hermit / Dragon
        # Cultist) — new per-turn `GameState` trackers.
        "creature_card_to_graveyard_this_turn",
        "you_dealt_damage_this_turn_at_least",
        # "At the beginning of each end step, if you put a counter on a
        # creature this turn, …" (Lasting Tarfire) — `GameState.
        # counter_placed_on_creature_this_turn`, a set of causer ids.
        "you_placed_counter_on_creature_this_turn",
        # "…if a counter was put on ~ this turn" (Wakka, Devoted Guardian) — a positive `COUNTER` event whose recipient is the
        # ability's own source, from the turn's event history.
        "counter_put_on_source_this_turn",
        "first_creature_spell_this_turn",  # PAR-226 (The Blue Spirit): no creature spell cast yet
        # -- The controller's designations (RULE 726/727/702.131c) — MEC-12.
        # No ``of`` subject: "you" in "as long as you're the monarch" always
        # means the static's controller, the same read `your_turn` already
        # makes.
        "captured_player_is_monarch",
        "is_monarch",  # "as long as you're the monarch"
        "no_monarch",  # "if there is no monarch" (RULE 726.1: the designation can be unheld)
        "opponent_is_the_monarch",  # PAR-283: "if an opponent is the monarch" (RULE 726.1: some other player holds it)
        "cards_in_library",  # PAR-283: + ``min`` / ``max``: the controller's library size ("you have 200 or more cards in your library")
        "has_initiative",  # "as long as you have the initiative"
        "has_city_blessing",  # "as long as you have the city's blessing"
        "has_enduring_story",  # "as long as you have an enduring story" (RULE 702.195b, PAR-51)
        # -- Subject-scoped predicates over an arbitrary object (ENG-36).
        # These carry no subject of their own: whichever object ``of`` names
        # (or, from `effect_conditions`, an effect-only referent such as the
        # clause's previous target) is the thing asked about. They exist as
        # one row each instead of one row per (predicate × referent) pair,
        # which is what `parser/oracle/spec.py`'s flat vocabulary had been
        # writing out by hand (``source_has_subtype`` *and*
        # ``previous_target_has_subtype``, and so on).
        #
        # ``flag`` is the degenerate case — "read a boolean the engine
        # already stamped on this object" — with the attribute name itself a
        # parameter drawn from `SUBJECT_FLAGS`. Eight flat condition keys
        # (``bargained``, ``source_was_cast``, ``cast_via_escape``, …) were
        # that one predicate at eight attributes; a ninth costs a whitelist
        # row rather than a branch. Same shape, and the same security
        # posture, as `continuous.count_selector`'s selector names.
        "flag",  # + ``flag`` (a `SUBJECT_FLAGS` name)
        "power",  # + ``min``/``max`` — the subject's *derived* power
        # PAR-123: the rest of what a group trigger's "it" is asked about — "if its toughness is
        # 4 or greater", "…mana value is 3 or less", "if it has flying", "if it entered this turn".
        "toughness",  # + ``min``/``max`` — the subject's *derived* toughness
        "mana_value",  # + ``min``/``max``/``max_selector`` (a live count) — printed mana value (RULE 202.3)
        "has_printed_keyword",
        "has_keyword",  # + ``keyword`` (a lowercase slug), granted or intrinsic
        "entered_this_turn",  # RULE 400.7 — the subject came to the battlefield this turn
        # "…if it dealt combat damage to a player this turn" (Wave of Rats, RULE 603.4) — the
        # subject's own entry in `GameState.combat_damage_to_players_this_turn` (event-derived,
        # keyed by the stable `instance_id`, so it still answers once the creature has died).
        "dealt_combat_damage_to_player_this_turn",
        # "…if a player was dealt combat damage by a Zombie this turn" (Lost Monarch of Ifnir) — any creature of
        # ``subtype`` among `combat_damage_to_players_this_turn`'s dealers (found in any zone: it may have died).
        "subtype_dealt_combat_damage_to_player_this_turn",  # + ``subtype``
        # "…if you control the creature with the greatest power or tied for the greatest power" (Thickest
        # in the Thicket) — the controller's best creature power is at least every creature's.
        "controls_greatest_power_creature",
        # "…if you control the artifact with the greatest mana value or tied for the greatest mana value"
        # (Padeem, Consul of Innovation) — the artifact-mana-value sibling.
        "controls_greatest_mana_value_artifact",
        # "…unless that player is the monarch" (Fall from Favor) — the ``of`` subject's *controller* is
        # the monarch (RULE 726), unlike ``is_monarch``, which asks about the static's own controller.
        "controlled_by_monarch",
        # Celebration (Goddric, Cloaked Reveler): "as long as two or more nonland permanents entered the battlefield
        # under your control this turn" — event-derived, + ``min`` (default 2).
        "nonland_permanents_entered_this_turn",
        # "…enters during the declare attackers step" (Misleading Signpost) — RULE 500's current step.
        "during_step",  # + ``step``
        # PAR-176 (RULE 602.5d activation windows): "Activate only during combat" -- the current phase (RULE 500.1),
        # and "...before the combat damage step" -- the current step precedes ``step`` in turn order (RULE 500.1).
        "during_phase",  # + ``phase``
        "before_step",  # + ``step``
        # "…only if you're attacking two or more opponents" (Nemesis Phoenix) — RULE 506.2 + 508.4: the distinct
        # players the controller's attacking creatures attack (a planeswalker or battle counts as its controller).
        "attacking_opponents_at_least",  # + ``min``
        # "if that player is you" / "…if you control that creature" — the
        # subject (a player, or a player resolved off a firing event) against
        # the ability's own controller.
        "is_you",
        # "~ deals N damage to any target. **If it's a creature**, …" — an
        # "any target" clause can land on a player, so the rider needs to ask
        # which kind of thing the referent turned out to be.
        "is_player",
        "is_ring_bearer",  # RULE 701.52a — the subject is "your" Ring-bearer
        # RULE 702.33b/702.34a Kicker and RULE 107.3c's announced {X}, both
        # read off the subject's own cast-time record. ``min``/``max``, so
        # "was it kicked at all", "was it kicked twice" and "was it *not*
        # kicked" are one row rather than three keys.
        "devoured_creature",  # RULE 702.82b
        "kicked",  # + ``min``/``max`` (`GameObject.kicker_count`), or ``cost`` (`kicker_costs_paid`, RULE 702.33f)
        "x_paid",  # + ``min``/``max`` (`GameObject.x_paid`)
        # -- Board/turn facts a *resolving* ability asks (ENG-36). They live
        # here rather than in `effect_conditions` because they need nothing
        # but the state: that module owns only what needs a `GameContext`.
        "no_creatures_on_battlefield",  # RULE 603.4 (Pyrohemia)
        "combats_this_turn",  # + ``min``/``max`` — RULE 603.4, "first combat phase"
        # The pre-daybound Innistrad werewolf day/night check — "no spells
        # were cast last turn" (``max`` 0) and "a player cast 2 or more
        # spells last turn" (``min`` 2) are one quantity at two thresholds.
        "day_night",  # RULE 732.1, + ``designation``
        "spells_cast_last_turn",  # + ``min``/``max``
        "spells_cast_this_turn",  # + ``min``/``max``, controller-scoped
        "cards_played_from_exile_this_turn",  # + ``min``/``max``, controller-scoped (Visions of Phyrexia)
        "graveyard_count",  # + ``min``/``max`` — raw card count, RULE 702.19
        "any_graveyard_count",  # + ``min``/``max`` — "a graveyard has N or more cards" (Visions of Beyond), RULE 404.1
        "ring_tempted",  # + ``min``/``max`` — RULE 701.51b `Player.ring_level`
        "creatures_died_this_turn",  # + ``min``/``max``
        # MEC-84 (Revolt / Disappear): "a permanent left the battlefield under
        # your control this turn" — a controller-scoped turn history, ``min``
        # 1 by default. ``creature_…`` is the RULE 700.4-narrowed sibling.
        "void_this_turn",  # game-wide nonland departure or a warped spell
        "permanent_left_battlefield_this_turn",  # + ``min``/``max``
        "creature_left_battlefield_this_turn",  # + ``min``/``max``
        # "if an opponent lost N or more life this turn" — any one opponent,
        # the same "an opponent" reading as ``opponent_count`` above.
        "opponent_lost_life_this_turn",  # + ``min``/``max``
        "opponent_was_dealt_damage_this_turn",  # + ``min``/``max``; one opponent
        "life_lost_this_turn",  # + ``scope`` (you/any), ``min``/``max``
        "life_lost_last_turn",  # + ``scope`` (you/opponents), ``min``/``max``
        "opponent_attacked_you_last_turn",  # RULE 508.1: an opponent declared an attack against the controller (Avenge)
        "source_dealt_damage_to_opponent_this_turn",
        "source_damage_received_this_turn",  # + ``min``; includes damage before dying
        "opponent_poison_at_least",  # + ``amount`` — any one opponent
        # "if you don't control a Food" — a controller-scoped count of a
        # printed *subtype* word, which neither ``control_count`` (selector
        # vocabulary) nor ``control_named`` (a specific card name) can spell.
        # The "don't" is the ``not`` combinator below, not a second kind.
        "controls_subtype",  # + ``subtype``, ``min``/``max`` (``min`` 1)
        "opponent_cast_color_this_turn",  # + ``colors`` (WUBRG letters)
        # PAR-283 (the Trap cycle, RULE 118.9 alternative costs gated on this turn's events): each reads the turn's event
        # log (`GameState.events_this_turn`), so it answers for a card in hand like for a permanent.
        "opponent_cast_matching_spell_this_turn",  # + optional ``colors`` (WUBRG) and ``spell_types`` (card-type words)
        "opponent_permanents_entered_this_turn",  # + ``min`` (1), optional ``card_type`` / ``color``: one opponent's entries
        "opponent_searched_library_this_turn",  # RULE 701.23: a LIBRARY_SEARCHED event by an opponent
        "opponent_cards_to_graveyard_this_turn",  # + ``min``: one opponent's graveyard took that many cards (Ravenous Trap)
        "own_spell_countered_by_opponent_this_turn",  # + ``spell_types``: your spell countered by an opponent's (Summoning Trap)
        "creatures_attacking_matching",  # + ``min`` / ``max``, optional ``colors`` / ``keyword`` (any controller's attackers)
        # PAR-298: "you control the creature with the greatest power or tied for the greatest power" / "it has the least
        # power or is tied for least power among creatures on the battlefield" -- ``stat`` (power / toughness),
        # ``extreme`` (greatest / least), ``holder`` (``you_control`` or ``subject``: the ``of`` referent itself).
        "creature_stat_extreme",
        "damaged_by_creatures_this_turn",  # + ``min`` (1): distinct creature sources that dealt this controller damage
        "another_spell_cast_this_turn",  # + ``color`` or ``spell_type``
        # -- Combinator (MEC-43 round 2, Conqueror's Flail's "As long as
        # this Equipment is attached to a creature, your opponents can't
        # cast spells during your turn." — two independent gates ANDed in
        # one clause, which no single ``kind`` above can express on its
        # own). + ``conditions`` — a list of these same condition dicts,
        # every one of which must hold.
        "all",
        # Negation (ENG-36). ``{"kind": "not", "condition": {...}}``. Added
        # for the resolution-time vocabulary, where roughly half of the flat
        # keys it replaces were booleans whose ``False`` spelling meant
        # exactly this ("unless its additional cost was paid", "if you chose
        # a creature *other than* ~"). The paired kinds above
        # (``source_tapped``/``source_untapped``, ``your_turn``/
        # ``not_your_turn``, ``is_licid_aura``/``not_licid_aura``) predate it
        # and stay as they are — every shipped spec spells them that way —
        # but a new predicate needs only its positive form now.
        "not",
        # PAR-120: the OR sibling of ``all`` — "you control a desert or there
        # is a desert card in your graveyard" (Desert's Hold and the rest of
        # the Amonkhet Desert-payoff cluster), reached on a static's own "as
        # long as"/an activation condition, not just the resolution-time
        # vocabulary `effect_conditions.py`'s own ``any`` already had (ENG-36)
        # — that module recurses through *this* one for every referent-free
        # sub-condition, so one combinator here now covers both surfaces
        # rather than needing a second. + ``conditions`` — true when *any one*
        # holds.
        "any",
    }
)

#: Attribute names a ``flag`` condition may read off its subject.
#:
#: Every one is a boolean the engine itself stamps at a known choke point,
#: never anything derived from card text; the whitelist is what keeps a
#: condition from turning into an arbitrary attribute read (docs/09). The
#: flat `EffectSpec.condition` key each replaces is named alongside.
SUBJECT_FLAGS: frozenset[str] = frozenset(
    {
        "bargained",  # RULE 601.2b, Beseech the Mirror — was ``bargained``
        "gift_promised",  # RULE 702.174k (MEC-106) — "if the gift was promised"
        "madness_cost_paid",  # RULE 702.35 (PAR-139) — "if its/this spell's madness cost was paid"
        "blitz_cost_paid",  # RULE 702.152: this instance was cast for blitz.
        "impending_cost_paid",  # RULE 702.176
        "prowl_cost_paid",  # RULE 702.76
        "cast_via_sneak",
        "surge_cost_paid",  # RULE 702.117 — "if its/this spell's surge cost was paid"
        "emerge_cost_paid",  # RULE 702.119
        "alternative_cost_paid",  # RULE 118.9 — "if the {1}{B} cost was paid" (Baleful Mastery)
        # RULE 601.2b's generic optional additional cost, stamped by
        # `GameEngine.cast_spell` — was ``additional_cost_paid``.
        "additional_cost_paid",
        "was_cast",  # RULE 601.2 — was ``source_was_cast``
        "cast_from_exile",  # RULE 601.2a: actual origin, independent of Foretell.
        "foretold",  # RULE 702.143d — was ``source_was_foretold``
        "cast_via_escape",  # RULE 702.139 — was ``cast_via_escape``
        # RULE 601.3a (Necromancy) — was ``cast_outside_sorcery_speed``.
        "cast_outside_sorcery_speed",
        "cast_during_your_main_phase",  # Addendum (RULE 505.1)
        "renowned",  # RULE 702.112b
        "has_dealt_damage",  # RULE 120: tracks the current object across turns.
        "is_suspected",  # RULE 701.60c — was ``previous_target_is_suspected``
        # RULE 602.2b (an activated ability's sacrifice cost) — "if the sacrificed
        # creature was suspected, draw 2 cards instead" — stamped onto the
        # activating source by `GameEngine`'s cost-payment step, read off *that*
        # object rather than the (now-gone) sacrificed one.
        "sacrificed_cost_was_suspected",
        # RULE 702.194b (PAR-56) — Teamwork's own cast-time record
        # (`GameObject.teamwork_paid`, stamped by `GameEngine.cast_spell`
        # exactly like `bargained`/`additional_cost_paid` above), for
        # resolve-time riders beyond the modal "choose both instead"
        # shape `_modal_override_active` already special-cases.
        "teamwork_paid",
        # RULE 601.2/400.1 (PAR-120) — "if you cast it from your hand" (the
        # "~ enters, if you cast it[ from your hand], …" ETB cluster,
        # distinguishing a cast permanent from one reanimated/cheated in) —
        # `GameObject.was_cast_from_hand`, already stamped by `GameEngine.
        # cast_spell` (`obj.was_cast_from_hand = obj.zone == Zone.HAND`) for
        # an unrelated counter-amount gate; this is its first boolean-
        # condition route.
        "was_cast_from_hand",
        "was_cast_from_graveyard",  # RULE 601.2a — "if this spell was cast from a graveyard" (Ignite the Future)
        "tribute_paid",  # RULE 702.104b — "if tribute wasn't paid"
    }
)

#: PAR-298: the characteristics and directions the ``creature_stat_extreme`` condition compares.
CREATURE_EXTREME_STATS: frozenset[str] = frozenset({"power", "toughness"})
CREATURE_EXTREMES: frozenset[str] = frozenset({"greatest", "least"})

#: Which object a condition reads, named by its optional ``of`` key.
#:
#: ``source``   — the ability's own source (the default, and what every
#:                condition meant before this key existed).
#: ``attached`` — the permanent the source is *attached to* (RULE 303.4a's
#:                "enchanted permanent" / 301.5c's "equipped creature"): an
#:                Aura's condition about its host rather than about itself.
#: ``affected`` — the permanent a RULE 611 floating static is aimed at, which
#:                only the caller holding the ability can resolve, so it must
#:                be passed in as ``affected``. A condition naming it in a
#:                plain ``active_if`` (where a group static has *many*
#:                affected objects, so the referent is ambiguous) fails closed.
CONDITION_SUBJECTS: frozenset[str] = frozenset({"source", "attached", "affected"})


def _controller(state: "GameState", controller_id: Optional[str]):
    for player in getattr(state, "players", []):
        if player.id == controller_id:
            return player
    return None


def _attached_to_source(state: "GameState", source: Any) -> list[Any]:
    """Every permanent currently attached *to* ``source`` (RULE 301.5/303.4).

    The inverse of `GameObject.attached_to`, which points the other way; an
    Aura/Equipment knows its host, a host doesn't list its attachments.
    """
    instance_id = getattr(source, "instance_id", None)
    if instance_id is None:
        return []
    return [o for o in state.permanents() if getattr(o, "attached_to", None) == instance_id]


def _type_words(condition: dict[str, Any]) -> list[str]:
    """ENG-70: the lower-case type-line words (RULE 205.1: a card type or a subtype) a condition's ``types`` names."""
    words = condition.get("types") or []
    return [str(word).lower() for word in ([words] if isinstance(words, str) else words) if word]


def _counter_count(source: Any, kind: Optional[str]) -> int:
    """``source``'s counters of ``kind`` — or its total across kinds when no
    kind is named ("as long as ~ has three or more counters on it")."""
    counters = getattr(source, "counters", None) or {}
    if kind:
        # +1/+1 counters live in their own field, netted by the layer engine.
        if kind == "+1/+1":
            return int(getattr(source, "plus_one_counters", 0) or 0)
        return int(counters.get(kind, 0) or 0)
    # RULE 122.1: every counter of every kind counts once. `plus_one_counters` is a *net view over* the "+1/+1" and
    # "-1/-1" entries already summed here, so adding it again would count a +1/+1 counter twice.
    return sum(int(v or 0) for v in counters.values())


def _within(n: int, condition: dict[str, Any], default_min: Optional[int] = None) -> bool:
    """``n`` against the condition's optional ``min``/``max`` bounds.

    The counted rows all share this, which is what lets one quantity at two
    thresholds be one ``kind`` — "the Ring has tempted you 3 or more times"
    and "…no more than 3 times" differ only in which bound is set, where the
    flat vocabulary spelled them as two unrelated keys whose relationship
    nothing recorded.
    """
    minimum = condition.get("min", default_min)
    maximum = condition.get("max")
    if minimum is not None and n < int(minimum):
        return False
    if maximum is not None and n > int(maximum):
        return False
    # "as long as ~'s power is even / odd" (Kianne, Corrupted Memory) — zero is even (RULE 107.1c-adjacent).
    parity = condition.get("parity")
    if parity is not None and n % 2 != (0 if parity == "even" else 1):
        return False
    return True


def _subject(
    condition: dict[str, Any],
    state: "GameState",
    source: Any,
    affected: Any,
) -> Any:
    """The object this condition talks about — see `CONDITION_SUBJECTS`.

    ``None`` when the referent doesn't exist (an unattached Aura, a floating
    static with no affected object in hand, an unrecognized ``of``), which
    makes every condition below false: the same fail-closed direction as an
    unknown ``kind``.
    """
    of = condition.get("of") or "source"
    if of not in CONDITION_SUBJECTS:
        return None
    if of == "source":
        return source
    if of == "affected":
        return affected
    host_id = getattr(source, "attached_to", None)
    if host_id is None:
        return None
    for obj in state.permanents():
        if getattr(obj, "instance_id", None) == host_id:
            return obj
    return None


#: ``event_this_turn``'s ``scope`` value that narrows the log window from the turn to the combat phase in
#: progress (RULE 506.1 "this combat" — Daredevil Dragster's "if ~ attacked or blocked this combat").
EVENT_SCOPE_COMBAT = "combat"


def _events_this_turn_matching(
    state: Any, trigger: dict[str, Any], source: Any, controller_id: str, scope: Optional[str] = None,
    sum_field: Optional[str] = None,
) -> int:
    """How many events of the current turn a trigger-shaped dict matches (ENG-47).

    The predicate is the binder's own `_trigger_condition` — so "a creature you
    controlled died this turn" means exactly what "whenever a creature you control
    dies" means, including a departed object's last-known values — evaluated against
    the logged events, with ``source`` (or, for a condition with none, the asking
    player) standing in for "you". With ``sum_field`` each matching event contributes
    that integer field instead of 1 ("each +1/+1 counter you've put ...", the COUNTER
    event's ``amount``).
    """
    from types import SimpleNamespace

    from .binding.core import _trigger_condition  # local: binding imports this module

    events = trigger["event"] if isinstance(trigger["event"], (list, tuple)) else [trigger["event"]]
    asker = source if source is not None else SimpleNamespace(
        controller_id=controller_id, instance_id=None
    )
    # RULE 109.5: the caller already resolved who "you" is (the resolving ability's controller); the predicate must
    # not re-derive it from the source's current controller.
    context = SimpleNamespace(state=state, controller_fixed=True)
    predicates = {
        name: _trigger_condition({**trigger, "event": name}, asker) for name in events
    }
    count = 0
    window = state.events_this_combat() if scope == EVENT_SCOPE_COMBAT else state.events_this_turn()
    counted_objects: set[Any] = set()
    for event in window:
        name = getattr(event.type, "name", str(event.type))
        if name not in predicates:
            continue
        predicate = predicates[name]
        if predicate is None or predicate(event, context):
            if sum_field:
                count += max(0, int(event.get(sum_field) or 0))
                continue
            # "cycled or discarded": one card that fires both events is still one card, so a two-event trigger counts
            # each object once (RULE 702.29: cycling discards the card as a cost).
            instance_id = event.get("instance_id") if len(events) > 1 else None
            if instance_id is not None:
                if instance_id in counted_objects:
                    continue
                counted_objects.add(instance_id)
            count += 1
    return count


def _selector_arg(selector: Any) -> Any:
    """A count selector as `continuous.count_selector` takes it: a structured dict as
    is, anything else as its string name."""
    return selector if isinstance(selector, dict) else str(selector)


def _selector_label(selector: Any) -> str:
    """A short human label for a selector (named, or a structured dict)."""
    if not isinstance(selector, dict):
        return str(selector)
    filt = ", ".join(str(v) if v is not True else str(k) for k, v in (selector.get("filter") or {}).items())
    return f"{selector.get('zone', 'battlefield')}/{selector.get('of', 'you')}" + (f" [{filt}]" if filt else "")


def _defender_condition_holds(condition: dict[str, Any], state: "GameState", source: Any, controller_id: Optional[str],
                              affected: Any, defender_id: str) -> bool:
    """One ``as_defending_player`` / ``defending_player_has_more`` condition read for the given defending player."""
    if condition.get("kind") == "defending_player_has_more":
        from .continuous import count_selector  # local: continuous imports this module

        selector = condition.get("selector")
        if not selector or controller_id is None:
            return False
        margin = int(condition.get("margin", 1) or 1)
        return (count_selector(state, defender_id, _selector_arg(selector), source=source)
                >= count_selector(state, controller_id, _selector_arg(selector), source=source) + margin)
    inner = condition.get("condition")
    if not inner or inner.get("kind") not in STATIC_CONDITION_KINDS:
        return False
    return condition_holds(inner, state, None, defender_id, affected)


def _same_card_name_key(name: str) -> str:
    """``name`` as a comparison key: case-folded, a hyphen read as a space -- Urza's Power Plant's oracle text spells
    its sibling "Urza's Power-Plant" while its printed name has no hyphen (MEC-175)."""
    return " ".join(name.lower().replace("-", " ").split())


def condition_holds(
    condition: Optional[dict[str, Any]],
    state: "GameState",
    source: Any = None,
    controller_id: Optional[str] = None,
    affected: Any = None,
) -> bool:
    """Whether ``condition`` holds right now. No condition = always true.

    ``source`` is the ability's own source (the permanent printing "as long
    as ~ …"), ``controller_id`` the player "you" refers to — for a static
    that's the source's controller, which the caller passes rather than
    re-deriving so a control-change (layer 2) that already resolved this pass
    is honoured. ``affected`` is the single permanent a RULE 611 floating
    static is aimed at, needed only by an ``of="affected"`` condition
    (`durations.is_expired` supplies it; nothing else can).
    """
    if not condition:
        return True
    kind = condition.get("kind")
    if kind not in STATIC_CONDITION_KINDS:
        return False  # fail closed — an unmodeled condition never applies

    if kind == "all":
        # Recurses before touching ``subject`` below — a combinator has no
        # subject of its own, only the sub-conditions it ANDs together.
        return all(
            condition_holds(sub, state, source, controller_id, affected)
            for sub in (condition.get("conditions") or [])
        )
    if kind == "any":
        # The OR sibling of ``all`` above — true the moment one sub-condition
        # holds. An empty list is fail-closed (no disjunct to satisfy), the
        # same direction ``all``'s own vacuous-true reading doesn't need to
        # guard against a printed card never producing.
        return any(
            condition_holds(sub, state, source, controller_id, affected)
            for sub in (condition.get("conditions") or [])
        )
    if kind == "as_attached_controller":
        inner = condition.get("condition")
        host = state.find_object(getattr(source, "attached_to", None)) if source is not None else None
        if host is None or host not in state.permanents() or not inner or inner.get("kind") not in STATIC_CONDITION_KINDS:
            return False  # unattached: neither polarity may fire
        return condition_holds(inner, state, host, host.controller_id, affected)
    if kind == "as_active_player":
        inner = condition.get("condition")
        active = getattr(state, "active_player", None)
        if active is None or not inner or inner.get("kind") not in STATIC_CONDITION_KINDS:
            return False  # unanswerable: neither polarity may fire
        # No source: a player-state predicate asks about the *asking player* (`_events_this_turn_matching` would otherwise
        # take "you" from the source's controller, which is the Aura/artifact's owner, not the player whose step it is).
        return condition_holds(inner, state, None, active.id, affected)
    if kind in ("as_defending_player", "defending_player_has_more"):
        # RULE 506.2 / 508.5: the defending player is whoever the attacker (or, for an Aura/Equipment trigger, its host)
        # attacks -- never "an opponent": in a multiplayer game the condition follows the attacked player alone.
        from .attack_scope import defending_player_id  # function-scoped: keeps this module's import graph flat

        attacker = source
        if not getattr(attacker, "attacking", False):
            attacker = state.find_object(getattr(source, "attached_to", None))
        defender_ids = [defending_player_id(attacker, state)] if attacker is not None else []
        if not defender_ids or defender_ids[0] is None:
            # A non-attacking source (an activated ability's "only if defending player controls ...") may name any
            # player being attacked this combat (RULE 506.2), the way `defending_player_permanent_count` does.
            defender_ids = (sorted({defending_player_id(o, state) for o in state.battlefield if o.attacking} - {None})
                            if condition.get("combat_wide") else [])
        # No defending player known: neither polarity may fire.
        return any(_defender_condition_holds(condition, state, source, controller_id, affected, d) for d in defender_ids)
    if kind == "rad_counters_at_least":
        player = _controller(state, controller_id)
        return player is not None and int(player.counters.get("rad", 0) or 0) >= int(condition.get("amount", 1) or 1)
    if kind == "poison_at_least":
        player = _controller(state, controller_id)
        return player is not None and int(getattr(player, "poison", 0) or 0) >= int(condition.get("amount", 1) or 1)
    if kind == "not":
        # A missing ``condition`` would make this trivially true, which is
        # the wrong direction for a fail-closed vocabulary — so an empty
        # ``not`` is false, like an unrecognized ``kind``.
        inner = condition.get("condition")
        if not inner or inner.get("kind") not in STATIC_CONDITION_KINDS:
            # An unrecognized inner ``kind`` is *unanswerable*, so neither
            # polarity holds: negating it must not turn "we don't model this"
            # into a gate that always fires.
            return False
        return not condition_holds(inner, state, source, controller_id, affected)

    # Which object the subject-scoped rows below read: the source itself by
    # default, or an attached host / a floating static's affected permanent.
    subject = _subject(condition, state, source, affected)

    if kind == 'is_chosen_type':
        from .combat import matches_object_filter
        chosen = condition.get('subtype') or getattr(source, 'chosen_type', None)
        return bool(subject is not None and chosen and matches_object_filter(subject, {
            'any_of': [{'subtype': chosen}, {'card_type': chosen}],
        }))
    if kind == 'crewed_by_filter':
        # RULE 702.122b-c: the creatures tapped to pay crew, restricted to this turn.
        if subject is None or subject.crewed_turn != state.internal_turn.number:
            return False
        filt = condition.get('selector', {}).get('filter', {})
        types = {filt['subtype']} if 'subtype' in filt else set(filt.get('subtype_any', []))
        return bool(types & subject.crewed_by_subtypes)
    if kind == "opponent_has_more_cards_in_hand":
        mine = _controller(state, controller_id)
        return mine is not None and any(
            len(p.hand) > len(mine.hand) for p in state.living_players() if p.id != controller_id
        )
    if kind == "any_player_has_most":
        return player_with_most(state, condition.get("selector"), source) is not None
    if kind in ('you_have_most', 'you_have_fewest'):
        from .continuous import count_selector
        selector = condition.get('selector')
        if not selector or controller_id is None:
            return False
        mine = count_selector(state, controller_id, selector, source=source)
        others = [p for p in state.living_players() if p.id != controller_id]
        return all((mine > count_selector(state, p.id, selector, source=source)
                    if kind == 'you_have_most' else mine < count_selector(state, p.id, selector, source=source))
                   for p in others)

    if kind == "source_blocked":
        # RULE 509.1h: losing the last blocker does not make an attacker unblocked.
        return (subject is not None and subject in state.permanents()
                and subject.attacking and bool(subject.is_blocked or subject.blocked_by))
    if kind == "source_blocked_or_was_blocked_by_color_this_turn":
        if subject is None:
            return False
        color = condition.get("color")
        return any(
            event.type in ("BLOCKS", "BECOMES_BLOCKED")
            and event.get("instance_id") == subject.instance_id
            and event.get("instance_zone_incarnation") == subject.zone_incarnation
            and any(color in colors for colors in (event.get("related_colors") or {}).values())
            for event in state.events_this_turn()
        )
    if kind == "you_were_attacked_this_step":
        for event in state.events_this_turn():
            if event.type == "STEP_BEGIN":
                break
            if (event.type == "ATTACKS" and event.get("declared")
                    and event.get("defender_kind") == "player"
                    and event.get("defending_player_id") == controller_id):
                return True
        return False
    if kind == "opponent_damaged_by_legendary_creature_this_turn":
        opponents = {player.id for player in state.living_players() if player.id != controller_id}
        return any(
            event.type == "DAMAGE" and event.get("combat") and event.get("is_player")
            and event.get("target_id") in opponents and event.get("amount", 0) > 0
            and event.get("source_is_creature") and event.get("source_is_legendary")
            for event in state.events_this_turn()
        )
    if kind == "graveyard_cards_above":
        # RULE 404.2: graveyards are ordered, newest cards at the end.
        from .combat import matches_object_filter
        owner = state.player_by_id(getattr(subject, "owner_id", None)) if subject is not None else None
        cards = list(getattr(owner, "graveyard", ()))
        if subject not in cards:
            return False
        above = cards[cards.index(subject) + 1:]
        return _within(sum(matches_object_filter(card, condition.get("filter", {})) for card in above), condition)
    if kind == "defending_player_permanent_count":
        # RULE 506.2/802.2a: an attacking source fixes its defender; otherwise
        # the activator can choose any defending player for this legality gate.
        from .combat import matches_object_filter
        active = state.active_player
        defenders = [p for p in state.living_players() if p.id != active.id]
        assignment = getattr(source, "combat_defender", None)
        if getattr(source, "attacking", False) and assignment:
            if assignment.get("kind") == "player":
                defender_id = assignment.get("id")
            else:
                permanent = state.find_object(assignment.get("instance_id"))
                defender_id = (getattr(permanent, "protector_id", None) if assignment.get("kind") == "battle"
                               else getattr(permanent, "controller_id", None))
            defenders = [p for p in defenders if p.id == defender_id]
        return any(_within(sum(matches_object_filter(obj, condition.get("filter", {}))
                               for obj in state.permanents_controlled_by(player.id)), condition)
                   for player in defenders)

    if kind == "zone_visit":
        # RULE 400.7: returning to the same zone is a different object.
        return (subject is not None and getattr(subject, 'zone', None) == condition.get('zone')
                and ('incarnation' not in condition
                     or subject.zone_incarnation == condition['incarnation']))

    if kind == "action_unused_this_turn":
        performed = getattr(source, "action_turns", None) or {}
        return performed.get(str(condition.get("key"))) != state.internal_turn.number
    if kind == "source_tapped":
        return bool(getattr(subject, "tapped", False))
    if kind == "source_untapped":
        # A subject that has left the battlefield is neither: an absent
        # subject makes every condition false rather than "untapped".
        return subject is not None and not getattr(subject, "tapped", False)
    if kind == "source_monstrous":
        return bool(getattr(subject, "is_monstrous", False))
    if kind == "source_prepared":
        # RULE 723.3a/723.3b: "prepared" is a designation on a battlefield permanent; "isn't prepared" is the ``not``
        # combinator over this read (an absent subject is simply not prepared).
        return bool(getattr(subject, "prepared", False))
    if kind == "source_harnessed":  # MEC-79 / RULE 701.64b
        return bool(getattr(subject, "harnessed", False))
    if kind == "is_licid_aura":  # MEC-47 — this Licid is currently an Aura
        return bool(getattr(subject, "is_licid_aura", False))
    if kind == "not_licid_aura":  # MEC-47 — this Licid is still a creature
        return not bool(getattr(subject, "is_licid_aura", False))
    if kind == "source_attacking":
        return bool(getattr(subject, "attacking", False))
    if kind == "source_attacked_this_turn":  # PAR-28 RULE 702.142a
        return bool(getattr(subject, "attacked_this_turn", False))
    if kind == "any_player_at_half_starting_life":
        return any(p.life * 2 <= p.starting_life for p in state.living_players())
    if kind == "at_half_starting_life":
        player = _controller(state, controller_id)
        return player is not None and player.life * 2 <= player.starting_life
    if kind == "library_top_matches":
        from .combat import matches_object_filter

        player = _controller(state, controller_id)
        return bool(player and player.library and
                    matches_object_filter(player.library[-1], condition.get("filter"), state=state))
    if kind == "most_common_permanent_color":
        from collections import Counter

        colors = Counter(color for permanent in state.permanents() for color in permanent.colors)
        return colors[condition["color"]] == max(colors.values(), default=0)
    if kind == "subject_modified":
        from .continuous import is_modified

        return subject is not None and is_modified(state, subject)
    if kind == "you_attacked_this_turn":  # PAR-62 / RULE 508.1a (Raid)
        return controller_id in (getattr(state, "players_attacked_this_turn", None) or set())
    if kind == "source_solved":  # PAR-28 RULE 702.169b / 720.3b
        return bool(getattr(subject, "is_solved", False))
    if kind == "your_speed_is_max":  # PAR-28 RULE 702.178a / 702.179e
        player = _controller(state, controller_id)
        return player is not None and int(getattr(player, "speed", 0) or 0) >= 4
    if kind == "source_controlled_since_turn_begin":
        # RULE 302.6: this control-history flag applies to all permanents; haste does not change the history.
        return subject is not None and not subject.summoning_sick
    if kind == "your_main_phase":
        active = getattr(state, "active_player", None)
        return (
            active is not None
            and controller_id is not None
            and active.id == controller_id
            and getattr(state, "current_step", "") in ("main1", "main2")
        )
    if kind == "your_combat_phase":
        active = getattr(state, "active_player", None)
        return (
            active is not None
            and controller_id is not None
            and active.id == controller_id
            and getattr(state, "current_step", "") in COMBAT_STEPS
        )
    if kind == "your_upkeep":  # PAR-28 RULE 702.57b Forecast
        active = getattr(state, "active_player", None)
        return (
            active is not None
            and controller_id is not None
            and active.id == controller_id
            and getattr(state, "current_step", "") == "upkeep"
        )
    if kind == "you_attacked_with_this_turn":  # PAR-299 / RULE 508.1a: declared attackers, still counted once combat ends
        if condition.get("subtype") or condition.get("card_type"):
            # "you attacked with a Spacecraft this turn": judged on the characteristics as it was declared.
            return controller_id is not None and state.attacked_with_matching_this_turn(
                controller_id, condition.get("card_type"), (condition.get("subtype") or "").lower() or None,
                int(condition.get("min", 1)),
            )
        declared = state.attackers_declared_this_turn(controller_id) if controller_id is not None else {}
        scope = condition.get("scope", "creature")
        if scope == "source":
            # RULE 400.7: only the very object that attacked, not a later object of the same card.
            seen = declared.get(condition.get("attacker_id"))
            return seen is not None and seen[0] == condition.get("incarnation")
        attackers = [iid for iid, (_incarnation, is_token) in declared.items() if is_token or scope != "token"]
        return len(attackers) >= int(condition.get("min", 1))
    if kind == "source_has_blockers":  # PAR-176 / RULE 509.1a
        return bool(getattr(subject, "blocked_by", None))
    if kind == "source_blocking":
        return getattr(subject, "blocking", None) is not None or bool(
            getattr(subject, "additional_blocking", None)
        )
    if kind == "source_in_combat_with":
        # RULE 509.1a/509.3: the other side of a block is the attackers the subject blocks and the creatures blocking
        # it; a phased-out or departed creature is no longer on the battlefield and does not count.
        if subject is None:
            return False
        from .combat import blocking_attacker_ids, matches_object_filter

        counterpart_ids = [*blocking_attacker_ids(subject), *(getattr(subject, "blocked_by", None) or ())]
        battlefield = {obj.instance_id: obj for obj in state.permanents()}
        return any(
            iid in battlefield and matches_object_filter(battlefield[iid], condition.get("filter") or {}, state=state)
            for iid in counterpart_ids
        )
    if kind == "source_paired":
        return getattr(subject, "paired_with", None) is not None
    if kind == "source_attached_to_affected":
        return (source is not None and affected is not None
                and source.attached_to == affected.instance_id)
    if kind == "source_attached":
        return getattr(subject, "attached_to", None) is not None
    if kind in ("source_equipped", "source_enchanted"):
        from .combat import matches_object_filter

        subtype = "Equipment" if kind == "source_equipped" else "Aura"
        # RULE 301.5 / 303.4: attachment alone is insufficient; an Aura
        # can also be an artifact, and a Fortification is not Equipment.
        count = sum(matches_object_filter(attachment, {"subtype": subtype})
                    for attachment in _attached_to_source(state, subject))
        # PAR-289: "enchanted by exactly one Aura" (Timber Paladin) bounds the count from above as well.
        maximum = condition.get("max")
        return count >= int(condition.get("min", 1)) and (maximum is None or count <= int(maximum))
    if kind in ("source_on_battlefield", "source_controlled_by_you"):
        if subject is None:
            return False
        instance_id = getattr(subject, "instance_id", None)
        return any(o.instance_id == instance_id
                   and (kind == "source_on_battlefield" or o.controller_id == controller_id)
                   for o in state.permanents())
    if kind == "chosen_mode":
        if subject is None:
            return False
        return getattr(subject, "chosen_mode", None) == condition.get("mode")
    if kind == "source_counters":
        if subject is None:
            return False
        n = _counter_count(subject, condition.get("counter"))
        minimum = condition.get("min")
        maximum = condition.get("max")
        if minimum is not None and n < int(minimum):
            return False
        if maximum is not None and n > int(maximum):
            return False
        return True

    if kind == "flag":
        # See `SUBJECT_FLAGS`. An unlisted name is false rather than an
        # attribute read, so card text can never name its own field.
        name = str(condition.get("flag", ""))
        if subject is None or name not in SUBJECT_FLAGS:
            return False
        return bool(getattr(subject, name, False))
    if kind == 'stat_relation':
        from .combat import matches_stat_relation
        return matches_stat_relation(subject, condition.get('name', ''))
    if kind == "power":
        # Derived power (the layer engine's output), so a pump/anthem that
        # already resolved counts — the same read every other characteristic
        # row here makes.
        if subject is None or not hasattr(subject, "instance_id"):
            return False
        return _within(int(getattr(subject, "power", 0) or 0), condition)
    if kind == "toughness":
        if subject is None or not hasattr(subject, "instance_id"):
            return False
        return _within(int(getattr(subject, "toughness", 0) or 0), condition)
    if kind == "mana_value":
        card = getattr(subject, "card", None)
        if card is None:
            return False
        if condition.get("max_selector") is not None:
            # "…if that card's mana value is less than or equal to the number of experience counters you have"
            # (Meren of Clan Nel Toth): the upper bound is a live count selector, not a constant.
            from . import continuous  # local: continuous imports this module

            condition = {**condition, "max": continuous.count_selector(
                state, controller_id, condition["max_selector"], source)}
        return _within(int(getattr(subject, "mana_value", 0) or 0), condition)
    if kind in ("has_keyword", "has_printed_keyword"):
        if subject is None or not hasattr(subject, "instance_id"):
            return False
        from .combat import has
        keyword = str(condition.get("keyword", "")).lower()
        if kind == "has_printed_keyword":
            return (not getattr(subject, "loses_all_abilities", False)
                    and keyword not in subject.removed_keywords
                    and keyword not in subject.temp_removed_keywords
                    and any(str(k).lower() == keyword for k in subject.card.keywords or []))
        return has(subject, keyword)
    if kind == "entered_this_turn":
        entered = getattr(subject, "turn_entered", None)
        return entered is not None and entered == state.internal_turn.number
    if kind == "controls_greatest_power_creature":
        creatures = [o for o in state.permanents() if o.is_creature]
        mine = [o for o in creatures if o.controller_id == controller_id]
        if not mine:
            return False
        return max(o.power or 0 for o in mine) >= max(o.power or 0 for o in creatures)
    if kind == "during_step":
        return getattr(state, "current_step", "") == str(condition.get("step", ""))
    if kind == "during_phase":  # PAR-176 / RULE 500.1
        return getattr(state, "current_phase", "") == str(condition.get("phase", ""))
    if kind == "before_step":  # PAR-176 / RULE 500.1: strictly earlier in the turn than ``step``
        current = getattr(state, "current_step", "")
        limit = str(condition.get("step", ""))
        return current in TURN_STEP_ORDER and limit in TURN_STEP_ORDER and (
            TURN_STEP_ORDER.index(current) < TURN_STEP_ORDER.index(limit)
        )
    if kind == "attacking_opponents_at_least":
        defended: set[str] = set()
        for obj in state.battlefield:
            if obj.controller_id != controller_id or not getattr(obj, "attacking", False):
                continue
            target = obj.combat_defender or {}
            if target.get("kind") == "player":
                defended.add(target.get("id"))
            elif target.get("instance_id") is not None:
                held = state.find_object(target["instance_id"])
                if held is not None:
                    defended.add(held.controller_id if not getattr(held, "protector_id", None) else held.protector_id)
        defended.discard(controller_id)
        return len(defended) >= int(condition.get("min", 2))
    if kind == "nonland_permanents_entered_this_turn":
        from ..models.game.events import EventType  # function-scoped: models must not import game at load

        entered = sum(
            1 for e in state.events_this_turn()
            if e.type == EventType.ENTERS_BATTLEFIELD and e.get("controller_id") == controller_id
            and "land" not in (e.get("object_types") or [])
        )
        return entered >= int(condition.get("min", 2))
    if kind == "controlled_by_monarch":
        owner_id = getattr(subject, "controller_id", None)
        return owner_id is not None and getattr(state, "monarch_id", None) == owner_id
    if kind == "controls_greatest_mana_value_artifact":
        artifacts = [o for o in state.permanents() if o.is_artifact]
        mine = [o for o in artifacts if o.controller_id == controller_id]
        if not mine:
            return False
        value = lambda o: int(getattr(o, "mana_value", 0) or 0)  # noqa: E731
        return max(map(value, mine)) >= max(map(value, artifacts))
    if kind == "dealt_combat_damage_to_player_this_turn":
        instance_id = getattr(subject, "instance_id", None)
        if instance_id is None:
            return False
        return bool(state.combat_damage_to_players_this_turn.get(instance_id))
    if kind == "subtype_dealt_combat_damage_to_player_this_turn":
        from .continuous import derived_subtype_words  # function-scoped: continuous imports this module

        wanted = str(condition.get("subtype") or "").lower()
        if not wanted:
            return False
        for instance_id in state.combat_damage_to_players_this_turn:
            dealer = state.find_object(instance_id)
            if dealer is None:
                continue
            if wanted in {w.lower() for w in derived_subtype_words(dealer)} or wanted in dealer.card.type_line.lower():
                return True
        return False
    if kind == "is_you":
        if subject is None or controller_id is None:
            return False
        if getattr(subject, "instance_id", None) is not None:
            # An object subject reads its controller — "if you controlled
            # that permanent" (Geistwave), RULE 109.4. A player has no
            # ``instance_id``, the same test `is_player` uses.
            return getattr(subject, "controller_id", None) == controller_id
        return getattr(subject, "id", None) == controller_id
    if kind == "is_player":
        # A `Player` has no ``instance_id``; that absence is what the
        # targeting code already uses to tell the two apart.
        return subject is not None and not hasattr(subject, "instance_id")
    if kind == "is_ring_bearer":
        # RULE 701.52a — the controller's chosen bearer, against this
        # subject's own identity.
        player = _controller(state, controller_id)
        bearer_id = getattr(player, "ring_bearer_id", None)
        subject_id = getattr(subject, "instance_id", None)
        return bearer_id is not None and subject_id is not None and bearer_id == subject_id
    if kind == "devoured_creature":
        return bool(getattr(subject, "devoured_creature_visits", ()))
    if kind == "kicked":  # RULE 702.33b/702.34a
        if subject is None:
            return False
        if "cost" in condition:
            # RULE 702.33f: "kicked with its {A} kicker" -- fails closed on a cost the object does not print.
            return kicker_costs.was_kicked_with(subject, condition["cost"])
        return _within(int(getattr(subject, "kicker_count", 0) or 0), condition)
    if kind == "x_paid":  # RULE 107.3c
        if subject is None:
            return False
        return _within(int(getattr(subject, "x_paid", 0) or 0), condition)

    if kind == "is_double_faced":
        from ..models.cards.card_query import is_double_faced_card

        return subject is not None and is_double_faced_card(getattr(subject, "card", subject))

    if kind == "is_token":
        # RULE 111.1 / 603.10a: the flag survives the object's death, so a dies trigger reads its last-known status.
        return subject is not None and bool(getattr(subject, "is_token", False))

    if kind in ("is_card_type", "is_color", "is_subtype"):
        # RULE 109.3 characteristics, read through `continuous`'s own matchers
        # so a *derived* type/colour counts (an animated Vehicle is a creature
        # for "as long as enchanted permanent is a creature") rather than only
        # the printed line. Function-scoped: `continuous` imports this module.
        from .continuous import _has_card_type, _has_color, _has_subtype

        if subject is None:
            return False
        if kind == "is_card_type":
            card_type = condition.get("card_type")
            return bool(card_type) and _has_card_type(subject, str(card_type))
        if kind == "is_color":
            color = condition.get("color")
            return bool(color) and _has_color(subject, [str(color)])
        subtype = condition.get("subtype")
        return bool(subtype) and _has_subtype(subject, str(subtype))

    if kind == "is_supertype":
        return subject is not None and str(condition.get("card_type", "")).lower() in str(subject.card.type_line).partition("—")[0].lower().split()
    if kind == "controls_own_commander":
        return controller_id is not None and any(
            o.is_commander and o.owner_id == controller_id and o.controller_id == controller_id
            for o in state.permanents()
        )
    if kind == "is_legendary":
        return subject is not None and bool(getattr(subject, "is_legendary", False))
    if kind == "you_have_most_cards_in_hand":
        mine = _controller(state, controller_id)
        return mine is not None and all(
            len(mine.hand) > len(p.hand) for p in state.living_players() if p.id != controller_id
        )
    if kind == "is_basic":
        if hasattr(subject, "has_supertype"):
            return subject.has_supertype("basic")
        card = getattr(subject, "card", None)
        supertypes = str(getattr(card, "type_line", "") or "").split("—")[0].lower().split()
        return "basic" in supertypes
    if kind == "was_dealt_damage_this_turn":
        return subject is not None and int(getattr(subject, "damage_marked", 0) or 0) > 0

    if kind == "source_in_graveyard":
        return source is not None and getattr(source, "zone", None) == "graveyard"  # `Zone` is a str enum

    if kind in ("your_turn", "not_your_turn"):
        active = getattr(state, "active_player", None)
        is_yours = active is not None and controller_id is not None and active.id == controller_id
        return is_yours if kind == "your_turn" else not is_yours

    if kind == "captured_player_is_monarch":
        return condition.get("player_id") is not None and state.monarch_id == condition["player_id"]
    if kind == "is_monarch":
        return controller_id is not None and getattr(state, "monarch_id", None) == controller_id
    if kind == "opponent_is_the_monarch":
        monarch = getattr(state, "monarch_id", None)
        return monarch is not None and monarch != controller_id
    if kind == "cards_in_library":
        player = next((p for p in state.players if p.id == controller_id), None)
        return player is not None and _within(len(player.library), condition)
    if kind == "no_monarch":
        # RULE 726.1: there is no monarch until some effect makes a player the monarch.
        return getattr(state, "monarch_id", None) is None
    if kind == "has_initiative":
        return controller_id is not None and getattr(state, "initiative_id", None) == controller_id
    if kind == "has_city_blessing":
        player = _controller(state, controller_id)
        return bool(player is not None and player.has_city_blessing)
    if kind == "has_enduring_story":
        player = _controller(state, controller_id)
        return bool(player is not None and player.has_enduring_story)

    if kind == "control_count":
        selector = condition.get("selector")
        if not selector or controller_id is None:
            return False
        min_power = condition.get("min_power")
        if min_power is not None and selector == "creatures_you_control":
            # "you control a creature with power N or greater" (Bolt Bend) —
            # a per-object power qualifier on the count, not expressible
            # through `continuous.count_selector`'s flat vocabulary (which
            # only counts, never filters by a derived characteristic), so
            # scanned directly rather than adding one selector name per
            # possible threshold.
            n = sum(
                1
                for o in state.battlefield
                if o.is_creature and o.controller_id == controller_id and (o.power or 0) >= min_power
            )
        else:
            from .continuous import count_selector  # local: continuous imports this module

            # ``source`` matters to two selectors (``exiled_with_source``,
            # ``source_x_paid``) that count something about the ability's own
            # permanent rather than the board; it was omitted here while no
            # static named one, and `effect_conditions` routes the shipped
            # ``count_selector_at_least`` gate through this row (ENG-36).
            n = count_selector(state, controller_id, _selector_arg(selector), source=source)
        minimum = condition.get("min")
        maximum = condition.get("max")
        if minimum is not None and n < int(minimum):
            return False
        if maximum is not None and n > int(maximum):
            return False
        return True
    if kind == "control_same_name_at_least":
        if controller_id is None:
            return False
        wanted = str(condition.get("card_type", "land")).lower()
        names: dict[str, int] = {}
        for o in state.permanents():
            if o.controller_id != controller_id or wanted not in o.type_words:
                continue
            for name in o.names:
                names[name] = names.get(name, 0) + 1
        return max(names.values(), default=0) >= int(condition.get("min", 1))
    if kind == "control_legendary_subtype":
        # "as long as you control a legendary Assassin" (Brotherhood Spy and
        # the like) — a live board read, like `control_count` above.
        # RULE 205.2 / 205.3: the noun is either a subtype ("legendary Assassin") or a card type ("legendary
        # creature" -- Errand-Rider of Gondor), and a legendary Equipment is no creature.
        # ENG-70: ``types`` holds type-line words (a card type or a subtype), any one of which qualifies.
        words = _type_words(condition)
        return bool(words and controller_id is not None and any(
            o.controller_id == controller_id
            and o.is_legendary
            and any(word in o.type_words or o.has_subtype(word) for word in words)
            for o in state.battlefield
        ))
    if kind == "control_permanent_of_each_color":
        # "As long as you control a permanent of each color" (Spirit of
        # Resistance, PAR-78) — unlike `control_count`'s single min/max
        # threshold on one selector, this is five independent booleans
        # (one per WUBRG colour) ANDed together; a devotion-shaped check,
        # not a count.
        if controller_id is None:
            return False
        present = {
            c
            for o in state.battlefield
            if o.controller_id == controller_id
            for c in o.colors
        }
        return {"W", "U", "B", "R", "G"}.issubset(present)
    if kind == "opponent_count":
        # "As long as **an** opponent has N or more cards in their graveyard"
        # (Blackbloom Rogue) — the same `count_selector` vocabulary as
        # ``control_count``, evaluated once per opponent and satisfied by any
        # one of them. "Each opponent" is a different (and so far unprinted in
        # this shape) reading and is deliberately not modeled.
        from .continuous import count_selector  # local: continuous imports this module

        selector = condition.get("selector")
        if not selector or controller_id is None:
            return False
        minimum = condition.get("min")
        maximum = condition.get("max")
        for other in getattr(state, "players", []):
            if other.id == controller_id:
                continue
            n = count_selector(state, other.id, _selector_arg(selector), source=source)
            if minimum is not None and n < int(minimum):
                continue
            if maximum is not None and n > int(maximum):
                continue
            return True
        return False
    if kind == "event_this_turn":
        trigger = condition.get("trigger")
        if not isinstance(trigger, dict) or controller_id is None:
            return False
        n = _events_this_turn_matching(state, trigger, source, controller_id, condition.get("scope"))
        minimum = condition.get("min")
        maximum = condition.get("max")
        if minimum is not None and n < int(minimum):
            return False
        if maximum is not None and n > int(maximum):
            return False
        return True
    if kind == "opponent_has_more":
        # "…if an opponent controls more lands than you" — some one opponent's
        # count of the selector exceeds the ability controller's own (RULE 107.1
        # comparison of two counts of the same structured selector, each read from
        # its own player's point of view).
        from .continuous import count_selector  # local: continuous imports this module

        selector = condition.get("selector")
        if not selector or controller_id is None:
            return False
        mine = count_selector(state, controller_id, _selector_arg(selector), source=source)
        margin = int(condition.get("margin", 1) or 1)  # "at least N more creatures than you" (Avatar of Might)
        # "at the beginning of each opponent's end step, if that player controls more creatures than you" (Keeper of the
        # Accord): ``of_player: active_player`` compares only the player whose step it is, not "an opponent" (RULE 102.2).
        only_active = condition.get("of_player") == "active_player"
        active_id = getattr(getattr(state, "active_player", None), "id", None)
        return any(
            count_selector(state, other.id, _selector_arg(selector), source=source) >= mine + margin
            for other in getattr(state, "players", [])
            if other.id != controller_id and (not only_active or other.id == active_id)
        )
    if kind == "opponent_has_fewer":
        # RULE 107.1: a comparison of two counts of the same selector, read from each player's own point of view.
        from .continuous import count_selector  # local: continuous imports this module

        selector = condition.get("selector")
        if not selector or controller_id is None:
            return False
        mine = count_selector(state, controller_id, _selector_arg(selector), source=source)
        return any(
            count_selector(state, other.id, _selector_arg(selector), source=source) < mine
            for other in getattr(state, "players", [])
            if other.id != controller_id
        )
    if kind == "control_named":
        # "As long as you control a <specific card>" — matched on name, the
        # only stable identity a parsed condition can carry (an instance id
        # can't exist at parse time). Case-folded, since `normalize`
        # lowercases every clause the parser sees.
        name = _same_card_name_key(str(condition.get("name") or ""))
        if not name or controller_id is None:
            return False
        return any(
            _same_card_name_key(getattr(o, "name", "") or "") == name
            and o.controller_id == controller_id
            for o in state.permanents()
        )

    if kind == "no_creatures_on_battlefield":
        # "At the beginning of the end step, if no creatures are on the
        # battlefield, sacrifice ~." (Pyrohemia) — global, unlike
        # ``controls_subtype``'s controller-scoped count.
        return not any(o.is_creature for o in state.battlefield)
    if kind == "combats_this_turn":
        # RULE 603.4's textbook example — "if it's the first combat phase of
        # the turn" is ``max`` 1, and the extra-combat self-loop guard every
        # such grant needs is the same quantity's other bound, rather than a
        # second key.
        return _within(int(getattr(state, "combats_this_turn", 0) or 0), condition)
    if kind == "day_night":
        return condition.get("designation") in {"day", "night"} and state.day_night == condition["designation"]
    if kind == "spells_cast_last_turn":
        # The pre-daybound werewolf day/night check (RULE 603.4), reading
        # `GameState._last_turn_spell_count` — the same field
        # `RulesEngine.apply_day_night_turn_check` (RULE 732.2a/2b) uses.
        # No previous turn (turn 1) means neither bound is answerable, so
        # the condition simply doesn't hold, matching that check's own
        # turn-1 no-op.
        if getattr(state, "_last_turn_player_id", None) is None:
            return False
        return _within(int(getattr(state, "_last_turn_spell_count", 0) or 0), condition)

    if kind == "spells_cast_this_turn":
        if controller_id is None:
            return False
        if condition.get("scope") == "opponents":
            # RULE 102.2: "an opponent cast 2 or more spells" is one opponent's own tally, never the sum of several.
            return any(
                _within(int((getattr(state, "spells_cast_this_turn", {}) or {}).get(other.id, 0)), condition)
                for other in state.living_players() if other.id != controller_id
            )
        return _within(
            int((getattr(state, "spells_cast_this_turn", {}) or {}).get(controller_id, 0)),
            condition,
        )

    if kind == "cards_played_from_exile_this_turn":
        if controller_id is None:
            return False
        return _within(
            int((getattr(state, "cards_played_from_exile_this_turn", {}) or {}).get(controller_id, 0)),
            condition,
        )

    player = _controller(state, controller_id)
    if player is None:
        return False
    if kind == "completed_dungeon":
        # RULE 309.7: completing a dungeon is a designation of that player.
        return bool(player.completed_dungeons)
    if kind == "life_at_least":
        return int(getattr(player, "life", 0)) >= int(condition.get("amount", 0))
    if kind == "life_over_starting_at_least":
        # "As long as you have at least 7 life more than your starting life total" (Righteous Valkyrie).
        return int(getattr(player, "life", 0)) - int(getattr(player, "starting_life", 0)) >= int(
            condition.get("amount", 0)
        )
    if kind == "life_at_most":
        return int(getattr(player, "life", 0)) <= int(condition.get("amount", 0))
    if kind == "life_most_or_tied":
        # RULE 119.1: each player has a life total; "most life" compares against every other player still in the game.
        return all(int(getattr(player, "life", 0)) >= int(getattr(p, "life", 0))
                   for p in state.living_players() if p.id != player.id)
    if kind == "opponent_life_at_most":
        # "as long as an opponent has 10 or less life" (Bloodghast, PAR-60) —
        # true when *any one* opponent satisfies it, the same "an opponent"
        # semantics as ``opponent_count``.
        threshold = int(condition.get("amount", 0))
        return any(
            int(getattr(p, "life", 0)) <= threshold
            for p in getattr(state, "players", [])
            if p.id not in (None, controller_id)
        )
    if kind == "any_player_cards_in_hand_at_most":
        return any(len(getattr(p, "hand", [])) <= int(condition.get("amount", 0)) for p in getattr(state, "players", []))
    if kind == "each_player_life_at_most":
        return all(int(getattr(p, "life", 0)) <= int(condition.get("amount", 0)) for p in state.living_players())
    if kind == "each_player_cards_in_hand_at_most":
        return all(len(getattr(p, "hand", [])) <= int(condition.get("amount", 0)) for p in state.living_players())
    if kind == "any_library_cards_at_most":
        return any(len(p.library) <= int(condition.get("amount", 0)) for p in state.players)
    if kind == "energy_paid_or_lost_this_turn_at_least":
        spent = sum(
            int(e.get("amount") or 0) for e in state.events_this_turn()
            if getattr(e.type, "name", e.type) == "COUNTERS_REMOVED" and e.get("is_player")
            and e.get("kind") == "energy" and e.get("target_id") == controller_id)
        return spent >= int(condition.get("amount", 0))
    if kind == "power_at_most_cards_in_hand":
        hand_owner = _controller(state, condition.get("player_id") or controller_id)
        creature = _subject(condition, state, source, affected)
        return (hand_owner is not None and creature is not None
                and int(creature.power or 0) <= len(getattr(hand_owner, "hand", [])))
    if kind == "cards_in_hand_at_least":
        return len(getattr(player, "hand", [])) >= int(condition.get("amount", 0))
    if kind == "cards_in_hand_at_most":
        return len(getattr(player, "hand", [])) <= int(condition.get("amount", 0))
    if kind == "drawn_cards_at_least":
        # "As long as you've drawn two or more cards this turn" (Spinehorn
        # Minotaur-shaped). `GameState.cards_drawn_this_turn` already exists —
        # it is what `continuous`'s ``draw_limit`` permission reads (RULE
        # 616-area "you can't draw more than one card each turn") — and is
        # reset per turn by the same bookkeeping, so this is a read, not a new
        # counter.
        drawn = getattr(state, "cards_drawn_this_turn", None) or {}
        amount = int(condition.get("amount", 0))
        if condition.get("scope") == "opponents":
            return any(
                int(drawn.get(p.id, 0) or 0) >= amount
                for p in state.living_players() if p.id != controller_id
            )
        return int(drawn.get(controller_id, 0) or 0) >= amount
    if kind == "mana_color_spent_to_cast_at_least":
        color = str(condition.get("color", "")).upper()
        return int((getattr(source, "mana_by_color_spent_to_cast", None) or {}).get(color, 0)) >= int(condition.get("amount", 1))
    if kind == "treasure_mana_spent_to_cast":
        return int(getattr(source, "mana_spent_to_cast_treasure", 0) or 0) > 0
    if kind == "treasure_mana_spent_to_activate":
        return int(getattr(source, "mana_spent_to_activate_treasure", 0) or 0) > 0
    if kind == "cast_instant_or_sorcery_this_turn":
        cast = getattr(state, "cast_instant_or_sorcery_this_turn", None) or {}
        return bool(cast.get(controller_id, False))
    if kind == "cast_spell_this_turn":
        return bool((getattr(state, "spells_cast_this_turn", None) or {}).get(controller_id, 0))
    if kind == "opponent_cast_spell_this_turn":  # PAR-226 (Captain Mar-Vell): any opponent of the controller
        cast = getattr(state, "spells_cast_this_turn", None) or {}
        return any(count and pid != controller_id for pid, count in cast.items())
    if kind == "power_parity":  # PAR-226 (Kianne): derived power (RULE 613), even/odd (RULE 107.1: negatives too)
        if subject is None or not hasattr(subject, "instance_id"):
            return False
        return (int(getattr(subject, "power", 0) or 0) % 2 == 0) == (condition.get("parity") == "even")
    if kind == "cast_noncreature_spell_this_turn":
        cast = getattr(state, "noncreature_spells_cast_this_turn", None) or {}
        return int(cast.get(controller_id, 0) or 0) > 0
    if kind == "gained_life_this_turn":
        # "if you gained life this turn" (Eccentric Pestfinder / Witch of the
        # Moors / Mortality Spear, PAR-60) — `GameState.life_gained_this_turn`
        # is bumped at `RulesEngine.gain_life`'s single choke point and reset
        # per turn, so this is a read, not a new counter. Optional ``amount``
        # (default 1) for the rare "gained N or more life this turn" phrasing.
        gained = getattr(state, "life_gained_this_turn", None) or {}
        if condition.get("scope") == "opponents":  # PAR-283 (Needlebite Trap): any one opponent
            return any(
                int(gained.get(p.id, 0) or 0) >= int(condition.get("amount", 1) or 1)
                for p in state.living_players() if p.id != controller_id
            )
        return int(gained.get(controller_id, 0) or 0) >= int(condition.get("amount", 1) or 1)
    if kind == "faced_dilemma_this_turn":
        # RULE 700.17: "has faced a dilemma this turn" means that player chose one or more modes for a spell or
        # ability this turn; the count (per spell/ability) is the event-log tally, so a copy never adds to it.
        faced = getattr(state, "dilemmas_faced_this_turn", None) or {}
        return int(faced.get(controller_id, 0) or 0) >= int(condition.get("amount", 1) or 1)
    if kind == "descended_this_turn":
        return controller_id in (getattr(state, "permanent_card_to_graveyard_this_turn", None) or set())
    if kind == "card_left_graveyard_this_turn":
        return controller_id in getattr(state, "cards_left_graveyard_this_turn", set())
    if kind == "graveyard_card_type_count_at_least":
        # "if there are 3 or more artifact and/or creature cards in your
        # graveyard" (Lorehold Archivist, PAR-60). + ``types`` (a list of
        # lowercase card-type words, ORed per card) and ``amount``.
        want = {str(t).lower() for t in (condition.get("types") or [])}
        need = int(condition.get("amount", 1) or 1)
        hits = sum(
            1 for o in getattr(player, "graveyard", [])
            if want & {w for w in getattr(o, "type_words", set()) if w != "permanent"}
        )
        return hits >= need
    if kind == "control_no_creatures_with_keyword":
        # "if you control no creatures with decayed" (Jadar, Ghoulcaller of
        # Nephalia, PAR-60) — a keyword-scoped control-count, unlike
        # ``control_count``'s subtype selectors. + ``keyword`` (a lowercase
        # keyword slug checked against each creature's granted + intrinsic
        # keyword union).
        word = str(condition.get("keyword", "")).lower()
        try:
            from .continuous import _obj_keywords
        except Exception:  # pragma: no cover - defensive
            _obj_keywords = None
        for o in getattr(state, "battlefield", []):
            if not (o.is_creature and o.controller_id == controller_id):
                continue
            kws = _obj_keywords(o) if _obj_keywords else (
                set(getattr(o, "granted_keywords", set()))
                | set(getattr(o, "intrinsic_keywords", set()))
            )
            if word in {str(k).lower() for k in kws}:
                return False
        return True
    if kind == "any_player_cards_in_hand_at_most":
        # "if a player has one or fewer cards in hand" (Naktamun Lorespinner,
        # PAR-60) — "a player" = any player, including you. + ``amount``.
        n = int(condition.get("amount", 0))
        return any(
            len(getattr(p, "hand", [])) <= n for p in getattr(state, "players", [])
        )
    if kind == "active_player_cards_in_hand_at_most":
        active = getattr(state, "active_player", None)
        if active is None:
            return False
        return len(getattr(active, "hand", [])) <= int(condition.get("amount", 0))
    if kind == "opponent_controls_at_least":
        from .combat import matches_object_filter  # function-scoped: combat imports models lazily

        need = int(condition.get("min", 1) or 1)
        return any(
            sum(1 for o in state.permanents_controlled_by(p.id)
                if matches_object_filter(o, condition.get("filter"), state=state)) >= need
            for p in state.living_players() if p.id != controller_id
        )
    if kind == "opponent_controls_more_lands":
        from .continuous import count_selector
        mine = count_selector(state, controller_id, "lands_you_control")
        # PAR-176: "at least N more lands than you" -- ``margin`` defaults to the plain "more" (1).
        margin = int(condition.get("margin", 1) or 1)
        return any(
            count_selector(state, p.id, "lands_you_control") >= mine + margin
            for p in getattr(state, "players", [])
            if p.id not in (None, controller_id)
        )
    if kind == "you_dealt_damage_this_turn_at_least":
        # PAR-32 (Dragon Cultist): "if a source you controlled dealt N or
        # more damage this turn" — `GameState.damage_dealt_by_this_turn`,
        # keyed by the dealing source's controller.
        by = getattr(state, "damage_dealt_by_this_turn", None) or {}
        return int(by.get(controller_id, 0) or 0) >= int(condition.get("amount", 1) or 1)
    if kind == "creature_card_to_graveyard_this_turn":
        # PAR-32 (Cloakwood Hermit): "if a creature card was put into your
        # graveyard from anywhere this turn" — `GameState.creature_card_to_
        # graveyard_this_turn`, a set of owner ids.
        seen = getattr(state, "creature_card_to_graveyard_this_turn", None) or set()
        return controller_id in seen
    if kind == "you_placed_counter_on_creature_this_turn":
        # Lasting Tarfire: "if you put a counter on a creature this turn" —
        # `GameState.counter_placed_on_creature_this_turn`, a set of the
        # COUNTER event's causer (``source_controller_id``) ids.
        if counter := condition.get("counter"):
            from .condition_query import counter_placement_this_turn

            return counter_placement_this_turn(state, controller_id, counter, creature=True)
        seen = getattr(state, "counter_placed_on_creature_this_turn", None) or set()
        return controller_id in seen
    if kind == "counter_put_on_source_this_turn":
        if counter := condition.get("counter"):
            from .condition_query import counter_placement_this_turn

            return source is not None and counter_placement_this_turn(state, controller_id, counter, recipient=source)
        source_id = getattr(source, "instance_id", None)
        return source_id is not None and any(
            e.type == "COUNTER" and e.get("target_id") == source_id and (e.get("amount") or 0) > 0
            for e in state.events_this_turn()
        )
    if kind == "first_creature_spell_this_turn":
        counts = getattr(state, "spell_type_cast_counts_this_turn", None) or {}
        return (counts.get(controller_id, {}) or {}).get("creature", 0) == 0
    if kind == "subtype_in_graveyard":
        # PAR-30: "as long as there's a `<subtype>` card in your graveyard."
        # A live scan of the controller's graveyard for a card whose type
        # line carries the named word (main type or subtype) — the same
        # convention `effects.ConditionalEffect`'s `graveyard_has_type`
        # branch uses, just as an `active_if` static gate.
        words = _type_words(condition)
        if not words:
            return False
        minimum = int(condition.get("min", 1) or 1)
        hits = sum(
            1 for obj in getattr(player, "graveyard", [])
            if any(word in obj.card.type_line.lower() for word in words)
        )
        return hits >= minimum
    if kind == "distinct_mana_values_in_graveyard_at_least":
        # Sewer Crocodile: cards with the same mana value count only once.
        minimum = int(condition.get("min", 1) or 1)
        return len({
            int(getattr(obj, "mana_value", 0) or 0)
            for obj in getattr(player, "graveyard", [])
        }) >= minimum
    if kind == "another_subtype_entered_this_turn":
        # MEC-46 (Galadriel): a permanent other than the source, controlled
        # by "you", carrying the named type word, that entered this turn.
        words = _type_words(condition)
        if not words:
            return False
        src_id = getattr(source, "instance_id", None)
        turn = getattr(state.internal_turn, "number", None)
        for obj in state.permanents():
            if obj.instance_id == src_id:
                continue
            if getattr(obj, "controller_id", None) != controller_id:
                continue
            if getattr(obj, "turn_entered", None) != turn:
                continue
            if any(word in obj.type_words or obj.has_subtype(word) for word in words):
                return True
        return False
    if kind == "card_types_in_graveyard_at_least":
        # RULE 702.137's "Delirium" — count *distinct card types* (RULE
        # 205.2a) among cards in your graveyard (Dragon's Rage Channeler/
        # Winter, Misanthropic Guide-shaped). `continuous.card_types_of`
        # drops what `GameObject.type_words` carries that isn't a card type:
        # the synthetic "permanent" marker and every supertype — a Legendary
        # Sorcery used to count as two types here.
        from .continuous import card_types_of  # local: continuous imports this module

        types: set[str] = set()
        for obj in getattr(player, "graveyard", []):
            types |= card_types_of(obj)
        return len(types) >= int(condition.get("amount", 0))
    if kind == "graveyard_count":
        # RULE 702.19 Threshold's raw card count, unlike
        # ``card_types_in_graveyard_at_least`` (distinct types) or
        # ``graveyard_card_type_count_at_least`` (a type filter).
        return _within(len(getattr(player, "graveyard", []) or []), condition)
    if kind == "any_graveyard_count":
        # RULE 404.1: "a graveyard" is any one player's graveyard, so the largest of them decides, not the sum.
        return _within(max((len(getattr(p, "graveyard", []) or []) for p in state.players), default=0), condition)
    if kind == "ring_tempted":
        # RULE 701.51b — `Player.ring_level`, capped at 4.
        return _within(int(getattr(player, "ring_level", 0) or 0), condition)
    if kind == "creatures_died_this_turn":
        # `GameState.creatures_died_this_turn`, tallied at
        # `RulesEngine._move_to_graveyard`'s own DIES handling.
        died = getattr(state, "creatures_died_this_turn", None) or {}
        return _within(int(died.get(controller_id, 0) or 0), condition)
    if kind == "void_this_turn":
        from ..models.game.events import EventType

        # Void is game-wide, including tokens and opponents' permanents.
        # RULE 603.10: use the departure event's last-known types.
        return any(
            (e.type == EventType.LEAVES_BATTLEFIELD and e.get("object_types")
             and "land" not in e.get("object_types"))
            or (e.type == EventType.SPELL_CAST and e.get("warped", False))
            for e in state.events_this_turn()
        )
    if kind == "permanent_left_battlefield_this_turn":  # MEC-84 — Revolt
        left = getattr(state, "permanents_left_battlefield_this_turn", None) or {}
        return _within(int(left.get(controller_id, 0) or 0), condition, default_min=1)
    if kind == "creature_left_battlefield_this_turn":  # MEC-84
        left = getattr(state, "creatures_left_battlefield_this_turn", None) or {}
        return _within(int(left.get(controller_id, 0) or 0), condition, default_min=1)
    if kind == "opponent_was_dealt_damage_this_turn":
        # RULE 120.3a–b: damage is independent of life loss (including
        # infect), and "an opponent" tests each opponent separately.
        dealt = state.damage_dealt_to_players_this_turn
        return any(
            _within(int(dealt.get(p.id, 0) or 0), condition, default_min=1)
            for p in state.living_players()
            if p.id != controller_id
        )
    if kind == "opponent_lost_life_this_turn":
        # True when *any one* opponent is inside the bounds — the same "an
        # opponent" reading as ``opponent_count``/``opponent_life_at_most``.
        lost = getattr(state, "life_lost_this_turn", None) or {}
        return any(
            _within(int(lost.get(p.id, 0) or 0), condition)
            for p in state.living_players()
            if p.id != controller_id
        )
    if kind == "life_lost_this_turn":
        lost = getattr(state, "life_lost_this_turn", None) or {}
        if condition.get("scope") == "you":
            return _within(int(lost.get(controller_id, 0) or 0), condition)
        if condition.get("scope") == "any":
            return any(_within(int(lost.get(p.id, 0) or 0), condition)
                       for p in state.living_players())
        return False
    if kind == "opponent_attacked_you_last_turn":
        # RULE 508.1 / 500.1: a declared attack against the controller in that player's own latest turn (the one
        # `GameState.attacked_player_during_last_turn` reads for Weathered Sentinels' defender permission).
        return controller_id is not None and any(
            state.attacked_player_during_last_turn(other.id, controller_id)
            for other in state.living_players() if other.id != controller_id
        )
    if kind == "life_lost_last_turn":
        lost: dict[str, int] = {}
        for event in state.events_last_turn():
            if event.type == "LIFE_LOST":
                pid = event.get("player_id")
                if pid is not None:
                    lost[pid] = lost.get(pid, 0) + int(event.get("amount") or 0)
        if condition.get("scope") == "you":
            return _within(lost.get(controller_id, 0), condition, default_min=1)
        if condition.get("scope") == "opponents":
            return any(_within(lost.get(p.id, 0), condition, default_min=1)
                       for p in state.living_players() if p.id != controller_id)
        return False
    if kind == "source_dealt_damage_to_opponent_this_turn":
        source_id = getattr(source, "instance_id", None)
        return source_id is not None and any(
            event.type == "DAMAGE" and event.get("source_id") == source_id
            and event.get("is_player") and event.get("target_id") != event.get("source_controller_id")
            and int(event.get("amount") or 0) > 0
            for event in state.events_this_turn()
        )
    if kind == "source_damage_received_this_turn":
        source_id = getattr(source, "instance_id", None)
        if source_id is None:
            return False
        total = sum(int(event.get("amount") or 0) for event in state.events_this_turn()
                    if event.type == "DAMAGE" and not event.get("is_player")
                    and event.get("target_id") == source_id)
        return _within(total, condition)
    if kind == "opponent_poison_at_least":
        amount = int(condition.get("amount", 0))
        return any(int(getattr(p, "poison", 0) or 0) >= amount
                   for p in state.living_players() if p.id != controller_id)
    if kind == "controls_subtype":
        # A live battlefield scan for the controller's own permanents whose
        # printed *subtype* portion carries the word — the same word-list
        # convention `segmenter._SACRIFICE_TYPE_TRIGGER_RE`/
        # `_NAMED_TOKEN_WORDS` already trust. ``min`` defaults to 1, since
        # "you control a Food" is the only phrasing that reaches here
        # without an explicit bound.
        word = str(condition.get("subtype", "")).lower()
        if not word:
            return False
        n = sum(
            1 for o in state.battlefield
            if o.controller_id == controller_id
            and o.has_subtype(word)
        )
        return _within(n, condition, default_min=1)
    if kind == "opponent_cast_matching_spell_this_turn":
        # RULE 601.2i: a spell is cast once its cost is paid; the SPELL_CAST event snapshots its colours and types.
        from ..models.game.events import EventType  # function-scoped: models must not import game at load

        wanted_colors = {str(c).upper() for c in (condition.get("colors") or [])}
        wanted_types = {str(t).lower() for t in (condition.get("spell_types") or [])}
        for e in state.events_this_turn():
            who = e.get("player_id")
            if e.type != EventType.SPELL_CAST or who is None or who == controller_id:
                continue
            if wanted_colors and not wanted_colors & {str(c).upper() for c in (e.get("colors") or [])}:
                continue
            if wanted_types and not wanted_types & {str(t).lower() for t in (e.get("object_types") or [])}:
                continue
            return True
        return False
    if kind == "opponent_permanents_entered_this_turn":
        # "an opponent had two or more lands enter the battlefield under their control this turn" (RULE 603.6a): one
        # opponent's entries are counted, filtered by the entered object's card type and (as it is now) colour.
        from ..models.game.events import EventType  # function-scoped: models must not import game at load

        wanted_type = str(condition["card_type"]).lower() if condition.get("card_type") else None
        wanted_color = str(condition["color"]).upper() if condition.get("color") else None
        entered: dict[str, int] = {}
        for e in state.events_this_turn():
            who = e.get("controller_id")
            if e.type != EventType.ENTERS_BATTLEFIELD or who is None or who == controller_id:
                continue
            if wanted_type is not None and wanted_type not in {str(t).lower() for t in (e.get("object_types") or [])}:
                continue
            if wanted_color is not None:
                obj = state.find_object(e.get("instance_id"))
                if obj is None or wanted_color not in obj.colors:
                    continue  # unreadable colour never matches (fail closed)
            entered[who] = entered.get(who, 0) + 1
        return any(count >= int(condition.get("min", 1) or 1) for count in entered.values())
    if kind == "opponent_searched_library_this_turn":
        from ..models.game.events import EventType  # function-scoped: models must not import game at load

        return any(
            e.type == EventType.LIBRARY_SEARCHED and e.get("player_id") not in (None, controller_id)
            for e in state.events_this_turn()
        )
    if kind == "opponent_cards_to_graveyard_this_turn":
        # RULE 603.6c: a card (not a token, RULE 111.7) put into one opponent's graveyard from anywhere this turn.
        from ..models.game.events import EventType  # function-scoped: models must not import game at load

        # A mill reports its cards as one CARDS_MILLED batch rather than per-card arrivals, so both are read by card.
        arrived: dict[Any, set[Any]] = {}
        for e in state.events_this_turn():
            if e.type == EventType.PUT_INTO_GRAVEYARD and not e.get("is_token"):
                arrivals = [(e.get("owner_id"), e.get("instance_id"))]
            elif e.type == EventType.CARDS_MILLED:
                arrivals = [(c.get("owner_id"), c.get("instance_id")) for c in e.get("cards") or []]
            else:
                continue
            for owner, instance_id in arrivals:
                if owner not in (None, controller_id):
                    arrived.setdefault(owner, set()).add(instance_id)
        return any(len(ids) >= int(condition.get("min", 1) or 1) for ids in arrived.values())
    if kind == "own_spell_countered_by_opponent_this_turn":
        # RULE 701.5a: the countered spell was this player's, the spell or ability that countered it an opponent's.
        from ..models.game.events import EventType  # function-scoped: models must not import game at load

        wanted = {str(t).lower() for t in condition.get("spell_types") or []}
        return any(
            e.type == EventType.SPELL_COUNTERED and e.get("spell_controller_id") == controller_id
            and e.get("player_id") not in (None, controller_id)
            and (not wanted or wanted & {str(t).lower() for t in e.get("spell_types") or []})
            for e in state.events_this_turn()
        )
    if kind == "creature_stat_extreme":
        # RULE 208.1 / 107.1: compare derived power or toughness over every creature on the battlefield; a tie for the
        # extreme counts (the printed "or tied for"), so the holder only has to equal the extreme value.
        stat = condition.get("stat")
        extreme = condition.get("extreme")
        if stat not in CREATURE_EXTREME_STATS or extreme not in CREATURE_EXTREMES:
            return False  # fail closed on an unknown stat or direction
        values = {id(o): int(getattr(o, stat, 0) or 0) for o in state.permanents() if o.is_creature}
        if not values:
            return False
        best = (max if extreme == "greatest" else min)(values.values())
        if condition.get("holder") == "you_control":
            return any(
                values[id(o)] == best for o in state.permanents()
                if o.is_creature and o.controller_id == controller_id
            )
        return subject is not None and id(subject) in values and values[id(subject)] == best
    if kind == "creatures_attacking_matching":
        # RULE 508.1k: attacking creatures; "a black creature with flying is attacking" / "exactly one creature is attacking".
        from . import combat  # function-scoped: combat imports this module's neighbours at load

        wanted_colors = {str(c).upper() for c in (condition.get("colors") or [])}
        keyword = str(condition["keyword"]).lower() if condition.get("keyword") else None
        count = sum(
            1 for o in state.permanents()
            if o.is_creature and getattr(o, "attacking", False)
            and (not wanted_colors or wanted_colors & set(o.colors))
            and (keyword is None or combat.has(o, keyword))
        )
        return _within(count, condition, default_min=1)
    if kind == "damaged_by_creatures_this_turn":
        # "if you've been dealt damage by two or more creatures this turn" (Inferno Trap): distinct creature sources.
        from ..models.game.events import EventType  # function-scoped: models must not import game at load

        sources: set[Any] = set()
        for e in state.events_this_turn():
            if e.type != EventType.DAMAGE or not e.get("is_player") or e.get("target_id") != controller_id:
                continue
            source_obj = state.find_object(e.get("source_id"))
            if source_obj is not None and getattr(source_obj, "is_creature", False) and int(e.get("amount", 0) or 0) > 0:
                sources.add(e.get("source_id"))
        return len(sources) >= int(condition.get("min", 1) or 1)
    if kind == "opponent_cast_color_this_turn":
        # "…if an opponent has cast a blue or black spell this turn."
        # (Veil of Summer) — any opponent's `GameState.
        # spell_colors_cast_this_turn` intersecting ``colors``.
        wanted = {str(c).upper() for c in (condition.get("colors") or [])}
        cast = getattr(state, "spell_colors_cast_this_turn", None) or {}
        return any(colors & wanted for pid, colors in cast.items() if pid != controller_id)
    if kind == "another_spell_cast_this_turn":
        color = condition.get("color")
        spell_type = condition.get("spell_type")
        if color and not spell_type:
            counts = getattr(state, "spell_color_cast_counts_this_turn", None) or {}
            return int((counts.get(controller_id, {}) or {}).get(str(color).upper(), 0)) >= 2
        if spell_type and not color:
            counts = getattr(state, "spell_type_cast_counts_this_turn", None) or {}
            return int((counts.get(controller_id, {}) or {}).get(str(spell_type).lower(), 0)) >= 2
        return False
    return False


def condition_from_legacy_params(params: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The pre-existing per-card gate params → this vocabulary, or ``None``.

    `continuous.group_selector_objects` grew three ad-hoc conditional gates
    before this module existed, and every shipped `AbilitySpec` still spells
    them that way. Rather than rewrite those specs (and the tests pinning
    them), they are translated here so there is exactly one evaluator:

    * ``active_player_only``  → ``your_turn``
    * ``min_level``/``max_level`` (+ ``level_counter``) → ``source_counters``
    * ``min_count_selector``/``min_count``  → ``control_count``

    Returns ``None`` when the params carry no legacy gate at all.
    """
    if params.get("active_player_only"):
        return {"kind": "your_turn"}
    min_level = params.get("min_level")
    max_level = params.get("max_level")
    if min_level is not None or max_level is not None:
        condition: dict[str, Any] = {
            "kind": "source_counters",
            "counter": params.get("level_counter") or "level",
        }
        if min_level is not None:
            condition["min"] = min_level
        if max_level is not None:
            condition["max"] = max_level
        return condition
    selector = params.get("min_count_selector")
    minimum = params.get("min_count")
    if selector is not None and minimum is not None:
        return {"kind": "control_count", "selector": selector, "min": minimum}
    return None


def describe(condition: Optional[dict[str, Any]]) -> str:
    """A terse German label for the board's static-effect trace panel.

    Matches `continuous._describe_combat_restriction`'s register: a few words
    naming the gate, not a sentence.
    """
    if not condition:
        return ""
    kind = str(condition.get("kind", ""))
    if kind == "all":
        parts = [describe(sub).removeprefix("solange ") for sub in (condition.get("conditions") or [])]
        return "solange " + " und ".join(p for p in parts if p) if parts else "bedingt"
    if kind == "any":
        parts = [describe(sub).removeprefix("solange ") for sub in (condition.get("conditions") or [])]
        return "solange " + " oder ".join(p for p in parts if p) if parts else "bedingt"
    if kind == "not":
        inner = describe(condition.get("condition")).removeprefix("solange ")
        return f"solange nicht {inner}" if inner else "bedingt"
    # The subject-scoped rows read "solange <X>"; with ``of`` naming something
    # other than the source, say which permanent is meant.
    of = condition.get("of") or "source"
    subject = {"attached": "verzaubertes/ausgerüstetes Objekt", "affected": "betroffen"}.get(of, "")
    prefix = f"solange {subject} " if subject else "solange "
    labels = {
        "source_tapped": "getappt",
        "source_untapped": "ungetappt",
        "source_monstrous": "monströs",
        "source_harnessed": "gezähmt",
        "source_prepared": "vorbereitet",
        "source_attacking": "angreifend",
        "source_blocking": "blockend",
        "source_in_combat_with": "im Kampf mit einer passenden Kreatur",
        "source_paired": "verbündet",
        "source_attached": "angelegt",
        "source_attached_to_affected": "an das betroffene Objekt angelegt",
        "source_equipped": "ausgerüstet",
        "source_enchanted": "verzaubert",
        "source_attacked_this_turn": "hat diesen Zug angegriffen",
        "your_main_phase": "in deiner Hauptphase",
        "your_combat_phase": "in deiner Kampfphase",
        "you_attacked_this_turn": "du hast diesen Zug angegriffen",
        "you_attacked_with_this_turn": "du hast diesen Zug mit dem genannten Angreifer angegriffen",
        "source_solved": "solange gelöst",
    }
    if kind == "your_speed_is_max":
        return "solange Höchsttempo (Speed 4)"
    if kind in labels:
        return prefix + labels[kind]
    if kind == "your_turn":
        return "nur in deinem Zug"
    if kind == "not_your_turn":
        return "nur außerhalb deines Zuges"
    if kind == "source_in_graveyard":
        return "nur beim Wirken aus dem Friedhof"
    if kind == "is_monarch":
        return "solange Monarch"
    if kind == "has_initiative":
        return "solange Initiative"
    if kind == "has_city_blessing":
        return "solange Segen der Stadt"
    if kind == "has_enduring_story":
        return "solange andauernde Geschichte"
    if kind == "source_on_battlefield":
        return prefix + "im Spiel"
    if kind == "is_card_type":
        return prefix + f"ein(e) {condition.get('card_type', '')}"
    if kind == "is_double_faced":
        return prefix + "doppelseitig"
    if kind == "is_token":
        return prefix + "ein Spielstein"
    if kind == "is_color":
        return prefix + f"Farbe {condition.get('color', '')}"
    if kind == "is_subtype":
        return prefix + f"vom Typ {condition.get('subtype', '')}"
    if kind == "source_counters":
        return prefix + f"≥{condition.get('min', 1)} {condition.get('counter', 'Marken')}"
    if kind == "chosen_mode":
        return f"solange {condition.get('mode', '')} gewählt ist"
    if kind == "control_count":
        return f"solange ≥{condition.get('min', 1)} {_selector_label(condition.get('selector', ''))}"
    if kind == "opponent_count":
        return f"solange Gegner ≥{condition.get('min', 1)} {_selector_label(condition.get('selector', ''))}"
    if kind == "opponent_has_more":
        return f"solange ein Gegner mehr hat als du: {_selector_label(condition.get('selector', ''))}"
    if kind == "opponent_has_fewer":
        return f"solange ein Gegner weniger hat als du: {_selector_label(condition.get('selector', ''))}"
    if kind == "event_this_turn":
        window = "diesen Kampf" if condition.get("scope") == EVENT_SCOPE_COMBAT else "diesen Zug"
        return f"falls {window} {condition.get('trigger', {}).get('event', '')} eingetreten ist"
    if kind == "control_named":
        return f"solange du {condition.get('name', '')} kontrollierst"
    if kind == "drawn_cards_at_least":
        return f"solange ≥{condition.get('amount', 0)} Karten gezogen"
    if kind == "card_types_in_graveyard_at_least":
        return f"Delirium (≥{condition.get('amount', 0)} Kartentypen im Friedhof)"
    if kind == "subtype_in_graveyard":
        return f"solange ≥{condition.get('min', 1)} {'/'.join(_type_words(condition))}-Karte im Friedhof"
    if kind == "another_subtype_entered_this_turn":
        return f"falls diesen Zug ein weiterer {'/'.join(_type_words(condition))} ins Spiel kam"
    if kind == "permanent_left_battlefield_this_turn":
        return "Revolt (ein bleibende Karte hat diesen Zug unter deiner Kontrolle das Schlachtfeld verlassen)"
    if kind == "creature_left_battlefield_this_turn":
        return "falls diesen Zug eine Kreatur unter deiner Kontrolle das Schlachtfeld verlassen hat"
    if kind.startswith("life_"):
        return f"solange Leben {'≥' if kind.endswith('least') else '≤'}{condition.get('amount', 0)}"
    if kind.startswith("cards_in_hand_"):
        return f"solange Handkarten {'≥' if kind.endswith('least') else '≤'}{condition.get('amount', 0)}"
    return "bedingt"


def player_with_most(state: "GameState", selector: Any, source: Any = None) -> Any:
    """RULE 107.1: the one living player whose ``selector`` count is strictly larger than every other living player's
    ("the player who has the most cards in hand"), or ``None`` on a tie for the most. ``selector`` is read for each player
    as its own "you" (`continuous.count_selector`)."""
    from .continuous import count_selector  # function-scoped: continuous imports this module

    if not selector:
        return None
    players = list(state.living_players())
    counts = {p.id: count_selector(state, p.id, selector, source=source) for p in players}
    for player in players:
        if all(counts[player.id] > counts[other.id] for other in players if other.id != player.id):
            return player
    return None
