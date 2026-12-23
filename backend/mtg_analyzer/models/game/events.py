"""Game events — the currency of the effect system (RULE 603/614).

Reference: docs/concepts/07_GAME_LOOP_EFFECT_SYSTEM.md (PART 2/3 — events drive
triggered abilities and are what replacement effects rewrite).

An event is a *would-happen* description carried through the engine:
triggered abilities inspect events to decide whether they fire, and
replacement effects can rewrite an event (or cancel it) before it
actually resolves. Keeping events as plain typed data — a string ``type``
plus a ``data`` dict — is the parameter-based half of the hybrid design
in docs/07 PART 4: new event kinds need no new class.
"""

from __future__ import annotations

from typing import Any


#: `TAPPED` event ``reason`` stamped on the tap that declaring an attacker causes (RULE 508.1f), so a trigger can tell it
#: from every other tap ("if it isn't being declared as an attacker", Verity Circle).
TAP_REASON_ATTACK = "attack"


class EventType:
    """Well-known event type names fired by the engine."""

    # Phase/step structure (RULE 500).
    PHASE_BEGIN = "PHASE_BEGIN"
    PHASE_END = "PHASE_END"
    STEP_BEGIN = "STEP_BEGIN"
    STEP_END = "STEP_END"
    TURN_BEGIN = "TURN_BEGIN"
    TURN_END = "TURN_END"
    # RULE 603.8: internal opportunity to notice a state-trigger condition.
    STATE_CHECK = "STATE_CHECK"
    # RULE 732.1a: only actual day/night transitions, never the initial designation.
    DAY_NIGHT_CHANGED = "DAY_NIGHT_CHANGED"
    # RULE 726.3: a new player receives the monarch designation.
    BECAME_MONARCH = "BECAME_MONARCH"
    UNTAP = "UNTAP"
    #: A permanent transitions untapped → tapped (RULE 701.21b) — fired once
    #: per genuine transition (not a no-op re-tap), and *not* for a permanent
    #: that enters the battlefield already tapped (RULE 614.1's tapped-entry
    #: conditions set `tapped` directly rather than going through this — a
    #: permanent entering tapped was never "not tapped" in the same turn, so
    #: it doesn't trigger a "becomes tapped" ability; see the real-card
    #: ruling for e.g. Kambal-style triggers, and Dionus, Elvish Archdruid's
    #: "whenever this creature becomes tapped").
    TAPPED = "TAPPED"
    ATTACHED_TO_PERMANENT = "ATTACHED_TO_PERMANENT"  # RULE 701.3 / 603.2
    ATTACHED_TO_CREATURE = "ATTACHED_TO_CREATURE"  # RULE 701.3 / 603.2
    #: An Aura becomes attached to a spell on the stack (RULE 303.4 / 702.5a, MEC-180 "Enchant instant or sorcery spell on
    #: the stack"): ``instance_id`` is the Aura, ``target_id`` the spell's card. Distinct from the permanent events above,
    #: whose hosts are permanents ("an Aura becomes attached to a nonland permanent" never sees a spell).
    ATTACHED_TO_SPELL = "ATTACHED_TO_SPELL"
    #: The mirror image of `TAPPED`: a permanent transitions tapped →
    #: untapped (RULE 701.22), fired once per genuine transition by
    #: `RulesEngine.set_tapped` — every real untap route (the untap step's
    #: own per-permanent loop, an ability's own ``{Q}``/"Untap ~" cost or
    #: effect, `TapEffect`'s ``untap=True`` mode) funnels through that one
    #: choke point, same as `TAPPED` does for the other direction. Not
    #: fired for a permanent merely *entering* untapped (RULE 400.7 — a new
    #: object was never "tapped" to begin with) or for a zone-change reset
    #: (`GameObject.reset_as_new_object`/a fresh battlefield arrival simply
    #: setting `tapped = False` directly, outside `set_tapped`). Carries
    #: ``instance_id``/``controller_id`` exactly like `TAPPED`, closing the
    #: one deliberate gap `parser/oracle/segmenter.py`'s `_TRIGGER_VERBS`
    #: used to document under "becomes untapped" (MEC-43 round 4E,
    #: Mesmeric Orb — RULE 603.2's "whenever a permanent becomes untapped").
    UNTAPPED = "UNTAPPED"
    #: A permanent was tapped *to produce mana* (RULE 605.1) — fired by
    #: `GameEngine.tap_for_mana` after the mana lands in the pool, in addition
    #: to (and distinct from) the plain `TAPPED` transition. Carries
    #: ``instance_id`` + ``object_types`` (so a "taps a land"/"taps a nonland
    #: permanent" filter works via the ordinary `"group"` subject machinery),
    #: ``controller_id`` = the player who tapped it (RULE 605.1's "you"/"a
    #: player"), and ``produced`` (the ``{colour: n}`` mana it made, for a
    #: future "add one mana of any type that permanent produced" — Kinnan).
    #: Only genuine mana-ability taps fire this, never a plain tap-cost or an
    #: attack, which is what a "tapped for mana" trigger (Price of Glory, Wild
    #: Growth, Mana Web) needs to tell the two apart.
    TAPPED_FOR_MANA = "TAPPED_FOR_MANA"
    #: A player activated an ability of a permanent (RULE 602.2) — fired by
    #: `GameEngine.activate_ability` right after the ability item is put on
    #: the stack. Mana abilities (RULE 605.1a) never reach this: they never
    #: use the stack at all, resolving instead through `tap_for_mana`/
    #: `activate_hand_mana_ability`, which don't fire this event — so every
    #: firing of this one is inherently "isn't a mana ability" with no extra
    #: filter needed (Harsh Mentor/Immolation Shaman-shaped punisher cards).
    #: Carries ``instance_id``/``object_types`` (the permanent whose ability
    #: was activated) and ``controller_id`` = the activating player, the same
    #: RULE 603.1 ``"group"`` subject convention `TAPPED_FOR_MANA` uses.
    ACTIVATED_ABILITY = "ACTIVATED_ABILITY"
    BECOMES_PLOTTED = "BECOMES_PLOTTED"
    ENLISTS = "ENLISTS"
    REGENERATED = "REGENERATED"
    # RULE 603.2: occurrence at triggering time, before modes/targets/stack placement.
    ABILITY_TRIGGERED = "ABILITY_TRIGGERED"
    # Mana abilities resolve without a stack item (RULE 605.3b).
    # Separate from ACTIVATED_ABILITY, whose triggers exclude mana abilities.
    MANA_ABILITY_ACTIVATED = "MANA_ABILITY_ACTIVATED"

    # RULE 610.3: notification after actual removal, distinct from look-back LTB triggers.
    BATTLEFIELD_DEPARTED = "BATTLEFIELD_DEPARTED"
    #: RULE 702.26a (PAR-207): a permanent phased in -- fired once per object by the untap step's phasing action
    #: (directly and indirectly, RULE 702.26g), after it is back. Carries ``instance_id`` / ``controller_id``.
    PHASED_IN = "PHASED_IN"
    #: The mirror of `PHASED_IN`: fired just *before* the permanent leaves play's sight, so a "whenever ~ phases out"
    #: ability still finds its source (RULE 702.26a, 603.10 look-back). Same payload.
    PHASED_OUT = "PHASED_OUT"
    # RULE 603.2: per-card sibling of CARDS_LEFT_GRAVEYARD (one-or-more).
    CARD_LEFT_GRAVEYARD = "CARD_LEFT_GRAVEYARD"

    # Object/zone movement.
    DRAW = "DRAW"
    #: RULE 701.34: a player proliferated (even if no counters were chosen).
    PROLIFERATED = "PROLIFERATED"
    #: A player would draw ``count`` cards as one instruction (RULE 120.3 —
    #: by default each card in a multi-card draw is its own independent
    #: instance of "drawing a card," so an ordinary replacement (a doubler,
    #: the empty-library win-instead shield) reads the per-card `DRAW`
    #: event below, one call per card, exactly as it always has). Fired
    #: once per `RulesEngine.draw()` call, *before* it's split into that
    #: many per-card `DRAW` events, for the rare replacement that cares
    #: about the whole attempted instruction rather than one card in it
    #: (Alms Collector's "if an opponent would draw **two or more**
    #: cards" — MEC-32). Carries ``player_id`` and ``count`` (the
    #: requested total); kept as its own event type so it can never
    #: double-apply an ordinary per-card `DRAW` replacement by also
    #: matching here.
    DRAW_INSTRUCTION = "DRAW_INSTRUCTION"
    DISCARD = "DISCARD"
    #: A single card was discarded (RULE 701.8) — fired once per card by
    #: every discard site (`RulesEngine.discard`/`discard_specific`/RULE
    #: 614.12's "discard a land instead"), in addition to (and after) the
    #: plain aggregate `DISCARD` above, which only ever carries a batch
    #: ``count`` — the same "aggregate event, plus a per-card sibling"
    #: convention `MILL`/`MILL_CARD` already established. Carries
    #: ``player_id`` and ``instance_id``, so "whenever you discard a card,
    #: exile **that card** from your graveyard" (MEC-38, Necropotence) has
    #: a real object to point at (`effects.ExileEffect`'s own
    #: ``target_kind="trigger_subject"``).
    DISCARD_CARD = "DISCARD_CARD"
    #: A card (``instance_id``, its owner's ``player_id``) would be discarded
    #: — put from hand into the graveyard (RULE 701.8a) — fired pre-emptively
    #: by `RulesEngine.discard`/`discard_specific`/`discard_random` (MEC-102)
    #: so a "put it onto the battlefield instead of putting it into your
    #: graveyard" replacement (RULE 614.1, Loxodon Smiter/Obstinate Baloth/
    #: Nullhide Ferox/Dodecapod) can redirect it before the zone move
    #: happens, mirroring `WOULD_DIE` below. Also carries ``cause_
    #: controller_id`` (MEC-101's discard-provenance field) so the
    #: replacement's own "an opponent controls" gate reads it the same way
    #: the *triggered*-ability family's `requires_opponent_caused_discard`
    #: condition does. The card is still discarded either way (RULE 614.1
    #: changes *how* an event happens, not whether it happened) — `DISCARD_
    #: CARD`/`DISCARD` still fire normally afterward regardless of which
    #: zone the card actually landed in.
    WOULD_DISCARD = "WOULD_DISCARD"
    ENTERS_BATTLEFIELD = "ENTERS_BATTLEFIELD"
    #: RULE 508.4 / 614.1: a standing "would enter ... instead it enters tapped and attacking" replacement
    #: (Kira Nerys, Firebrand) rewrote an entry in `GameState.add_to_battlefield`; the engine reacts by
    #: putting ``instance_id`` into combat (`RulesEngine.put_onto_battlefield_attacking`), which needs the
    #: engine's defender choice. Never a trigger event.
    ATTACKING_ENTRY_REPLACED = "ATTACKING_ENTRY_REPLACED"
    #: RULE 508.3a: entry attacking is distinct from declaring an attack.
    ENTERS_ATTACKING = "ENTERS_ATTACKING"
    LEAVES_BATTLEFIELD = "LEAVES_BATTLEFIELD"
    DIES = "DIES"
    #: A creature (``instance_id``, controlled by ``controller_id``) fought another creature (RULE
    #: 701.14) — fired once per fighter after the damage, so "a creature that fought this turn" is
    #: asked over the turn's event log (`static_conditions` ``event_this_turn``).
    FIGHTS = "FIGHTS"
    #: A creature (``target_id``, controlled by ``controller_id``) would die —
    #: be put into a graveyard from the battlefield (RULE 700.4) — fired
    #: pre-emptively by `RulesEngine._move_to_graveyard` (creatures leaving
    #: the battlefield only) so a "if ~ would die, exile it instead"
    #: replacement (RULE 616.1, Gloomshrieker/Corpseweaver Prodigy,
    #: `game/effects/core.py`'s `_die_to_exile_replacement`) can redirect it to
    #: exile before any DIES trigger fires. Distinct from DIES above, which
    #: fires *after* the death has happened (a trigger source), and from
    #: DESTROY (only the "destroy" path, not every graveyard-from-battlefield
    #: move this one covers).
    WOULD_DIE = "WOULD_DIE"
    #: A permanent (``target_id``) would be destroyed (RULE 701.6) — fired
    #: pre-emptively by `RulesEngine.destroy` so a replacement effect can
    #: intercept it, chiefly a regeneration shield (RULE 701.16,
    #: `RulesEngine.regenerate`). Not fired by the *other* ways a permanent
    #: reaches the graveyard (0 toughness, sacrifice, discard, …) — RULE
    #: 701.16c/704.5f: those aren't "destruction" and regeneration can't
    #: replace them.
    DESTROY = "DESTROY"
    #: A player would mill cards (RULE 701.13/614) — fired pre-emptively by `RulesEngine.mill` (positive counts only) so
    #: a "they mill that many cards plus N instead" replacement (The Water Crystal) can rewrite ``count`` before any card
    #: moves. Carries ``player_id`` (the milling player) and ``count``; `MILL` below reports the mill that happened.
    WOULD_MILL = "WOULD_MILL"
    MILL = "MILL"
    #: One milling instruction put one or more cards from a player's library
    #: into that player's graveyard (RULE 701.13).  ``cards`` preserves each
    #: moved card's last-known identity and type words, so “one or more
    #: creature/land cards are put into your graveyard from your library”
    #: triggers fire once for the instruction rather than once per card.
    #: Kept distinct from ``MILL`` (which only reports requested ``count``)
    #: and ``MILL_CARD`` (the existing per-nonland-card sibling).
    CARDS_MILLED = "CARDS_MILLED"
    #: RULE 702.62a: the last time counter came off a suspended card in exile
    #: ("When the last time counter is removed from this card while it's
    #: exiled, …" — Riftmarked Knight, Veiling Oddity).  ``instance_id`` names
    #: the exiled card; no permanent exists to see it, so the trigger is
    #: collected off that id (`_collect_last_time_counter_triggers`).
    LAST_TIME_COUNTER_REMOVED = "LAST_TIME_COUNTER_REMOVED"
    #: One actual counter removed; kind, zone and zone_incarnation are snapshots.
    COUNTER_REMOVED = "COUNTER_REMOVED"
    #: PAR-231, RULE 122.6 / 603.2c: one removal of counters is one event however many came off -- the aggregate
    #: beside the per-counter `COUNTER_REMOVED`. ``amount`` is the number actually removed, ``kind`` their kind,
    #: ``instance_id`` the permanent (or card) they came off ("N or more time counters are removed from ~").
    COUNTERS_REMOVED = "COUNTERS_REMOVED"
    #: A single card was put into a graveyard by milling, including lands.
    #: This is deliberately separate from the older nonland-only
    #: ``MILL_CARD`` compatibility event and from aggregate ``CARDS_MILLED``.
    MILLED_CARD = "MILLED_CARD"
    #: A single *nonland* card was milled (RULE 701.13) — fired once per
    #: qualifying card by `RulesEngine.mill`, in addition to (and after) the
    #: plain aggregate `MILL` above, which only ever carries a batch
    #: ``count``. The "whenever a player/an opponent mills a nonland card"
    #: trigger family (RULE 729's Glowing One/Infesting Radroach, and The
    #: Wise Mothman's "whenever one or more nonland cards are milled" —
    #: simplified to this same per-card firing, since "put a +1/+1 counter
    #: on each of up to X target creatures" and "for each of N chances,
    #: optionally put a counter on up to one target creature" reach the same
    #: board states; see `game/card_catalogue`) needs to tell a
    #: nonland card apart from a land one, which the aggregate event can't
    #: do without a live board lookup. Land mills don't fire this at all —
    #: no real card needs a "mills a land card" trigger yet, so there's
    #: nothing to filter for a hypothetical one; add an ``object_types``
    #: payload and widen this docstring if one ever does. Carries
    #: ``player_id`` (whose library it came from) and ``instance_id``.
    MILL_CARD = "MILL_CARD"
    #: A permanent was sacrificed (RULE 701.17) — fired *in addition to*
    #: DIES/LEAVES_BATTLEFIELD by `RulesEngine._move_to_graveyard` when the
    #: move's ``cause`` is a sacrifice (every `put_into_graveyard` caller: a
    #: cost-payment sacrifice, `sacrifice`/`SacrificeSelfEffect`). Carries the
    #: same ``object``/``owner_id``/``controller_id``/``instance_id``/
    #: ``object_types`` payload as DIES, so "whenever a player sacrifices a
    #: permanent" (Mayhem Devil) can be told apart from a plain death — a
    #: sacrificed creature fires both DIES and SACRIFICE, a sacrificed
    #: noncreature only SACRIFICE.
    SACRIFICE = "SACRIFICE"
    #: A Saga (RULE 715) reached a new lore-counter count — carries
    #: ``instance_id`` (which Saga) and ``chapter`` (the new count), so a
    #: chapter ability's triggered condition can scope to both itself and
    #: the specific chapter number(s) it covers.
    #: One or more counters would be put on a permanent (RULE 122) — fired
    #: pre-emptively by `RulesEngine.add_counters` (only for counters being
    #: *placed*, never removed) so a "put twice that many instead" replacement
    #: (e.g. Doubling Season, RULE 616.1) can rewrite the ``amount`` before
    #: any counter actually lands.
    COUNTER = "COUNTER"
    # RULE 603.2c: one simultaneous placement, grouped by recipient and placer.
    COUNTERS_PLACED = "COUNTERS_PLACED"
    #: One or more tokens would be created under a player's control (RULE
    #: 111.5) — fired pre-emptively by `RulesEngine.create_token` (battlefield
    #: entries only) so a "create twice that many instead" replacement (e.g.
    #: Doubling Season, Parallel Lives) can rewrite the ``amount`` before any
    #: token exists.
    CREATE_TOKENS = "CREATE_TOKENS"
    SAGA_CHAPTER = "SAGA_CHAPTER"
    SAGA_FINAL_CHAPTER_TRIGGERED = "SAGA_FINAL_CHAPTER_TRIGGERED"
    SAGA_FINAL_CHAPTER_RESOLVED = "SAGA_FINAL_CHAPTER_RESOLVED"
    #: A battle lost its last defense counter (RULE 310.11b) — carries
    #: ``instance_id`` and ``controller_id``. This is what a Siege's own
    #: intrinsic "when the last defense counter is removed from this
    #: permanent" ability watches, and what "whenever a battle you protect
    #: is defeated"-style cards would hang off. Noticed by the SBA pass
    #: (`RulesEngine.check_state_based_actions`) rather than at any one
    #: counter-removal site, so damage and a bare "remove a defense counter"
    #: effect reach it alike.
    BATTLE_DEFEATED = "BATTLE_DEFEATED"
    #: A Class (RULE 717) reached a new class level — carries ``instance_id``
    #: and ``chapter`` (the new level), the same convention as SAGA_CHAPTER,
    #: so a rare "when this Class becomes level N" trigger can scope by both.
    CLASS_LEVEL = "CLASS_LEVEL"
    #: RULE 709.5h: a Room permanent was given an unlocked designation (entering as the cast half,
    #: through the unlock special action of RULE 709.5e, or an effect). Carries ``instance_id`` of
    #: the Room, ``controller_id``/``player_id`` (who unlocked it), ``door`` (``"left"``/``"right"``)
    #: and ``door_name``. "When you unlock this door" is this event filtered to the ability's own
    #: door (`game/rooms.py`).
    DOOR_UNLOCKED = "DOOR_UNLOCKED"
    #: RULE 709.5i: a Room permanent gained its second unlocked designation ("whenever you fully
    #: unlock a Room", the Eerie cards) — carries the same payload as DOOR_UNLOCKED minus the door.
    ROOM_FULLY_UNLOCKED = "ROOM_FULLY_UNLOCKED"
    #: RULE 701.42a: two cards of a meld pair were melded — exiled and
    #: returned to the battlefield as a *single* new permanent, back faces
    #: combined. Carries ``instance_id``/``controller_id``/``object_types``
    #: of the melded permanent and ``object`` (its name), so "when ~ melds"
    #: could bind the same way as `MUTATES` (no cached card triggers on it
    #: yet). Fired by `RulesEngine.meld` after the permanent enters. RULE
    #: 712.19's separation when it later leaves is handled by
    #: `RulesEngine._split_melded_after_move`, not an event.
    MELDED = "MELDED"
    #: RULE 702.140b: a mutating creature merged onto a host — carries
    #: ``instance_id`` (the surviving merged permanent, which per RULE
    #: 702.140c is the *same* permanent, never a new object) and
    #: ``controller_id``. "Whenever this creature mutates" (Lore Drakkis)
    #: triggers off it; deliberately distinct from ENTERS_BATTLEFIELD, which
    #: mutate specifically does *not* fire.
    MUTATES = "MUTATES"
    #: RULE 702.110b: a creature with exploit "exploits a creature" when its controller sacrifices a creature as
    #: the exploit ability resolves (the exploiter itself included). ``instance_id`` is the *exploiting* creature,
    #: ``controller_id`` its controller, ``related_ids`` the sacrificed creature (now in the graveyard) — "when ~
    #: exploits a creature" reads the first, "a non-Human creature" the second. Fired by `RulesEngine`'s
    #: ``exploit`` choose-action.
    EXPLOITS = "EXPLOITS"
    #: RULE 701.38 (MEC-194): "whenever players finish voting" -- fired once a vote (named options or objects) has
    #: resolved its outcome. ``ballots`` is every ``[voter_id, choice]`` cast (a player with extra votes appears once per
    #: vote; ``choice`` is the option index, or the voted-for object's instance id), ``source_id`` the voting
    #: spell/ability's source. Read by `voting.vote_group_members` through `for_each` ``over.vote_group``.
    PLAYERS_FINISHED_VOTING = "PLAYERS_FINISHED_VOTING"
    #: A player scried (RULE 701.18): looked at the top N of their library and
    #: reordered / bottomed them.
    SCRY = "SCRY"
    #: A player surveiled (RULE 701.31): looked at the top N of their library
    #: and put any number of them into their graveyard, the rest staying on
    #: top in any order (no bottoming option, unlike SCRY).
    SURVEIL = "SURVEIL"
    #: A player fatesealed (RULE 701.29a): looked at the top N of an
    #: *opponent's* library and put any number on the bottom, the rest back
    #: on top in any order — scry aimed at someone else's deck. Carries
    #: ``player_id`` (the fatesealer, the SCRY/SURVEIL player-subject
    #: convention), ``count`` (how many were actually looked at) and
    #: ``opponent_id`` (whose library it was). Fired by `RulesEngine.
    #: fateseal` before the interactive decision, like SCRY/SURVEIL. No
    #: cached card triggers on "whenever you fateseal" yet; the row keeps
    #: the keyword-action family's fire-an-event convention ready for one.
    FATESEALED = "FATESEALED"
    #: A permanent explored (RULE 701.44b) — fired after the whole process
    #: (reveal top card; land → hand, else +1/+1 counter + may bin the
    #: revealed card), even if some or all of it was impossible. Carries
    #: ``instance_id`` (the exploring permanent), ``controller_id``, and
    #: ``found_land`` (bool). For "whenever ~/a creature you control
    #: explores, <effect>" (Wildgrowth Walker/Path of Discovery-shaped).
    EXPLORED = "EXPLORED"
    #: A player collected evidence (RULE 701.59a — exiled cards with total
    #: mana value N or greater from their graveyard, as a cost) — fired once
    #: by `RulesEngine.collect_evidence` after the exile, carrying
    #: ``player_id``/``controller_id`` (that player, the SCRY/SURVEIL
    #: player-subject convention) and ``amount`` (N). Powers "whenever you
    #: collect evidence, …" (Evidence Examiner/Surveillance Monitor). Fired
    #: even when N was 0 / the exile was trivial, since 701.59b's "has
    #: collected evidence" is process-complete, not outcome-gated.
    COLLECTED_EVIDENCE = "COLLECTED_EVIDENCE"
    #: A player foraged (RULE 701.61a — exiled three cards from their
    #: graveyard, or sacrificed a Food) — fired once by `RulesEngine.forage`,
    #: carrying ``player_id``/``controller_id``. Powers "whenever you forage,
    #: …" (Corpseberry Cultivator/Euru, Acorn Scrounger). Fired even if
    #: neither option was possible (701.61b process-complete).
    FORAGED = "FORAGED"
    #: A player beheld a quality (RULE 701.4a — revealed a permanent they
    #: control with that quality, or a card with that quality from their
    #: hand, most often as an additional cost to cast a spell) — fired once
    #: by `RulesEngine.behold`, carrying ``player_id``/``controller_id``
    #: (that player, the SCRY/SURVEIL player-subject convention),
    #: ``quality`` (the type word) and ``instance_id`` (what was revealed).
    #: Only fired when a behold actually happened (a matching object
    #: existed); nothing in scope triggers on it yet, but the row keeps the
    #: keyword-action family's "fire an event so a future trigger can see
    #: it" convention.
    BEHELD = "BEHELD"
    #: A player performed a bending keyword action (RULE 701.6x — Avatar:
    #: The Last Airbender): waterbend / earthbend / firebend / airbend —
    #: fired once by `RulesEngine.record_bend` after that action's own
    #: procedure is complete (the 701.59b/701.61b process-complete
    #: convention the rest of this family follows), carrying ``player_id``/
    #: ``controller_id`` (that player, the SCRY/SURVEIL player-subject
    #: convention), ``kind`` (``"waterbend"``/``"earthbend"``/``"firebend"``/
    #: ``"airbend"``) and ``amount`` (the N of "earthbend N" etc., 0 where
    #: the action carries no number). Powers "whenever you waterbend,
    #: earthbend, firebend, or airbend, …" (Avatar Aang).
    BENT = "BENT"
    #: A player chose one or more modes for a spell or ability (RULE 700.17: "faces a dilemma"). One event per spell
    #: or ability, however many modes it chose (a copy copies the modes rather than choosing them, so it fires none).
    #: Carries ``player_id``/``controller_id`` (the chooser), ``instance_id`` (the spell/ability's source object),
    #: ``kind`` (``"spell"``/``"triggered"``/``"activated"``) and ``mode_count``. `GameState.dilemmas_faced_this_turn`
    #: counts these off the turn's event log. Powers "whenever you face a dilemma, ..." (Elim Garak).
    FACED_DILEMMA = "FACED_DILEMMA"
    #: A card was moved to exile (RULE 406) — e.g. cascade/discover reveal.
    EXILE = "EXILE"
    #: One or more cards left graveyards in one zone-change event (RULE
    #: 603.3f). ``cards`` is a last-known-information snapshot containing
    #: each card's instance id, mana value, owner and graveyard owner; the
    #: aggregate shape makes Quintorius-style "one or more" triggers fire
    #: once for a mass move, not once per card.
    CARDS_LEFT_GRAVEYARD = "CARDS_LEFT_GRAVEYARD"
    #: A card (or token) arrived in a graveyard from any zone — RULE 603.6c's "is put
    #: into a graveyard from anywhere", never a leaves-the-battlefield event. Detected by
    #: `GameState` when a simultaneity scope closes (the engine has no single graveyard
    #: choke point), one per arrival: ``instance_id``, ``owner_id`` / ``controller_id``
    #: (both the graveyard's owner, the group-subject key), ``from_zone`` (where it was
    #: at the previous check), ``object_types`` / ``subtypes`` / ``colors`` /
    #: ``is_token``. Batched like the other per-object events (PAR-119).
    PUT_INTO_GRAVEYARD = "PUT_INTO_GRAVEYARD"
    #: ENG-54, RULE 603.6c: a card (or token) arrived in a hand from a zone other than the library (drawing
    #: and searching are not a "return"). Detected like `PUT_INTO_GRAVEYARD`; ``owner_id`` / ``controller_id``
    #: are the hand's owner, ``controller_before`` the controller the object had, ``from_zone``,
    #: ``from_battlefield`` (a permanent bounced, Tameshi) and ``object_types`` / ``subtypes`` / ``colors`` /
    #: ``is_token``. Batched (RULE 603.2c).
    RETURNED_TO_HAND = "RETURNED_TO_HAND"
    #: ENG-54, RULE 603.6c: a card arrived in a library from another zone ("put into a library from
    #: anywhere": a tuck on top, on the bottom or shuffled in; not a mill, a reorder, a scry or a draw). Same
    #: payload as `RETURNED_TO_HAND`; ``object`` is present only when the origin zone was public (RULE 400.2).
    PUT_INTO_LIBRARY = "PUT_INTO_LIBRARY"
    #: RULE 603.2c: one event with many occurrences. Fired by `GameState` once per
    #: simultaneity scope (`GameState.simultaneous`) and per batched per-object type
    #: (`GameState.BATCHED_EVENT_TYPES`), with ``batch_of`` (that type's name) and
    #: ``members`` (the original per-object events, in order). What a "whenever one
    #: or more / N or more `<objects>` enter / die / …" trigger listens to (PAR-119),
    #: so a board wipe fires it once instead of once per creature.
    EVENT_BATCH = "EVENT_BATCH"
    #: The Ring tempted a player (RULE 701.51a, Tales of Middle-earth) —
    #: fired by `RulesEngine.the_ring_tempts_you` after the emblem levels up
    #: and the Ring-bearer choice resolves, for "whenever the Ring tempts
    #: you, <effect>" triggers (Aragorn, Company Leader/Galadriel of
    #: Lothlórien/Sméagol, Helpful Guide-shaped). Carries ``player_id`` (the
    #: tempted player), same convention as SCRY/SURVEIL.
    RING_TEMPTED = "RING_TEMPTED"
    #: A player searched their library (RULE 701.19) / shuffled it (RULE 701.20).
    LIBRARY_SEARCHED = "LIBRARY_SEARCHED"
    SHUFFLE = "SHUFFLE"
    #: A player took an optional offer ("each opponent may <X>. For each opponent who does, ..."): fired by
    #: `AcceptOfferEffect` as the first step of the accepted body, carries ``player_id`` (the one who said yes).
    #: What a `for_each` ``action_result`` counts for "for each opponent who does" (RULE 608.2c, 101.4).
    OFFER_ACCEPTED = "OFFER_ACCEPTED"

    # Spells/abilities. SPELL_CAST carries ``free=True`` when the spell was
    # cast without paying its mana cost (RULE 118.9 — cascade/discover/etc.),
    # so a "cast" trigger can distinguish a normal cast from a free one; a
    # spell put onto the battlefield instead (never cast) fires only
    # ENTERS_BATTLEFIELD, never SPELL_CAST.
    #
    # It also carries ``mana_spent`` — how much mana was actually paid for it
    # (RULE 202.1/601.2h), which is *not* the same as ``free``: a spell cast
    # for an alternative cost of {0} (Ornithopter, a Pact, a free-cast
    # permission) had mana "spent" of 0 while still being a paid cast, and a
    # spell whose cost was reduced to {0} likewise. "If no mana was spent to
    # cast it" (Lavinia, Azorius Renegade / Boromir, Warden of the Tower)
    # reads exactly this key via a trigger ``filter``; also stamped onto the
    # object itself as `GameObject.mana_spent_to_cast`, since a resolving
    # effect can need it after the spell has left the stack.
    SPELL_CAST = "SPELL_CAST"
    CAST_COST_PAID = "CAST_COST_PAID"
    # Public outcome of a non-free optional payment during resolution.
    OPTIONAL_COST_DECIDED = "OPTIONAL_COST_DECIDED"
    #: RULE 700.14 (MEC-107): a player *expended N* — paying a spell's cost took
    #: the mana they had spent on spells this turn from below N to at least N.
    #: One event per N crossed (``amount``), fired right after that spell's
    #: `SPELL_CAST`, so "Whenever you expend 4" reads ``filter: {"amount": 4}``.
    #: Carries ``player_id``, ``amount``, and the ``spell``/``instance_id`` whose
    #: payment crossed the threshold.
    EXPEND = "EXPEND"
    #: RULE 702.174c (MEC-106): a player *gave a gift* — a promised gift's effect
    #: happened (an instant/sorcery resolving, or a permanent's gift ETB trigger
    #: resolving). ``controller_id`` is the giver, ``recipient_id`` the chosen
    #: opponent, ``quality`` the gift ("card", "food", …); what Jolly Gerbils'
    #: "Whenever you give a gift" watches.
    GIFT_GIVEN = "GIFT_GIVEN"
    #: RULE 707.10: a spell copy was put on the stack, without being cast.
    #: The copier is player_id; instance_id/stack_id name the new copy.
    SPELL_COPIED = "SPELL_COPIED"
    COIN_FLIP = "COIN_FLIP"
    SPELL_RESOLVED = "SPELL_RESOLVED"
    #: RULE 701.5a: a spell was countered. ``player_id`` is the controller of the spell or ability that
    #: countered it (what Baral, Chief of Compliance's "whenever a spell or ability *you control* counters a
    #: spell" watches); ``None`` when no counterer is known (a rules-driven counter such as a "can't pay" tax
    #: with no source), repeated as ``controller_id`` (the key a ``subject: you`` trigger compares).
    #: ``spell_controller_id`` is the countered spell's controller, ``spell`` its name.
    SPELL_COUNTERED = "SPELL_COUNTERED"
    #: Prospective counter instruction for RULE 614 replacements such as Guile.
    WOULD_COUNTER_SPELL = "WOULD_COUNTER_SPELL"
    LAND_PLAYED = "LAND_PLAYED"
    #: RULE 702.122e: a Vehicle "becomes crewed" when its Crew ability resolves (Mobilizer Mech). ``instance_id`` is the Vehicle,
    #: ``controller_id`` its controller; fired by `CrewedEventEffect`, the last effect of every Crew ability.
    CREWED = "CREWED"
    #: RULE 702.149a: a creature "trains" -- its Training trigger resolved and put the +1/+1 counter on it (Savior of
    #: Ollenbock's "whenever ~ trains"). ``instance_id`` is the training creature; fired by `TrainedEventEffect`.
    TRAINS = "TRAINS"
    #: RULE 702.100b: a creature "evolves" -- its Evolve trigger resolved and put the +1/+1 counter on it (Renegade Krasis's
    #: "whenever ~ evolves"). ``instance_id`` is the evolving creature; fired by `EvolvedEventEffect`.
    EVOLVES = "EVOLVES"
    #: RULE 701.50f: a permanent "connives" once the draw / discard / counter process is complete, even if some of it was
    #: impossible; conniving 0 fires nothing (RULE 701.50e). ``instance_id`` is the conniving permanent; fired by
    #: `ConnivedEventEffect` (Iron Monger's "whenever a creature you control connives").
    CONNIVES = "CONNIVES"
    #: RULE 702.171b: a permanent "becomes saddled" when its Saddle ability resolves (`BecomeSaddledEffect`);
    #: ``instance_id`` is the Mount, ``controller_id`` its controller.
    BECAME_SADDLED = "BECAME_SADDLED"
    #: RULE 702.28c: a card was cycled (its Cycling cost paid, discarding
    #: it — `ActivationCost.is_cycling` distinguishes this from Channel's
    #: own, unrelated ``discard_self`` cost). What a "When you cycle this
    #: card, `<effect>`." triggered ability watches for; carries
    #: ``instance_id``/``controller_id`` like every other self-scoped
    #: object event.
    CYCLED = "CYCLED"

    # Combat / damage / life.
    DAMAGE = "DAMAGE"
    #: A player would gain life (RULE 119.3) — fired pre-emptively by
    #: `RulesEngine.gain_life` (positive amounts only) so a "you gain that
    #: much life plus N / twice that much instead" replacement (RULE 616.1,
    #: e.g. Angel of Vitality/Boon Reflection) can rewrite the ``amount``
    #: before any life is actually gained. Carries ``player_id`` (the
    #: gaining player) and ``amount``. Distinct from LIFE_GAINED below,
    #: which fires *after* the gain has happened (a trigger source, not a
    #: replaceable pre-event).
    LIFE_GAIN = "LIFE_GAIN"
    #: Pre-event of a life loss (RULE 119.3, 614.1): carries ``player_id`` and ``amount`` so a "would lose life, they
    #: lose twice that much instead" replacement (RULE 616.1) can rewrite it before the life is lost. Distinct from
    #: LIFE_LOST below, which fires after the loss has happened.
    LIFE_LOSS = "LIFE_LOSS"
    LIFE_GAINED = "LIFE_GAINED"
    #: A player becomes the monarch (RULE 726.2) — fired by `become_monarch` only when the crown changes hands;
    #: carries ``player_id`` (the new monarch), the same per-player convention as LIFE_GAINED.
    BECAME_MONARCH = "BECAME_MONARCH"
    LIFE_LOST = "LIFE_LOST"
    ATTACKS = "ATTACKS"
    BLOCKS = "BLOCKS"
    #: An attacker goes from unblocked to blocked (RULE 509.5) — fired once
    #: per attacker (never once per blocker), the moment its ``blocked_by``
    #: transitions from empty to non-empty within one `declare_blockers`
    #: call, carrying ``blocker_count`` (the final count) for keywords whose
    #: trigger amount scales with it (rampage). Distinct from `BLOCKS`, which
    #: fires per *blocker* and scopes to the blocker's own controller/type —
    #: afflict/bushido/rampage (RULE 702.130/702.45/702.23) all trigger off
    #: the *attacker* becoming blocked, which `BLOCKS` alone can't express.
    BECOMES_BLOCKED = "BECOMES_BLOCKED"
    BECOMES_BLOCKED_BY = "BECOMES_BLOCKED_BY"  # One event per newly assigned blocker.
    #: MEC-19/RULE 115/601.2c: an object or player was named as a target when
    #: a spell or ability's targets were finalized — fired once per target by
    #: `RulesEngine.check_ward` (renamed from a ward-only check to the general
    #: RULE 601.2c/602.2b/603.3d "targets finalized" choke point every
    #: spell/activated-ability/triggered-ability call site already reaches
    #: unconditionally; ward itself is unchanged, still its own direct
    #: cast-time check, not rewired onto this event). Powers RULE 603.1's
    #: "whenever ~ becomes the target of a spell/ability [an opponent/you
    #: control(s)], …" family (Goldspan Dragon/Tectonic Giant/the ~150-card
    #: un-keyworded-Ward-shaped "counter it unless that player pays" cycle —
    #: a card that instead prints the real **Ward** keyword is already
    #: MODELED through the keyword catalogue and never reaches this event's
    #: trigger grammar at all, since it has no "whenever…becomes the
    #: target…" sentence of its own to parse).
    #:
    #: For a `GameObject` target: ``instance_id`` (the RULE 603.1 default
    #: subject key — no `_SUBJECT_EVENT_KEYS` override needed) and
    #: ``target_controller_id`` (its controller, for a "group"
    #: subject's "…you control" scoping via `_GROUP_CONTROLLER_EVENT_KEYS`).
    #: ``is_player`` distinguishes a player target (``target_controller_id``
    #: is then ``None`` — a player has no controller); player-subject
    #: "whenever you become the target of…" triggers read ``target_player_id`` (the
    #: targeted player, ``None`` for an object target; PAR-236), and "you or a permanent
    #: you control" is two heads, one per kind of target (RULE 115.1).
    #:
    #: ``controller_id`` is the *targeting* spell/ability's controller (the
    #: caster), not the target's — what `effect_binder`'s new
    #: ``caster_relation`` predicate compares against the trigger's own
    #: source to tell "an opponent controls" from "you control". ``item_kind``
    #: is `StackItem.kind` (``"spell"``/``"ability"``), consumed through the
    #: ordinary ``"filter"`` exact-match mechanism to scope "of a spell" vs.
    #: "of a spell or ability" vs. "of an ability". ``stack_id`` is
    #: `StackItem.stack_id` — the only way a later-resolving effect
    #: (`CounterUnlessPayEffect`) can find back the exact spell/ability that
    #: did the targeting, since nothing else on this event survives a
    #: `GameState` deep copy the way a raw object reference would need to.
    #: ``item_instance_id`` is the targeting *spell's* object (``None`` for an
    #: ability), what "becomes the target of an Aura spell" filters on (PAR-236).
    BECOMES_TARGET = "BECOMES_TARGET"
    TARGETS_ANNOUNCED = "TARGETS_ANNOUNCED"  # RULE 603.2c: one event for the full target group
    #: RULE 901.10: a player planeswalked **to** a plane — the plane that
    #: just turned face up is named by ``instance_id``/``plane``, and the
    #: planeswalking player by ``player_id``/``controller_id``. This is what
    #: a plane's own "When you planeswalk to ~, …" ability triggers off.
    PLANESWALKED_TO = "PLANESWALKED_TO"
    #: RULE 901.10: the mirror — a player planeswalked **away from** the
    #: plane named here, which is now face down at the bottom of the deck.
    PLANESWALKED_AWAY = "PLANESWALKED_AWAY"
    #: RULE 901.13: the chaos symbol came up on the planar die, so the
    #: face-up plane's "Whenever chaos ensues, …" ability triggers. Carries
    #: the rolling player as ``player_id``/``controller_id`` — the ability is
    #: controlled by whoever rolled (901.13a).
    CHAOS_ENSUED = "CHAOS_ENSUED"
    #: RULE 901.6: a player rolled the planar die (any face). ``player_id`` is the roller and
    #: ``face`` is ``"chaos"``/``"planeswalk"``/``"blank"``; the die's {X} cost reads how many
    #: of these that player caused this turn (`turn_history.planar_die_rolls`).
    PLANAR_DIE_ROLLED = "PLANAR_DIE_ROLLED"
    #: RULE 700.13: a player committed a crime — cast a spell, activated an ability or put a
    #: triggered ability on the stack that targets an opponent, a permanent an opponent
    #: controls, or a spell, ability or card of an opponent's. ``player_id`` is who did.
    CRIME_COMMITTED = "CRIME_COMMITTED"
    #: RULE 904.7: the archenemy set a scheme in motion (turned it face up),
    #: which is the trigger condition every scheme's own ability shares.
    #: Carries ``instance_id`` (the scheme) and ``player_id``.
    SCHEME_SET_IN_MOTION = "SCHEME_SET_IN_MOTION"
    #: RULE 309.4c: a player moved their venture marker into a room — the
    #: trigger condition every room ability shares ("When you move your
    #: venture marker into this room, …"), which is why the event carries
    #: ``player_id``/``dungeon``/``room`` rather than an ``instance_id``: a
    #: dungeon card is not a permanent and has no game object.
    DUNGEON_ROOM_ENTERED = "DUNGEON_ROOM_ENTERED"
    #: RULE 309.7: a player completed a dungeon (the card left the game).
    #: Carries ``player_id`` and ``dungeon`` (its name).
    DUNGEON_COMPLETED = "DUNGEON_COMPLETED"
    #: RULE 727.2/727.5: a player took the initiative — fired even when the
    #: player who took it already had it (727.5 says the designation isn't
    #: duplicated but the trigger still fires), which is what makes the
    #: inherent "whenever a player takes the initiative, that player ventures
    #: into Undercity" ability repeatable.
    TOOK_INITIATIVE = "TOOK_INITIATIVE"
    #: RULE 708.8: a face-down permanent was turned face up — by the RULE
    #: 702.37e/702.168d/701.40b/701.58b special action, or by any effect that
    #: turns one up. Carries ``instance_id``/``controller_id``/
    #: ``object_types`` (the *face-up* card's, since it has already regained
    #: its normal characteristics by the time this fires), so "when this
    #: creature is turned face up, …" (the morph trigger family) rides RULE
    #: 603.1's ordinary self/group subject scoping. Not fired by RULE 708.9's
    #: "reveal it as it changes zones" — that's a reveal, not a turn-face-up.
    TURNED_FACE_UP = "TURNED_FACE_UP"
    #: RULE 701.27: a double-faced permanent just **transformed** to its
    #: other face — carries the (already-flipped) permanent's ``instance_
    #: id``/``controller_id``/``object_types`` and ``face_name`` (the name
    #: of the face it transformed *into*), so "whenever ~ transforms into
    #: `<name>`, …" (Brutal Cathar, the front-face-gated werewolf trigger
    #: family) rides RULE 603.1's ordinary self-subject scoping plus a name
    #: match. Fired by `RulesEngine.transform_permanent` after the flip +
    #: rebind, both for an explicit `transform` effect and for a day/night
    #: forced transform (`_transform_mismatched_daynight_permanents`).
    TRANSFORMED = "TRANSFORMED"
    #: RULE 702.112b: a creature just became renowned (its Renown N ability
    #: fired for the first, only time) — carries ``instance_id``, so a
    #: card's own separate "when this creature becomes renowned, …" trigger
    #: (Relic Seeker) can key off it distinctly from Renown's own counter-
    #: placing effect (`game/effects/core.py`'s `RenownEffect`, which fires this).
    #: ``controller_id`` / ``object_types`` (PAR-286) let a group head ("whenever a creature you control becomes renowned")
    #: scope and filter on the event itself.
    RENOWNED = "RENOWNED"
    #: RULE 701.37a: a permanent just became **monstrous** (its monstrosity
    #: ability resolved for the first, only time) — carries ``instance_id``
    #: and ``controller_id``, so "when ~ becomes monstrous, …" (Arbor
    #: Colossus, the largest trigger family on these cards) rides RULE
    #: 603.1's ordinary self/group subject scoping. Fired by
    #: `game/effects/core.py`'s `MonstrosityEffect`, and *only* on the transition:
    #: 701.37a's "if this permanent isn't monstrous" means a second
    #: activation does nothing at all, event included.
    BECAME_MONSTROUS = "BECAME_MONSTROUS"
    #: PAR-28 / RULE 720.3a: a Case just became **solved** — carries the
    #: Case's ``instance_id`` and ``controller_id``. Fired only on the
    #: transition (`BecomeSolvedEffect` guards on ``is_solved``). No card
    #: yet has a "when a Case is solved" trigger, but the event exists so
    #: one can be bound the same way as `BECAME_MONSTROUS`.
    SOLVED = "SOLVED"
    #: RULE 701.15a: a creature was just **goaded** by a player — carries the
    #: goaded creature's ``instance_id`` plus ``goader_id``/``controller_id``
    #: (the goading effect's controller, i.e. the player the creature must
    #: now attack around per 701.15b). Fired on every goad, including a
    #: re-goad by the same player that 701.15d makes a no-op requirement-wise
    #: — "whenever you goad a creature" cares that it happened, not whether
    #: the designation changed.
    GOADED = "GOADED"
    #: RULE 701.60a: a creature was just **suspected** — carries the
    #: creature's ``instance_id`` and ``controller_id``. Fired on every
    #: suspect, including one that changed nothing (RULE 701.60c —
    #: re-suspecting an already-suspected creature). A suspected creature has
    #: menace and can't block (701.60b), both read off `GameObject.
    #: is_suspected` at combat time (`combat.is_suspected`), not the event.
    #: No card yet triggers on "becomes suspected"; the event exists so one
    #: could bind the same way as `GOADED`.
    SUSPECTED = "SUSPECTED"
    #: MEC-79 / RULE 701.64a: a permanent just became **harnessed** — carries
    #: its ``instance_id`` and ``controller_id``. Fired only on the transition
    #: (701.64a's "if this permanent isn't harnessed" makes a second harness a
    #: no-op, event included), the same discipline as `BECAME_MONSTROUS`.
    #: Harnessed itself has no rules meaning (701.64b) beyond being a marker
    #: `GameObject.harnessed` other spells/abilities read; the Infinity Stones'
    #: ``∞`` ability is gated on it via `static_conditions`' ``source_harnessed``.
    HARNESSED = "HARNESSED"
    #: RULE 701.35a: a permanent was just **detained** — carries its
    #: ``instance_id``, ``controller_id`` and ``detainer_id``. The three
    #: 701.35b consequences (can't attack/block, abilities can't be
    #: activated) are read off `GameObject.detained_by` at the point of use
    #: (`combat.is_detained`), not the event; it exists so a "whenever you
    #: detain" trigger could bind the same way as `GOADED`.
    DETAINED = "DETAINED"
    #: RULE 506.4's "a player attacks you [with one or more creatures]" —
    #: an aggregate, once-per-combat event `ATTACKS` (fired once per
    #: *creature*) can't express on its own: a player attacking with 3
    #: creatures fires `ATTACKS` three times, never once with a count.
    #: Fired by `GameEngine._fire_player_attacked_events` the moment combat
    #: locks in (leaving the declare-attackers step — that step's additive,
    #: multi-call design has no other "I'm done" signal), once per
    #: (attacking player, defending player) pair that attacked at all this
    #: combat, carrying ``attacking_player_id``/``defending_player_id``/
    #: ``count`` (how many of that attacker's creatures targeted that
    #: defender) — direct player attacks only (``combat_defender["kind"] ==
    #: "player"``), not the "or a planeswalker you control" variant (no
    #: real card in this pool needs it yet).
    PLAYER_ATTACKED = "PLAYER_ATTACKED"
    #: RULE 508.1's whole declaration as one event, per attacking player — fired once
    #: combat locks in (`GameEngine._fire_player_attacked_events`, the same moment
    #: `PLAYER_ATTACKED` fires), carrying ``player_id`` and ``attacker_ids`` (every
    #: creature of theirs now attacking, whichever defender) plus ``count``. "Whenever
    #: you attack with three or more creatures" and "whenever ~ and at least two other
    #: creatures attack" are counts over that set, which no per-attacker `ATTACKS` event
    #: can answer (it fires before the later attackers are declared).
    ATTACKERS_DECLARED = "ATTACKERS_DECLARED"
    #: PAR-231, RULE 508.1b / 603.2: one per (attacking player, attacked player-or-planeswalker-or-battle) pair, fired
    #: beside `ATTACKERS_DECLARED` with only that pair's ``attacker_ids``, plus ``defender_kind`` / ``defender_id`` and
    #: ``defending_player_id`` (the attacked player, or the controller of the attacked permanent). "Whenever two or more
    #: creatures you control attack a player" triggers once for each player so attacked (Horn of the Mark), "an opponent
    #: attacks a planeswalker you control" once for each planeswalker (Oath of Kaya).
    ATTACKERS_AT_DEFENDER = "ATTACKERS_AT_DEFENDER"
    #: "…attacks and isn't blocked" (RULE 509.1h) — one per attacking creature that no
    #: creature blocked, fired once the declare-blockers step is over (`GameEngine.
    #: _fire_unblocked_events`). Same ``instance_id``/``player_id``/``object_types`` payload as
    #: `ATTACKS`, so RULE 603.1's subject scoping works unchanged.
    ATTACKER_UNBLOCKED = "ATTACKER_UNBLOCKED"
    #: RULE 506.5-adjacent "whenever ~ attacks alone" / "whenever a Samurai
    #: or Warrior you control attacks alone" — the *only* attacking creature
    #: this combat. Aggregate for the same reason `PLAYER_ATTACKED` is:
    #: `ATTACKS` fires per creature as it's declared, and `declare_attackers`
    #: is additive, so the first declaration of a two-creature attack would
    #: always momentarily look alone. Fired by `GameEngine.
    #: _fire_attacks_alone_event` once combat locks in (leaving the
    #: declare-attackers step), at most once per combat, carrying the same
    #: ``instance_id``/``player_id``/``object_types`` payload `ATTACKS` does
    #: so RULE 603.1's self/group subject scoping works unchanged.
    ATTACKS_ALONE = "ATTACKS_ALONE"
    #: RULE 603.1's "whenever **one or more** creatures you control [with
    #: `<characteristic>`] deal combat damage to a player" (Tifa, Martial
    #: Artist) — the combat-damage-step sibling of `PLAYER_ATTACKED`'s own
    #: "with one or more creatures" aggregate: the ordinary `DAMAGE` event
    #: fires once per *hit* (RULE 120.3), so a step where two qualifying
    #: creatures both connect would otherwise trigger a plain per-creature
    #: `DAMAGE`-subject condition twice, not once — wrong for a template
    #: that describes a single yes/no condition about the whole step, the
    #: same reasoning `PLAYER_ATTACKED`'s own docstring gives for `ATTACKS`.
    #: Fired by `GameEngine._apply_combat_damage`, once per (attacking
    #: creature's controller, player hit) pair that actually connected this
    #: step, carrying ``player_id`` (the "you control" half, matching every
    #: other aggregate event's convention), ``target_id`` (the player hit),
    #: and ``max_power`` — the highest power among that pair's contributing
    #: creatures, read live at the moment damage was dealt (RULE 613.1),
    #: for a "with power N or greater" qualifier to check without this
    #: event needing to name every contributing creature individually.
    CREATURES_DEALT_COMBAT_DAMAGE_TO_PLAYER = "CREATURES_DEALT_COMBAT_DAMAGE_TO_PLAYER"

    #: RULE 702.19b: a permanent with exert is actually exerted (its
    #: controller chose to, declaring it as an attacker). Carries the same
    #: ``instance_id``/``player_id``/``object_types`` payload as `ATTACKS`,
    #: so both a self-scoped "when you do" trigger and a group-scoped
    #: "whenever you exert a creature" one read it the same way every other
    #: RULE 603.1 subject-scoped event does. Fired by `GameEngine.
    #: declare_attackers`, after `ATTACKS`.
    EXERTED = "EXERTED"

    #: RULE 701.30: a player clashed (revealed the top card of their library
    #: as part of "clash with an opponent") — fired once by `RulesEngine.
    #: clash` for the *instructed* player, carrying ``player_id``/
    #: ``controller_id`` (that player, the RULE 603.1 subject-key convention
    #: `SCRY`/`SURVEIL` use) and ``won`` (bool, RULE 701.30d). What
    #: "whenever you clash, …" (Entangling Trap/Rebellion of the Flamekin)
    #: watches; a "whenever you clash **with an opponent**" qualifier isn't
    #: split out (no card needs the bare-clash vs clash-with-opponent
    #: distinction in a trigger). The opponent who also clashes does *not*
    #: fire this — only the player told to clash.
    CLASHED = "CLASHED"
    #: RULE 701.30d: the player named by `CLASHED` won that clash — fired
    #: additionally (right after `CLASHED`) only on a win, the "whenever you
    #: win a clash, …" (Marvo, Deep Operative) trigger source. Same
    #: ``player_id``/``controller_id`` payload; the `CLASHED`/`WON_CLASH`
    #: split mirrors `LIFE_GAIN`/`LIFE_GAINED` — one event for "it happened",
    #: a narrower one for "it happened favourably" — so a "win a clash"
    #: trigger needs no event ``filter``.
    WON_CLASH = "WON_CLASH"

    #: RULE 701.19: a card is revealed as part of a "reveal cards from the
    #: top of your library until …" instruction (e.g. Descendants' Fury,
    #: Kindred Summons, MEC-72). Carries ``player_id`` (the revealing player),
    #: ``instance_id`` and ``object`` (the card name), and ``from_zone``
    #: (always ``"library"`` for this source). Currently informational only
    #: (no card in this set triggers off an individual reveal), but captured
    #: so the event log stays complete.
    REVEAL = "REVEAL"

    #: RULE 706: a player is *about to* roll one or more dice — fired
    #: pre-emptively by `RulesEngine.roll_die` before any die is rolled, so a
    #: "if you would roll one or more dice, instead roll that many dice plus
    #: N and ignore the lowest roll" replacement (RULE 706.3-adjacent
    #: advantage/disadvantage — Pixie Guide, Barbarian Class, Wet Sock) can
    #: rewrite ``count``/``ignore_lowest``/``ignore_highest`` before the roll
    #: happens. Carries ``player_id``/``controller_id`` (the rolling player),
    #: ``sides``, ``count``, ``ignore_lowest``, ``ignore_highest``. Distinct
    #: from `DICE_ROLLED` below, which fires *after* the roll (a trigger
    #: source, not a replaceable pre-event) — the same `LIFE_GAIN`/
    #: `LIFE_GAINED` split every other replaceable keyword action uses.
    ROLL_DICE = "ROLL_DICE"
    #: RULE 705: a player is *about to* flip a coin — fired by
    #: `RulesEngine.coin_flip` before any coin is flipped so a Krark's Thumb
    #: replacement ("flip two coins and ignore one") can raise ``flips``.
    #: Carries ``player_id``/``controller_id`` (the flipper) and ``flips``.
    FLIP_COIN = "FLIP_COIN"
    #: RULE 901.6: a player is about to roll the planar die — Ichor Elixir's
    #: "roll that many planar dice plus one and ignore one" raises ``dice``.
    #: Carries ``player_id``/``controller_id`` and ``dice``.
    PLANAR_DIE_ROLL = "PLANAR_DIE_ROLL"
    #: RULE 706: a player has rolled one or more dice — fired once per roll
    #: instruction by `RulesEngine.roll_die` after the results are settled
    #: (RULE 706.3b: the whole instruction, its modifiers and its results
    #: table are one ability, so one event, never one per die). Carries
    #: ``player_id``/``controller_id`` (the roller, the SCRY/SURVEIL
    #: player-subject convention `_GROUP_CONTROLLER_EVENT_KEYS` reads),
    #: ``results`` (the kept natural results, list[int], after any
    #: ignore-lowest/highest rider), ``natural_results`` (every die rolled,
    #: pre-rider), ``total`` (their sum — RULE 706.3a's "the result" for a
    #: results table), ``sides`` and ``doubles`` (RULE 706.5 — every kept
    #: result equal, and more than one die). Powers "whenever you roll one or
    #: more dice, …" (Farideh, Devil's Chosen / Vrondiss, Rage of Ancients /
    #: Barbarian Class).
    DICE_ROLLED = "DICE_ROLLED"
    #: RULE 706 (PAR-147): one kept die of a roll — fired by `RulesEngine.roll_die`
    #: once **per die** that was not ignored (RULE 706.6: an ignored roll "never
    #: happened", so it triggers nothing), right after `DICE_ROLLED`. Powers "whenever
    #: you roll a die" / "whenever you roll a 4 or higher (on a die)" / "whenever you
    #: roll a die's highest natural result", which care about each die rather than the
    #: instruction. Carries ``player_id``/``controller_id``, ``die_result`` (the natural
    #: result of this die, the number "the result" reads for the trigger's effect),
    #: ``amount`` (the same number, for "that many"), ``sides`` and ``highest`` (the result is the
    #: die's highest face).
    DIE_RESULT = "DIE_RESULT"

    # Win/loss (RULE 104, RULE 704).
    PLAYER_WOULD_LOSE = "PLAYER_WOULD_LOSE"
    PLAYER_LOST = "PLAYER_LOST"


class GameEvent:
    """Something that is happening (or would happen) in the game."""

    def __init__(self, type: str, **data: Any) -> None:
        self.type = type
        self.data: dict[str, Any] = data
        #: The game turn (`GameState.internal_turn.number`) this event fired in,
        #: stamped by `GameState.fire_event` — what lets "did X happen this turn" be
        #: one query over `GameState.event_log` instead of a hand-kept tracker per
        #: phrase (ENG-47). ``None`` until fired; not part of ``data``, so a
        #: replacement's `copy_with` is stamped afresh when it fires.
        self.turn: int | None = None

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.data[key] = value

    def copy_with(self, type: str | None = None, **overrides: Any) -> "GameEvent":
        """A copy with a possibly-different type and/or overridden data.

        Used by replacement effects, which produce a *new* event rather
        than mutating the original (RULE 614).
        """
        merged = {**self.data, **overrides}
        return GameEvent(type or self.type, **merged)

    def to_dict(self) -> dict[str, Any]:
        serializable = {
            k: v for k, v in self.data.items() if isinstance(v, (str, int, float, bool, type(None)))
        }
        return {"type": self.type, "data": serializable}

    def __repr__(self) -> str:
        return f"GameEvent({self.type!r}, {self.data!r})"
