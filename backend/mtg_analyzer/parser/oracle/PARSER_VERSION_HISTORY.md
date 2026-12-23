# Parser version history

Per-`PARSER_VERSION` changelog, moved out of `gate.py` (PAR-171). The live version and
its lock stay in `gate.py` / `PARSER_VERSION.lock`; append the new entry here when bumping.

```text
Bumped when the catalogue/pipeline changes shape; stamped on every spec's
provenance so a cached parse can be invalidated (docs/09 "Versioning").
"3": Batch 1 — self-reference fold ("this creature"→~) + firebreathing /
until-EOT activated pumps + sorcery-speed-only activation marker.
"4": Batch 2 — combat-restriction family (can't attack/block/be blocked,
attacks each combat if able, activated-ability lock), no_untap generalized
to attached_permanent, and a self-reference fix in `_NO_UNTAP_RE` (the
Batch 1 fold left its old "this <type>" wording dead).
"5": Batch 3 — "you control enchanted creature/permanent" (control_change)
+ Aura/Equipment quoted ability grants ("has \"<ability>\"") for
self-scoped ENTERS_BATTLEFIELD/DIES/ATTACKS/BLOCKS triggers, recursively
parsed via `segmenter.segment_line` and wrapped as `grant_triggered_
ability`. Deliberately excludes activated-ability grants and DAMAGE/
phase-scoped triggers (see `static_handlers._GRANTABLE_TRIGGER_EVENTS`).
"6": Batch 4 — RULE 207.2c ability-word stripping (Landfall/Constellation/
Battalion, `normalize._strip_ability_words`); controller-scoped phase
triggers ("at the beginning of your/each opponent's <step>",
`AbilitySpec.trigger["phase_relation"]`); self-subject "deals (combat)
damage to a player/creature" (`EventType.DAMAGE` + filter); and extending
`grant_triggered_ability`/`continuous._granted_trigger_condition` to
DAMAGE events, closing Batch 3's deferred quoted-DAMAGE-grant gap.
"7": Batch 5 — modal-block cleanup: bare "proliferate" (RULE 701.30, the
effect already existed, just had no oracle-text handler); targeted
"target player gains/loses N life" (`GainLifeEffect`/`LoseLifeEffect`
`target_kind="player"`); and a new "target creature with power/
toughness/keyword quality" filter (`targeting.TargetSpec.creature_filter`)
for `destroy`/`exile`.
"8": Batch 6 — cost-keyword mechanics recognition bugs: `keywords._resolve`
generalized to the ``<type>cycling`` family (Plainscycling/Basic
landcycling/Wizardcycling/…), mirroring the existing ``<type>walk``
generalization; `segmenter`'s keyword-line check gained the alias
spellings (`ALIAS_DISPLAYS` — Multikicker/Megamorph/Basic landcycling/
Partner with/…) `KEYWORDS` alone never carried, plus a comma-split that
only splits before a *new* recognised keyword instead of blindly on every
comma (fixes Escape/Ward/Kicker's own compound cost clauses and Partner
with's comma-containing name being wrongly read as a second, unrecognized
token). Also a new kicked-conditional "enters with N counters" shape
(`counters.py`'s ``kicked_gate``/``kicked_scale``, `GameObject.
kicker_count`-driven) for "if ~ was kicked, it enters with N counters on
it."/"~ enters with N counters on it for each time it was kicked."
"9": Batch 7 — RULE 601.2b "as ~ enters, choose a creature type/color"
(`static_handlers.enter_choice_specs`, a new `enter_replacement` family
alongside "enter as a copy of target X" — `ChooseCreatureTypeReplacement`/
`ChooseColorReplacement`, `RulesEngine._offer_enter_choices`/
`_resume_choose_creature_type`, `GameObject.chosen_type`/`chosen_color`); the
dynamic "… of the chosen type/color …" anthem/grant tail
(`subtype_from_source`/`color_from_source`) and "~ is the chosen type in
addition to its other types" (`add_subtypes_from_source`, layer 4); a
granted landwalk variant via the plain "have <keyword>" family
(`_flag_keywords`, `combat._landwalk_slugs` already reads the raw slug);
and the board-wide "all creatures get -N/-N until end of turn" pump group
selector (`catalogue.handlers._GROUP`). Also fixed `ParseResult.
effect_specs` never including ``enter_replacement`` specs at all — a
latent bug since Clever Impersonator's hand-authored entry predates this
property (hand-authored specs bypass it), but it would have silently
dropped every *oracle-parsed* enter_replacement ability, including this
batch's, for an unregistered card.
"10": Batch 8 — three "permission" statics that aren't about a
permanent's own characteristics: "you may play an additional land on
each of your turns" (`extra_land_drop`, `continuous.extra_land_plays_for`
— its one-turn resolve-time sibling "…this turn" is a new
`catalogue.handlers` row, `extra_land_play`/`ExtraLandPlayEffect`); "you
have no maximum hand size" (`no_max_hand_size`, `continuous.
has_no_maximum_hand_size`); and "you may choose not to untap ~ during
your untap step" (`no_untap_optional`, gated on a new sticky
`GameObject.skip_untap` toggle — `GameEngine.set_skip_untap` — since the
engine has no mid-untap-step pause to ask fresh each turn).
"11": Batch 9 — "exile ~/this saga, then return it to the battlefield
transformed under its owner's control" (`exile_return_transformed` —
RULE 400.7 + RULE 712.6 combined, a transforming Saga's own final
chapter, Fable of the Mirror-Breaker-shaped, or an activated ability's
own flip phrased this way instead of a bare "transform ~",
Ayara/Clive/Jin-Gitaxias-shaped).
"13": Batch 10 — Monarch/Initiative/Emblem (RULE 726/727/114): "you
become the monarch"/"you take the initiative" (plain designation grants,
`RulesEngine.become_monarch`/`take_initiative`) and "you get an emblem
with '<ability>'" (`create_emblem`, the quoted ability recursively
parsed into a full nested `AbilitySpec` and bound at resolve time against
a synthetic `Emblem` source — `models/emblem.py`). "12" was consumed by a
concurrent Batch 9 coverage re-measure before this batch's own code
landed, so it's skipped here rather than reused for a different card set.
"14": the cross-target-constraints/counters backlog item — "remove up to
N counters from target permanent/creature" (Glissa Sunslayer/Heartless
Act/Render Inert-shaped chosen-amount `remove_counters`), Innkeeper's
Talent's causer-scoped `double_counters` ("if you would put … on a
permanent or player"), Mechanized Warfare's compound "a red or artifact
source" `additional_damage` filter, and the "N target X controlled by
different players/controllers" cross-target constraint on
`destroy`/`exile` (Protector of the Wastes-shaped).
"19": the Search/tutor & graveyard batch — "exile target player's
graveyard"/"exile all cards from target player's graveyard" (Bojuka
Bog/Tormod's Crypt-shaped whole-graveyard exile, `exile_target_graveyard`)
and "return it to the battlefield transformed under its owner's control"
(Bruce Banner-shaped graveyard-sourced forced flip,
`return_from_graveyard_transformed`).
"20": Stickers (RULE 123) declared a permanent non-goal — any card whose
oracle text mentions "sticker" now gets the new `NEVER_SUPPORTED`
verdict (`_mentions_stickers`) instead of `UNMODELED`, so it stops
contributing unclaimed clauses to the processing-list backlog.
"21": RULE 729 Rad counters' oracle-text grammar — "[you/target player/
defending player/each player/each opponent] get[s] N/X rad counters",
"target player loses all rad counters", and "each opponent gets a
number of rad counters equal to its power" (`add_player_counters`/
`lose_all_player_counters`/`dies_grants_rad_counters_equal_power`), plus
"You gain life rather than lose life from radiation." (`radiation_life_
gain`). The "that many"/dynamic-player combat-damage shape (Glowing
One/Infesting Radroach) is hand-authored in `card_catalogue`
instead — no oracle-text grammar change for that half.
"22": Rad-counter deferred-gap closeout batch (Acquired Mutation/Bloatfly
Swarm/Contaminated Drink/Harold and Bob/Mariposa Military Base/
Nuka-Nuke Launcher/Struggle for Project Purity/The Ghoul, Gunslinger/The
Wise Mothman/Vault 12/Vexing Radgull). New `segmenter.py` grammar:
"enchanted/equipped creature <verb>" subject (`_ATTACHED_SUBJECT_RE`,
`{"subject": "attached_permanent"}`); tribal "a/another/~ or another
[nontoken] <subtype>[...] you control <verb>" subjects
(`_GROUP_SUBTYPE_SUBJECT_RE`/`_SELF_OR_GROUP_SUBTYPE_RE`, checked *after*
the pre-existing exact-main-type `_GROUP_SUBJECT_RE` so a bare "creature"
still matches the original, more specific pattern first); "if that
player is(n't) you, <rest>" target-based intervening-if
(`_TARGET_IS_CONTROLLER_RE`, `condition={"target_is_controller": bool}`);
and "~ <verb1> or <verb2>" compound multi-event triggers
(`_SELF_MULTI_EVENT_RE`, `trigger["event"]` as a `list[str]`). New
`catalogue/handlers.py` grammar: "get half X rad counters, rounded
up/down" (`_substitute_x`'s new `"half_x_up"`/`"half_x_down"` sentinels);
"create a Treasure/Clue/Food token" (`_create_named_token`); and "draw X
cards" (literal-X, `COUNT_X`/`count_or_x_of` widening the pre-existing
digit/word-only `draw` grammar). New `catalogue/lands.py` grammar: "you
may have this land enter tapped. If you do, you get N rad counters."
(`_OPTIONAL_BONUS_RAD_RE`, `{"kind": "optional_bonus_rad"}`). Widened
`spec.py` validation: `rad_counters_on_combat_damage`'s `"else"`
(`"proliferate"`) and `"kind"` keys; a third `enter_replacement` "named
mode" variant (`ChooseNamedModeReplacement`/`GameObject.chosen_mode`)
alongside the existing creature-type/color choices; and a new
`rad_counters_on_attacked` marker (RULE 506.4 "attacks you with N
creatures", `EventType.PLAYER_ATTACKED`, fired once per attacker/
defender pair leaving `declare_attackers`, distinct from the
once-per-creature `ATTACKS` event).
"23": Library-top/impulsive-draw permissions closeout — the generic "You
may play lands [and cast [noncreature] spells [with mana value N or
greater]] from the top of your library" static (`static_handlers.
_TOP_LIBRARY_PERMISSION_RE`/`_TOP_LIBRARY_VERB_PARAMS`, the oracle-text
sibling of the two hand-authored `top_library_permission` catalogue
entries — Future Sight/Experimental Frenzy-shaped), plus its optional
same-line "If you cast a spell this way, ..." conditional tail: "you may
cast it as though it had flash" (Elsha of the Infinite, `TopLibrary
PermissionEffect.grants_flash`, `top_library.
may_cast_flash_from_top_of_library`) or "pay life equal to its mana value
rather than pay its mana cost" (Bolas's Citadel, `.life_payment`, a new
RULE 118 alternative-cost substitution applied automatically by
`GameEngine._top_library_life_payment`, never opt-in). Also a new
`noncreature_only` restriction (Elsha's own "noncreature spells" gate,
`top_library._grant_permits_cast`) and a "Play with the top card of your
library revealed." no-op line (`segmenter._PLAY_WITH_TOP_REVEALED_RE`,
mirroring the pre-existing "look at any time" no-op).
"25": Replacement-effects batch — RULE 616.1's damage-multiplying family
gains oracle-text recognition (`catalogue/replacements.py`):
Furnace of Rath/Dictate of the Twin Gods's unscoped "if a source would
deal damage..., it deals double that damage instead" and Fiery
Emancipation's "triple" sibling (`double_damage`'s new ``multiplier``
param), plus Gratuitous Violence's own narrower "a creature you
control" phrasing (`double_damage`'s new ``creature_only`` param — also
fixing a latent bug: the hand-authored catalogue entry had wrongly
required ``combat_only``, a restriction the real printed text has never
had). Also new this batch (no coverage-gate impact — these live outside
the oracle-effect IR): the one-shot `prevent_damage_shield` family
(Riot Control/Thought Lash, hand-authored — `PreventDamageEffect`/
`RulesEngine.prevent_damage_to_player`); Lurrus of the Dream-Den's own
trailing "exile instead of graveyard" clause
(`GraveyardCastPermissionEffect.exile_if_would_be_put_into_graveyard`);
two new `game/mana_abilities.py` RULE 605.3a restriction kinds —
`chosen_type_spell` (Cavern of Souls/Unclaimed Territory, resolved
per-instance off `GameObject.chosen_type` at tap time) and
`mana_value_or_x_spell` (Helga, Skittish Seer/Troyan, Gutsy Explorer);
and RULE 122's "Pay {E}" activated-ability cost pips
(`ActivationCost.pay_energy`, `costs.py` — previously silently
discarded).
"26": Replacement-effects/mana closeout batch — the rest of the
"Replacement effects / mana" ToDo section. New RULE 616.1 replacement
families (`catalogue/replacements.py`): life-gain rewrite (Angel of
Vitality's additive "plus N", Boon Reflection/Alhammarret's Archive's
"twice" — `gain_life_replacement` on a new `EventType.LIFE_GAIN`
pre-event routed through `RulesEngine.gain_life`); recipient-scoped
+1/+1 counter replacement (Hardened Scales/Conclave Mentor additive,
Branching Evolution/Corpsejack Menace double, Kami of Whispered Hopes
permanent-scoped — `_double_counters_replacement`'s new `plus`/
`multiplier`/`recipient` params + `recipient_controller_id`/`recipient_
is_creature` on the COUNTER event); and "if ~ would die, exile it
instead" (Gloomshrieker/Corpseweaver Prodigy — `die_to_exile`, a new
`EventType.WOULD_DIE` fired by `_move_to_graveyard`). Throne of Eldraine
fully MODELED: chosen-colour mana production ("Add N mana of the chosen
color", `ManaAbility.color_selector`), a `monocolored_spell`-of-chosen-
colour spend restriction, and its second ability's colour-locked
activation cost (`ActivationCost.spend_only_chosen_color`, enforced by
`GameEngine._chosen_color_locked_cost`). Energy: the resolve-time
optional "you may pay {E}{E}. If you do, `<effect>`." (Aether Chaser,
`pay_energy_then`/`PayEnergyThenEffect` + interactive `RulesEngine.
_request_pay_energy_then` choice) and the "you get {E}{E}" production
(`get_energy` → the generic `add_player_counters` energy primitive).
"27": Triggers/grants closeout batch — the whole "Triggers / grants"
ToDo section, seven items. (1) **Group-subject damage triggers**:
`_SELF_DAMAGE_TRIGGER_RE` → `_DAMAGE_TRIGGER_RE`, now also claiming
"whenever a/an/another `<type>` [you control] deals [combat] damage to a
player/creature" (Bident of Thassa/Defiling Daemogoth), with DAMAGE's
group-controller key (``source_controller_id``) and `_build_group_ok`'s
object key generalized to `_subject_event_key` (``source_id``).
The article alternation also gained "an" — every vowel-initial group
subject ("an enchantment you control dies") had been failing closed.
(2) **"Sacrifice ~ unless you pay `<cost>`."** (45 cards, the biggest
remaining upkeep-trigger template) — a real interactive pay-or-lose-it
`pending_choice`, built on ward's machinery (`_can_pay_player_cost`/
`_pay_player_cost`, generalized out of `resolve_ward_effect`) rather
than a second copy; deliberately a *closed* cost vocabulary, since
`parse_activation_cost` returns a **free** cost for text it doesn't
understand. (3) **Quoted granted phase/upkeep triggers** —
``STEP_BEGIN`` joins `_GRANTABLE_TRIGGER_EVENTS`, with the segmenter's
``phase_relation`` threaded through so `continuous._granted_trigger_
condition` resolves "your" against the *granted-to* permanent's
controller (Commander's Authority/Clawing Torment). (4) **Aura lifecycle
triggers** — RULE 700.4's long "is put into a graveyard from the
battlefield" folded to "dies" in `normalize` (which also required
`_move_to_graveyard` to stop firing `DIES` for creatures *only*), plus
`ReturnToHandEffect`'s self form (Rancor/Flickering Ward) and
"enchanted permanent"/"enchanted land" in `_ATTACHED_SUBJECT`.
(5) **Standing granted protection** (RULE 702.16) — a real layer-6
concept (`grant_protection_static`/`GameObject._granted_protections`),
the continuously-re-derived sibling of the resolve-time
`temp_protections` grant: Hungry Lynx/Righteous War/Absolute Grace, and
the RULE 601.2b dynamic "protection from the chosen color" (Voice of
All). (6) **Type grants past the battlefield** (RULE 613.4a) —
`continuous._apply_off_battlefield_types`, a dedicated pass over the
controller's non-battlefield zones + their spells on the stack, for
Arcane Adaptation/Leyline of Transformation's "creature cards you own
that aren't on the battlefield" and Ashes of the Fallen's graveyard
form; the battlefield half of the same family (Xenograft/Realmwright/
Lifecraft Engine) is the new group sibling of `_IS_CHOSEN_TYPE_RE`.
(7) **Quoted mana-ability grants** — "Elves you control have '{T}: Add
{B}.'" (Tyvar Kell) / "Enchanted land has '{T}: Add 1 mana of any
color.'" (Abundant Growth): recognized directly by `static_handlers.
_granted_mana_options` rather than the nested `segment_line` parse,
since a plain mana ability is claimed-*without*-a-spec by the segmenter.

**Version 29** — the *qualified* combat-restriction family (RULE
508.1a/509.1b), closing `BACKLOG.md`'s "Combat statics" section:
(1) **Blocking filters** — "~ can't be blocked by creatures with power 2
or less"/"…except by Walls"/"…by more than one creature"/"…except by two
or more creatures", plus their resolve-time "…this turn" sibling. These
carry a parameter the synthetic flag keywords can't, so they bind to a
new ``combat_restriction`` `StaticAbility` (`game/combat.py`'s
`COMBAT_RESTRICTIONS`) evaluated at combat time rather than a layer.
(2) **Conditional restrictions** — "~ can't attack/block[ or block]
unless <condition>", over a closed board/turn-state condition vocabulary
(`GameEngine._COMBAT_CONDITIONS`).
(3) **"…alone"** — the "can't attack/block alone" restrictions *and* the
"whenever ~/a Samurai you control attacks alone" trigger, which needed a
new aggregate `EventType.ATTACKS_ALONE` (fired once combat locks in, for
the same reason `PLAYER_ATTACKED` is aggregate).
(4) **"…unless they're mana abilities"** — the RULE 605.1a carve-out on
an activation prohibition.
(5) **"Target creature can't block this turn"** — the family's largest
half and an ordinary one-shot effect, not a static (`CantBlockEffect` →
`GameObject.temp_cant_block`), with N-target and untargeted mass forms.

**Version 30** — the three RULE 508/509 families version 29 deliberately
left open (`BACKLOG.md`'s "Combat statics" residue):
(1) **Combat requirements** (RULE 509.1c/d) — "~ must be blocked if
able."/"All creatures able to block ~ do so." as synthetic flag keywords
(`"must_be_blocked"`/`"all_must_block"`, the same `grant_keyword` plumbing
`"attacks_if_able"` already uses), checked by `GameEngine.
_enforce_block_requirements` as the declare-blockers step closes; plus
their resolve-time, *pairwise* siblings "target creature blocks ~ this
turn if able."/"…can't block ~ this turn." (naming a specific attacker,
so they ride `GrantCombatRestrictionEffect`'s new ``restrict_to_source``
instead of a bare flag) and "target creature attacks this turn if able."
(a plain temporary keyword grant — `combat.has()` already unions in a
`temp_keywords` grant, so no new engine code was needed for that one).
(2) **Multi-block permissions** (RULE 509.1b) — "~ can block an
additional creature each combat."/"~ can block any number of creatures.",
a `combat_restriction` param entry (`"extra_blocks"`/`"unlimited_blocks"`)
read by the new `GameObject.additional_blocking` list and `game/combat.
py`'s `max_blocks_for`/`has_block_capacity` — `GameEngine.can_block`'s old
bare "not already blocking" check generalizes to a capacity check, and
combat damage (`_split_blocker_damage`) divides a multi-blocker's power
evenly across every attacker it's blocking.

**Version 31** — the two narrow parser-only gaps version 30's own ToDo
entry left open, closing `BACKLOG.md`'s "Combat statics" section
entirely:
(1) **A count-selector threshold instead of a literal int** — "Creatures
with power less than the number of Islands you control can't block ~."
(Kraken of the Straits). `object_filter`'s ``_POWER_LT_COUNT_RE`` maps a
basic land type to a new ``power_lt_count_selector`` filter key
(`combat.matches_object_filter`, threaded a ``state`` param for the first
time), resolved fresh at combat time against `continuous.count_selector`'s
new ``lands_you_control_of_type_<x>`` entry — scoped to the *attacker's*
controller (RULE 613.7c: "you" is always the ability's own source's
controller), not the blocker being checked.
(2) **A group scope with its own qualifier** — "Each creature you control
**with power 4 or greater** can't be blocked by more than one creature."
(Challenger Troll/Flopsie, Bumi's Buddy; Delney, Streetwise Lookout
combines this with an independent filtered tail in the same sentence).
`_QUALIFIED_SUBJECT` gained a trailing qualifier group, and
`continuous.group_selector_objects` a ``min_power``/``max_power``/
``min_toughness``/``max_toughness`` per-object narrowing — which is also
why `continuous.recompute` now stamps the whole ``combat_restriction``
bucket *after* the layer-7 P/T pass instead of before it: a qualifier has
to see an anthem that already fired this same recompute, not last pass's
stale derived power.

v32: "Each land is a <BasicType> in addition to its other land types."
(Urborg, Tomb of Yawgmoth/Yavimaya, Cradle of Growth — `static_handlers.
_LAND_IS_BASIC_TYPE_RE`, a new `type_change`/``add_subtypes`` clause) plus
a reshape of the existing "Nonbasic lands are <BasicType>." handler
(Blood Moon/Magus of the Moon) to drop its hand-paired
``grant_mana_ability`` spec in favour of `game/mana_abilities.py`'s
generic RULE 305.6 derivation — same ``modeled`` verdict for Blood Moon,
but a different `EffectSpec` shape, so cached rows need re-parsing.
33: Class (RULE 717) residual edges — "When this Class becomes level N,
<effect>." (`CLASS_BECOMES_LEVEL_RE`) and "When this Class enters, …"/
"…dies"/"…attacks"/"…blocks" (`segmenter._SELF_SUBJECT_RE` gaining
"class") are both now recognized instead of failing the whole card
closed — real cached cards affected: Ranger Class, Rogue Class, Party
Dude, Fighter Class, Blacksmith's Talent, Builder's Talent, Hunter's
Talent, Intermediate Chirography, Sorcerer/A-Sorcerer Class,
Stormchaser's Talent, Does Machines, Alchemist's Talent, Bandit's
Talent (the "enters" fix) and Wizard/A-Wizard Class, Monk Class,
Artificer Class, Caretaker's Talent, Cleric Class, Cool but Rude,
Warlock Class, Builder's Talent again, A-Druid/Druid Class (the
"becomes level N" fix) — though most still have a *different*,
unrelated unclaimed line (general trigger/effect coverage, independent
of this fix) so don't all flip to MODELED outright.
"34": Battles (RULE 310). `normalize._SELF_REFERENCE_RE` folds "this
battle"/"this Siege" to ``~`` — without it every real battle was
UNMODELED on its own ETB line ("When this Siege enters, …"), 0/39 of the
cached battle pool. Plus three shared-grammar widenings the battles
motivated but that are not battle-specific: RULE 115.4's "any **other**
target" (`subgrammars._TARGET_ROWS`, onto the existing ``any`` kind,
whose candidate list already excludes the source); "target creature an
opponent controls"/"…you don't control" onto the existing
``creature_you_dont_control`` kind, with `_pump_target` widened to accept
the controller-scoped creature kinds; and the discard handler gaining
"target opponent"/"each player"/"each opponent" subjects — which also
fixed a latent bug where "target player discards a card" made the
*source's controller* discard, since `_discard` never passed a
``target_kind`` through to `DiscardEffect`. Battle pool: 0 → 12 MODELED.

36 (2026-07-28): RULE 603.1 trigger conditions with a **player** subject —
"whenever you scry" / "whenever you surveil" / "whenever you scry or
surveil" (`segmenter._PLAYER_TRIGGER_CONDITIONS`, bound through
`effect_binder`'s new ``{"subject": "you"}`` scoping). The first subject in
this grammar that isn't an object at all: these events name a player, not
an acting permanent, so `_TRIGGER_VERBS`' whole instance-id-matching
discipline doesn't apply and they get their own table. Deliberately
anchored, so "whenever you surveil **for the first time each turn**"
(Whispering Snitch) still fails closed rather than over-firing.
37 (2026-07-28): RULE 701.14 **fight** (MEC-1) — "target creature you
control fights target creature you don't control", the source's own "~/it
fights …", and an Aura host's "enchanted creature fights …", over the new
`effects.FightEffect`. Brings `subgrammars.target_macro` (a second,
group-renamed `TARGET` so one clause can carry two RULE 115 requirements)
and `handlers.EffectHandler.self_subject_only` — the first row gated on
*who a bare "it" refers to*, which `segmenter.parse_effect_body` answers
only for an unsplit self-subject trigger body.
38 (2026-07-28): MEC-10, the rest of the fight family — *whose* creature
fights. A pronoun bound to the previous clause's target
(`handlers.EffectHandler.previous_subject_only` +
`effects.GameContext.previous_targets`, Epic Confrontation), RULE 109.5's
cross-requirement "another target creature" (`TargetSpec.
distinct_from_others`, Pit Fight), the "choose target … and target …" pair
with "those creatures fight each other" (`effects.ChooseTargetsEffect`),
and the one-sided sibling "deals damage equal to its power to …"
(`effects.DamageEqualToPowerEffect`, Rabid Bite/Bite Down + the dies-
trigger self form). Also adds the "target creature or planeswalker you
don't control" `TARGET` row.
39 (2026-07-29): MEC-2 + MEC-3 — three keyword actions that had no
primitive and no recognition at all. **Monstrosity** (RULE 701.37):
`handlers._monstrosity` over `effects.MonstrosityEffect`/`RulesEngine.
monstrosity`, the `BECAME_MONSTROUS` trigger verb (`segmenter.
_TRIGGER_VERBS`, so "when ~ enters **or** becomes monstrous" works too),
and the RULE 613.6 conditional static "as long as ~ is monstrous, it has
<keywords>" (`static_handlers._MONSTROUS_GRANT_RE` → the new
``requires_monstrous`` selector gate). **Adapt** (RULE 701.46) as its own
counter-gated effect — its "as long as ~ has a +1/+1 counter" statics
needed nothing new, being the layer engine's existing ``min_level``.
**Goad** (RULE 701.15): `handlers._goad`/`_goad_previous`/`_goad_selector`
over `effects.GoadEffect`, plus the "…and is goaded" Aura/Equipment tail
on `_ATTACHED_ANTHEM_RE`/`_ATTACHED_GRANT_RE` binding the new ``goaded``
static, which `continuous.recompute` stamps in the same non-RULE-613
bucket as the combat restrictions.
40 (2026-07-29): MEC-13 + the general "as long as"/duration machinery.
RULE 613.6 conditional statics stop being one selector param per card
family and become one whitelisted vocabulary (`game/static_conditions.py`)
carried in any static's ``active_if``; `static_handlers.
_conditional_static_specs` parses both printed orders ("As long as <cond>,
<static>" / "<static> as long as <cond>") by parsing the gate and
re-entering with the bare static, so no family needs a conditional variant
— which also required the first *self*-scoped anthem/grant rows ("~ gets
+2/+2", "~ has trample"), the inner half of nearly every such clause. The
three pre-existing gates (``active_player_only``, ``min_level``,
``min_count_selector``) are translated into the same vocabulary rather than
evaluated separately. RULE 611 **durations** are the time-bound half
(`game/durations.py` + `GameState.floating_statics` +
`effects.GrantUntilEffect`), reachable from card text for every duration
the turn-scoped ``temp_*`` fields can't express ("until your next turn",
"until end of combat"). MEC-13 itself: a combat-permission tail on the
grant rows plus the new ``attacks_as_though_no_defender`` restriction.
41 (2026-07-29): PAR-11's tap-then-lock family, closed by *composing* the
pieces above rather than by any new primitive — the `previous_subject`
pronoun (v38), the ``no_untap`` static (batch 8) and v40's
condition-bounded duration had never met. Needed only a handler row and
one widening: `segmenter._CREATURE_TARGET_KINDS` now also accepts a
land/artifact/permanent antecedent, since "Tap target **land**. **It**
doesn't untap …" is the same pronoun with a non-creature referent.
42 (2026-07-29): MEC-12 (goad's four residues) + MEC-14 (the rest of the
"as long as" vocabulary), both closed in full. The condition whitelist
gained an ``of`` **subject selector** — every ``source_*`` kind can now
read the *attached permanent* (RULE 303.4a "as long as enchanted permanent
is a creature"/"…is red", ~52 cards) or a floating static's affected one —
plus three characteristic kinds (``is_card_type``/``is_color``/
``is_subtype``), an opponent-scoped ``opponent_count`` and
``drawn_cards_at_least``; `_conditional_static_specs` rewrites the inner
"it" to the attached subject when the gate named it, so the ordinary
`_ATTACHED_*` rows parse the body. RULE 702.94b soulbond finally reaches
the already-shipped ``soulbond_pair`` selector ("each of those creatures
has …"). Goad: a **dynamic target count** (`TargetSpec.count_selector`,
expanded into one gathering round per target by `targeting.expand_counts`)
for "for each opponent, goad up to one target creature that player
controls" and Death Kiss's "up to X"; a *dynamic* power threshold on a
group scope (``power_lt_selector``, Baeloth Barrityl); the
``created_objects`` referent for "**the tokens** are goaded" (with
"each player/opponent creates" and "creates a **tapped** …" to reach it);
and a ``goaded``/``in_combat`` trigger-subject filter, snapshotted onto
the DIES event since RULE 400.7 means the object is already gone.
"47" (2026-08-03): the PAR-6..10 batch. PAR-6: RULE 702.16n/p's "This
effect doesn't remove ~" exemption on an attached-permanent protection
grant (`GameObject._protection_self_exempt`, read by `_attachment_legal`)
— plus a "protection from each color" quality fold and a new
"protection from creatures of the chosen type" dynamic (Riders of
Gavony), the latter found while fixing two other cards' pre-existing,
unrelated "protection from the colors of permanents you control"
mis-modeling (a computed quality now correctly rejected, not silently
stored as a literal string). PAR-7 investigated and re-scoped in
BACKLOG.md rather than closed: Emblazoned Golem needs both a Kicker-
cost-with-its-own-{X} primitive *and* a novel per-color-capped mana
spend restriction, for one card. PAR-8: "Each [<filter>] card in your
hand has cycling `<cost>`." (`grant_cycling_to_hand`,
`continuous._apply_hand_cycling_grants` — a layer-6 grant reaching the
hand zone, which no existing selector touched) — exposed and fixed a
real gap where a hand-zone *granted* activated ability was never
offered by `legal_actions` at all. PAR-9: a bare, unregistered "Cycling
`<cost>`" keyword was already claimed for coverage but bound to no real
activated ability (`effect_binder._cycling_activated_ability`), guarded
against the type-restricted `<type>cycling` aliasing onto the same slug.
PAR-10: "Activate only as a sorcery and only if `<condition>`."/"Activate
only if `<condition>`." (`ACTIVATION_CONDITION_MARKER`,
`ActivationCost.activation_condition`, checked by `can_activate` via
`static_conditions.condition_holds`) plus a new
``cast_instant_or_sorcery_this_turn`` condition kind (picked up for free
by the existing "as long as" family); and a same-session discovery while
sizing Dread Wanderer — "Return this card from your graveyard to the
battlefield[, tapped]" was entirely unrecognized (69+ cache cards),
closed generally (`ReturnSelfFromGraveyardToBattlefieldEffect`) along
with the `can_activate`/`legal_actions` graveyard-zone activation gap it
exposed (a "MODELED but never actually offered" ability, the same
anti-pattern PAR-9's Cycling fix caught).
"48" (2026-08-03): PAR-7, previously re-scoped rather than closed —
Emblazoned Golem. Kicker's own ``{X}`` is now a real announced value
(`GameEngine`'s new ``kicker_x`` parameter on `can_cast`/
`effective_cast_cost`/`cast_spell`, `max_affordable_kicker_x`,
`GameObject.kicker_x_paid`), and its "spend only colored mana on X. No
more than one mana of each color may be spent this way." payment
restriction is a new general `ManaPool` primitive
(`can_pay_distinct_colors`/`pay_distinct_colors`/`clone`, RULE
605.3a-shaped but capped by color-diversity rather than by what the mana
is spent on) rather than a card-specific hack — paid as a second step
after the printed cost, on whatever the pool has *left*, so the two
never double-claim the same mana. `counters.py`'s kicked-gate "enters
with N counters" shape now also accepts "X" as the amount
(``kicked_x_scale``, resolved against ``kicker_x_paid`` rather than a
fixed count or `x_paid`), and a new `catalogue/kicker_mana.py`
recognizes the restriction clause — both claimed the same
"engine reads the card directly, no spec" way `entry_counters`/
tapped-entry already are, since resolution needs live cast-time state a
precomputed spec can't carry.
"49" (2026-08-03): PAR-16, PAR-17, PAR-14, PAR-15 in one batch.
PAR-16: "`<cost>`: Return this card from your graveyard to your hand."
(`ReturnSelfFromGraveyardToHandEffect`) and its triggered sibling
"Whenever `<event>`, [you may] return this card from your graveyard to
your hand." (RULE 113.6a — `TriggeredAbility.functions_from_graveyard`,
inferred the same way PAR-10's `graveyard_zone` is, consulted by a new
`RulesEngine._collect_graveyard_function_triggers` scan alongside the
older mill-only one). PAR-17: a triggered ability's own "if it was
kicked, `<effect>`." gate (`_KICKED_CONDITION_RE` widened from "this
spell" to also accept "it"), plus two siblings: "if it was kicked
**twice**" (RULE 702.34a Multikicker's own count threshold — a new
`kicked_at_least` condition) and "if `<this spell|it>` was
**bargained**" (the engine already supported this key; only the oracle-
text recognizer was missing). An "X" inside a kicked-wrapper's rest
clause is rewritten to a new `"kicker_x"` sentinel `RulesEngine.
_substitute_x` resolves against `kicker_x_paid` — caught a real bug on
the way: the substitution never reached through a `ConditionalEffect`
wrapper to its `inner` effect, so this sentinel would have shipped
broken (crashed at resolve time) without an execute-level test. PAR-14:
RULE 603.2's once-per-turn trigger limiter, in both printed spellings —
a trailing "This ability triggers only once each turn." sentence
(`TRIGGER_ONCE_PER_TURN_MARKER`) and the inline "…for the first time
each turn" condition suffix (stripped once, before any subject-family
dispatch, so every trigger family picks it up for free) — both folding
into the same `AbilitySpec.trigger["limit"]` flag, consumed by the
`TriggeredAbility.once_per_turn`/`_last_triggered_turn` mechanism that
already existed (built for Dionus, Elvish Archdruid's granted ability)
but had no oracle-text path reaching it. PAR-15: RULE 115.1a's "any
number of target `<X>`" — `_MULTI_TARGET_QUANTIFIER` widened with a
third alternative alongside literal-N/"up to N", capped at
`_ANY_NUMBER_TARGET_CAP` (10, the same convention the one pre-existing
hand-authored example already used) rather than a live legal-target
count, since the existing round-by-round gathering machinery already
stops early or when targets run out; embedded in ~9 existing handler
regexes so all of them gain it at once. Plus a genuinely new
recognizer, `_DIVIDED_DAMAGE_RE`/`_divided_damage`, for the ticket's own
named biggest cluster (RULE 601.2d "deals N/X damage divided as you
choose among any number of target(s)/target creatures") — the
`DealDamageEffect(divided=True)` engine primitive already existed
(Shatterskull Smashing/Fire Covenant, hand-authored) but had no
oracle-text recognizer either.

v50 (2026-08-04) — PAR-15's residue (four small clusters left after v49):
RULE 615's targeted/divided prevention sibling of divided damage
(`PreventDamageEffect`'s new `target_kind`/`divided`/`amount_if_kicked`
modes + a new `RulesEngine.prevent_damage_to_target` any-target engine
primitive); two new `ReturnFromGraveyardEffect` destinations ("on top
of your library", already supported; "into your library", modeled as
"bottom, then shuffle" via the new `shuffle_after` param);
`AddCountersEffect.divided` (a counter pool split across a chosen
group, the same shape `DealDamageEffect.divided` already had); and
`PumpEffect.target_count` (a new N>=2 mode) + `TapEffect.
previous_subject` (mirroring `ReturnToHandEffect`'s pronoun) for "any
number of target creatures each get +N/+N … until end of turn.
Untap those creatures."

Also PAR-13 (dungeon room/plane/scheme effect bodies): 8 of the 9
previously-unmodeled dungeon rooms now bind (`game/dungeons.py`'s
`room_effect_specs`, same grammar as a card) — `grant_until`'s new P/T
route (`_pump_until`, riding the `anthem` static) and its "can't
attack/block until `<duration>`" sibling (the synthetic `grant_keyword`
flag family's first resolve-time-grant route), widened with two new
`_GROUP` phrasings ("creatures your opponents control"/"creatures you
don't control"); a whole-clause compound-cost handler (discard + three
`choose_objects` sacrifices, Oubliette-shaped); a legendary named token
(`CreateTokenEffect.legendary`, `Card.is_legendary` threaded through
`synthesize_token_card`); `ImpulsiveDrawEffect`'s first oracle-text
route (previously hand-authored-only); a new `DrawRevealCastOneFreeEffect`
+ `_request_choose_objects`'s new `"cast_free"` action (a hand-zone pick);
and a new mass-interactive primitive, `RulesEngine.
_request_each_player_pay_or` (RULE 101.4 APNAP, chained off the existing
single-player `_request_pay_cost_then`) plus a new compound
`ActivationCost.sacrifice` value (`creature_artifact_or_land`) for
"each player loses N life unless they `<pay cost>`." Throne of the Dead
Three is the one dungeon room left genuinely unmodeled (a "reveal top
N, choose one, place with counters, shuffle the rest back" shape no
other cached card needs). Planechase/Archenemy plane/scheme card text
(13/309 modeled) remains PAR-12's own indefinite tail, not newly
regressed.
"52": PLR-11's own deliberately-deferred residue — Gemstone Caverns'
conditional/costed/counter-bearing RULE 103.6a battlefield permission
and Buried Ogre's graveyard-destination RULE 103.6 permission
(`catalogue.opening_hand.pregame_setup_permission`, +2 cards).
"53": saved-deck-priority batch (2026-08-04) — cross-referenced every
saved deck's card list against the parser gate and closed the five
highest-yield SOLO-blocker templates found there: the untargeted mass
"destroy/exile all X [with a filter]" board wipe (`catalogue.handlers`'
`destroy_all`/`destroy_all_no_regen`/`exile_all`, widening
`effects._MASS_DESTROY_SELECTORS` with `"all_lands"`); "[<type> [and
<type>]] spells you cast cost {N} less/more to cast"
(`static_handlers._SPELL_COST_TAX_YOU_CAST_RE`, widening
`continuous._spell_type_matches` to OR a list — and fixing a latent
`_CARD_TYPE_ATTRS` gap where "instant"/"sorcery"/"battle" were never
matchable by `_has_card_type` at all, unnoticed because every prior
caller only ever needed the five permanent-type words); "whenever you
cast a/an <type> spell, <effect>" (`segmenter._CAST_SPELL_TRIGGER_RE`, a
new trigger-condition recognizer riding the pre-existing `SPELL_CAST`
event and `effect_binder`'s `spell_card_types` predicate); "whenever ~
or another creature dies, <effect>" (Blood Artist-shaped,
`segmenter._SELF_OR_GROUP_SUBJECT_RE`, the main-type sibling of the
existing subtype-only `_SELF_OR_GROUP_SUBTYPE_RE`); and "Choose a
Background" as a bare RULE 702.124 FLAG keyword (`catalogue.keywords`,
inert in-game like Partner — see BACKLOG.md's DB-3 for the deckbuilding
half). +107 cards, 0 regressions (`Done_Backend.md`).
"54": second saved-deck-priority batch (2026-08-05) — five more
templates off the same ranking: "whenever you gain life, <effect>"
(`segmenter`'s `_PLAYER_TRIGGER_CONDITIONS`, riding the pre-existing
`EventType.LIFE_GAINED`); a general N-way "target artifact, enchantment
[, or land]" sibling of the existing 2-way `TARGET` row
(`subgrammars._TARGET_ROWS`); "commander creatures you own have
'<ability>'" (`continuous`'s new `commander_creatures_you_own` ownership
selector + a dedicated `static_handlers` recognizer — also fixed a latent
`TypeError: unhashable type: 'list'` crash in `_quoted_ability_grant_
effects` on a compound-event inner trigger); "whenever ~ attacks, it gets
+N/+N until end of turn" (`catalogue.handlers`'s new `self_subject_only`
pump row, the bare-pronoun sibling of the existing `~ gets …` one); and
"prevent the next N damage that would be dealt to any target this turn"
(the plain single-target sibling of the already-shipped divided-
prevention row). +282 cards (cumulative with v53), 0 regressions
(`Done_Backend.md`).
"55": named (non-P/T) counter kinds for the plain "put a `<kind>`
counter on X" shape (RULE 122.1) — `AddCountersEffect.kind` was already
a free string; only "spore" recognition was missing
(Deathspore Thallid/Elvish Farmer/Feral Thallid-shaped,
`catalogue.handlers._add_named_counter`). +13 cards, 0 regressions.
"56": deck-first audit batch (2026-08-05) — "Investigate" (RULE 701.19a,
an alias onto the already-shipped Clue token, 87+ cards, the case study
that motivated PARSER_LONG_TAIL.md's basic-vs-set-specific split) plus
the "Hobbits" saved deck's own set (Tales of Middle-earth): "The Ring
tempts you" as a resolve-time effect (aliasing the already-existing
`TheRingTemptsYouEffect`) and — new engine primitive —
`EventType.RING_TEMPTED`, fired by `RulesEngine.the_ring_tempts_you`
once the Ring-bearer choice settles, for "whenever the Ring tempts you,
`<effect>`" triggers (previously unfireable regardless of parser work,
since no event existed at all); "burden" joins `_NAMED_COUNTER_KINDS`
(The One Ring). +354 cards cumulative with v55, 0 regressions.
"57": closes the "Hobbits" deck's own commander, Frodo, Adventurous
Hobbit // Frodo, Sauron's Bane — three new small condition primitives in
`effects.ConditionalEffect._condition_holds` (generalized from an
if/elif chain, exactly one key ever set, to an AND-fold over every key
present — Frodo's own second clause is the first card needing two
conditions together, backward compatible since every existing dict
still carries one key): `GameState.life_gained_this_turn` (a new
per-turn tracker, RULE 119.3), `"is_ring_bearer"` (RULE 701.52a — also
closes "if you chose a creature other than ~ as your Ring-bearer" on
Aragorn, Company Leader/Faramir, Field Commander/Galadriel of
Lothlórien/Gandalf, Friend of the Shire, though each still has an
unrelated second unclaimed clause of its own), and
`"ring_tempted_at_least"` (RULE 701.51b, `Player.ring_level`
threshold). +365 cards cumulative with v56, 0 regressions.
"58": "make the Hobbits/Wyleth Equip decks playable" batch (2026-08-05) —
the "reveal land" cycle (RULE 614.1's optional interactive sibling to
`unless_types`'s deterministic check lands — new `land_tap_condition`
kind `reveal_types` + a `land_tapped_reveal` `pending_choice`); the
"whenever you gain life, <effect>" *dynamic*-amount family ("that
much"/"that many", `LoseLifeEffect`/`AddCountersEffect`/`PumpEffect.
amount_from_trigger_event` — plus fixing a latent mis-model risk where
the new selfref row could have misread a bare "it" under a *group*-
subject trigger as the source, `EffectHandler.self_subject_only` now
gates it correctly); `LIFE_GAINED` joining `STEP_BEGIN` as a second
player-subject *grantable* trigger event (`continuous.
_PLAYER_SUBJECT_GRANTED_EVENTS`) for "equipped/enchanted creature has
'whenever you gain life, …'"; `AttachEffect`'s `target_kind="created"`
and `DestroyEffect.exclude_created` (RULE 608.2's "the tokens" referent,
`GameContext.created_objects`, on the attaching/excluding side); a new
"whenever you sacrifice a Food/Clue/Treasure, <effect>" trigger family
(`EventType.SACRIFICE` gaining a `subtypes` payload, mirroring DIES);
"if you don't control a Food/Clue/Treasure, <effect>" as a new
`ConditionalEffect` key; a mass-destroy `min_power`/`max_power` filter
(Dusk // Dawn/Elspeth, Sun's Champion) alongside the pre-existing mana-
value/toughness ones; and a `without_card_type` qualifier on creature
target/blocking filters ("target **nonartifact** creature", Go for the
Throat-shaped). Also fixed a real coverage-badge bug, unrelated to any
of the above: `card_registry.is_registered` lacked `specs_for`'s own
DFC "//" front-face fallback, so an already-fully-bound split/DFC card
registered under its front face alone (Halvar, God of Battle // Sword
of the Realms) was wrongly reported UNMODELED. The rest of this batch's
~30 cards were hand-authored in `card_catalogue` (several new
general primitives along the way: `AddCountersEffect.x_multiplier`,
`ConditionalEffect`'s `source_x_paid_at_least`/
`creatures_died_this_turn_at_least`, `LoseLifeEffect.
amount_from_life_gained_this_turn`/`amount_from_burden_counters_on_self`,
`costs.ActivationCost.sacrifice_count`, `continuous.
activation_cost_reduction_for`'s subtype-scoped branch, and the
`legendary_creatures_you_control`/`attacking_creatures` `affects`
selectors) — see `Done_Backend.md` for the full per-card list and each
one's documented simplification. +18 cards to measured parser coverage
(the rest were hand-authored, which this ledger doesn't count), 0
regressions.

Batch 59 (2026-08-05, "make two decks fully playable"): a deck-first
audit of the "Keywords Showcase" and "Eliferate" saved decks surfaced a
long tail of genuine engine/parser gaps, closed in priority order by
real yield rather than by card. New primitives, each reused well past
its originating card: RULE 702.90/91 **Infect/Wither** damage
conversion (`combat.has_infect`/`has_wither`, `deal_damage`'s poison/
-1-1-counter substitution — a pure keyword-recognition gap before this,
zero behavior); RULE 702.33b's **kicked override** conditional
("deals N, if kicked deals M *instead*" — `DealDamageEffect.
amount_if_kicked`/`CopyPermanentEffect.count_if_kicked`, distinct from
the additive shape already shipped); RULE 615's **unscoped Fog** shield
(`PreventAllCombatDamageEffect`, +36 cards on one template); RULE
707's bare **copy_permanent** oracle recognition (previously hand-
authored only); RULE 119/701.8's **hand-disruption discard** (Duress/
Thoughtseize-shaped, `RevealHandChooseDiscardEffect` reusing
`_request_choose_objects`'s existing chooser, +63-card family);
`RulesEngine.blink`'s **``controller``** param (Restoration Angel's
"return under *your* control", not the owner's) — which also surfaced
a real latent bug: `creature_you_control`'s `legal_targets` branch
never consulted `creature_filter` at all; a **normalize fold** for
"Until end of turn, `<body>`." → the far more common trailing form
(+124-card upper bound); `without_color`/`without_card_type`/
`without_subtype`/`"attacking"` **negative/compound target filters**
(Doom Blade's "nonblack", Restoration Angel's "non-Angel", Gnarlroot
Trapper's "attacking Elf"); targeted **draws**
("target player draws a card" had been silently making the source's
*controller* draw instead); RULE 702.28c's **Cycling trigger**
(`EventType.CYCLED`, `ActivationCost.is_cycling`, a graveyard-scoped
trigger scan mirroring the existing dies-from-graveyard one — "When you
cycle this card" had no event to watch at all, +37-card template) with
its own **{X} preservation** (`GameObject.cycling_x_paid`, mirroring
Kicker's `kicker_x_paid`); a **card-type-excluding spell-cast trigger**
("whenever you cast a *non*creature spell" — the positive form existed,
the negation didn't, +92-card template) and its **creature-subtype**
sibling ("…an Elf spell" — `spell_subtype_any` was already a real
predicate, just never reachable from oracle text, +181-card template
upper bound); RULE 118.3's **pay_cost_then** oracle recognition ("you
may pay `<cost>`. If you do, `<effect>`." — the primitive was
hand-authored-only, +21-card template) with `_peel_optional`'s
existing energy-only double-optional guard widened to any mana cost;
three **dynamic-magnitude token/pump** shapes read live off the board
or the firing event rather than a fixed int
(`CreateTokenEffect.count_from_trigger_event`/Lathril's "create that
many", `PumpEffect.amount_from_count_selector`/Craterhoof Behemoth's
"+X/+X where X is the number of creatures you control",
`PumpEffect.per_recipient_controller_counter`/Phyresis Outbreak's
per-recipient poison scaling); and several narrow selector/filter
widenings reused by multiple cards each (`creatures_you_control_of_
type_<X>` reaching `group_selector_objects` not just `count_selector`,
`permanents_you_control`/`other_creatures_you_control` reaching
`PumpEffect`/`TapEffect`'s own selector — the latter missing ``src=``
entirely, a second latent bug). +239 cards to measured parser coverage,
0 regressions (`scripts/parser_probe.py diff`), full pytest suite green
throughout. See `Done_Backend.md` for the per-family narrative.

Batch 61 (2026-08-10, MEC-12 third pass — the seven cEDH decks): a
mana-ability coverage-*classification* fix (Bloom Tender's "for each
color among permanents you control, add one mana of that color" was
already fully behavioral via `game/mana_abilities.py`'s ENG-27 selector,
just never credited by the gate's mana-ability claim check, which only
recognized a line starting with the literal word "add");
oracle-text recognition of three RULE 118.7/601.2f cost-reduction
shapes the engine already had params for but no parser handler ever
claimed — colour-scoped "`<Color>` spells you cast cost `<N>`
more/less to cast" (the Medallion cycle/Grand Arbiter Augustin IV),
"Spells your opponents cast cost `<N>` more/less to cast" (new
`affects="opponents_spells"` branch), and "Activated abilities of
`<type>` you control cost `<N>` less to activate[, floor]" (new
`card_type` group scope on `continuous.activation_cost_reduction_for`,
next to the existing `subtype` one); "[you may c]ast spells this turn
as though they had flash" (Emergence Zone — the effect already shipped
as `GrantFlashUntilEndOfTurnEffect`, hand-authored-only until now); and
a `free_cast_condition` board-count kind, `opponent_spells_cast_this_
turn_at_least` (Mindbreak Trap's "if an opponent cast three or more
spells this turn, you may pay `{0}` rather than pay this spell's mana
cost" — RULE 601.2f's free-cast family, previously boolean-conditions
only). +6 cards to measured parser coverage this pass (Bloom Tender,
Grand Arbiter Augustin IV, Training Grounds, Emergence Zone — Otawara/
Smothering Tithe are hand-authored, which this ledger doesn't count),
0 regressions, full pytest suite green throughout. See
`Done_Backend.md` for the full narrative.

Batch 62 (2026-08-11, MEC-12 fourth pass — the *rest* of the seven cEDH
decks, not just the high-frequency remainder): RULE 603.1's **untyped
player-subject cast trigger** ("whenever you/an opponent/a player casts
a spell[, `<effect>`]", optionally "with mana value N or less" —
`_CAST_SPELL_TRIGGER_PLAIN_RE`/`_CAST_SPELL_TRIGGER_MV_RE`) alongside a
new `DealDamageEffect` `"event_player"` selector ("~ deals N damage to
**that player**" — the caster, read off the firing `SPELL_CAST` event
via the same `_event_player` helper `PayCostThenEffect`'s
`payer="event_player"` already uses) — Spellshock/Eidolon of the Great
Revel/Pyrostatic Pillar-shaped punishers, no new engine primitive for
the trigger condition itself since `effect_binder`'s `{"subject":
"group", "controller": ...}` scoping already handles any player-keyed
event (proven by Smothering Tithe's `DRAW`-event use last batch);
`_EXILE_TOP_PLAY_RE` (impulsive draw, RULE 601.3b) widened to the
*leading*-duration word order real cards actually print ("Until the end
of your next turn, you may play those cards." — Light Up the Stage's
own text, not the trailing form the row was first written against),
"that card"/"those cards" pronouns, a singular "the top card", and
`count_or_x_of` for "the top x cards" (Commune with Lava) —
`ImpulsiveDrawEffect` itself was already fully built (Light Up the
Stage was its hand-authored namesake), this was purely a missing
recognizer; "search your library for a `<colour>` `<type>` card" (colour
dropped, not modeled as its own filter) plus "equipment" added to the
searchable-subtype vocabulary (`_type_matches`'s plain type-line
substring check already supports any subtype, same reason "Forest"/
"Island" work) — Merchant Scroll/Magus of the Order/Shadow-Rite Priest/
Steelshaper's Gift/Honored Knight-Captain/Steelshaper Apprentice, and a
regex-precedence bug caught along the way (`(?:white|...|green\s+)?`
bound `\s+` to only the last alternative, so only "green X" matched by
accident). +~28 cards to measured parser coverage this pass, 0
regressions, full pytest suite green throughout. See `Done_Backend.md`
for the full narrative, including this batch's hand-authored cards
(Imperial Recruiter/Recruiter of the Guard on two new `card_query`
criteria keys, Wheel of Fortune, Ruination), which this ledger doesn't
count.
MEC-18/MEC-19 (2026-08-11): MEC-18 generalized `pay_cost_then`'s oracle
recognition from two hardcoded shapes to the whole RULE 603.5 "you may
<sacrifice/discard/pay-mana/pay-life>. When you do, <effect>." family
(`catalogue.handlers._pay_cost_then_general`, `segmenter._PAY_ENERGY_
THEN_PEEL_GUARD_RE` widened alongside it so the "you may" isn't eaten by
the generic optional-ability peel first). MEC-19 built `EventType.
BECOMES_TARGET` (RULE 115/601.2c never reached the event bus before —
`RulesEngine.check_ward` is now the general "targets finalized" choke
point, still doing ward's own unchanged direct check alongside it) plus
`CounterUnlessPayEffect`/`counter_unless_pay` (a thin adapter onto
`resolve_ward_effect` for the un-keyworded-Ward-shaped "counter it
unless that player pays `<cost>`" cycle) and a new `caster_relation`
trigger predicate for "an opponent controls"/"you control". Both
PARSER_VERSION bumps land together since MEC-19's own testing turned up
real MEC-18-adjacent cost-clause fixes in the same session. See
`Done_Backend.md` for the full narrative.
MEC-20 (2026-08-11): RULE 601.2f "Expertise" cycle — "you may cast a
spell with mana value N/X or less from your hand without paying its
mana cost[, where x is the number of attacking creatures]"
(`catalogue.handlers._free_cast_from_hand`, `effects.
FreeCastFromHandEffect`), plus "veil of time" added to `normalize`'s
RULE 207.2c ability-word whitelist (Epistolary Librarian).
MEC-24 (2026-08-11): "target instant or sorcery card in your graveyard
gains flashback [`<cost>`] until end of turn[. The flashback cost is
equal to its mana cost.]" (Recoup/Snapcaster Mage/Slickshot Lockpicker/
Sphinx of Forgotten Lore/Katilda and Lier-shaped) —
`catalogue.handlers._grant_flashback_target`/`effects.
GrantFlashbackToTargetEffect`, a per-graveyard-card marker
(`GameState.temp_flashback_grants`) rather than the untargeted "each
instant and sorcery card" grant (`grant_graveyard_cast_permission_
this_turn`) already claims. `_GRAVEYARD_TYPE_WORD` also gained a bare
"sorcery" alternative (Recoup's own "target **sorcery** card") alongside
a matching `targeting._GRAVEYARD_TYPE_FILTERS["sorcery"]` entry.

71: MEC-12 seventh pass (2026-08-11) — the untap-cap family widened past
lands-only (Static Orb/Winter Moon), Meekstone's group-scoped `no_untap`,
a generic RULE 115.4 "change the target" handler (Deflection/Shunt/
Swerve/Willbender/Bolt Bend/Redirect Lightning), "you control a creature
with power N or greater" as a `control_count` condition, a spell's own
"this spell costs {N} less to cast if/for each…" now reaching
`static_effect_specs` for instants/sorceries too (not just permanents),
and "your opponents can't cast spells during your turn." as a
`cast_prohibition` row (Voice of Victory/Dragonlord Dromoka).

72: MEC-12 eighth pass (2026-08-11) — Back to Basics's unconditional
nonbasic-land `no_untap` sibling to the untap-cap family; `Return
FromGraveyardEffect`/`destroy_mv`'s shared `TargetSpec.max_mana_value`
offer-time cap extended to the graveyard-recursion family (Auriok
Salvagers, cache-wide Sun Titan/Unearth/Teshar); a new
`permanent_you_dont_control` target kind (Assassin's Trophy/Teferi Hero
of Dominaria/Kiora the Crashing Wave) plus `SearchLibraryEffect`'s
`player="previous_target_controller"` sentinel for "its controller may
search…" (also closing Geomancer's Gambit/Ghost Quarter).

73: MEC-12 ninth pass (2026-08-11) — `PhaseOutEffect.previous_subject`
for "It phases out." as a previous-clause pronoun (Slip Out the Back),
and RULE 118.9's pitch alt_cost family's first oracle-text route
(`segmenter._ALT_COST_EXILE_HAND_COLOR_RE` — Snapback/Pyrokinesis/Unmask,
previously only reachable via one-at-a-time hand-authoring).
84 (2026-08-12): "You may look at the top card of your library any
time." (Sphinx of Jwar Isle/Fblthp, Lost on the Range/Glowcap Lantern/
Iron Lad, Diverging Destiny/Vesuvan Drifter-shaped — ~57 real cards) now
emits a real `top_library_permission {"look": True}` spec
(`catalogue.static_handlers._LOOK_AT_TOP_ANY_TIME_RE`) instead of being
claimed as a no-op line — that no-op treatment (still correct for
`_PLAY_WITH_TOP_REVEALED_RE`'s always-paired-with-a-play/cast-grant
sibling) turned out to be a real gap for the standalone case: `game/
top_library.py`'s `may_look_at_top_of_library`/`GameEngine` view redaction
(`services/game_session.py`'s ``top_library_visible``) already fully
supported a look-only grant, it just never received one from oracle text.
No coverage-count change (all 57 were already MODELED) — this is a
behavioral reclassification, not a new-coverage bump, hence the version
bump on its own rather than folded into a batch with new coverage.

85 (2026-08-12): PAR-18/PAR-19 closed. PAR-18: `CopyPermanentEffect.
referent="previous"` (`_copy_permanent_previous`) for "exile up to 1
target creature card from a graveyard. Create a token that's a copy of
that card" (Ardyn/Anikthea-shaped — the antecedent an earlier clause's
own RULE 115 target, `GameContext.previous_targets`, not the ability's
source), `_EXILE_FROM_GRAVEYARD_RE` widened to accept "up to N", and
`_parse_copy_except_tail` generalizing the bare/not_legendary/add_types
"except" rows into one combinable, fail-closed-per-piece grammar
(Dedicated Dollmaker-shaped 2+-modifier clauses). PAR-19: the alt-cost
pitch family's counted (`exile_hand_card_color_count` — Soul Spike/
Sunscour), `not_your_turn`-gated (Force of Virtue), pay-life-combined
(Contagion), and discard-zone (`discard_land_type` — the Abolish/
Flameshot/Outbreak/Snag basic-land cycle) shapes; and RULE 605.3a's
*subtractive* direction (`ManaPool.pool_by_source`/`require_source_
kind`, `game/mana_abilities.mana_source_kind_for` — "spend only mana
produced by Treasures/basic lands/creatures", Security Rhox/Imperiosaur/
Myr Superion), the primitive PAR-19 had previously confirmed-and-
deferred as genuinely new before this pass built it.

86 (2026-08-12): MEC-27/MEC-28 closed. MEC-27: `subgrammars.DEVOTION`'s
qualifier grammar — "creatures you control with power N or less/
greater" and generalized "tapped `<type>`[ and/or `<type>`] you
control" — plus the draw/gain-life/lose-life verb families (`DrawCard
Effect.amount_from_count_selector`, six new devotion-amount handler
rows incl. the "each opponent loses X and you gain X" drain combo); en
route, found and fixed a pre-existing bug where "Bobbleheads"/"Shrines"
(artifact/enchantment subtypes) were silently guessed as creature
subtypes by the `count_subtype` catch-all (`_COUNT_PHRASE_NONCREATURE_
SUBTYPE_WORDS` denylist; Charisma/Strength Bobblehead's own counter/
token abilities had always resolved to 0). MEC-28: `group_subject`/
`previous_selector` threaded through `parse_effect_body`/`match_clause`
(Finest Hour's "that creature", Karlach, Fury of Avernus's "They gain
`<keyword>`"), RULE 506.4's bare "whenever you attack" trigger
(`PLAYER_ATTACKED`), `_EXTRA_COMBAT_PHASE_RE`'s subject-first word
order (A-Raiyuu/Raiyuu, Storm's Edge — whose own stale hand-authored
catalogue entry, predating the extra-combat-phase primitive, was
deleted in favor of the now-complete parser), and the "For Mirrodin!"
ability word's reminder-text-only rules text (`gate._expand_ability_
word_reminders`, promoted before `normalize` strips parentheticals).
MEC-29: `_ANTHEM_RE`/`_GRANT_RE`/`_QUOTED_GRANT_RE`'s new
`_ARTIFACT_SUBTYPES`/`_vehicle_scope_params` fallback — a bare
"Vehicles [you control]" scope no longer silently mis-parses as a
creature-subtype anthem (`catalogue/static_handlers.py`); Balthier and
Fran and Tifa, Martial Artist themselves are hand-authored (RULE 702.122
Crew and the "one or more creatures … deal combat damage" aggregate
quantifier are both singleton phrasings, not new grammar rows), but the
anthem fix is a real classification change on its own.
ENG-30: RULE 601.2c's "N or M target X" range (`targeting.TargetSpec.
count_max`) — `_MULTI_TARGET_QUANTIFIER`'s new range alternative
(`catalogue/handlers.py`) reclassifies every "1 or 2 target X" clause
that used to fall through unclaimed (tap/return/return-from-graveyard/
distribute-counters/damage[-divided/-each]/pump, both P/T and
keyword-only, plus a `previous_subject` pump pronoun sibling and a
`nonland_permanent` multi-target row); also fixed a dormant bug found
alongside it — "up to two target creatures…" pump clauses (Dauntless
Onslaught-shaped, unrelated to the range shape) were silently only ever
offering one target, since the handler set a "count" key the "pump"
`EffectRegistry` factory never read.
MEC-31: RULE 702.172a Spree's own block grammar (`catalogue/modal.
split_spree_block` — a "spree" header line, its reminder text already
gone by the time `normalize` is done, followed by 2+ "+ <cost> — <body>"
mode lines) reaches `AbilitySpec.modes["mode_costs"]`, the per-mode-cost
sibling of RULE 700.2's uniformly-priced "choose N or more" block.
MEC-40: `_destroy_mv`/`_MASS_DESTROY_NOUNS`/`_MASS_DESTROY_NOUNS_
SINGULAR` widened with "nonland_permanent" (Abrupt Decay/Culling
Ritual-shaped, a plain oversight — the kind already honoured
`max_mana_value`); `segmenter._COST_LOOKS_REAL` widened to recognize
"exile a/an <type> you control" as a real activation cost (Food Chain's
own mana ability, the battlefield-zone sibling of the existing hand-zone
"exile this card from your hand" cost sniff).
RULE 701.47/48 Amass: a first parser handler for "amass <Type> N"/"amass
N" (`catalogue/handlers.py`'s new `amass`/`amass_untyped` rows), reaching
the already-shipped `game/effects/core.py` `AmassEffect` (proven only via the
hand-authored Orcish Bowmasters entry until now) from real oracle text
for the first time. Digit-only counts — `EffectRegistry.register("amass",
...)` forces `int(...)` at bind time, so a literal "x" sentinel (Assault
on Osgiliath/Barad-dûr) isn't safe to emit yet; the "its controller
amasses..." third-person form (Azog, Moria's Ruin) and every "amass...,
where X is..."-scaled count are left unclaimed too, real remaining work.
+33 real cards (parser_probe.py diff, full cache, 0 regressed).
"98": RULE 702.184a/722 Station — a third "striated text box" card
structure alongside Leveler/Class (`catalogue/station.py`'s
`split_station_blocks`/`station_creature_threshold`, a new `is_station`
dispatch branch here). The reminder line's own real activated ability is
bound off Scryfall's `keywords: ["Station"]` entry directly
(`effect_binder._station_activated_ability`, mirroring Crew/Saddle's
PAR-9/MEC-40-shaped fix), not emitted by this module; this only splits
the "N+ |" bracket structure and reuses Leveler/Class's own
`min_level`/`level_counter` gate mechanism (confirmed generic — pointed
at ``"charge"`` counters) for RULE 722.2a's cumulative per-bracket
grants plus RULE 722.2b's "becomes a creature at N+" static (read from
the reminder line's own trailing sentence in **raw**, pre-normalize
text — the P/T box a real bracket prints turns out not to survive into
Scryfall's `oracle_text` at all). Also fixed a real, previously-dormant
cache-wide bug this surfaced: `services/scryfall_client.py`'s
`vehicle_power`/`vehicle_toughness` capture only ever checked for
"Vehicle" in the type line, so every Station Spacecraft's own printed
P/T (needed the instant it becomes a creature) was silently dropped —
the same shape MEC-29 already fixed once for Vehicle/Crew.
"99": `normalize._strip_unregistered_keyword_labels` — generalizes
`_ABILITY_WORD_RE`'s fixed 7-word evergreen list to any RULE 207.2c-
shaped "Name — <effect>" label, driven by the card's own raw Scryfall
`keywords` array rather than a hand-maintained whitelist: any listed
string that isn't a registered real RULE 701/702 keyword (checked
against `catalogue.keywords.KEYWORDS`) is stripped wherever it appears
as a line-leading label, since RULE 207.2c guarantees the label itself
never changes what follows. Closes both a real gap in the fixed
evergreen list itself (Threshold/Domain/Raid/Heroic/Metalcraft/
Magecraft/Morbid/Imprint/Converge/Alliance/Corrupted/Ferocious/
Hellbent/Strive/Coven/… — 415 distinct real ability-word/templated-
keyword strings found used this way cache-wide) and, the open-ended
majority of the win, the one-off *flavor* labels Universes Beyond sets
mint per legendary character (Final Fantasy/Marvel/Warhammer 40K/
Doctor Who/Fallout — "10,000 Needles", "Omnislash", "Tunnel Snakes
Rule!", …) that can never be enumerated by a fixed list at all.
+1,449 cards print this shape cache-wide (1,349 previously UNMODELED
solely because of the unstripped label — verified via re-parse, not
the raw count).
"100": PAR-27 — `segmenter.is_keyword_line` now recognises keyword-only
lines whose own parameter contains commas, which the token-by-token
comma split could never see: a compound keyword cost ("Flashback—{1}{U},
Pay 3 life.", "Recover—Pay half your life, rounded up."), a comma-listed
Protection-from / Hexproof-from / Enchant restriction, a variable-N
NUMBER keyword ("Firebending X, where X is …"), and the labelled
"Companion — <deckbuilding restriction>" (inert, like bare Partner). Plus
`_is_keyword_token` now accepts the multi-word landwalk variants
("legendary landwalk", "snow forestwalk") and "<type> offering". Pure
recognition — no new/changed `AbilitySpec`; the specs still come from
`parse_keywords` off Scryfall's `keywords` array. Findings from a
full-cache audit of all 195 registered keywords.
"101": PAR-28 — the "Keyword — [ability]" families (Boast RULE 702.142,
Exhaust RULE 702.177, Power-up, Forecast RULE 702.57, Solved RULE
702.169/719, Max Speed RULE 702.178) now parse to a real activated /
triggered / static ability with the keyword's fixed restriction folded
on (`segmenter._segment_keyword_labeled_ability`): Boast's attacked-this-
turn + once-per-turn gate, Exhaust/Power-up's once-per-game cap,
Forecast's from-hand + upkeep-only + once-per-turn, and a
`source_solved`/`your_speed_is_max` condition for Solved/Max Speed on
whichever shape the body is. Also: RULE 720.3a "To solve — [Condition]"
as an end-step trigger (only the `static_conditions`-mapped conditions),
"this Case" folded to `~` in `normalize`, and `_KEYWORD_TOKEN_RE`'s `\b`
→ `(?![a-z0-9])` so "Start Your Engines!"/"For Mirrodin!" keyword lines
(trailing `!`) are recognised.
"102": PAR-23 — `keywords._resolve` now maps Scryfall's full "Affinity
for <quality>" keyword-array name onto the generic `affinity` row (the
same "one Scryfall name per variant" shape as the walk/cycling
families), so `parse_keywords` emits its `{name, quality}` spec at last;
`game/effect_binder` turns that into the real RULE 702.41 cost-reduction
static. Recognition-neutral for the gate (the keyword *line* was already
claimed by `is_keyword_line`) — the bump is for the new emitted spec.
"104": PAR-21 - RULE 701 keyword-action audit. A first parser handler
for RULE 701.50 Connive (`catalogue/handlers.py`'s `connive_self_named`
/ `connive_self_pronoun` rows) reaching the already-shipped `game/
effects.py` `ConniveEffect` (proven only via the hand-authored Ledger
Shredder entry until now). Only the two source-is-subject phrasings are
claimed - "~ connives" and a self-subject trigger's "it/he/she
connives"; a pronoun bound to an earlier clause's target, "connive N"
(RULE 701.50d) and "connives x" stay UNMODELED (the effect has no
target and no count parameter). Same shape for RULE 701.57 Discover
(`discover` row): literal `discover <n>` -> the shipped `effects.
DiscoverEffect` (Cascade's sibling); "discover X, where X is <selector>"
stays UNMODELED. +30 real cards total (parser_probe.py diff, full cache,
0 regressed). The audit's other findings - the RULE 701 keyword actions
with no handler at all (Explore, Populate, Detain, Bolster/Support,
Vote, Clash, Learn, Incubate, Suspect, Forage, Collect Evidence, the
Avatar bending quartet, ...) - are filed as PAR-29 in `BACKLOG.md`,
each needing a new engine primitive first.
"105": PAR-20 follow-up (1) - RULE 604.3's "~'s power and toughness are
each equal to the number of <X>." characteristic-defining P/T gets its
first oracle-text handler (`catalogue/static_handlers._PT_CDA_RE` ->
`pt_cda` static, `continuous.recompute`'s layer-7a pass, hand-authored
only since the Ashaya batch). `<X>` matched against a fixed whitelist of
phrases that already have a `continuous.count_selector` (plus a new
`cards_in_your_hand` selector): "cards in your hand" / "lands you
control" / "cards in your graveyard" / "creatures you control". Any
other quantity phrase fails closed. +20 real cards (parser_probe.py
diff, full cache, 0 regressed).
"106": PAR-29 - RULE 701.44 Explore, a new engine primitive
(`RulesEngine.explore` / `effects.ExploreEffect` / `EventType.EXPLORED`
/ the `explore_bin` "may put the revealed card in your graveyard"
choice) with its oracle handlers: "~ explores" / self-subject-trigger
"it/he/she explores" / previous-clause "that creature explores" /
"target creature [you control] explores" (`catalogue/handlers.py`,
same three subject shapes as `_goad`/`_connive`). "explores, then it
explores again" (Defossilize) and mass "each Merfolk you control
explores" stay UNMODELED. +22 real cards (parser_probe.py diff, full
cache, 0 regressed).
"107": PAR-29 - RULE 701.36 Populate, a new engine primitive
(`RulesEngine.populate` / `effects.PopulateEffect`, on the existing
`copy_permanent` token-copy path) with its `populate` `pending_choice`
(which creature token to copy when you control more than one) and a
single oracle handler for the bare word "populate" (`catalogue/
handlers.py`). "Populate X times" (Full Flowering) stays UNMODELED - a
dynamic repeat count PopulateEffect can't take yet, and ~9 more cards
whose "populate" clause is real but that carry a second unmodeled
clause (Determined Iteration's "the token ... gains haste", Ghired's
attack trigger, ...) stay UNMODELED too. +14 real cards net
(parser_probe.py, full cache, 0 regressed - a bare-word fullmatch
handler cannot over-match).
"108": PAR-29 - RULE 701.39 Bolster + RULE 701.41 Support, the +1/+1
keyword-action pair. Bolster is a new primitive (`RulesEngine.bolster`
/ `effects.BolsterEffect` + a `bolster` tie-break `pending_choice` for
RULE 701.39a's "if two or more creatures are tied for least
toughness"); Support needs no effect of its own - "support N" is a
parser alias onto the existing `add_counters` "up to N target
creatures" multi-target spec (RULE 701.41c's self-exclusion falls out
of `targeting`'s plain "creature" kind). Both literal-N only ("bolster
X" / "support X" dynamic amounts stay UNMODELED, fail-closed); the
`when ~ enters, <kw> N` and `<cost>: <kw> N` wrappers are free from the
existing trigger/activated-ability grammar.
"109": PAR-29 - RULE 701.60 Suspect (Murders at Karlov Manor), a new
designation like goad: `GameObject.is_suspected` + `RulesEngine.suspect`
/ `remove_suspected` + `effects.SuspectEffect` / `RemoveSuspectedEffect`.
RULE 701.60b's menace + can't-block are read off the flag at combat time
(`combat.is_suspected`, `has_menace`, `combat_mixin._can_block`), not the
layer engine. Handlers: "suspect it" (self / previous-clause), "suspect
enchanted creature" (Aura host), "suspect [up to N] target creature[ an
opponent controls]", and "all suspected creatures are no longer
suspected" (Absolving Lammasu). Conditional "if it's suspected, ..."
clauses, "can't become suspected" statics, "suspected creatures you
control" selectors and two-colour token bodies stay UNMODELED.
"110": PAR-29 - RULE 701.35 Detain (Return to Ravnica), a designation
like goad/suspect: `GameObject.detained_by` (per-detainer set, expiring
"until your next turn" via the same `begin_turn` sweep goad uses) +
`RulesEngine.detain` + `effects.DetainEffect` + `EventType.DETAINED`.
RULE 701.35b's three consequences (can't attack, can't block, activated
abilities can't be activated) are enforced in `_can_attack` /
`can_block` / `can_activate` via `combat.is_detained`. Handlers: "detain
[up to one] target creature/nonland permanent an opponent controls" and
"detain up to two/three target creatures/nonland permanents your
opponents control". "detain each nonland permanent ... with mana value N
or less" (Lavinia) and a "with backup or vehicle" filter stay UNMODELED.
Also adds a `target nonland permanent an opponent controls` TARGET row.
"111": PAR-29 - "Blight N" (Bloomburrow: "put N -1/-1 counters on a
creature you control"), the negative sibling of Bolster:
`RulesEngine.blight` + a `blight` "which creature" `pending_choice` +
`effects.BlightEffect`. Handler covers only the standalone-verb form
("whenever ~ attacks, blight 1"). The cost forms ("{cost}, Blight N:
<effect>", "as an additional cost ... blight N") and the "you may blight
N. If you do, <effect>" wrapper stay UNMODELED - they need
`ActivationCost`/cast-cost integration, tracked in BACKLOG. "blight X"
(dynamic amount) also stays UNMODELED, fail-closed.
"112": PAR-29 - RULE 701.63 "Endure N" (Bloomburrow): the permanent's
controller either puts N +1/+1 counters on it or creates an N/N white
Spirit creature token. `RulesEngine.endure` + a modal `endure`
`pending_choice` (`_resume_endure`) + `effects.EndureEffect`
(self / previous / target subject shapes, mirroring `explore`). The
"you may pay {cost}. If you do, it endures N" wrapper (Descendant of
Storms) stays UNMODELED - a separate pay-cost-then build. Literal N
only ("endures X" fails closed).
"113": PAR-29 - RULE 701.70 "Recruit" (Tales of Middle-earth): draw a
card, then discard a card; if the discarded card was a nonland card,
create a 1/1 white Human Soldier creature token. `RulesEngine.recruit`
+ a `recruit` "which card to discard" `pending_choice` +
`effects.RecruitEffect` (bare "you"-subject). Connive's sibling but its
own primitive (token payoff, not a counter on a source). Bare-word
handler.
"114": PAR-29 "Parser-shaped only" residue, one batch closing seven items
at once (BACKLOG.md's PAR-29 entry): Connive widened with a `TargetSpec`/
previous-subject subject and RULE 701.50d's dynamic "connives X" (draw X,
discard X as one batch, not X separate 1-and-1 cycles); a standalone
`PumpEffect.self_multiplier` for RULE 701.10/11 "double"/"triple `<X>`'s
power and toughness"; RULE 701.10's "exchange control of X and Y"/
"exchange life totals" generalized from Gilded Drake/Oko/Soul Conduit's
three narrow shapes to the general self+target/two-explicit-target/N-
same-kind-target templates (`ExchangeControlEffect`/
`ExchangeLifeTotalsEffect`), plus a new `land_you_dont_control` target
kind; Populate's/Endure's dynamic "X times"/"endures X" riding the
existing plain `"x"` sentinel `RulesEngine._substitute_x` already
resolves on any effect's own amount/count attribute (Full Flowering/
Krumar Initiate); Bolster's dynamic "bolster X, where X is `<board
count>`" (`BolsterEffect.amount_from_count_selector`) and Support's
"support X" (`AddCountersEffect`'s target `count_selector`); Descendant
of Storms' "you may pay `<cost>`. If you do, it endures N." via
`pay_cost_then_general`'s recursive follow-up parse widened to pass
`self_subject=True`; and Deadly Complication's "target suspected
creature you control" (`combat.matches_object_filter`'s new
``is_suspected`` key). Two dormant bugs found and fixed along the way:
`AddCountersEffect.apply`'s multi-target branch didn't know about
`TargetSpec.count_selector` the way `GoadEffect` already did (silently
dropped every target past the first for a dynamic-count spec); connive's
original implementation would have repeated a full 1-draw/1-discard
cycle N times for "connives N" instead of RULE 701.50d's real
draw-N-discard-N-as-one-choice shape, caught before shipping by an
execute-level test. Agrus Kos's "if it's suspected, exile it. otherwise,
suspect it." (a genuine if/else effect primitive), Airtight Alibi's
"can't become suspected" (a new static-flag family), and Clandestine
Meddler's "whenever 1 or more suspected creatures you control attack"
(a designation-aware group trigger filter) are real new-primitive needs
this batch found but did not build - flagged in BACKLOG.md rather than
silently deferred.
"128": ENG-31 - parametric keyword *grants*. A grant of a keyword that
carries a number ("gains firebending N until end of turn" - Fire Nation
Palace; "creatures you control gain firebending N …" - Sozin's Comet; a
token "with firebending N" - Fire Nation Attacks) had no representation:
`pump`/`grant_keyword`/`create_token` all carried a flat `keywords:
[str]` list. Added a `{name, n}` shape those three effect/static
families accept alongside the flat list (`_split_keywords_with_
parametric`, `_GRANTABLE_PARAMETRIC_KEYWORDS` = firebending/annihilator/
afflict/bushido), stamped onto `GameObject._granted_parametric_keywords`
/ `temp_parametric_keywords` by `continuous._apply_layer_6_ability`, and
`effect_binder.parametric_keyword_triggered_abilities` re-synthesizes
the keyword's RULE 702-text triggered ability off the *granted* N every
recompute (the printed-keyword path already ran the same builders at
bind-on-load). +3 real cards (parser_probe diff, full cache, 0
regressed). Fire Nation Cadets / Fire Nation Occupation / Iroh stay
UNMODELED on unrelated grammar (a conditional-static "there's a lesson
card in your graveyard", a "cast a spell during an opponent's turn"
trigger, a "with a counter on it" group filter) - PAR-30.
"129": ENG-33 - villainous-choice / vote option-body primitives, three
general handlers that also unlock far beyond the villainous cards: (1)
"target player/opponent sacrifices [N] [nontoken] <what> [of their
choice]" (`_TARGET_PLAYER_EDICT_RE` -> `sacrifice` with the new
`SacrificeEffect.target_kind="player"` RULE 115 target - Diabolic /
Chainer's / Sudden Edict, ~13 SOLO); (2) an *uncapped* / "noncreature"
`free_cast_from_hand` (`FreeCastFromHandEffect.noncreature_only`, cap
now optional - Great Intelligence's Plan, Maelstrom Archangel, Yue the
Moon Spirit); (3) "you may put a <type> card from your hand onto the
battlefield" (`_PUT_FROM_HAND_RE` -> the existing
`PutFromHandOntoBattlefieldEffect` - Dr. Eggman, plus the whole Elvish
Piper / Quicksilver Amulet / Stoneforge Mystic / Growth Spiral /
Sakura-Tribe Scout family, +26). The 4th named primitive, "create a
token that's a copy of that card" (The Master), is PAR-18's existing
`CopyPermanentEffect(referent="previous")`; the remaining work is the
"except it's a 3/3 ..." modifier grammar + the graveyard-exile clause
that populates `previous_targets`, a 12-SOLO cluster left to PAR-30.
+45 cache cards (parser_probe diff, full cache, 0 regressed).
"131": ENG-32 — Waterbend (RULE 701.67). The activated `waterbend {N}:`
cost already parsed (the word is noise over a `{N}` mana cost, the
Convoke-style helper a documented simplification); this batch is the
*bodies* those cards were actually blocked on, all general primitives:
"~ / creatures you control ha[s|ve] base power and toughness N/M until
end of turn" (`_BASE_PT_UNTIL_EOT_RE` → a resolve-time layer-7b `pt_set`
via `grant_until`, with `{X}` resolved in `GrantUntilEffect.apply`);
bare "~ / target creature can't be blocked this turn"
(`_CANT_BE_BLOCKED_TURN_RE` → `UnblockableEffect`, new self mode);
"enchanted creature's owner shuffles it into their library"
(`ShuffleSelfIntoLibraryEffect.subject="attached_permanent"`). Plus the
*mandatory* "as an additional cost to cast this spell, waterbend {N}"
(`AbilitySpec.additional_cost` gains a `waterbend` key; `ActivationCost.
help_pay_kind`; the {N} generic folded into `casting_mixin.effective_
cast_cost`). +50 cache cards (the can't-be-blocked and base-P/T handlers
unlock large non-Waterbend families too — Slip Through Space, Infiltrate,
Biomass Mutation, …), 0 regressed. Still UNMODELED and tracked in PAR-30:
"waterbend {X}" additional cost (needs {X}-announcement plumbing), "you
may waterbend {N}" + "if the additional cost was paid" (a Kicker-shaped
optional-additional-cost feature), Ward—Waterbend, Exhaust + Waterbend,
the "whenever you waterbend/…" bending-verb trigger (Avatar Aang), and
cards blocked on unrelated clauses (Aang Swift Savior's airbend-a-spell,
Katara Bending Prodigy's "her" pronoun, Waterbender Ascension's quest
counters).
"130": ENG-33 follow-up (the "copy of that card" family the ticket's
4th named primitive names) - `_copy_except_modifier` gained a
`_COPY_EXCEPT_PT_RE` branch for "except it's [a] <P>/<T> [<colour>]
<subtype> [creature] [in addition to its other types]" (the Anikthea /
Ardyn / God-Pharaoh's Gift / Hour of Eternity reanimator-token cycle,
and Ember Island Production's modal shape). The engine params all
already existed except colour: added `Card.as_copy(set_colors=...)` /
`RulesEngine.copy_permanent(set_colors=...)` /
`CopyPermanentEffect.set_colors`. **Documented simplification:** without
"in addition to its other types" the printed clause replaces the
copied creature's subtypes; this always appends (tribal-synergy-inexact
only). +1 now (Ember Island Production); each remaining cluster card is
blocked on its own separate small connector/filter gap ("if you exiled
a card this way", "non-aura enchantment card", "exile X target …") -
PAR-30.
"132": ENG-33 completion — the reanimator-token *connector* the 4th
primitive needed. `segmenter._EXILE_THEN_COPY_SENTENCE_RE` matches the
whole two-sentence span "Exile [up to N] target <X> card from [a/your]
graveyard. [If you do / If you exiled a card this way,] create a token
that's a copy of that card[, except <tail>]." at `parse_effect_body`
level (before the connector-split loop shatters it into a bare "if you
do, create …" half), parsing the exile and the copy independently and
requiring the exile to genuinely pick a graveyard card
(`_announces_creature_target`) — the RULE 608.2 pronoun
`CopyPermanentEffect(referent="previous")` reads back. The reflexive
connector needs no `pending_choice` (the copy already no-ops on an empty
`previous_targets`). "You may exile …" optionality is peeled and
re-folded; `handlers._EXILE_FROM_GRAVEYARD_RE` now also accepts the
untargeted "exile **a** creature card from your graveyard" determiner.
+1 now (Ardyn, the Usurper); the rest of the cycle each still block on a
*separate* filter/quantifier/trailing-sentence gap (non-aura enchantment
filter, colour filter, "exile X target …", "It gains haste until end of
turn." tail) — PAR-30. 0 regressed.
"133": PAR-30 — "Incubate X, where X is `<count>`" dynamic amount
(`_incubate_x`/`_INCUBATE_X_RE`). `CreateTokenEffect.extra_counters`
gained `count_from_count_selector` (a live `continuous.count_selector`
read — "the number of lands you control" / "creature cards in your
graveyard", the latter a new selector) and `count_from_trigger_event`
("that spell's mana value"); "incubate X **twice**" is just
`create_token`'s own `count=2`. "…where X is its power" / "…that many
times" stay UNMODELED, fail-closed. +3 (Glistening Dawn, Blight Titan,
Chrome Host Seedshark), 0 regressed.
"134": PAR-30 — Earthbend residue. "earthbend X, where X is [twice] the
number of `<count>`" (`_earthbend_x`/`_EARTHBEND_X_RE`): `EarthbendEffect`
gained `amount_from_count_selector` (live `continuous.count_selector`) +
`amount_multiplier` (Bumi's Feast Lecture's "twice"). "earthbend N, then
untap **that land**" (Avatar Kyoshi): `earthbend` is now recognised by
`segmenter._announces_creature_target` as picking a land, and a new
`previous_subject`-only `_TAP_PREVIOUS_SUBJECT_RE` claims "tap/untap that
land|permanent|artifact|creature" — which also closed a cluster of
"pump/attach/+1+1-counter target creature. Untap that creature." cards.
"…where X is that creature's power" stays UNMODELED. +12 (Rockalanche,
The Boulder, Bumi's Feast Lecture, Avatar Kyoshi + Savage Surge, Stony
Strength, Galadhrim Bow, Stun Sniper, Super Suit, Veteran's Reflexes,
Seedcradle Witch, Stabbing Pain), 0 regressed.
"135": PAR-30 — three small grammar widenings. (a) "those creatures" /
"each of those creatures" alongside "they" as the RULE 115 previous-
target-group pronoun (`_PREV_GROUP_SUBJECT`) — Cauldron Haze/of Souls.
(b) "each creature you control with a counter on it" group selector
(`_GROUP` + `_GROUP_SELECTORS` + `continuous.group_selector_objects`'
new `creatures_you_control_with_a_counter`) — Iroh, Dragon of the West
(ENG-31 parametric-keyword grant over a group). (c) an optional "during
an opponent's turn" qualifier on `_CAST_SPELL_TRIGGER_PLAIN_RE` mapping
to the trigger's existing `not_controllers_turn` gate — Fire Nation Occupation
+ the "flash matters" cluster (Brineborn Cutthroat, Dream Spoilers, Glen
Elendra Pranksters, …). +11, 0 regressed. Fire Nation Cadets ("~ has
firebending N as long as there's a lesson card in your graveyard") still
needs a self-keyword-grant static shape + that condition — PAR-30.
"136": PAR-30 — the threaten / "it gains haste" restatement tail. (a) a
singular-pronoun previous-subject pump family ("it [also] gets +N/+N …" /
"it [also] gains `<kw>` until end of turn" — `_PUMP_PREV_SINGULAR_*_RE`,
`previous_subject_only`), the singular sibling of `_PUMP_PREVIOUS_TARGETS_*`.
(b) the connector-split loop now *propagates* the previous-subject referent
through a clause that itself consumed the pronoun ("untap that creature." →
"it gains haste."), so a threaten card's third+ restatement sentence still
resolves. (c) `_GAIN_CONTROL_HASTE_TAIL_RE` also accepts "untap that
permanent" and a ", and" join. Threaten payoffs (Bloody Betrayal, Infernal
Captor, …) + clash "if you win, that creature gets …" (Fistful of Force).
"137": PAR-30 — the "[Then] sacrifice / exile <it / that creature / that
token / them / those tokens> at the beginning of [the/your] next end step."
trailing clause (~100 SOLO cache cards — the single biggest RULE 701-trail
sub-cluster). One ungated handler → `create_delayed_trigger` (RULE 603.7,
`step="end"`) with a new `capture="previous_or_self"` that bakes in the
earlier clause's RULE 115 target (`previous_targets`) or created object
(`created_objects`), falling back to the ability's own source for a bare
self-subject "sacrifice it" (Brackwater Elemental). +21 (Tidal Wave,
Akoum Stonewaker, Dawn of the Dead, In Thrall to the Pit, …), 0 regressed —
the rest of the ~100 stay blocked on their own *other* clauses.
"138": PAR-30 — threaten-effect antecedent widening. `_gain_control_eot`
now takes "another target …", a bare "target artifact", and a "with power
N or less/greater" filter (`GainControlUntilEndOfTurnEffect.creature_
filter`); a new whole-clause `_GAIN_CONTROL_EOT_PER_OPPONENT_RE` reaches
the `count_selector="opponents"` shape (`_goad_per_opponent`'s sibling)
over a now-multi-target `GainControlUntilEndOfTurnEffect` (`apply`
iterates every chosen target). +6 (Enthralling Victor, Metallic Mastery,
Mass Mutiny, Molten Primordial, Smelt-Ward Ignus, Wrangle), 0 regressed.
"139": PAR-30 — the pre-daybound Innistrad **werewolf** day/night check
(RULE 603.4 intervening-if): "at the beginning of each upkeep, if no
spells were cast last turn, transform ~." (front → werewolf) / "…if a
player cast 2 or more spells last turn, transform ~." (back → human).
Two `parse_effect_body` leading-if handlers → `ConditionalEffect`'s new
`no_spells_cast_last_turn` / `two_or_more_spells_cast_last_turn` keys,
reading `GameState._last_turn_spell_count` (the same field
`apply_day_night_turn_check` / RULE 732.2 already use). +27 — the whole
DFC werewolf cycle (Reckless Waif, Kruin Outlaw, Mayor of Avabruck, …),
0 regressed.
"140": PAR-30 — the O-Ring / Banisher Priest / Fiend Hunter family, modern
one-sentence templating: "exile `<TARGET>` [an opponent controls] until ~
leaves the battlefield." `handlers._exile_until_leaves` emits an
`ExileEffect(remember=True)` with a new `until_source_leaves` param;
`segmenter.segment_line` reads that param and synthesizes the companion
`LEAVES_BATTLEFIELD` → `return_linked_exile` ability (a single body parse
emits one ability, the return is a second). Both halves' engine
primitives pre-existed (MEC-21 / MEC-30 / Skyclave Apparition). +42
(Banisher Priest, Banishing Light, Cast Out, Conclave Tribunal, Glass
Casket, …), 0 regressed. Old two-sentence O-Ring templating stays open.
"141": PAR-30 — `_BECOMES_TARGET_TRIGGER_RE` accepted only "Whenever";
the ~19-card Innistrad/Zendikar **Illusion cycle** (Phantasmal Bear,
Frost Walker, Skulking Ghost, Gossamer Phantasm, …) prints "**When** ~
becomes the target of a spell or ability, sacrifice it." — interchangeable
here (a self-sacrifice fires identically either way). One-word regex
widen to `when(?:ever)?`. +21, 0 regressed. Engine side (`EventType.
BECOMES_TARGET` + `SacrificeSelfEffect`) is MEC-19, unchanged.
"142": PAR-30 (Earthbend residue, card 1 of 3) — "Earthbend N. **When you
do,** `<effect>`." (Earth Rumble). "earthbend N" is a mandatory keyword
action, so RULE 603.3's "when you do" always fires; the two sentences
collapse to one plain `[earthbend N, <effect>]` sequence, the same
certain-antecedent rationale `_SACRIFICE_THEN_WHEN_YOU_DO_RE` uses.
`_EARTHBEND_THEN_WHEN_YOU_DO_RE` in `segmenter`. +1, 0 regressed.
"143": PAR-30 (Earthbend residue, card 2 of 3) — "Whenever a **nonland**
creature you control dies, earthbend X, where X is **that creature's
power**." (Beifong's Bounty Hunters). `_GROUP_SUBJECT_RE` gained an
optional `nonland` qualifier → `condition["nonland"]` →
`effect_binder._build_group_ok`'s new `want_nonland` (checked against the
DIES event's snapshotted `object_types`, same shape as `nontoken`). New
`_EARTHBEND_THAT_CREATURES_POWER_RE` handler → `EarthbendEffect.
amount_from_trigger_event="power"`, reading the DIES event's RULE 400.7
last-known-power snapshot (now stamped by `damage_death_mixin`, mirroring
LEAVES_BATTLEFIELD's existing `power=`). +1, 0 regressed.
"144": PAR-30 (Airbend residue) — widened `_AIRBEND_RE` for the qualifier
set real Avatar cards actually print ("[up to N / any number of] [other /
another] target `<X>` [you control]") and added `_AIRBEND_TRIGGER_
SUBJECT_RE` ("airbend that creature / it" → `ExileEffect` `target_kind=
"trigger_subject"`, MEC-38 — Monk Gyatso's "you may airbend that
creature" on a group BECOMES_TARGET trigger). +2 SOLO (Monk Gyatso,
Airbender's Reversal); also unblocks the airbend *clause* on Aang
Airbending Master / Aang the Last Airbender / Appa Loyal / Appa
Steadfast (each still blocked on its own other clauses). "airbend …
creature or **spell**" (Aang, Swift Savior — exile off the stack) stays
open. 0 regressed.
"145": PAR-30 (Airbend residue — cluster closed) — "airbend up to one
other target creature **or spell**" (Aang, Swift Savior). `_AIRBEND_RE`
gained an `or spell` tail → `target_kind="spell_or_creature"` (the
MEC-43 Unsubstantiate targeting union) + a new `ExileEffect.spell_or_
permanent` flag: a chosen target that is a live spell on the stack is
pulled off it (`RulesEngine.move_spell_off_stack(item, "exile")`, RULE
400.1 — it never resolves) instead of `context.exile`, then the same
`_post_exile` recast-permission riders apply. Mirrors `ReturnToHand
Effect`'s own `spell_or_permanent`. +1; the Airbend residue cluster is
now closed. 0 regressed.
"146": PAR-30 — the "Create a token …. **It** gains haste until end of
turn." tail. Three small pieces: `segmenter._announces_creature_target`
now recognises a `create_token`/`copy_permanent`/`become_copy` spec (the
created object is the next clause's "it"); `PumpEffect.previous_subject`
falls back to `GameContext.created_objects` when `previous_targets` is
empty; the connector-split loop seeds its pronoun chain from the caller's
`previous_subject`/`previous_selector` (a two-sentence wrapper passes
`previous_subject=True` for a span it knows opens with a referent — the
first sub-part must inherit it). Also `_DELAYED_SAC_EXILE_TAIL_RE` gained
a `destroy` verb → new `destroy_specific` effect (Old Hob's "destroy it
at the beginning of the next end step"). +9 (Harried Dronesmith,
God-Pharaoh's Gift, Séance, Mordor on the March, Mardu Charm/Monument,
Mogg Cannon, Rebellion of the Flamekin, Salt Road Skirmish), 0 regressed.
"147": PAR-30 — Clash (RULE 701.30) win-branch residue, batch 1. Five
small pieces: "you clash and win" as a WON_CLASH trigger phrasing
(Sylvan Echoes); `_FREE_CAST_FROM_HAND_RE` accepts "…spell from your hand
with mana value N or less…" word order (Marvo, Deep Operative);
`return_self_to_hand` accepts "return **this card** to its owner's hand"
(Ringskipper); the connector-split loop treats a bare `clash` spec as a
**referent-transparent** interstitial, so "create 2 tokens. clash. if you
win, **those creatures** gain deathtouch …" keeps its pronoun chain
(Gilt-Leaf Ambush); `_PUMP_PREV_SINGULAR_PT_RE` accepts "gets **an
additional** +N/+N" (Fistful of Force). +5, 0 regressed. ~18 clash cards
remain, each on a distinct win-branch body handler.
"148": PAR-30 — "{X}-scaled damage" handler + Clash batch 2. `_damage_x`
("~ deals **x** damage to `<target>`", digit-free so no overlap with the
`NUMBER` `damage` row) emits `EffectSpec("damage", {"amount": "x"})` —
the `"x"` sentinel `RulesEngine._substitute_x` already rewrites off the
spell/ability's announced {X}. +20 classic X-burn spells/abilities
(Blaze, Devil's Play, Fanning the Flames, Volcanic Geyser, Cinder
Elemental, Heat Ray, Pain Kami, Goblin Dynamo, …) **plus** Titan's
Revenge (a clash card blocked on its pre-clash "~ deals X damage to any
target" clause). Also `_DESTROY_ALL_RE` gained an optional " your
opponents control" scope → `opponents_enchantments`/`opponents_artifacts`
(`_mass_selector_objects`) — Spring Cleaning's clash win-branch. +21
total, 0 regressed.
"149": PAR-30 — "**doesn't untap during its controller's next untap
step**". New `SkipNextUntapEffect` (`skip_next_untap`) sets `GameObject.
skip_next_untap` — RULE 702.19b's own one-time flag, already consumed and
cleared in `_step_untap` (built for exert). A pure rider: "Tap X. It
doesn't untap …" is the ordinary `[tap, skip_next_untap{previous_
subject}]` sequence. Three subject shapes (`target`/prev-subject/self).
Also widened `_tap`'s allowed target kinds to the controller-scoped
creature kinds so "tap target creature **an opponent controls**"
(Chillbringer/Berg Strider &c.) parses at all — that was a standalone
gap. **+51** — the whole tap-and-freeze tempo family (Frost Lynx, Frost
Titan, Dungeon Geists, Nebelgast Herald, Kor Hookmaster, Barl's Cage,
Chandra's Revolution, …) plus Entangling Trap (a clash card). 0 regressed.
"150": PAR-30 — "gains **protection from the color of your choice** until
end of turn" (RULE 702.16 — Gods Willing / Emerge Unscathed / Feat of
Resistance / Redeem the Lost [a clash card]). Engine primitive is Mother
of Runes' `GrantProtectionEffect` / `RulesEngine.grant_protection_choice`
(the interactive `grant_protection_color` pick → `temp_protections`);
only this phrasing's parser recognition was missing. `GrantProtection
Effect` gained a self (`target_kind=None`) and a `previous_subject` mode
("~ gains …" / "put a counter on target creature you control. **it**
gains …"). +17 (the Sejiri/Shelter cycle, Stave Off, Center Soul, …),
0 regressed.
"151": PAR-30 — "**reveal cards from the top of your library until you
reveal a `<type>` card. put that card `<onto the battlefield / into your
hand>` and the rest `<bottom / graveyard / shuffle>`**". The engine
primitive is `RulesEngine.dig_until` / `effects.DigUntilEffect` (the
generalized cascade dig, predicate + both destinations parameterized) —
only the "reveal until a *type* predicate" recognition was missing.
`_REVEAL_UNTIL_TYPE_RE` + a `_DIG_UNTIL_REST_RES` search over the many
"put all other cards revealed this way …" / ", then shuffle …" tail
spellings. Fails closed on "onto the battlefield **tapped**" (Clifftop
Lookout — `dig_until` has no tapped-entry mode). +9 (Recross the Paths
[a clash card], Atla Palani, Foster, Evolutionary Leap, Madcap
Experiment, Audacious Reshapers, …). 0 regressed.
"152": PAR-30 — "**you gain life equal to `<its / that creature's>`
`<power / toughness>`**" (~36 SOLO — Bottle Golems / Angelic Chorus /
**Weed Strangle** [a clash card] / Brightmare / Tribute to Hunger / …).
New `GainLifeEffect.amount_from_subject` string param naming the object +
characteristic; three gated parser rows — "its" on a bare-`~` trigger →
``self_*`` (`self_subject_only`), "its" on a group trigger →
``trigger_subject_*`` (`group_subject_only`), "that creature's" after
another clause → ``previous_subject_*`` (`previous_subject_only`, RULE
608.2h last-known info). +14, 0 regressed; verified end-to-end.
"153": PAR-30 — "**~ [also] deals N damage to that creature's
controller**" (~22 SOLO — Consign to the Pit / Blur of Blades / Burn the
Impure [previous-subject] · Battle Strain / Dingus Staff / Gimli
[group/trigger subject] · **Lash Out** [a clash card]). New
`DealDamageEffect.recipient_subject` string (`"<who>_controller"`) —
derives the recipient player from `GameContext.previous_targets` (RULE
608.2h last-known controller) or the firing event's own
``instance_id``/``controller_id`` payload; no RULE 115 target of its own,
so `target_spec` is `None` and `apply` short-circuits to a direct
`deal_damage(player, …)`. Two gated parser rows
(`previous_subject_only` / `group_subject_only`). +10, 0 regressed;
verified end-to-end.
"154": PAR-30 — two small clash win-branch bodies, no general family
left in the residue. "**untap all `<basic land subtype>` you control**"
(Woodland Guidance) → new `continuous.group_selector_objects`
``lands_you_control_of_type_<x>`` branch + `_is_valid_tap_selector`
widen (the land sibling of ``creatures_you_control_of_type_<x>``);
"**~ deals N damage to each creature blocking it**" (Fire Juggler, 4
cards) → new `DealDamageEffect` ``each_creature_blocking_source``
selector (every battlefield creature whose `GameObject.blocking` names
this ability's own source). +2, 0 regressed; verified end-to-end.
"155": PAR-30 — the Kicker-shaped **optional additional cast cost**
primitive (RULE 601.2b): "as an additional cost to cast this spell,
**you may** <waterbend {N}/blight N/behold X/sacrifice …>." →
`AbilitySpec.additional_cost_optional` + `GameObject.additional_cost_
paid`, a second `pay_additional` cast variant offered by
`_offer_cast`; and "**if this spell's additional cost was paid**,
`<effect>`." → `EffectSpec.condition`'s new ``"additional_cost_paid"``
key (`ConditionalEffect`, the generic sibling of ``"bargained"``). The
`<who>` flag half of the Waterbend residue's biggest cohesive cluster;
per-card bodies (Ruinous Waterbending, Secret of Bloodbending, …) still
open. 0 regressed.
"156": PAR-30 — "**as long as there's a `<subtype>` card in your
graveyard**" (the Avatar: TLA "Lesson" cards) → a new
`static_conditions.subtype_in_graveyard` `active_if` kind
(`_STATIC_CONDITION_RES` row), plus its trigger intervening-if sibling
"**if there's a `<subtype>` card in your graveyard, `<effect>`**" →
`ConditionalEffect`'s already-built ``graveyard_has_type`` key
(`segmenter._GRAVEYARD_HAS_SUBTYPE_CONDITION_RE`). +4 (Aang A Lot to
Learn, First-Time Flyer, Platypus-Bear, Walltop Sentries); Fire Nation
Cadets still blocked on the "~ has firebending N" self parametric-grant.
0 regressed.
"157": PAR-30 — the **self** parametric-keyword grant static ("~ has
firebending N [as long as `<cond>`]", Fire Nation Cadets). ENG-31 built
the group/pump/token parametric grants but not the self one;
`static_handlers._SELF_GRANT_RE`'s keyword capture widened to accept a
trailing digit and routed through `_split_keywords_with_parametric`
(only when `_flag_keywords` fails, so the landwalk/flag path is
untouched) → `grant_keyword {affects: self, parametric_keywords: [...]}`,
which the existing ENG-31 layer-6 machinery already applies. Closes the
last lesson-card residue card. 0 regressed.
"158": PAR-30 — Katara, Seeking Revenge's two remaining clauses.
"**~ gets +P/+T for each `<subtype>` card in your graveyard**" → a self
`anthem` scaled by `continuous.count_selector`'s new
``<subtype>_cards_in_your_graveyard`` prefix (a live type-line scan,
sibling of `subtype_in_graveyard`); "**`<effect>` unless `<its>`
additional cost was paid**" → the negative, suffix form of v155's
`additional_cost_paid` `EffectSpec.condition` (checked after the
connector split so it binds to its own clause only). Closes Katara. +1,
0 regressed.
"159": PAR-30 — the "unless you pay `<cost>`" family. (a) `_UNLESS_COST`
(the closed cost vocabulary shared by `_SACRIFICE_UNLESS_PAY_RE` /
`_DESTROY_UNLESS_PAY_RE`) gains "**discard N cards**" (a plain count —
Avatar of Discord); the typed ("discard a creature card" → silently
free) and "at random" variants stay excluded. (b) New
`_TAP_UNLESS_PAY_RE` / `_EXILE_UNLESS_PAY_RE` — the tap/exile
consequence siblings, modeled via `pay_cost_then` with an empty
pay-branch and the tap/exile in ``else_effects`` (Carnophage,
Sangrophage, Heavyweight Demolisher, Electrozoa, Apocalypse Demon,
Demonlord of Ashmouth, Morgul-Knife Wound's granted form). +8, 0
regressed.
"160": PAR-30 — Incubate dynamic amount "…where X is **its power**"
(`_INCUBATE_X_RE` / `_incubate_x`). A "when ~ dies" trigger; the dying
creature's own last-known power is snapshotted on the DIES event
(RULE 400.7), so it needs no engine change — reuses
`CreateTokenEffect.extra_counters`' existing ``count_from_trigger_
event`` key (the same firing-event idiom `EarthbendEffect` uses for
"earthbend X, where X is that creature's power"). Bloated Processor,
Furnace Gremlin. +2, 0 regressed. "…incubate N that many times"
(a search-count repeat — Phyrexian Incubator) stays UNMODELED.
"161": PAR-30 — the shared `TARGET` macro gains a "**another target
creature you control**" row (RULE 109.5), routed to the engine's
existing `other_creature_you_control` kind (source excluded, "you
control" scoped, already fully wired in `targeting.py`); `_pump_target`
adds it to its pumpable-kind allowlist. +31 — mostly ETB / combat
triggers granting a keyword until end of turn (Heavenly Qilin, Duke
Ulder Ravengard, Selfless Savior, Void Grafter, …). 0 regressed. The
no-"you control" form ("another target creature") stays UNMODELED — its
`other_creature` kind is not engine-wired.
"162": PAR-30 — Incubate dynamic-amount residue. (a) "Its controller
incubates X, where X is **its mana value**" (Excise the Imperfect) →
`create_token`'s new ``creators="previous_target_controller"`` +
``extra_counters``' new ``count_from_subject`` (shared
`_characteristic_of_subject` helper, now with a ``mana_value`` reading);
the plain exile handler also learned the real `nonland_permanent`
target kind (bonus: Anguished Unmaking, Utter End). (b) "…where X is
the number of creatures **exiled this way**" (Sunfall) → new
`GameContext.objects_exiled_this_way` accumulator (sibling of
`permanents_destroyed_this_way`, bumped by `context.exile`) read via
``extra_counters``' new ``count_from_context`` key. +4, 0 regressed.
Still UNMODELED: "incubate N that many times" (Phyrexian Incubator —
search-result count across a `pending_choice` suspension) and
"incubate N X times" reading a source's ``x_paid`` (Progenitor Exarch).
"163": PAR-30 (Vote residue) — self-excluding mass destroy. New
`all_other_creatures` / `other_creatures_you_control` selectors on
`effects._mass_selector_objects`; `_DESTROY_ALL_OTHER_RE` claims
"destroy all other creatures[ you control]" / "…all creatures other
than ~" / "…except [for] ~" (+ optional "can't be regenerated" tail).
+1 (Novablast Wurm); also closes Magister of Worth's "destroy all
creatures other than ~" vote-branch gap (card still blocked on its
other branch). 0 regressed.
"164": PAR-30 (Vote residue) — Living Death mass graveyard recursion.
`ReturnFromGraveyardEffect.players` ("you" / "each_player") — a mass
untargeted return over every matching graveyard card; `_MASS_RETURN_
GRAVEYARD_RE` claims "[each player returns / you return] all/each
creature card[s] from [their/your] graveyard to the battlefield/hand".
`_vote_majority`'s off-stack guard narrowed to spare a `players`-scoped
(untargeted) branch. +2 (Empty the Catacombs; Magister of Worth, now
both vote branches modeled). 0 regressed.
"165": PAR-30 (Vote residue) — `_vote_per_vote` carries a leading
"each player / each opponent" subject off segment 0 onto a subject-less
later segment split from it by a bare "and" (Capital Punishment —
"each opponent sacrifices … for each death vote and discards a card for
each taxes vote"). +1, 0 regressed.
"166": PAR-30 (Vote residue) — plain "take an extra turn after this one"
effect-body handler → the pre-existing ``take_extra_turn`` effect type
(`effects.TakeExtraTurnEffect` / `GameState.extra_turns`). Nothing in
the parser emitted it before. Closes the modelable half of Plea for
Power's vote outcome ("if time gets more votes, take an extra turn …")
plus a wide spill of Time Walk / Temporal Manipulation / Capture of
Jingzhou / Part the Waterveil / Timestream Navigator &c. Riders on
other extra-turn cards ("skip the untap step of that turn", "…you lose
the game", "…for each coin that comes up heads") don't fullmatch and
stay their own tickets.
"167": PAR-30 (Vote residue) — "planeswalk" / "chaos ensues" outcome
bodies. Two new no-param effect types (`effects.PlaneswalkEffect` /
`ChaosEnsuesEffect`) wrapping `RulesEngine.planeswalk` / the new
`trigger_chaos` (factored out of `roll_planar_die`). Closes Path of
the Animist / Path of the Enigma (through `_vote_majority`'s body
parse) + Plain Walker's standalone "planeswalk" body. Fullmatch-only:
"planeswalk to <plane>" / "you may planeswalk" stay UNMODELED. +3.
"168": PAR-30 (reanimator-token residue) — "return [up to] X target
`<type>` cards from [scope] graveyard to your hand / the battlefield"
(Death Denied, Entreat the Dead, Shattered Crypt, Wake the Dead). The
count is the spell's announced {X}, read at target-gathering time via
`TargetSpec.count_selector="source_x_paid"` (the March of Swirling
Mist / Change of Plans idiom); `ReturnFromGraveyardEffect` gained a
`count_selector` param + a matching multi-target apply branch. New
`_RETURN_FROM_GRAVEYARD_X_RE`/handler.
"169": PAR-30 (villainous-choice / reanimator-token residue) — a
colour-list creature target on the pump family: "target `<c1>` or
`<c2>` creature gets +N/+M / gains `<kw>` until end of turn" (the
Weaver cycle — Hate/Rage/Sky/Might/Spirit Weaver, Sootstoke Kindler,
Wilderness Hypnotist). `PumpEffect` gained a `colors` param threaded
into its `TargetSpec` (`TargetSpec.colors` + `_color_ok` were already
wired in `legal_targets`, unused by pump). Dedicated
`_PUMP_TARGET_TWO_COLOR_RE`/handler, the `_DAMAGE_TARGET_TWO_COLOR_RE`
sibling (the shared `TARGET` macro has no colour slot).
"170": PAR-30 — the same colour-list target extended to removal:
`_DESTROY_COLOR_ADJ_RE` widened to a "`<c1>` or `<c2>`" adjective +
an optional "with `<kw>`" tail (Deathmark, Wallop); new
`_EXILE_TARGET_TWO_COLOR_RE`/handler (Celestial Purge). `DestroyEffect`
/ `ExileEffect` gained a `colors` param threaded into their
`TargetSpec` (mirroring `DestroyEffect.color`'s single-letter form).
"171": PAR-30 — the colour-list target extended to bounce / put-on-
library / graveyard-recursion: `ReturnToHandEffect` /
`ReturnToLibraryEffect` / `ReturnFromGraveyardEffect` each gained a
`colors` param → `TargetSpec.colors`; three dedicated
`_RETURN_*_TWO_COLOR_RE` handlers (Escape Routes, Hunting Drake, Crypt
Angel). Same `_two_color_letters` helper, same-colour-twice rejected.
"172": PAR-30 — colour-list target: `TapEffect` gained `colors` +
`_TAP_TWO_COLOR_RE` ("tap target `<c1>` or `<c2>` creature[ an
opponent controls]" — Tidebinder Mage, its "doesn't untap for as long
as you control ~" tail already rides the pronoun); new compound
`_RETURN_SELF_AND_TWO_COLOR_RE` ("return ~ and target `<c1>` or `<c2>`
creature[ you control] to their owner's hand" → two `return_to_hand`
specs — Snow Hound). +2.
"173": MEC-46 — RULE 701.38 vote outcome bodies that needed new
engine primitives. Four handlers on the shared `_VOTE_HEADER_RE`:
`_vote_winner_protection` ("~ gains protection from each color with the
most votes or tied for most votes" → `_request_vote(winner_specs=...)`
+ an indefinite RULE 611 self-scoped `grant_protection_static` per
leading colour — Council Guardian); `_vote_object` ("vote for a nonland
permanent you don't control / a card in your graveyard, exile / return
each most-voted" → new `vote_object` spec / `ObjectVoteEffect` /
`_request_object_vote` / `vote_object` pending_choice — Council's
Judgment, Custodi Squire); `_vote_expropriate` (count-aware
`take_extra_turn` per time vote + `per_voter_gain_control` per money
vote — Expropriate); `_forced_vote` ("you choose how each player votes
this turn" → `set_forced_voter` / `GameState.forced_vote_controller_id`
— Illusion of Choice). Plus Galadriel, Elven-Queen: `_add_counters_
ring_bearer` ("put a +1/+1 counter on your Ring-bearer" →
`AddCountersEffect.ring_bearer`), and a phase-trigger intervening-if
`_ANOTHER_SUBTYPE_ENTERED_IF_RE` → `static_conditions`'
`another_subtype_entered_this_turn` trigger `active_if`. +6.
"174": PAR-30 — colour-list target on a graveyard-card exile. New
`_color_word_list` (N-colour generalization of `_two_color_letters`);
`_EXILE_FROM_GRAVEYARD_RE` gained an optional `(?P<colors>…)` group →
`exile` spec's `colors` → `TargetSpec.colors`, honoured in
`targeting.legal_targets`' graveyard-card branch (the `_color_ok` call
every battlefield branch already had). Closes Offspring's Revenge. +1.
"175": PAR-30 — a combat-state tail on the destroy-colour-adjective
handler. `_DESTROY_COLOR_ADJ_RE` gained an optional "…that's attacking
or blocking / attacking / blocking" → `creature_filter` boolean;
`combat.matches_object_filter` gained `blocking` / `attacking_or_
blocking` keys (the siblings of the pre-existing `attacking`). Closes
Surge of Righteousness. +1.
"176": PAR-30 — RULE 615.6 "the damage can't be prevented" recognition.
`DealDamageEffect` gained an `unpreventable` flag (flips `GameState.
damage_prevention_disabled` for the span of one `apply()`); the
two-colour damage-target regex folds in the rider (Combust). New
standalone `_DISABLE_DAMAGE_PREVENTION_RE` → the pre-existing
`disable_damage_prevention` effect, previously hand-authored-only
(Flaring Pain, Impractical Joke, Unstable Footing, Pyrewood Gearhulk,
A-Ready to Rumble). +6.
"177": PAR-30 — "create a … creature token that's/are **tapped and
attacking**" (RULE 508.4). New `RulesEngine.put_onto_battlefield_
attacking` primitive (attack flags + auto-defender + ATTACKS event);
`CreateTokenEffect.attacking`; the inline-token regexes
(`_TOKEN_TAPPED_ATTACKING` suffix on the plain / "that many" / "create x
… where x" rows). +10 — Captain's Claws, Hanweir Garrison, Hero of
Bladehold, Skyknight Vanguard, Mardu Ascendancy, Militia's Pride, &c.
"178": PAR-30 — "put a `<filter>` creature card from your hand onto the
battlefield [tapped and attacking]". `_put_from_hand` gained a
creature-subtype filter ("Soldier creature card" → `{"type": …}`,
"Angel, Demon, or Dragon creature card" → list) and a colour filter
("blue or red creature card" → `{"color": […]}`), + an optional
"…tapped and attacking" tail. `PutFromHandOntoBattlefieldEffect.
attacking` → new `"battlefield_attacking"` search destination (enters
tapped, then `put_onto_battlefield_attacking`). +7 — Preeminent Captain,
Goblin Lackey, Warren Instigator, Mindwrack Liege, Didgeridoo, &c.
"179": PAR-30 — "tapped and attacking" cluster, batch 3.
`_DELAYED_SAC_EXILE_TAIL_RE` gained an "at end of combat" timing
(→ `create_delayed_trigger` step `"end_combat"`) + "the token[s]"
subject; new `_CREATED_ENTERS_ATTACKING_RE` segmenter idiom ("Create
<token>. The token[s] enter[s] tapped and attacking." stamps the
preceding `create_token`/`copy_permanent`); new `_LOOK_TOP_PUT_
ATTACKING_RE` → `impulsive_look` with `hit_destination="battlefield_
attacking"`; `CopyPermanentEffect` gained `tapped`/`attacking`. +18 —
Geist of Saint Traft, Crumbling Colossus, the Basilisk morph cycle,
Serpentine/Stone-Tongue Basilisk, Ohran Viper, &c.
"180": "When you control no `<basic land type>`, sacrifice ~." (RULE
603.8 state trigger — Bog Serpent / Sea Serpent / Dandân cycle).
`_CONTROL_NONE_SACRIFICE_RE` → a `LEAVES_BATTLEFIELD` trigger gated by
`effect_binder`'s new `controls_none_of_type` predicate (a live
battlefield scan, excluding the just-left permanent per RULE 603.6a).
+11.
"181": "This spell costs {N} less to cast **if it targets a
`<criteria>`**." (RULE 601.2f — Ajani's Response / Knockout Blow /
Depower cycle). `cost_reduction` gained `reduce_if_targets` (a criteria
dict); `continuous.self_cost_reduction_for` takes the caster's chosen
targets and applies the discount only when one matches
(`_obj_matches_target_criteria`); `_adjust_cost`/`effective_cast_cost`
thread `targets`; `combat.matches_object_filter` grew a `tapped` key.
Recognised criteria: card type + tapped / attacking / blocking /
colour. +15.
"182": PAR-30 — `reduce_if_targets` criteria widened. `_targets_
reduction_criteria` now parses the phrase word-by-word: a bare subtype
or "X or Y" pair ("a spider", "a mount or vehicle"), a "you control" /
"you don't control" scope, "token", "with `<keyword>`", "legendary",
and the "a `<x>` spell" stack-target forms. `continuous._obj_matches_
target_criteria` grew `legendary` / `is_token` / `controller` handling
(via a threaded `caster_id`). +10 — Grow Extra Arms, Mystical Dispute,
Out of Air, Price of Fame, Run Over, Savage Stomp, Swampsnare Trap,
This Town Ain't Big Enough, Hunter's Mark, Mascot Interception.
"183": Strive (MEC-4) recognition when `normalize` has already stripped
the "Strive —" label (Scryfall lists it in `keywords` but it's not a
registered RULE 701/702 keyword). `_STRIVE_LINE_RE`'s prefix is now
optional — one-line fix, the engine (`obj.strive_cost` /
`effective_cast_cost`) was already complete. +9 — Aerial Formation,
Ajani's Presence, Blinding Flare, Colossal Heroics, Consign to Dust,
Cruel Feeding, Desperate Stand, Kiora's Dismissal, Rouse the Mob.
"184": "Return it to the battlefield [tapped] under its owner's/your
control[ with a +1/+1 counter on it]." (RULE 400.7 self-recursion) — new
`_RETURN_SELF_TO_BATTLEFIELD_RE` reaches the pre-existing `ReturnSelfTo
BattlefieldEffect` (gained `under_your_control`/`extra_counters`) from
two shapes: a granted DIES-trigger continuation via
`_quoted_ability_grant_effects` (Feign Death, Undying Malice) and a
plain "exile ~, then return it to the battlefield under its owner's
control" blink chain (Flicker of Fate, Aethergeode Miner, Changing
Loyalty, Flickering Spirit, Fungal Fortitude, Planar Incision). +8.
"185": PAR-30 — "tapped and attacking **that player/that opponent**"
trailing defender ref on the put-from-hand (`_PUT_FROM_HAND_RE`), look-top
(`_LOOK_TOP_PUT_ATTACKING_RE`), inline-create-token (`_TOKEN_TAPPED_
ATTACKING`) and "the token enters …" (`_CREATED_ENTERS_ATTACKING_RE`)
routes. The named defender is the one the source is already attacking,
which `RulesEngine.put_onto_battlefield_attacking` derives from the other
attackers, so the phrase is consumed rather than re-modeled. Kaalia of
the Vast, The Vast Scrier, Owlbear Cub, Seraphic Greatsword, Soaring
Lightbringer.
"186": PAR-30 — `_NAMED_COUNTER_KINDS` widened from {spore,burden,quest}
with 26 more pure card-text-driven counter kinds (charge, oil, storage,
ki, verse, page, plan, soul, fuse, depletion, flood, bounty, brick,
study, plague, doom, growth, point, infection, hatchling, pressure,
slime, tide, ice, flame, hour) — each verified to have no reader in
`game/`. Keyword counters (RULE 122.1e), subsystem counters (age/time/
level/loyalty/lore/rad/energy) and replacement counters (stun/shield)
stay out — they'd half-model. Still a fail-closed whitelist.
"187": Bucket-A cleanup (Commander-legal tail) — `_split_triggered_modal_
block` now recognises its trigger wrapper via `segment_line` (the exact
grammar an ordinary triggered ability uses) and carries the *whole*
trigger dict through, instead of the narrow generic `_trigger_event`/
`_trigger_condition` pair. So a modal block driven by "attacks or blocks",
"whenever you cast a noncreature spell", "at the beginning of your
upkeep/combat", "whenever you cast your second spell each turn", … now
parses (Elder Gargaroth, Ojutai Exemplars, Etherwrought Page, Cosmogrand
Zenith, Ferocification, Appa Loyal Sky Bison, +2). +8, 0 regressed.
"188": PAR-30 "Tapped and attacking" — the per-opponent distributive
"**for each opponent**, [you] create a … token[ that's tapped and
attacking that opponent]" (Endless Foot Assault, Stampede Surfer). New
`CreateTokenEffect.per_opponent`: the controller makes one token per
opponent, and with `attacking` each token is put into combat against a
*distinct* opponent (RULE 508.4a per token). Parser: a leading
`for each opponent, ` group on the inline `create_token` row. +2.
"189": PAR-30 "Tapped and attacking" — `_CREATED_ENTERS_ATTACKING_RE`
gained a **bare token-name** subject ("create Ragavan, …. Ragavan enters
tapped and attacking." — Kari Zev; the name only binds a spec whose
`token_name` matches it) and a **`populate`** "before" ("populate. That
token enters tapped and attacking." — Ghired). `PopulateEffect` gained
`tapped`/`attacking`, threaded to `RulesEngine.populate(enter_state=…)`
— applied to the copy in the degenerate paths, carried on the
`pending_choice` for the interactive 2+-token one. +2.
"190": PAR-30 "Tapped and attacking" — put-from-hand card filters:
"with lesser power" (Shadowfax — `PutFromHandOntoBattlefieldEffect.
power_less_than_source`, a `max_power` cap vs the source at resolve) and
"with mana value X or less … where X is the number of attacking
creatures you control" (Kinscaer Sentry — `max_mana_value_selector`,
folded into `criteria["max_mana_value"]` via `continuous.count_selector`
at resolve). Fixed "with mana value N or less" also accepted. +2.
"191": PAR-30 "Tapped and attacking" trail — `_DELAYED_SAC_EXILE_TAIL_RE`
gained a **"return `<it/that creature>` to (your|its owner's) hand"** verb
alongside sacrifice/exile/destroy → `create_delayed_trigger` with a new
`return_specific_to_hand` inner (`ReturnSpecificToHandEffect`, same
`.objects` bake-in via `capture="previous_or_self"`). A loan bounced end
of turn / at end of combat: Alora, Merry Thief; Ilharg; Zara; and the
"when ~ attacks or blocks, return it … at end of combat" Phantom-Whelp
cycle. +8.
"192": PAR-30 "Tapped and attacking" trail — the qualified attack
trigger "whenever ~ attacks **a player who controls N or more lands**"
(Owlbear Cub). New `_ATTACKS_DEFENDER_LANDS_RE` keeps it a
`{"subject": "self"}` ATTACKS trigger with a `defender_controls_lands_
at_least` key, gated in `effect_binder._trigger_condition` off the
ATTACKS event's `defending_player_id` (same "gate an event on a live
state read" idiom as `controls_none_of_type`). +1.
"193": PAR-30 "Tapped and attacking" trail — the `look_top` mid-clause
"It gains <keyword> until end of turn." interpose between "…tapped and
attacking." and "Put the rest…" (**Winota, Joiner of Forces / A-Winota**).
`_LOOK_TOP_PUT_ATTACKING_RE` grew an optional group validated against
`_LOOK_TOP_HIT_GRANT_KEYWORDS` (fail-closed); `hit_grant_keywords`
threads impulsive_look → `ImpulsiveLookEffect` → `_request_impulsive_look`
→ `_resume_impulsive_look`, which adds `temp_keywords` to the
placed card (RULE 514.2). +2.
"194": `normalize` folds a comma-less legendary's **given name** — the
single word before " of " in "Kaalia of the Vast" → `~` — where it's a
genuine self-reference. Context-gated (`_fold_given_name_prefix`,
`_PREFIX_TYPE_BEFORE`/`_PREFIX_TYPE_AFTER`) so a name that doubles as a
creature type / keyword ("another **Cleric** you control", "a **Knight**
creature token", "gains **fear** until end of turn") keeps that reading.
+5 (Kaalia of the Vast, Karlov of the Ghost Council, Beregond of the
Guard, Braulios of Pheres Band, Sorin of House Markov).
"195": PAR-30 "copy of a named card" — **The Joiner of Cats**. New
`create_token_copy_of_named` spec / `CreateNamedCardTokenEffect` makes a
token whose copiable values come from a real card resolved by name from
the cache (`services.card_lookup`); the handler
(`_CREATE_NAMED_CARD_TOKEN_RE` + `_NAMED_CARD_SHAPE_RE`) only fires on a
proper-noun name, never "enchanted creature"/"chosen permanent". Plus
`impulsive_look` gains `miss_effect_specs` — the `_LOOK_TOP_PUT_ATTACKING_
RE` "if you don't put a card onto the battlefield this way, `<body>`."
else-branch, run in `_resume_impulsive_look` /
`_request_impulsive_look` when nothing is placed. +1.
"196": PAR-30 "copy of a named card" body singletons — **The Vast
Scrier**. `_request_search` / `PutFromHandOntoBattlefieldEffect` gain
`then_specs_if_none` — "if you don't put a card onto the battlefield
this way, `<body>`." (here `scry 2`) runs `<body>` when the from-hand
pick places nothing (declined in `_resume_search`, or nothing
eligible in `_request_search`). `_PUT_FROM_HAND_RE` also records the
explicit instruction "if it has any 'whenever ~ attacks' triggers, those
trigger" as `trigger_attacks`; ordinary entering-attacking remains silent
under RULE 508.3a.
+1.
"197": PAR-30 "copy of a named card" body singletons — **Living Laser**.
New `GameState.cards_discarded_this_turn` (bumped at every `DISCARD_CARD`
fire site via `RulesEngine._note_discarded`, reset like `cards_drawn_
this_turn`) + `continuous.count_selector("cards_discarded_this_turn")` +
`CopyPermanentEffect.count_selector`; `_COPY_SELF_FOR_EACH_RE` handler
("for each card you've discarded this turn, create a token that's a copy
of ~[, except the token isn't legendary]"). The "…enter tapped and
attacking" / "exile the tokens at the next end step" tails already
parsed. +1.
"198": PAR-30 "copy of a named card" body singletons — **Sin, Spira's
Punishment**. New self-contained `RandomGraveyardExileCopyLoopEffect` /
`random_graveyard_exile_copy_loop` — "exile a permanent card from your
graveyard at random, then create a tapped token that's a copy of that
card. if the exiled card is a land card, repeat this process." (RULE 706
`RulesEngine.random_choice` + RULE 707.2 copy, land-keyed loop). +1.
"199": PAR-30 "Threaten / 'it gains haste' tails residue" — the
`gain_control_until_eot` restatement tail (`_GAIN_CONTROL_HASTE_TAIL_RE`)
now recurses a *richer*-than-bare-haste grant sentence ("untap it. it
gains trample and haste until end of turn" — Traitorous Blood; "…haste
and myriad…" — Firbolg Flutist) through `parse_effect_body` with
``previous_subject`` on, so the existing `pump(previous_subject=True)`
keyword-grant handler claims it (no second RULE 115 target). +2.
"200": PAR-30 threaten residue — the *leading* "until end of turn, it …"
rich restatements: "it gains haste and '<quoted ability>'" (Furnace
Reins — `_gain_control_rich_prev_grant` → `grant_until(previous_
subject=True)` over `_quoted_ability_grant_effects`), "it becomes a
<subtype> in addition to its other types and gains haste" (Loki's
Scepter — `type_change` add-subtype), "it has base power and toughness
N/N and gains <kws>" (`pt_set` + residual `pump`). `_DAMAGE_TRIGGER_RE`
also now accepts "…to a player or battle" (RULE 310, documented
simplification). Plus the *opponent-scoped mass* threaten
(`_GAIN_CONTROL_MASS_EOT_RE`): "gain control of all <type> [your
opponents / target opponent] control[s] until end of turn. untap them.
they gain haste …" — `selector="opponents_artifacts"` (Broadcast
Takeover) or `GainControlUntilEndOfTurnEffect.mass_of_target_player`
(one RULE 115 opponent target, then all their creatures/artifacts).
+5 (incl. Beamtown Beatstick / Archpriest of Shadows bycatch).
"201": PAR-30 threaten residue — the two card-specific conditional
after-tails: "if that creature is a <subtype>, it also gets +N/+M until
end of turn" (Goatnap) and "if it's equipped, you may destroy all
Equipment attached to that creature" (Awaken the Sleeper), each a
`ConditionalEffect` gated on new `previous_target_*` keys
(`previous_target_has_subtype` / `_is_equipped` / `_power_at_most`)
reading `GameContext.previous_targets`; the destroy runs over a new
`equipment_attached_to_previous` mass selector. +2.
"202": PAR-30 threaten residue — the *old two-sentence* Oblivion Ring
templating: `_return_exiled_card` claims a standalone "return the exiled
card[s] to the battlefield under its/their owner's control." LTB line
(→ `return_linked_exile`), `_exile` gains an "exile **another** target
…" ETB row, and `gate.parse_oracle` stamps `remember=True` onto the
companion exile (any card carrying a `return_linked_exile`) so
`GameObject.linked_exile_id` is populated. Plus Driftgloom Coyote's
"if that creature had power N or less, put a +1/+1 counter on ~."
after-tail (`previous_target_power_at_most`). +10 (Oblivion Ring,
Journey to Nowhere, Faceless Butcher, Fiend Hunter, Petravark, Petradon,
Slithery Stalker, The Princess Takes Flight, Eldrazi Displacer,
Driftgloom Coyote).
"203": PAR-30 (Threaten / O-Ring trailing items) — RULE 601.2i "When you
cast this spell, `<effect>`." recognizer (`_CAST_THIS_SPELL_TRIGGER_RE`
in `segmenter`) → `AbilitySpec("triggered", …, trigger={"event":
"SPELL_CAST", "condition": {"subject": "self"}})`. The engine side is
MEC-43 (`RulesEngine._collect_self_cast_triggers` +
`TriggeredAbility.functions_from_stack`, both keyed off exactly that
shape) — only the parser recognizer was missing. Body parsed
``self_subject`` so a bare "it" means this spell. +15 (Flayer of
Loyalties, the Emerge/Emrakul-brood cycle — Elder Deep-Fiend, Vexing
Scuttler, Wretched Gryff …, Artisan of Kozilek, Decimator of the
Provinces, World Breaker, Desolation Twin). Also the "enters **or
transforms into** ~" compound trigger (Brutal Cathar): new
`EventType.TRANSFORMED` (fired by `RulesEngine.transform_permanent`
after the flip + rebind), `_SELF_MULTI_EVENT_RE` accepts "transforms
into ~" as a verb slot → the existing `event`-list-of-two shape (one
`TriggeredAbility` per event, `_SUBJECT_EVENT_KEYS`' default self
scoping matches TRANSFORMED's `instance_id`; the face-name gate is
implicit — the ability only exists on the object while it's that face).
+5 more (Huntmaster of the Fells, Ulrich of the Krallenhorde, Ashling
Rekindled, Brigid Clachan's Heart). Also the compound "when ~ enters
**and at the beginning of your first main phase**" trigger (Crack in
Time — `_ENTERS_AND_MAIN_PHASE_RE`): one self `ENTERS_BATTLEFIELD` spec +
one controller-scoped `STEP_BEGIN` (`filter={"step":"main1"}`,
`phase_relation="you"`) + the O-Ring companion LEAVES_BATTLEFIELD return.
"204": PAR-30 (Threaten / O-Ring trailing items — closed) — the last two
singletons. **Call for Aid**: the mass gain-control body's two
anti-abuse riders — "you can't sacrifice those creatures this turn"
(`GainControlUntilEndOfTurnEffect.mark_no_sacrifice` → `GameObject.cant_
be_sacrificed_this_turn`, checked at every sacrifice candidate site,
cleared at cleanup) and "you can't attack that player this turn" (new
`PreventAttackingPlayerThisTurnEffect` → `GameState.no_attack_pairs_
this_turn`, enforced in `GameEngine._can_attack` against the assigned
defender). **Shackles of Treachery**: `_DAMAGE_TRIGGER_RE` now accepts a
bare "deals damage" (no "to a …" — any damage instance, empty filter),
and a new `equipment_attached_to_source` target kind + `_destroy_
equipment_attached_to_it` handler cover the granted quoted trigger's
"destroy target Equipment attached to it". +2.
"205": PAR-30 (Incubate residue — closed) — the plain "incubate N" cards
blocked on *unrelated* surrounding grammar. (a) `_counter` gains an
optional reflexive "…unless its controller pays {N}. **If they do**,
`<effect>`." tail (`CounterSpellEffect.on_pay_effect_specs`, threaded
through `RulesEngine.counter_unless_pays` /
`_resume_counter_unless_pays`), and "battle" joins the counter-
target spell-type list (`_SPELL_TYPE_WORD`, `targeting._spell_matches_
filter`) — Assimilate Essence + bonus Don't Make a Sound. (b) new
`_IF_PREV_CREATURE_CANT_BLOCK_RE` "if it's a creature, it can't block
this turn" — a damage-rider tail gated on the "any target" clause's
target being a creature (`CantBlockEffect.previous_subject` +
`previous_target_is_creature` `ConditionalEffect` gate) — Searing Barb.
(c) new `_CAST_SPELL_TARGETS_PERMANENT_TRIGGER_RE` "whenever you cast a
spell that targets one or more permanents" (`SPELL_CAST`'s new
``targets_a_permanent`` flag + ``requires_spell_targets_permanent``
predicate) — Tiller of Flesh. +4, 0 regressed. The three remaining
singletons (Phyrexian Incubator's "that many times", Progenitor
Exarch's "X times", Traumatic Revelation's "if you don't" else-branch)
are hand-authored in `card_registry/special_mechanics.py`, not parsed.
"206": PAR-30 (Collect Evidence / Forage / Blight residue, sub-cluster a)
— reflexive "**When you do**, `<targeted payoff>`." after an optional
keyword-action cost (RULE 603.11). `_pay_cost_then_general` no longer
rejects a *targeted* follow-up: it emits `pay_cost_then` with a new
``then_trigger`` (the serialized payoff). On payment,
`RulesEngine._enqueue_pay_cost_then_trigger` builds a fresh
`TriggeredAbility` from those specs and queues it on `pending_triggers`,
so the ordinary placement path gathers its RULE 115 target and puts it
on the stack — which `effects` (off-stack) never could. Generalises far
past Collect Evidence: any "you may pay {cost}/sacrifice/discard/pay
life. If you do, `<targeted effect>`" — Surgespanner, Teneb, Bearer of
Silence, Sample Collector, Curious Forager, Warren Torchmaster, … +43,
0 regressed.
"207": PAR-30 (Collect Evidence / Forage / Blight residue, sub-cluster b)
— the exotic `{cost}, collect evidence N: <body>` / `{T}, Blight N:
<body>` activated abilities. `segmenter._COST_LOOKS_REAL` gains
`collect evidence \d+` / `forage` / `blight \d+` (they're real
`costs.parse_activation_cost` fragments but the cost sniff never let the
line reach the activated handler). Unblocked bodies: (a)
`ExileEffect`'s new ``attached_permanent`` self-mode + `exile_attached`
handler ("Exile enchanted creature." — Spiral into Solitude, and a
whole Aura family: Dreadful Apathy, Cooped Up, Choking Restraints …);
(b) `segmenter._DISCARD_THEN_IF_YOU_DO_RE` collapsing "discard a card.
If you do, `<effect>`" (Gristle Glutton's loot); (c)
`_EACH_PLAYER_LOSE_LIFE_UNLESS_RE` widened to "each opponent"
(`scope="each_opponent"`) and the OR cost form
(`EachPlayerPayOrEffect.sacrifice_or_discard` — Polygraph Orb). +13, 0
regressed. Hedge Whisperer hand-authored (`GrantUntilEffect.extra_
statics` — one target, layer-4 type_change + layer-6 haste). Tenth
District Hero (become-legendary-renamed leveler) and Incinerator of the
Guilty (dynamic "collect evidence X" + event-player group damage) still
need their own primitives — tracked in `BACKLOG.md`.
"208": PAR-30 (Collect Evidence / Forage / Blight residue, sub-cluster d)
— "As an additional cost to cast this spell, forage [or pay {M}]."
(Feed the Cycle). New `_ADDITIONAL_COST_FORAGE_RE` → `additional_cost=
{"forage": True}` (`ActivationCost.forage`, already charged by
`_can`/`_pay_activation_cost`); the "or pay {M}" alternative is the same
documented drop `behold`/`blight` additional costs already make. +1, 0
regressed. Conspiracy Unraveler ("you may collect evidence 10 rather
than pay the mana cost for spells you cast" — a battlefield permanent
granting an alternative cost to *every* spell its controller casts, a
cast-path primitive that doesn't exist) stays UNMODELED, tracked in
`BACKLOG.md`.
"209": MEC-50 — Clash (RULE 701.30) win/otherwise-branch residue, the
six primitive-blocked singletons the v147–v154 grammar left. Shared:
`GameContext.clashed_opponent` (recorded by `RulesEngine.clash`) as the
"that player" referent. New: `RepeatProcessEffect` (Hoarder's Greed,
capped loop); `MillEffect.selector="previous_subject_controller"`
(Broken Ambitions — the countered spell's owner); `ReturnToHandEffect.
to_library_top_if_clash_won` (Whirlpool Whelm — destination override);
`GainControlAttachedEffect(recipient)` (Captivating Glance — indefinite
control of the Aura's host); `DiscardEffect.previous_subject` (Pulling
Teeth — "that player", with a trigger-event fallback that also unlocks
the "whenever ~ deals damage to a player, that player discards" family);
`SkipNextUntapEffect.subject="clashed_opponent"` (Pollen Lullaby). +34,
0 regressed (the discard family is the bonus). Whole ticket = engine
primitives + oracle handlers + version bump, one batch.
"210": PAR-30 — Suspect (RULE 701.60) one-off shapes, the four
primitive-blocked singletons the PAR-29 keyword trail left. New:
`EffectSpec.condition` key ``previous_target_is_suspected`` (Agrus Kos,
Spirit of Justice — "if it's suspected, exile it. otherwise, suspect it."
as two complementary condition-gated specs, read off the effect's own
resolved target); `RemoveSuspectedEffect` gains ``previous_subject`` /
``attached`` / ``optional`` subject shapes (Deadly Complication's "you
may have it become no longer suspected." routed through
`_request_choose_objects`, action ``"remove_suspected"``); a
`subgrammars` target row for "up to one **other** target creature you
control" + `_batch_attack_group_filter` / `_any_attacking_matches`
``is_suspected`` (Clandestine Meddler). Airtight Alibi hand-authored
(ETB untap + hexproof-EOT + un-suspect on the Aura host; a static +2/+2
and a ``cant_become_suspected`` `grant_keyword` slug `RulesEngine.
suspect` honours — the only card printing that prohibition). +4, 0
regressed.
"211": PAR-30 — RULE 701.10 exchange-control residue, the cross-target
legality predicates. `ExchangeControlEffect` gains resolve-time
``shares_type`` ("…that share[s] a card/permanent type with it" — Daring
Thief, Legerdemain, Role Reversal, Shifting Loyalties) and
``second_not_greater`` (``"mana_value"`` — Puca's Mischief "with equal or
lesser mana value"; ``"power"`` — Spawnbroker "with power less than or
equal to that creature's power") checks — one more branch on the
existing ``exchangeable`` no-op gate, no `legal_targets`/client change
(the same documented simplification the different-controllers no-op is).
`_exchange_control_two_explicit` / `_exchange_control_multi` regexes gain
an optional `_EXCHANGE_XTARGET_TAIL`; new `subgrammars` rows "target
nonland permanent you control" and "another/other target permanent";
`_EXCHANGE_CONTROL_TARGET_KINDS` widened for the controller-scoped
permanent kinds; a dedicated Spawnbroker row (its comparison sits inside
the second target phrase). +10 (6 exchange cards + 4 "untap another
target permanent" bonus), 0 regressed.
"212": PAR-30 — RULE 701.10 exchange-control residue, closed. The
twelve remaining bespoke singletons, all hand-authored
(`card_registry/special_mechanics.py`) — no new parser recognition, each
shape appears on exactly one card. New engine primitives: `TriggeredAbility.
controller_from_trigger_event` (RULE 603.1's chooser can differ from the
ability's own source's controller — Confusion in the Ranks) +
`ExchangeControlEffect(first_target_kind="trigger_subject")` (the entering
permanent, read off the firing event, never a RULE 115 target of its own);
`permanent_you_neither_own_nor_control` target kind (Conjured Currency);
a `nonlegendary` `creature_filter` key + `ActivationCost.not_during_combat`
(Djinn of Infinite Deceits); `ExchangeControlEffect.destroy_auras_if_
exchanged` (Gauntlets of Chaos) / `.draw_if_neither_controlled` (Modify
Memory) — both RULE 701.10c after-effect riders, gated on the exchange
attempt's own outcome; `ExchangeLifeTotalsEffect.life_difference_at_most`
(Psychic Transfer's pre-effect numeric gate); `TripleExchangeEffect` +
`CreateDelayedTriggerEffect`'s new `capture="target_player"` (Mirror
Mirror's delayed triple swap — life totals, all permanents, and the three
owner-scoped zones); `JuxtaposeEffect` (two greatest-mana-value selection
rounds, tie-break simplified to lowest instance id) and
`CulturalExchangeEffect` (two chained interactive rounds via a new
`_request_choose_objects` action `"gain_control_for"` + payload
`control_recipient_id`, "same number" simplified to independent "any
number"); `ExchangeControlSpellEffect` (RULE 701.10i — exchanging a
permanent for a **spell** still on the stack, Perplexing Chimera's
reflexive `self`+that-spell mode and Sudden Substitution's two
independent targets) alongside a new reflexive-trigger "you may" pause
(`_place_triggers`'s reflexive branch now opens a do/decline choice
instead of placing blind when `TriggeredAbility.optional` is set,
`RulesEngine._pending_trigger_reflexive_target`); `RulesEngine.
enqueue_reflexive_trigger` (refactored out of `_enqueue_pay_cost_then_
trigger`, RULE 603.11's "when you do" as a fresh triggered ability with
its own real target) + `ExchangeControlThenCopyTokenEffect` (Arteeoh,
Dread Scavenger — exchange, then reflexively copy a *third* artifact as
a 1/1 green Squirrel, colour addition undocumented/simplified). Also
fixed a real `Card.as_copy` bug found by execute-testing Arteeoh: `add_
types` naming "creature" never flipped `is_creature`, so a `set_power`/
`set_toughness` override on the result tripped `Card.__init__`'s own
"power/toughness may only be set on creatures" invariant. The whole
**RULE 701.10 exchange-control / exchange-life residue** bullet is now
closed (see PARSER_VERSION 211's entry above for the shared cross-target
predicates). `tests/test_par30_exchange_control_bespoke.py`.
v213 — **Collect Evidence / Forage / Blight activated-body residue**
closed (PAR-30). Parser: the Lorwyn "Champion" cycle's mandatory
``behold_exile`` additional cast cost (`segmenter._ADDITIONAL_COST_
BEHOLD_EXILE_RE`, `ActivationCost.behold_exile`) + a widened
`_RETURN_EXILED_CARD_RE` "to its owner's **hand**" branch
(`ReturnLinkedExileEffect(destination=…)`) → Champion of the Clachan
and Champions of the Perfect MODELED (the latter's hand-authored
stopgap retired); `subject_damages_each_opponent_equal_to_power` (a
trigger-subject-sourced "it deals damage equal to its power to each
opponent" — Champion of the Path + a 6-card SOLO cluster); a
`tap_and_stun` handler ("tap [up to one] target creature and put a
stun counter on it" — Champions of the Shoal + a ~15-card cluster,
with RULE 122.1c stun-counter skip-untap now enforced engine-side in
`RulesEngine.set_tapped`, and `AddCountersEffect.previous_subject`);
`_CONDITIONAL_FLASH_IF_BEHOLD_RE` → `conditional_flash={"controller_
beholds_subtype": …}` (Molten Exhale); `additional_cost={"behold_two_
shared_type": True}` (Celestial Reunion). Engine/hand-authored:
Champion of the Weird (`BlightEffect(target_kind="opponent")` — "target
opponent blights N"); Tenth District Hero (`type_change` gained a
``legendary`` param, new `source_has_subtype` `EffectSpec.condition`
key); Elven Passage (`MayBeholdThenUntapLinkedEffect`); Incinerator of
the Guilty (`CollectEvidenceXThenBoardDamageEffect`); Memory Vampire
(`MemoryVampireCombatEffect` + a `cast_without_paying` fix: the caster
now controls a card cast from another player's graveyard); Conspiracy
Unraveler (`granted_alt_cast_cost` static + `continuous.granted_alt_
cast_cost_for`, an externally-granted RULE 118.9 alt cost the engine's
`alt_cost=True` cast path now scans the battlefield for); Celestial
Reunion (`CelestialReunionSearchEffect`). `tests/test_par30_champion_
behold_exile.py`, `tests/test_par30_collect_evidence_residue.py`.
v214 — **Firebending (RULE ~702.189) grants residue** closed (PAR-30, the
last sub-bullet of PAR-29's parser trail): the "whenever you waterbend,
earthbend, firebend, or airbend" bending-verb trigger (Avatar Aang).
Engine: `EventType.BENT` + `RulesEngine.record_bend` + `GameState.bends_
this_turn` (cleared each `begin_turn`), fired from all four bending
primitives — `RulesEngine.earthbend`, the waterbend additional-cast-cost
payment (RULE 701.67c), `ExileEffect.bend_kind` (airbend — the only
parser-visible change: `handlers._airbend`/`_airbend_trigger_subject`
now emit `"bend_kind": "airbend"`), and a second `ATTACKS` trigger
carrying `effects.RecordBendEffect` on every Firebending creature
(`effect_binder._kw_firebending`). `EffectSpec.condition` gained
`did_all_bends_this_turn` (the reflexive "then if you've done all four
this turn, transform ~"). Avatar Aang is hand-authored (strict
singleton, un-parseable reflexive clause). No card's parser verdict
changes; +1 covered via hand-authoring. `tests/test_par30_firebending_
bending_trail.py`.
v215 — PAR-30 **Waterbend (RULE 701.67) residue**, first pass. Three
shared parser/engine wins the residue cards (and many others) were
blocked on: (1) "Whenever you/an opponent draws their **second** card
each turn, …" (`segmenter._DRAW_CARD_TRIGGER_NTH_RE` → the engine's
existing `is_nth_draw_this_turn` predicate — Faerie Mastermind's
hand-authored shape, now parser-reachable; ~+35, closes The Unagi of
Kyoshi Island whose Ward—Waterbend {4} already resolved via the ward
text-cost fallback). (2) "[another/other] target permanent you control"
→ the real `permanent_you_control` target kind, + `_TAP_TARGET_KINDS`
(closes North Pole Patrol's "{T}: Untap another target permanent you
control"). (3) "up to one **other** target nonland permanent" (a new
`_TARGET_ROWS` row — closes Invasion Submersible's ETB). Plus the
**waterbend {X}** mandatory additional cost: `_ADDITIONAL_COST_
WATERBEND_RE` now matches `{X}` → `{"waterbend": "x"}`, and
`legal_actions` surfaces `has_x`/`max_x` off a mandatory variable
additional cost (`effective_cast_cost` already folds `mana.with_x(x)`,
`x_paid` carries it to the body) — the announcement plumbing Crashing
Wave / Foggy Swamp Visions / Waterbender's Restoration need.
v216 — PAR-30 **reanimator-token residue**, the graveyard-exile-copy
cluster. (1) `non-Aura enchantment card` graveyard target — a new
`_GRAVEYARD_TYPE_FILTERS["non_aura_enchantment"]` + its `_GRAVEYARD_
TYPE_WORD`/`_graveyard_target_kind` wiring — closes **Anikthea, Hand of
Erebos** (the exile→copy segmenter connector + `copy_permanent_previous`
already did the rest). (2) `_COPY_EXCEPT_PT_RE` now emits
`add_types=["Creature"]` when the "…except it's a N/N `<colour>` `<sub>`
**creature** …" clause names the creature type — without it `Card.as_
copy` set P/T on a non-creature original (an enchantment card) and
tripped `Card.__init__`'s RULE 208.1 invariant. (3) new segmenter span
`_EXILE_X_GY_FOR_EACH_CREATE_RE` — "Exile X target creature cards from
your graveyard. For each [creature] card exiled this way, `<create>`" —
routing the follow-up to `copy_permanent` ``referent="previous_each"``
(**Hour of Eternity**) or `create_token` ``count_from_context=
"objects_exiled_this_way"`` (**Midnight Ritual**); `CreateTokenEffect`
gained that `count_from_context` param (closed whitelist). +3 covered.
`tests/test_par30_reanimator_token_residue.py`.
v217 — MEC-52 (first sub-item) — **Sauron, the Necromancer**, and a
RULE 603.4 intervening-if on delayed triggered abilities.
`CreateDelayedTriggerEffect` / `DelayedTrigger` gained a whitelisted
``condition`` dict (`_ALLOWED_CONDITION_KEYS`) re-checked by
`_fire_delayed_triggers` when the ability would go on the stack — "…exile
that token **unless ~ is your Ring-bearer**". Parser: `_COPY_PERMANENT_
PREVIOUS_RE` + the exile→copy connector accept a "tapped and attacking"
prefix (`CopyPermanentEffect` already took `tapped`/`attacking`);
`_COPY_EXCEPT_PT_RE` accepts a trailing "with `<keyword>`" ("a 3/3 black
Wraith with menace" → `extra_temp_keywords`); new when-first
`_delayed_sac_exile_when_first` handler ("At the beginning of the next
end step, sacrifice/exile `<it>`[ unless ~ is your Ring-bearer]") — the
mirror of `_DELAYED_SAC_EXILE_TAIL_RE`, capturing `created_objects`
directly for a "that token" subject (not `previous_or_self`, which would
bake the earlier graveyard target). +1 covered.
`tests/test_mec52_delayed_trigger_condition.py`.
v218 — MEC-52 (Davros, Dalek Creator) — `GameState.life_lost_this_turn`,
the mirror of `life_gained_this_turn` (bumped at `RulesEngine.lose_life`'s
single choke point, reset for every player each `begin_turn`). Feeds a
new `ConditionalEffect` key `opponent_lost_life_this_turn_at_least`
(segmenter `_OPPONENT_LOST_LIFE_SUFFIX_RE` — the *suffix* "…if an opponent
lost N or more life this turn", checked before `match_clause` so the base
token clause can't claim it ungated) and
`FaceVillainousChoiceEffect.subject_min_life_lost` (`_VILLAINOUS_HEADER_RE`
"each opponent **who lost N or more life this turn**"). +1 covered.
`tests/test_mec52_davros_life_lost.py`.
v219 — MEC-49 (per-turn damage-source attribution). "Whenever a creature
**dealt damage by ~ this turn** dies, `<effect>`." (Baron Sengir /
Abattoir Ghoul / Blood Cultist / Sengir Vampire family). New
`GameState.creatures_damaged_by_source_this_turn` — a per-damaged-object
set of source `instance_id`s, recorded by `RulesEngine.deal_damage` for
any damage to a creature (combat or not, infect/wither included), reset
game-wide each `begin_turn` (the per-source hit-set sibling of
`combat_damage_to_players_this_turn`). Segmenter
`_DAMAGED_BY_SOURCE_SUBJECT_RE` → a RULE 603.1 group DIES condition with
`effect_binder._build_group_ok`'s new `damaged_by_source_this_turn`
key (a pure history lookup keyed on this ability's own source, like
`crewed_by_self`). +8 covered. `tests/test_mec49_damaged_by_source.py`.
v220 — MEC-49 (narrowed) — the *replacement* form. `catalogue/
replacements._DIE_TO_EXILE_RE` widened for "if a creature/permanent
**dealt damage by ~ this turn** would die[ this turn], exile it/that
`<x>` instead" → `die_to_exile` `subject="damaged_by_source_this_turn"`,
a new branch in `_die_to_exile_replacement._applies` checking the dying
object against `GameState.creatures_damaged_by_source_this_turn` keyed
on this ability's source. +4 (Kumano, Master Yamabushi / Kumano's
Pupils / Frostwielder / Incendiary Oracle).
v221 — MEC-49 body gaps + bycatch. (1) `gain_life_eq_that_group` — "you
gain life equal to **that creature's** `<char>`" on a *group* trigger
(the wordier sibling of `gain_life_eq_its_group`), + a `toughness=
obj.toughness` snapshot on the DIES/LEAVES event and a
`_characteristic_of_subject` `trigger_subject` branch that prefers the
event's stamped power/toughness (RULE 400.7). (2) the `add_counters`
handler accepts "+N/+N" — Baron Sengir's "+2/+2 counter" modeled as N
+1/+1 counters (`_counter_kind_and_multiplier`, documented
simplification). +8 (Abattoir Ghoul, Baron Sengir, Armor Thrull,
Proper Burial, Shield Sphere, Spirit Shackle, Trostani Selesnya's
Voice, Experiment Five).
v222 — MEC-49 (fully closed) — the Aura-hosted "…dealt damage by
**enchanted creature** this turn" variant (Kumano's Blessing).
`_DAMAGED_BY_SOURCE_SUBJECT_RE` / `_DIE_TO_EXILE_RE` accept "enchanted
creature" as the damage source; `_build_group_ok`'s `via_attached` and
`die_to_exile` `subject="damaged_by_attached_this_turn"` resolve it to
the Aura's `attached_to`. +1. (Vampiric Embrace still needs a "counter
on that creature" body — a dead-on-arrival nonbo, not pursued.)
v223 — MEC-48 — the Specialize digital keyword (Alchemy Horizons:
Baldur's Gate). `catalogue/keywords.py` gains a `("Specialize", COST)`
row (parser recognition of a bare "Specialize {cost}" line);
`effect_binder._specialize_activated_ability` binds it to a real
sorcery-speed "{cost}, Discard a card" activated ability whose body is
`SpecializeEffect` (a persistent `is_specialized` designation +
`EventType.SPECIALIZED` — no characteristic swap, the five specialized
faces aren't in the card seed); `segmenter._TRIGGER_VERBS` gains
"specializes" → `SPECIALIZED`. A "Specialize {cost}. <rider>" line (the
cost-reduction / "activate only if" / alternate-zone riders) is held
UNMODELED by `_SPECIALIZE_WITH_RIDER_RE` rather than greedily
over-claimed. +6 (the bare-cost cards: Gale/Jaheira/Rasaad/Vhal/
Viconia/Wilson).
v224 — MEC-51 (RULE 724) — "you control target opponent/player during
that player's next turn / combat phase" (`catalogue/handlers.py`'s
`_CONTROL_PLAYER_RE` → `EffectSpec("control_player", {"scope": …})`).
`effects.ControlPlayerEffect` installs a `GameState.TurnControl`;
`RulesEngine._advance_turn_controls` runs the `TURN_BEGIN` state machine
and `services/game_session.py` routes the controlled seat's decisions,
priority and turn-based actions to the controller for the window
(`view.acting_as`, hand reveal per RULE 721.2). Cards hand-authored:
Mindslaver / Worst Fears / Sorin Markov (−7) / Emrakul, the Promised
End / Secret of Bloodbending (combat scope). RULE 724.x carve-outs are a
documented simplification.
v225 — PAR-40 (RULE 115/601.2c) — "~ deals N damage to target creature
with flying / …with power 4 or greater" — the creature-quality target
filter `destroy_creature_filter`/`exile_creature_filter` already carried,
extended to *damage*. New `damage_creature_filter` handler
(`_DAMAGE_CREATURE_FILTER_RE` + `_damage_creature_filter`), registered
before the plain `damage` row, reusing `_CREATURE_FILTER_SUFFIX` /
`_creature_quality_filter`; `effects.DealDamageEffect` gained a
`creature_filter` param threaded into its `TargetSpec`. +19 (Leaf Arrow /
Pierce the Sky / Shredding Winds / Collision // Colossus / Centaur Archer
/ Grapeshot Catapult / Skyway Sniper / Thunderbolt / Tangletrap / …).
v226 — PAR-40 (RULE 601.2c) — symmetric mass-damage board wipes: "~
deals N damage to each creature and each player" (`each_creature_and_
player`) / "… to each creature and each planeswalker"
(`each_creature_and_planeswalker`) — two global-scope union selectors
`DealDamageEffect` already resolved, added to `_SELECTOR_WORD_MAP` and
the `damage_selector` handler's regex alternation (the "and each …"
unions first so the bare "each creature" branch can't prefix-match then
fail the fullmatch). No engine change. +27 (Cave-In / Fire Tempest /
Inferno / Star of Extinction / Storm's Wrath / Pestilence Demon / …).
v227 — PAR-40 (RULE 616/701.11) — the "If that creature would die this
turn, exile it instead." rider. `segmenter._DIE_TO_EXILE_SENTENCE_RE`
splits it off the same way `_NO_REGEN_SENTENCE_RE` handles "It can't be
regenerated." — the "before" clause parses on its own, and (only if it
announces a creature/permanent target) a `grant_die_to_exile_this_turn`
spec with `previous_subject=True` is appended.
`GrantDieToExileThisTurnEffect` gained the matching `previous_subject`
mode (arms its `WOULD_DIE`->exile replacement on every
`GameContext.previous_targets` entry, no RULE 115 target of its own).
+12 — Magma Spray / Feed the Flames / Elspeth's Smite / Bleed Dry /
Mawloc / Suplex. PAR-40 fully closed.
v228 — PAR-43 (RULE 613 layer 7c) — the general "~ gets +P/+T for each
<X>" standing self-anthem. `static_handlers._SELF_ANTHEM_FOR_EACH_RE` +
`_SELF_ANTHEM_FOR_EACH_SELECTORS` map a whitelist of "for each …"
quantities that already have a `continuous.count_selector`
(artifacts/creatures/lands/permanents/legendary-creatures/cards-in-hand
you control, artifacts-and/or-enchantments, Equipment attached to it,
+ `<basic land type> you control` → `lands_you_control_of_type_<t>`)
onto a self `anthem` with `power_count`/`toughness_count` — the same
shape the PAR-30 graveyard-subtype row emits. Any unwired quantity
fails closed (an anthem reading an unmodeled count would silently apply
+0). +14 — Akiri Line-Slinger / Goblin Gaveleer / the Nim cycle / Earth
Servant / Deadeye Plunderers. The Aura form ("enchanted creature gets
+P/+T for each …") and the long selector tail stayed open in PAR-43
until v379 (below) closed both.
v379 — PAR-43 closed: the Aura/Equipment form
(`_ATTACHED_ANTHEM_FOR_EACH_RE`, `affects="attached_permanent"` — RULE
613.7c/604.3 already scopes every count to the *affected* creature, so
it needed no new engine support) + ~25 new `continuous.count_selector`
entries shared by both forms via `_for_each_count_selector` (board-wide
Equipment/unscoped Aura/enchantment counts, "other `<X>` you control"
self-exclusion incl. per-subtype, opponent-scoped land/untapped/creature/
poison counts, a generic "`<kind>` counter on ~" → `source_<kind>_
counters` reader, "of its colors", transformed permanents, experience
counters, and a few graveyard-filter siblings). +70, zero regressions.
v229 — PAR-38 — two self-scoped drawback shapes. (1) "~ deals N damage
to **you**" (RULE 109.5): `_SELECTOR_WORD_MAP` + the `damage_selector`
regex alternation gain `"you" -> "controller"`, routing to
`DealDamageEffect`'s existing `"controller"` selector (Fledgling Djinn /
Juzám Djinn / Midnight Reaper / Blade Juggler / Aftershock, +19). (2)
"Skip your draw step." — `static_handlers._SKIP_YOUR_STEP_RE` ->
`EffectSpec("skip_step", {"step": "draw"})`, the oracle-text route to
MEC-38's already-shipped `should_skip_step`/`skipped_steps_for` layer
(Symbiotic Deployment / Wild Wasteland / Yawgmoth's Bargain, +3). +22
total. PAR-38's upkeep-damage `for each`/`unless you pay` riders stay
open.
v230 — PAR-42 — the Innistrad "slow land" life cycle: "~ enters tapped
unless a player has N or less life." `catalogue/lands.py` gains
`_UNLESS_LIFE_RE` → `{"kind": "unless_life", "cmp": "le", "count": N}`;
`RulesEngine.enter_land_tapped` + `predict_land_tapped` get the matching
deterministic branch (untapped iff *any* living player is at/below the
threshold — RULE 614.1 "a player"). +10 (Abandoned Campground / Bleeding
Woods / Lakeside Shack / Peculiar Lighthouse / Razortrap Gorge / …, the
whole 10-card cycle).
v231 — PAR-36 — "Whenever ~ deals damage, you gain that much life." (the
pre-lifelink template). `_DAMAGE_TRIGGER_RE` already parsed the
condition; only the body was blocked. New `gain_life_from_trigger_
amount` handler (`you gain that much life` → `EffectSpec("gain_life",
{"amount_from_trigger_event": "amount"})`), and `GainLifeEffect` gains
the matching `amount_from_trigger_event` param — the gain sibling of
`LoseLifeEffect`/`DealDamageEffect`'s same field, reading the firing
DAMAGE event's `amount`. +17 (El-Hajjâj / Exalted Angel / Horned Cheetah
/ Spirit Link / Vampiric Link / Wall of Hope / …).
v232 — PAR-45 — "target opponent loses N life [and you gain N life]" (the
Blood Artist / Zulaport Cutthroat drain family). The `lose_life`
handler's `who` alternation gains `target opponent` →
`EffectSpec("lose_life", {"target_kind": "opponent"})` (the RULE 115
opponent-restricted player target, already a valid target kind); the
paired "and you gain N life" rides the existing `gain_life` row via the
ordinary connector split — no "drain" effect type needed. +34 (A-Blood
Artist / Zulaport Chainmage / Bump in the Night / Geralf's Messenger /
Vein Ripper / Skymarch Bloodletter / …).
v233 — PAR-36 — "…discards a card at random." (RULE 701.8d). New
`RulesEngine.discard_random` (uniform pick from hand, no chooser — the
random sibling of `discard`/`discard_choice`); `DiscardEffect` gains a
`random` param routing every player-resolution branch to it; the
`discard` / `that_player_discards` handlers gain an optional "at random"
tail. +23 (Hymn to Tourach / Hypnotic Specter / Black Cat / Stupor /
Burning Inquiry / Goblin Lore / Bottomless Pit / Gwendlyn Di Corci / …).
v234 — PAR-41 — "as an additional cost to cast this spell, exile N
[<type>] cards from your graveyard" (RULE 601.2b — Cobbled Lancer /
Headless Skaab / Makeshift Mauler / Abhorrent Oculus). `ActivationCost`
gains `exile_from_graveyard_filter` alongside the Escape-only
`exile_from_graveyard` count; `segmenter._ADDITIONAL_COST_EXILE_
GRAVEYARD_RE` + `_additional_cost_dict` emit a single-key
`{"exile_from_graveyard": {"count", "type"?}}`; `GameEngine._can_pay_/
_pay_additional_cast_cost` gate the cast on the graveyard holding enough
matching cards and exile them (auto-picked). The "exile **x** cards"
variant stays UNMODELED. +9.
v235 — PAR-43 — the single-characteristic CDA: "~'s power is equal to
the number of `<X>`" (Ironroot Warlord / Kolaghan Forerunners / Suki,
Kyoshi Warrior — printed toughness, live-count power) + the rarer
toughness form. `static_handlers._PT_CDA_SINGLE_RE` emits a `pt_cda`
spec with only `power_count` (or `toughness_count`); `continuous.
recompute`'s 7a pass already applies the two independently, so no
engine change. Same `_PT_CDA_SELECTORS` whitelist as `_PT_CDA_RE`. +12.
v236 — PAR-33 — "regenerate enchanted/equipped creature" as an Aura's
own activated ability (RULE 701.16 / 303 — Regeneration / Gaea's Embrace
/ Blessing of Leeches / Dark Privilege / Serpent Skin). New
`handlers._REGENERATE_ATTACHED_RE` → `EffectSpec("regenerate",
{"target_kind": "attached_permanent"})`, routing to `RegenerateEffect`'s
pre-existing `attached_permanent` mode (reads `source.attached_to`
live). No engine change. +14.
v237 — PAR-34 — two static shapes. (1) "Each creature you control with a
+1/+1 counter on it has `<keyword>`." (Abzan outlast cycle) —
`static_handlers._GROUP_COUNTER_GRANT_RE` → `grant_keyword` scoped to
`creatures_you_control` + `has_counter_kind="+1/+1"`; `_SELECTOR_KEYS`
gains `has_counter_kind` so `_selectors` threads it into every
scope-taking factory (`affected_objects` already filtered on it for
MEC-21). (2) The Odyssey-block **Threshold** phrasing: `normalize.
_ABILITY_WORD_RE` strips the "Threshold —" label, and
`_STATIC_CONDITION_RES` gains the subject-verb "N or more cards are in
your graveyard" variant of the existing `control_count` condition. +19.
v238 — PAR-42 — RULE 702.43a **Sunburst**: "~ enters with a +1/+1
counter on it for each color of mana spent to cast it." (Chamber Sentry
/ Crystalline Crawler / Woodland Wanderer / Skyrider Elf).
`catalogue/counters.py`'s `_SUNBURST_ENTRY_COUNTERS_RE` →
`{"colors_spent_scale": True}`; `RulesEngine._apply_entry_counters`
multiplies `count` by `len(GameObject.colors_spent_to_cast)` (the
frozenset the mana-payment solver already records). +9.
v239 — "Players can't gain life." as a standing static (RULE
119.3-adjacent — Forsaken Wastes / Everlasting Torment / Havoc Festival
/ Leyline of Punishment), plus "Your opponents can't gain life."
(Erebos, God of the Dead — `scope="opponents"`) and Sulfuric Vortex /
Rain of Gore's replacement-phrased "if a player would gain life, that
player gains no life instead". New `prevent_all_life_gain` marker
`StaticAbility` (`life_gain_prohibition` layer), consulted by
`RulesEngine.gain_life` via `continuous.life_gain_prohibited_for`. The
turn-scoped burn-spell rider ("Players can't gain life this turn." —
Skullcrack / Call In a Professional) reuses `PreventLifeGainEffect` with
a new `recipient="all"`. +7.
v240 — PAR-40 — "~ deals N damage to each creature without flying [and
each player]." (RULE 601.2c — Earthquake / Fault Line / Tremor / Rolling
Temblor ground-sweeper family). New `damage_each_nonflyer` handler +
`DealDamageEffect.selector_filter` (a `combat.matches_object_filter`
`without_keyword` dict, applied to the `each_creature`/`each_creature_
and_player` iteration only — players in a union selector are never
filtered). Digit or {X} amount. +19.
v241 — "Spells your opponents cast that target ~ cost {N} more to cast."
(RULE 601.2f — Icefall Regent / Boreal Elemental / Sphinx of New Prahv).
`static_handlers._SPELL_COST_TAX_OPPONENTS_TARGET_RE` → `cost_reduction`
with a new `targets_source` param; `continuous.cost_reduction_for` gains
a `targets` arg and skips the tax unless the caster's chosen targets
include this static's own source (`_adjust_cost` threads it through). +4.
v242 — RULE 702.34a's un-keyworded **Heroic** template: "Whenever you
cast a spell that targets ~, `<effect>`." (the whole Theros + GRN + LOTR
Heroic cycle — Akroan Skyguard / Battlewise Hoplite / Hero of Iroas /
Wingsteed Rider / Fabled Hero / Phalanx Leader / Tenth District
Legionnaire). `segmenter._CAST_SPELL_TARGETS_SOURCE_TRIGGER_RE` → a
`SPELL_CAST` trigger with `requires_spell_targets_source`;
`casting_mixin` stamps `target_instance_ids` (a frozenset) on the
SPELL_CAST event, and `effect_binder`'s new predicate checks the bound
ability's own object is among them. **+37** (coverage crossed 40.0%).
v243 — the **Phantom** cycle (Phantom Centaur / Flock / Nantuko /
Nishoba / Nomad / Tiger / Wurm): "If damage would be dealt to ~, prevent
that damage. Remove a +1/+1 counter from ~." `replacements._PHANTOM_
PREVENT_RE` → `prevent_damage` with the new `remove_self_counter`
``rider`` kind (`RulesEngine.apply_prevent_rider` — a fixed count of 1,
unscaled by the prevented amount; the 0/0 base + RULE 704.5g SBA
finishes them once the last counter goes). +7.
v264 — bug report (2026-09-04): "Enchant `<quality>`" now also captures
a printed controller qualifier ("... you control" / "... you don't
control" / "... an opponent controls", RULE 303.4c) as `keyword.
controller` (normalized to "you"/"not_you") instead of discarding it —
`targeting.legal_targets`/`RulesEngine._attachment_legal`'s enchant
dispatch both now enforce it, closing a real targeting-legality gap
(Betrayal's "an opponent controls" restriction let a bot enchant its
own creature). No coverage-count change (a keyword's own MODELED/
UNMODELED classification is unaffected either way) — the parser's own
output shape changed, which is what this lock guards.
v265 — PAR-54: ``Choose N. You may choose the same mode more than once.``
(the Confluence cycle) is a modal header variant. It sets a ``repeatable``
modes flag so the engine offers combinations with replacement rather than
the ordinary distinct-mode combinations.
v266 — PAR-55: ``Choose N. If <condition>, choose <more> instead.``
now emits a closed modal-override IR for kicker/additional-cost, cast-time
subtype/commander, delirium, life-total and descend conditions.  Triggered
modal headers use the same IR, evaluated at their choice point.
v278 — PAR-60 (Secrets of Strixhaven): RULE 702.153 **Magecraft** folds
into `segmenter._CAST_SPELL_TRIGGER_RE` via an optional ``(?:or copy )?``
— "Magecraft — Whenever you cast or copy an instant or sorcery spell, …"
(the ability-word label is already peeled by
`normalize._strip_unregistered_keyword_labels`, making the old
`_MAGECRAFT_RE` whole-line recognizer unreachable). Only the "cast" half
binds (no spell-copy event bus yet). +Archmage Emeritus and the
spellslinger "cast or copy" tail.
v279 — PAR-60 wave 3: "whenever enchanted/equipped creature **attacks or
blocks**, …" (`segmenter._ATTACHED_MULTI_EVENT_RE`) — the two-verb
sibling of `_SELF_MULTI_EVENT_RE` for the Aura/Curse cycles: a
list-valued `event` on a `{"subject": "attached_permanent"}` condition.
+Luminous Wake / Ferocity and the "attacks or blocks, its controller
loses N life" tail whose bodies already parse. Engine-side,
`LoseLifeEffect.selector="attached_permanent_controller"` was added for
the hand-authored Parasitic Impetus.
v280 — PAR-60 wave 4: "when ~ dies, [you gain life and] draw cards equal
to its power/toughness" (Lifeblood Hydra) and "create a number of tapped
Treasure tokens equal to its power" (Goldvein Hydra). New
`DrawCardEffect.amount_from_subject` / `CreateTokenEffect.count_from_
subject`, both routed through `_characteristic_of_subject` so a DIES
trigger reads the RULE 400.7 power/toughness snapshot. +Lifeblood/
Goldvein Hydra, Doom Weaver, Gregor.
v281 — PAR-60 wave 5 / MEC-77: RULE 508.1g **attack tax** — "Creatures
can't attack you unless their controller pays {N} for each creature they
control that's attacking you" (Propaganda / Ghostly Prison / Windborn
Muse). New `EffectRegistry` ``"attack_tax"`` marker static +
`continuous.attack_tax_per_creature_for`, auto-paid in
`combat_mixin.declare_attackers`. The {X}-scaled variants (Collective
Restraint / Sphere of Safety) stay unclaimed. +3 cache.
v288 — MEC-77: RULE 508.1g attack-tax fidelity. The `attack_tax` marker
now reads fixed or `{X}` amounts (Sphere of Safety / Collective
Restraint), with a count selector and the explicit player-or-planeswalker
defender scope Sphere prints. The declaration protocol admits an explicit
decline, leaving attackers undeclared and mana unspent.
v282 — PAR-60 wave 6: **"target nonbasic land"** target kind
(`subgrammars._TARGET_ROWS` + `_SINGLE_TYPE_PERMANENT_KINDS`) — the
engine's `targeting.legal_targets` already had a `nonbasic_land` branch;
only the parser mapping was missing. New `nonbasic_land_you_dont_control`
sibling for the "an opponent controls" form. Plus the "…put it onto the
battlefield **tapped**, then shuffle" tail on the Ghost-Quarter
controller-searches-basic-land follow-up. +~16 cache (Fulminator Mage /
Dust Bowl / Wasteland / Ravenous Baboons / White Orchid Phantom …).
v283 — PAR-60 wave 7: RULE 603.3f "1 or more [other] [nontoken] creatures
[you control] die" batch-death trigger (`segmenter._BATCH_DIES_TRIGGER_
RE`) — modeled as a per-object `DIES` group trigger, **claimed only when
the body carries "This ability triggers only once each turn."** so the
per-object firing collapses to the correct once-per-turn net. +Morbid
Opportunist / Sengir Connoisseur / Vraan / Dramatic Finale / Ghoulish
Procession / Homicide Investigator. The un-limited variants (Great Fierce
Bee, Vengeful Townsfolk) need a real batch aggregate — stay unclaimed.
v284 — PAR-60 wave 8: "a creature **token** you control deals combat
damage to a player" — a `(?P<token> token)?` slot on
`segmenter._DAMAGE_TRIGGER_RE` -> `condition["is_token"]`, bound by a new
positive `want_token` filter in `effect_binder._build_group_ok` (mirror
of `want_nontoken`; re-derives the source's token status from the still-
live acting object, since the DAMAGE event carries none). +Curiosity
Crafter.
v285 — PAR-60 wave 9: "**double the number of [+1/+1] counters on**
<~ / target creature [you control] / each creature you control / it>"
(`handlers._DOUBLE_COUNTERS_RE` → the existing `double_counters_on_
target` effect, extended with `mode` (self / target / each_you_control /
previous_subject) and an optional `kind` filter). ~27 SOLO: +Primordial
Hydra, Kalonian Hydra, Dragonsguard Elite, Growth Curve, Bristly Bill,
Invigorating Surge …
v286 — PAR-60 wave 10: "**target/each player creates a <named> token**"
(`CreateTokenEffect.creators="target"` + a player `target_kind`; existing
`each_opponent`/`each_player`) and "**target player draws N cards, then
discards M cards**" (`_TARGET_PLAYER_LOOT_RE` — emits the `previous_
subject` discard link the bare connector split cannot). Unblocks Prismari
Command's last two modal modes.
v287 — PAR-60 wave 11: "**target creature [you control] has base power and
toughness N/N until end of turn**" — `handlers._BASE_PT_UNTIL_EOT_RE`
widened from the ~/creatures-you-control subjects to a RULE 115 target
(`grant_until` already resolves the target and scopes the parked layer-7b
`pt_set` to those ids). ~59 SOLO: +Quandrix Charm, Creeperhulk-adjacent,
Chef's Kiss-adjacent … the compound "loses all abilities and becomes …
with base P/T" forms (Turn to Frog, Snakeform, Ovinize) stay open.
v289 — PAR-60 wave 13: two small parser widenings. (a) "**[then] you scry
N**" as an effect body — `handlers.scry_or_surveil`'s regex gained an
optional leading `you ` so a trigger body that spells out the (redundant)
subject folds to the same self `scry`/`surveil` EffectSpec (Psychic
Impetus, Clockwork Droid). (b) "**<subtype> spells you cast cost {N}
less/more to cast**" — `static_handlers`'s `_SPELL_COST_TAX_YOU_CAST_RE`
handler routes a single curated creature/Aura/Equipment/Arcane subtype
word to ``spell_subtype`` (already resolved by `continuous.cost_reduction_
for` via `has_subtype`), fail-closed on groupings ("historic"/"commander").
~17 SOLO — the Banneret/Warchief tribal-discount cycle + Transcendent
Envoy [Silverquill deck].
v290 — PAR-60 wave 14: "**whenever you cast a <colour> spell, …**" —
`segmenter._CAST_SPELL_TRIGGER_RE`'s dispatch gained a colour branch
(`_CAST_SPELL_COLOR_WORDS` → `effect_binder`'s existing `cast_of_color`
trigger key, the Runaway Steam-Kin predicate). ~11 SOLO + Balefire Liege
[Lorehold deck] (Cinder Pyromancer, Emberstrike Duo, …). "colorless"
deliberately excluded (membership test, not empty-identity).
v291 — PAR-60 wave 15: "**<subject> gets +x/+x [and gains <kw>] until end
of turn**" — new `handlers._pump_x` (tried ahead of the digits-only
`pump` row) emits the `"x"` power/toughness sentinel that
`RulesEngine._substitute_x` already rewrites to `GameObject.x_paid`.
Symmetric bare form only — a "where X is <board count>" tail stays
fail-closed (a different, `amount_from_count_selector` family). ~6 SOLO:
+Tyvar's Stand and Primal Might [Quandrix deck], Untamed Might.
v292 — PAR-60 wave 16: "**this spell costs {N} less to cast for each
<type> card in your graveyard**" — new `static_handlers._SELF_COST_
REDUCTION_GY_RE` emits `affects="self"` + a `per` graveyard-count
selector `continuous.count_selector` already resolves (+ a new
`instant_or_sorcery_cards_in_your_graveyard` for the one compound).
Single-type / "instant and sorcery" only — "cave", "artifact and/or
creature", "…in exile and in your graveyard" stay fail-closed. ~7 SOLO
(Ghoultree, Molderhulk, Cryptic Serpent, Tolarian Terror, Ore-Scale
Guardian, …); narrows Furygale Flocking [Prismari deck] to one clause.
v293 — PAR-60 wave 17: '**create a … creature token with "when ~ dies,
you gain N life."**' — the STX Pest token's own printed death trigger.
The inline-create-token regex gained a quoted-ability tail alternative;
`CreateTokenEffect.token_dies_gain_life` binds a `dies`→`gain_life`
`TriggeredAbility` onto each token (the triggered-ability sibling of
``grant_self_anthem``). ~5 SOLO (Hunt for Specimens, Professor of
Zoomancy, …); narrows Blight Mound / Feral Appetite / Pest Rescuer
[Witherbloom deck] to their remaining clauses.
v294 — PAR-60 wave 18: a phase trigger's leading RULE 603.4 intervening-if
"**if you control no <subtype>[s]** / **if you don't control a <subtype>
[creature] token**, …" (`segmenter._YOU_CONTROL_NO_SUBTYPE_IF_RE`,
curated `_CONTROL_NO_SUBTYPE_WORDS`) → the trigger's `active_if` as
`control_count` `max=0` over `creatures_you_control_of_type_<subtype>`.
The "…token" qualifier is a documented simplification. +Ophiomancer and
Pest Rescuer [Witherbloom deck]; unwhitelisted words fall through
unchanged (Butterbur's "no Food" still routes to its own handler).
v296 — MEC-78: RULE 603.3f `CARDS_LEFT_GRAVEYARD` batch event plus the
"one or more cards leave your graveyard" trigger grammar (Quintorius,
Field Historian). The common zone-removal choke point emits one snapshot
per exit or one aggregate for an explicitly simultaneous mass return.
v295 — PAR-60 wave 19: "**Attacking <subtype> you control get/have …**"
(Blight Mound, Dire Fleet Neckbreaker, Elderfang Venom, Crossway
Troublemakers). `static_handlers._scope` strips a leading "attacking"
into a new `_Scope.attacking` flag; `_scope_params` folds it into an
`attacking_creatures_you_control[_of_type_<subtype>]` `affects` selector,
with new matching branches in `continuous`'s anthem resolver (the
combat-state sibling of `creatures_you_control_of_type_<subtype>`).
+Blight Mound [Witherbloom deck]; narrows Feral Appetite to one clause.
v297 — PAR-60 wave 20: "**<creature> deals damage to itself equal to its
power**" (Justice Strike / Inner Struggle / Wrack with Madness on a
target; Wave of Reckoning / Solar Blaze as an "each creature" mass form).
`DamageEqualToPowerEffect` gained a `to_self` flag — the dealer is also
the recipient, so no second target, and the "each creature" form has no
dealer target at all (every creature reads its *own* power). 9 SOLO
cache-wide; +Wave of Reckoning [Lorehold deck].
v298 — PAR-60 wave 21: "**you and target opponent each draw N cards**"
(Secret Rendezvous, Sky Crier, Loran of the Third Path, Farsight Adept,
Flumph, Love Song of Night and Day). A `handlers.py` row emitting two
`draw` `EffectSpec`s — one untargeted (the source's controller) and one
`target_kind="opponent"` — resolved in that order. 6 SOLO cache-wide;
+Secret Rendezvous [Silverquill + Lorehold decks].
v299 — ENG-37: `AbilitySpec.validate()` now recurses into **nested**
effect specs. `_clamp_params` and `_validate_condition` previously ran
only over `self.effects` (depth 0), so `MAX_EFFECT_MAGNITUDE` and the
`condition` whitelist were unenforced inside every nested spec list
(`then_specs`, `on_pay_effect_specs`, a modal option's own effects, …).
Recognition is structural rather than name-keyed, plus a
`MAX_SPEC_DEPTH` fail-closed cap. **No parse-behaviour change measured**
— no shipped spec nests an out-of-range amount or an unwhitelisted
nested condition — but the gate can now reject a spec it used to accept,
which is a verdict-affecting change by definition, so the version moves.
v300 — ENG-36: the fifteen hand-written condition prefix/suffix peelers in
`parse_effect_body` became one rule over `_CONDITION_PREFIXES` /
`_CONDITION_SUFFIXES`, and the conditions they emit are now the
**structured** `game/effect_conditions.py` vocabulary
(``{"kind": "kicked", "min": 1}``) instead of the flat legacy keys
(``{"kicked": True}``). **No verdict change**: an A/B of both checkouts
over all 38,123 raw-store cards found 0 coverage differences and 0 spec
differences beyond the respelling itself (159 cards), each verified equal
to what `condition_from_legacy` produces from the old flat form. The
version still moves because the emitted spec content differs, which is
what this hash exists to notice.
v301 — ENG-37: `AbilitySpec` validation now checks the ``condition`` a
composition node (`seq`/`if_else`/`optional`/`for_each`/`bind`) carries in
its ``params`` — a node *branches* on its gate rather than being gated by
it, so the condition does not sit on the spec where `_validate_condition`
was already looking. Scoped to those five types, because ``condition`` is
not one vocabulary across all params (a `combat_restriction` static's is a
combat-time check of its own). **No parse-behaviour change**: this package
emits no composition node yet, so no card's verdict can move — but the
gate can reject a spec it used to accept, which is the same reasoning that
moved the version at v299.
v309 — MEC-78: RULE 701.69a Heal. New ``heal`` effect handler
(`handlers._HEAL_RE` — "heal all damage from ~ / each creature you
control") and a replacement recognizer (`replacements._HEAL_OTHERS_ON_
DAMAGE_RE` — Wolverine, Fierce Fighter's "if damage would be dealt to ~,
instead that damage is dealt, but all other damage already dealt to him
is healed"). `_FIGHT_PRONOUN_RE` widened to accept a personified
legendary's "he/she/they fights" (Wolverine, Abomination — the only two
cards; neither can mean a player). +1 (Wolverine, Fierce Fighter, now
fully MODELED).
v308 — MEC-77: RULE 701.42a Meld. New ``meld`` effect handler
(`handlers._MELD_BODY_RE` — a meld card's `{cost}:` activated-ability
body) and a phase-trigger whole-line recognizer
(`segmenter._MELD_TRIGGER_RE` — "at the beginning of <phase>, if you both
own and control ~ and a creature named X, exile them, then meld them into
Y"), routing to `RulesEngine.meld` / `MeldEffect`. +3 (Gisela, the Broken
Blade; Graf Rats; Hanweir Battlements).
v307 — MEC-76: RULE 701.29a Fateseal. New ``fateseal`` effect handler
(`handlers._fateseal` — "fateseal N" / "you fateseal N"), routing to the
new `RollDie`-adjacent `FateSealEffect` / `RulesEngine.fateseal` (scry on
an opponent's library, `_look_at_top` now threads a `library_owner`
distinct from the chooser). +2 real cards (Spin into Myth, Mesmeric
Sliver's quoted grant).
v306 — MEC-75: RULE 706 rolling a die. New ``roll_die`` effect handler
(`handlers._roll_die` — bare "roll a d20." / "roll a six-sided die." /
"roll two d6."), a RULE 706.3a results-table block handler
(`gate._split_dice_table_block` — "roll a d20." + "<range> | <effect>"
rows, bare or trigger-wrapped, e.g. Contact Other Plane), a
"whenever you roll one or more dice" trigger condition → `DICE_ROLLED`
(`segmenter._PLAYER_TRIGGER_CONDITIONS`), and the advantage/disadvantage
replacement line "if you would roll one or more dice, instead roll that
many dice plus one and ignore the lowest/highest roll"
(`replacements._ROLL_DICE_MODIFIER_RE` → ``roll_dice_modifier``).
v315 - ENG-37 B5: `handlers._reveal_top_conditional` (Goblin Guide's
"defending player reveals the top card ... if it's a land card, puts it
into their hand") now emits a `seq` of `reveal_top` + an `if_else` on
``{"kind": "is_card_type", "of": "revealed"}`` instead of the retired
`reveal_top_conditional_to_hand` fused effect. **No verdict change** -
same one card, different spec shape; the version moves because the
emitted spec content differs, which is what this hash exists to notice.
v316 - ENG-37 B5: `game/effect_conditions.py` gained an `any` combinator
(OR) and an `amount_compare` predicate (two `effect_amounts` measurements
+ an op), and `spec.py` learned to shape-check an `amount_compare`'s
`left`/`right` amount specs (`_validate_amount_spec`). No card's verdict
moves - this only widens the accepted structured-condition vocabulary -
but the parser source hash does, so the version follows.
v317 - ENG-37 B5: `effect_amounts` gained a `trigger_event` kind (read a
numeric field off `GameContext.trigger_event`, e.g. Counterbalance's
"same mana value as the revealed card" vs the SPELL_CAST event), and
`spec.py`'s `_AMOUNT_SPEC_FIELDS` learned its `field` key. Vocabulary
only - no card's verdict moves - but the parser source hash follows.
v355 - PAR-33: attacking-or-blocking targets support exile effects.
v356 - PAR-33: Dragon Throne of Tarkir's quoted activated ability grants
trample/+X/+X to other creatures, with X read from the host's live power.
v357 - PAR-33: combat-qualified creature targets support power-equal
damage from quoted activated abilities (Sinstriker's Will).
v358 - PAR-33: Kaldra Compleat's quoted combat-damage trigger exiles the
damage recipient, including the DAMAGE-event referent resolution.
v359 - PAR-33: The Reaver Cleaver's quoted player-or-planeswalker combat
damage trigger creates Treasure tokens equal to the damage dealt.
v360 - PAR-33: Leyline Immersion's quoted mana grant preserves its
any-combination production and spend-only-to-cast-spells restriction.
v361 - PAR-33: Glowcap Lantern's attached top-library permission combines
with its separately quoted explore-on-attack grant.
v363 - PAR-34: generic recursively quoted group/state abilities now cover
Sliver grants and Threshold bodies, including owner-relative DIES triggers.
v362 - PAR-33: Unquenchable Fury's quoted attack trigger reads the
defending player's live hand size for its damage amount.
v354 - PAR-33: attacking-or-blocking creature targets work across effects.
v353 - PAR-33: quoted grants support counter-scaled combat damage.
v352 - PAR-33: quoted grants can follow attached-permanent keywords.
v351 - PAR-33: quoted anthem grants can combine a keyword and trigger.
v350 - PAR-33: quoted anthem grants can also add a subtype.
v349 - PAR-33: quoted grants can untap all lands their controller controls.
v348 - PAR-33: quoted attack-alone pumps can count nonland permanents.
v347 - PAR-33: quoted grants can add a subtype alongside a spell-cast trigger.
v346 - PAR-33: quoted grants can target a Werewolf creature.
v345 - PAR-33: quoted cumulative upkeep grants synthesize a live upkeep trigger.
v344 - PAR-33: quoted sacrifice grants can use sacrificed toughness.
v343 - PAR-33: quoted grants can create X hasty tokens from the host's power.
v342 - PAR-33: quoted attack grants can target a defending player's creature.
v341 - PAR-33: an attached object can grant two separately quoted abilities.
v340 - PAR-33: quoted grants can create hasty self-copy tokens and exile them.
v339 - PAR-33: quoted grants now admit unscoped each-upkeep triggers.
v338 - PAR-33: quoted damage abilities can tap a colorless damaged target
(Pathway Arrows).
v337 - PAR-33: quoted damage abilities can have a source-subtype amount
override (Sorcerer's Wand).
v336 - PAR-33: named Blood tokens are complete token objects and can be
created from quoted abilities (Ceremonial Knife).
v335 - PAR-33: quoted land abilities can target-pump for each creature
their controller has (Friendly Neighborhood).
v334 - PAR-33: quoted land abilities can grant their controller a
one-shot damage shield (Security Blockade).
v333 - PAR-33: quoted land abilities can untap their host during other
players' untap steps (Urban Burgeoning).
v332 - PAR-33: quoted attack triggers can target another attacking
creature (Iconic Shield).
v331 - PAR-33: quoted triggered abilities can observe their grantee
becoming a spell target (Livewire Lash).
v330 - PAR-33: quoted self-scoped static abilities are regranted to their
host (Giant's Amulet).
v329 - PAR-33: quoted triggered abilities can fire when their grantee
attacks alone (Voltaic Whip).
v328 - PAR-33: quoted abilities can prevent combat damage to their
grantee (Blinding Powder).
v327 - PAR-33: quoted activated damage abilities can target the creature
blocking their grantee (Arc Spitter).
v326 - PAR-33: quoted activated abilities can destroy target Equipment;
the target is constrained through the existing Equipment subtype target
predicate (Manriki-Gusari).
v325 - PAR-33: `UNTAPPED` joins the identity-scoped events that a quoted
Aura/Equipment ability can safely regrant (Well Rested).
v324 - PAR-33: the pre-keyword fight wording (Predatory Urge's two
simultaneous power-damage sentences) emits one atomic `fight` effect.
v323 - PAR-33: `sacrifice_unless_attacked` recognizes Instill Furor's
objective end-step rider against GameObject.attacked_this_turn.
v322 - PAR-33: `sacrifice_unless_pay` recognizes "pay its mana cost" as
a live cost of the affected permanent (Pendrell Flux's quoted Aura grant),
never the granting Aura's cost.
v321 - PAR-33: `handlers.sacrifice_controller` recognizes an ability
controller's untargeted "sacrifice a <permanent>" effect body (including
Inevitable End's quoted Aura grant) over `SacrificeEffect`'s new
controller selector.
v320 - PAR-33: `handlers.copy_your_instant_or_sorcery` recognizes Dual
Casting's quoted activated ability, including the `spell_you_control`
target-legality restriction on the existing `copy_spell` effect.
v319 - PAR-33: `handlers.tap_or_untap` recognizes the real one-target,
resolution-choice clause "[you may] tap or untap target permanent".  It
emits the existing `TapEffect.choose_tap_or_untap` primitive, so quoted
Aura/Equipment grants (Ghostly Touch) recurse through the ordinary grant
path instead of fail-closing at their inner triggered ability.
v318 - ENG-37 B7: `effect_amounts`' `resource` kind gained an `aggregate`
("max"/"min"/"sum" over a `scope`-worth of players) so a `bind` can
measure "the greatest number of cards a player discarded this way"
(Windfall), and `spec.py`'s `_AMOUNT_SPEC_FIELDS` learned the `aggregate`
key. Vocabulary only - no parser handler emits it yet, no card's verdict
moves - but the parser source hash follows.
v380 — PAR-47 closed: the charge-counter add/spend cluster's residual
gaps. `handlers._add_named_counter` (RULE 122.1's named counters) now
accepts `COUNT_X` instead of the plain `COUNT`, so an {X}-cost
activated ability's own "put X charge counters on ~" (Blast Zone,
Ventifact Bottle) is recognized the same way `+1/+1`/`-1/-1` counters
already are. `handlers._pump_x` gains the "-x/-x" polarity alongside
its existing "+x/+x" — Infused Arrows' "remove X charge counters from
~: target creature gets -X/-X" spend clause, plus the wider {X}-cost
removal family it shares no counter connection with at all (Death
Wind, Chill Haunting, Slice from the Shadows, Bane of the Living,
Necropolis Fiend, Retribution of the Ancients, Skullmane Baku, Taigam,
Sidisi's Hand). `handlers._gain_life` now accepts "x" alongside a
literal digit ("you gain X life" — Sphinx's Revelation, Death Grasp,
Alquist Proft, Overrule, Stream of Life, Swallowing Plague, Vigil for
the Lost, Energy Bolt, Oracle of Nectars, Who//What//When//Where//Why),
unblocking Battle at the Bridge's own trailing sentence too. Also
PAR-51 closed: `Storied` (RULE 702.195, +the Hobbit-Dwarves cluster —
Balin/Bifur/Bombur/Dáin/Fíli/Kíli/Ori/Thorin/Óin) recognized as a flag
keyword (`keywords.py`) plus its "as long as you have an enduring
story" condition (`static_conditions.has_enduring_story`,
`Player.has_enduring_story`, `RulesEngine._sba_check_storied`/
`get_enduring_story` — the exact Ascend/city's-blessing shape, RULE
702.131). `normalize._fold_given_name_prefix` widened to fold a
comma-less legendary's given name before " the " (Kaalia-of-the-Vast's
existing " of " sibling), now matched case-sensitively so a common word
sharing a name's spelling ("turn" in "until end of turn" for "Turn the
Tide", "start" in "Jump-start" for "Start the TARDIS") is never folded
— a real self-reference is always printed capitalized. +35, zero
regressions (verified via `parser_probe.py diff`).
v381 — PAR-53 closed: Party (RULE 700.8/702.129, Zendikar Rising).
`continuous.count_selector`'s `"creatures_in_your_party"` branch (the
RULE 700.8 bipartite Cleric/Rogue/Warrior/Wizard matcher) existed but
was never wired to a parser row — new `_SELF_COST_REDUCTION_PARTY_RE`
("this spell costs `<N>` less to cast for each creature in your
party") and `"you have a full party"` → the ordinary `control_count`
predicate at `min=4` (no new condition kind: "full" is exactly the cap
`creatures_in_your_party` can ever return). Also PAR-56 closed:
Teamwork (RULE 702.194) rider grammar beyond the already-shipped modal
"choose both instead" override — found and fixed a **dormant bug** in
that earlier work: `"teamwork_paid"` was never added to
`static_conditions.SUBJECT_FLAGS`, so every "if this spell was cast
using teamwork, `<rider>`" card already counted as `MODELED` while its
rider silently never fired (`condition_holds`'s fail-closed "flag" gate
read as `False` forever) — caught only by an execute-level test, not
coverage measurement. Also widened `static_condition`'s shared
vocabulary with "this/it was cast using teamwork" so the **generic**
trailing "`<effect>`, if/unless `<cond>`" gates recognize it too (a
different grammatical shape than the pre-existing leading-prefix row),
closing Timeline Inquiry. Also PAR-65 closed: parametric-keyword static
grants, starting with Ward `<cost>` (RULE 702.21b) — `continuous.py`'s
grant loop already applied `ward_cost` generically to *any*
`affected_objects` result; the real gap was every keyword-list regex in
this family (`_ATTACHED_ANTHEM_RE`/`_ATTACHED_GRANT_RE`/`_ANTHEM_RE`/
`_GRANT_RE`/`_MULTI_PERMANENT_TYPE_GRANT_RE`) using a bare-word
character class that couldn't even capture "ward {2}"'s braces/digits,
and `_flag_keywords` itself fails closed on any parametric keyword by
design. New `_flag_keywords_and_ward` sibling peels "ward `<cost>`" out
of a keyword list first (so a list mixing Ward with an ordinary flag
keyword still works) and hands the rest to the unmodified
`_flag_keywords`. Also PAR-66 closed: "counters removed this way" as a
resolve-time amount — new `GameContext.counters_removed_this_way`
accumulator (`objects_exiled_this_way`'s counter-removal sibling,
bumped by `RemoveCountersEffect`), a new `RemoveCountersEffect.
self_only`/`kind` shape ("remove all `<kind>` counters from ~" — no
RULE 115 target, one named counter kind so a permanent's *other*
counter kinds survive), and two new `AddManaEffect` params
(`amount_from_context`, the fixed-colour sibling of the existing
`any_amount_from_context` — itself previously reachable only from
hand-authored Culling Ritual, now reachable from oracle text too) plus
`GainLifeEffect.count_selector="counters_removed_this_way"`. +65 total
across this batch, zero regressed.
v382 — PAR-68's only genuine parser-classification change: "teamwork"
joins `normalize._ABILITY_WORD_RE` (RULE 702.194c's "Teamwork —
`<ability>`." label, same reasoning as every other ability-word row —
the label carries no rules meaning of its own, RULE 207.2c). Doesn't
move any card to MODELED on its own (Sol, Advocate Eternal stays
blocked on an unrelated Partner gap), but is a real classification
change (one fewer UNCLAIMED clause on that card), so the version still
bumps per the ledger's own "reused vs parsed" keying. PAR-68's other
four cards (Agent Maria Hill, Virtual Assistant, Helicarrier Strike,
Beast Mode) are hand-authored (`game/card_registry/value.py`) —
+0 by design, no parser handler was written for any of them (each
confirmed a genuine singleton via `parser_probe.py blocked`, no nearby
cluster). +0 parser-modeled, +4 hand-authored this batch alongside
PAR-67's own +3, zero regressed (`python -m pytest -q`, 100
pre-existing unrelated failures unchanged before/after).
v383 closes PAR-69 (Doctor's companion, RULE 702.124m — the third
partner-ability variant alongside Partner/Choose a Background, same
`_TABLE` FLAG row treatment) and PAR-70 (the Mercadian Masques Rebel/
Mercenary recruiter tutor chain — `_SEARCH_CRITERIA`'s new `subtype`
qualifier maps "a rebel/mercenary permanent card" onto the existing
`"search"` `EffectSpec`, no new engine primitive). +3 and +17
respectively, +20 total, zero regressed (`parser_probe.py diff`); also
fixes a pre-existing, unrelated bug found while proving PAR-70
end-to-end: `GameContext._request_search` (`game/effects/core.py`) was
missing the `then_specs` param `RulesEngine._request_search` and
`SearchLibraryEffect.apply` already had (added by PAR-35..42's
`then_specs` plumbing but never threaded through this wrapper), which
made *every* search effect routed through an activated/triggered
ability or a resolving spell raise `TypeError` — 16 previously-broken
tests (`test_search_popular_tutors.py` et al.) now pass.
v384 closes PAR-71 — "that spell's mana value" as a resolve-time amount
referent, extending the already-shipped `amount_from_trigger_event`/
`count_from_trigger_event`/`pt_from_trigger_event` family (every
`SPELL_CAST` event already carries `mana_value`) to `PumpEffect`,
`GainLifeEffect`/`LoseLifeEffect`, `AddCountersEffect`, and two new
fields — `MillEffect.count_from_trigger_event`, `DiscoverEffect.
mana_value_from_trigger_event`. +10. A second, genuinely new referent
was needed for "Counter target spell. `<effect>`, where X is that
spell's mana value." (Hurl into History/Access Denied/Overwhelming
Intellect/Spell Swindle): "that spell" there is the *countered* RULE
115 target, not a trigger event — `segmenter._announces_creature_
target` gained a `counter`-spec case so the connector-split loop opens
`previous_subject_only` rows for it, backed by `DiscoverEffect`'s new
`mana_value_from_subject` (`DrawCardEffect.amount_from_subject`/
`CreateTokenEffect.count_from_subject` already supported it) reading
`effects.core._characteristic_of_subject`'s existing
`"previous_subject_mana_value"`. +4, +14 total, zero regressed
(`parser_probe.py diff`, full cache). Two real cards print the
identical trap and were deliberately left unclaimed rather than
guessed: Imp's Mischief and Draining Whelk (see `Done_Backend.md`'s
PAR-71 entry). Execute-testing this batch (not just parse verdicts)
caught three real bugs, all fixed here: `_characteristic_of_subject`
never unwrapped a "spell"-kind `TargetSpec`'s `StackItem` pick to its
underlying `GameObject` before reading `.card` (silently measuring 0
for every `"previous_subject_mana_value"`/`"previous_subject_power"`/…
reading of a targeted *spell*, not just this batch's new use); and the
`"discover"`/`"mill"` `EffectRegistry` factory lambdas were never
updated to forward the new `DiscoverEffect`/`MillEffect` constructor
params this same batch added, so both were silently dropped at bind
time despite parsing correctly.
v385 closes PAR-72 — Party (RULE 700.8/702.129) generalized from a
cost-reduction "per"/"full party" boolean condition (PAR-53) into the
general resolve-time `amount_from_count_selector`/`count_selector`
family: `continuous.count_selector`'s existing `"creatures_in_your_
party"` branch is now read by ten distinct effect-verb templates
(mana, counter-tax, +1/+1 counters self/target, pump self/target/
multi-target/negative, gain life, token creation, scry, a combined
life-drain, damage single/twice/split-to-controller, an inspect-top
library dig, and a CDA/anthem pair on the static side). Three
primitives gained a param, all pure widening: `GainLifeEffect.
count_selector_multiplier` (every prior `count_selector` gain_life
shape was 1 life per unit; Shepherd of Heroes prints 2),
`ScryEffect.count_from_count_selector`, `InspectTopChooseEffect.
count_from_count_selector`/``count_plus`` (Skyclave Plunder's "X is 3
plus the number of…"); plus `CounterSpellEffect.unless_pays_extra_
selector` (Concerted Defense's dynamic "unless its controller pays {1}
plus an additional {1} for each…") and a `segmenter.py` trailing-
sentence peel folding "This ability costs {N} less to activate for
each…" into the *already-existing*, previously hand-authored-only
`ActivationCost.dynamic_reduction` (Seafloor Stalker is the oracle-text
route to Eiganjo, Seat of the Empire's own primitive). +22 solo cards
plus 2 bonus closures (Stonework Packbeast/Veteran Adventurer print the
same self-type-grant line traced for Burakos, Party Leader), +24 total,
zero regressed (`parser_probe.py diff`, full cache). Acquisitions
Expert was deliberately left UNCLAIMED: its "reveal a number of cards…
you choose one" shape has the *hand's owner*, not the caster, choosing
which cards get revealed — a genuinely different two-step interactive
primitive from `RevealHandChooseDiscardEffect`'s "reveal the whole
hand" template, out of this ticket's "generalize an existing amount"
scope. Execute-testing (not just parse verdicts) caught one real,
previously-latent bug while proving Synchronized Spellcraft's "and X
damage to that creature's controller" half: `DealDamageEffect`'s
`recipient_subject` resolution path read raw `self.amount` instead of
`_amount_for` (the method that actually applies `amount_from_count_
selector`/`amount_from_trigger_event`/`amount_if_target_color`), so any
of those three silently vanished whenever combined with
`recipient_subject` — no shipped card had combined them before now.
v386 closes MEC-86 (Prepared, RULE 723.3a), MEC-87 (Horsemanship, RULE
702.31) and MEC-88 (Banding, RULE 702.22) — three PAR-31…PAR-53-cluster
tickets that each needed a genuine new engine primitive before any
parser handler could be meaningful, filed together under `## MEC` in
BACKLOG.md. MEC-86: the engine primitive (`GameObject.prepared`,
`RulesEngine.make_prepared`, `BecomePreparedEffect`) and the parser
handler for a card's own "~ becomes prepared" trigger body already
existed — the whole ticket was one missing dispatch: "~ enters
prepared." (no "when…") wasn't routed to it. `gate.py`'s per-line loop
now synthesizes the equivalent "when ~ enters, it becomes prepared"
trigger for that bare shape (mirroring the Haunt ETB synthesis just
above it), closing all 22 solo-blocked cards with zero engine changes.
MEC-87: Horsemanship needed real `game/combat.py` wiring (`has_
horsemanship`, wired into `can_block` — it had none despite being a
recognized RULE 702 keyword) plus five parser handlers: the "can't be
blocked by creatures with horsemanship" combat restriction and
"destroy/tap target creature with/without horsemanship" filters widen
two pre-existing small keyword-filter vocabularies
(`static_handlers._FILTER_KEYWORD_WORDS`, `handlers._CREATURE_FILTER_
KEYWORD_WORDS`); "~ deals N damage to each creature with/without
horsemanship" widens the previously flying-only `damage_each_nonflyer`
handler (renamed `damage_each_creature_keyword`) into a small keyword
alternation; "tap 1 or 2 target creatures without horsemanship" (Broken
Dam) is a new multi-target-plus-creature-filter row; "target creature
gets +N/+M and gains horsemanship." (Riding the Dilu Horse, Portal
Three Kingdoms' own "this effect lasts indefinitely" reminder — no
"until end of turn" tail at all) is a new permanent (``rest_of_game``
duration) sibling of `_grant_until`/`_pump_until`, combining an
`anthem` static and a `grant_keyword` static under one `GrantUntilEffect`.
+30 solo cards, zero regressed.
MEC-88: Banding needed the same kind of engine wiring — `has_banding`
plus RULE 702.22j's damage-assignment reroute (`game/engine/
combat_mixin.py`'s `_assign_blocked_attacker`/new `_assign_blocked_
attacker_evenly`: when Banding is involved on either side of a block,
the defending player's even-split order replaces the attacker-
favouring lethal-first-then-trample order — execute-tested via a real
multi-blocker combat, confirmed to actually split evenly rather than
just parse). RULE 702.22c's interactive attacking-*band* declaration
is explicitly out of scope: no MODELED Commander-legal card exercises
it, and "bands with other `<quality>`" collapses to plain Banding
throughout (the quality restriction only matters for that undeclared
mechanic) — the same simplification `static_handlers._quoted_ability_
grant_effects_list`'s new bare `"bands with other .*"` branch and the
hand-authored `card_registry.special_mechanics._master_of_the_hunt`
(a "create a *named* token, then a follow-up sentence grants it a
quoted ability" compound with no existing grammar at all — confirmed a
genuinely separate ~60-card family via `parser_probe.py`, well outside
this ticket, so hand-authored as the sanctioned singleton escape valve
instead) both use. Two more small handlers: `_grant_subtype_target`
("target Bird creature gains banding until end of turn", Soraya the
Falconer — the keyword-only sibling of the existing P/T-only `_pump_
subtype_target`) and `_lose_banding` (a `remove_keyword`-parked `grant_
until`, Shelkin Brownie). +9 solo cards, zero regressed. Four real
cards stay UNMODELED, each blocked by its own separate, non-Banding-
specific template gap traced and left as documented residue rather
than guessed at: Tolaria (a new "activate only during any upkeep step"
RULE 602.5d timing-restriction marker, five-file engine wiring);
Urza's Avenger (a "your choice of `<kw1>`, `<kw2>`, …" modal keyword-
choice grant — a real interactive choice with no existing primitive);
Nature's Blessing (an "instruction A, or `<creature>` gains X instead"
alternative-effect-body shape); Wall of Caltrops (a board-state
conditional trigger counting blockers by creature type). Oddric, Lunar
Marquis (an 11-keyword "the same is true for…" quoted-grant cluster
shared with the MEC-87 Horsemanship residue) stays [PAR-12] bespoke
tail, same as PAR-69's own residue.

v387 is PAR-79's first increment — "<Name>/target creature can't be
blocked this turn" broad recognition. `UnblockableEffect`/the
"unblockable" effect key already existed end to end (ENG-32); this batch
is parser recognition only, three widened shapes: a keyword grant plus
unblockable in one sentence (`_PUMP_KEYWORD_UNBLOCKABLE_RE`, the
keyword-grant sibling of the already-shipped `_PUMP_UNBLOCKABLE_RE`),
"another target attacking creature can't be blocked this turn"
(`_CANT_BE_BLOCKED_TURN_OTHER_ATTACKER_RE`, the unblockable sibling of
`_PUMP_OTHER_ATTACKING_CREATURE_RE`), and an optional "with power N or
less/greater" target-power suffix added to both the new handler and the
pre-existing bare `_CANT_BE_BLOCKED_TURN_RE` (the same suffix
`_GAIN_CONTROL_EOT_RE` already uses). +24, zero regressed
(`parser_probe.py diff`). Confirmed via `parser_probe.py blocked "can't
be blocked this turn"` that ~81 SOLO cards remain, split across several
distinct smaller shapes with no single dominant template left (a
delayed-trigger "return that creature to hand" tail on the Alora cycle,
an activation-cost-reduction rider, a qualified "except by creatures
with `<kw>`" evasion form, a bare-subtype-without-"creature" target, an
unrelated conditional-phase-trigger gap that only incidentally shares
this search phrase, and "another target legendary creature" needing a
`creature_filter` "legendary" key that doesn't exist yet) — see
BACKLOG.md's PAR-79 entry for the residual breakdown rather than
treating this as closed.
v408 is a structural consolidation, not a coverage increment (+0/+0,
`parser_probe.py diff`): PAR-79's "another target attacking creature"/
"[another ]target legendary creature" rows (`_CANT_BE_BLOCKED_TURN_
OTHER_ATTACKER_RE`/`_CANT_BE_BLOCKED_TURN_LEGENDARY_RE`) existed only
because `static_handlers.object_filter` didn't yet recognise "attacking"/
"legendary" as leading flag words the way `combat.matches_object_filter`
already reads them — so it would have mis-guessed "legendary" as a bogus
creature *subtype* (a filter that could never match a real creature) had
those two rows been deleted outright first. Fixed at the axis instead:
`object_filter` now strips a leading "tapped"/"attacking"/"blocking"/
"legendary" word itself (`_OBJECT_FILTER_FLAG_WORDS`) and recurses on the
remainder, so the two dedicated rows became a strict subset of the
general "target `<object-filter phrase>` can't be blocked this turn" row
and were deleted. A third instance of `reference/handler-recipe.md`'s
"decompose into atomic grammar units" lesson (after PAR-78/v393 and
PAR-79/v401) — every other `object_filter` caller (the standing "except
by legendary creatures" static, the "unless you control an attacking
`<X>`" count) gains the same two words for free.
v409 fixes a real, live rules bug found while verifying v408: the
`_TARGET_ROWS` row for "target attacking/blocking/tapped/untapped
creature" (`subgrammars.py`) collapses onto the bare "creature" kind by
design (RULE 115's own precision-loss convention this file already
applies elsewhere) — but nothing preserved the discarded qualifier
elsewhere, so every generic handler reading `resolve_target_kind` alone
(destroy/exile/damage/tap/return_to_hand/pump/connive/add_counters)
silently dropped it. Confirmed via `inspect-db` against the real cache:
Assassinate ("Destroy target tapped creature") parsed `MODELED` but
would destroy *any* creature in an actual game — not a coverage gap, a
wrong-resolution bug on an already-`MODELED` card. New sibling function
`resolve_target_creature_state_filter` (`subgrammars.py`) extracts the
qualifier from the same raw target phrase as a `combat.
matches_object_filter` fragment; 8 handler functions (`_destroy`,
`_exile`, `_exile_until_leaves`, `_damage`/`_damage_x`, `_tap`,
`_return_to_hand`, `_pump_target`'s 13 callers via one shared
`_pump_target_creature_filter` helper, `_add_counters_target_params`,
`_cant_be_blocked_turn`, `_connive_target`) now merge it into their own
`creature_filter`. Two of those regexes (`_pump_subtype_target`/
`_grant_subtype_target`) had a second, independent instance of the same
root shape — their bare `[a-z]+` "subtype" capture blindly accepted
"attacking"/"blocking" as if they were real creature subtypes (a filter
that could then never match anything, RULE 115 target-count 0 — worse
than Assassinate's over-wide match), now routed through the same
function first. `ConniveEffect` (`game/effects/choices_actions.py`)
gained a `creature_filter` constructor param and registry forwarding —
the one card in this sweep (Raffine, Scheming Seer) needing an actual
(small, already-established-shape) engine addition, not just parser
wiring. 87 real MODELED-but-wrong cards fixed, 0 coverage change (all 87
were already MODELED — this corrects the emitted spec, not the
MODELED/UNMODELED verdict), 0 regressed (`parser_probe.py diff`).
v414 closes PAR-115's first increment — `14_` S4's own
"one part failing discards every sibling" disease, attacked the same
incremental way PAR-62 already proved out rather than the ticket's own
"rewrite `parse_effect_body`" framing: "`<destroy/exile/counter/return/
tap X>`. its controller `<verb>` …" is a *referent*, not a connective —
`segmenter._announces_creature_target` already flips `previous_subject=
True` after exactly the right antecedent clauses (built across PAR-18/
30/71), and `EffectHandler.previous_subject_only` already gates a row on
it, so this only adds the rows themselves: `lose_life`/`gain_life`/
`draw` read the referent through `game/effect_operands.py`'s
``{"of": "previous_target", "as": "controller"}`` (the same vocabulary
`game/card_catalogue/swords_to_plowshares.py`/`nature_s_claim.py`
already spell out by hand for one card each), and `mill` reuses
`MillEffect`'s own pre-existing ``selector="previous_subject_controller"``
(built for Broken Ambitions, MEC-50). Two amount forms beyond a flat
number reuse ENG-37's `bind` node the same way `swords_to_plowshares.py`
does: "gains life equal to its mana value" (Illumination), "mills cards
equal to that creature's power" (Grisly Spectacle). `DiscardEffect.
player` gained the same referent-dict resolution `GainLifeEffect`/
`LoseLifeEffect`/`DrawCardEffect` already had via `GameEffect.
_operand_player`; `MillEffect` needed no engine change at all. +34, 0
regressed (`parser_probe.py diff`), including two cards needing no new
grammar at all: Death Bomb (the pre-existing `_NO_REGEN_SENTENCE_RE`
"after" tail already threads `previous_subject` through) and Zulaport
Duelist (`_announces_creature_target`'s generic `_CREATURE_TARGET_KINDS`
scan already covers a `pump` clause's own `target_kind`). The
sacrifice-verb, group-subject ("whenever a creature dies, its
controller discards…"), attached-permanent ("enchanted creature/land",
RULE 303.4c — the referent axis `effect_conditions.subject_of` doesn't
resolve yet, only `static_conditions`'s own separate machinery does),
and conditional ("if `<X>`, its controller loses…") sibling shapes stay
open — real, separately-scoped residue, not attempted this pass; see
`BACKLOG.md`'s PAR-115 entry.
v415 closes PAR-115's own group-subject residue (PAR-117's first
increment): "whenever a `<type>` [you control] `<verb>`, its controller
`<verb2>` …" (Poisonbelly Ogre — "whenever another creature enters, its
controller loses 1 life."), where "its" is RULE 603.1's own group-subject
referent (whichever object satisfied the trigger, a different one every
firing) rather than a creature an earlier clause of the same body
targeted. `effect_conditions.subject_of("entering", ...)` already
resolves it (MEC-28's own `group_subject_only` pronoun gate), so the same
``{"of": "entering", "as": "controller"}`` referent `GainLifeEffect`/
`LoseLifeEffect`/`DrawCardEffect`/`DiscardEffect` already read via
`_operand_player` works unchanged — this only adds the `group_subject_
only`-gated rows, reusing PAR-115's own regexes verbatim, plus one new
`MillEffect.selector="trigger_subject_controller"` (`MillEffect` reads
its player off a bespoke selector string, not `_operand_player`). +1
(Poisonbelly Ogre), 0 regressed (`parser_probe.py diff`). PAR-117's
other four sub-shapes (attached-permanent controller, the sacrifice
verb, a conditional wrapper, an "unless" cost alternative) and this same
group-subject shape's own color-/power-qualified and "attacks you"
variants (Bereavement, Kavu Lair, Hissing Miasma, MacCready — each
blocked on `_trigger_condition()` returning `None` for that phrasing, a
separate RULE 603.1 grammar widening apiece, not this referent) stay
open — see `BACKLOG.md`'s PAR-117 entry.
v416 closes PAR-117's attached-permanent-controller sub-shape:
"whenever enchanted creature/land `<trigger>`, its controller `<verb>`
…" (Contaminated Bond/Corrupted Roots/Sinister Possession/Ragged Veins/
Visions of Brutality/Chronic Flooding/Fate Foretold/Decomposition) —
"its" is RULE 303.4/301.5's *attached host*, a fourth pronoun referent
alongside `previous_subject_only`/`group_subject_only`: the trigger
*condition itself* already names it (`{"subject": "attached_permanent"}`,
`segmenter._ATTACHED_SUBJECT_RE`/`_ATTACHED_MULTI_EVENT_RE`/the
``attached`` groups on `_DAMAGE_TRIGGER_RE`/`_DAMAGE_RECIPIENT_TRIGGER_
RE` already recognized every antecedent in this cluster), not a pronoun
chain within the effect body — so this closes on a new `handlers.
EffectHandler.attached_subject_only` gate, threaded from the trigger
condition rather than from a preceding split clause. New `effect_
conditions.subject_of("attached", ...)` referent (reading ``source.
attached_to``, the resolve-time sibling of `static_conditions._subject`'s
existing standing-condition lookup) lets `GainLifeEffect`/`LoseLifeEffect`/
`DrawCardEffect`/`DiscardEffect` read it through the same ``{"of":
"attached", "as": "controller"}`` operand `_operand_player` already
resolves for `previous_target`/`entering` — no per-class plumbing needed;
`MillEffect` gets a new `selector="attached_permanent_controller"`, the
sibling of `"trigger_subject_controller"` (`LoseLifeEffect.selector` of
the same name already existed, built for the hand-authored Parasitic
Impetus, PAR-60 wave 3 — this was only ever missing the parser row and
the `MillEffect`/`DrawCardEffect` engine reach, not the referent itself).
+8, 0 regressed (`parser_probe.py diff`). PAR-117's remaining residue
(the sacrifice verb, the conditional wrapper, the "unless" cost
alternative, and the group-subject shape's own color-/power-qualified/
"attacks you" variants) is unrelated to this referent and stays open —
see `BACKLOG.md`'s PAR-117 entry.
v417 closes two independent slices of PAR-117's sacrifice-verb residue.
(1) "Its controller sacrifices it at the beginning of the next end
step." (Celestial Sword/Goblin Ski Patrol) is *not* a fourth referent:
RULE 701.17a already makes "sacrifice" inherently self-directed — a
permanent's own controller is the only player who can ever sacrifice
it — so `SacrificeSpecificEffect.apply` never reads a player at all,
only the captured object; "its controller sacrifices it" and a bare
"sacrifice it" (PAR-30's `_DELAYED_SAC_EXILE_TAIL_RE`) compile to the
identical spec. Closed on recognition alone — an optional "its
controller " subject plus third-person "sacrifices/exiles/destroys"
conjugation on the existing regex, no engine change. (2) "Its
controller sacrifices `<N>` [nontoken] `<what>`[ or `<what2>`] of their
choice." (Funeral March — attached-permanent referent; Tainted Aether —
group-subject referent) *is* a real widening: `SacrificeEffect.player`
had never been routed through `GameEffect._operand_player` the way
`GainLifeEffect`/`LoseLifeEffect`/`DrawCardEffect`/`DiscardEffect`/
`MillEffect` already are, so the `{"of": …, "as": "controller"}`
referent silently fell through to `targets[0] if targets else None`.
A second, independent gap surfaced fixing it: `EffectRegistry`'s own
`"sacrifice"` factory lambda never forwarded a parsed spec's `player`
key to `SacrificeEffect.__init__` at all (unlike its `draw`/`gain_life`/
`lose_life`/`discard` siblings, which already do) — the constructor
parameter existed and predates this ticket, but no `EffectSpec` could
ever reach it. Also adds `"creature_or_land"` to `damage_death_mixin.
_matches_permanent_type` (Tainted Aether's own two-word choice — a new
whitelisted combination, not a new predicate). +3 (Celestial Sword,
Funeral March, Tainted Aether), 0 regressed (`parser_probe.py diff`).
Goblin Ski Patrol stays UNMODELED on its own unrelated singleton
("Activate only once and only if you control a snow Mountain." — a
reversed clause order plus a "snow `<land type>`" selector neither
shared by any other cached card, confirmed via `parser_probe.py
blocked`) — left for `singletons.md`. Fade Away/Killing Wave's leading
"for each creature, its controller sacrifices …" (RULE 601.2c's
unscoped per-object iteration, a different shape from the trailing
`_FOR_EACH_SUFFIX_RE` this file already models) and Torment of Venom's
compound "unless they sacrifice `<X>` of their choice or discard a
card" stay open, unrelated to either closure above — see `BACKLOG.md`'s
PAR-117 entry.
v418 closes PAR-117's conditional-wrapper residue — "`<effect>`. if
`<predicate>`, its controller `<verb>` …". The ticket's own note that
this "may fall out for free" once the base `_ITS_CONTROLLER_*` rows
existed was wrong: `segmenter._GENERIC_IF_PREFIX_RE`/`_GENERIC_IF_
SUFFIX_RE` already peeled the "if …," shape and handed the gated
remainder back into `parse_effect_body` with `previous_subject=True`
(proven on all 5 named cards — every one still failed, each on an
unrecognized *predicate* phrase, not a missing referent). Four new
`static_conditions.py` phrase rows, all pointed at `previous_target`
instead of the default `source`: "that creature is legendary" (a new
`is_legendary` kind — neither `is_card_type` nor `is_subtype` covers a
supertype); "that creature was `<color>`[ or `<color2>`]" (Gloomlance) —
no new kind, just the already-shipped `is_color` OR'd via the `any`
combinator (ENG-36); "that creature wasn't dealt damage this turn"
(Faller's Faithful) — a new `was_dealt_damage_this_turn` kind reading
`GameObject.damage_marked`, which RULE 514.2 clears only at cleanup, so
nonzero marked damage anywhere else in the same turn already means
"dealt damage this turn"; and "an `<type>` is destroyed this way"
(Acolyte Hybrid) — no new kind, the already-shipped RULE 608.2 `this_
way` resolution tally (`GameContext.permanents_destroyed_this_way`)
through the generic `amount_compare` context condition, deliberately
*not* re-reading `previous_target` (a "destroy up to one" that chose
zero targets leaves nothing to type-filter, but the tally already
answers "did the destroy happen" directly). +6 (the 4 named cards plus
2 bonus sharing the same two shapes — Gloomwidow's Feast, Smashing
Success), 0 regressed (`parser_probe.py diff`). Soul Reap ("…if you've
cast another black spell this turn") stays UNMODELED: "another" needs a
per-colour, per-turn spell *count* to exclude the resolving spell's own
cast, and `GameState.spell_colors_cast_this_turn` is a set (already
containing this spell's own colour by the time it resolves), not a
count — a real, separate primitive, left open in `BACKLOG.md` rather
than guessed at here.
v419 closes PAR-117's group-subject colour-qualifier residue —
"whenever a `<color>` `<type>` [you control] `<verb>`, …" (Bereavement;
the RTR "Denizen" cycle — Court Street/Foundry Street/Sage's Row/Shadow
Alley Denizen; Ivy Lane Denizen; Sylvan Anthem; Teysa, Orzhov Scion;
Linden, the Steadfast Queen). A single new `color` key on `_GROUP_
SUBJECT_RE`/`_group_subject_condition` (segmenter.py) and `effect_
binder._build_group_ok` (binding/core.py), checked the same "event
snapshot, live-board fallback" way `tword`/`want_nonland` already are.
RULE 400.7 means a DIES-shaped condition (Bereavement, Teysa) needs the
colour actually snapshotted onto the firing event — added alongside the
already-snapshotted `object_types`/`subtypes` in the DIES event's one
firing site (`damage_death_mixin.py`) — since a live re-lookup after the
object has left the battlefield finds nothing; every other event kind
this filter reaches (ENTERS_BATTLEFIELD, ATTACKS) keeps the object
around, so the pre-existing live-lookup fallback already covers those.
+9, 0 regressed (`parser_probe.py diff`). Dire Undercurrents and Yorvo,
Lord of Garenbrig share the same search phrase but stay UNMODELED — the
colour condition itself now parses and fires on both, gated behind a
separate, unrelated unclaimed clause each ("you may have target player
draw a card"; a comparative "if that creature's power is greater than
~'s power" — confirmed via `parser_probe.py card`, neither attempted
here). Justice's "a red creature **or spell** deals damage" is a
different trigger family entirely (`_DAMAGE_TRIGGER_RE`'s creature-or-
spell compound subject), not this one.
v420 closes PAR-117's group-subject power-qualifier residue —
"whenever a creature with power `<n>` or `<less/greater>` `<verb>`, …"
(Kavu Lair — "…enters, its controller draws a card."; the "another
creature you control with power 2 or less enters" template several
creature-support cards share). No new engine primitive: a "with power
`<n>` or `<less/greater>`" fragment already existed in several one-shot
target/damage-filter handlers, reused here as a `_GROUP_SUBJECT_RE`
qualifier; `effect_binder._build_group_ok` gained `min_power`/`max_power`
keys read **live** off the board — unlike the colour axis's DIES-shaped
cards (v419), every verb this filter reaches (ENTERS_BATTLEFIELD,
ATTACKS) keeps the acting object on the battlefield when the condition
is checked, so no RULE 400.7 event snapshot is needed. +17 — far more
than the 15-card search phrase this axis was sized against, since the
regex widening is general and also reached several bonus cards using the
same shape with an unrelated payoff (Garruk's Packleader, Inspiring
Commander, Marketwatch Phantom, Mentor of the Meek, Neighborhood
Guardian, Outcaster Trailblazer, Paleoloth, Snarling Gorehound, Vicious
Clown) — 0 regressed (`parser_probe.py diff`). Six cards sharing the
original search phrase stay UNMODELED on their own separate, unrelated
clause (confirmed via `parser_probe.py card`, none attempted here):
Cavalcade of Calamity/Raid Bombardment's own "the player or planeswalker
**that creature is attacking**" referent; Life Finds a Way's "**populate**"
keyword action; MacCready, Lamplight Mayor, which needs the still-open
"attacks **you**" defending-player axis *as well as* this one; Subira,
Tulzidi Caravanner's granted delayed-trigger-from-a-cost-line grammar;
and Where Ancients Tread's unrecognized "you may have `<name>` `<effect>`"
wrapper.
v421 closes PAR-117's group-subject "attacks **you**" residue axis —
RULE 506.4's defending-player scope on a group ATTACKS condition
(Hissing Miasma). No new engine primitive: the ATTACKS event already
carries a `defending_player_id` (read by `attacked_player_lowest_life_
predicate`'s trigger-level gate, MEC-28); `_GROUP_SUBJECT_RE`/`_group_
subject_condition` (segmenter.py) gained a trailing "you" qualifier and
`effect_binder._build_group_ok` a new `attacks_you` key checking that
same event field against this ability's own controller. +1, 0 regressed.
MacCready, Lamplight Mayor's power-and-attacks-you-qualified second
ability now parses (both axes combine independently), but the card stays
UNMODELED on its unrelated first ability ("it gains skulk" — a
group-subject *self* grant, not an "its controller" referent). Sizing
this axis surfaced a much larger sibling shape, deliberately not
attempted here: "attacks you **or a planeswalker you control**" (RULE
506.4c, 12 SOLO cards) needs a real new event field first — a
planeswalker-kind `combat_defender`'s controller isn't resolved onto the
ATTACKS event at all today (`defending_player_id` is `None` for those
attacks by construction, not a latent bug) — see `BACKLOG.md`'s PAR-117
entry.
v422 closes PAR-117's own Essence Sliver residue — a `DAMAGE`-shaped
RULE 603.1 group-subject condition ("whenever a `<type/subtype>` [you
control] deals [combat ]damage[ to `<recipient>`], its controller
`<verb>`", Edric, Spymaster of Trest; the Sliver "combat damage to a
player" cycle — Essence/Brood/Synapse Sliver). Two independent parser
gaps, both scoped to `_DAMAGE_TRIGGER_RE`'s own dispatch rather than the
already-correct shared group-subject machinery: the dispatch never
passed `group_subject=True` at all (none of PAR-115/117's own
`group_its_controller_*` rows, already shipped for every *other* RULE
603.1 event, were reachable for `DAMAGE`), and the trigger regex's
group-subject branch only recognized `_GROUP_TYPE_WORDS`'s closed
main-type vocabulary — a creature *subtype* ("a Sliver deals damage")
had no route in, unlike the ENTERS/DIES/ATTACKS/BLOCKS family's own
`_GROUP_SUBTYPE_SUBJECT_RE` sibling. A third gap, found diagnosing
Edric/Synapse Sliver: "its controller **may** `<effect>`" had no
composition at all (`_peel_optional` only ever strips a *leading* "you
may") — `game/effects/composition.py`'s `OptionalEffect.player` gained a
referent-dict mode (the same `{"of": …, "as": "controller"}` vocabulary
`GainLifeEffect`/`DrawCardEffect` already read) alongside its existing
"you"/"target" strings, and a new `_MID_BODY_ITS_CONTROLLER_MAY_RE`
composer (segmenter.py) wraps the same `"optional"` node
`_MID_BODY_OPTIONAL_RE`'s plain "you may" already builds. Proving these
end to end surfaced two real correctness traps, not just recognition
gaps: (1) RULE 603.1's "its controller" both *asks* and, once answered,
*acts* — the referent has to survive `OptionalEffect`'s own choice pause
and reach the inner body too, not just the question, so
`_resume_composite_optional` now restores a minimal synthetic
`trigger_event` around the resumed body and a new `_rewrite_optional_
referent_actor` (segmenter.py) threads the same referent onto the
inner `draw`/`create_token` spec's own actor field (`CreateTokenEffect`
gained a `creators="trigger_subject_controller"` value, the `MillEffect.
selector` of the same name's sibling). (2) Rakish Heir/Stensia
Masquerade's bare "put a +1/+1 counter on **it**" collides, at the
`AddCountersEffect` spec level, with an unrelated card naming *itself*
under the identical group condition (Malakir Cullblade's own "…dies, put
a +1/+1 counter on Malakir Cullblade.", folded to "~") — both compile to
the same untargeted spec, so a first cut that rewrote it at bind time
(unable to tell which literal word the clause used) silently broke three
already-shipped tests before being replaced with a narrowly-matched,
`group_subject_only`-gated parser row (`_add_counters_group_subject_it`,
matching only the literal "it") tried before the generic self/"~" row.
A third, deliberately unclaimed shape: "…deals combat damage to **a
creature**, destroy **that creature**…" (Sosuke, Son of Seshiro) needs
the damage *recipient* — a referent distinct from both the group subject
and a same-resolution `previous_target` that this project doesn't model
yet; `delayed_sac_exile_tail`'s generic `previous_or_self` capture would
otherwise silently fall back to the ability's own source, so this one
recipient shape is refused outright rather than guessed (confirmed via
`parser_probe.py diff` staying 0 regressed against the full cache).
+18 (Edric, Essence/Brood/Synapse Sliver, Rakish Heir, Stensia
Masquerade, and 12 bonus cards sharing the widened subtype/group-subject
axis outside this ticket's own search phrase), 0 regressed.
v449 opens PAR-119 (composed trigger-head grammar) with its pilot axis, the
cast-spell filter: `catalogue/spell_phrase.py` + `catalogue/characteristic_
phrase.py` build one `SPELL_CAST` head from shared word tables (multicolored/
colorless/legendary/kicked, colour and type alternations, `with mana value|
power N or greater|less`, `with <keyword>`, "of the chosen color/type",
"from your graveyard / exile / anywhere other than your hand", "you don't
own", "that targets a `<filter>` [you control]", "during your/an opponent's
turn") instead of one regex + dispatch block per combination. Tried only
after every legacy cast row declined, and `when` now reads like `whenever`.
+76 (`parser_probe.py diff`), 0 regressed.
v450 extends PAR-119's composed head to the object events (enters / dies /
attacks / blocks / leaves the battlefield): `catalogue/object_trigger_head.py`
reads one subject noun phrase (`characteristic_phrase.parse_object_phrase` —
adjectives, card types, the generated `subtype_vocabulary`, colours, `with
<qualifier>`, "of the chosen type") × one or two verbs × shared tails, into a
`{"subject": "group", "filter": …}` condition the binder reads through
`combat.matches_object_filter` (last-known values for a departure, RULE
603.10a). Also splits "when X and whenever Y, Z" into two triggers, and lets a
"pay {cost}, then return this card" trigger function from the graveyard. Tried
only after the per-adjective regexes decline. The same head also reads
"<player> sacrifices/discards <object>" (SACRIFICE / DISCARD_CARD, the object
filtered through last-known values) and "<subject> deals [combat|noncombat]
damage [to <recipient>]" (DAMAGE; recipient a player, "an opponent", "you" or an
object phrase). Audits of the newly claimed cards fixed three pre-existing
wrong-but-MODELED shapes: "for each `<counter>` counter on it" under a
self-subject trigger now reads the source's last-known counters, a "for each"
with a printed magnitude above 1 multiplies instead of replacing it, and the
composed group head refuses a bare "it" that would act on the source. +138
(`parser_probe.py diff`), 0 regressed.
v451 closes the doubler axis of PAR-122: `catalogue/trigger_doubler.py` reads
"if a triggered ability of `<subject>` triggers" / "if `<cause>` causes a
triggered ability of a permanent you control to trigger" into one
`trigger_doubler` spec built from a *subject* (a `matches_object_filter` dict
on the doubled permanent, plus "another"/"equipped") and a *cause* (a
trigger-shaped dict answered by the binder's own `_trigger_condition`, so "a
creature you control attacking" means "whenever a creature you control
attacks"), with an `active_if` gate for "as long as …"; the seven hand-authored
doublers were migrated onto it and `TriggerDoublerEffect`'s six flat flags
retired. The legacy tribal rows now accept only real subtypes (from
`subtype_vocabulary`), and the shared grammar reads "commander", "outlaw" and
"historic" for what they are — claimed-but-never-firing "subtype" triggers
(Keleth, Vial Smasher, Traveling Chocobo's cause) now parse correctly. +19,
0 regressed.
v452 opens PAR-120's shared count vocabulary: `catalogue/count_phrase.py` reads a
count phrase ("creatures you control", "creature cards in your graveyard", "lands
your opponents control", "creatures with different powers") with the shared
noun-phrase grammar into a structured `{zone, of, filter, distinct}` selector that
`continuous.count_selector` evaluates through `matches_object_filter`. It feeds
"for each `<count>`" amounts, the generic "where X is the number of …" / "`<life|
cards|damage>` equal to the number of …" bind, and the comparator half of a leading
"if" / "as long as" (`control_count`, and the new `opponent_has_more`) — including
the open-vocabulary "you control a Wizard / an Ajani planeswalker / three or more
Gates" templates the older named row declined. A named condition row that matches but
has no reading no longer blocks the count grammar. A bare "on it" is now refused unless
it names the source or an announced target, and `bind` amounts are shape-checked like
every other measurement. +203 +147, 0 regressed.
v453 adds ENG-47's turn history: every fired event is stamped with its turn
(`GameEvent.turn`, set by `GameState.fire_event`), `GameState.events_this_turn`
walks the log back to the first earlier turn, and a "… this turn" condition —
`catalogue/history_phrase.py` reads it as the head of a trigger in the past tense
("a creature you controlled died", "you haven't cast a spell from your hand",
"two or more nonland permanents entered the battlefield under your control") — is one
`event_this_turn` condition (a trigger-shaped dict, evaluated by the binder's own
predicate over the turn's log) instead of a hand-kept tracker per phrase. +47,
0 regressed.
v454 is a pure de-duplication (PAR-121, no classification change): the four "`<sacrifice
| destroy | tap | exile>` ~ unless you pay `<cost>`" rows became one over the leading
verb; the specs of all 489 cards with "unless you" text are byte-identical before and
after.
v455 fixes two wrong-but-modeled families (PAR-123, PAR-124). Under a group-subject
trigger a bare "it"/"that creature" is the object that fired it while "~" is the
source, yet both parse to one untargeted spec that acts on the source: the parser now
stamps the pronoun reading (`target_kind: "trigger_subject"`, resolved per event by the
binder) on `tap`/`return_to_hand`/`exile`/blink and leaves "~" on the source (Cunning
Evasion, Grazilaxx and Gossip's Talent acted on themselves; Baloth Prime's "untap this
creature" untapped the sacrificed land). And a spell's "whenever … this turn" /
"until end of turn, whenever …" is no longer a permanent-shaped trigger no scan ever
reaches: it is a `create_turn_trigger` effect whose `TurnScopedTrigger` lives on
`GameState` for the turn (RULE 603.7a) — seven claimed cards had been inert. +3.
v456 continues PAR-119's composed heads (+119 with v455's, 3 deliberate corrections).
Attack batches — "whenever you attack with N or more `<creatures>`", "~ and at least N
other creatures attack" (Battalion) — are a count over the whole declaration, so the engine
fires `ATTACKERS_DECLARED` (per attacking player, every attacker) when combat locks in and
the head is one `attackers_declared` spec (object filter × min/max × other × includes-
source). "~ attacks and isn't blocked" reads a new `ATTACKER_UNBLOCKED` event; "attacks
while `<state>`" is read as the same clause's "if `<state>`" through the leading-if
grammar, "while saddled" as the source's own `requires_saddled`. The block relation — "~
blocks a creature with flying", "becomes blocked by …", "blocks or becomes blocked by a
non-Wall creature" — reads the creature(s) on the other side (`related_ids` on BLOCKS /
BECOMES_BLOCKED) through a `related_filter`, and "destroy that creature at end of combat"
under it captures those creatures (`trigger_related`) instead of the source, which the
Basilisk cycle would otherwise have destroyed. Player events — "a player cycles a card",
"an opponent loses life", "you draw your third card in a turn", "you lose life during your
turn" — are one actor-scope × verb × tail grammar (`player_event_head.py`). "whenever A or
B" and "when X and at the beginning of Y" split into independent triggers sharing the body
like "and whenever" always did (an "or" whose right half carries a tail that qualifies both
— "…from anywhere other than your hand" — is refused). Two wrong-but-modeled families
found on the way: "`<A>` if `<C>`. Otherwise, `<B>`." attached B to *"you didn't win a
clash"* whatever C was (Gravelighter, Stolen Vitality, Unholy Annex, …) — it is now one
`if_else` deciding C once, and unclaimed when nothing before it carries a gate — and "If
`<C>`, `<A>` and `<B>`." gated only A. Insatiable Appetite, Pippin's Bravery and Lorehold
Excavation lose their (wrong) coverage until their else branches are modeled. Bodies
reading "that many"/"that creature" off the shared attack event stay unclaimed.
v457: under a group trigger "it gets +N/+N [and gains K] until end of turn" pumps the object
that fired it (`PumpEffect.trigger_subject`, +13) and a spell's "when you next cast an
instant or sorcery spell this turn, copy that spell" is a one-shot turn trigger with
`copy_spell` reading the cast event (+7).
v458 (ENG-47): "can't be countered this turn" is a rule, not a trigger on the cast —
"spells you control can't be countered this turn" (Veil of Summer), "creature spells you
cast this turn can't be countered" (Domri) and "the next `<type>` spell you cast this turn
can't be countered" (Mistrise Village, Insist, Overmaster) are one `cant_be_countered_this_turn`
effect recording an `UncounterableGrant`, so it also covers a spell already on the stack. A
turn-long "whenever `<event>` this turn, `<effect>`" is now also a *sentence* of a larger body
(after an "if C," gate — Ruinous Waterbending — or a first sentence), not only a whole line.
v459 (ENG-47): three more turn-history condition phrases join "gained life"/"card left
graveyard" — "you descended this turn" (RULE 700.11, a permanent card reaching your
graveyard; a token dying does not count), "you created a token this turn", "you committed a
crime this turn" (RULE 700.13, a new `CRIME_COMMITTED` event fired wherever a spell/ability
is put on the stack targeting an opponent, their permanent, or a card in their graveyard).
A phase trigger's own leading "if `<state>`," now reads through the shared
`static_condition` vocabulary generally, not one regex per phrase (Celebration's "if two or
more nonland permanents entered the battlefield under your control this turn", the source for
most of this version's new coverage). Also folds `GameState.spell_watchers` into the ordinary
`create_turn_trigger`/`UncounterableGrant` machinery (Dual Strike's hand-authored entry is
retired — it now parses) and retires ~30 per-effect `amount_from_*`/`count_from_*`/
`amount_if_*` constructor parameters across draw/discard/mill/scry/gain_life/lose_life/
add_counters/pump/create_token/copy_permanent/bolster/earthbend/discover/prevent_damage/
taxed_draw in favour of one `effect_amounts` operand per magnitude (`GameEffect._measured`,
`game/effects/operands.py`) — no coverage change on its own, but real cards previously wired
through a hand-authored fused flag now go through the shared `bind` node instead
(Solitude, Doomsday, Final Punishment, Peer into the Abyss, Esper Sentinel, Tavern Brawler,
Emiel the Blessed, Burning Curiosity, Rousing Refrain, Jeska's Will, Carpet of Flowers,
Rootha, Spoils of Blood).
v464 (MEC-99): "you may choose to have it deal damage equal to its power to `<target>`. if
you do, it assigns no combat damage this turn." (Gaze of Pain's own turn-scoped trigger
body) reuses `effects.DamageEqualToPowerEffect`'s existing subject vocabulary (a new
``"trigger_subject"`` implicit dealer, resolved off `GameContext.trigger_event` the way
every other RULE 603.1 group-subject referent already is) plus a widened
`PreventCombatDamageDealtEffect` (RULE 510.1e's "assigns no combat damage", previously
only reachable as Loafing Giant's own self-only "~" form) — no new engine primitive, only
recognition, +1. Fixes a real, previously-unreachable gap along the way:
`OptionalEffect.apply` only ever captured the RULE 603.1 referent needed to *resume*
correctly (`context.trigger_event`) when the referent was also who gets *asked* ("its
controller may …"); a body needing that referent under a plain "you may" (this card's own
shape — the controller is asked, but the body still has to act as the attacker) silently
resolved against no trigger subject at all once the interactive choice came back. Now
captured whenever `context.trigger_event` names one, regardless of who's asked.
v475 closes PAR-120's "sum-based counts" item — "creatures you control have
total power N or greater/less" as a standing condition (RULE 613.6/603.4)
across all four surfaces (leading "if", trigger "while" tail, trailing
"if", "activate only if"). No new engine primitive: `continuous.
count_selector`'s own `total_power_creatures_you_control` branch already
existed (PAR-60), and `static_conditions.py`'s `control_count` kind
already calls `count_selector` generically for any selector name — a
min/max threshold on a *sum* needs no new condition kind. Two new regex
rows: `static_handlers._STATIC_CONDITION_RES` (covers three of the four
surfaces) and `handlers._ACTIVATION_CONDITION_RES` (the separate,
narrower "activate only if" vocabulary, which doesn't fall back to
`static_condition()`). +91, 0 regressed.
v476 closes PAR-120's combat-scoped "total power" sibling — "you attacked
with creatures with total power N or greater this combat" (the Onslaught-
block "Pack tactics" cluster: Gnoll Hunter, Hobgoblin Captain, Intrepid
Outlander, Minion of the Mighty, Targ Nar, Demon-Fang Gnoll). Same
`control_count` condition kind as v475's board-wide sibling; only
`continuous.count_selector` needed a new selector,
`total_power_attacking_creatures_you_control`, scoped to `GameObject.
attacking` the way `attacking_creatures_you_control` scopes a plain
count. The leading "if" on an ATTACKS trigger already falls back to the
shared `static_condition()` vocabulary generically, so one new regex row
closed the whole cluster at once. +5, 0 regressed.
v477 closes PAR-120's mana-symbol sibling of Adamant's own condition —
"if `<mana symbol[s]>` was spent to cast it/this spell" (Catharsis,
Deceit, Emptiness, Gruul Scrapper, Ogre Savant, Shrieking Grotesque,
Steamcore Weird, Tin Street Hooligan, plus 9 bonus cards sharing the same
shape outside the original search). No new engine primitive:
`GameObject.mana_by_color_spent_to_cast` and the `mana_color_spent_to_
cast_at_least` condition kind both already existed (PAR-95, Adamant's own
word-form "if at least N `<color>` mana was spent to cast it") — one new
regex recognizing the printed-symbol spelling, one or two repeated pips
of the *same* colour enforced via a backreference (a mixed pair like
"{r}{g}" is a different, unclaimed shape, left open). +17, 0 regressed.
v478 recognizes "you control your commander" (RULE 903.4 — the "Loyal"
Commander-legends cycle's phase-trigger leading "if"): a new
`commanders_you_control` selector on `continuous.count_selector`, read
through the same `control_count` condition kind every board-existence
check in this ticket has reused. Loyal Apprentice, Loyal Drake, Loyal
Guardian, Loyal Subordinate, Skyhunter Strike Force, Tyrant's Familiar.
The cycle's "as long as" static form (Angelic Field Marshal and three
siblings) needs a separate, unrelated primitive — a self-pump-plus-
group-grant compound body `static_effect_specs` doesn't recognize at all
yet — left open. +6, 0 regressed.
v479 closes PAR-120's "that player has N or fewer/no cards in hand"
phase-trigger cluster — "at the beginning of each opponent's/each
player's `<step>`, if that player has …, `<effect>`" (Asylum Visitor,
Davriel Rogue Shadowmage, Ghirapur Orrery, Hellfire Mongrel, Hollowborn
Barghest, Lavaborn Muse, Paupers' Cage, Shrieking Affliction). "That
player"/"they" is whoever's step just began (RULE 502.1's active
player) — a new `static_conditions.py` kind,
`active_player_cards_in_hand_at_most`, since the existing
`cards_in_hand_at_most` always reads the ability's own controller, the
wrong player for this per-opponent trigger shape. Kept phase-trigger-
only (not folded into the shared `static_condition()` table) since an
activated ability's own "that player" means something else entirely
(Nezumi Shortfang's previously-targeted opponent) — a shared row would
have silently misread it. The effect bodies ("they lose N life", "that
player draws N cards") needed no new engine primitive at all:
`effect_operands.PLAYER_SCOPES`'s existing `"active_player"` scope
string already resolves generically through `DrawCardEffect.player`/
`LoseLifeEffect.player`. +8, 0 regressed.
v480 gives `static_conditions.py`'s own evaluator the `any` (OR)
combinator `effect_conditions.py` already had for the resolution-time
vocabulary — a static's "as long as …" `active_if` and an "activate only
if" gate call `static_conditions.condition_holds` directly, bypassing
`effect_conditions.py` entirely, so a `{"kind": "any", ...}` condition
had nowhere to be evaluated for either surface no matter how well
`static_condition()` recognized the phrase. `static_condition()` also
gained a generic "`<A>` or `<B>`" fallback (split on the first " or ",
recurse both halves, build the combinator only if both independently
resolve — fails closed on a non-disjunctive "or" the same way an
unrecognized condition always has). First real use: "you control a
desert or there is a desert card in your graveyard" (Desert's Hold, Earth
Rumble Wrestlers, Gilded Cerodon, Sidewinder Naga, Solitary Camel,
Unquenchable Thirst, Wall of Forgotten Pharaohs, Wretched Camel). +8, 0
regressed.
v481 closes the real architectural duplication PAR-120 has flagged at
each of this session's earlier "activate only if" additions (commander,
total power, the desert compound) without ever fixing:
`catalogue.handlers._activation_condition_dict` now falls back to
`static_handlers.static_condition()` once its own closed table declines,
instead of gaining one more hand-copied row per phrase. Every existing
row's own kind spelling is preserved exactly (tried first, unchanged),
so this is zero behaviour change for an already-shipped card — only a
phrase genuinely new to *both* tables reaches the shared vocabulary for
the first time. Also fixed a stale test pin
(`test_par10_activation_conditions.py`) that had documented "activate
only if you control a Plains" as deliberately unrecognized tail work —
it now correctly resolves via the shared count-phrase grammar, same as
"as long as you control a Plains" already did. +59, 0 regressed.
v482 completes PAR-120's P/T-CDA arithmetic: shared amount phrases now
cover sums, multipliers, offsets, card-type unions, mana-value aggregates,
counters on the source, and the Lhurgoyf "that number plus 1" form.
v483 extends PAR-120's shared condition vocabulary with turn histories,
opponent poison, Treasure-sourced cast mana, and attacked/died cost counts.
v484 finishes PAR-120 batches 2–4 around that vocabulary: the effect-only
"the Nth time this ability has resolved this turn" gate (and its "if it's
the second time" ladder); one "costs {N} less for each `<count phrase>`"
row replacing five per-phrase rows; "that many"/"where X is the number of
counters it had" behind a leaving-counter gate; "all creatures you
control"; "you control an X and a Y"; X in "put X counters"; "it" after
create/manifest re-pointed off the source; devotion spelled as mana
symbols and "differently named". Refuses "sacrifice X" costs and "pay {X}.
If you do, put X counters", neither of which the engine can charge.
v485 is PAR-120 batch 6 plus PAR-128. Batch 6: every "the number of `<word>`
you control" emitter reads the shared count grammar (Beacon of Creation,
Avenger of Zendikar, Basilisk Gate, Nomads' Assembly … had counted
*creatures* typed Forest/land/Gate/creature — always 0); one sentence-wide
"where X is" binds both "deals X … and gains X"; the pump-X and bolster-X
phrase tables became the shared amount vocabulary; Kutzil's Flanker reaches
MEC-84's left-battlefield count. PAR-128: the controller scope and "another"
are slots of the shared target grammar, verbs read their kind whitelists
through `target_kind_allowed`, "artifact or enchantment" is no longer any
permanent, "If `<cond>`, A, then B" gates both halves, and "each player /
each opponent / target opponent `<verb>`" is a player-subject slot.
496 (PAR-120): targeted "instead" overrides (magnitude `bind` or a
same-target `if_else`), Infusion/Addendum paragraph joins, animate-with-
quoted-CDA, Angry Mob's turn-split CDA, and the Addendum / Treasure-
activation / "gained N life" conditions.
497 (MEC-98): Alchemy "perpetually gets/gains" — the pump table re-used via
an until-end-of-turn rewrite, plus "creature cards in your hand/library/
graveyard" subjects (`handlers._perpetual_pump_specs`).
498 (PAR-120 close): first-draw reveal triggers (Primitive Etchings,
Rowen), turn-scoped spell cost reductions (Rowan, Scion of War; the "next
spell" family), Ochre Jelly's delayed split copy, "for each … counter on
~", and a cost-paid source's "if it had N counters" (Lost Isle Calling).
499 (ENG-48/ENG-49): "you may pay {X}. If you do, put X counters" is claimed
again (the choice now announces X); an activated ability's cost is read by
`catalogue.cost_text.scan_cost_text` — the grammar `game/costs` charges
from — and a line with any unread cost fragment is left unclaimed instead
of claimed cheaper than printed. The grammar gained "Sacrifice X/N
`<type>s`", "an artifact or creature", typed/random discards, graveyard
exiles, "Exile this card from your graveyard" and "Return ~ to its
owner's hand".
500 (ENG-51): the cost grammar reads qualified/"another" sacrifices, counters
removed from another permanent or of any kind, exert, mill, "discard another
card named ~", typed graveyard exiles, qualified tap-others, returning N
lands, half your life, "tap enchanted creature"; a text the grammar reads
completely counts as a cost even without a symbol the lexical sniff keys
on; "`<cost>` or `<cost>`:" becomes two abilities; Springjack Pasture's
announced-X mana line is claimed.
501 (PAR-112/PAR-127): a leading "for each `<count phrase>`, `<body>`" iterates
objects (the body's "it" is the loop item — Ocelot Pride, Chief Magistrate of
Mercadia); count phrases read "that entered this turn"; a multi-sentence phase
trigger's leading "if" is the ability's RULE 603.4 intervening-if; "target
creature or planeswalker [you don't control]" keeps its planeswalker half.
502 (PAR-119 a): "whenever one / N or more `<objects>` enter / die / leave the
battlefield" is a RULE 603.2c batch head (`EVENT_BATCH`) — the per-object
`_BATCH_DIES`/`_BATCH_ENTER` rows are gone; "that many" off a counting head binds X;
typed "one or more creature cards leave your graveyard".
503 (PAR-119 a): "you discard `<n>` or more [`<type>`] cards" is a DISCARD_CARD batch.
504 (PAR-119 a): "`<n>` or more `<creatures>` deal combat damage to `<a player>`" is a
head over the combat-damage aggregate; "ninja or rogue creatures" shares its noun.
505 (PAR-119 c): "`<a card>` is put into `<whose>` graveyard [from `<origin>`]" and its
"N or more … are put into" batch — `PUT_INTO_GRAVEYARD`, detected per arrival.
506 (PAR-119 d): "[that player] add(s) one mana of any type that land produced"
(`mirror_produced_mana` + player operand), a mana-only `TAPPED_FOR_MANA` body is a RULE
605.1b mana ability on the composed head too, "that land doesn't untap …" = event land.
507 (PAR-119 a): "`<player>` sacrifice(s) 1 or more [other] `<permanents>`" is a SACRIFICE
batch (cost payments are one scope); "1 or more players" is an actor.
508 (PAR-119 a): "for each of them, …" under a batch head iterates its matched members.
509 (PAR-119 a): "leave(s) the battlefield without dying" (LEAVES_BATTLEFIELD ``to_zone``),
"enter … without being played" (a played land's ``played``), "under an opponent's control".
510 (PAR-119 a): subject qualifiers "goaded", "face-down" (new `matches_object_filter`
keys) and "that entered [the battlefield] this turn" in the shared noun-phrase grammar.
511 (PAR-119 migration): the four per-adjective group rows are the composed head,
translated to their flat keys (`legacy_condition`); head verbs gained the legacy
object events; "put into your graveyard from the battlefield" keeps its owner scope.
512 (PAR-130 a): the "target `<X>` that player controls" slot, antecedent-checked against
the trigger head (`_that_player_antecedent_ok`), and a trigger's per-player rounds.
513 (PAR-130 b): a spell's "for each opponent/player" gathers per-player rounds at cast
time (`targeting.spell_target_rounds`), "for any number of opponents" (declinable
rounds), and the no-duration "gain control of target `<permanent>` [. untap it]".
514 (PAR-130 close): activated-ability per-player rounds; a prior target's player/
controller as antecedent; antecedent-gated "that much damage"; generic target-choice
announcements and the optional "have it deal" causative normalization.
515 (PAR-131): the legacy cast / damage / damage-recipient / becomes-target / batch-
attack / player-event trigger rows are retired onto the composed heads (flat keys →
``spell_filter`` / ``spell_cast_from`` / ``condition.filter``; compound player events
as one event list); a self/attached DAMAGE subject's recipient ("to an opponent", "to
a creature") is a trigger-level gate; regranted triggers carry the composed keys.
516 (PAR-131 close): a compound "`<A>` or `<B>`" trigger head becomes one ability
per head when no event can satisfy both; "is put into exile from the battlefield"
(LEAVES_BATTLEFIELD ``to_zone``); "`<phrase>` or a `<phrase>`" noun unions
(``any_of``); "with disturb"; "~ or another …" on the DAMAGE head.
552 (PAR-123 close): a group trigger's "it"/"that `<noun>`" is the firing object for *every*
effect — a clause no row claims is read through the effect's previous-subject row, its
targeted spelling ("destroy it" as "destroy target permanent"), or a second-person spelling
run as the object's controller ("its controller creates …"), behind a
`trigger_subject_referent`; a payment's "if you do" reads the remembered object; conditions
("if it has flying / was attacking / has a counter"), amounts ("equal to that creature's
power", "that many"), counts ("for each creature blocking it", "…shares a creature type with
it"), target filters ("with the same mana value", "other than that creature") and "the
player or planeswalker it's attacking" name it too; "that card" on a dies trigger; a
pronoun after a "~" clause is the source (Fearless Fledgling no longer flies the land).
553 (MEC-106/MEC-107): Gift is a closed parametric keyword with promised/not-promised
conditions, cast-decided branch targets, override and suffix forms, plus the give-a-gift
player-event head; Expend is a numeric player-event head. Gift's real-card residue also adds
multi-target graveyard returns with a mana-value cap, an elliptical target+mass damage clause,
and the chosen-pair "the creature you control" counter referent.
554 (MEC-105): temporary flag-keyword loss, including gain/loss and P/T/loss
compounds, plus the standing attached-permanent P/T-and-loss form.
555 (PAR-134 + PAR-129, both wrong-but-MODELED fixes): a scope adjective that isn't a creature
subtype — state (tapped/untapped/nonattacking), supertype/designation (legendary/nonlegendary/
snow/commander), nontoken, multicolored, modified (RULE 700.9), historic (RULE 700.6), a
"non<colour/type/subtype>" negation — is a `matches_object_filter` dict (`subgrammars.
scope_adjective`) shipped as the static's ``object_filter`` param (and merged into a target /
blocker filter) instead of ``subtype: "Tapped"``; a coordinated list ("Ninja and Rogue
creatures", "snow and Zombie creatures", "saproling creatures and other treefolk creatures")
is an ``any_of``; "Commanders you control" scopes every permanent. A "Keyword — <ability>"
line (Exhaust/Power-up/Boast/Max speed/Solved) whose body isn't modeled is UNMODELED instead of
an inert keyword-line claim (23 cards lost a real ability). Net: +2 covered (General's
Enforcer, Kashi-Tribe Elite), -24 honestly UNMODELED.
556 (MEC-108): RULE 122.1b keyword counters — the thirteen keyword kinds join the named-counter
whitelist (single/group "put a flying counter on …", "remove a menace counter from ~"), a
compound list ("a +1/+1 counter and a lifelink counter on target creature", one `add_counters`
per kind, later ones reading the first's target), "your choice of a … counter or a … counter"
(`add_counters.kind_options`, and the as-it-enters `choose_enter_counter`), "enters with a
+1/+1 counter and a flying counter" / "…a first strike counter" (`extra_counters`), and
"return … to the battlefield with a `<keyword>`/+1/+1 counter on it".
557 (PAR-140): counter-placement residue — "put a `<kind>` counter on **a** creature you control"
(`add_counters.choose_one` over a group selector, a recipient choice at resolution); a negated counter
condition ("if ~ doesn't have a flying counter on it", "has no +1/+1 counters on it" → `source_counters`
``max: 0``) and a "without a `<kind>` counter on it" group filter (`without_counter_kind`; the mass
destroy/exile/return rows' group class now admits "+1/+1"); "it/~/target `<permanent>` becomes a
`<subtype/type>` in addition to its other types [until end of turn]" (a `grant_until` over a layer-4
`type_change`, permanent = `rest_of_game`); "you may remove a `<kind>` counter from ~/it. When/If you do,
…" (`pay_cost_then` whose cost comes off the source, `RulesEngine._source_counter_removal`).
564 (PAR-135 + PAR-121): the named-counter kind is an open axis (`_NAMED_COUNTER_KIND` = any word minus
`_RESERVED_COUNTER_KINDS`; `stun`/`shield` are engine-enforced, RULE 122.1c) and an asymmetric "+0/+1" counter
is its own kind rather than a +1/+1 (layer 7c); "any target that isn't a `<subtype>`/commander" (a quality-tail
slot + `creature_filter` on the `any` pool); "Do this only once each turn." as an *action* limit (a `seq` gated
by `action_unused_this_turn`, with an `action_stamp` where the optional action is accepted — `spec.
fold_action_limit`); "double its/target creature's power" (`PumpEffect.self_multiplier_stat`, group/attached
pronoun rows); additive colours ("a black Zombie in addition to its other colors and types" — a layer-5 `color`
static, and `CopyPermanentEffect.add_colors`); "target Equipment" as a target kind and `attach_chosen` from
oracle text (chosen or implicit destination); "if it's tapped" after a targeting clause reads that pick, and
"tap enchanted creature. … on it" reads the host; "has N or fewer `<kind>` counters" is an upper bound, and the
kindless "has four or more counters on it" counts every kind (both used to read "or more" as a counter's name,
a condition that never held). PAR-121 consolidated (0 of 39,639 clause readings changed): one verb × subject
table, one certain-antecedent connective, one targeted-damage shape, one strict-subset row deleted.
572 (PAR-99): "spells `<you|your opponents>` cast that target `<X>` cost {N} more/less (or an additional N life)
to cast" — one row over the targeted-spell tax: ``~`` is ``targets_source``, anything else the ``if_targets``
OR-list (``you``, a card type, ``commander``, all scoped by "you control" to the static's controller), the life
form is ``cost_reduction.life`` (`continuous.cast_life_tax_for`); `cost_reduction` joined the named-choice
static whitelist (Monastery Siege's Dragons).
573 (PAR-111): Exploit as a real mechanic — the keyword's ETB "you may sacrifice a creature" (`ExploitEffect`, the
``exploit`` choose-action) and `EventType.EXPLOITS`, read by the "~ / a creature you control exploits a `<kind>`
creature" trigger head (`object_trigger_head._parse_exploit_head`); a *grant* of exploit stays unclaimed
(`keywords.UNGRANTABLE_FLAG_KEYWORDS`). "you may have that player lose N life" under a group trigger; "attach it
to target legendary creature you control" (the destination's `creature_filter`); "manifest dread, then attach ~ to
that creature" (`created_objects` handed across the look-at-two pause).
576 (PAR-104): the Mutagen token (`data/tokens.json` + `_NAMED_TOKEN_WORDS`); a comma list of card types in a cast
trigger ("an artifact, instant, or sorcery spell"); Donatello's "those tokens plus a Mutagen token are created
instead" (`additional_named_token`, any named token); "a `<named>` token for each +1/+1 counter on it" under a group
trigger (the `counters` amount reads the leaving creature's snapshot); and the shared pool "target artifact,
enchantment, or creature [with flying / power N or greater]" (`artifact_creature_or_enchantment`, the quality on its
creature members only — `TargetFrame.creature_filter_creatures_only`). The unqualified three-type phrase now gets
that pool instead of the broad "permanent" (which also offered lands), so the library-put and exile-until-leaves
rows that took "permanent" for it (Banishing Stroke, Banishment Decree, Trapped in the Screen) name it too. A
"Solved —" / "Max speed —" gate on a *replacement* is its `active_if` (it used to append an activation marker that
could not bind — Case of the Pilfered Proof), and a two-event group trigger binds (`_subject_event_key`).
578 (PAR-107…114 run 2): an "either/or" additional cast cost with no mana half (`additional_cost["either"]`,
`ActivationCost.either_alt` — Bone Shards, Final Payment, Souls of the Lost) plus a compound single sacrifice type
("a creature or enchantment"/"or land"/"a permanent") and "tap an untapped artifact you control or pay {1}";
`reveal_hand_choose_discard` with a pick `count`/`up_to`/`destination` ("look at target player's hand and choose X
cards", library top / third from the top); "During turns other than yours, `<static>`" (`not_your_turn`) and its
gated self-animation; the Visions flashback discount (`source_in_graveyard`); Magmaquake's "and each planeswalker",
Inflame's `damaged_this_turn` group filter and Cinderclasm's kicked "instead" on a mass hit.
579 (PAR-113 kept mana): "add X / that much / N mana in any combination of colors | {R} and/or {G}", "add that much mana
of any 1 color" and "add {R} or {G}" (`add_mana` ``"ANY"`` narrowed by ``any_color_choices``; a fixed N is N single
picks); "that much" under "whenever one or more creatures you control attack" now measures `ATTACKERS_DECLARED` via a
`bind` (it read `PLAYER_ATTACKED`, which carries no amount, so "gain that much life" gained 0), and a group-filtered
head of that kind fails closed.
580 (PAR-113): "whenever a player / an opponent attacks [with N or more creatures]" is `ATTACKERS_DECLARED` (once per
declaration, not once per defender) with the actor scope (`player_event_head._PLAYER_ATTACKS`); "each of your opponents"
is the `each_opponent` damage selector.
581 (PAR-107/108/110 singletons that were one row away): "with an additional +1/+1 counter" on a graveyard return;
"counter target instant spell, sorcery spell, activated ability, or triggered ability" (the `spell_or_ability`
pool with a spell filter); "defending player mills half their library" (`MillEffect` ``defending_player``);
"return all `<types>` cards from all graveyards … under their owners' control"; "If its/that permanent's mana
value was N or less, …" after a targeting clause (the printed mana value only — power, toughness and keywords are
last-known information), with "return it" bound to that pick (`ReturnSelfToBattlefieldEffect` ``previous_target``);
"put enchanted creature into its owner's library third from the top"; and the mass "exile all/each `<group>` until ~
leaves the battlefield" (the exile links every card it took, `linked_exile_ids`).
582 (PAR-107/108/110/113 run 3): a body that speaks of "that attacking player" / "they" under a player-attack head
runs *as* that player (`trigger_subject_referent` ``acting="event_player"``), with the heads "attacks you / enchanted
player / 1 [or more] of your opponents" (`defender_is_*`; Curses, Jolene, Ellie, Everett) and "instead create those
tokens plus an additional Treasure" (`additional_named_token` ``only_token``); "a card that has an adventure" as a
graveyard-return target, an "as long as you own a card in exile …" condition and a group enters-with-counter filter;
"~ deals N damage to each `<group>` and an additional M damage to each `<group>`"; "the number of colors of mana
spent to cast this spell"; "lose X life" (also the whole "lose life equal to …" family it unlocked). Bug fixed on
the way: in "target player gains 3 life and draws a card" the second verb acted on the controller — it now acts on
the player the first clause chose (a verb with no such reading refuses the sentence), and a shared "where X is …"
with a sacrificed/greatest term binds both halves.
583 (same batch, second increment): "if {w} was spent to cast this spell" (the hybrid cycle: Firespout, Dawnglow
Infusion, Invert the Skies, Unnerving Assault, Revenant Patriarch …), "`<A>` if … and `<N>` damage/life `<B>` if …"
(the second conjunct repeats only the amount noun), "you may have target creature get -2/-2" (14 cards),
"creatures target player controls get +N/+N" (`PumpEffect` ``group_player``), "`<player>` skips their next untap
step / draw step / combat phase" (`SkipNextStepEffect` for another player; a skipped phase skips all its steps),
"N damage to any target and M damage to you", and a "plus the number of" sum after "where X is".
584: an enters trigger's "if {W} was spent to cast it" is a true RULE 603.4 intervening-if (`trigger["active_if"]`,
checked once at trigger time — Revenant Patriarch no longer asks for a target when white was not spent).
585: Surge (RULE 702.117) is an engine mechanic — "if its / this spell's surge cost was paid" reads
`GameObject.surge_cost_paid` as an enters-trigger intervening-if and as a resolving-spell condition
(Reckless Bushwhacker, Tyrant of Valakut, Crush of Tentacles; 3 cards).
586: PAR-145 — Sticker Sheets are NEVER_SUPPORTED by their type line,
including sheets whose oracle text contains only ticket symbols and stats.
587: the "remove N counters from among …" cost reads a list of types and "other" ("from among other
artifacts, creatures, and planeswalkers you control", Tekuthal, Inquiry Dominus) —
`ActivationCost.remove_counters_other` + a `a_or_b_or_c` permanent word.
588: "remove N counters from an artifact or creature you control" — the one-holder phrase takes an "or"
pair (Moxite Refinery), encoded as the `artifact_or_creature` permanent word.
589: "enters with a number of +1/+1 counters on it equal to the amount of mana spent to cast it"
(Kurbis, Harvest Celebrant) -> entry-counters condition ``mana_spent_scale``.
590: "As ~ enters, roll X d6. It enters with a number of +1/+1 counters on it equal to the total of those
results." (Neverwinter Hydra) -> entry-counters condition ``roll_x_dice_sides``.
591: "~ enters with a number of +1/+1 counters on it equal to the number of land cards in all graveyards"
(Centaur Vinecrasher) -> entry-counters condition ``land_cards_in_graveyards``.
592: PAR-100 active-player phase bodies, plural additional draws, other-player
scopes, optional draw/tax, hand-to-library ordering and draw/life prohibitions.
MEC-110: Empower Jace, including quantities bound by the shared X grammar.
595: optional discard-up-to/draw-the-discarded-count shared grammar.
596: instant/sorcery storm grants (Prismari and Ral's emblem).
606: PAR-128 — separate source-excluded land targets from ordinary land targets.
605: MEC-109 — complete Blitz costs, restricted graveyard casts and grants.
607: PLAY-ALL — "counter target activated or triggered ability" as its own clause (Sublime Epiphany's mode).
608: PLAY-ALL — "reveal or control" lands (Temple of the Dragon Queen, Fortified Beachhead): `reveal_types` + `or_control`.
609: PLAY-ALL — the `moved_count` amount's ``card_type`` field ("for each creature card put into a graveyard this way").
610: PLAY-ALL — the `greater_of` amount (``left``/``right``): "A or B, whichever is greater".
611: PLAY-ALL — paired sacrifice cost "Sacrifice a Swamp and a Forest" (`ActivationCost.sacrifice_also`).
612: PLAY-ALL — the equip keyword regex skips "Equip legendary creature".
613: ENG-52 + PAR-148 — `player_or_planeswalker` target kind and `distinct_from_others` stamping for "any other
     target"/"another target" (compound "N damage to X and M damage to Y"); inline token `named <Name>`, leading
     "tapped and attacking" and a quoted triggered ability; batch attack head naming creature subtypes; dig hits
     "onto the battlefield tapped and attacking"; plural self-reference verbs ("whenever Raph & Mikey attack");
     `finality` counter on a graveyard return.
614: ENG-52 — `distinct_from_others` also stamped on pump/destroy/exile/tap/return_to_hand clauses (binder applies it).
615: PAR-148 — "that player or a planeswalker they control" (`defender_planeswalker`), "enters from your hand/graveyard"
     self heads, copy "and that's tapped and attacking", type-union sacrifice in pay-then costs (source excluded for
     "another"), the one-card reveal-and-branch dig ("if it's a creature card, put it onto the battlefield … otherwise").
616: PAR-148 — "you get an experience counter", tokens "for each experience counter you have", and a token-first union
     sacrifice ("a token or a land") read whole by `cost_text._SACRIFICE_RE`.
617: MEC-111 — Rooms (RULE 709.5): "When you unlock this door" (door-scoped trigger), "whenever you fully unlock a Room",
     "unlock a locked door of …"/"lock or unlock a door of target Room you control", "this Room" folded to the source,
     the Eerie label, "unlocked doors among Rooms you control" counts/conditions, the "…unlock doors" spend restriction;
     a Room card's verdict now reads both halves (`_room_halves`), not just the front; "target Room [you control]";
     "put N +1/+1 counters on that creature" after a create/manifest-dread clause.
630: PAR-133 — Powerstone tokens (`data/tokens.json` + `_NAMED_TOKEN_WORDS`; the "can't be spent to cast a nonartifact spell" RULE 605.3a ban).
631: PAR-151 — coin flips (RULE 705): "flip a coin / N / X coins / until you lose a flip" (`coin_flip` recording form), the
     ``coin_won`` branch condition ("if you win/lose the flip", "comes up heads/tails", negated "otherwise"), the
     ``coin_flips`` amount ("for each flip you win/won/lose"), and "whenever you/a player win(s)/lose(s) a coin flip" heads.
632: PAR-151 — per-object flips ("flip a coin for each opponent / creature that isn't a …", "for each blocking creature, flip a
     coin", "each player flips a coin" with per-pass `coin_won` branches), the reflexive "when you win/lose the flip" pair
     (Breeches), delayed flips ("flip a coin at end of combat / the beginning of the next end step"), "~ deals N damage to itself".
633: PAR-160 — a power/toughness bound as a `{TARGET}` quality ("target creature you control with toughness 2 or less",
     `subgrammars._STAT_BOUND_TAIL` -> ``creature_filter`` ``min_/max_power|toughness``, re-checked at resolution, RULE 608.2b);
     "when ~ leaves the battlefield this turn, sacrifice that creature" / "when the creature leaves …, sacrifice ~"
     (Phantasmal Mount, ``create_turn_trigger.bake_previous_objects``).
634: PAR-147 — dice grammar (RULE 706): a die result as an amount ("equal to the result", "where X is the result [minus N]",
     "that/the other result" after "roll two dice and choose one"), result gates ("if the result is 3 or less", "On a 3 or 4",
     "if you rolled 2, 3, or 12", doubles / any-die), per-die "whenever you roll a die / a N or higher / highest natural result",
     "for each even/odd/different result", roll X dice, as-enters roll + counters, results tables with label / pre-effect /
     cost headers and the "indicated effect" style, dice ability-word labels, "mill X cards", "+X/+0".
635: PAR-147 — roll modifiers ("roll a d20 and add / subtract <amount>", RULE 706.4: the result is modified, the natural roll is
     not), the Endeavor halves (search for X / a fixed N basic lands, "return a creature card … with X +1/+1 counters on it",
     "cast an instant or sorcery spell with mana value less than or equal to the other result"), and the results-table rows now
     read the spell's announced X ("Draw X cards"); a table row's "create N of those tokens" repeats an earlier row's token.
636: PAR-147 — target-header results tables: "its controller creates a <token>" after an earlier target (the permanent's
     last-known controller makes it, RULE 608.2h; also closes the destroy/exile + "its controller creates" cards) and
     "~ deals N damage to that creature" (the announced creature, still on the battlefield) as table rows (Contraband Livestock,
     Spiked Pit Trap).
637: PAR-163 — the duration "until the end of your next turn" (RULE 611.2: through the cleanup of the creating player's
     next turn, `durations.owners_next_turn_has_ended`): gain-control-until-your-next-turn (Wyll; Treasure Nabber), exile-a-
     graveyard-card-then-"you may play that card" windows (Practiced Scrollsmith, Rooting Moloch, Scholar of Combustion, Thor,
     Hurl Through Hell), the discard-exile window (Moonstone), each-player top-card windows with any-type mana (Lidless Gaze),
     "Activate only during your turn and only once each turn" (Snowslope Hunter), Adventure-from-graveyard (Mosswood Dreadknight)
     and grant/pump "until the end of your next turn".
639: PAR-165 -- "Activate only during your turn, before attackers are declared." (RULE 602.5d / 508.1) as `ActivationCost.
     only_before_attackers` (own turn, untap..beginning of combat; also gates mana abilities): Alaborn Veteran, Apprentice
     Sorcerer, Cao Cao, Capricious Sorcerer, Cunning Advisor, Fire Bowman, Goblin Firestarter, Hua Tuo, King's Assassin,
     Lu Su, Norwood Priestess, Pang Tong and the other 8 cards of the family.
640: PAR-165 -- the effect bodies of the family's remaining cards: "destroy target tapped nonblack creature" (Stone Catapult),
     "return target black card / legendary creature card from your graveyard to ..." (Xiahou Dun, Loyal Retainers) and
     "return ~ and another target creature to their owners' hands" (Coastal Wizard, Lady Sun).
641: PAR-161 -- "its owner puts it on their choice of the top or bottom of their library" (RULE 401.4) onto
     `owner_puts_on_top_or_bottom` (Desynchronize, Run Behind, Trip Up, Vanish from Sight, Lost in Space, Revenge of the
     Drowned, Diver Skaab, Moonsnare Prototype, Jailbreak Scheme, Run Ashore, Riverwalk Technique, Sudden Setback, Guidance
     Failure, ...) and its "put it on YOUR choice of the top or bottom of its owner's library" siblings (Not Forgotten,
     Arashin Sovereign); Hinder is hand-authored on `counter` + ``library_choice``.
642: PAR-150 -- the plural "up to N / up to X target ..." forms of four effect families opt into
     `_MULTI_TARGET_QUANTIFIER`/`_multi_target_params`: gain control with no duration ("gain control of up to three target
     creatures", Jace, Ingenious Mind-Mage), goad ("goad up to two target creatures"), counter ("counter up to two target
     spells [and/or abilities]", Double Negative, Katara's Reversal), and keyword grants / pumps ("up to four target
     permanents you control gain indestructible", "up to 2 target creatures you control each get +2/+1", "X target creatures
     gain <kw>" with the announced {X} or a ", where X is the number of times ~ was kicked / your devotion to <colour>" count
     via the new `source_kicker_count` / `devotion_to_<colour>` target-count selectors). "those creatures can't block this
     turn" reads every previous target (Sontaran General, Sparkmage's Gambit, Wrap in Flames) and the per-opponent threaten
     row takes the extra "they gain trample, haste, and annihilator 1" keywords (Hideous Taskmaster). "Gain control ... for as long as you control ~"
     (RULE 611.2b; Rangers of Ithilien) rides `GainControlUntilEndOfTurnEffect.while_source`, reverted by
     `RulesEngine._revert_source_bound_control` once the source leaves or is no longer controlled.
643: PAR-126 -- "When(ever) a spell or ability an opponent controls causes you to discard <this card|a card>, ..." (RULE 603.1)
     onto MEC-101's `requires_opponent_caused_discard` trigger on `DISCARD_CARD` (Ajani's Last Stand, Gorilla/Guerrilla
     Tactics, Metrognome, Spiritual Focus), with the graveyard-return bodies ("return it to your hand", Quagnoth; "[gain 2
     life, and] return this card from your graveyard to ... at the beginning of the next end step" as a delayed trigger,
     Mangara's Blessing, Sand Golem) and "that player loses N life" (`LoseLifeEffect.selector="cause_controller"`, Psychic
     Purge); the replacement sibling "If ... causes you to discard this card, put it onto the battlefield instead of putting
     it into your graveyard" (RULE 614.1, Wilt-Leaf Liege) rides `discard_to_battlefield`.
644: PAR-164 -- (1) the damage-amount threshold of "whenever ~ / a source [you control] deals N or more damage [to ...]" and
     "~ / an opponent is dealt N or more damage [by a single source]" (RULE 120.3: the DAMAGE event is one source to one
     recipient, so its `amount` is the compared quantity) as the trigger filter's existing `event_minimums` (Deus of Calamity,
     Dragonborn Champion, Innocent Bystander, Pain Magnification, Spinneret and Spiderling); under a player-recipient DAMAGE
     head "that player" is the damaged player (`damaged_player`), not the damage source's controller. (2) "you may exile it.
     When you do, <effect>" on a dies trigger lowers onto `may_exile_source_then` (RULE 603.12; Paramecia Coloniex, The Balrog
     of Moria, Sandbender Scavengers), with "return target creature card with mana value less than or equal to ~'s power" riding
     `max_mana_value="source_power"`.
645: BUG-1 -- an "Equip ..." line that is more than a bare equip cost is no longer swallowed as a keyword line (RULE 702.6): "Equip
     abilities you activate [of other Equipment | that target ~] cost {N} less to activate" (Bureau Headmaster, Bladehold War-Whip,
     Cloud Planet's Champion, Dwarven Mauler, Helitrooper) and "Equip {N}. This ability costs {M} less to activate for each other
     Equipment you control / +1/+1 counter on the creature it targets" (Plate Armor, Warrior's Blades) now emit a `cost_reduction`
     (`scope="activation"`, `attach_kind="equip"`; `continuous.activation_cost_reduction_for` reads the chosen target). The
     equip keyword's cost regex no longer reads the discount line's {N} (Bladehold War-Whip printed equip {3}{R}{W}). Any other
     target slot (Strong Back's "enchanted creature") stays unclaimed.
     "Equip {N}. Activate only once each turn." (Leather Armor) rides the keyword as `once_per_turn`. "Equip\u2014<non-mana cost>[.
     Activate only once each turn.]" (Demonmail Hauberk, Nightmare Lash, Murderer's Axe, Inventor's Axe, Piston Sledge, Sigil of
     Distinction, Shredder's Armor, ...) carries the cost as text for `costs.parse_activation_cost` (the Ward idiom) when
     `scan_cost_text` fully represents it; a choice or "for each" cost (Bloodthorn Flail, Gavel of the Righteous, Hand of Vecna) is
     unclaimed (also when a "<label> \u2014 " prefix precedes it, Dark Knight's Greatsword); the gate marks any card whose equip/fortify/reconfigure
     keyword carries no cost UNMODELED, and `_keyword_activated_ability` no longer binds a cost-less equip/fortify/reconfigure as {0} (it was a free equip).
646: MEC-117 -- RULE 705.3 / 706 "ignore one" replacements: "If you would flip a coin, instead flip 2 coins and ignore 1." (Krark's
     Thumb), "If you would roll a die, instead roll 2 of those dice and ignore 1 of those results." (Krark's Other Thumb) and "If
     you would roll 1 or more planar dice, instead roll that many planar dice plus 1 and ignore 1." (Ichor Elixir) now lower to the
     `ignore_one` replacement (`replacements._IGNORE_ONE_RE`; engine: `FLIP_COIN`/`ROLL_DICE`/`PLANAR_DIE_ROLL` pre-events).
648: PAR-109 -- the residue of the static/activated-ability batch. (1) "Add ... Spend this mana only to cast `<X>` spells." tags the
     added mana's `add_mana` specs with a RULE 605.3a restriction (`segmenter._SPEND_MANA_SENTENCE_RE`; closed vocabulary: spells,
     creature/instant-or-sorcery/`<type>` and "`<type>` or `<type>`" spells -- Desolation of Smaug, Geosurge, Jaya Ballard,
     Sarkhan Fireblood, Abstract Paintmage; the any-colour pick keeps the restriction). (2) "Whenever ~ blocks or becomes blocked by
     a creature, that creature can't be regenerated this turn." (Lim-Dul's Cohort): `cant_be_regenerated` ``trigger_related`` reads
     the other side of the block, filled by `_retarget_block_relation`; any other head fails closed. (3) "equipped creature gets
     +N/+N for each counter on it" counts every counter on the equipped creature (`total_counters_on_affected`) and the grant tail
     may follow a comma. (4) the plain Equip keyword no longer reads "Equip planeswalker {1}" as the card's creature cost.
     Hand-authored in the same batch: Bone Shaman, Brad Boimler (Eager Ensign), Atalya (Samite Master), Luxior (both).
649: PAR-118 -- "[Draw N cards, then] [you may] exile a [nonland] card from your hand with a number of time counters on it equal to its
     mana value" plus its three printed riders: "If it doesn't have suspend, it gains suspend." (The Eleventh Doctor), "Then target
     opponent does the same. Cards exiled this way that don't have suspend gain suspend." (The Wedding of River Song), and Alaundo
     the Seer's granted last-time-counter cast with the "remove a time counter from each other card you own in exile" sweep.
     One `exile_hand_card` spec (new params) over `exile_hand_choice`; the stamp (`time_counters_on_exiled`) and the sweep
     (`remove_time_counters_from_exile`) ride the pick's then/else specs. +3 cards.
650: PAR-153 -- tapped-and-attacking token copies along their referent axes. `copy_permanent` gains the noun-phrase row
     (a creature-subtype noun, stacked adjectives, "other than ~": Loki the Deceiver, Shaun), "the exiled card" (Phantom
     Steed, `referent="exiled_by_source"`), "copies of it and that are tapped and attacking" (Nacatl War-Pride, with the
     `of: defending` count scope and "must be blocked by exactly one creature"), the "and that's tapped and attacking" tail
     on a pronoun referent (Gyrus), a `for_each` over attacking modified creatures / marked exile cards (Mirror-Style
     Master, Altair), a chosen saddler (Calamity: `choose_objects` `saddlers_only`), the energy sacrifice-unless-pay tail
     (Satya) and a d20 row with "create one of those tokens. You may roll again." (Delina). +10 ticket cards; the shared
     pieces also claim Ambitious Assault, Ashling's/Brigid's Command, Biorganic Carapace, Chishiro, Coastline Marauders,
     Goro-Goro, Kami's Flare, Upriser Renegade, Walking Skyscraper.
651: PAR-152 -- "put/return ... tapped and attacking" placements and the surroundings each card gives them. A pick that
     parks the body (hand, library, opponent's hand) now carries its follow-ups as `placed_effects` (the "it gains ...",
     "return that creature to its owner's hand at the beginning of the next end step", "convert ~ at end of combat" tail
     runs with the placed card as its referent; before, a delayed tail after a hand pick captured the *source*): Strefan
     (sacrifice two Blood tokens, `matches_permanent_word` instead of "any permanent"), Ultra Magnus (convert = transform,
     RULE 701.28), Zara (look at defending player's hand, take a creature under your control), Doors of Durin
     (conditional keyword rows), Fireflux Squad ("you may exile another target attacking creature you control. If you do"),
     Paladin Elizabeth Taggerdy (X is ~'s power), Thunderkin Awakener ("choose target ... with toughness less than"),
     Hans Eriksson (reveal-and-branch with a reflexive fight), Chorale of the Void's placement, Olivia, Crimson Bride (a
     granted RULE 603.8 state trigger), Jocasta / Nemesis Phoenix (return from graveyard attacking; "attacking two or more
     opponents"), The Neutrinos (blink attacking), Zareth San (unblocked attacking Rogue cost, put self from hand attacking,
     "that player's graveyard"), Meandering Towershell / Noctis (exile now, return attacking at the declare attackers
     step; "enters during combat" tail). A creature put into combat joins its source's attack (RULE 508.4a). +35 cards
     (collateral: Arms Race, Swift Warkite, Through the Breach, Killer Instinct, Giant Opportunity, Meneldor, Slip On the
     Ring, Mongrel Pack, Port Inspector, Rakshasa Debaser, Scion of Darkness, Ink-Eyes, Starscream, Zuko, ...).
655: MEC-119 -- Warp costs come from the card's standalone keyword line,
     never a preceding grant or an incompletely supported non-mana cost.
656: MEC-119 -- fail closed when a native Warp cost cannot be carried.
688: PAR-132 -- "for each <object> destroyed/exiled this way, <body>" loops (a `for_each` over the
     resolution's own destroyed/exiled objects; "its controller creates" reads the loop item), and
     "that player / that spell or ability's controller" under a becomes-the-target head (marker
     `event_player_events`, checked by `_event_player_antecedent_ok`). +8 / -0.
689: PAR-132 -- "<tap/sacrifice/return/discard> any number of X. <body> for each X <verb>ed this way" (one
     `choose_objects` pick whose `then_that_many` body is the for-each bind over how many were picked), and
     "<exile ...>. If a [non]creature card was exiled this way, <body>" (new `this_way_pool` condition over
     `GameContext.exiled_objects`).
690: PAR-132 -- "discard your hand[, then draw N]. ... for each card discarded this way" on the same pick, and the
     becomes-the-target bodies "counter that spell or ability" (`CounterSpellEffect` ``target_from_trigger_event=
     "stack_id"``) / "that spell or ability's controller sacrifices a land of their choice" (marker
     `event_player_events`, same antecedent check as v688).
691: PAR-132 -- "<discard/sacrifice ...>. If a [non]land card is discarded this way, <body>" and "<...>. <effect> for each
     [non]<type> discarded / sacrificed this way": a `mark_event_log` window on the source (survives the affected
     player's pending choice) read by the `this_way_pool` condition (pools ``discarded`` / ``sacrificed``) and the new
     `discarded_this_way` / `sacrificed_this_way` amounts (Lord Windgrace, Civilized Scholar, Psychic Miasma,
     Seasoned Pyromancer, Gerrard's Verdict, Visions of Ruin, Voracious Fell Beast). +7 / -0.
692: PAR-132 -- "<sacrifice/discard> any number of X. <body naming that many/much>" (the pick bracketed by a
     `mark_event_log`, each body effect's printed number bound to `sacrificed_this_way` / `discarded_this_way`, so a
     body target is still announced on cast: Landslide, Last-Ditch Effort, Scapeshift, Rites of Spring, Nantuko
     Cultivator, Book Devourer), and the damage-event "that much" bodies: an Aura's "~ deals that much damage to that
     creature['s controller]" / "it deals that much damage to its controller" (`DealDamageEffect`
     ``recipient_subject="attached_permanent_object"``, ``dealer_subject="attached_permanent"``: Binding Agony,
     Backfire, Guilty Conscience, Spiteful Shadows) and "each opponent gains that much life" (Grollub). +11 / -0.
693: PAR-166 -- shared body/state grammar: "where x is the amount of life you gained/lost this turn" as an X source
     (`_WHERE_X_AMOUNT_RE`); a standing "maximum hand size is reduced/increased by N" (`hand_size_modifier`); standing
     colour statements ("~ is all colors", "all creatures are black", "enchanted creature gets +3/+1 and is black")
     as layer-5 `color_change`; "you've cast another spell this turn" (history phrase, `not_reference` spell filter) for
     self cost reductions and resolution conditions; "put a loyalty counter on ~"; the opponent-recipient edict
     "target opponent chooses a <type> they control. Destroy that <type>" (`choose_objects` + `destroy`
     ``previous_subject``); and "~ deals N damage to target player and each creature that player controls"
     (`group_and_players="scoped_player"`). +31 / -0.
694: PAR-166 -- "<you / target opponent / target player / that player / they / defending player> loses half (or a
     third of) their life, rounded up/down" (`lose_life` with a `resource` amount halved in place; the new
     `trigger_player` referent reads the DAMAGE-recipient / combat-batch recipient / ATTACKS defending player, gated by
     the `event_player_events` marker; an acting-player trigger body now measures that player's life, not the source
     controller's) and "where x is half the number of <phrase>, rounded up/down" (a halved count, one X for the whole
     sentence).
695: PAR-167 -- casting-window compositions over existing permission primitives. (1) The targeted graveyard cast
     ("cast target <type> card [with mana value N or less / ≤ ~'s power] from your / an opponent's / a graveyard
     [without paying its mana cost] [this turn / until end of turn]. If that spell would be put into <a> graveyard,
     exile it instead") is one row: colour, mana-value cap, free versus normal cost, one-resolution versus turn-long
     permission and the exile rider are independent axes of `grant_flashback_to_target`. (2) `casting_window.py`: an
     exile clause plus its casting window ("exile the top N cards ... until end of turn, you may cast <filter> spells
     from among them [without paying their mana costs]") as `cast_window_exiled_pool` over the latest exact exile visits
     (cast/play, type filter, free or any-colour mana, window / next turn / as long as exiled / one-resolution offer);
     the pronoun is bound by parsing the pair as one clause, and a trailing condition is refused by the gate. (3)
     "cast a / any number of <type> spell(s) from your hand or graveyard [with mana value <N | that damage | equal to
     <amount> | x or less, where x is <amount>>] without paying its mana cost" (`free_cast_from_hand` gains an amount
     cap, an exact-value flag and `card_query` criteria; "that damage" is gated to a DAMAGE trigger). (4) The turn-long
     "play lands and cast spells from your graveyard" window with its "would be put into your graveyard, exile it
     instead" replacement. (5) "exile cards from the top of your / target opponent's library until ... nonland card.
     [Until end of turn,] you may cast that card without paying its mana cost" as `dig_until` with a cast hit.
     (6) Dynamic filtered own/any-graveyard turn windows survive the source returning; (7) targeted exile followed
     by copying and casting composes with normal/free cost. Exact receipts exclude prior independent exiles.
696: Fail closed on unquantified plural free-cast instructions; their cast count is not represented.
697: Latest-mill selections compose with resolution-local free/normal filtered casting and X caps.
698: Bare plural pool casts offer every eligible card, rather than a single cast.
699: Target-opponent milling preserves the opponent restriction in the shared mill grammar.
700: Permanent casting filters include Battle (RULE 110.4).
701: MEC-126 -- "<effect> target X and each other X that shares a color with it" (Radiance): the clause is read in
     its one-target form and wrapped in the new `target_group` node (target plus every other X sharing a colour
     with it, resolved on resolution; `shares_color_with_reference` filter key), with a trailing "you gain life
     equal to the damage dealt this way" as the node's `then_effects`, and "those creatures get ..." as the
     per-member previous subject. +9 / -0 (Bathe in Light is hand-authored: one colour pick for the group).
702: MEC-127 -- "each player chooses N <permanents> they control" keep-counts: ", then sacrifices the rest" (Razia's
     Purification, Covetous Elegy, Single Combat), ". Destroy the rest" / ". Destroy all other <class>" (Divine
     Reckoning, Fall of the First Civilization, Urza's Sylex) and ". Return all <class> not chosen this way to their
     owners' hands" (Consuming Tide) as `choose_player_objects` ``keep_count`` / ``keep_up_to`` / ``rest_action`` /
     ``victim_filter``; Planar Overlay's land of each basic land type (``act_on_chosen``); and the tails "then you
     create a tapped Treasure token for each creature your opponents control", "then you draw a card for each
     opponent who has more cards in their hand than you" and "players can't cast <types> spells until the end of
     your next turn" (floating `cast_prohibition`). +8 / -0.
703: PAR-168 -- one shared permanent-non-goal policy (cross-game, Alchemy/digital-only, Stickers, Attractions,
     draft/conspiracy, Contraptions) returns Unsupported with a reason before authored/parser coverage.
704: BUG-6 -- the Treasure-per-opponent-creature tail is anchored to the controller; third-person "that player
     creates ..." stays UNMODELED instead of paying the controller. +0 / -0.
705: BUG-7 -- the draw-per-opponent-with-more-cards tail is anchored to the controller; third-person "each
     opponent / target player draws ..." stays UNMODELED instead of drawing for the controller. +0 / -0.
706: BUG-10 -- a flag keyword printed several times on its own keyword line ("Cascade, cascade", "Prowess,
     prowess", "Myriad, myriad") carries ``instances`` on its keyword spec (RULE 113.2c); the binder keeps the count
     and printed Cascade now triggers (RULE 702.85a/c). +0 / -0.
707: PAR-169 -- handler-table shadowing resolved: the generalized group / window / count rows (damage_group,
     tap_all_group, mass_group, return_group, add_pt_counter_group, exile_cast_window, free_cast_zone, destroy,
     pump_target_x_amount, pay_cost_then_general) are primary and the older named-vocabulary rows are declared
     `fallback_for` them (`EffectHandler.fallback_for`, guarded by `test_handler_table_shadowing`); nine legacy rows
     that no cached clause reached were retired, twelve dead rows deleted; previous-selector replay ("those
     creatures") now reads group-form add_counters / damage; a leading-"if" casting window is claimed; the
     target-adjective filter survives a "that player controls" tail; "N mana of any 1 color" is one pick again.
"1141": PAR-300 — counter-qualified destruction and fight targets, and
resolution payments that remove a counter from a controlled permanent or
a fixed number of named counters from the source.
"1142": PAR-300 — battlefield triggers for removal of the last counter of
a named kind, and destruction of an enchanted permanent followed by damage
to its controller.
"1143": PAR-300 — choose any number of counters to remove from a target,
and measure self power boosts from the counters actually removed across
resolution choices.
"1144": PAR-300 — choose a controlled permanent as a source of a counter
while resolving, then apply the payoff only after actual removal.
"1145": PAR-300 — remove one named counter from each of a fixed number
of different controlled permanents, with complete selection before payment.
"1146": PAR-300 — remove one named counter from each of any number of
controlled permanents and grant a same-turn play window to the top cards
exiled in proportion to actual removals.
"1147": PAR-300 — allocate any number of a named counter among eligible
donors before removing the batch, then place counters on the original
source visit using the actual removal tally.
"1148": PAR-300 — bounded group counter removal with a measured draw,
and exact optional group removal that creates a reflexive trigger only
after full payment.
"1149": PAR-300 — reveal the actual card drawn by an instruction and
remove a measured number of counters from the source. The draw receipt
survives replacement decisions.
"1150": PAR-300 — a token copying the source can override its starting
loyalty as a copiable value. Recognize normalized self-reference in the
Kicker gate so Jace, Mirror Mage binds both abilities and its ETB.
"1151": PAR-300 — opponent-controlled planeswalkers and planeswalker cards
in graveyards reuse the shared target vocabulary. Confront the Past uses
the announced X for its graveyard ceiling and twice X for loyalty removal.
"1152": PAR-300 — recognize sequential proliferation with two independent
choices and cast-origin riders that require a real cast from outside the hand.
Roalesk, Otterball Antics and Antiquities on the Loose use these shared forms.
"1153": PAR-300 (RULE 400.7d, 702.51c) — a permanent's entry ability can
place counters on the original battlefield visits that convoked its spell.
Venerated Loxodon and Zephyr Singer use the convoke receipt.
"1154": PAR-300 (RULE 702.32, 702.87) — the shared object phrase recognizes
Fading and Level Up, and group placements accept fade and level counters.
Parallax Inhibitor and Venerated Teacher filter for the live keyword.
"1155": PAR-300 (RULE 104.3d, 105.2, 201.5, 502.3, 603.2c, 608.2d) — eight small
counter families. Poison on the previous target's or damage source's controller; a
comma-less legendary's first name as counter recipient or line subject (Legolas
Greenleaf's restriction no longer reads as a "Legola" subtype); damage "to you" or
to a later-named target equal to the source's counters; "+1/+1 counter on each of
them" after attack and combat-damage batches; "a spell that's white, blue, black,
or red"; "don't untap" for standing groups; "a <kind> counter or a <kind> counter".
"1156": PAR-300 (RULE 113.6k, 310.8, 506, 608.2c, 702.62b) — four two-card counter
families. Battle defense counters by protector; placements followed by doubling or
goading the actual recipients; abilities of a suspended card (which now watch every
event, not only the upkeep); "attacked / blocked since your last upkeep".
"1157": PAR-300 (RULE 122.1, 608.2d/h) — "put a K counter on ~ or remove one from it" is a pick
made on resolution; "put its +1/+1 counters on target creature" moves only that kind, from the
leaving object's snapshot or the sacrificed source's last known counters.
```
708: PAR-175 M1 -- "you may X. If you do, Y." behind a trigger head stays one `optional` (`peel_optional` keeps the
     "you may" when the peeled body cannot be read and the sentence pair can; RULE 608.2c outcome linkage), and a
     trailing "This ability triggers only once each turn." is hoisted out of that wrapper onto the trigger's limit.
     "If you do" is now an outcome test (RULE 608.2c): `optional` carries ``if_you_do_from`` and the follow-up waits
     behind `IfYouDoEffect` (the antecedent must have changed the game; "exile/tap N" that cannot be done in full is
     not offered), for `may_effect_then`, `may_attach_if_you_do` and `may_exile_target_if_you_do`; 16 earlier MODELED
     cards gain the test. +31 / -0 (36 parse-newly-MODELED, 5 already hand-authored).
709: PAR-175 M2 -- `ClauseReading.referents` (the clause-produced referent environment; `previous_subject` /
     `previous_selector` are views of it, `segmenter.produces` its one producer) with every other output unchanged;
     the RULE 608.2c "if you do" gate refuses antecedents whose footprint the engine's `game_fingerprint` cannot
     observe (`spec.IF_YOU_DO_ANTECEDENT_TYPES`), which returns Armor Wars (a ``for_each`` draw antecedent; still
     UNMODELED) to its pre-708 unclaimed text. +0 / -0.
710: PAR-175 M3 -- the referent environment gains a CREATED kind (`produces`: what a create_token clause made); "It/They
     has/have "<ability>"" after a creating clause is a created-only quoted-ability grant (`created_has_quoted_ability`:
     `grant_until` + `referent="created"` over `quoted_ability_grant_effects_list`; Eldrazi Scion/Spawn mana riders,
     Llanowar/Goldmeadow named tokens, Drudge Spell, Triskelavus). A pronoun clause (pump / grant_until) that follows a
     creating clause after an earlier pick is stamped `referent="created"` so the pick (Salt Road Skirmish's destroyed
     creature) is not the recipient, and so is a delayed "sacrifice/exile it" after it (`capture="created_objects"`). A quoted body naming the printing card ("named ~", Sound the Call) stays unclaimed.
     +30 / -0 (32 parse-newly-MODELED, 2 already hand-authored).
711: PAR-175 M4a -- "If that spell is countered this way, exile it / put it on top of its owner's library / put it into its
     owner's hand instead of putting it into its owner's graveyard" (`countered_this_way_destination`, offered after a
     counter via a COUNTERED referent, folded into the `counter` spec as ``destination``; engine: `CounterSpellEffect.
     destination` through the plain, unless-pays-declined and cannot-pay branches); "those tokens / that token" right
     after a creating clause reads as the pronoun rows take it; a creation followed by riders that consumed it keeps the
     CREATED referent (Dollhouse of Horrors' "It gains haste" is the token, not the Dollhouse); the sacrifice-it row
     refuses an attached-host pronoun. +16 / -0.
712: PAR-175 M4b -- one typed handle over the "<verb>ed this way" pools (`effect_amounts.THIS_WAY_POOLS`: exiled, destroyed,
     milled, discarded, sacrificed; `this_way_count` / `this_way_sum` amounts and the `this_way_pool` condition, filtered by
     card type / subtype / colour). `_this_way_sequences` replaces the pre-split `_exiled_this_way_conditionals` and
     `_discarded_this_way_specs` (no card they claimed changed) and adds the destroyed and milled pools ("for each creature
     card milled this way, ...", "if an enchantment was destroyed this way, ..."); typed count phrases ("the number of
     creature cards exiled this way") reach every amount row. The body-level fight-sequence call is retired (the
     clause-level one claims every such body identically). +8 / -0.
713: PAR-176 -- "Activate only ..." restriction sentences (RULE 602.5, 602.5b/d): one compound grammar
     (`costs_mana_limits._activate_only_compound`) splits the sentence at "and only"/", only" into atoms -- timing windows
     (your/any upkeep, combat, a named step, before a named step / before attackers are declared, as a sorcery / instant),
     the once-per-turn / once caps, and "if <condition>" gates -- and folds them into the existing markers; several
     condition markers are now conjoined by the binder instead of the first one winning. New engine condition kinds
     `during_phase`, `before_step`, `source_has_blockers` and a `margin` on `opponent_controls_more_lands`; new condition
     phrases (exactly N cards in hand, source power, entered this turn, opponent damaged / controls N lands, attacking
     or blocking, enchanted host untapped / "white and untapped", "you had X enter ... this turn", life over starting).
     Any unknown atom refuses the whole sentence.
714: BUG-12 -- every MODELED card binds. A standing "prevent all damage ..." clause (also behind "during your turn" /
     "as long as ...") is emitted as a `replacement` spec (`replacements.standing_ability_kind`), not a `static` one the
     binder had no factory for (Personal Sanctuary, Spirit of Resistance, Guardian Naga); the graveyard-exit trigger
     strips "This ability triggers only once each turn" into `trigger["limit"]` instead of leaking the marker into the
     body (Fang, Fearless l'Cie; Defiled Crypt); structured conditions accept the `spell_type` and `value` fields the
     parser already emitted (Burrog Barrage, Farideh); the connive factory keeps a structured `times` operand (Raffine,
     Spymaster's Vault). +0 / -0 (no verdict changes).
715: BUG-32 -- typed "this way" count phrases keep "permanent" ("for each permanent card milled this way" no longer counts
     every card); the engine matches the `permanent` / `nonland_permanent` markers via the shared permanent-type list
     (RULE 110.4) in amounts, conditions and the discard / sacrifice event pools.

716: MEC-128 -- fixed-count graveyard exile carries a shared same_graveyard target relation;
     casts, activations, trigger rounds and target changes enforce one graveyard per group.

717: PAR-178/179/180/182 -- optional energy continuations preserve referents, targets and clone/undo state;
     hand-exile activations compose independently bounded quoted grants and casting permissions;
     named-card searches and complete library selections preserve pools, order and removed-counter X;
     attached-host step heads and counter recipients reuse existing engine primitives.
     PAR-177 adds a read-only context-aware gap graph and joint ranking without changing gate verdicts.
718: PAR-180 verification -- named search alternatives reuse criteria OR, retaining all other restrictions
     on each branch. Bogbrew Witch offers Festering Newt and Bubbling Cauldron as separate legal finds,
     rather than treating their joined phrase as one literal card name. Both choices execute in regressions.
719: PAR-181 -- targeted stack-copy grammar composes shared spell kinds, controller scopes, exact mana value,
     copy count and retargeting riders. Ability copies distinguish fixed Adric count from announced Gogo X,
     preserve stack category and revalidate originals. Exact-X copy filtering reads the resolving stack item.
     Shared tap-X costs are admitted through the same pure cost scan used by engine cost parsing; unsupported
     filters remain fail-closed. Counter binding retains newly accepted own-spell scope through resolution.
720 MEC-129 -- "your maximum hand size is N" (`hand_size_set` static, RULE 402.2) ordered by RULE 613.7 timestamp against
     the static and rest-of-game "no maximum hand size" grants; relative modifiers apply on top. "Draw cards equal to the
     number of cards in your hand plus N" reuses the `hand_size` resource amount (Sea Gate Restoration).
721 MEC-130 -- "until end of turn, ~ loses "<its own replacement ability>"" (`lose_own_replacement`, RULE 613.1f/514.2)
     via a fail-closed quoted-text table; the existing `any_player_may_activate` cost handles "any player may activate this
     ability" (Glittering Lion/Lynx). Replacement effects now carry their `spec_type` and a `suppressed` flag.
722 PAR-183 -- global day/night transition heads (including single-direction filters), shared day/night state
     predicates for costs and effect bodies, and resolving designation instructions (RULE 732.1/732.1a).
     Day/night changes transform all mismatched permanents and emit exactly one global event; initial establishment
     does not fire transition triggers. Reuses graveyard pay-then-return for Sunstreak Phoenix and tap/untap choice
     for nonland permanents. Activation timing tails stay outside conditional branches.
723 PAR-184 -- player-event grammar recognizes committing a crime (RULE 700.13), including opponent/player
     actor scopes, shared turn restrictions and existing once-per-turn trigger riders. Binds the existing
     CRIME_COMMITTED player event; graveyard pay-then-return bodies reuse their existing zone permission.
724 PAR-185 -- land-animation riders: "it's still a land" / "that's still a land" reminders on the self, target and
     leading-duration animate rows (prior types are retained, RULE 205.1b), the full RULE 205.3m creature-subtype
     vocabulary for animate qualifiers, the "enchanted land is a N/N ... creature" / "<land type>s you control are"
     static (layer 4 type_change + layer 5 colour + layer 6 keywords) and the locked-group "all lands (you control)
     become N/N creatures until end of turn" row.
725 PAR-185 -- shared animation axes: optional causative subjects, source and plural pronouns, multi-land
     targets, hyphenated creature types, all-creature-type and quoted-ability grants, source-bounded duration,
     and activated enchanted-land subjects. Self animations explicitly retain the source incarnation.
726 PAR-185 -- restrict causative normalization to numeric creature animation so unrelated "become no longer
     suspected" remains owned by its existing handler (Deadly Complication).
727 PAR-185 -- complete shared animation axes: X dimensions capture measured quantities once (including signed
     source P/T settings), named multi-target counters and independently expiring counter-bound grants,
     permanent/next-turn durations, global/basic-land-type groups and target-player locked groups, legendary
     supertypes and Ward grants. Uses the existing minimum-X activation restriction for paid-X animations.
728 PAR-185 -- keep newly widened non-retaining type/subtype replacement forms fail-closed (205.1a/b), and
     capture source characteristics by exact battlefield visit for resolution-time quantities after death,
     flicker and clone (608.2h/400.7). Preserve signed P/T settings and clamp negative modifier results separately.
729 PAR-185 -- require supported type retention for the source-pronoun animation row added in v726; remove
     false MODELED claims for enchantment-to-creature transformations whose old type must be replaced (205.1a).
730 PAR-188 -- bind contextual self/trigger/attached-host characteristics once across X-valued effect bodies,
     including death tokens/drains, self pumps/counters, and library choices. Preserve explicit source versus
     prior-target and named-trigger referents; read exact-visit LKI and clamp negative calculated quantities.
     Compose explicit-source counter riders, optional pumps and inline search quantities. Attached damage
     reads the actual firing host and its exact departed source characteristics, including temporary keywords.
731 PAR-188 -- optional causative targeted pumps announce required targets before their resolution-time choice;
     source-based quantity selectors reuse exact-visit source LKI, including the legacy dynamic-pump path.
732 PAR-188 -- targeted creature characteristic pumps also floor a negative calculated X at zero, preserving
     positive quantities, power-only/symmetric axes, and the separate signed base-P/T setting exception.
733 PAR-189 -- compose turn-scoped defender attack permissions with pumps and conditional optional
     combat-assignment riders. Distinguish assignment prohibitions from prevention; preserve source/trigger
     referents, announced targets, cleanup, blink and cloned pending choices.
734 PAR-189 -- attached-trigger assignment riders name the firing host through trigger_subject,
     preserving the referent through optional resolution and avoiding an unsupported condition operand.

735 PAR-197 -- predefined Lander catalogue/creation and inline/singular/plural quoted
     fixed-symbol native token mana abilities. Fully validated mana bodies retain canonical
     raw Oracle casing and punctuation for the engine mana binder; unknown quoted riders
     remain fail-closed. Existing Pawn of Ulamog/Awakening Zone Spawn and Horizon Explorer
     Lander catalogue creators preserve their actual token abilities.

736 PAR-197 -- keep quoted native token abilities that name the creating card fail-closed;
     its normalized self-name cannot be rebound as the token name (Sound the Call).

737 PAR-200 -- whole-graveyard shuffle subject axis supports target player,
     with ordinary announced targets and resumable simultaneous graveyard exits.

739 PAR-191 -- the shared ability-counter row recognizes activated-only counters,
     preserving broad activated-or-triggered counters and executable stack identity/category targeting.

740 PAR-187 -- shared reveal/look-hand choice supports general characteristic filters,
     minimum mana value, exile and an independent graveyard alternative. Preserve
     exact hand/source exile visits and executable discard Escalate keyword costs.

741 PAR-190 -- "if tribute wasn't paid" / "tribute was paid" intervening-if gates read GameObject.tribute_paid,
     stamped by the opponent's as-enters Tribute N choice (engine: ChooseTributeReplacement).

742 PAR-196 -- conditional self untap restrictions reuse state predicates; source-bound
     "flip it" resolves optional ki-counter flips with intervening-if checks and exact source visits.

746 PAR-199 -- duration-bound exile reuses shared target/mana-value/referent grammar;
     per-blocker source heads use BLOCKS, and damage referents retain their exact visits.

747 PAR-201 -- source-control transfers announce and recheck a targeted opponent,
     retain source visits and resolving controllers through optional payments, and
     remove the transferred source from combat only when control actually changes.

748 PAR-193 -- "return this card from your graveyard to the battlefield attached to
     that creature" (Dragon Breath cycle, Smoke Shroud) reads as return_self_from_graveyard
     with attach_to_trigger_subject; the host is the creature of the entering event.

750 PAR-192 -- opening-hand reveal permissions share supported effect bodies and
     exact first-step/per-opponent first-cast timing; generic life setters,
     optional top-library keep/exile-rest and colored-permanent exile compose.

751 PAR-192 -- opening-hand body parsing re-enters through shared clause hooks,
     preserving the acyclic parser import graph without function-scoped imports.

752 PAR-194 -- quoted attached statics re-source on their recipient; conditional
     Equipment grants preserve nested attachment context and layer timestamps.

753 PAR-194 -- attached quoted-static grants fail closed outside supported
     keyword and P/T-modifier effect types; earlier-layer type/color grants remain unmodeled.

754 PAR-195 -- time-counter removal triggers qualify the exact exile event; time
     placement uses generic counters. Alaundo's quoted last-counter cast grant
     is explicit and bound to the exile visit; Suspend casts via its resolving trigger.
     Suspend-only X metadata preserves the printed nonzero restriction and feeds
     chosen-X special-action costs, counters, legal offers and session dispatch.

757 PAR-198 -- conditional instead-if suffixes and successfully composed spell
     paragraphs replace the original instruction. Kicker chooses its target
     branch at announcement; current-target/optional replacement referents
     preserve targeting and decline fallback. Announced divided-damage
     branches require explicit allocations; any-number keyword pumps use
     dynamic legal target counts. Bare ambiguous kicked pronouns stay closed.

758 PAR-198 -- replacement referents preserve full creature/planeswalker
     target unions and controller scopes, any-target permanent/player aliases,
     and damage object pronouns. Existing library and prevention effects
     handle the branches without changing the announced recipient.
759 PAR-198 -- the generic "instead" paragraph merge in the gate skips the
     established PAR-64 Raid amount-override paragraphs, so Firecannon Blast /
     Arrow Storm keep their specialised amount_if_raid shape.
760 PAR-202 -- "at end of combat[ on your turn]," trigger head (STEP_BEGIN end_combat, RULE 511.1) with the
     "~ attacked or blocked this combat" / "~ and at least N other creatures attacked this combat" intervening-ifs
     (event_this_turn scope "combat"); combat-relation group tails ("blocking or blocked by ~", "blocked by ~",
     "that blocked or was blocked this turn", "that blocked ~ this turn") for destroy/exile/tap/counters/steal;
     delayed self riders (counters, library) and block-relation / attached-host referents; "green or white
     creature" colour alternation; asymmetric P/T counter kinds; "up to X counters, can't exceed N" choice.
761 PAR-203 -- "Choose a creature type / color / card name." as an instruction of a resolving spell or ability (RULE 608.2d)
     becomes ONE `seq` of `choose_for_source` (opens the choice; the answer is stamped on the source) and a nested `seq`
     tail read with a stand-in subtype/colour/name and swapped for the `$chosen_type|color|name` placeholders
     `composition._build` resolves lazily after the answer (catalogue/named_choice.py, hooked ahead of the body grammar;
     an "if <condition>," lead gates the whole node; tails reading the firing event are refused because a resumed
     resolution runs outside its window). New engine primitives: `choose_for_source` (free-text, validated types/colours/
     names, RULE 201.3 filters), `exile_named_from_zones` (search-and-exile by name with per-hand-copy draw/token/damage
     follow-ups), `reveal_hand_discard_all`; card_query `not_basic`. Grammar widenings that picked up shapes beyond the
     choice: controller-less subtype / colour / "non-X" pump groups ("all Elf creatures get -1/-1", "Blocking creatures
     get +1/+1"), shrinking "-N/-N for each" pumps, "[subtype] creature cards" graveyard mass return and "shuffle all ...
     cards from your graveyard into your library", colour/subtype fixed-protection groups, any dig-until kind
     `dig.parse_criteria` reads, reveal-top "if that card is a ... put it into your hand". `pay_cost_then` now routes a
     "when you do" body whose `seq`/`bind` wrapper announces a target through the reflexive trigger (RULE 603.12).
762 PAR-204 -- optional-payment "if you do" chains by antecedent: "you may <effect on target X>. If you do, <effect on
     that X>" keeps the antecedent's RULE 115 target (announced with the ability, RULE 601.2c) inside the existing
     `optional` + `if_you_do_from` node (Cyclone Sire/Noyan Dar/Wall of Resurgence, "exile target creature card from a
     graveyard. If you do, …"); compound pay costs ("pay {1} and 1 life / sacrifice an artifact / discard a card",
     "sacrifice a nonland permanent"); RULE 113.6k graveyard-recursion triggers ("if/while this card is in your
     graveyard" + self-return payoff, incl. "return it/this card to your hand"); a `finality` counter on the
     self-return; "transform her/him"; the comma form of the threaten tail ("…, untap that creature, and it gains
     haste"); "pay {X}" capped by a turn total (`x_cap_selector`: life gained/lost this turn).
763 PAR-198/203 shadowing fix -- retired the redundant `noncolor_creatures_pump` row (subsumed by the generic group `pump`, same
     all-players "nonblack creatures" selector) and the older capped `pump_multi_target` row in `pump_stats.py` ("any number of
     target creatures each get ..." now reads only as `any_number` via `pump_keywords._pump_multi`, no 10-target cap).
764 MEC-133 -- the predefined Junk token (RULE 111.10): added to `data/tokens.json` and `NAMED_TOKEN_WORDS`, so "create a/N/X Junk token(s)" claims like Treasure/Clue/Food (+8 cards; Rose, C.A.M.P., Sofia Daguerre, Gunner Conscript stay on other clauses).
765 MEC-134 -- "As ~ enters, choose a [nonland | noncreature, nonland | nonbasic land] card name" (`named_choice.enter_card_name_specs`, qualifier checked at the choice, RULE 201.3) and "look at an opponent's hand, then choose any card name", plus the statics that read the name (`named_card_statics.py`: can't be cast / activated, cost more or less to cast or activate, damage prevention, protection, Alpine Moon's land rewrite), the "with the chosen name" spell qualifier (cast triggers, "counter target spell with the chosen name") and the "enchanted player casts" trigger head (+13 cards; Pithing Spyglass names a keyword, not a card, and stays out).
766 MEC-132 -- delayed end-of-combat effects on captured or departed objects (RULE 603.7c, 608.2h, 400.7). `end_of_combat.py`: the comma form "when ~ blocks/attacks, at end of combat, <self body>" (`capture: self`, sacrifice -> `sacrifice_specific` with `controlled_only`, destroy -> `destroy_specific`, "it deals N damage to you" kept; Time Elemental's first clause), "destroy it and all creatures it blocked this turn" (new `capture: source_and_blocked`, Defiant Vanguard), "~ deals N damage to that creature at end of combat" under a block head (new `damage_specific`, Sawtooth Ogre); `segmenter`: "<destroy|exile> that creature at end of combat" under a "deals combat damage to a creature" head captures the damaged creature (`trigger_subject` + `target_id`; Sosuke, Son of Seshiro with a group dealer) -- this also fixes four wrong-but-MODELED cards that captured the source and destroyed themselves (Lowland Basilisk, Ohran Viper, Serpentine Basilisk, Stone-Tongue Basilisk); `destroy_exile_counter._grant_quoted_ability_until_eot` takes "target creature with a +1/+1 counter on it" (Simic Basilisk). Engine: `create_delayed_trigger` bakes zone-stay incarnations into `sacrifice_specific`/`destroy_specific`/`damage_specific` (a captured object that left and returned is a new object). +4 cards (Defiant Vanguard, Sawtooth Ogre, Sosuke, Simic Basilisk); Time Elemental keeps "return target permanent that isn't enchanted" (needs a "that isn't enchanted" target quality on the permanent pool).
767 MEC-131 -- delayed riders with their own target (RULE 601.2c, 603.7c, 400.7). `end_of_combat.py`: "destroy target <creature phrase> at end of combat" splits into a `choose_targets` announcement plus a `create_delayed_trigger` capturing `previous_targets` (`destroy_specific`; Silent Assassin), and "~ deals N damage to that creature at end of combat" after a announced target captures `previous_targets` too (Dwarven Sea Clan); `costs_mana_limits.choose_target_single` keeps the target's state qualifiers as a `creature_filter` (they were dropped before: "blocking", "artifact") plus "whose controller controls an Island" (new `controller_controls_land_subtype` filter key, RULE 305.6) and folds "attacking or blocking" onto the plain creature kind (+Cryptek, whose artifact-creature pick now keeps its filter); "X can't be greater than the number of <count phrase>" -> `x_cap_marker` (`GameObject.x_cap_selector`, enforced by `can_cast`); new body-level `per_creature_payment.py` ("choose X target attacking creatures. For each of those creatures, its controller may pay {1} or {2}. If that player doesn't, destroy that creature at end of combat. If that player pays only {1}, prevent all combat damage that would be dealt to and dealt by that creature this combat.") composed as `choose_targets` (`count_selector: source_x_paid`) + `for_each` over the targets of two nested `pay_cost_then` (payer `target_controller`) -- Winter's Chill. Engine: `create_delayed_trigger` capture `targets` (the object a branch was applied to), `choose_targets` takes `count_selector`, new `prevent_combat_damage_to_and_by` (per-object flag read by `deal_damage`, dropped by `_clear_combat`). +4 cards (Silent Assassin, Dwarven Sea Clan, Winter's Chill, Cryptek); no previously modeled card's specs changed.

768: PAR-205 — leading enchanted/equipped scope adjectives reuse the existing
live attachment filters for anthems, keyword grants and shared target grammar.
Fixes A Tale for the Ages without treating attachment states as creature subtypes.

769: PAR-206 — mandatory one-of-two dig selections accept "the other" in the
selection sentence or a following sentence. A singleton bottom remainder reuses
look_top_select without an extra ordering choice (A Little Chat / Sleight of Hand).

770: PAR-207 — trigger and activation heads as composed grammar. (1) RULE 603.12 reflexive "<action>. When you do,
<effect>." for any single antecedent with an observable footprint (`spec.IF_YOU_DO_ANTECEDENT_TYPES`, now incl. mill and
amass): `seq` + `if_you_do_from` + `reflexive_trigger`, the payoff keeping its own targets; `pay {E}` and typed discards
join `pay_cost_then`'s cost vocabulary; "when you discard a (non)land card this way" reflexive over the `this_way_pool`
window. (2) New `catalogue/event_heads.py`: "you activate an exhaust / loyalty ability [of …]" (`ACTIVATED_ABILITY` now
carries `is_loyalty_ability` / `is_exhaust_ability`; the Exhaust marker carries its keyword), "the Nth <kind> counter is
put on ~" (`source_counter_reaches`), "you get N or more {E}", "enchanted player is attacked" and RULE 603.8 state heads
over `static_condition` ("there are no creatures …", "~ has flying", "you control no …") as `STATE_CHECK` triggers.
(3) Attachment adjectives modified / equipped / enchanted in `characteristic_phrase`, so every object head, batch-attack
`object_filter` and count phrase reads them. (4) Heads: "~ or equipped creature <predicate>" (two independent
abilities), "phases in/out" (`PHASED_IN`/`PHASED_OUT`), "enters untapped", "complete a dungeon", "shuffles their
library", "a source deals damage to ~", "N or more creatures attack [you]" (`ATTACKERS_DECLARED` of any player),
"your first <type> spell each turn" (`is_nth_matching_spell_cast_this_turn`), "enchanted/the chosen player's <step>"
(`phase_relation`), "When you cast or cycle ~" / "When ~ enters and when you sacrifice it" as split heads, "this ~" folded
to "~". (5) A step-named delayed trigger: "At the beginning of the next end step / your next end step / your next
upkeep, <referent-free effect>" (`effect_rows/delayed_steps.py`). A sentence after a reflexive payoff that does not parse
into it now fails the body closed instead of reading its "it" as the source.

771: PAR-208 — outcome chains and clause series. (1) New `action_if_you_do` row (`costs_mana_limits`): a mandatory single
observable action followed by "If you do, <effect>[. Otherwise / If you don't, <effect>]" is `seq` + `if_you_do_from`
(+ `else_effects`; RULE 608.2c). A targeted payoff after a targeted action stays unclaimed. (2) `else_effects` reaches
every outcome node: `seq`/`IfYouDoEffect` run it when the action cannot be performed or changed nothing, `optional`
(`may_effect_then`) also when the player declines, and `pay_cost_then_general` splits "If you don't," as well as
"Otherwise,". (3) `may_effect_then` reads "exile a creature card from your graveyard" as the resolving player's own
pick (`exile_own_graveyard_cards`), not a target. (4) After a sacrifice antecedent, "that creature's / its power,
toughness, mana value" reads the sacrificed object (`sacrificed_referent_payoff` -> `sacrificed_cost_*`); the cost
payment of `pay_cost_then` now stamps it too (`RulesEngine.sacrifice(source=...)`). (5) `remove_counters` joins
`IF_YOU_DO_ANTECEDENT_TYPES`. (6) Comma series "A, B, and C" / "A, B, then C" in one sentence split at commas that open
an effect clause (`_SERIES_COMMA_CONNECTOR`), the elided player subject carried as for "A and B". (7) Life-total comparison gates "an opponent has more life than you" (`opponent_has_more` over `your_life_total`) and
"you have more life than an opponent" (new `opponent_has_fewer` static condition).

772: PAR-208 slice 2 -- outcome-chain payoffs and the "then that player shuffles" tail. (1) `search_other_library`
(`search_control_attach`): "search target opponent's/player's library for <criteria> and exile it / put it onto the
battlefield under your control / put them into their graveyard. Then that player shuffles." is `search` with
`player_from_target` (+ `target_any_player` for "target player"); a search into the battlefield with a chooser other than
the library's owner puts the card under the chooser's control (`_finish_search`). (2) `UNLESS_COST` reads "discard a
`<type>`/noncreature card" and "discard a card at random" (`costs.discard_filter_matches` adds `non<type>` and `a_or_b`
words; `_pay_player_cost` pays a random discard); `_DISCARD_UNLESS_RE` accepts "an instant or sorcery card" and "a basic
land card" (`unless_discard` `card_types` / `basic`). (3) `any_player_may` (`costs_mana_limits`) extends
`all_players_decline_or` with `paid_effects` ("If a player does, ...", run once for the controller when the first player
pays) and `opponents_only` ("any opponent may"); new `counter ~` (`counter_source`) for the cast-trigger payoff;
`_pay_player_cost` pays "half their life, rounded up". (4) "defending player discards N cards [at random]" under
attacks / isn't-blocked / becomes-blocked heads (the unblocked and blocked events now carry `defending_player_id`).
(5) `return_own_graveyard` (`draw_discard_cast`): untargeted "return [up to N] <object phrase> card(s) from your graveyard
to your hand" (and "A card and a B card") as `choose_objects` from the graveyard; `peel_optional` no longer lets a
leading "you may X. Then Y" make Y optional too.

773: PAR-210 — event-player references use the shared trigger_player operand for cast and player-damage heads.
The gate verifies the named event player and refuses an absent or competing antecedent. Player-subject
conjunctions carry "that player" into elided actions (Krydle's mill); the existing referent composition
can bind player subjects without announcing new targets.

774: PAR-210 — that-much quantities resolve to the activation's counters_removed_as_cost event snapshot
or to the explicit sacrifice-history condition's event count. The generic event_count amount reuses the
turn-history condition predicate, measuring again at resolution and preserving controller/filter scope.
Relic Amulet, Geistflame Reservoir and Sawblade Skinripper execute in regression tests, including stacked
activations, source departure and cloning.

775: PAR-210 — one object operand grammar adapts existing singular-target operations to quantified
targets, filtered each/all groups and bound object/player/created references. choose_targets announces
requirements once; for_each and trigger_subject_referent execute the existing operation with its operand.
ClauseReading retains player and plural-object referents; a singular reference to a plural pick fails
closed. Created references keep precedence over an earlier pick. Created/granted triggers establish
their own event-player and quantity context, including Aphelia's activated turn-long combat trigger.

776: PAR-210 — quantified/group object instructions retain simultaneous event batches across choices
and clones; the existing sacrifice_target operation optionally enforces controller-only sacrifices.
Target arity is separate from counter/token magnitude, and native group-trigger rereadings retain their
existing IR. Copy-producing compositions retain CopyPermanentEffect's referent contract (Applied Geometry).
An object-list sacrifice followed by that-many uses the existing mark_event_log/this_way_count/bind
composition rather than reading an absent trigger (Hellion Eruption).

777: PAR-210 — shared-subject player actions carry their actor through comma-then as well as and,
without announcing a second target. Reference nouns reuse the existing subtype vocabulary. Explicit
where-X definitions stay with the shared binder so the quantity is fixed before object iteration.
Optional riders preserve created objects' exact zone visits across choices/clones (Cori-Steel Cutter).

## Versions 778–779 — PAR-209 base grammar atoms

Shared composable target adjectives and fixed duration vocabulary; base P/T
with target filters and duration clocks; quantity spelling and amount terms
through the existing X binder; same-name target groups through `target_group`,
cross-zone same-name search/exile with pre-move name/controller capture and
mandatory public vs optional hidden finds; exact source-linked pool returns
to owners' hands. Prevention target filters and combat scopes reach runtime.

v779 completes source-filter composition and preserves combat-state target
filters on both Fight operands; v778 was an intermediate measurement.

## Versions 780–783 — PAR-211: shared quantifier scopes

Player sets and contextual object controllers share quantified operands with the
existing selector resolver. Leading and suffix per-member instructions compose
existing effects; player-relative counts bind inside the iteration. Plural
combat-prevention scopes retain their duration. Damage to a player or planeswalker
and that player's/controller's creatures uses one announced target and preserves
distinct damage amounts, correcting Radiating Lightning's announced-player scope.
"Each other player" excludes the player named by the trigger/earlier instruction.
Contextual controller selectors use the existing event-player antecedent gate;
follow-up group references retain exact zone visits. Controller/filter tails
compose in either order; established defending-player damage keeps its dealer-
specific path. Magnitude and recorded-result families keep their dedicated
composition gates; versions 780–782 were intermediate measurements.

## Versions 784–786 — PAR-212: object-state conditions and zone destinations

Counter thresholds, strict per-player board-count comparisons, source-chosen
types and crew history reuse the shared predicate vocabulary. A target named
in a condition uses the shared operand grammar and one announcement, with the
whole payoff gated at resolution. Crew subtype history records the payment-time
types and survives departure; creature operands retain exact crewed visits.
Crew/count intervening-ifs gate the complete triggered body. Emerge uses the
existing alternative-cost path, records its actual sacrifice characteristics
and exposes the paid-cost condition. Token override references accept singular
articles as well as numeric counts. Existing exile effects accept counter riders
through bound operands; mass-graveyard exile and put/return destination wording
reuse the existing move effects, retaining graveyard-origin ability markers.
Version 785 also preserves shared target announcements under exile-counter riders
and accepts their plural counter pronoun; v784 was an intermediate measurement.
Version 786 gates complete self-trigger bodies on leading counter predicates,
including Ayara's Oathsworn's four-counter search threshold.

"789": PAR-213 — composable bounded library/hand inspections, exact visited-card pools, independent selections and disposal, ordered/random piles, optional selection outcomes and multiplayer revealed-card payoffs. Existing Dig handlers retain precedence; unsupported X counts and unknown riders remain fail-closed.

"790": PAR-213 review fixes — a conditional payoff after a single reveal gates the whole compound sentence as one unit (Harsh Deceiver: untap and +1/+1), and a pronoun follow-up after a bare reveal/look lead is left to the whole-block Dig grammar instead of binding to the source (Llanowar Empath keeps `inspect_top_choose`).

"791-792": PAR-214 — verb-phrase rows over the shared object phrase. `<object> loses all abilities [and has base power and toughness N/M | and becomes a <colour> <Type> with base power and toughness N/M] [duration]` parks the existing `remove_all_abilities` static with `grant_until` (target, `~`, group, plural and pronoun operands compose through the PAR-210 operand grammar; plural pronouns now take the plural verb form). The stand-alone "can't be regenerated" rider reaches a destroy composed inside target/iteration wrappers, reads "and it can't be regenerated" and "a creature destroyed this way can't be regenerated" (the latter only when exactly one destruction exists). "Untap target X and gain control of it until end of turn" is the existing steal. The exile-to-play window accepts "the exiled card" and a one-card condition ("if it's a Goblin or an artifact card, you may play it this turn") as the pool's card filter. Goatnapper's untap-and-steal is corrected (it previously carried a subject-less haste grant). Version 792: "destroy target <kind> if it's <colour>" (Hydroblast, Pyroblast, Soul Rend) announces an unrestricted target and gates the destroy with the shared `is_color` condition on that target at resolution (RULE 601.2c, 608.2b), instead of the offer-time `color` target filter; "destroy target white creature" stays a target filter. The "counter target spell if it's <colour>" mode keeps its offer-time filter.

"793": BUG-37 — "counter target [instant] spell if it's <colour>" (Pyroblast, Hydroblast, Burnout) no longer restricts the target by colour: any (type-matching) spell is a legal target and the `counter` effect carries `resolve_if_color`, checked as it resolves (RULE 601.2c, 608.2b; a colour miss counters nothing and the spell stays on the stack). The inline "counter target blue spell" adjective stays the offer-time `color` filter.

"794": PAR-215 — referenced-object amounts. "<life | damage | cards> equal to its / that card's / that spell's <mana value | power | toughness>" binds the amount to the object the earlier clause established: a card picked from a graveyard (`previous_target`), the single library card a reveal left (`revealed`, RULE 701.20) or a one-card exile left (`created`), or the spell a counter clause countered (`previous_subject`, RULE 608.2h). "That card's" never binds to a made token and "that spell's" only after a counter, so a token-sizing "where X is that spell's mana value" stays unclaimed. New referent kind `REVEALED` on `ClauseReading`; "reveal the top card of your library and put that card into your hand" (Dark Confidant) is a `reveal_top` + `put_revealed_card` pair; "~ deals damage to that player equal to …" and "up to one target" recipients compose. "Counter target spell with mana value N or less / greater" is a ceiling / floor on the target spell (`CounterSpellEffect.max_/min_mana_value`, RULE 202.3); "gain control of target permanent with mana value x or less" takes the announced X (Dominate).

"795": PAR-215 milestone 2 -- damage recipients, "this way" amounts, relative-player counts and resolution-time mana-value bounds. (B) `damage_equal_to_power` takes untargeted role recipients ("... to its controller / you / ~ / that player", `recipient`) and the dealer-relative "each other creature" selector, plus "equal to its toughness" (`characteristic`); rows for previous-target, pronoun, group-pronoun and target dealers. (F) `GameContext.damage_dealt_this_way` (zeroed per resolving stack item) with the `this_way` tally of the same name; "equal to the (excess) damage dealt this way" amounts and the "if excess damage was dealt this way" gate (an `amount_compare` on the excess tally). (D) counts taken as another player: "the number of X that player controls / they control / in their hand" with a single player target (`of: target`), an each-player/opponent loop (`quantifier_scope.per_member_amount_specs`, now also "that player controls", "twice the number of" and "for each") and a step trigger's player (`of: active_player`, gated to STEP_BEGIN by `event_player_events`); "minus N" floors at 0. (E) "destroy/exile each <group> with mana value equal to / less than or equal to the number of <counter> counters on ~" binds the count as X; the group loop now carries the bound a singular body states ("with mana value X", "that was dealt damage this turn") on its own selector filter -- before, `for_each` dropped it and Dauntless Dismantler, Pernicious Deed, Vicious Rivalry and Swift Demise destroyed every member; `matches_object_filter` gained `exact_mana_value` and `_substitute_x` reaches a loop's selector filter. Targeted bounds that count your own permanents ("with mana value less than or equal to the number of Plains you control", Lay Down Arms, Dominating Vampire) become a measured `TargetSpec` bound (`{"count_selector": ...}`, `targeting.legal_targets`). +54 parser-modeled, 0 lost, 4 changed (the group-bound fixes).

"796": PAR-215 milestone 3 -- multi-dealer damage, mana-value bounds on graveyard returns / spell costs, prevention tallies, "N minus the number of cards in their hand", per-candidate bounds. (B) `damage_equal_to_power` takes several announced dealers (`dealer_count` / `dealer_count_max` / `dealer_optional`; the recipient is the last positional pick: "up to two target creatures you control each deal damage equal to their power to [another] target creature", Band Together, Common Goal, Allies at Last) and a previous-group dealer with its own recipient ("they each deal damage equal to their power to target creature ...", Coordinated Clobbering, Terrific Team-Up); `tap` takes the plural state qualifier ("tap one or two target untapped creatures you control"). (E) graveyard returns accept "mana value X or less" (announced X, "where X is <count>" -- measured while the target is offered through `{"count_selector": ...}`, or `source_power` -- never a bare `$n`), mass "return all <types> cards with mana value N / X or less" (`ReturnFromGraveyardEffect` mass ceiling) and "creature and planeswalker cards"; plural targets drop the "each" requirement ("up to 3 target creature cards with mana value 1 or less"), the X-count form takes a bound; a where-X ceiling the target offer cannot measure is declined. "spells you cast with mana value N or greater/less cost {1} less" (`cost_reduction` `spell_min/max_mana_value`, Spectacle Mage, Krosan Drover, It That Heralds the End); fixed on the way: a "colorless spells you cast cost less" discount (Herald of Kozilek, Ugin the Ineffable) compared the parser's colour symbol `C` to the spell's colour set and never applied. "search ... mana value equal to [N plus] the sacrificed creature's mana value" (`search` `mana_value_from`, Prime Speaker Vannifar; Birthing Pod now parser-modeled too). Per-candidate ceilings: "mana value less than or equal to the number of cards in its controller's graveyard" (`{"candidate_controller_count": ...}` on `TargetSpec.max_mana_value` / a counter's spell filter, Drown in the Loch). (D) "X damage to that player, where X is N minus the number of cards in their hand" (The Rack, Wheel of Torture, Rackling, Storm World): the count is negated and offset, floored at 0. (F) prevention tallies: "prevent the next X damage that would be dealt to you [and/or permanents you control] this turn" with X, a shield followed by "If damage is prevented this way, ~ deals that much damage to <any target | target player or planeswalker | target creature>" (`reflexive_damage` rider, now fed the shield's source; Divine Deflection, Vengeful Archon, Channel Harm, Acolyte's Reward) and the recipient-less source shield "prevent all damage that would be dealt by creatures this turn" with the optional "you gain life equal to the damage prevented this way" (`RulesEngine._prevent_damage_by_sources`, Chant of Vitu-Ghazi, Ethereal Haze). +36 parser-modeled, 0 lost, 0 changed (v795 -> v796).

"797": PAR-216 -- damage prevention and redirection over the shared object phrase. (A) Standing statics (`catalogue/prevention_statics.py`, wired into `replacements.replacement_clause_specs`): "prevent all [combat | noncombat] damage that would be dealt to / by / to and dealt by <recipient or source>" with the recipient and source slots as object phrases or hosts (`~`, enchanted / equipped creature, creatures it's blocking / blocking it, unblocked creatures, "other ..." unions with you), "prevent all damage that ~ would deal to <creatures>", "if a source | creature would deal [combat] damage to <recipient>, prevent N | all but N of that damage" and "if a source would deal N or less damage to ~, prevent that damage"; the standing redirect `redirect_damage` ("all [combat] damage that would be dealt to <recipient> [by <source>] is dealt to ~ | enchanted creature | its controller instead": Empyrial Archangel, Pariah, Palisade Giant, Treacherous Link). (B) One-shot rows (`effect_rows/damage_prevention.py`, assembled last so no older row changes): "to and dealt by <target | ~ | that creature>" (`and_dealt_by`), "prevent all damage <target creature | spell> would deal" (`prevent_damage_from_target`, spell filter, life tally), by-source-class shields with `combat_only` and object-phrase unions, "a [colour] source of your choice would deal [to you]", "the next N damage ... by a source of your choice", creature-class and combat/noncombat "you" recipients, "target player or planeswalker" budgets, the one-shot redirect `redirect_damage_shield` (budget, "all", "the next time", combat, unblocked; one target at most). (C) Riders: "excess damage is dealt to that creature's controller instead" (`excess_to_controller`), "the damage can't be prevented" (`unpreventable`), Comeuppance's source-type riders (`shield_deals_damage`), counters per point prevented immediately or at the next end step (Brace for Impact, Sacred Boon, Scars of the Veteran). (D) Standing "damage can't be prevented", scoped to combat damage or to a source (Leyline of Punishment, Sunspine Lynx, Frenzied Baloth, Excruciator).
"798": PAR-216 residue. (A) The one-shot "next time" chosen-source shield: `request_prevent_damage_source` / `request_redirect_damage_source` with `once` (the window ends at the first matching hit; Dark Sphere's `{"half": "down"}` prevention, Beacon of Destiny, General's Regalia), and the whole-turn "all damage that would be dealt to target creature by a source of your choice is dealt to ~ | another target creature instead" (`protected_target_kind`: Kor Chant, Kor Dirge, Oracle's Attendants). (B) Multi-target shields over the shared multi-target quantifier (Redeem `prevent_damage_shield`, Soul Parry / Serene Sunset `prevent_damage_from_target` with `count_max` / `count_selector` / `combat_only`). (C) Two-target redirects, "another" required (Carom, Razia, Captain's Maneuver; the `creature_planeswalker_or_player` target kind is read by this slot only). (D) By-source shields scoped to an announced player ("creatures target opponent controls": Encircling Fissure) and the `with no <kind> counters on them` object-phrase qualifier (Hindervines). (E) Condition-gated "the damage can't be prevented": `damage.unpreventable_if` and a conditional `cant_be_countered` marker (Banefire, Demonfire), and the "instead ... and the damage can't be prevented" tail of the magnitude override (Urza's Rage, Lightning Surge).
"799": PAR-216 closing batch. (A) State-filtered single-target combat shields: `prevent_damage_from_target` takes `creature_filter` and `combat_only` over "target blocked | unblocked creature" (new `blocked` / `unblocked` object-filter keys, RULE 506.4, 509.1h) and "target attacking creature with flying" (Benalish Missionary, Gossamer Chains, Songstitcher). (B) Redirects over an announced damage source: `redirect_damage_shield` `from_target_kind` / `from_creature_filter` / `from_spell_filter` with recipient `source_controller` or `self` and protected `you` | `any` (Mirror Strike, Shimian Night Stalker, Reverberation), the chosen-source "that damage is dealt to that source's controller instead" (`request_redirect_damage_source`, Reflect Damage) and the budgeted "to you and/or permanents | creatures you control ... dealt to any target instead" (`protected_scope`, Harm's Way). (C) "creatures other than target creature | <subtypes>" by-source shields (`except_target`, Terrifying Presence, Moonmist) and the lead clause "transform all <class>" (`transform.object_filter`). Hand-authored "next time a source of your choice" entries now carry `once`.
"800": PAR-217 -- type- and characteristic-changing "becomes" over the shared object phrase (`catalogue/effect_rows/becomes.py`, last in the handler table so the older animation rows keep their IR). `<object> becomes <colour | colorless | all colors | the color of your choice>`, `... becomes a(n) <basic land type> | the basic land type of your choice`, `... becomes an artifact creature [with power and toughness each equal to its mana value | with base power and toughness N/M]`, `... becomes a [legendary] [N/M] <colour> <creature types> [<card types>] [with base power and toughness N/M][, loses all abilities][, and gains / with <keywords>] [in addition to its other types | that's still a <type>] [duration]`, `you may have ~ become ...`, `vehicles | artifacts you control become artifact creatures` (group, locked when it resolves) and `it becomes an Aura with enchant creature` (Cloudform, Lightform, Rageform). Subjects are target (including the new noncreature-artifact and Vehicle kinds), `~` and, through the PAR-210 operand grammar, pronoun / `each` / `all` operands (plural "become" now agrees). Engine: `type_change` takes `set_types` (RULE 205.1a, the card types are replaced: an Opal-style enchantment stops being one, artifact-creature animation retains prior types under RULE 205.1b), `set_creature_types` (RULE 205.3m, only the creature types are replaced) and `set_land_types` (RULE 205.3i / 305.7: only the land types, an animated land keeps its creature types); `pt_set` takes `pt_selector: mana_value` (RULE 613.4b, layer 7b with its own timestamp, unlike the animation seed of a `type_change` P/T); `choose_for_source` gains the `basic_land_type` kind with the `$chosen_land_type` placeholder, so the pick is frozen into each created effect. The legacy `_animate_target` row now declines a non-creature kind with no stated retention (RULE 205.1a), and `trigger_subject_referent` reads the object an earlier clause made when it chose none ("Manifest ... and attach ~ to it").

"801": PAR-217 validation correction: artifact-creature animation retains existing card types (RULE 205.1b); explicit type-retention wording also retains previous creature subtypes. Added real-engine land-choice clone/resume and animation regressions.

"802": PAR-217 residue: keyword-loss and quoted-ability bodies, reversible named forms (RULE 612.8), nonempty color-subset choices, spell/permanent color targets, one-or-more creature targets, retained-type reminder sentences and resolution-time measured P/T (including reveal-until). Spell color changes continue onto their permanent under RULE 400.7a; type replacement removes obsolete subtypes.

"803": PAR-217 final fail-closed check: a basic-land replacement cannot silently swallow additional keywords, quoted abilities, keyword loss or additive-type riders. Runtime animation values derived from mana value are measured once at resolution (RULE 611.2d).

"804": PAR-217 full-cache validation: color-subset placeholders occupy a color-list slot and expand to the selected colors at resolution; declare the general becomes row as fallback for the existing animation rows that intentionally keep their IR.

"805": PAR-218 — combat requirements and restrictions over shared object phrases. Standing creature sets and attached/self subjects compose attacks/blocks-if-able, extra blocks, blocking/attack prohibitions and toughness-based combat damage, including compound pump/keyword sentences. Turn-limited instructions reuse PAR-210 target/group/referent composition and existing combat restrictions; elided predicates retain their established subject. Same-object derived P/T comparisons are shared by object filters and attached/source static conditions. Conditional prohibitions keep their gate, including defending-player conditions. Unknown conditions, durations and conjuncts stay unclaimed; quoted ability bodies are never split as outer combat instructions.

"806": PAR-219 — shared name operands for object filters, named and same-name searches, and cast prohibitions. Named criteria accept internal punctuation without swallowing instruction boundaries; library and multi-zone searches share type/color/name/value criteria. Search names bind targeted or contextual references before the choice. Linked-name readers stamp exile producers with exact source/card visits. Same-name damage groups compose the existing target-group primitive; optional search/shuffle sentences remain together in longer sequences.

"807": PAR-219 validation — a named search alternative followed by an independently qualified card phrase composes criteria OR, preserving the second branch's type restriction (Forging the Tyrite Sword). An unknown alternative declines the whole handler.

## Versions 808–809 — PAR-222: per-player scopes

Phase bodies reuse the targeted-player and acting-player grammars while keeping
separate controller instructions. Qualified player sets reuse state predicates
in PAR-211 loops. Resolution-local discard/draw/sacrifice outcomes capture an
current-turn event cursor through the existing `bind` node into continuation
specs; later payoffs filter the shared player set by actual actions, including
typed discards, after all antecedent choices.


## Versions 810–811 — PAR-220: linked exile references and play windows

Shared linked-exile selectors feed counts, conditions, card selection and
standing/resolution-local cast or play permissions. Exile follow-ups require
an actual exile-pool antecedent; player-relative library exiles reuse player
operands and event-antecedent validation. Legacy linked readers validate exact
source/card zone visits. Bare play instructions are resolution-local, including
lands; unsupported mana-spend-to-exile riders remain fail-closed.

Nested static conditions are conjoined instead of overwritten. Untargeted
linked battlefield returns default to the acting player's control; explicit
owner-control wording stays distinct. Relative "other" linked-card operands
whose antecedent is not represented remain unclaimed.

## Version 813 — PAR-221: counter movement and counted steals

`move <qty> [<kind>] counters from <object> onto <object>` (two targets, or one end the source itself), targeted
`remove <qty|all> <kind> counters from target <object>`, and `gain control of any number of / up to N target
creatures until end of turn` with its untap/haste tail. `MoveCountersEffect` gained `kind`, `source_is_self` and
`dest_is_self`. Up-to-one move ends and symmetric `+2/+2` counters stay unclaimed.

## Version 814 — PAR-221: remaining control targets, bounds and durations

The shared controller scope accepts artifact-or-creature targets you control.
Permanent steals distinguish exact mana value (including announced X) from ceilings;
shared target qualities compare power against controlled-creature/Island counts or source power.
Control windows combine source control and tapped state, or follow the target's enchanted status
and a continuing source-power bound. Already-ended windows never begin (RULE 611.2b), and later
control effects survive earlier windows ending. Exchange-control retains the second target's qualities.

## Version 815 — PAR-221: compose dynamic bounds with shared counts

Dynamic power comparisons reuse `parse_count_phrase` structured selectors for controlled
object nouns, including creature and land subtypes. Unknown count nouns remain unclaimed.

## Version 816 — PAR-223: condition-bound and next-turn durations

Duration composition retains the existing verb/object grammar and changes only represented
continuous leaves in a single sentence. Upkeep/end-step clocks, next-turn-only exile play,
source presence/control/tapped state, recipient counters, monarch status and exact attachment
visits compose with characteristic/ability grants, control, prevention and copies. Existing
successful handlers keep precedence. Attachment events retain the original host visit; linked
copy readers use the shared exact-visit exile pool. Exile play now ends at the printed step
instead of a cleanup approximation. Unknown bodies, conditions and competing clocks decline.

## Version 817 — PAR-223: constrain duration scope

A trailing duration never retimes previous sentences or a different named object.
Target announcement nodes may accompany a continuous effect but cannot carry a
lifetime on their own. Successful older handlers retain precedence over composition.

## Version 818 — PAR-224: existing-effect grammar and counted activation caps

Targeted extra turns carry their player target; next-turn skips install the shared
one-shot skip primitive. Twice-per-turn activation markers bind a counted cap,
including quoted grants and borrowed abilities. Library operations reuse shared
object operands and retain combat/tapped target restrictions.

## Version 819 — PAR-224: explicit turn-skip row and stable grant specs

Whole-turn skips have their own handler row. Unrestricted and once-per-turn
quoted grants retain their established spec shape; counted caps carry a limit.

## Version 820 — PAR-225: untargeted returns of controlled permanents

"Return a `<thing>` you control to its owner's hand" with no "target" is a controller pick on resolution
(`choose_objects`, `return_to_hand`; "another" excludes the source, the plain article may return it), also in its
optional "up to N" and "sacrifice ~ unless you return `<thing>`" forms (declining or having nothing to return takes the
sacrifice). "As an additional cost to cast this spell, return a `<type>` you control to its owner's hand" is a
`return_pick` cast cost paid while casting. The mass "return all `<group>` you control to their owner's hand" accepts the
singular "owner's hand" spelling. The targeted bounce row no longer reads a bare "a land you control" as a target.
"821": PAR-226 -- flash permissions over shared spell filters. The standing "you / any player may cast `<filter>`
spells as though they had flash" accepts a union of card-type words and subtypes (plus "historic", "colorless" and
"`<color>` creature") and the "any player" scope onto the existing `flash_permission`; a spell's own timing permission
gains board-state conditions ("you may cast this spell as though it had flash if `<condition>`", the leading
"if"/"as long as" form, "this spell has flash as long as `<condition>`") carried as `conditional_flash["active_if"]`
(the static-condition vocabulary, fail-closed when the condition does not parse) and "if it targets a permanent you
control"; "the next `<type>` spell/card you cast/play this turn can be cast as though it had flash" is a one-shot
`grant_flash_until_eot` (`next_only`).
"822": PAR-227 -- block-relation effect-body binding. Under a "~ / equipped creature / enchanted creature blocks or
becomes blocked by `<a creature>`" head (RULE 509.3), a body acting on "that creature" / "the other creature" is read
as the group-trigger reading reads it and re-pointed at the other side of the block: damage dealt to it (and to its
controller), pumps, keyword gains/losses, "loses all abilities", a colour change, "tap that creature", "doesn't untap".
The effects are wrapped in `trigger_related_referent`, which runs the body once per relation the firing event names
(captured with the head's `related_filter` when the trigger fires, so a double block reads each blocker separately).
Damage under an attached-host head, a bare-`None` target (which would act on the source) and any leftover event
referent fail closed.
"823": PAR-228 -- hand-and-graveyard shuffle composition. "Each player shuffles their hand and graveyard into
their library" / "you shuffle your hand and graveyard into your library" (RULE 701.20) is the existing
`shuffle_hand_and_graveyard_into_library` primitive (`scope="each_player"` for the mass form). The optional ", then
draws N cards" tail composes into a `seq` with a `draw` of the same scope (`selector="each_player"` for the mass
form); a standalone sentence leaves a following "you draw N cards" as its own clause (Jace, the Living Guildpact).
Subject/pronoun mismatches and the per-player "may shuffle ... each player who does draws" form stay unclaimed.
"824": PAR-225 residue -- counted controlled returns. "Sacrifice ~ unless you return two Forests / three basic lands you
control to their owner's hand" (Bull Elephant) is the existing `sacrifice_unless_return` pick with a count and the new
`all_or_nothing` flag on `choose_objects` (RULE 118.12: the unless-cost is paid whole or not at all -- decline is
offered only before the first pick, and fewer candidates than N is the same as declining). The mandatory "return three
creatures you control to their owner's hand" (Dust Elemental, Khalni Gem) widens `controlled_return_up_to` (exactly N,
or every candidate when fewer, RULE 609.3). The controlled-return filter whitelist gains `basic`/`snow`. A
targeted payoff after "return any number of `<X>` you control" (Sink into Takenuma, Plow Through Reito) stays a
top-level effect measuring the new `returned` this-way pool (`LEAVES_BATTLEFIELD` events to the hand inside the
`mark_event_log` window). "Return X Swamps" costs, "if you do" riders keyed to the returned object and the
"damage equal to twice the number returned" body stay unclaimed.
"825": PAR-226 residue -- temporary, owned-card and conditional flash grants. "Until your next turn, you may cast `<type>`
spells as though they had flash" is the existing one-turn flash row retimed by the shared duration composition into a
floating `flash_permission` (RULE 611.2b); the duration composition also splits "A, and B" when both halves are
continuous bodies, so Arlinn's "each creature you control enters with an additional +1/+1 counter" rides the same clock
(one-turn `extra_etb_counter` row). New static rows: "creature cards you own that aren't on the battlefield have flash"
(`flash_permission` + `owned_cards`), "`<filter>` spells you cast have flash" (adds the derived `familiar` word),
"each opponent can cast spells only any time they could cast a sorcery" (`sorcery_speed_only`), "you may cast the first
creature spell you cast each turn as though it had flash", and the leading gate "during each opponent's end step".
Static conditions gain `opponent_cast_spell_this_turn`, `power_parity`, `first_creature_spell_this_turn`, the "N or
more mana values among cards in your graveyard" phrase, and the "green or blue permanent" colour alternation. The
mana-value counter rider also reads "the mana value of that spell" with an optional "up to one" target (Ride the
Avalanche). Riders without a primitive (spell-bound entry counters, chosen-type next-spell grants) stay unclaimed.

## Version 826 — PAR-228: per-player optional hand-and-graveyard shuffle

"Each player may shuffle their hand and graveyard into their library. Each player who does draws N cards" (also the
", then each player who does draws" join) is a `for_each` over the players with an `optional` per player whose
`if_you_do_from` split separates the shuffle (`scope: "target"`) from the draw, so only those who shuffled draw.

## 827 — Physical hand-contact exclusion

Deadhead receives the permanent Unsupported verdict for its physical hand-contact activation condition, as explicitly requested by the project owner.

## 828 — Additional-cost alternative validation

Version the November singleton batch's additional-cost `alternatives` support:
each branch must contain one supported sacrifice, positive discard, or positive
life-payment cost. This records the behavior change already delivered in `spec.py`
and restores the source lock; no Oracle handler shape changes.

## 829 — Unnamed fixed-count counter removal (PAR-229)

Compose fixed-count removal with existing targets, triggered/activated wrappers
and costs; remove an exact total with controller-owned counter-kind choices.

## 830 — Damage-dealer history qualifiers (PAR-230)

The shared object phrase accepts “that dealt damage [to you] this turn”.
Target and group operations use exact source visits in the damage-event history;
“you” retains the announcing/resolving controller across source control changes.

## 831 — Quantity-threshold attack and block heads (PAR-231)

"Whenever N or more `<creatures>` you control / your opponents control attack [a player | an opponent]",
"you attack a player [or planeswalker] with N or more `<creatures>`" and "an opponent attacks a planeswalker you control
with N or more creatures" read the new per-defender `ATTACKERS_AT_DEFENDER` event (RULE 508.1b/603.2: one per attacked
player or planeswalker, carrying only its attackers), so they trigger once for each qualifying defender; ``at_defender``
says which defenders count ("a player" excludes that player's planeswalkers and battles). Without a named defender they
stay `ATTACKERS_DECLARED`. "~ blocks [or becomes blocked by] N or more `<creatures>`" is a `related_min` count over the
other side of the block relation, once per declaration (RULE 509.3c/509.3d): `BLOCKS` now carries `blocked_ids` and
`final_block`. +11 (Horn of the Mark, Landroval, Bitter Work, Lairwatch Giant, ...).

## 832 — Counter-batch and nonland-milled heads (PAR-231)

"Whenever you put `<n>` or more `<kind>` counters on `<object>`" is the `COUNTER` event read from the causer's side
(`by_you`) with an ``amount`` minimum -- one placement is one event (RULE 122.6/603.2c), so "that many" counts the
placement. "`<n>` or more `<kind>` counters are removed from ~" reads the new aggregate `COUNTERS_REMOVED` (one per
removal, ``amount`` = counters removed). A loyalty ability's cost now fires those events too
(`GameEngine._pay_loyalty_cost`; no counter replacement is offered on that path, as before), so loyalty heads see +N / -N
costs. "Whenever 1 or more nonland cards are milled" is the `CARDS_MILLED` batch of any player's library
(`nonland_count`). Cards: Defiant Greatmaw, Inspired Tethermage, Nest of Scarabs, Regenerations Restored, Stocking the
Pantry, Terrasymbiosis, Mirelurk Queen.

## 833 — Exile-batch and damage-batch heads (PAR-231)

"Whenever 1 or more cards [an opponent owns] are put into exile [from your graveyard] [during your turn]" is a batch
of `EXILE` events (RULE 603.2c): `EXILE` joined `GameState.BATCHED_EVENT_TYPES` and the multi-card exiling actions are
`simultaneous()` scopes (an exile effect, the flicker exile, delve payment, collect evidence, an "exile your graveyard"
permission), so one action is one trigger and Rakshasa Vizier's "that many" counts the batch. Only cards count (the
`EXILE` event now carries ``is_token``, RULE 111.1). Damage batches reuse the singular damage heads over `DAMAGE`
batches: "1 or more `<sources>` deal [noncombat] damage to a player / your opponents", "~ deals damage to 1 or more
`<creatures>`", "1 or more opponents are dealt noncombat damage" (only the threshold 1, which the damage-event count
answers exactly). "To a player" reads a new per-recipient announcement of the same damage
(`DAMAGE_PER_RECIPIENT`), so damage to two players at once triggers twice (Francisco's ruling). Cards: Rakshasa Vizier,
Stonebinder's Familiar, Master of Barbs, Briarbridge Patrol, Arashin War Beast, Francisco, Fowl Marauder, The Thing,
Ben Grimm.

## 834 — Attachment-scoped trigger heads (PAR-234)

"Enchanted player" / "enchanted opponent" is a player-event actor (`{"subject": "player", "scope": "enchanted"}`, the
Aura's live ``attached_to`` against the acting player, RULE 303.4m), so every player-event verb works for Curses
(draws a card, loses the game). "A `<land | creature | nontoken creature>` enchanted player controls enters / dies" is a
group head with the new ``controller: "enchanted"`` scope. "When enchanted `<land type | land | artifact>` is put into a
graveyard" is the host's `DIES` (RULE 700.4, seen while the Aura is still attached, RULE 603.10a); a self-returning
"return this card from your graveyard" body on such a head is no longer graveyard-only (it triggers from the battlefield
and resolves from the graveyard). "Whenever an Aura [you control] becomes attached to ~ / a creature you control" reads
`ATTACHED_TO_CREATURE` with an ``attach_host`` trigger scope. "Equipped creature becomes blocked by a creature" is the
per-blocker `BLOCKS` event filtered by the new ``blocking_attached_host`` (RULE 509.3d); "when equipped creature
transforms" is `TRANSFORMED` of the attached permanent; "deals combat damage to defending player" is combat damage to a
player. The noun-phrase tail "that's / that are enchanted [or equipped]" joins the shared grammar. Cards: Curse of
Fool's Wisdom, Psychic Possession, Curse of Vengeance, Curse of Clinging Webs, Curse of the Restless Dead, Trespasser's
Curse, the five Genju, Tezzeret's Touch, Viridian Harvest, Bramble Elemental, Siona, Beastmaster's Magemark, Dogmeat,
Reyav, Infiltration Lens, Latulla's Orders, Electryte, Neglected Heirloom.

## 835 — "Is put into a graveyard from the battlefield" head variants (PAR-235)

"A `<permanent>` is put into an opponent's graveyard from the battlefield" is the object's `DIES` with a new ``owner:
"not_you"`` scope (RULE 400.3: the *owner's* graveyard, so a stolen creature dying counts for its owner, and `DIES`
already carries ``owner_id``); "your graveyard" keeps ``owner: "you"``. `normalize` folds "a player's / any graveyard" and
the pre-2011 "from play" into "dies" (RULE 700.4). "`<n>` or more `<objects>` are put into a graveyard from the
battlefield" is the `DIES` `EVENT_BATCH` (RULE 603.2c). A leading "attacking" / "blocking" now distributes over a subtype
alternation ("an attacking Kithkin or Elf"), and `DIES` snapshots ``attacking`` for last-known information (RULE 603.10a).
"A from the battlefield or B card from anywhere other than the battlefield" is a disjoint compound (fires once per card).
Cards: Grim Feast, Kithkin Mourncaller, Liability, Lurking Skirge, Magus of the Bridge, Seer of Stolen Sight, Ulrich's
Kindred, Ultron the Annihilator, Ultron's Auxiliary, Viridian Revel.

## 836 — Trigger-subject filters "another …" / "other than ~" (PAR-233)

The subject and filter grammar behind `another` / `other than ~` heads. A head or target noun may be a union of whole
noun phrases ("nontoken artifact creature or Vehicle", "legendary creature or creature with mana value 1"): RULE 111.9's
token status distributes over the list, a trailing `with` qualifier binds to the last alternative, and every side must
name its own noun (so "attacking or blocking creature with …" stays unclaimed; a plural head ending in "s" is left to
the older single-word alternation). New noun tails: `named ~` (RULE 201.2, the source's own name), `owned by another
player` (RULE 108.3 / 400.3: `not_owned_by_you`, the owner, not the controller), `your team controls` (RULE 810: no teams
here, so "you control"); `with flash or haste` (`keyword_any`), `with toxic`, `with mana value N` (`exact_mana_value`),
`N or more card types` (`min_card_types`, RULE 205.2). Heads: `<subject> other than ~` (`other: True`, RULE 109.1) on
object, damage-source ("a source you control other than ~ deals damage to an opponent") and exile heads ("is exiled from
the battlefield"), `~ or another <type> you control becomes the target of a spell`, `you put a +1/+1 counter on another
creature`, and cast heads `another spell that has <keyword>` / `with 2 or more card types`. `normalize` folds a
multi-word given name ("General Kudro" for "General Kudro of Drannith"). The RULE 603.8 state condition "you control no
permanents other than ~ and have no cards in hand" elides the second "you". `toxic_value` now sums the printed and the
granted Toxic N (RULE 702.164b), and a filtered target operand that resolves to a kind whose frame ignores
`creature_filter` (`permanent_you_control`) stays unclaimed. Cards: Canoptek Spyder, Captain Marvel Shooting Star,
Decorated Champion, General Kudro of Drannith, Gladewalker Ritualist, Isamaru and Yoshimaru, Kasla, Knight of Wundagore,
Slaughter Singer, Slitherwisp, Talon of Pain, The Cheese Stands Alone, Thrasher Brute, Kothophed, Yomiji; side effects of
the shared grammar: Ant-Man, Banishing Slash, Barren Glory, Bumi Bash, Feast of Dreams, Guerrilla Gorilla, Iron Spider,
Isolate, Jedit Ojanen, Kestia, Plague Nurse, Purge, Radiant Purge, Radiant Strike, Ray of Ruin, Saint Traft and Rem
Karolus, Sonic the Hedgehog.

## 837 — Cast-head restrictions and "becomes the target" heads (PAR-236)

The cast and target heads whose bodies already parsed. Cast ordinal (RULE 601.2): "a spell other than your first spell
each turn" is the casting player's second or later cast (`spells_cast_this_turn_at_least`), the typed form "an instant
spell other than the first instant spell that player casts each turn" counts only that type
(`matching_spells_cast_this_turn_at_least`, over the turn's `SPELL_CAST` events), and "your first instant or sorcery
spell from your graveyard each turn" counts only casts from that zone (the `is_nth_matching_…` tally now honours
`spell_cast_from`). Cast origin (RULE 601.2a): "from anywhere other than their hand"; "play a land or cast a spell
from anywhere other than your hand" and "a land you control enters from anywhere other than your hand or you cast a
spell from anywhere other than your hand" are one head per verb (`LAND_PLAYED` and `ENTERS_BATTLEFIELD` gained the
origin, `from_zone_not: hand`); "cast a spell from your graveyard or activate an ability of a card in your graveyard"
reads the new `ACTIVATED_ABILITY` `from_zone` / `source_owner_id`; "casts a spell … or copies a spell" is a cast
ability plus an ordinal-free `SPELL_COPIED` one (RULE 707.10). "That targets …" (RULE 601.2c / 115.1) widened beyond
"a creature you control": players (`you`, `an opponent`), `~`, "an opponent controls" / "you don't control", "A or B"
alternatives and "only a single …" (all targets are one object), as `spell_target_clause` read off the new
`target_player_ids` of the `SPELL_CAST` event (`game/binding/spell_target_predicates.py`); one trigger per spell however
many targets match. Targeted-by (RULE 115): "you become the target of a spell [or ability an opponent controls]" is the
player target (`BECOMES_TARGET.target_player_id`), "you or a permanent you control becomes the target of …" is two heads
(one per target, as the Leovold / Rayne rulings say), and a typed targeting spell ("an Aura spell", "an instant or
sorcery spell") reads `item_instance_id` (`targeting_spell_filter`). Cards: Arcbound Tracker, Ichneumon Druid, Curse of
Shaken Faith, Sevinne the Chronoclasm, Ghostly Pilferer, Shadow of the Goblin, The Lost and the Damned, Neerdiv,
Danitha Spear of Agony, Druid of Horns, Grakk the Pacifist, Leyline of Resonance, Reflective Golem, Reparations,
Amulet of Safekeeping, Dormant Gomazoa, Unsettled Mariner, Rayne, Brine Comber, Fugitive Druid, Silverfur Partisan,
Wild Defiance; side effects of the shared grammar: Faldorn Dread Wolf Herald, Legolas Master Archer.

## 838 — Cost heads with an object clause (PAR-232)

The activated-ability costs whose effect already parsed but whose cost named a qualified object. One shared sacrifice
grammar (`catalogue/sacrifice_clause.py`, RULE 701.17 / 602.2b): a list of distinct objects ("a green creature, a white
creature, and a blue creature" -- each slot needs its own permanent, so one three-coloured creature cannot pay all three),
the source among them ("~ and another green creature", "two lands and ~", "~ and thirteen Blood tokens"), a union that
distributes ("a black or artifact creature"), a multi-word subtype ("an Eldrazi Scion"), and the tails "named X" /
"named ~" (RULE 201.2), "of the chosen type" (the type the source chose as it entered), "with a trap counter on it"
(RULE 122.1) and "attached to ~" (RULE 301.5). `ActivationCost` gained `sacrifice_more` and `sacrifice_with_self`; the
older one-slot, pair and counted forms keep their readings (the clause is used only where the single-word recognizers
cannot read the same words). Also: "Remove 1 or more <kind> counters from ~" is the free count with a floor of one
(`minimum_x`; "that much" then reads the existing `counters_removed_as_cost` snapshot), "Tap three **other** untapped
creatures you control", "Return a **tapped** creature you control to its owner's hand", and a discard cost that names a
two-type union ("a land card or Shrine card") or "a historic card" (RULE 700.6). "an amount of {B} equal to the
sacrificed creature's mana value" is now a real mana amount (it was read as a fixed {B}). Engine: the picks are the
player's (`sacrifice_cost.slots` on the legal action, answered through `tap_choices`; a targeted ability asks for them
after its targets; an activated "Discard N cards" cost now offers `discard_cost`); an unpayable group is not offered and
raises without side effects; every other cost consumer (ward, additional / alternative cast costs, the mana planner)
refuses a multi-permanent sacrifice instead of charging less. Cards: Angel's Herald, Behemoth's Herald, Demon's Herald,
Dragon's Herald, Sphinx's Herald, Doom Cannon, Etchings of the Chosen, Bubbling Cauldron, Deathless Behemoth, Drowner of
Hope, Shadowborn Apostle, Trap Digger, Jungle Patrol, Soldevi Adnate, Ronin Shadow Stalker, Magus of the Order, Kyscu
Drake, Great Hall of Starnheim, Sandstone Deadfall, Glass-Cast Heart, Keskit the Flesh Sculptor, Viscerid Drone, Arcee
Sharpshooter, Voyager Glidecar, Urban Retreat, Sanctum Spirit, Sanctum of Shattered Heights.

## 839 — Reveal-X, untap-others and counter-from-another cost clauses (PAR-247)

The three cost shapes PAR-232 left over, on its player-pick contract. "Reveal X <colour> cards from your hand" (the
Martyr cycle, RULE 701.20a / 602.2b): the player announces X and picks exactly X cards of that colour; they are shown to
every player (`GameState.reveal_card`, so the opponent's view lists them in `known_cards`) and stay in hand; X reaches the
body (damage / pump / "unless its controller pays {X}"). "Untap two tapped blue creatures you control" (Crackleburr, Halo
Fountain; RULE 602.2b / 701.26b): `ActivationCost.untap_others`, picked from the tapped pool and offered as the
`tap_cost` shape flagged `untap` (answered with `tap_choices`); a `{Q}` source is never in its own pool. "Remove a
+1/+1 counter or a charge counter from a permanent you control" (Ion Storm), "a counter from an artifact, creature, land,
or planeswalker you control" (Soul Diviner), "a time counter from a permanent you control or suspended card you own"
(Rift Elemental): the permanent and the counter kind are the player's pick (`counter_cost` on the legal action,
answered with `counter_choice` + `counter_kind`; without a pick the first workable holder stands in); the removal goes
through the rules primitive so the last time counter off a suspended card fires its Suspend trigger (RULE 702.62a).
Benthic Explorers stays unclaimed: its cost is read only for "you control" permanents and its mana (the types the
untapped opponent land could produce) has no model. Cards: Martyr of Ashes, Martyr of Frost, Martyr of Spores,
Crackleburr, Halo Fountain, Ion Storm, Rift Elemental, Soul Diviner.

## 840 — Single-graveyard exile cost and player-picked graveyard exiles (BUG-53)

"Exile two creature cards from a single graveyard" (Night Soil, RULE 602.2b): `ActivationCost.exile_from_graveyard_single`;
the cards may come from any player's graveyard but all from the same one, and a cost with no graveyard holding enough
cards is unpayable (ruling). The cost regex reads "from a single graveyard"; the dict form of `parse_activation_cost`
no longer overwrites a text-parsed flag with False. Engine side (no parsing change): fixed-count "exile N [type] cards
from your graveyard" activation costs offer `graveyard_exile_cost` on the legal action and validate the player's picks
instead of exiling the first matching cards. Cards: Night Soil.

## 841 — "attacking or blocking <noun> with[out] <keyword>" adjective pair (PAR-246)

One noun carrying two combat-status adjectives (RULE 506.4 / 509.1; either status qualifies). The v836 noun-phrase
union grammar still rejects the shape on purpose; `subgrammars.attacking_or_blocking_reading` is the dedicated reading:
"target attacking or blocking <creature | creature subtype> [with <keyword>] [an opponent controls]" resolves to the
plain `creature` (or `creature_you_dont_control`) pool plus `creature_filter` `attacking_or_blocking` (+ `subtype` /
`keyword`), so the existing power/toughness and "without <keyword>" quality tails compose and the engine enforces every
qualifier at announcement and at resolution. The bare phrase keeps the `attacking_or_blocking_creature` kind. A noun
that is neither "creature" nor a creature type fails closed. Divided damage gains "target attacking or blocking
creatures without flying". Cards: Puncturing Light, Searing Light, Skyshooter, Takeno's Cavalry, Venomspout Brackus,
Rock Slide, Rashida Scalebane (unplanned). Residue: Sonar Strike (three-state union + Bat rider), Spirit Flare (two-
target "if you do" damage equal to its power), Unerring Sling (tap-an-untapped-creature cost + "tapped creature's power").

## 842 — zone-arrival heads: "is returned to hand" / "is put into a library" (ENG-54)

New `RETURNED_TO_HAND` / `PUT_INTO_LIBRARY` events (RULE 603.6c; engine detects them as a zone diff when a simultaneity
scope closes, `GameState._announce_hand_and_library_arrivals`, plus a look-back announcement from `return_to_hand` /
`return_to_library` / `shuffle_into_library` while the permanent is still in play, RULE 603.10a; drawing, searching,
milling, reordering and setup moves are not arrivals). `object_trigger_head._parse_hand_library_arrival_head` reads
"`<subject>` is returned to [your | an opponent's] hand [from the battlefield]" and "`<n>` or more `<cards>` are put into
[a | your | an opponent's] library [from anywhere]" (batch form -> `EVENT_BATCH`, RULE 603.2c). A permanent subject with
no stated origin names the battlefield (Tameshi's ruling); "cards" name any zone. Cards: Azorius Aethermage, Stormfront
Riders, Tameshi Reality Architect, Dutiful Knowledge Seeker (now MODELED). Residue: Wan Shi Tong, All-Knowing's head parses
but its enters ("target nonland permanent's owner puts it into their library second from the top or on the bottom") stays
unclaimed.

## 843 — Living metal back faces: "<Subtype> spells you control can't be countered", "~ and at least N <group> attack" (MEC-137)

`static_handlers._static_grant_cant_be_countered` accepts a creature-subtype adjective ("Human spells you control can't be
countered", RULE 205.3 / 101.2): `grant_cant_be_countered` scope `subtype_spells_you_control` + `subtype`, enforced by
`RulesEngine._is_cant_be_countered`; any non-subtype adjective stays unclaimed. `object_trigger_head` gains
`_SELF_AND_AT_LEAST_ATTACK`: "~ and at least N `<group>` attack" without "other" (a source outside the group is never one of
the N), the same `ATTACKERS_DECLARED` head as "~ and at least N other `<group>` attack". Living metal itself is engine-side
(`binding.core._attach_living_metal_static`, no parser change). Cards: Goldbug, Scrappy Scout (back face, now MODELED).
Arcee, Cyclonus, Starscream and Ultra Magnus back faces are hand-authored (catalogue).

## 844 — Counter-bearing ETB variants: "~ escapes with N counters", "enters with N counters for each creature card in your graveyard" (PAR-239)

`catalogue/counters.py` gains two entry-counters shapes, consumed by `RulesEngine._apply_entry_counters`: `escape_gate`
("~ escapes with N `<T>` counters on it", RULE 702.138a; applied only when `cast_via_escape`, which `reset_as_new_object` now
clears per RULE 400.7 so a reanimated copy gets none) and `creature_cards_in_graveyard_scale` ("...for each creature card in
your graveyard", counted as the permanent enters, RULE 614.1c). The "instead", "when it enters this way", quoted-ability and
"your choice of" escape riders stay unclaimed.

## 845 — Token creation with a quoted granted ability: "with toxic 1 and \"...\"", Pilot crew/saddle bonus, "It has \"...\"" sentence (PAR-238)

The `create_token` row accepts the native quoted ability after a keyword list joined by "and" (Phyrexian Mite: toxic 1 and
"~ can't block.") and as its own "It has \"...\"" sentence; `create_token_quoted_cda` takes the same sentence form (Ajani
Goldmane, Daxos). A new static row `crew_saddle_power_bonus` claims "~ [saddles Mounts and] crews Vehicles as though its power
were N greater" as `combat_restriction` kinds `crew_power_bonus`/`saddle_power_bonus`; `GameEngine._crew_power_of` reads them
(replacing the oracle-text regex) and only counts the saddle bonus toward Saddle. The quoted body still goes through the normal
segmenter; a body naming the creating card (`named ~`) stays unclaimed.
"846": PAR-250 — `create x <tokens>, where x is <amount>. The tokens have "<ability>"` (Cloudspire Coordinator, Return of the
Mole Man): `segmenter._WHERE_X_TOKENS_HAVE_RE` folds the sentence into the token row's own `with "<ability>"` form before the
ordinary where-X reading, so every token owns the ability natively. New amount `event_count` reader
`_entered_this_turn_amount` for "the number of <subtypes/type> that entered the battlefield under your control this turn"
(ENTERS_BATTLEFIELD predicate shared with the trigger grammar; only subtype/subtype_any/card_type filters). The activated-ability
`activate only as a sorcery` tail is now also recognised directly after a closing quote.
"847": PAR-241 — signed self scaled pump `~ gets -N/-N for each card in your hand` (Dread Slag, Geralf's Masterpiece, Grim Strider,
Stingerback Terror; also Mogg Squad, Nyxathid): `_SELF_ANTHEM_FOR_EACH_RE` accepts a signed per-unit amount. `{cost}: put target card
from your graveyard on the bottom of your library` (Barkform Harvester, Epitaph Golem, Tomb Trawler, Transplant Theorist, Cybernetic
Specialist): the existing `graveyard_card_to_library_bottom` row also reads the own-graveyard form (`target_kind="graveyard_card"`).
"848": PAR-242 — copy exception `you may have ~ enter as a copy of <pool>, except it has "<ability>"` (Copycrook, Evil Twin, Mercurial
Pretender): the quoted ability is validated through `segment_line` and carried as `enter_as_copy.add_ability_lines`; the engine stores
it in `Card.granted_ability_lines` (RULE 707.9a copiable value, inherited by copies of the copy) and `specs_for` parses it on top of the
copied abilities. Bodies the ability grammar does not model (Gigantoplasm, Progenitor Mimic, Mocking Doppelganger, Callidus Assassin)
keep the clause unclaimed. `whenever ~ becomes blocked, you may untap it and remove it from combat` (Gustcloak cycle): new
`untap_self_remove_from_combat` row emitting `tap{untap}` + `remove_from_combat` (RULE 506.4).
"849": PAR-242 — the four remaining copy-exception bodies. Progenitor Mimic / Sphinx of False Conclusions: new `is_token` static
condition (RULE 111.1; `if ~ isn't a token` = `not` over it), a self-subject leading `if` on it now also gates the trigger itself
(RULE 603.4, `_SELF_TOKEN_STATUS_GATES`), and a self DIES `create a token that's a copy of it` copies the dying permanent's
`copiable_card` (`copy_permanent` `trigger_event`). Callidus Assassin: `enter tapped as a copy` (`enter_as_copy.enter_tapped`, only when
the copy is taken) and `object_phrase` reads `[up to N] other|another target creature [you control]` onto `other_creature` /
`other_creature_you_control` (any other noun stays unclaimed). Mocking Doppelganger: static `other creatures with the same name as ~ are
goaded` (`goaded` over a structured same-name selector, RULE 701.15b). Gigantoplasm: `~ has base power and toughness X/X` with no stated
duration (self subject only) is a `rest_of_game` `grant_until` pinned to the source visit (RULE 611.2a, 613.4b).
"850": PAR-253 — become-a-copy exceptions. `~ becomes a copy of that creature/that card/it/the sacrificed creature[ until end of
turn], except …` (`become_copy_of_previous_subject` under a previous-subject reading, `become_copy_of_sacrificed` for the cost's last-known
object, RULE 608.2h) and `target creature card in your graveyard with mana value X` / `another target creature you control` targets, with the
tail shared by every copy form (`static_handlers.copy_exception_params`): `it has this ability` / `it has flying and this ability` / `it has
this ability and "<quoted>"` keep only the resolving ability (RULE 707.9a, identity of the ability, a reflexive trigger naming its parent),
keyword lists (`haste and dethrone`) and quoted abilities (`add_ability_lines`, a copiable value). Timed copies take the same tail
(`copy_for_duration`, `until your next turn, except …`). `an enchantment you control` enter-as-copy pool; `if you're not the monarch`
condition; a copy's `, except it …` tail no longer makes the pronoun look like a later reference to the source under a group trigger.
"851": PAR-252 — prepared state beyond the self form (RULE 723.3). `target creature [you control / an opponent controls] [that
attacked this turn] becomes prepared|unprepared` (`become_prepared` / new `become_unprepared` with `target_kind`, `attacked_this_turn`
object filter), `each creature you control becomes prepared|unprepared` (`selector`), `~ becomes unprepared` and, under a previous-subject
reading, `it becomes unprepared` (Infinite Coursework's tapped host). New `source_prepared` state condition (`if ~ isn't prepared` = `not`
over it, gating both the trigger, RULE 603.4, and the effect on resolution) and `opponent_has_more_cards_in_hand` (Joined Researchers).
`choose up to one —` is now a triggered-ability modal header (`modes.optional`, the engine's existing zero-or-one path); a modal *spell*
with that header stays unclaimed.
"852": PAR-254 -- "from among the cards milled this way" as the referent of an optional pick. `mill N cards. you may put a <filter> card
from among the cards milled this way into your hand[. if you don't, <effect>]` and `each player mills N cards. you may exile a <filter> card
from among the cards milled this way. if you do, <effect>` (RULE 701.17: only the cards that instruction put into the graveyard; RULE 608.2d:
"if you don't" also holds when no milled card qualifies). The glue is one `choose_objects` over `pool_zone="milled"`: "if you don't" is its
`else_effects`, "if you do" its `then` (so `~ becomes a copy of that card, except it has this ability` reads the exiled card). The filter
vocabulary is `parse_object_phrase`'s (`a Plains card or a creature card with mana value 3 or less`, `noncreature, nonland`, `artifact creature
card or Vehicle card`). Engine: a `for_each` over players whose body mills now gathers every player's cards into one "milled this way" pool
(`GameContext.mill_loop_pool`) instead of keeping none.
"853": PAR-240 -- conditional tapped entry on the land count, positive form: `if you control N or more other lands, this land enters tapped`
(Cave of the Frost Dragon, Den of the Bugbear, Hall of Storm Giants, Lair of the Hydra). RULE 614.1c: it is a replacement of the entry itself.
`catalogue/lands.py` folds it into the existing `unless_count` condition (tapped iff others >= N is untapped iff others <= N - 1), so the engine
evaluates it with the same controller-only, other-than-the-entering-land count as slow/fast lands. Engine: the plain land count now also
excludes the entering object itself, not only by being read before it joins the battlefield.
"854": PAR-244 -- the Talent cycle (Elspeth's, Rowan's, Teferi's, Vivien's, Liliana's Talent): Auras whose clauses name `enchanted planeswalker`
(RULE 303.4m, the Aura's host). Trigger heads: `you activate a loyalty ability of enchanted planeswalker` (`event_heads`: `ACTIVATED_ABILITY`,
host-scoped by the `attached_permanent` subject, plus the new trigger key `activator_is_you` -- RULE 602.2, the activating player is the
Aura's controller) and `a creature deals damage to enchanted planeswalker` (`object_trigger_head`: trigger key `recipient_is_attached_host`,
read live per firing). Bodies: `put a loyalty counter on enchanted planeswalker` (`add_counters` kind `loyalty`, host mode, not a target),
`copy that ability. you may choose new targets for the copy` (`copy_ability` on the event's `stack_id`; RULE 707.10, a copy is not an
activation, so it neither re-fires the Aura nor spends the once-per-turn loyalty activation) and `put all creature cards from all graveyards onto
the battlefield under your control` (`return_from_graveyard`, `each_player` + `under_your_control`; also the Rise of the Dark Realms body).
Also: a `pump` whose target is `up to one target ...` now carries `optional` (RULE 601.2c) instead of demanding a target.
"855": PAR-237 -- a modal header behind an activation cost: `<cost>: choose 1 —` plus two or more bullet lines (RULE 700.2 behind RULE 602.1) becomes one
`activated` spec with `modes` on the existing `ActivatedAbility.modes` path (MEC-43). `gate._split_activated_modal_block` probes the cost by segmenting
`<cost>: draw a card.`, so any cost the activated grammar claims also fronts a modal block; a probe yielding a restriction or a non-activated kind is rejected.
Only the plain single-pick header: `or both`, `N or more` and `that hasn't been chosen` stay unclaimed (no binder/engine branch; the last is PAR-255).
"856": PAR-251 -- `creature or vehicle card` graveyard type word (`GRAVEYARD_TYPE_WORD`, `graveyard_target_kind`): target kind `<scope>_graveyard_creature_or_vehicle`, matched in
`game/targeting._GRAVEYARD_TYPE_FILTERS` as a creature card or a card with the Vehicle subtype (RULE 301.7: a Vehicle card is an artifact card, never a creature card, in a graveyard).
Closes Back on Track, Broodheart Engine, Fire Nation Salvagers (`that_player_` scope), Imperial Recovery Unit (with the `max_mana_value` cap) and Okiba Salvage (the conditional counter rider already parsed).
"857": PAR-248 -- `exile all creature cards from your graveyard` joins the `exile_all_graveyards` row (RULE 406.2, untargeted mass exile) as `controller_only` + `card_type: creature` + `track_exiled_with`
(RULE 607.2a link for Yggdrasil's "exiled with" ability; the effect gained the `controller_only` and `track_exiled_with` params). Also: `linked_exile_move` onto the battlefield followed by the bare `it gains haste until end of turn` pump folds into `haste: True` on the move (`segmenter._fold_rider_dicts`), granting haste to the returned card instead of the source. Closes Yggdrasil, Rebirth Engine and Zombie Mob.
"858": PAR-255 -- the activated modal header `<cost>: choose 1 that hasn't been chosen [this turn] --` (RULE 700.2 behind a RULE 602.1 cost) is claimed by `gate._split_activated_modal_block`; the spec carries `modes["exhaust"]` = `"turn"` (resets every turn) or `"permanence"` (lasts while the permanent stays on the battlefield, RULE 400.7). `ActivatedAbility.modes_exhaust` holds it and the engine tracks the chosen set on the ability (per object, per ability), refuses a spent mode in `activate_ability` before costs and omits it from `legal_actions`. Closes Kargan Intimidator, Survivor's Med Kit, Three Bowls of Porridge.
"859": PAR-243 -- `is dealt excess noncombat damage` (RULE 120.4a) is claimed as a recipient-side DAMAGE head, singular (`a creature an opponent controls is dealt ...`, `a creature or planeswalker an opponent controls is dealt ...`) and as a simultaneous batch (`1 or more creatures your opponents control are dealt ...`, one trigger per damage batch). The DAMAGE event now carries `excess_damage` (`DamageDeathMixin._excess_damage`: lethal damage read before the damage is marked, deathtouch counting 1, loyalty for a planeswalker, defense for a battle, the smallest lethal amount for a multi-type permanent); the head filters on `event_minimums.excess_damage >= 1` and the body's `where X is that excess damage` / `damage equal to the excess` binds X to that event field. New `amass_x` row (`amass Orcs X`) refused by `gate._amass_x_ok` unless a `bind` measured the X; under a recipient-side DAMAGE head `other than that permanent` stamps `excluding_trigger_subject_key` = `target_id` (`TargetSpec.excluding_trigger_subject_key`) so the damaged permanent is excluded, not the damage source. Closes Fall of Cair Andros, Magmatic Galleon and Toralf, God of Fury.
"860": PAR-249 -- a token's quoted ability that names the card that created it (RULE 201.5: Deathpact Angel, Rekindling Phoenix, Sengir Nosferatu, Sound the Call). `normalize._keep_quoted_named_literal` rewrites `named <this card's name>` *inside double quotes only* to `named <<lowercased name>>` instead of folding it to `~` (a bare `~` in the same quotes still means the token), so the creating card's printed name travels as a fixed literal in the token's own rules text and survives the creating card changing zones or being a Clone copy (RULE 707.2 copiable name). Readers: `count_phrase` (`cards named <<x>> in each graveyard` -> `filter.name`, Sound the Call's `~ gets +1/+1 for each ...`), `return_from_graveyard` (`target card named <<x>>` / `a card named <<x>>` -> `creature_filter.name`, an exact `card_query.name_matches`), and the new `return_exiled_named` row + `ReturnNamedExiledCardEffect` (untargeted pick among face-up exiled cards of that name, `return_from_exile_to_owner` chosen-object action, enters under its owner's control). The two existing `named ~` fail-closed guards stay: they now see only a true self reference. A name outside `[a-z0-9' -]` is unread, so the clause stays UNMODELED. The marker is internal: `normalize.display_named_literals` strips it to the plain (lowercase) name, applied recursively to every string of `GameSession.view` and `legal_actions` (wire `oracle_text`, stack/ability descriptions, table messages, pending-choice prompts, static-effect descriptions); the engine's own token text keeps it for re-parsing.

"861": BUG-57 -- marker only, no behaviour change. A clause whose target phrase says "another target ...", "any other target", "up to one other target ..." or "target ... other than ~" (RULE 109.5, 115.1) now stamps `excludes_source: True` on every effect it builds that announces a target (`handlers._stamp_excludes_source`, nested reflexive/delayed bodies included; a multi-requirement effect is marked whole, never left half-marked). `resolve_target_kind` already reads those words down to the plain kind, so the kind alone cannot tell "another target creature" from "target creature"; the engine will read the marker when plain targets start offering their own source. Nothing reads it yet. `_OTHER_TARGET_PART_RE` now aliases `subgrammars.OTHER_TARGET_PART_RE`.

"862": BUG-60 -- the whole-board legend-rule exemption "The \"legend rule\" doesn't apply to permanents you control." (RULE 704.5j; Sakashima of a Thousand Faces) is a static row (`static_handlers._static_ignore_legend_rule`, `ignore_legend_rule` affects you), so a copy can store it as a RULE 707.9a granted ability line and a Clone of the copy re-binds it. Narrower scopes (tokens, Slivers, this turn) stay unclaimed.

"863": PAR-245 -- the per-card graveyard-exit head `whenever a[n] <type> card leaves your / an opponent's graveyard` (RULE 603.2c: one trigger per card, unlike the batch "one or more ... leave") is claimed as `CARD_LEFT_GRAVEYARD` with `graveyard_owner` `you` or `opponent` plus `left_graveyard_types` (`segmenter._CARD_LEAVES_GRAVEYARD_TRIGGER_RE`; the binder's owner predicate learned `opponent`). Also: `~ enters with a +1/+1 counter on it for each <types> card exiled with it` (`counters._TYPED_CARDS_EXILED_WITH_ENTRY_RE`, flag `exiled_with_card_types`, counted off the spell's linked Delve exile when it enters); `your opponents control no creatures` as a `control_count` condition over `of: opponents` (`count_phrase._OPPONENTS_CONTROL_NO`); and a joined subtype list as a pump/grant group subject (`goblins and orcs you control`, `shared._GROUP`). Closes Murktide Regent, Along the Crooked Way and Erebos's Titan. Fail-closed fix: a line opening `<keyword> abilities ...` / `<keyword> costs ...` is a sentence about the keyword, not a keyword line (`segmenter._KEYWORD_SENTENCE_RE`), so the cost reductions it states are no longer silently dropped under a bare keyword claim. Eight cards were falsely MODELED by it and are now UNMODELED: Boom Scholar (would have been, with the new group subject), Catalyst Stone, Dragonkin Berserker, Fluctuator, Hulk Gamma Goliath, Memory Crystal, Silver-Fur Master and Warbringer.

"864": PAR-256 -- scoped activated-ability cost modifiers (RULE 601.2f, 602.2b, 118.7). `static_handlers._static_ability_cost_modifier` claims "<keyword> abilities [of <group>] [you activate] cost {N|X} less/more to activate [for each <count>| , where X is ~'s power]" (kinds cycling, boast, exhaust, power-up, loyalty; ninjutsu as a keyword cost) and "activated abilities of <group> cost ..." with the optional "can't reduce the mana in that cost to less than N mana" floor; the group is parsed apart (`other`, `you control`/`your opponents control`, `tokens`, `cards in your graveyard`, `that target ~`, a card type or Equipment). `_static_keyword_cost_modifier` claims "<flashback|buyback|dash|unlock> costs [you pay | your opponents pay] cost {N} less/more". Both emit `cost_reduction` (`scope: activation` with `ability_kind`/`activator`/`source_group`, or `scope: keyword_cost` with `keyword`/`payer`). Boast's once-per-turn marker now carries `keyword: boast`. Closes Agatha of the Vile Cauldron, Bladegraft Aspirant, Boom Scholar, Catalyst Stone, Dragonkin Berserker, Eidolon of Obstruction, Embalmer's Tools, Fluctuator, Heartstone, Hulk Gamma Goliath, Inquisitive Glimmer, Memory Crystal, Mutagen Man, Silver-Fur Master, Warbringer (+15, 0 lost); Brutal Suppression (additional sacrifice) and Thran Portal (additional life on a mana ability) stay unclaimed.

"865": MEC-138 -- additional non-mana activation costs (RULE 601.2f, 602.2b, 605.1a, 119.4). `static_handlers._static_additional_activation_cost` claims "activated abilities of <group> cost an additional \"sacrifice a <land|creature|artifact|enchantment>\" to activate" and "mana abilities of ~ cost an additional N life to activate", emitting `cost_reduction` with `scope: activation`, `additional_cost` (`{sacrifice: type}` or `{pay_life: n}`), `source_group` and, for the mana form, `mana_abilities_only`. The engine adds the cost to the matching abilities (`continuous.additional_activation_costs`, `ActivationCost.with_additional_costs`; mana abilities through `mana_abilities_for`). The ability group learned `nontoken <subtype>s` and any creature subtype noun (`_ability_group`). Closes Brutal Suppression and Thran Portal.

"866": BUG-62 -- keyword lines claim only the keyword, its cost and reminder text. `segmenter.is_keyword_line` rejects a line with a further sentence unless the keyword parameter carries it (`_CARRIED_KEYWORD_RIDER_RE`: equip/crew "Activate only once each turn", suspend X "X can't be 0"), and `_is_keyword_token` rejects an evoke dash cost other than a mana cost or "Exile a <color> card from your hand". Crew now carries "Activate only once each turn" as `once_per_turn` (`keywords.CREW_ONCE_EACH_TURN_RE`, `_crew_activated_ability`), like equip. Sweep of the 1650 distinct keyword lines on MODELED cards: 4 flips to UNMODELED, 0 gains. Lost: Fugitive Codebreaker (disguise cost reduction has no engine primitive), Fraternal Exaltation (Un-card joke text opening on "Sneak"), Cheer ("Evoke--Celebrate an opponent" is not payable), Ob Nixilis, the Adversary (casualty copy rider "starting loyalty X" not modeled). Exert lines stay claimed: the engine models exert off the Scryfall keyword.

"867": BUG-64 -- "Cumulative upkeep--<cost>" claims only a dash cost the engine pays once per age counter (RULE 702.24a/b). `keywords.cumulative_upkeep_dash_payable` whitelists a mana run, "Pay N life", "Sacrifice a <type>", "Put a -1/-1 counter on this <type>" and "Discard a card"; `parse_keywords` records that text as the keyword's `cost` (the Ward/equip idiom, read by `costs.parse_activation_cost`), `segmenter._is_keyword_token` leaves any other dash cost unclaimed, and the quoted grant in `static_handlers` applies the same check. Engine: `_scale_cumulative_upkeep_cost` multiplies life, discard and a counter on ~ and turns "sacrifice a <type>" into `sacrifice_count` of N, `_pay_player_cost` pays `add_counters_cost` on the source, and the sacrifice-unless-pay offer moved from `RulesEngine` to `GameState.pending_sacrifice_unless_pay` so undo keeps it. Full-pool diff: 0 gains, 8 flips to UNMODELED (they were MODELED with no recorded cost, so the permanent aged but never asked for payment): Toy Boat (joke text), Karplusan Minotaur (flip a coin), Jotun Grunt (cards from a single graveyard to the library bottom), Sheltering Ancient (+1/+1 counter on an opponent's creature), Varchild's War-Riders (an opponent creates a token), Wall of Shards (an opponent gains life), Psychic Vortex (draw a card), Braid of Fire ("Add {R}" adds mana rather than spending it). Gallowbraid, Glacial Chasm, Inner Sanctum, Morinfen, Phyrexian Soulgorger, Polar Kraken, Aboroth, Vexing Sphinx and the granted Decomposition now really pay.
"868": BUG-65 -- "Cumulative upkeep {G} or {W}" records both alternatives (RULE 702.24a: "each choice is made separately for each age counter"). `keywords.cumulative_upkeep_mana_alternatives` turns two distinct single colored symbols into one hybrid symbol (`{G/W}`, RULE 107.4e), which `CumulativeUpkeepEffect` repeats once per age counter and the ordinary hybrid payment path pays with any mix; before, only the first symbol ({G}) was kept, so the permanent was sacrificed when the player could have paid with {W}. Any other "<cost> or ..." leaves the line unclaimed, and the quoted grant in `static_handlers` applies the same helper. `_scale_cumulative_upkeep_cost` also scales the label so the pay offer shows the total owed. Full-pool diff: 0 gains, 0 flips; Arctic Nishoba, Earthen Goo, Jotun Owl Keeper and Krovikan Whispers stay MODELED with the corrected cost.

"870": PAR-257 -- standing Aura ability-removal compounds (RULE 613.1f): the same host gets a P/T modifier and loses all abilities, or loses all abilities and does not untap during its controller's untap step. `attached_ability_loss` composes `remove_all_abilities` scoped to `attached_permanent` with the existing attached `anthem` or `no_untap` reader. These remain Aura statics (RULE 611.3b), so attachment changes or Aura departure immediately change the affected host; no one-shot `grant_until` is synthesized. Bare ability loss and extra, conditional or mixed-subject compound tails remain unclaimed.

"871": PAR-260 -- rank-plus-surname self-reference (RULE 201.5). `normalize._rank_surname_form` builds "<rank> <last word>" from the card's own name (text before the first comma, so quoted nicknames and ", Operations" suffixes are skipped) when it starts with a `SELF_NAME_RANK_WORDS` rank and has at least `RANK_SURNAME_MIN_WORDS` words; `_fold_self_name` folds that exact phrase to the self token. A bare rank word is never folded.

"872": PAR-258 -- "differently named <phrase>" as a count (RULE 201.2). `count_phrase.parse_count_phrase` reads the prefix as the existing `distinct: name` selector, so every reader of a count phrase (where-X and "equal to the number of" amounts, "you control N or more ..." conditions, per-unit discounts) gets it without a per-slot row. Activated abilities read "This ability costs {X} less to activate, where X is the number of <phrase>" into `ActivationCost.dynamic_reduction` (one generic per counted object; the engine floor at zero generic is unchanged). New rows: "You have no maximum hand size until your next turn" (a `grant_until` `no_max_hand_size` with `your_next_turn`), and "<pump>, where X is the number of <non-creature phrase>. If X is N or more, <rider>." as a `bind` whose body ends in an `if_else` gated by an `amount_compare` on the same count (only a pump head over a count the pump cannot change is claimed).

"873": PAR-259 -- Planet land tokens and Planet-card searches. `tokens_animate_misc.create_named_land_token` claims "create [a|N] [tapped] planet land token[s] named <name> with \"{T}: Add one mana of any color.\"" (RULE 111.10, 110.5a, 605.1a, 205.3i) as `create_token` with the new `is_land` param (`CreateTokenEffect.is_land` -> `synthesize_token_card`: a `Token Land -- Planet`, never a creature) plus the canonical mana-ability text the mana model reads; any other quoted body or land subtype stays unclaimed. `search_control_attach._SEARCH_NAMED_CRITERIA` gains "a basic land card or planet card" = `{"or": [{"basic": True}, {"type": "planet"}]}` (RULE 205.3i). Newly MODELED: the five Anomaly lands minus Temporal (its "mill 4, then put a permanent card from among them into your hand" is a separate open clause), David and Carol Marcus, Genesis Effect, Saurian Explorer, Stable Wormhole.

"874": MEC-139 -- Beam me up (RULE 702.196). The keyword joins the RULE 702 catalogue (`keywords.py`, cost shape; `parse_keywords` also cross-checks the printed line so a cache without Scryfall's keyword still binds the cost). Static rows: `graveyard_beam_me_up_grant` (Scotty's "During your main phase, each card in your graveyard has beam me up. The beam me up cost is equal to that spell's mana cost. ~ can't be beamed up to cast a spell this way." -> `grant_beam_me_up`) and `cant_be_beamed_up` ("<attached> [doesn't untap during its controller's untap step and] can't be beamed up" -> `no_untap` + the synthetic `cant_be_beamed_up` `grant_keyword` flag, RULE 702.196b). `search` gains the named criterion "an aura, equipment, or spacecraft card" (Federation Resupply) and the dig grammar accepts "put the rest on the bottom in a random order" without "of your library" (There's Coffee in that Nebula).

"875": PAR-262 -- flavor-labelled mode bullets and modal-trigger bodies. Mode flavor names (RULE 207.2c) were already read by `gate._parse_mode_body` (retry after the dash, label kept in the mode description), so the ticket's cards failed on their bodies, not their labels. The unbounded header "choose one that hasn't been chosen —" (RULE 700.2, no "this turn") is claimed on a modal *triggered* ability as `modes["exhaust_permanent"]` (`TriggeredAbility.modes_exhaust_permanent`; the chosen set lives on the ability, survives clone/undo, and starts over for a new object via `reset_as_new_object`, RULE 400.7); a modal *spell* with it stays unclaimed. The escalation header "choose one. If you have no cards in hand, choose one or more instead." joins `conditional_modal_override` as the trigger-only condition `hand_empty` (the trigger's mode choice reads the controller's hand as it is put on the stack). Graveyard-return vocabulary: `artifact creature`, `spacecraft`, `creature and/or spacecraft`, `non-doctor permanent` card kinds (`targeting._GRAVEYARD_TYPE_FILTERS`). "you lose the game." is the `lose_game` row (life_loss.py). The mass edict reads "a nontoken artifact or enchantment of their choice" and the `nontoken` qualifier now prefixes every type word, not only "creature" (`continuous.matches_permanent_word` peels `nontoken_` before the `_or_` split). `normalize` folds "this spell deals N damage" to `~` (Set Phasers to . . ., You Hear Something on Watch). `flicker_sequences.delayed_dying_return_specs` reads "that card/creature" as the pronoun (Dr. McCoy). Flips 22 cards (zero regressions): Dathon and Picard at El-Adrel, Kobayashi Maru Scenario, Set Phasers to . . ., Stray from History, Resistance Is Futile, Emergency Holographic Crew, Captain James T. Kirk, Dr. Leonard "Bones" McCoy, plus Archfiend of the Dross, Choose Your Weapon, Demonic Pact, First Stage of Magic Design, Gandalf the Grey, Kimoyo Beads, MagicConsecrated Sphinx, Moriok Scavenger, One with Death, Scarecrone, Silent Hallcreeper, Skeleton Shard, Tribute to the Wild, You Hear Something on Watch. Rules of Acquisition stays unmodeled: its "target opponent gains control of target permanent you control. If they do, ..." mode needs a give-control effect (Donate family).

"876": PAR-277 -- the Donate family: a control change whose recipient is not the ability's controller (RULE 110.2, 611.2, 115.1d). `search_control_attach._GIVE_CONTROL_RE` claims "target player | target opponent | that player gains control of target <permanent> you control" (also an unscoped "target creature", Wrong Turn; "target artifact, creature, or land you control"; a subtype word narrows "permanent you control", Treasure/Horse) and "choose another player. That player gains control of target Treasure you control" as the new `give_control` effect (`GiveControlEffect`: the player target is announced before the permanent, both are re-checked at resolution, control is indefinite so it survives the source leaving, RULE 302.6 summoning sickness and RULE 506.4 removal from combat follow from `gain_control`; "that player" reads the antecedent / trigger player, "another player" is a resolution-time pick with the `give_control_recipient` choice when several remain). `segmenter._GIVE_CONTROL_IF_THEY_DO_RE` gates a target-free rider behind the new `control_changed_this_way` condition ("If they do", RULE 608.2c: an illegal target or a recipient who already had it skips the rider), and `_GAIN_CONTROL_THEN_FORMER_DRAWS_RE` reads "Gain control of target nonland permanent an opponent controls. That opponent draws N cards." through the new `former_controller` referent (`GameContext.former_controller_ids`, also fed by `gain_control_until_eot`). "Then each player loses life and discards cards equal to the number of permanents they control but don't own" (Blim) is one for_each over the players with the new object filter `controlled_not_owned`; "remove ~ from combat" is the `remove_from_combat` source row. The object-phrase rewrite never produces `give_control` (it would turn "this creature" into an arbitrary target). Flips 9 cards (zero regressions): Bazaar Trader, Blim Comedic Genius, Discerning Financier, Donate, Harmless Offering, Wrong Turn, Bill Ferny Bree Swindler, Rules of Acquisition, Mijae Djinn. Zedruu the Greathearted stays unmodeled ("permanents you own that your opponents control").

"877": MEC-141 -- Face a dilemma (RULE 700.17). The trigger head "whenever you face a dilemma" (`player_event_head._VERBS`, `FACED_DILEMMA`, one event per spell/ability that had modes chosen); the condition "if you faced a dilemma this turn" (`static_handlers` condition row -> `faced_dilemma_this_turn`, reads `GameState.dilemmas_faced_this_turn`); the count "for each dilemma you've faced this turn" (token count row, the "dilemma you've faced this turn" count-phrase entry and `count_phrase._NAMED_TERMS` -> `continuous.count_selector` `dilemmas_faced_this_turn`); and "~'s base power and toughness become N/N" (`base_pt_until_eot` possessive spelling, durationless on the literal "~" only). Parser-modeled: Elim Garak, Obsidian Order Operative, Seven of Nine, Melkotian Adjudicator, Gabriel Lorca Mirror Menace, The Caretaker, Seven of Nine Unassimilated. Hand-authored: Captain Benjamin Sisko, Jett Reno, Tell Me What You See.

"878": MEC-140 -- Assimilate (RULE 701.72). `effect_rows/assimilate.py` claims "assimilate target nonartifact creature an opponent controls" (a battlefield steal, 701.72a), "[for each opponent,] assimilate [up to 1] target creature card from an opponent's / a / that player's graveyard [that was put there from the battlefield this turn]" (701.72b; the died-this-turn clause is a `died_this_turn` creature filter on the graveyard target), "assimilate a creature card exiled with ~/it [. if you can't, exile up to 1 target creature]" (the 701.72c linked-exile read, Borg Cube's fallback), the two whole-sentence library digs (Gift of Perfection reveals, The Borg Queen exiles) as `assimilate_from_library`, "exile the Borg assimilated with this Saga, then return it ..." as `exile_return_assimilated`, and "exile target opponent's graveyard" as `exile_target_graveyard` with `track_exiled_with`. Engine: `game/assimilate.py` (the action, the layer-4 Borg artifact creature floating static pinned to the battlefield visit, `GameState.assimilated_visits`), `game/effects/assimilate.py`, the `assimilate` chosen-object action. 8 cards flip (Assimilate the Wounded, Assimilation Assessor, Borg Cube, Borg Queen Perfection Manifest, Death Is Irrelevant, Gift of Perfection, The Best of Both Worlds, The Borg Queen).

"879": MEC-143 -- Federation: "the number of creature types among non-Borg creatures you control" (RULE 205.3m, 702.73a). The `creature_type` distinct key (`count_phrase._AMONG_DISTINCT`, `spec.SELECTOR_DISTINCT`, `continuous.creature_types_of`) counts each derived creature type once; a Borg (changelings included) contributes nothing via the existing `without_subtype` filter. `segmenter._count_amount` falls back to the among-distinct amount grammar, so "where X is the number of creature types among ..." reaches damage/pump bodies (Captain Jonathan Archer, Saavik); `_LOOK_TOP_SELECT_RE` takes the same "where X is" (Hoshi Sato); "Choose a color. Add an amount of mana of that color equal to the number of <phrase>" is a counted any-colour mana ability (`segmenter._COUNTED_CHOSEN_COLOR_MANA_RE`, `mana_abilities._COUNTED_CHOSEN_COLOR_ADD_RE`, Federation label strip; Starfleet Academy, and Three Tree City's chosen-type count). Vocabulary: `CREATURE_SUBTYPES_CR_20261106` (Borg, Officer, Klingon, ...). Hand-authored: Jean-Luc, Mon Capitaine (`extra_etb_counter`), Sarek, Federation Ambassador, Infinite Diversity (`copy_exiled_card_x_times`). 8 cards flip (the 7 plus Three Tree City); 0 regressions.

"880": MEC-142 -- Battlefront: "the number of opponents you attacked this turn" (RULE 508.1a, 506.3d, 310.8d, 508.4). The engine counts distinct defending players of the turn's declared attacks (`turn_history.opponents_attacked`, `GameState.opponents_attacked_this_turn`; a planeswalker attack counts its controller, a battle attack its protector, a creature put onto the battlefield attacking never counts, a second combat against the same opponent counts once) behind the one `continuous.count_selector` name `opponents_attacked_this_turn` (replacing the older player-only `opponents_you_attacked_this_turn`). Parser: the named amount term (`count_phrase._NAMED_TERMS`, reached from "where X is" through `segmenter._count_amount`), "this spell costs {1} less to cast for each opponent you attacked this turn" and the for-each count phrase (`static_handlers`), "for each opponent you attacked this turn, create a [tapped and attacking] <token>" (`create_token` `per_attacked` group -> `count_selector`), "create a number of <tokens> equal to the number of opponents you attacked this turn", "goad up to X target creatures" (`goad_multi_target` takes the announced-X quantifier) and the X-target rebinding `segmenter._bind_x_target_count` (a ", where X is <named count>" tail turns `source_x_paid` into the named selector, read at announcement by `targeting.resolved_count`), and "untap all creatures that attacked this turn" (`tap_all_group`, `attacked_this_turn` filter). A bare "whenever you attack" head whose body reads the count fires once per declaration (`ATTACKERS_DECLARED`), not once per defender. Gains: Galvanizing Tenor, Korok Liberated Rage, Kurn Son of Mogh, Martok Hero of the Empire, Militant Angel, Own the Day, Rite of Ascension, The Beacon of Kahless, Worf Defiant Commander (+ the untap-attackers extra-combat family).
"881": BUG-67 -- "whenever you attack" triggers once per attack declaration (RULE 508.3d), not once per defending player. `player_event_head` maps the bare "attack" verb of a "you" head to `ATTACKERS_DECLARED` (`attackers_declared` min 1, any creature); "whenever you attack a player" keeps `PLAYER_ATTACKED` (RULE 508.3e, one trigger per player attacked). This replaces MEC-142's special case in `segmenter._line_triggered_ability` (bodies reading `opponents_attacked_this_turn`). `_bind_attack_count` no longer rejects a delayed "it"/"that creature" capture unless the body actually reads the attacker count, which keeps War Effort and Alora, Merry Thief MODELED. The group-filtered head ("one or more Goblins you control attack", still `PLAYER_ATTACKED`) fires once per declaration through the engine: `GameEngine._fire_player_attacked_events` stamps `first_of_declaration` on the first per-defender event of each attacker and the binder's group-scoped `_you_ok` ignores the rest (RULE 603.2c). IR change only in the trigger event of 70 cards, 0 left MODELED, 0 gained (War Effort, Alora, Adeline, Lionheart Glimmer, Rev, Mr. Orfeo, ...).
"882": PAR-266 -- goad variants (RULE 701.15b, 611.2b, 611.3a, 508.3a). (1) "~ and that creature are goaded for as long as you control ~" (`effect_rows.tokens_animate_misc` row `goad_while_controlling`, `previous_subject` only): two `grant_until` specs (`self_subject` and `previous_subject`), each a floating `goaded` static with a `for_as_long_as` duration over the existing `source_controlled_by_you` condition. The designation therefore rides `GameObject._goaded_by_static` (re-derived every recompute) and ends for good the moment the source leaves or changes controller; `continuous.recompute`'s goaded pass now takes the goader from the floating static's creator (`duration_data["player_id"]`) before falling back to the source's controller. (2) "<group> get +N/+M and are goaded" (`static_handlers._ANTHEM_RE` `goaded` tail): the anthem plus a `goaded` static over the same scope params (All Tribbles). (3) "whenever 1 or more goaded creatures attack" (`object_trigger_head._ANY_PLAYER_ATTACK_BATCH`): the any-player `ATTACKERS_DECLARED` head with the `goaded` object filter (one trigger per declaration, any controller's goaded creatures). Gains: Kang, Suspicious Captain; Koloth, Tribble Hunter.
"883": PAR-261 -- quest-counter Missions (RULE 608.2c, 122.1, 601.3, 305.1). (1) `segmenter._led_instead_override_specs`: "put a <kind> counter on ~. <A>. If ~ has N or more <kind> counters on it, <B> instead." is the lead counter spec followed by the existing `_instead_override_specs` `if_else` over the tail (the threshold is read after the counter is put; Conquest, Support, Vengeance Mission). (2) `_pronoun_continues_source`: in a body that gates on the source's own counters ("if ~ has N or more <kind> counters on it,"), a named "that creature" after the "put a counter on ~" lead still names the trigger's firing creature, and the gate is not itself a pronoun antecedent (Support Mission). (3) `casting_window._DIG_CAST_RE`: "exile cards from the top of your library until you exile a nonland card. You may play that card this turn." is `dig_until` with new `hit_destination: "play_window"` (`search_mixin._place_dig_hit` grants the same-turn temp play permission, lands included; Exploratory Mission, whose "if ~ has 5 or more quest counters on it, add {R}{R}" is an ordinary conditioned `add_mana`). Gains: Conquest, Exploratory, Support, Vengeance Mission (+4, 0 regressions, 0 IR changes on modeled cards).

"884": BUG-68 -- "A. If C, B." gates B, never the sentence before it (RULE 608.2c, 701.20, 608.2h). (1) `segmenter._GENERIC_IF_SUFFIX_RE` no longer lets its lazy `rest` cross a sentence boundary: the connector split of "A. If C, B" at the comma handed the generic suffix row "A. If C", which gated A on C and left B ungated (Zealous Display pumped only on an opponent's turn and always untapped; Scrib Nibblers always gained life; Graveyard Shovel gated its exile on "creature card" and always gained life). (2) The sentence-leading gate rows (`_peel_condition`) now parse the gated clause with the SELECTOR/REVEALED referents of the sentence before (`_GATED_REST_REFERENT_KINDS`), so "untap those creatures" and "exile it" still read their antecedent. (3) `_group_pronoun_condition`: "it's a <type> card" after a clause that revealed/exiled one library card reads that card (`of` revealed/created) instead of the ability's source. (4) The connector cascade no longer splits a gated sentence "If C, A and B" below a sentence boundary (`_splits_inside_gated_sentence`; "instead" sentences excluded), which would gate A and leave B free. IR changes over the full pool, each a correction: Zealous Display (pump ungated, untap gated), Scrib Nibblers (exile ungated, life gated on the exiled card being a land), Sharp-Eyed Rookie (investigate shares the counter's gate), Savage Offensive and Nissa's Revelation newly MODELED, Graveyard Shovel and Possibility Technician/Rapid Augmenter corrected (Shovel -> UNMODELED: its exile is an interactive pick whose card the engine hands only to the pick's own follow-up, so a later sentence cannot read it yet).
"885": ENG-58 -- a card picked during resolution is the "it" of the next sentence (RULE 608.2c, 400.7). Engine: `exile_hand_card` queues a `picked_cards_referent` follow-up that publishes the picked card (in its new zone) as `GameContext.created_objects`, directly for a forced pick or on the parked remainder frame for an answered prompt. Parser: `segmenter._revealed_card_referent` treats a single-card `exile_hand_card` like the single-card library exile (`EXILED_REFERENT`), so "If it's a <type> card" binds `of: created`. Graveyard Shovel is MODELED again (exile ungated, life gain gated on the exiled card being a creature).
"886": PAR-263 -- "If you would draw a card[ except the first one you draw in each of your draw steps], draw N cards instead" (RULE 614.1a, 121.6, 614.5, 616.1). `catalogue.replacements._DRAW_MULTIPLIER_RE` emits `draw_multiplier` (`multiplier`, `except_first_in_draw_step`), bound through `ReplacementRegistry` (`effects/replacements._draw_multiplier_replacement`): it rewrites the per-card `DRAW` event's `count` (so the replacing draws belong to the same event, a second copy applies once more: two Spocks draw four, ordered by the affected player), scoped to the effect's controller, with the draw-step exemption read from the event's `first_in_draw_step` flag (the Notion Thief hook). Gains: see the PAR-263 closing notes.
"887": PAR-264 -- counter placement and entering-counter replacements (RULE 614.1a, 614.1c, 122.6, 616.1). `static_handlers._EXTRA_ETB_COUNTER_PLURAL_RE`: "Other creatures you control enter with an additional +1/+1 counter on them" (`extra_etb_counter`, Deanna Troi). `replacements._COUNTERS_ON_RECIPIENT_RE`: "if you would put 1 or more counters on a creature you control, put twice that many of each of those kinds ..." (`double_counters` causer-scoped, ``creature_you_control``, Dr. Joseph M'Benga) and the named-kind artifact forms (new ``artifact_you_control`` recipient: Lt. Cmdr. Geordi La Forge "twice", Optimization Annex "that many plus 1"). `replacements._DESTROY_REMOVE_COUNTERS_RE` -> `destroy_remove_counters` (a DESTROY replacement, `effects/replacements._destroy_remove_counters_replacement`: remove all +1/+1 counters and heal, RULE 701.69a; Dr. McCoy, Surly Surgeon). 5 gains (the five named cards), 0 regressions.
"888": PAR-278 -- the punisher choice (RULE 608.2d, 608.2b): `segmenter._OPPONENT_MAY_HAVE_YOU_RE` / `_punisher_choice`, "Target opponent may have you <benefit>. If they don't, <penalty>." (`pay_cost_then`, free cost, ``payer="target"``, ``target_kind="opponent"``, the Combustible Gearhulk / Tell Me What You See shape; "they lose N life" reads as the deciding player) and "Defending player may have you <benefit>. If they do, <more>." (``payer="defending_player"``, Shakedown Heavy). 3 gains (Shakedown Heavy, Terrapact Intimidator, Tell Me What You See -- the latter stays hand-authored), 0 regressions, 0 IR changes. Row-order pins unchanged (a segmenter branch, no handler row).
"889": PAR-267 -- "Tap N untapped <type> you control" activation costs with a two-word type (RULE 602.2b, 601.2h, 302.6): `cost_text._TAP_OTHERS_RE` gains a main-type tail ("artifact creatures", Collation Trimatrix), encoded by `costs.parse_activation_cost` as the ``artifact_creature`` conjunction the existing `tap_others` pool already matches; and `search_control_attach._SEARCH_PUT_THEN_SHUFFLE_RE` gains an optional "with N <kind> counters on it" entry rider (Captain Jean-Luc Picard) mapped onto `search`'s ``extra_counters``. 2 gains (Captain Jean-Luc Picard, Collation Trimatrix), 0 regressions, 0 IR changes on modeled cards. No handler-row order change (regex widenings only).
"890": ENG-57 -- CR 20261106 Werewolf Pack Leader Oracle (RULE 205.1a, 205.3m, 613.1d/6/7b): `becomes.py` row `has_base_pt_is_type_self` ("~ has base power and toughness N/M, gains <keywords>, and is a <creature type> [until end of turn]", self subject only, leading or trailing fixed duration) parks `type_change` (`set_creature_types`, so "is a Werewolf" replaces the other creature types), `grant_keyword` and the layer-7b `pt_set` in one `grant_until`; and `normalize._ABILITY_WORD_RE` gains "pack tactics" (a CR 207.2c ability word, label stripped). 1 gain (Werewolf Pack Leader), 0 regressions, 0 IR changes on other cards. One new handler row (`handler_row_order.txt` pin updated).
"891": PAR-270 -- disjunctive creature-type lists (RULE 205.3m, 601.2c/601.2f, 109.1): "Klingons and Warriors you control", "Skeletons, Vampires, and Zombies you control", "Klingons and/or Warriors", "attacking Klingons [and Warriors] you control", "Other Officers, Artificers, ..., and Spacecraft creatures you control" are a UNION of types, never an intersection ("Elf Warrior creatures" stays one two-word phrase). `static_handlers`: the anthem/grant body admits commas and "and/or"; `_coordinated_scope` splits on "and/or/or/commas", hoists a leading "attacking" over the whole list, rejects empty or multi-word members (so the comma of "As long as <cond>, Goblin creatures ..." is never a list), and a new `_bare_subtype_list_scope` reads a list of bare plural *creature* types as ``object_filter {subtype_any}`` (a Forest/Vehicle/card-type word fails closed). Cost reduction: `_SPELL_COST_SUBTYPE_UNION_RE` ("<A> spells and <B> spells / <A> and <B> spells you cast cost {N} less") emits the ``spell_subtype`` list `continuous.cost_reduction_for` already ORs; a non-tribe pair ("instant and sorcery") still falls through to the main-type reading. `effect_rows/shared._GROUP` admits comma/"and/or" lists and a leading "attacking" (group pump/grant effects, Kruge). `object_phrase` reads "N or M target X" (RULE 601.2c) into ``choose_targets`` ``count``/``count_max`` (engine: `ChooseTargetsEffect` forwards ``count_max`` to `TargetSpec`). `tap_return_zones._MASS_RETURN_GRAVEYARD_RE` takes a type union and "other": ``return_from_graveyard`` ``subtype_any`` (any listed type) and ``exclude_sacrificed`` (leaves out the card `note_sacrificed` stamped as ``sacrificed_cost_instance_id``, The Promise of Kahless). 27 gains (the six ticket cards Gagh Slinger, I.K.S. Negh'Var Imperial Flagship, K't'inga-Class Battle Cruiser, Kirk Man of Action, Kruge Genesis Seeker, The Promise of Kahless, plus Ballyrush/Bosk/Brighthearth/Frogtosser/Stonybrook Banneret, Danitha Capashen, Blex, Boss Uramon, Death-Priest of Myrkul, Master Trinketeer, Nightpack Ambusher, Orcish Siegemaster, Push the Limit, Radagast, Raphael, Rin and Seri, Suki, The Destined Warrior, The Swarmweaver, Ultron, Warg Rider), 0 regressions, 0 IR changes on already-MODELED cards (full-pool IR diff). No handler-row order change (regex widenings only).
"892": PAR-280 -- "Any opponent may have you put that card into your <zone>" (RULE 101.4, 608.2c, 608.2d, 701.20): `segmenter._ANY_OPPONENT_MAY_HAVE_YOU_RE` / `_any_opponent_may_have_you`, the punisher choice put to each opponent in turn order until one accepts (`all_players_decline_or`, free cost, `opponents_only`, `prompt`, `acceptor_is_target`). Distant Memories (`search` -> exile, `then_specs` carries the choice; the exiled card is the captured `previous_targets`) and Sin Prodder (`reveal_top`, the revealed card is the referent; the accepting player is the paid branch's "that player" for the damage). Engine: `put_revealed_card` gains a graveyard destination; the "if no player does" branch now runs under the captured referents.
"893": PAR-268 -- casting from a non-hand zone with a rider (RULE 601.3, 122.1h, 614.1c, 500.1): `library_permission._GRAVEYARD_SELF_RE` gains the exile zone ("You may cast this card from exile", `self_graveyard_or_exile_cast_permission` zones ["exile"]: Khan, Vengeful Heart, Eternal Scourge, Misthollow Griffin) and the "If you do, it enters with a finality counter on it" rider (`enters_with_counter`, Storied Veteran); `_GRAVEYARD_SPELLS_RE` the "If you cast a spell this way, that <kind> enters with a finality counter on it" rider (Overflow Submatrix); `_BODY_RE` "Once during each of your turns, you may cast ... from the top of your library" (`top_library_permission`, `once_each_turn` plus `active_player_only`, Zefram Cochrane); `static_handlers._EXTRA_ETB_NAMED_COUNTER_RE` "<kind> you control enter with N additional <name> counters on them" (`extra_etb_counter` kind "charge", Spacecraft). Engine: `enters_with_counter` on both graveyard permission effects stamps `GameObject.cast_entry_counter`, applied in `_collect_entry_counters`; `continuous.extra_etb_counters_for` no longer requires a creature when an explicit `filter` names the kind.

"894": PAR-279 -- optional "If you would draw a card, you may instead choose land or nonland ..." (RULE 614.1a, 614.5, 614.11a, 616.1). `optional_draw_dig` opens a state-owned replacement choice; declining resumes the existing event without reoffering that effect, accepting uses `reveal_until_matching` into hand without drawing or exiling. The shared reveal primitive gains chosen bottom ordering via the existing look/order continuation. Modified multi-draw events retain applied replacement identities per card, and pause/resume through ordering, Miracle, clone and rewind. Gains: Abundance and Pavel Chekov, First Posting (+2, zero coverage regressions); The Salubrious Philosopher's unique categories move to the singleton queue with user approval.

"897": PAR-265 -- shared token-copy exceptions and entry pools (RULE 707.9, 614.12, 608.2h). Token-copy tails admit keyword exceptions, compound comma/and and plural subjects; keywords are copiable before entry. "Copy of this card", bounded graveyard exile before a copy, bare plural haste, exact X-target copy groups and targeted-controller for-each groups compose existing effects; quantified kicker replacements retain their own object binding. Enter-as-copy admits graveyard creature/land pools, exact died-this-turn visits, name/legendary/subtype exceptions and copied entry-counter kinds. The generated subtype vocabulary is refreshed. Fractured Identity freezes the departing copiable face and controller before exile; token callbacks and spell/token entry choices retain sinks and continuations across replacement ordering and clone/undo. Gains: 17, including all nine ticket cards; zero coverage regressions. Tests: test_par265_copy_exceptions.py (38).

"899": PAR-269 -- self-copying equipment and attachment-qualified counts. The existing cast-self trigger emits copy_spell using the casting event's spell identity. Object qualifiers compose has_attachment filters; while-qualified triggers gate the firing event rather than resolution, and attached trigger gates remain recipient-relative. Shared X spans draw-then-put instructions; put-from-hand accepts up-to fixed/X counts and retains zero/bound values through effect inspection. Combadge and Starfleet Communicator are executable through normal casting, equip, attacks, choices and clone continuations.

"902": PAR-271 -- shared top-card reveals followed by draws and measured consequences (RULE 701.20, 121.2c, 608.2c). reveal_top gains an each-player scope and a resolution-local revealed pool. Typed this-way counts and a maximum characteristic amount bind before APNAP draws, preserving the revealed result across draw replacements, bottom ordering, clone and rewind. Leading quantified effects reuse scalable amounts while retaining object iteration when scaling does not apply; the existing damage-selector row admits an untargeted random opponent. Alexander, Ship's Fool and Ambassador K'Ehleyr execute through normal activation/combat.

"903": PAR-272 -- private hand selection with exile and compensation. The shared hand-disruption row admits optional exile with owner play permission/tax and choose-then-exile/draw counts. Serialized successful-selection continuations compose existing exile/draw effects; previous-card exile supports a hand operand. Owner play grants use the existing exact-zone-visit condition and can tax every caster rather than only opponents of the exiler. Salt Vampire and Zero, Incorporeal Sensate execute through real ETBs, private selection, draw replacements, taxed casting, land back faces, clone and rewind.

"906": PAR-273 -- temporary-control riders and delayed captured control. Shared control-tail grammar admits per-player announcements, keyword lists with quoted grants, and plural subtype additions. Saga damage uses the shared self-subject prefix. Delayed-step composition admits the next combat (optionally this turn) and captures a previous permanent without another target; control effects validate the captured zone visit and combat-only delayed abilities expire after that turn. Bare own-hand exile composes the existing optional/if-you-do nodes, requiring enough cards and retaining interactive selection across clone/rewind. Grilka, Widowed Warrior; Worf, Intelligence Contractor; all three chapters of The Wrath of Khan execute through normal engine actions. Gains: ten, zero coverage regressions.

"907": PAR-274 -- reveal until land cards onto the battlefield. The reveal-until row admits counted hits ("two land cards"), plural/pronoun placement, tapped entry and a random-order bottom with the state-owned RNG; placed-card riders (delayed sacrifice of those lands, controller-only) compose through the entry batch. Janice Rand adds a counter before the reveal. U.S.S. Voyager, Lone Wanderer; Will Riker, First in the Field; Janice Rand, Essential Aide execute through real ETB/combat triggers.

"908": PAR-275 -- mill then take a card from among them. After a mill, "from among them" names the milled cards (existing milled-pool pick: filter, up to N, optional); "if this spell is the first spell you've cast this game" gates a rider on the resolving spell's own game-long cast ordinal (GameState.spells_cast_this_game, GameObject.cast_game_ordinal; free casts count), so spells cast in response do not change it. First Contact, Transwarp Hub, Temporal Anomaly execute through real casts/activations.

"909": PAR-276 -- hand-to-battlefield riders. Delayed-step grammar accepts the suffix word order ("<effect> at the beginning of the next end step") and "its owner's" as an owner reference (not a referent); a captured permanent put on the bottom of its owner's library at a later step with the reflexive draw (`put_specific_on_library_bottom`, `then_draw`) folds into the placement's placed_effects. Erica Ortegas, Plucky Pilot and U.S.S. Farragut, Bold Explorer execute through real triggers.

"911": Saved-deck models -- searches compose basic/subtype alternatives and different-name picks; signed self/attached X anthems share the counted static grammar; counter placement uses the shared attached-host grammar. Amount operands can index a previous selection. Runtime search choices retain distinct names and apply successful-find riders after a partial search.

"912": Reserved counter kinds gain `intel` -- the engine reads Flamewar's intel counters by name (hand-authored exile/recover effects), so the generic named-counter grammar no longer claims "intel counter" text. Also re-locks parser sources edited since 911.

"913": Support policy gains the permanent `ante` exclusion (RULE 407, owner decision): the nine cards whose text names ante are NEVER_SUPPORTED instead of UNMODELED. No handler or spec change for any other card.

"914": Filter-slot peeler (PAR-281): after every handler row declined, one `with <quality>` in a library-search noun phrase is cut out, the shorter clause is read by the ordinary table and the quality is carried into the search `criteria` (exact mana value, either-stat power/toughness bound, one or two catalogued keywords); any quality without a `card_query` key, a collision, a second qualifier or a non-search spec still refuses.

"915": Filter-slot peeler gains two slots with engine readers (PAR-281 milestone 2): "with <N> <kind> counter(s) on it" after a return to the battlefield becomes the return effect's `extra_counters` (RULE 614.1c entry counters; one counter kind only), and "from <type> source" on a targeted `counter_ability`/`copy_target_ability` becomes `source_filter` -> `TargetSpec.stack_source_filter` (RULE 113.7a, read at announcement and at resolution). Graveyard type words gain `nonland`, `historic` and `legendary creature` (`graveyard_nonland_card`/`graveyard_historic_card`/`graveyard_legendary_creature`). 17 gains, 0 lost, 0 changed specs.

"916": Filter-slot peeler, milestone 3 (PAR-281). New slots with engine readers: an edict's "of their choice with <keyword | mana value N or less>" (also "a creature with flying of their choice") becomes `SacrificeEffect.object_filter` (`combat.matches_object_filter`, RULE 701.17a; `RulesEngine.sacrifice` filters its candidates); "counter target [creature] spell with power or toughness N or less" becomes `max_power_or_toughness` in the target's spell filter (RULE 208/209); "exile ... and put N <kind> counters on it" becomes `exile_counters` (RULE 122.2). The graveyard exile rows gain "that player's graveyard" (`that_player_graveyard_*`, gated on a trigger head that names the player, PAR-130) and a card-type word on the plural "exile up to N target cards from graveyards"; "enchantment" joins the sacrifice-edict type words. 0 lost, 0 changed specs.

"917": Filter-slot peeler, milestone 4 (PAR-281). The entry-counter slot reads "an additional <kind> counter" (RULE 122.6/614.1c: a return's counters are always additive) and two kinds ("a hexproof counter and an indestructible counter on it" -> `extra_counters` `{kind: count}` mapping); the three readers of `extra_counters` now share `effects.core.entry_counter_amounts`, so a multi-kind mapping is never read as one default counter. New slot "choose target creature with mana value N or less/greater" -> the announcement's `creature_filter` (`combat.matches_object_filter`; graveyard card kinds and variable bounds refuse). Gains: Perennation, Pyrrhic Revival. 0 lost, 0 changed specs (masked full-pool diff).

"918": Static grammar on the shared phrase modules (PAR-282, milestone 1). `static_rows.object_scope.object_filter` (blocker/"unless you control" operands, extra-entry-counter and group-qualifier filters) no longer keeps private power/toughness, counter, attachment, entered-this-turn, keyword and subtype-list regexes: it reads `characteristic_phrase.parse_object_phrase` (a bare adjective, a controller tail or an unknown word still refuses) and keeps only the combat-specific dynamic filters (`power_vs_reference`, `power_lt_count_selector`), the flag-word prefix and the per-part `and/or` split. `KEYWORD_WORDS` gains flanking, horsemanship, indestructible, hexproof. Filters now carry the shared grammar's noun key (`card_type: creature`, `card_type_all` for "artifact creatures", lowercase subtypes; `combat.matches_object_filter` is case-insensitive), two-word keywords keep the `first_strike` slug. The combat-condition number-word fold uses `count_phrase.NUMBER_WORD_PATTERN` (one..ten) instead of a private 1-7 table. Gains: Duskwatch Hunter, Hero of the Dunes, Knight of Valor, Oko the Ringleader, Orcish Veteran, Rubblebelt Runner, Sacred Knight, Telim'Tor, War Falcon. 0 lost; 249 already-MODELED/unclaimed cards change spec shape only (added noun key / lowercase subtype).

"919": Combat "can't attack/block unless ..." conditions on the shared condition vocabulary (PAR-282, milestone 2): `_CONDITION_RES` keeps only the defending/attacking-player rows; every other condition reads `static_condition` (`control_count`, hand size, turn history, source counters) and the engine answers it through `static_conditions.condition_holds`. "has an even/odd number of counters" no longer reads as a counter kind. +11 cards, 0 lost, 23 shape-only changes.

"920": Static group scopes as structured selectors (ENG-60, milestone 1). `object_scope.parse_scope_params` (every "<scope> you control get/have ...", group protection, qualified combat restrictions, colour statements and conditional anthems) no longer emits flat `subtype`/`color`/`tokens`/`card_type`/`exclude_self`/`object_filter` params or the named `creatures_you_control`/`other_creatures_you_control`/`all_creatures`/`attacking_creatures_you_control[_of_type_x]` selector strings: `affects` is one `{"zone": "battlefield", "of": "you"|"any", "filter": <matches_object_filter dict>}` selector (creature scopes carry `card_type: creature`, "artifact creatures" `card_type_all`, "other" `not_reference`, tokens `token`, "attacking" `attacking`, chosen type/colour/name `subtype_from_source`/`color_from_source`/`name_from_source`, coordinated lists/adjectives/qualifiers merge into the same dict, a repeated key nests under `all_of`) that `continuous.group_selector_objects` reads through `combat.matches_object_filter`; RULE 613 layer behaviour is unchanged. `permanent_scope_params`/`vehicle_scope_params` (bare artifact/land/enchantment/permanent/Vehicle scopes, "basic lands") emit the same structured selector (`card_type` filter, Vehicle = artifact + subtype). Hand-authored string selectors and the multi-type list scope keep the named vocabulary. 0 lost, 0 gained; 818 already-MODELED cards change spec shape only.

"921": Remaining static group emitters on structured selectors (ENG-60, milestone 2). `enters_tapped_static` (opponents/any, `nonbasic`), `no_untap` groups, `type_change` for nonbasic/all lands and "lands you control are <type>", `activate_as_though_haste`, fixed-base `pt_set` groups (the opponents form now actually selects opponents creatures), toughness-damage restriction, `creatures_opponents_control` anthems/goad, `soulbond_pair` (filter `paired_with_reference`), `commander_creatures_you_own` (filter `is_commander` + `owned_by_you`), multi-type permanent list (`card_type_any`), counter-lord grants, chosen-type group type grants (`chosen_type_group_affects`), "becomes that type" group subjects, and `activation_prohibition`/activation `cost_reduction` type scopes emit `{"zone","of","filter"}` instead of named strings plus flat `card_type`/`nonbasic`/`subtype`/`tokens` params.

"922": Named-source statics on structured selectors (ENG-61, milestone 2). The chosen-name activation prohibition and activation-cost tax (`named_card_statics`: Pithing Needle/Phyrexian Revoker and Skyseer's Chariot-shaped text) emit `affects: {zone: battlefield, of: any, filter: {name_from_source: true}}` instead of `all_permanents` + flat `card_name_from_source`; Alpine Moon's three land statics emit `{of: opponents, filter: {card_type: land, name_from_source: true}}` instead of `opponents_permanents` + flat `card_type`/`card_name_from_source`. Readers: `continuous.activation_prohibited`/`activation_cost_changes` judge a named source through `selector_admits_object` (any zone).

"923": Remaining named group emitters on structured selectors (ENG-61, milestone 3). `add_counters` (`each_*`), mass `damage` (`each_*`/`*_and_player`/`*_and_planeswalker`: the group plus `group_and_players` for the players it also hits, `selector_filter` folded into the group filter), `goad` (`suspected_creatures` = filter `is_suspected`), mass `destroy`/`exile`/`return` (`all_*`/`opponents_*`), `emblem_statics`, effect-body `lock_group` grants, the `cant_block_this_turn`/`tap`/`untap`/`switch_power_toughness`/`unblockable` group scopes, the battle-cry pump and the cant-block `opponents_permanents` group emit `{"zone": "battlefield", "of": ..., "filter": ...}` (shared builders in `catalogue/named_groups.py`) instead of named strings, `selector_filter`, flat `subtype`/`color`/`tokens`/`card_type`/`object_filter` group params. The engine's named branches and flat tail in `continuous.group_selector_objects` and the one-shot mass/damage/counters/goad/tap readers are deleted; an unknown name or a stale flat group param selects nothing. Hand-authored stragglers (Thelon of Havenwood, Volcanic Fallout/Torrent, Pyrohemia, Drana and Linvala, Ao the Dawn Sky, Sam, Loyal Attendant and ~40 grants with a flat `object_filter`/`subtype`/`card_type`) folded into the selector filter. Kept as named strings (not group selectors): the `count_selector` vocabulary, the dealer-relative `damage_equal_to_power` selectors, `equipment_attached_to_previous`, the `damage_prevention`/replacement `to` scopes, player and event-relative damage recipients. 0 lost, 0 gained, 0 coverage changes; 145 already-MODELED cards change shape only.
"924": Condition vocabulary, milestone 1 (PAR-283). The shared `static_condition` table reads "if X is N or more / N / N or less" (`x_paid`; a "where X is ..." definition keeps its own whole-body reading, `where_x_threshold_body`), a referent type phrase over any card type, supertype, token status or creature/planeswalker subtype in conjunction or disjunction ("it's an artifact creature", "that creature was a Villain", "a creature or planeswalker card", "a permanent card" = neither instant nor sorcery) for "it" and "that creature/permanent/card/spell/land/artifact", "that spell was kicked" (aimed at the cast trigger's spell), "that spell's mana value was N or less", "~ wasn't kicked", "~ is in your graveyard" (`source_in_graveyard`), "~ didn't attack this turn", "no creatures are on the battlefield", "your team controls/gained/lost ..." (= you outside a team game) and "you have more cards in hand than each opponent" (new engine kind `you_have_most_cards_in_hand`, RULE 402). The contraction form "it's a creature card" stays with the library-card referent route. 64 cards gained, 0 lost; 25 already-MODELED cards change repr only (dict key order) except Boneyard Scourge/Furious Forebear, whose "while this card is in your graveyard" now also carries the `source_in_graveyard` gate.
"925": Condition vocabulary, milestone 2 (PAR-283). A per-player phase trigger's "if that player has N or more cards in hand / N or less life / controls more lands than each other player / didn't cast a [creature] spell this turn" (Ebony Owl Netsuke, Misers' Cage, Razor Pendulum, Rivalry, Impatience, Predatory Advantage) is the shared predicate about "you" wrapped in the new engine kind `as_active_player` (RULE 502.1 / 603.4), which evaluates it for the player whose step it is with no source (so "you" in a turn-history predicate is that player, not the permanent's controller). `where_x_threshold_body` now also declines a "where X is ..." threshold the whole-body row cannot read instead of letting the sentence split gate it on the announced X.
"926": Condition vocabulary, milestone 3 (PAR-283). "if the sacrificed <permanent> was a <type/subtype/legendary/token>" and "if the discarded card was a <word> card" (and "if a Saproling was sacrificed this way" after a sacrifice cost) read the new `sacrificed_cost_is` / `discarded_cost_is` conditions: the cost object's characteristic words are stamped before it leaves (RULE 608.2h).
"927": Condition vocabulary, milestone 4 (PAR-283). "If you controlled that permanent / that <noun> / it" reads the new `previous_target_was_yours` condition: the controller each chosen object had just before the clause applied is recorded (`GameContext.target_controllers_before`, RULE 608.2h last-known information), so a bounced or destroyed permanent still answers (Boomerang Basics, Gleeful Demolition, Hotshot Investigators).
"928": Condition vocabulary, milestone 5 (PAR-283), the Trap cycle. An `alt_cost` `condition` may now be a shared-vocabulary dict (`{"kind": ...}`), checked at cast time by `condition_query.free_cast_condition_holds` through `static_conditions.condition_holds` and failing closed on an unknown kind; the closed single-key forms still work. New row "If <condition>, you may pay <cost> rather than pay this spell's mana cost" (and the trailing-if spelling, and "If it's your turn, you may sacrifice a <type> ..."). New engine kinds read the turn event log: `opponent_searched_library_this_turn`, `opponent_permanents_entered_this_turn` (min, card_type, color), `opponent_cast_matching_spell_this_turn` (colors, spell_types), `creatures_attacking_matching` (min/max, colors, keyword), `damaged_by_creatures_this_turn`; `gained_life_this_turn` takes scope opponents. Number words eleven..twenty and thirty join the shared table (RULE 107.1).
"929": Condition vocabulary, milestone 6-7 (PAR-283), small items. "there is no monarch", "an opponent is the monarch", "you are / aren't the monarch" (RULE 726; new `opponent_is_the_monarch` kind), "you have N or more / fewer cards in your library" and "there are no cards in your library" (new `cards_in_library` kind, min/max), and "you have exactly N life" (the two life bounds together) join the shared condition table.
"930": Per-cost Kicker (ENG-62, RULE 702.33b/d/f). "Kicker {A} and/or {B}" now records both printed costs (`keyword.costs`, `cost` stays the first); "if it was kicked with its {A} kicker" is the `kicked` condition with a `cost` param (any effect body, trigger gate or sentence-level rider); the kicked entry-counters clause takes the same cost gate plus a closed quoted-ability grant ("...and with \"Pay 3 life: Regenerate this creature.\"" / "...deals damage, you gain that much life"), and a card with one such clause per cost (the Volver cycle) applies each (`also`). Engine: `GameObject.kicker_costs_paid`, announcement as a list of cost indices.
"931": Defending-player conditions, milestone 1 (PAR-313, RULE 506.2 / 508.5). "if defending player has / controls / is ..." on an attack trigger reads the shared condition vocabulary for the attacked player: `static_condition` re-reads the predicate about "you" and wraps it in the new `as_defending_player` kind (the defender is `attack_scope.defending_player_id` of the attacking source, or of the permanent it is attached to; no known defender fails closed for both polarities). "Defending player has more cards in hand / controls more lands than you" is `defending_player_has_more`; "you are poisoned / have N or more poison counters" is the new `poison_at_least`. A mass group scoped to "that player" under an ATTACKS head now resolves to the defending player.
"932": Defending-player conditions, milestone 2 (PAR-313b). "~ can't be blocked [by <filter>] as long as defending player controls / has ..." needs no new reader: the static `grant_keyword cant_be_blocked` / `combat_restriction cant_be_blocked_by` carries `active_if: as_defending_player`, evaluated per attacker (its own `combat_defender`) at each recompute, so two attackers of one player attack different defenders independently. An activated ability's "activate only if defending player controls ..." (source not attacking) is `as_defending_player` with `combat_wide`: any player attacked this combat. "Can't attack/block if defending player ..." keeps the combat vocabulary (`rows_combat` tries `parse_combat_condition` first). New small rows: "you control the most creatures or are tied for the most" (`not opponent_has_more`), "you have a rad counter" (`rad_counters_at_least`).
"933": Defending-player effect bodies, milestone 1 (PAR-315, RULE 506.2 / 508.1b). A combat trigger's body that names "defending player" (head: attacks, attacks alone, attacks and isn't blocked, becomes blocked) is re-read, only when the printed line is otherwise unclaimed, with the player word as "that player": the combat event (`ATTACKS`, `ATTACKS_ALONE`, `ATTACKER_UNBLOCKED`, `BECOMES_BLOCKED`) already stamps `defending_player_id`, which `trigger_player_antecedent` hands the existing "that player" rows (new line row `defending_player_trigger`; the spec keeps the printed text). `DEFENDING_PLAYER_COMBAT_EVENTS` is the one shared event list the lose-life, discard and player-scope rows gate on. Under a group / equipped head the dispatch's controller operand is swapped for `attacked_player` (the attacker's controller is "you"). Engine: `ATTACKS_ALONE` carries `defending_player_id`; `LoseLifeEffect` with an explicit unresolved player operand does nothing instead of hitting the controller; the trigger-subject referent skips its incarnation check for a player referent.
"934": Defending-player effect bodies, milestone 2 (PAR-315, RULE 508.1b). The `defending_player_trigger` re-read now also covers "target <X> defending player controls" and "defending player's graveyard" bodies: they read as the shared `<X>_that_player_controls` / `that_player_graveyard_*` target kinds, and `gate._that_player_head_ok` admits a printed "defending player" under the attacks / attacks alone / unblocked / becomes-blocked heads as that antecedent (the event's `defending_player_id`, the only player named before it). Engine: `SkipNextStepEffect` ``event_player`` reads the defender under those events too (the event's own player is the attacker's controller). IR change: none beyond the new claims.
"935": Defending-player effect bodies, milestone 3 (PAR-315, RULE 506.2 / 508.1b). (a) A combat-trigger body that only the "each opponent <verb>" vocabulary knows ("defending player may draw a card", "loses 1 life for each card in their graveyard", "deals damage to defending player equal to the number of artifacts they control") is re-read as that and every opponent loop is narrowed to the new `defending_player` player scope (`for_each` over the one attacked player; none when the event names nobody), refusing any other each-opponent reading; a retry whose count is taken "as the event's player" (the attacker's controller) is rejected. (b) `TRIGGER_RE` keeps a subtype list that ends in "<subtype> you control" in the head ("an insect, leech, slug, or worm you control attacks"). (c) "target creature defending player controls blocks it this combat if able" reuses `must_block_target` (optional for "up to 1 target"). (d) "defending player has N or more cards in their graveyard" = the shared graveyard-count predicate read as the defender ("their" is "your"; only "more/fewer ... than" is a comparison), and `cant_attack_unless` reads `as_defending_player` for the candidate defender at declaration (the attacker has no `combat_defender` yet).
"936": Defending-player effect bodies, milestone 4 (PAR-315, RULE 506.2 / 508.1b / 601.3a). "defending player can't cast spells" is now a player-level cast prohibition: the static "as long as ~ is attacking, defending player can't cast spells" (Wardscale Dragon) is a `cast_prohibition` with the new `defending_player_of_source` param (read live off the source's own attack by `continuous.cast_prohibited`), and the combat-trigger body "defending player can't cast spells this turn" (Xantid Swarm) is `restrict_target_player_this_turn` with the new `selector: defending_player` (the combat event's defender, else the player the source attacks; nobody when neither is known).
"937": Kicker-count amounts (PAR-314, RULE 702.33d / 702.33e Multikicker, RULE 707.10). "for each time it/~ was kicked" and "the number of times it/~ was kicked" are one amount measure, the named count selector `source_kicker_count` (`continuous.count_selector`: the `GameObject.kicker_count` recorded at cast on the object the ability belongs to, clamped at 0, 0 without a source; the ETB permanent, the spell on the stack, a copy keeps it, RULE 400.7 resets it). It enters the shared amount tables (`_FOR_EACH_AMOUNTS` for the "for each" bind, `count_phrase._NAMED_TERMS` for "equal to [twice] ..." / "where X is ...") so every amount slot (gain life, discard, tokens, draw, damage) reads it, and `where_x._X_TARGET_COUNT_SELECTORS` admits it as an announce-time "up to X target" count (Marshal's Anthem). IR change: none beyond the new claims. Open: Urborg Lhurgoyf (an "as ~ enters" action has no form), Joraga Warcaller (anthem scaled by +1/+1 counters), Stronghold Arena (reveal-top line), Zethi (kick-counter rider).
"938": Defending-player pay-or-sacrifice compounds (PAR-316, RULE 118.3, 506.2, 508.1b, 510.1e, 701.8f, 701.19c). (1) A payoff "<effect> and ~/it assigns no combat damage this turn" reads as the effect followed by the existing `assign_no_combat_damage` (`effect_body`, one sentence only), and the "you may <cost>. If you do, ..." rider is parsed by `pay_cost_then` when its antecedent is a paid cost, so the rider rides the payment (Goblin Vandal: {R} -> destroy the defender's artifact); a payoff of several effects before the rider is accepted on the optional-wrapper path too (Rysorian Badger: exile up to two creature cards from the defender's graveyard, gain 1 life per card exiled this way). (2) The "can't be regenerated" rider qualifies the payoff sentence after a certain antecedent ("sacrifice it. If you do, destroy target creature defending player controls. It can't be regenerated.", Necrite). (3) "you may have it assign no combat damage this turn. If you do, <effect>" is one optional unit (Cloak of Confusion; the attached-host head "whenever enchanted/equipped creature attacks and isn't blocked" now reads, which also claims Kaya's Ghostform's "enchanted permanent dies or is put into exile" heads); an event-read "defending player" in it becomes the attacker's own `defending_player` operand because the combat event is gone after the choice. (4) "<that/target/each/defending player> discards (all the cards in) their hand, then draws that many cards" (Robber Fly, Shocker, Barbed Shocker, Collective Defiance, Incendiary Command): `discard` with `whole_hand` plus the new `then_draw_hand_size` (each player draws as many cards as they discarded). (5) "Defending player may pay {U}. If that player does, <effect>" (Mtenda Lion): `pay_cost_then` with `payer: defending_player` and a real mana cost. Engine: `DiscardEffect.then_draw_hand_size`. Open: Stromgald Spy (a duration hand-reveal has no form), Pygmy Hippo (mana-ability drain with a delayed mana add), Dark Deal ("that many cards minus 1").

"939": Defending player chooses (PAR-317, RULE 506.2 / 508.1b / 509.1c / 701.17a). "Defending player chooses an untapped creature they control. That creature blocks ~ this turn if able." (Crashing Boars), "defending player exiles 2 permanents they control" (Bane of Bala Ged), "defending player sacrifices a creature of their choice. If they do, <rider>" (Gisa's Favorite Shovel, with "create a Walker token" spelled as the 2/2 black Zombie token) and "it gains 'can't be blocked' until end of turn unless defending player sacrifices a creature of their choice" (Ogre Marauder) are `choose_objects` rows (new module `effect_rows/defending_player_chooses.py`) with `player_selector: defending_player`: the choice is opened for the attacked player, from their own permanents, and the rider / evasion resolves as the ability's controller (a private `event_player_events` marker confines them to attack / unblocked / blocked heads). The edict "with the greatest power" row also reads "least power / mana value" as `sacrifice` `least` (Witch-king, Bringer of Ruin: a tie is the defender's pick). Engine: `ChooseObjectsEffect.player_selector="defending_player"`, `SacrificeEffect.least`. Open: The Seventh Doctor (mana-value guess), Celestine Cave Witch (curse), Witch-king of Angmar (damaged-you filter + the Ring), Drana, the Last Bloodchief (the defender picks from the controller's graveyard), Labyrinth Raptor (a blocker of its choice).

"940": Counts and shares against the defending player's board (PAR-318, RULE 509.1b / 506.2 / 205.3m / 604.3 / 613.4a). (1) New combat restriction `cant_be_blocked_unless` (+ `condition`): "~ can't be blocked unless <C>" and "can't be blocked as long as / if / while <C>" (the same restriction around `{"kind": "not", "condition": C}`), read by `GameEngine.can_block` for the blocking player, which is the attacker's own defending player, so a group static (Tanglewalker) answers per affected attacker; `parse_combat_condition` now falls back to the shared condition vocabulary when the combat-only row has no reading ("defending player controls 3 or more creatures"). (2) Selector key `share: "creature_type"` ("creatures that share a creature type", Graxiplon): the largest group of the selected objects with one creature type in common, changelings joining every group (`continuous._count_structured`; clamped in `spec.py`). (3) A run of whole "as long as <C>, <static>." sentences on one line (Gaea's Liege's two CDA sentences, one reading `of: defending`), and "its power and toughness are each equal to ..." in the CDA row. (4) `normalize`: a gendered self-subject right after a self attack/block trigger head ("Whenever ~ attacks, he gets +1/+0 ...", Killmonger) folds to "it".

"941": Modal wrapper heads (PAR-310, RULE 700.2 / 702.55 / 702.172a / 603.4 / 603.12). (1) Spree mode lines price themselves with several symbols ("+ {2}{B} —", "+ {B}{B} —": `SPREE_MODE_LINE_RE` took one symbol). (2) Conditional "choose one. If you control an artifact and an enchantment as you cast this spell, you may choose both instead": override condition `controls_card_types_as_cast` (`types`), read at cast time by `GameEngine._modal_override_active`; spells only. (3) A modal trigger with an intervening "if <condition>," before the header ("at the beginning of your end step, if a creature died this turn, choose one —"): the condition stays on the trigger wrapper the probe segments. (4) "whenever a player casts a spell, if it isn't that player's turn" joins the "isn't their turn" row. (5) Reflexive modal after a sacrifice / discard cost ("you may sacrifice another creature. When you do, choose two —", `pay_cost_then.then_trigger_modes`) and after "you may sacrifice it" under a group trigger (`sacrifice_self` + `reflexive_trigger.then_trigger_modes`, new param read by `ReflexiveTriggerEffect`). (6) Haunt's "When ~ enters or the creature it haunts dies, choose one —": an enters modal trigger plus a `DIES` modal trigger carrying the empty `haunt_linked_death` marker (`TriggeredAbility.haunt_linked`: never queued by the ordinary scan, only by `_collect_haunt_triggers`). Open: Gerrard and Hanna (lead "you gain 1 life for each card in target opponent's hand" + "Then, choose one"), Immard (put-or-remove a counter, "When you remove a counter this way"), Hylda (a trigger on "you tap an untapped creature an opponent controls": needs the tapping player on `TAPPED`).

"942": "Whenever you tap an untapped creature an opponent controls" (ENG-63, RULE 701.26a). `TAPPED` events carry an additive `tapper_id`: the controller of the resolving effect that tapped it (`TapEffect`, fight's tap-both, via `GameContext.set_tapped(by_effect=True)`) or the player paying a tap cost (tap-self / tap-others / crew / saddle / station / convoke / escalate / teamwork / grant-source / attached-host costs); every other tap (combat, rules, tokens entering tapped, choose-tap-or-untap, search/ward/sacrifice paths) stays `None`. `player_event_head` row `tap an untapped <creature|artifact|land> an opponent controls` -> `TAPPED` with group condition (`controller: not_you`) plus the binder key `tapper_is_you` (fails closed on a `None` tapper). Gained: Hylda of the Icy Crown, Icewrought Sentry, Solitary Sanctuary.

"943": Normalization artifacts (PAR-311, RULE 201.4 / 608.2c). (1) A card name ending in punctuation ("Kill! Maim! Burn!", "M.O.D.O.K.", "Fear, Fire, Foes!", "Blood for the Blood God!", "Khaaaaaaaaaaaannn!") had no `\b` after its last character so its self-references never folded to `~`; the boundary is now built from the name's own edge characters (`_name_form_re`). (2) A name that is also a rules verb folds only where it denotes the card: "<name> target ..." ("Regenerate target creature", "Exile target ...", "Destroy target land") and a name alone on its line (the bare "Storm" keyword of Storm of Memories) stay as written. (3) A plural-name "~ enter the battlefield" folds to "enters" (The Belligerent and Useless Island). (4) The PAR-318 gendered-subject fold (only after a self attack/block head before gets/gains) is generalised to a character card's self-pronouns on any line that already names the card: he/she -> it, him/her -> it, his/her -> its, himself/herself -> itself, he's/she's -> it's; "her" is the object only before a clause end or a non-noun word, else possessive. A line with the pre-2011 player spelling ("he or she", "his or her", ...) is left untouched. 38 cards newly MODELED, 0 lost; 37 already-modeled cards keep their effects (only the stored raw text now reads "it").

"944": Non-combat edicts of their choice (PAR-319, RULE 701.17a / 101.4 / 105.2b). The sacrificed-permanent phrase of "`<that player / each opponent / each player / target player>` sacrifices `<pool>` of their choice" is read through the shared object-phrase grammar (`effect_rows/shared.edict_pool`) instead of a bare type word: "a non-zombie creature", "a nonbasic land", "a nonland, nontoken permanent", "a creature or planeswalker", "an artifact, creature, or land", "a green or white creature", "an attacking [or blocking] creature", "an untapped land" become `what` + `object_filter`; `monocolored` joins the adjective vocabulary (`color_count: 1`); "nontoken" now binds every type word (Rootcast Apprenticeship's "nontoken artifact" used to lose it). Upkeep / combat-damage "that player" reuses the existing active-player / trigger-player referents. Engine: each_player/each_opponent count-1 sacrifices choose in APNAP order and leave together (`ChoosePlayerObjectsEffect(action="sacrifice", sacrifice_what=...)`, RULE 101.4/608.2e); other each_* shapes switched to APNAP order.

"945": Edict counts, optional payments and unable riders (PAR-320). Shared edict pools accept announced X and per-player half/third counts with printed rounding; mass choices occur in APNAP order and sacrifices happen together. Coordinated life/discard/sacrifice sequences retain instruction order and per-player measurements. Filtered optional sacrifices reuse counted resolution-time costs; unable riders run after all possible sacrifices and preserve player/controller referents. Added random-X discard and half-land additional costs, Invoke Despair's repeated instruction, and catalogue entries for the remaining number-choice, suspended-upkeep, death-return, replacement and upkeep cases.

"946": Amount vocabulary, milestone 1 (PAR-284, RULE 608.2h / 115.1). (1) Turn-history counts: "for each / the number of `<object>` that died [under your control] this turn" (also entered / attacked / blocked / left), "`<object>` put into your graveyard from the battlefield this turn" and "`<object>` you've discarded / cast / sacrificed this turn" ("other ..." = another) are the existing `event_count` amount over the turn's event log, built from the same trigger-shaped predicate the "if a creature died this turn" conditions read (`history_phrase.parse_history_count`, reached from `count_amount`, so the suffix "for each" and "where X is" slots share it). (2) "for each `<objects>` target player/opponent controls" and "for each card in target opponent's hand/graveyard" name their own target: `choose_targets` for that player plus a `bind` whose count is taken `of: target` (a body with a target of its own stays unclaimed). (3) The suffix "for each" group class admits an apostrophe. 45 cards gained (Canopy Stalker, Khabal Ghoul, the Zubera cycle, Body Count, Asmira, Gerrard Capashen, Descendant of Masumaro, Renewing Dawn, Starlight, Borrowing 100,000 Arrows, ...), 0 lost.
"947": Amount vocabulary, milestone 2 (PAR-284, RULE 608.2h / 601.2i): referent characteristics in "where X is ..." / "equal to ...". (1) The definite spellings read like the pronoun forms: "the exiled / discarded / milled / revealed / returned card's `<power|toughness|mana value>`", "the spell's mana value", and the characteristic-first order ("the mana value of that spell", "the power of that creature"); "that enchantment's / planeswalker's / battle's" join the pronoun nouns, and "enchantment" is now a permanent a following clause's "it / that enchantment" can name ("Destroy target enchantment. Create X tokens, where X is that enchantment's mana value"). (2) A pronoun naming the one permanent target of its own clause ("Put X +1/+1 counters on target creature, where X is that creature's power", "target creature gets +0/+X ..., where X is its mana value"): `bind` measuring `of: target` before the body applies; only for a body whose subject is that target, one announced permanent target, never a player target. (3) "that spell's mana value" under a "whenever you cast ..." head is the `trigger_event` amount over the firing SPELL_CAST event's ``mana_value`` (X resolved), and `gate._spell_mv_antecedent_ok` rejects that read under any other ability kind or event. (4) A "-X" pump magnitude binds as "-$n" (it stayed a literal -x before, so every "gets -X/-X ..., where X is ..." sentence read 0). 14 cards gained (Aura Mutation, Morbid Bloom, Scour the Desert, Endrek Sahr, Ovika, Saruman the White Hand, Soul's Might, Living Armor, Great Defender, Serene Offering, Ghastly Death Tyrant, Drag to the Bottom, Essence Pulse, Olivia's Wrath), 0 lost, 0 changed.

"948": PAR-284 milestone 3. Amounts that measure a card an earlier clause revealed or milled. (1) A lone "reveal the top card of your library" lead followed by exactly one measuring sentence ("..., where X is that card's mana value" / "equal to its mana value") now reaches the clause sequencer (`inspection.reads_revealed_amount`; the whole-block inspection grammar used to veto it), so "scry 1, then reveal the top card ... gets -X/-X, where X is that card's mana value" is lead + `bind` over `characteristic ... of: revealed` (Putrid Cyclops, Stormchaser Chimera). (2) "Reveal cards from the top of your library until you reveal a <criteria> card. <body>. Put the revealed cards on the bottom of your library in any order." with a measuring body is `reveal_until` (every card back to the bottom, the hit left as `GameContext.revealed_card`) + the body (Goblin Machinist). (3) The bare "target opponent reveals a card at random from their hand" clause is `reveal_random_hand_card` and leaves the REVEALED referent (Planeswalker's Scorn, Planeswalker's Fury / Mirth). (4) New MILLED referent: a one-card `mill` lets the next clause's "the milled card's mana value / power / toughness" read the `this_way_sum` amount over the milled pool (Mindshrieker, Infernal Genesis, Heed the Mists). `where_x` finds announced target kinds by walking the spec tree instead of a regex over its JSON. 9 cards gained (Goblin Machinist, Heed the Mists, Infernal Genesis, Mindshrieker, Planeswalker's Fury, Planeswalker's Mirth, Planeswalker's Scorn, Putrid Cyclops, Stormchaser Chimera), 0 lost, 0 changed.
"949": PAR-284 milestone 4. "<verb>ed this way" tallies for the discard / sacrifice pools in any amount slot (RULE 608.2c, 608.2h). (1) `count_amount` reads "the number of [type] cards/creatures discarded|sacrificed this way" as `this_way_count` and "the total|greatest power|toughness|mana value among|of <pool> this way" as `this_way_sum` / `this_way_max` (the engine's new `this_way_greatest` reads the event snapshots, like `this_way_sum`); the plural noun now carries its type filter ("creatures sacrificed"). (2) `parse_effect_body` runs `open_this_way_window`: a `mark_event_log` goes in front of the discard / sacrifice (or the paid "you may discard ... if you do" payment, or an "optional" wrapping one) that performs the measured verb before the measuring effect; the gate (`_this_way_window_ok`) refuses an ability that reads a discard / sacrifice pool with no window (an additional cost's sacrifice at cast time) or that keeps a later sentence's bare X nothing defines. 3 cards gained (Ill-Timed Explosion, Shadowgrange Archfiend, U.S.S. Enterprise-C, Time-Tossed), 0 lost, 0 changed (2 UNMODELED cards changed shape: Balin, Loremaster and Vicious Betrayal now fail closed). Open: producers with an X / any-number count ("sacrifice X lands", "discard any number of cards at random"), tallies over costs (Corpseweft, Vicious Betrayal), counter-removal and tap pools.
"950": PAR-284 milestone 5. "for each / where X is" distinct-value amounts: `count_amount` reads the singular "for each color | card type | creature type | different mana value among <objects>" and "different mana values among" joins the count grammar (`distinct: mana_value`, RULE 202.3), so "draw a card for each color among ...", "... for each different mana value among nonland permanents you control" and "where X is the number of different mana values among cards in your graveyard" bind through the existing distinct counting. Review cleanup: the "this way" window pass walks the spec tree for the producer and for an already-open window instead of a JSON substring check, and skips specs with no this-way amount.
"951": PAR-284 milestone 6. Relative-player counts (RULE 608.2h, 115.1). (1) Diagnosis of the recorded "target player/opponent loses N life for each <group> you control" gap: `for_each_specs`' group-phrase path ("creature(s) / artifact(s) / land(s) / permanent(s) you control") ran first and wrapped the body in a per-object `for_each` whose `lose_life` never received its target player (gate-refused); a body whose subject is "target player/opponent" now skips that path and reads as one effect scaled by the count (`bind`, the same reading the non-group nouns such as Swamp always had). This is also what unblocked the existing each-player/opponent per-member rewrite (`quantifier_scope.per_member_amount_specs` builds "target player ... you control"): "each opponent / each player loses 1 life for each creature they control" now claim. (2) "target player loses N life for each <objects> they control" / "for each <cards> in their graveyard|hand" = `bind` with `count_selector of: target` (`_relative_player_count`; only beside a "target player/opponent" subject). (3) "that player loses N life for each <objects> they control" under an event-player head reads as "that player controls" (the existing `controller_ref: trigger_player` loop, antecedent-checked by the gate); a body naming no player (Hoard Hauler) stays unclaimed. +5 MODELED (Burden of Greed, Emissary of Despair, Liliana Death Mage, Netherborn Phalanx, Stronghold Discipline), 0 lost, 0 changed.
"952": PAR-284 milestone 7. Amount host slots (RULE 107.3, 111.2, 701.19a). (1) "create a number of <tokens> equal to <amount>" reads as "create X <tokens>, where X is <amount>" for every amount the where-X grammar knows (`where_x._TOKENS_NUMBER_EQUAL_RE`; the die-result form keeps its own row), so "equal to the number of card types among cards in your graveyard" (Broodspinner) binds. (2) The search sentence may define X mid-sentence: "search your library for up to X <cards>, where X is <amount>[,.] put them onto the battlefield tapped, then shuffle" (`where_x._SEARCH_WHERE_X_MID_RE`; Boundless Realms, Harvest Season, Kyoshi Island Plaza, Prismatic Undercurrents, Traverse the Outlands). (3) "different powers / toughnesses among" joins the distinct-value count grammar (`distinct: power|toughness`, engine `_DISTINCT_KEYS` already measured them). Tests: `backend/tests/test_par284_host_slots.py`.
"953": PAR-284 milestone 8. Pump / static "for each" and mana host slots (RULE 106.4, 107.3, 611.2a, 613.4c). (1) `for_each_specs`: a group phrase ("for each artifact you control") whose body announces its own target no longer takes the per-object `for_each` reading (it would hand each counted object to the body as its target and was refused); it takes the amount reading, one `bind` over the pump / damage with the target forwarded (Hunger of the Nim, Irradiate, Gold Rush). A leading duration ("until end of turn, ~ gets +1/+1 for each ...") reads as the trailing one. (2) Statics keep their count live: `anthem` `power_count` / `toughness_count` is re-measured at every layer pass (RULE 613.4c), unlike the one-shot pump's bind (RULE 611.2a). `for_each_count_selector` falls back to the shared amount grammar (`_amount_grammar_selector`: "+1/+1 counter on ~|it|other creatures you control" etc.; "on it" outside the self form measures the affected object; an "other" count or a compound with a per-object pronoun fails closed); the attached row takes a shrinking "-N/-N" bonus; new row `anthem_for_each` (`ANTHEM_FOR_EACH_RE`) = "[other] <group> get +N/+N for each <X> [and have <kw>]" (Boon of the Spirit Realm, Crescendo of War). (3) "add {C} for each <count>" binds the count to `add_mana`'s variable `amount` (`_bind_mana_symbols`; a run of one colour multiplies, mixed colours stay unclaimed): Inner Fire, Black Market, Gardenize, Altar of Shadows, Songs of the Damned. Tests: `backend/tests/test_par284_pump_for_each.py`.
"954": PAR-284 milestone 9. Counter-unless-pay amounts (RULE 118.12, 107.3a, 608.2h). "counter target spell unless its controller pays {1} for each <count>" and "... pays {X}, where X is <amount>" bind the measured number into `CounterSpellEffect.unless_pays_generic` (new param, the generic amount of the unless-cost, clamped at 0): `_bind_counter_unless_pays` (for-each, one {1} per counted unit) and `bind_x_specs` (`{x}` unless-cost becomes the X holder), plus `referent_characteristic_specs` for "where X is its mana value" (`of: target`, the one spell the clause targets). The cast-X reading ("pays {X}" with no definition) and fixed-cost taxes keep `unless_pays`; a group-phrase tax (Spell Syphon) is now one amount instead of a per-permanent `for_each` that repeated the counter. "pays {N} plus an additional {M} for each <count>" is the same bind with the printed base as the amount's `plus` and `{M}` as its `multiply` (`_counter_tax_plus_specs`; the party tax keeps its named-selector row). Oppressive Will, Evasive Action (domain), Rethink, Spell Rupture, Thassa's Rebuff, Spell Stutter, Rune Snag, Lilting Refrain and Mausoleum Wanderer (sacrificed source read as last-known information). Cleanup: `self_statics._amount_grammar_selector` walks the selector tree for `not_reference` instead of searching its repr. Tests: `backend/tests/test_par284_counter_unless_amount.py`.
"955": PAR-284 milestone 10. Same-name and referent counts (RULE 201.2, 122.1, 301.5, 303.4, 608.2h, 603.10a). (1) "the number of cards in all graveyards with the same name as that/the spell" (`overrides_and_amounts.SAME_NAME_AS_SPELL_RE`, optional "twice"): a `count_selector` over `named_as_reference` cards measured against `reference: trigger_subject` (the spell the cast trigger fired for; counted at resolution, so the spell itself only counts if already in a graveyard); `gate._spell_name_antecedent_ok` limits it to a SPELL_CAST trigger. Cephalid Shrine's "counter that spell unless that player pays {X}, where X is ..." reaches `counter_unless_pay` through the new `unless_pays_generic` param (`CounterUnlessPayEffect`, clamped at 0). Aven / Cephalid / Dwarven / Nantuko Shrine. (2) "for each Equipment / Aura / Aura and Equipment attached to ~ / it" = selector filter `attached_to_reference` (`count_phrase._ATTACHED_TO_REFERENCE`, `combat.matches_object_filter`); "it" needs an antecedent (previous target, group trigger firing object, or a self-subject source), "other than ~" and "with an X attached to it" stay out. (3) bare "for each counter on ~ / it" = `counters` amount with `counter: "*"` (`effect_amounts.ANY_COUNTER_KIND`: every kind), reading the dying object's snapshot for a dies trigger, the sacrificed source's last-known counters, and for a previous target that left the battlefield the counters of its previous visit (`zone_visit_counters`); `gate._any_counter_referent_ok` refuses it under a group trigger (Spider-Man Noir: "it" is the firing creature). Armament Master, Bebop, Captain America Liberator, Flay Essence, Kellan the Fae-Blooded, Kemba Kha Regent, Savanti Romero, Shagrat, Tetsuo, Twitching Doll, Valduk, Whiplash, Wyleth. Tests: `backend/tests/test_par284_same_name_shrines.py`, `backend/tests/test_par284_referent_counts.py`.
"956": PAR-284 milestone 11. Mana spent to cast a spell (RULE 601.2h-i, 702.108a, 106.4, 400.7). The engine already stamps the payment on the cast object (`GameObject.mana_spent_to_cast`, `colors_spent_to_cast`, `mana_spent_to_cast_snow`, `mana_spent_to_cast_treasure`; they survive stack -> battlefield and reset on the next zone change) and the `SPELL_CAST` event carries `mana_spent` and `colors_spent`, so no engine record was missing. (1) `overrides_and_amounts.spent_to_cast_amount` reads "[the amount / number of] mana | color[s] of mana | mana from a Treasure [that was] | {S} spent to cast this spell / it / that spell": "this spell" and a self-subject "it" are `count_selector`s on the source (new `mana_spent_to_cast` and `treasure_mana_spent_to_cast` entries beside `converge` / `snow_mana_spent_to_cast`), "that spell" is the cast event's `trigger_event` field (`mana_spent`, `colors_spent`), gated by `gate._spell_mv_antecedent_ok` (widened to `_SPELL_EVENT_FIELDS`) to a `SPELL_CAST` trigger; Treasure / {S} have no event field and "mana from a Cave" has no recorded source split, so they stay unread. Reached by `count_amount` (for each ...) and the `where X is ...` amount branch. (2) The for-each suffix class admits braces ("for each {S} spent"), so `add {C} for each {S}` binds through `_bind_mana_symbols`; the keep-mana and spend-restriction rider sentences now tag the `add_mana` inside such a `bind` (`effect_body._tag_added_mana`), which also claims Rousing Refrain and The Bloodsky Massacre. (3) The "if X is N or more" threshold rider accepts a fixed cast-event amount (Shantotto). Aberrant Manawurm, Graven Lore, Magmablood Archaic, Marut, Memory Deluge, Molten Note, Prossh Skyraider of Kher, Rousing Refrain, Shantotto, Sweep the Skies, The Bloodsky Massacre, Tundra Fumarole, Uncover the Moon-Letters, Unified Front. Tests: `backend/tests/test_par284_mana_spent_amounts.py`.
"957": PAR-284 milestone 12. Colors of a referent and player-scoped counts (RULE 105.1, 102.2, 506.2, 903.3, 608.2h). (1) New amount kind `color_count` (`effect_amounts`; `of` a referent, or `TRIGGER_SPELL_REFERENT` = the spell the firing `SPELL_CAST` event names): `overrides_and_amounts.referent_colors_amount` reads "for each of its / that spell's colors", "the number of colors that spell is" and "the number of colors of that commander"; "that spell / commander" is cast-trigger only (`gate._spell_mv_antecedent_ok`), a pronoun is the host under a self-subject head or an earlier clause's pick, and a same-clause pump target ("target creature gets +2/+2 ... for each of its colors") measures `of: target`; no antecedent stays unclaimed. (2) "for each opponent you have" / "the number of opponents you have" is `player_count` (each_opponent), "players being attacked" the new count selector `players_being_attacked` (distinct defenders of the attackers attacking now; planeswalker controller / battle protector). (3) "Commander spells you cast cost {1} less to cast" is a `cost_reduction` with the new `spell_is_commander` filter (`continuous.cost_reduction_for`). (4) "a spell that's one or more colors" is the cast-trigger `spell_filter` `not_color_count: 0`. 24 cards gained (Breathe Your Last, Might of the Nephilim, Ancient Cornucopia, Sagrada Familiar, Crystal Inhuman Princess, Mana Cannons, Ramos, Moonveil Regent, Apothecary White, Amber Gristle O'Maul, Pack Attack, Company Commander, Darksteel Splicer, Ethereal Investigator, Embereth Skyblazer, Rasputin, Chittering Witch, Silverwing Squadron, Gluttonous Troll, Inspired Sphinx, Killer Service, Glory to the Empire!, Tyranid Invasion, Big Apple 3 a.m.), 0 lost, 0 changed; Arterial Alchemy, Birth of the Imperium and Goblin Goliath stay UNMODELED with reshaped partial specs.
"958": PAR-284 milestone 13. Counters on "that creature" and counted entry counters (RULE 122.1, 608.2h, 614.1c). (1) `overrides_and_amounts._FOR_EACH_COUNTER_RE` accepts "that <noun>" beside "it" / "~": under an earlier clause's pick it is `counters` of `previous_target` (last-known counters once the target died; Parting Thoughts). (2) New self static row `self_statics.enters_with_counters_count_specs`: "~ enters with N <kind> counters on it for each <X>", "...with X <kind> counters on it, where X is the number of <X>" and "...with a number of <kind> counters on it equal to the number of <X>" become the existing `enters_with_counters_count` static over any quantity `for_each_count_selector` reads (a tally of a prior clause or of the cast, e.g. "for each mana spent to cast it", stays unclaimed). Engine correctness fix riding along: the `color_count` amount (M12) reads a moved referent's colors from its last battlefield visit (`GameState.zone_visit_sources`, RULE 608.2h), not the printed colors of the card in its new zone, so a colour-changed creature destroyed by Breathe Your Last counts the colors it had. 17 cards gained (Academy Elite, Custodi Soulbinders, Dakkon Shadow Slayer, Dawn of a New Age, Drakestown Forgotten, Gatekeeper Gargoyle, Hamlet Vanguard, Ignition Team, Kinsbaile Borderguard, Luxknight Breacher, Parting Thoughts, Rhizome Lurcher, Squad Captain, Stag Beetle, Tidewalker, Undergrowth Scavenger, Eomer King of Rohan; Diregraf Colossus is hand-authored already and now also parses), 0 lost, 3 changed (Aeve, Bioessence Hydra, Michelangelo: still UNMODELED, the entry line is now claimed and only the other clause stays unclaimed).
"959": PAR-284 milestone 14. Entry tallies only an as-enters replacement can read (RULE 614.1c, 122.1, 903.8, 700.4, 601.2h). `self_statics.enters_with_counters_count_specs` consults `_ENTRY_COUNT_SELECTORS` before the shared grammar: "for each creature that died this turn" (`creatures_died_this_turn`; "under your control" reads `creatures_you_controlled_died_this_turn`), "for each mana spent to cast it" (`mana_spent_to_cast`, the payment recorded on the entering object), "for each time you've cast your / a commander from the command zone this game" (`commander_casts_this_game`); deliberately not in the continuous `for_each_count_selector`, a static would re-read them every layer pass. The counted phrase may now contain digits and "+" ("for each other creature you control with a +1/+1 counter on it", Avatar of the Resolute) and "counter(s) among X" reads as "counters on X" (Ascendant Acolyte). Thief of Blood: "as ~ enters, remove all counters from all permanents. ~ enters with a +1/+1 counter on it for each counter removed this way" becomes `enters_with_counters_count` with `remove_counters_scope: all_permanents`, which `RulesEngine._collect_entry_counters` strips and tallies without the stack. 9 cards gained (Ascendant Acolyte, Avatar of the Resolute, Bloodcrazed Paladin, Callous Sell-Sword, Grizzly Ghoul, Sautekh Immortal, The Swarmlord, Thief of Blood, Verazol the Split Current), 0 lost, 1 changed (Jeska Thrice Reborn: still UNMODELED, only the entry line is now claimed). Not claimed: Arsenal Thresher (a "reveal any number" choice as it enters), Aeve (other clause), Sheriff of Safe Passage / Ulasht / Unbreathing Horde (compounds). Tests: `backend/tests/test_par284_entry_tallies.py`.
"960": PAR-284 milestone 15. Turn-history, commander-cast and dying-creature amounts in effect hosts (RULE 608.2h, 700.4, 903.8, 601.2i, 205.2a). (1) `overrides_and_amounts._FOR_EACH_AMOUNTS` reads "time you've cast a / your commander from the command zone this game" as `commander_casts_this_game` (`Player.commander_casts`, RULE 903.8), so token, pump and draw hosts bind it (previously only the entry replacement did). (2) The "for each <phrase>" suffix accepts phrases up to 90 characters (was 70): "for each nontoken creature put into your graveyard from the battlefield this turn" is 72. (3) `history_phrase.parse_history_count`: "instant and sorcery spell you've cast this turn" reads as the union (a spell is never both), and "spell you've cast this turn from anywhere other than your hand" carries the origin qualifier (`spell_not_cast_from_hand`). (4) `where_x._PLUS_HEAD_RE`: "where X is N plus the number of <count>" adds the literal after a turn-history count (`plus` on the amount); only tried after the amount grammar's own sum reading declined, so the 13 existing "N plus" sums keep their shape. (5) `where_x._OF_ORDER_OWNERS`: "the power of the creature that died" is the dies trigger's subject, read as "that creature's power" (last-known information through `zone_visit_characteristics`). Gained: Caller of the Claw, Captain Vargus Wrath, Death's Presence, Jirina Kudro, Jyoti Moag Ancient, Lock and Load, Rionya Fire Dancer, Surge of Brilliance, Thunder Salvo; all executed in the real engine except Rionya (parse only). Not claimed: One with the Kami ("enchanted creature or another modified creature" is a union head with no trigger shape), Narci (no chapter-resolution event), Outlaw Stitcher ("other than the first" needs a scaled minus), April O'Neil (distinct card types among cast spells), Mycotyrant (descent count), Iridescent Hornbeetle / Emergent Sequence (counters-put and lands-entered tallies), Recantation / Rumbling Crescendo / Serra's Liturgy ("up to X targets" read from counters on the sacrificed source: a `targeting.resolved_count` selector plus cost-before-target ordering). Tests: `backend/tests/test_par284_history_amounts.py`.
"961": PAR-284 milestone 16. Announce-time target count from the source's own counters (RULE 601.2c, 602.2b, 122.1). "<cost>, Sacrifice ~: <verb> up to X target <things>, where X is the number of verse counters on ~" rebinds the announced-X target count to the named selector `source_<kind>_counters` (`where_x._bind_x_target_count`, kind a single lowercase word; `targeting.resolved_count` reads it through `continuous.count_selector` while the ability is announced). The activation path already chooses and validates targets before paying costs (RULE 602.2b), so the sacrificed source still carries its counters then and no last-known information is needed; more targets than counters is refused, zero counters is a legal zero-target activation. Counters on another referent and +1/+1 counters keep their previous reading. Gained: Recantation, Rumbling Crescendo, Serra's Liturgy; Rumbling Crescendo is executed in the real engine by the tests. Tests: `backend/tests/test_par284_verse_targets.py`.
"962": PAR-284 milestone 17. Player-scoped counts (RULE 102.2, 120.3, 122.1, 608.2h). (1) One generic amount, ``{"players": "opponents" | "players", "where": {"kind": ...}}`` (`game/player_counts.players_matching_count`, dispatched from `continuous.count_selector`; spec shape whitelisted by `spec._validate_player_selector`), reads "for each / the number of / where X is `<opponents|players>` who `<predicate>`" in every amount slot through the new grammar `count_phrase.parse_players_matching`, which `parse_count_phrase` tries first. Predicates: was dealt (combat) damage this turn, controls more / fewer `<battlefield objects>` than you (the same structured selector read for the player and for the controller), has N or more cards in hand, N or more `<kind>` counters (poison is its own attribute), drew N or more cards this turn, had N or more lands enter under their control this turn (read off `GameState.cards_drawn_this_turn` / `lands_entered_this_turn` / the DAMAGE events); anything else (a "than you" beside a player scope, a non-battlefield comparison, a damage qualifier) stays unclaimed. (2) Named amounts: "opponent(s) being attacked" = `players_being_attacked`, "for each opponent you attacked" = `opponents_attacked_this_turn`, "for each experience counter you have" / "poison counter your opponents have" as for-each amounts, "the amount of {E} you have" (`energy_counters_you_have`; the experience selector now reads the shared `PLAYER_COUNTER_SELECTORS` table), and "for each basic land type among lands they control" under a "target player" subject (`of: target` Domain). Gains (+15, 0 lost, 0 changed MODELED, version-masked full-pool spec diff vs 961): Allied Strategies, Atreus, Katara, Furious Spinesplitter, Phyrexian Swarmlord, Priest of the Blessed Graf, Rose, Smuggler's Share, Voice of Many, Wolfcaller's Howl, and in other packages Birth of the Imperium, Gnoll War Band, Heidegger, Moonshae Pixie, You've Been Caught Stealing; Dimir Strandcatcher reshaped (its other clause stays open). Deliberately not claimed: Hoard Hauler ("they control" with no player in the body is guarded at body level; a head-aware antecedent is needed), Glissa's Retriever (reflexive "when you do" + an announce-time dict count), Vivien's Stampede (delayed trigger on "the next main phase"), Razorfield Ripper (pronoun host of a "~ or equipped creature" head), the "Choose target opponent(s)" referent family (Curious Herd, Call the Coppercoats, Officious Interrogation, Pact of the Serpent), Sudden Salvation, Custodi Soulcaller (this-combat scope), Sword of War and Peace (`event_player_events` carries only STEP_BEGIN).
"963": PAR-284 milestone 18. Distinct values and turn tallies. (1) Distinct-value amounts (RULE 105.2, 202.2, 205.2a, 702): ``permanent types`` and ``different color pairs`` (``color_pair`` key, plus a ``color_count`` tail "that are exactly two colors"), singular "different power / toughness" for "for each", "colors / card types among <set> and spells you've cast this turn" (``with_spells_cast_this_turn``, the controller's `SPELL_CAST` snapshots, RULE 601.2i), "abilities from among <list> found among <set>" (``distinct: keyword`` + a ``keywords`` list clamped to `spec.SELECTOR_COUNTABLE_KEYWORDS`, read through `combat.has`), "cards exiled with study counters on them" (a bare plural counter tail), and "colors among those creatures" in a pump (`where_x._AMONG_THOSE_RE` rewrites to the pumped group). (2) Named tallies: ``card_types_among_permanents_sacrificed_this_turn`` (Korvold's cost row, from the `SACRIFICE` snapshots), ``times_descended_this_turn`` (`turn_history.times_descended`, RULE 700.11), ``card_types_among_spells_cast_this_turn`` / ``colors_among_spells_cast_this_turn``, and "1 life your opponents have lost this turn". (3) ``event_count`` gains ``exclude_first`` ("other than the first", applied before any multiplier) and ``sum_amount`` (adds each COUNTER event's amount: "+1/+1 counter you've put on creatures under your control this turn"). Gains (+12, 0 lost, 0 changed): April O'Neil Hacktivist, First Family, General Tazri, Golden Ratio, Iridescent Hornbeetle, Kianne Dean of Substance, Korvold Gleeful Glutton, Neheb the Eternal, Niv-Mizzet Guildpact, Odric Blood-Cursed, Outlaw Stitcher, The Mycotyrant.
"964": PAR-284 milestone 19. Damage / life event amounts and "put into your graveyard this way" tallies. (1) RULE 701.17a: "for each <type> card put into your / their graveyard this way" reads the `milled` pool (`overrides_and_amounts._PUT_INTO_GRAVEYARD_THIS_WAY_RE`; the producer check still demands a real `mill`, so a pile put into a graveyard stays unclaimed), the "this way" splitter also splits ", then <effect> for each ... this way", and a milled-tally payoff may name a target of its own (Liliana's Indignation). (2) RULE 120.3: `history_phrase.parse_damage_taken_count` / `overrides_and_amounts.event_amount`: "the (amount of) damage dealt to it / you / your opponents this turn [by artifacts]" is `event_count` with `sum_amount` over the turn's `DAMAGE` events with the same predicate "whenever X is dealt damage" reads; "twice ..." multiplies. (3) RULE 119.3 / 120.3: `trigger_event` amounts carry an ``event`` (spec-whitelisted) for "the amount of damage it dealt to that player", "the amount of life you gained", "for each 1 life you lost"; `gate._event_amount_antecedent_ok` refuses them unless the ability's own trigger is that event. (4) "for each 1 life lost this way" is the `life_lost_this_way` tally. Gains: Coerced Confession, Liliana's Indignation, Patient Rebuilding, Tangled Colony, Reverse Polarity, Blood Tyrant; Desmond Miles, Transcendence, Lich's Tomb, Hurska Sweet-Tooth, Notorious Throng, Anowon carry the amount but stay UNMODELED on another clause. Tests: `backend/tests/test_par284_event_amounts.py`.
"965": PAR-284 milestone 20. Counters / attachments on a referent, combat-relation counts and aggregate amounts. (1) RULE 122.1 / 603.10a: "for each <kind> counter on that creature / it" under a group-subject dies / leaves / enters trigger is a `counters` amount `of: trigger_subject` (`overrides_and_amounts._GROUP_SUBJECT_COUNTER_HOLDERS`; the dying object's last-known counters ride on the event), guarded by `gate._trigger_subject_counters_ok` (group subject and a DIES / LEAVES_BATTLEFIELD / ENTERS_BATTLEFIELD event only). (2) A source-subject body with only plural targets ("~ deals X damage divided as you choose among any number of target creatures, where X is the number of age counters on it") reads "it" as the source (`where_x._body_it_is_source`; a singular target keeps the pronoun open). (3) "for each <kind> counter among <group>" (`count_phrase._COUNTERS_ON` accepts "among"; `overrides_and_amounts._COUNTERS_AMONG_RE`). (4) "~ deals N damage to each creature for each Aura attached to that creature": a `for_each` over the set whose body binds `reference: iteration` (`where_x.per_member_attachment_specs`), refused outside a loop by `gate._iteration_reference_ok`. (5) RULE 506.3 / 509.1a combat relations about the source itself (`overrides_and_amounts._combat_relation_amount`): "other attacking ~" (namesakes), "creature it's blocking" (`blocked_by_source`) and "creature blocking it beyond the first" (`minus: 1, minimum: 0`; unequal pump halves bind once per half, `_scaled_amount` scales the subtracted constant with the multiplier because the engine multiplies first). (6) RULE 509.3a: a plain "whenever <creature> blocks" trigger fires once per blocker, not once per creature blocked (`binding.core._blocks_once_per_blocker`, `final_block`); a "blocks a creature" head carries the RULE 509.3b `per_blocked_creature` trigger key and keeps firing per creature (9 spec reshapes: Aether Membrane, Cleric of Chill Depths, Infernal Medusa, Kaijin of the Vanishing Touch, Labyrinth Minotaur, Shield of the Righteous, Vertigo Spawn, Wall of Frost, Wall of Tears). (7) RULE 205.3m / 208.1: "the greatest number of creatures you control that have a creature type in common" (the PAR-318 `share` selector with its own tail and superlative) and "the greatest power and/or toughness among ..." (`power_or_toughness` aggregate value, whitelisted in `spec.SELECTOR_VALUES`). +12 (Aurochs, Baki's Curse, Basalt Ravager, Freelance Muscle, Guardian of the Gateless, Johtull Wurm, Jungle Wurm, Magmatic Core, Skemfar Shadowsage, Sporogenesis; side gains Kate Stewart, Lightning Reaver), 0 lost, 9 reshaped (the RULE 509.3b key), 3 UNMODELED reshaped. Tests: `backend/tests/test_par284_referent_attachments.py`, `test_par284_combat_relation_counts.py`, `test_par284_aggregate_amounts.py`.
"966": PAR-284 milestone 21. Count differences, cost-removed counters, shared amounts (RULE 107.1b, 602.2b, 506.2, 701.22, 702.179, 903.8). (1) A9: "the number of X minus the number of Y" is the minuend amount with the subtrahend amount as ``minus`` (`spec._AMOUNT_SPEC_FIELDS` now accepts a dict there, validated recursively; `effect_amounts` already subtracted a dict ``minus``), floored at 0; each side reads as another player's count when it names "that player's" zone (`where_x._count_difference_amount`; only the minuend may hold the body's "that player"), a step body's "that player loses X life" is `trigger_heads` (`difference_amount_for_step_player`, active player, RULE 603.2b), and "that creature's controller's hand" is the controller of the body's one targeted creature (Flunk, `of: target`). (2) A5: "(for each) [<kind>] counter(s) removed this way" after an activation's own "remove all / N <kind> counters from ~" cost is `counters_removed_as_cost` (`overrides_and_amounts.COUNTERS_REMOVED_THIS_WAY_RE`); `gate._counters_removed_amounts_ok` admits it only in an activated ability whose cost text removes counters of that kind (a trigger, spell, loyalty cost or effect-side removal stays unclaimed); "put a number of <named> counters on ~ equal to that spell's mana value" (the counter kind widened from +1/+1 words). (3) A15 shared amounts: "your speed" (`your_speed`), "your highest commander tax among your commanders" (`highest_commander_tax`, `continuous.COMMANDER_TAX_PER_CAST` x the greatest `Player.commander_casts`), "creature(s) attacking you" as a for-each / the-number-of amount and a self cost reduction (`creatures_attacking_you`), "cards looked at while scrying this way" (the `SCRY` event's ``count`` through `EVENT_PAYLOAD_AMOUNTS`, whose rows now carry the payload key). +20 (Bulwark, Dark Suspicions, Flunk, Catti-brie of Mithral Hall, Essence Bottle, Geometric Nexus, Vish Kal Blood Arbiter, Tax Hounds, Tax Bolt, Tax Draw, Tax Keeper, The Speed Demon, Celeborn the Wise, Blessed Reversal, Sentry Bot; side gains Arachnogenesis, Jaheira's Respite, Molten Hydra, Momentum Breaker, Point the Way), 0 lost, 0 changed, 5 UNMODELED reshaped (Garruk the Slayer, Gomif Fast Racer, Hankyu, Nexus Mentality, Torture Chamber). Not claimed: Aether Burst / Reap / Jaws of Stone / Volcanic Wind (announce-time counts need a dict count on `TargetSpec` and a frozen divided-damage total, `damage_division` reads an int), Elrond Master of Healing (trigger-time target count), Foray of Orcs / Surrounded by Orcs (`AmassEffect` records no amassed-Army referent when the Army already exists), Ancient Excavation (no windowed "drawn" pool), Mutated Cultist / Auntie Ant (effect-side "remove ... this way" and multiblight). Tests: `backend/tests/test_par284_count_difference.py`, `test_par284_counters_removed_cost.py`, `test_par284_shared_amounts.py`.
"967": PAR-284 milestone 22. Announce-time counts (RULE 601.2c, 601.2d, 603.3d, 603.12). (1) A dict `TargetSpec.count_selector`: `targeting.resolved_count` reads a structured count (`{"zone","of","filter"}`, `{"terms","plus"}`, a player-count selector) as the spell / ability is announced, or a `{"kind": "trigger_event", "field", "event"}` payload of the event that fired the trigger (`expand_counts` / `_place_trigger_or_choice` now pass the event); a cast with such a count refuses more picks than it announces (`casting_mixin`). "..., where X is <count> as you cast this spell" (`where_x._AS_YOU_CAST_RE`, `_bind_announced_count`; a shape that does not carry the count into a dict param stays unclaimed) rebinds the "up to X target ..." count of a single effect; the same rebinding without the marker covers an ability's "up to X target ..., where X is <count>" and a trigger-event payload (Elrond: the SCRY `count`). (2) A divided-damage total fixed at cast: "~ deals X damage divided as you choose among any number of targets, where X is <count> as you cast this spell" is a `damage` with `announced_amount` + `division_required`; `damage_division.requirements` / `prepare` now take the state, measure the total for the spell's controller, offer it in `damage_divisions` and freeze it into the stack copy's plain amount (`DealDamageEffect.announced_amount` / `frozen_amount`), so a later change of the board never re-measures it. (3) "Exile it. When you do, <effect>." (Glissa's Retriever): the mandatory form of `may_exile_source_then` with ``required`` (`MayExileSourceThenEffect(required=True)`, `RulesEngine._request_exile_source_then(required=True)`): the dying source is exiled at once, then the payoff is a reflexive trigger whose targets are chosen afterwards. `spec.ANNOUNCED_COUNT_PARAMS` validates and clamps dict values of `count_selector` / `target_count_selector` / `announced_amount`. Gains: Aether Burst, Jaws of Stone, Volcanic Wind, Elrond Master of Healing, Glissa's Retriever, Monstrous Onslaught (parse only: its hand-authored entry keeps the resolution-time simplification). Not claimed: Reap (the count reads "target opponent", another target of the same cast chosen in the same announcement, which `resolved_count` cannot see). Tests: `backend/tests/test_par284_announced_counts.py`.
"968": PAR-284 milestone 23 (closing). Chosen players, graveyard arrivals, damaged player, combat attackers, two-place aggregates. (1) RULE 601.2c / 109.5: a bare "Choose target opponent." / "Choose any number of target players." is a `choose_targets` (`draw_discard_cast._CHOOSE_TARGET_PLAYERS_RE`) that `referents.produces` hands on as `Referent(PLAYER, noun=CHOSEN_PLAYER_NOUN)`; "the number of <things> that player / those opponents control" in the next sentence is a `count_selector` `of: target`, summed over every chosen player with the spec-whitelisted `each_target` (`where_x._relative_player_amount`, `effect_amounts`); a singular pronoun never reads a group announcement and the reverse. (2) RULE 603.6c: "cards put into target player's graveyard from their library this turn" / "nonland card in that player's graveyard that was put there from the battlefield this turn" (`history_phrase.parse_graveyard_arrival_count`, `overrides_and_amounts.graveyard_arrival_amount`): an `event_count` over `PUT_INTO_GRAVEYARD` whose ``of: target`` makes the trigger's "you" the named player (`effect_amounts`), "target player's" announcing its own `choose_targets`. (3) RULE 109.5: a body naming no player ("create a Treasure token for each artifact they control", Hoard Hauler) reads "they" as the damaged player (`of: damaged_player`, marker `event_player_events: ["DAMAGE"]`); `gate._resolve_event_player_tree` strips it only under a damage-to-a-player head (`_that_player_head_ok`). (4) RULE 506.1: `opponents_attacked_this_combat` ("the number of players / opponents you attacked this combat", `GameState.opponents_attacked_this_combat`, window of `events_this_combat`). (5) RULE 400.1: "the greatest / total <value> among <things> you control and <things> in your graveyard" is `{"terms": [...], "combine": "max"}` (the larger half; a total adds the halves), `spec` validates `combine`, `continuous._count_expression` reads it; `self_statics._ENTERS_WITH_COUNT_RE` takes the aggregate ("enters with X counters, where X is the greatest power among ..."). (6) RULE 400.1: "<things> you control and each <things> card in your graveyard" is the sum of both halves (`count_phrase._BATTLEFIELD_AND_GRAVEYARD`, `{"terms": [...]}`), read by every count slot. (7) RULE 704.5a / 104.3b: "You don't lose the game for having 0 or less life." is the life-only `cant_lose_game` static (`rows_player_rules.static_cant_lose_for_life`, matcher `cant_lose_for_life`; the engine primitive `continuous.player_cant_lose` already existed); `registry` "sacrifice" now keeps a `bind` sentinel count (`$n`) raw while `target_specs` builds the effect once (Lich's Tomb "sacrifice a permanent for each 1 life lost" crashed on `int("$n")`). Version-masked full-pool diff vs 967: +16 MODELED, 0 lost, 0 changed, 7 UNMODELED reshaped. Gains: Call the Coppercoats, Curious Herd, Officious Interrogation, Cruel Calculations, Wreck Hunter, Hoard Hauler, Custodi Soulcaller, Skanos Dragonheart, Ambitious Dragonborn, Prime Speaker Zegana, Lich's Tomb, Transcendence, Desmond Miles, Gargantuan Leech, Moon-Vigil Adherents, Multani, Yavimaya's Avatar (parse only: hand-authored); Dragon Man, Reformed Robot, Georgiou, Lich, Pact Weapon, Phyrexian Unlife, Soul Echo, Unbreathing Horde reshaped (still UNMODELED or hand-authored). Tests: `backend/tests/test_par284_chosen_players.py`.

"969": PAR-284 closing review: preserve `twice` and trailing `minus N` arithmetic when an amount refers to a previously chosen player. Regression cases in `test_par284_chosen_players.py`.

"970": PAR-285 milestone 1: "target creature with power/toughness X or less" -- X is the source's announced {X} (RULE 107.3). Both target grammars (`subgrammars._STAT_BOUND_TAIL`, `effect_rows.shared` creature-quality suffix) read it as `max_power_from_source_x` / `max_toughness_from_source_x`; `targeting.SOURCE_X_STAT_BOUND_KEYS` generalises the shipped power-only predicate to toughness. "X or greater" stays unclaimed. Version-masked full-pool diff vs 969: +5 MODELED, 0 lost, 0 changed. Gains: Gang Up, Killing Glare, Entrancing Lyre, Finale of Eternity, Aryel, Knight of Windgrace. Tests: `backend/tests/test_par285_source_x_stat_bound.py`.
"971": PAR-285 milestone 2: "target creature [an opponent controls] with power less than or equal to ~'s power / the number of <things> you control can't block this turn" -- the cant-block row (`effect_rows/counters_blocking._cant_block_turn`) now carries the TARGET quality slot (`target_quality_filter`) as `creature_filter` instead of dropping it, so the dynamic power comparators the shared target grammar already reads (`power_vs_reference`, `power_le_count_selector`) resolve. Version-masked full-pool spec diff vs 970: +3 MODELED (Earthshaker Khenra, Goma Fada Vanguard, Radha's Firebrand), 0 lost; 1 shape-only change (Ground Rift: `without flying` now rides on the direct `cant_block_this_turn` target filter instead of the peeled `choose_targets`+`for_each` sequence). Engine: `CantBlockEffect` takes `creature_filter` (registry factory + `TargetSpec`), so the bound is enforced at announce and resolution. Tests: `backend/tests/test_par285_cant_block_quality.py` (parse, plus parser -> binder -> `legal_targets` on the real cards).
"972": PAR-285 milestone 3: "another / other target <subtype | quality | scope> [you control]" (RULE 109.5). The operand grammar (`object_phrase._target_kind`) used to refuse every "another target X" that had no source-excluding frame (only `other_creature[_you_control]` existed), so "put a +1/+1 counter on another target vampire you control", "another target cleric gains lifelink", "untap another target snow permanent", "another target attacking Knight", "another target nontoken artifact you control" stayed unclaimed. It now announces the plain kind and stamps `excludes_source` on the `choose_targets` params (`EffectRegistry.create` -> `targeting.mark_source_exclusion` -> `TargetSpec.exclude_source`, read by every frame's candidate loop). An "another" that follows an earlier target of the same ability (Hidden Strings, Toils of Night and Day, Tandem Takedown: also "different from that target", RULE 115.3) stays unclaimed (`ObjectPhrase.after_target`), because only the source exclusion is modelled. Version-masked full-pool spec diff vs 971: +26 MODELED (21 newly covered, 5 already hand-authored), 0 lost, 0 changed. Gains: Aeronaut Cavalry, Attended Healer, Burning-Yard Trainer, Earth Kingdom Protectors, Fang Guardian, Fervent Champion, Fire Nation Engineer, Intrepid Provisioner, Jade Bearer, Majestic Heliopterus, Ogre Errant, Overgrowth Elemental, Poison-Blade Mentor, Rime Tender, Sanguine Glorifier, Stromkirk Mentor, The Blackstaff of Waterdeep, Tributary Vaulter, Vinebred Brawler, Wiccan Rising Magician, Wintermoor Commander. Tests: `backend/tests/test_par285_another_target_filter.py` (parse, plus parser -> binder -> `legal_targets` on the real cards; the five behaviour tests fail with `mark_source_exclusion` made a no-op).
"973": PAR-285 milestone 4: "another target X" after an earlier target of the same ability (RULE 115.3, 109.5). Three shapes: (1) the `tap_or_untap` row takes "another" ("you may tap or untap another target permanent", Hidden Strings, Toils of Night and Day; Tideforce Elemental now reads as one `tap` with `excludes_source` instead of the older `seq` announce, same requirement); (2) `effect_body` verb pair "destroy|exile|tap|untap target A and [up to N] other|another target B" parses each half alone and stamps the second `distinct_from_others` (Relic Crush); (3) a later sentence with the subject "another target player" parses as "target player ..." and is stamped by `activation_clauses.stamp_distinct_target_player` for draw / gain_life / lose_life / create_token / discard / mill (Cybernetica Datasmith). `build_effects` copies the flag onto the `TargetSpec`, `requirements_with_targets` offers it to the client and bots. Version-masked full-pool spec diff vs 972: +4 MODELED (Cybernetica Datasmith, Hidden Strings, Relic Crush, Toils of Night and Day), 0 lost, 2 changed (Tideforce Elemental, equivalent; Fatestitcher is hand-authored, the catalogue entry wins). Tests: `backend/tests/test_par285_sequential_another_target.py` (3 distinctness tests fail with the binder's `distinct_from_others` copy disabled).
"974": PAR-285 milestone 5: the controller's own sacrifice of a qualified pool (RULE 701.17a, 109.5). (1) `edicts._SACRIFICE_CONTROLLER_POOL_RE`: "sacrifice a nontoken creature / a non-Demon creature / another creature or land / a noncreature artifact / an artifact or creature / a goblin / a legendary creature [other than ~]" reads the shared `edict_pool` vocabulary into a `sacrifice` (`selector: controller`, `object_filter`, `exclude_source` for "another" / "other than ~"; the registry factory and `SacrificeEffect` already consumed both). (2) `MAY_COST_THEN_CLAUSE` takes "sacrifice a <non-X | legendary | snow | tapped | untapped> <type>", so "you may sacrifice a nontoken creature. If you do, ..." is a `pay_cost_then` whose cost phrase `continuous.matches_permanent_word` evaluates. Version-masked full-pool spec diff vs 973: +17 MODELED (Alpine Guide, Altar of the Wretched, Archdemon of Unx, Demonic Taskmaster, Disciple of Bolas, Dredge, Feed the Pack, Horned Stoneseeker, Joo Dee, Korvold, Morkrut Necropod, Palani's Hatcher, Puppet Conjurer, Shisato, Targ Wrangler, Thalia and The Gitrog Monster, The Cabbage Merchant), 0 lost, 0 changed. Tests: `backend/tests/test_par285_sacrifice_qualified_pool.py` (both behaviour tests fail with the object-filter / nontoken wiring disabled).
"975": PAR-285 milestone 6: supertype / negated-type qualifiers in a library search's noun phrase (RULE 701.19a, 205.4): "search your library for a legendary creature card" / "a nonland card" / "a nonlegendary green creature card with mana value 3 or less". `search_control_attach._SEARCH_CRITERIA` gains a `quals` slot (legendary, nonlegendary, nonland/noncreature/nonartifact/nonenchantment) mapped onto `card_query`'s existing `all_types` / `nonlegendary` / `without_type` keys (merged with a subtype's `all_types`), so every search row sharing the criteria grammar takes it. +6 MODELED (Lifespinner, Thalia's Lancers, The Seriema, Time of Need, War of the Last Alliance, Woodland Bellower), 0 lost, 0 changed vs v974. Tests `test_par285_search_qualifier.py` (5 behaviour tests fail with the slot disabled).

"976": PAR-285 milestone 7: graveyard pick slots (RULE 115.1a, 110.5b, 406.2). (1) `_EXILE_GRAVEYARD_CARDS_MULTI_RE` takes the single-row scope words for the fixed-count form ("exile 2 target cards from an opponent's graveyard" / "up to 2 target legendary creature cards from your graveyard", `_MULTI_EXILE_SCOPE_WORD` -> `graveyard_target_kind`). (2) `_RETURN_FROM_GRAVEYARD_MULTI_RE` takes a trailing "tapped" (battlefield destination only; `ReturnFromGraveyardEffect.tapped`). (3) `_EXILE_TARGET_GRAVEYARD_RE` takes a single card-type word ("exile all creature cards from target player's graveyard" -> `exile_target_graveyard.card_type`, read as `Card.is_<type>`). +6 MODELED (5 newly covered: Deadeye Tracker, Lochmere Serpent, Necromancer's Covenant, Pull Through the Weft, Vengeful Regrowth; 1 already hand-authored: Crypt Incursion), 0 lost, 0 changed vs v975 (version-masked full-pool spec diff). Tests `test_par285_graveyard_multi_slots.py` (3 mutation groups fail with the slot disabled).
"977": PAR-285 milestone 8: the single-card graveyard pick's subtype slot (RULE 205.3, 110.5b). `_RETURN_FROM_GRAVEYARD_RE` and `_REANIMATE_UNDER_YOUR_CONTROL_RE` take "target <subtype> [type] card" / "<A> or <B> [type] card" (`_GRAVEYARD_SUBTYPE_SLOT`, validated against `SUBTYPES`; a noncreature subtype only with no type word): one subtype -> `TargetSpec.subtype`, two -> a `subtype_any` creature filter (both already consumed by the graveyard target branch). The reanimate row also reads "onto the battlefield tapped under your control" (Demon of Dark Schemes). `targeting` graveyard branch now matches the subtype as a whole word via `GameObject.has_subtype` (Changeling-aware) instead of a type-line substring. +37 MODELED (33 newly covered, 4 already hand-authored: Cid Freeflier Pilot, Morcant's Loyalist, Red XIII, Wort), 0 lost, 0 changed vs v976 (version-masked full-pool spec diff). Tests `test_par285_graveyard_subtype_pick.py` (5 + 2 behaviour tests fail with the subtype / tapped wiring disabled).
"978": PAR-285 milestone 9: the shared counted-target operand (`object_phrase._QUANTIFIER`/`_START`) takes the announced-X and unbounded counts ("destroy X target nonblack creatures", "tap X target nonland permanents", "exile X target attacking creatures", "destroy up to X target artifacts", "turn any number of target ... face down"; RULE 601.2c, 115.1a): `ObjectPhrase.count_selector` (``source_x_paid``) -> `choose_targets.count_selector` with `count` = `ANY_NUMBER_TARGET_CAP` and `optional`, the same announce-time slot every other X-count row writes (`TargetSpec.count_selector`, `targeting.resolved_count`). The pronoun rewrite also reads the singular "to their owner's hand" so "return 1 or 2 target attacking creatures to their owner's hand" composes. `where_x._rebind_announced_choose` rebinds the nested `choose_targets` count of that `seq[choose_targets, for_each]` shape to a ", where X is ..." selector (Vile Requiem: the source's verse counters).
"979": PAR-285 milestone 10: union / negation slots on two target grammars. (1) Graveyard pick type word "creature or land" (RULE 205.2a; `GRAVEYARD_TYPE_WORD` + `graveyard_target_kind` -> `creature_or_land`, an existing `_GRAVEYARD_TYPE_FILTERS` key). (2) `SPELL_TARGET`: "red or green spell" (`color_any`), "nonblue / nonartifact / non-Faerie spell" (`non_color` / `without_card_types` / `without_subtype`, RULE 105.2, 205.2a, 205.3) and "Aura" in the type list; the four new keys (`targeting.SPELL_FILTER_EXTRA_KEYS`) travel registry -> `CounterSpellEffect(spell_filter_extra)` -> `TargetSpec.spell_filter` -> `_spell_matches_filter`. Version-masked full-pool spec diff vs 978: +10 MODELED (all newly covered: Awaken the Honored Dead, Change the Equation, Faerie Trickery, Flashfreeze, Frazzle, Nullify, Precise Redaction, Pulse of Murasa, Revolutionary Rebuff, The Binding of the Titans), 0 lost, 1 changed (hand-authored Grapple with the Past: parser spec now `return_from_graveyard` pick instead of a generic action; the catalogue entry wins, behaviour unchanged). Tests `test_par285_union_negation_filters.py` (wiring-off runs fail the registry hop, the three filter keys, the Aura entry and the creature-or-land kind).
"980": PAR-285 milestone 11: stat-bound slots on a creature object filter. The shared target quality tail (`subgrammars._STAT_BOUND_TAIL`) gains (1) a measured bound, either stat and either direction: "with power/toughness less than / greater than [or equal to] the number of <count> you control | on ~ | in your hand/graveyard", "your life total", "your devotion to <colour>" (amount via `count_phrase.parse_amount_phrase`), read back as `stat_count_bound {stat, cmp, selector}`; (2) "with power or toughness N or less/greater" (either stat meets the bound) and "with total power and toughness N or less/greater" (their sum), read back as `min|max_power_or_toughness` / `min|max_total_power_toughness` (RULE 208.1). `combat.matches_object_filter` reads all five keys (the selector against the reference's controller, with the reference as count source; no reference or state fails closed), so the target offer, the resolution recheck and the mass `for_each` group (same tail through the count grammar) share one reader. An amount `parse_amount_phrase` cannot measure leaves the target unresolved. Version-masked full-pool spec diff vs 979: +8 MODELED (Blazing Hope, Cut Down, Legacy's Allure, Nightmare Unmaking, Repel Calamity, Temporary Insanity, Warping Wail, Zar Ojanen, Scion of Efrava), all newly covered (none hand-authored), 0 lost, 0 changed, 0 unmodeled reshaped. Tests `test_par285_stat_bound_slots.py` (with the creature-filter reads disabled, 9 of the 16 fail: every behaviour test of the count bound and of the joint bounds).
"981": PAR-285 milestone 12: stacked negations and designation / supertype negations on object filters. (1) A comma list of negations on a target ("target nonwhite, nonblack creature", `TARGET_ADJECTIVES`) and in the count/characteristic grammar stacks into one list-valued `without_color` / `without_subtype` / `without_card_type` (RULE 105.2, 205.2a; `STACKABLE_EXCLUSIONS`, `target_adjectives_filter`). (2) "nonsnow" (RULE 205.4g `without_snow`) in the characteristic grammar, so mass "all nonsnow creatures get -X/-X" and "target nonsnow land" resolve; "noncommander" (RULE 903.3) is `is_commander: False` instead of a creature subtype called "Commander" that excluded nothing; "nonblocking" (RULE 509.1) is `blocking: False` (`combat.matches_object_filter` now reads the negative); "non-outlaw" (RULE 205.3m) excludes the five collective types instead of a subtype "Outlaw" nobody has (Shoot the Sheriff was MODELED with a filter that excluded nothing); `scope_adjective` fails closed on a "non<word>" that is no subtype. (3) New row `cant_block_this_turn_adjective_group`: "<adjectives> creatures [you control / your opponents control] can't block this turn" -> `CantBlockEffect.filter`. Version-masked full-pool spec diff vs 980: +8 MODELED (Dead of Winter, Hallowed Ground, Power Word Kill, Ruthless Invasion, Seize the Soul, Subjugate the Hobbits, Unlikely Alliance, Victim of Night), all newly covered (none hand-authored), 0 lost, 8 changed (Bone Shredder, Expunge, Feast or Famine, Nekrataal, Shriekmaw, Terror: `without_color` "B" -> ["B"], same exclusion; Ritual of the Machine: comma list now reads as one creature-target row instead of a choose_targets sequence, same pool and exclusions; Shoot the Sheriff: filter now actually excludes outlaws, a bug fix), 0 unmodeled reshaped. Tests `test_par285_negation_lists.py` (reader / row mutations each fail 1-3 tests).
"982": PAR-285 milestone 13: a library search bounded by a measured mana value. New row `search_mv_measured`: "search your library for <criteria> with mana value less than or equal to / equal to <amount>, [reveal it,] put it <destination>, then shuffle" where the amount is a plain live count of the searcher's own things (`count_phrase.parse_amount_phrase`: "the number of <type> cards in your graveyard", "your devotion to <colour>", "the number of <kind> counters on ~", "your life total") -> `search` ``mana_value_from`` with the ``count_selector`` source and ``cmp`` ``le`` / ``eq`` (`SearchLibraryEffect._resolved_criteria`, evaluated when the search opens, RULE 701.19a). Cost-recorded referents (sacrificed / discarded card, MEC-145), payment records and arithmetic / distinct / aggregate amounts stay unclaimed; named and union finds keep their own rows; the literal `lands you control` row (Beseech the Queen) still matches first. Version-masked full-pool spec diff vs 981: +3 MODELED (Grim Servant, Mausoleum Secrets, Yisan, the Wanderer Bard), all newly covered (none hand-authored), 0 lost, 0 changed, 0 unmodeled reshaped. Tests `test_par285_measured_mv_search.py` (with `_resolved_criteria` ignoring the bound, all 4 behaviour tests fail).
"983": PAR-285 milestone 14: "other <subtype | attacking | blocking | modified> creatures [you control]" and "other <A> and <B>s you control" as a pump subject (RULE 109.5, 611.2c). `effect_rows.shared._GROUP` knew only "other creatures you control" / "other attacking creatures"; it now takes `other [a-z]+ creatures( you control)?` and the joined subtype list with "other", handing the phrase to the shared `parse_count_phrase` selector (`not_reference` excludes the source; it fails closed on an unknown word). Claims Faerie Noble, Phyrexian Driver, Orc General, Bolg, Qala, Marton Stromgald; full-pool spec diff vs 982: +6 MODELED, 0 lost, 0 changed. Tests: `test_par285_other_group_pumps.py`.
"984": PAR-285 milestone 15: "<adjective> permanents <scope>" and "attacking <quality> creatures you control" as a keyword grant / loss group subject (RULE 109.5, 611.2c, 613.1f). `effect_rows.shared._GROUP` gains `[a-z]+ permanents (you control|your opponents control)` and `attacking [a-z]+ creatures you control`, handed to the shared `parse_count_phrase` selector (fails closed on an unknown word). Claims Exterminatus ("nonland permanents your opponents control lose indestructible") and War Machine, Avenging Arsenal ("attacking modified creatures you control gain double strike"); Dora Milaje Elite's sacrifice ability now parses but the card stays UNMODELED on its named Vibranium token (PAR-297). Full-pool spec diff vs 983: +2 MODELED, 0 lost, 0 changed. Group R probed and stopped: "shares a color with it" / "same name as that creature" read the trigger subject, but mass destroy/tap/sacrifice resolve their group against the effect source (`life_sacrifice._mass_group_objects` -> `_group_objects(src=source)`), so a parser-only claim (Spreading Plague) would bind the wrong reference; it needs a trigger-subject reference on group effects. Tests: `test_par285_qualified_permanent_groups.py`.
"985": PAR-285 milestone 16: the graveyard pick's quality and mana-value-bound slots (RULE 115.1, 202.3, 205.4a, 105.2c, 107.3). Return and exile rows share `_GRAVEYARD_MANA_VALUE_SLOT` ("N or less", exact "N", "X" / "X or less", "less than or equal to ~'s power", the strict "less than ~'s power" = new `targeting.SOURCE_POWER_LESS_THAN_BOUND`), a `qual` slot ("legendary", "multicolored", "legendary or <subtype>" as `any_of`) and a single colour word on exile; `GRAVEYARD_TYPE_WORD` gains "instant" and "noncreature artifact" (`graveyard_instant` / new `graveyard_noncreature_artifact` kind); `ExileEffect` reads `exact_mana_value`; `legendary` no longer parses as a creature subtype on the exile row. Claims Abiding Grace, Arcane Proxy, Narset Enlightened Exile, Nashi Moon's Legacy, Nucklavee, Obscura Charm, Reborn Hope, Salvaging Station, Scrivener, Sequence Engine, The Mirari Conjecture, Toshiro Umezawa (+2 already hand-authored: Lazotep Quarry, Torrential Gearhulk); full-pool spec diff vs 984: +12 newly covered, 0 lost, 0 changed. Group D remainder carries riders (Kaervek lose-life, Lara Croft counter, Massimo grant, Nahiri / Tamiyo token copy, The Animus copy-from-exile, loyalty bound). Tests: `test_par285_graveyard_quality_bound.py`.
"986": PAR-285 milestone 17 (last): three class-(i) groups. (G) New row `exile_creatures_battlefield_or_graveyard`: "exile up to N | X other target creature(s) from the battlefield and/or creature card(s) from a graveyard" over the new `creature_or_any_graveyard_creature` target kind (RULE 115.1), and `linked_pool_return_specs` reads the companion "return the exiled cards to their owners' hands" / "put the exiled cards onto the battlefield under their owners' control" as `return_all_exiled_with` (RULE 607.2a); "whenever ~ trains" is the new `TRAINS` trigger head, and the Training keyword (RULE 702.149a, recognition-only until now) is a real triggered ability (`_kw_training` + `trained_event`). Disguise / morph {X} turn-face-up costs take an announced X (`turn_face_up(x=)`, `x_paid`) (Angel of Serenity, Aurelia's Vindicator, Savior of Ollenbock). (E) A qualified "sacrifice a <permanent>" additional cast cost reads the shared `sacrifice_clause` grammar ("legendary creature", "nonland permanent", new tail "with power N or greater" = `power>=N`, "modified creature"), validated by `sacrifice_clause.is_permanent_word`; "if the modified creature was sacrificed" is `sacrificed_cost_is` over a new RULE 700.9 `modified` word (Lethal Throwdown; Fatal Grudge, Ultimate Nullification, Savage Order, Louisoix's Sacrifice and Nahiri's Sacrifice keep a second open clause). (C) New row `time_counters` and effect `time_counters` ("remove/put N time counters on target permanent [with a time counter on it] or suspended card", mass "each permanent and each suspended card"; new target kinds `permanent_or_suspended_card` / `permanent_with_time_counter_or_suspended_card`, `game/suspended_cards.py`) (Shivan Sand-Mage, Timebender, Timecrafting, Dust of Moments).
"987": PAR-286 milestone 1: activation heads that name an actor or a keyword (`catalogue/event_heads._activation_head`). "whenever a player | an opponent activates an ability that isn't a mana ability" / "an opponent activates a loyalty ability" (a `player`-subject condition on the activating player, RULE 602.2), "whenever you activate a boast ability" / "an eternalize or embalm ability" (new `ACTIVATED_ABILITY.ability_keyword` field from `ActivationCost.ability_keyword`, Embalm/Eternalize now label theirs; trigger filter key `ability_keyword` / `ability_keyword_in`, read by `binding.core`'s filter predicate), and "whenever you activate an ability of a creature | an Elemental | a Sarkhan planeswalker" (no "that isn't a mana ability", so the head watches `ACTIVATED_ABILITY` and `MANA_ABILITY_ACTIVATED`, RULE 605.1a). Engine: the per-event siblings of a list-valued trigger event now share one "triggers only once each turn" state (`TriggeredAbility.limit_group`), so Elrond draws once per turn rather than once per event kind. "you activate an outlast ability" stays unclaimed (no engine ability behind it). Gains: Burning-Tree Shaman, Gideon the Oathless, Frenzied Raider, Vizier of the Anointed, Sarkhan's Whelp, Ceaseless Searblades, Elrond, Moon-Reader (+7; Flamescroll Celebrant also parses, hand-authored). 0 lost, 0 changed MODELED (version-masked full-pool spec diff vs 986). Tests: `backend/tests/test_par286_activation_heads.py`.
"988": PAR-286 milestone 2: attack heads that name what is attacked (`object_trigger_head._ATTACK_DEFENDER_TAILS`): "attacks a battle" (the ATTACKS event's `defender_kind`), "attacks the player with the most life or tied for most life" (`attacked_player_has_most_life`, the Dethrone gate, now also for an equipped / attached subject) and "attacks the monarch" (new `attacked_player_is_monarch` trigger predicate in `binding.core`, RULE 724.1 / 506.2: the defending player is the monarch). `gate._THAT_PLAYER_HEAD_RE` accepts the monarch head as the antecedent of "that player". `object_phrase` reads a trailing "that player controls" as a controller scope (`THAT_PLAYER_CONTROLLER`) so "destroy target tapped nonland permanent that player controls" composes through `choose_targets`; the `permanent_` / `nonland_permanent_that_player_controls` frames now apply the quality filter. `create_token` gains `attacks_event_player` for "tapped and attacking that player" (RULE 508.4: the token attacks the attack event's defending player, Seraphic Greatsword). `gate._EVENT_ONLY_THAT_PLAYER_KINDS` keeps those pools to heads that name the event's player. Newly modeled: Thrashing Frontliner, War-Trained Slasher, The Spear of Bashenga, Seraphic Greatsword.
"989": PAR-286 milestone 3: "whenever that creature <event> this turn" after a clause that chose the creature, widened from dies / leaves to attacks ("attacks the monarch" too), becomes blocked and deals combat damage to a player (or planeswalker) (`keyword_and_trigger_conditions.THAT_CREATURE_SUBJECT_RE`, RULE 603.7a/c). The trigger stays bound to the spell, so `segment_forms.aim_at_linked_creature` points an untargeted pump at the firing creature (`pump.trigger_subject`) and reads "for each creature blocking it" off the BECOMES_BLOCKED event's `blocker_count` instead of the spell's own blockers. Engine: `TurnScopedTrigger.ends_when_object_moves` (set by `CreateTurnTriggerEffect` for ATTACKS / BECOMES_BLOCKED / DAMAGE heads over a chosen object, `LINKED_OBJECT_STAY_EVENTS`) drops the trigger once the chosen object changed zones (RULE 400.7), checked before the event is read. Newly covered: Okoye Mighty and Adored, Barreling Attack, Hunter's Insight. Probed and left open: Captain Howler (the "discarded this way" window over a player-event head does not join the second sentence), Glyph of Life ("is dealt damage by an attacking creature" head), Vivien's Stampede (next-main-phase step plus a per-player draw count), Sapphire Charm (targeted delayed draw), Maeve (not in the cache). Tests: `test_par286_that_creature_heads.py`.
"990": PAR-286 milestone 4: the activation cost "Put a card an opponent owns from exile into that player's graveyard" (devoid Eldrazi cost; `cost_text._PUT_OPPONENT_EXILE_TO_GRAVEYARD_RE`, `ActivationCost.put_opponent_exile_to_graveyard`, RULE 406 / 118.3 / 602.2b). Payable only with an eligible card in an opponent's exile zone (`ActivationMixin._opponent_exile_pool`); paying moves it to its owner's graveyard (`_move_to_graveyard`). Newly covered: Cryptic Cruiser, Oracle of Dust, Void Attendant. Probed and left open: Chandra's Regulator ("a mountain card or a red card" discard filter mixes a subtype and a colour), Jhoira of the Ghitu / Corpseweft / Araumi (typed-hand or counted graveyard exile whose body reads the exiled cards), Bad Ass ("growl" is an Un-set cost). Tests: `test_par286_opponent_exile_cost.py`.
"991": PAR-286 milestone 5: "whenever an instant or sorcery spell | a spell you control deals damage [to <recipient>]" (RULE 120.3 / 609.7a). `object_trigger_head._SPELL_SOURCE_SUBJECT` makes the resolving spell the damage source: a `group` subject scoped to the controller plus the existing binder predicate `requires_source_instant_or_sorcery` (the DAMAGE event's `source_is_instant_or_sorcery`). Closes Blaze Commando, Satyr Firedancer, Flame Channeler. Unscoped ("an instant or sorcery spell deals damage") and colour-qualified spells stay unclaimed.
"992": PAR-286 milestone 6: three small head clusters on existing events. (a) "whenever you gain or lose life [during your turn]" (`player_event_head._COMPOUND_VERBS`, now also with a phase tail): `LIFE_GAINED` + `LIFE_LOST` siblings share M1's `limit_group` once-per-turn state (Moonstone Harbinger, Wax-Wane Witness). (b) "enchanted/fortified <permanent> becomes tapped" (`fortified land` joins `ATTACHED_SUBJECT_RE` / `_ATTACHED_SUBJECT`, RULE 301.6) and an attached-subject trigger's "that creature's / its controller" body now reads the firing host's controller through the group-controller path (`effect_rows.shared.match_clause_reading`, RULE 303.4m / 109.5): Insolence, Lust for War, Psychic Venom, Relic Putrescence, Darksteel Garrison; Impending Doom (dies head) gains the same body. (c) "whenever a permanent you control transforms [into a|an <object phrase>]" (`object_trigger_head._parse_transforms_head`): `TRANSFORMED` fires after the flip, so the phrase is an ordinary filter on the live new face (Cult of the Waxing Moon, Norn's Inquisitor). (d) "1 or more <phrase> become tapped" batch (`_PLURAL_VERBS`): `TAPPED` joins `GameState.BATCHED_EVENT_TYPES`, and the attack declaration and the mass `TapEffect` tap their group inside one `simultaneous()` scope (RULE 508.1f / 603.2c); Deeproot Pilgrimage. Version-masked full-pool spec diff vs 991: +11 MODELED newly covered (Cult of the Waxing Moon, Darksteel Garrison, Deeproot Pilgrimage, Impending Doom, Insolence, Lust for War, Moonstone Harbinger, Norn's Inquisitor, Psychic Venom, Relic Putrescence, Wax-Wane Witness), 0 hand-authored, 0 lost, 0 changed. Left open: Powerleech / Haunting Wind / Artifact Possession (second head "a player activates an artifact's ability without {T} in its cost"), Royal Decree (a list of unlike subjects), Rhoda (needs "isn't being declared as an attacker"), Captain America (first time each creature), Corruption of Towashi ("enters transformed"), Curse of Leeches ("as ~ transforms"). Tests: `test_par286_tap_life_transform_heads.py`.
"993": PAR-286 milestone 7: two head clusters plus one reflexive widening. (a) "When you discard this card, <effect>" (`SELF_DISCARD_TRIGGER_RE`, `line_self_discard`; RULE 701.9 / 603.1): a self-subject `DISCARD_CARD` ability without the opponent-caused flag, found by `_collect_discarded_triggers` in the graveyard the card just landed in; "When ~ dies and when you discard this card" splits into a dies and a discard trigger (`_SPLIT_HEAD_ROWS`). (b) "Whenever a creature [you control] dealt damage this way dies this turn" (`DEALT_DAMAGE_THIS_WAY_SUBJECT_RE`, RULE 603.7c): `create_turn_trigger.damaged_this_way` freezes `GameContext.damaged_this_way` into `TurnScopedTrigger.dealt_damage_visits` (instance id -> battlefield visit, RULE 400.7) and `_collect_turn_scoped_triggers` lets only a `DIES` of one of those visits through. (c) "When you do, ... target X and it gains ..." (`_PAYOFF_OWN_TARGET_PRONOUN_RE`): "it" after the payoff's own target is not the antecedent's object, so the reflexive-pronoun guard exempts that exact join (Sigil of Myrkul). Version-masked full-pool spec diff vs 992: +6 newly covered (Bartered Cow, Ghired's Belligerence, Reckless Blaze, Sigil of Myrkul, Skeletonize, Titanbones Towering Heart), +1 already hand-authored card now also parser-MODELED (Edgar's Awakening), 0 lost, 0 changed. Skipped: plotted heads (the engine has no plot special action, only Aven Interrupter's designation), role tokens (Merry Bards, Spellbook Vendor, Curse of the Werefox), reflexive payoffs naming the antecedent's object (Elektra, Back for More, Novel Nunchaku, Windmill Slam, Foray of Orcs). Tests: `test_par286_discard_damaged_dies_heads.py`.
"994": PAR-286 milestone 8: reflexive "When you do" payoffs that name the antecedent's object (RULE 603.12 / 608.2h / 400.7). `ReflexiveTriggerEffect.carry_referent` ("created") hands what the antecedent made, returned or amassed (`GameContext.created_objects`; `AmassEffect` now also lists an existing Army it found) to `enqueue_reflexive_trigger(carried_objects=...)`, which puts `CarriedAntecedentEffect` first in the fresh trigger: it seeds `GameContext.previous_targets` (the referent every "it" / "that creature" reader already uses) with the objects still in the zone visit they were carried in, so a referent that left play acts on nothing. Parser: `_action_when_you_do` claims a payoff whose first sentence names the antecedent ("it", "the amassed Army's power" read as "that creature's power") only after a create_token / amass / return_from_graveyard antecedent, parsed under the previous-subject reading and required to actually leave a `previous_target` marker; a targeted return / attach antecedent may now announce its own target (Back for More, Novel Nunchaku). Any other antecedent with a pronoun payoff stays unclaimed. See the full-pool diff in the ticket report. Skipped: Grishnakh (target power capped by the amassed Army), Elektra ("you may have it deal 2 damage to you"), "that many / that much" amounts (Yotia Declares War, Miasma Demon, Swashbuckler Extraordinaire), sacrificed / discarded / exiled-card characteristics with riders (Bolg, Surtland Flinger, Minsc and Boo, Mount Velus Manticore, Venom). Last-known information of a carried object that has left play (RULE 608.2h) is not kept: such a payoff does nothing. Tests: `test_par286_carried_antecedent.py`.
"995": PAR-286 milestone 9: (a) last-known information for a carried antecedent (RULE 608.2h / 113.7a / 400.7): `CarriedAntecedentEffect` now seeds the departed visit's snapshot (`GameState.zone_visit_sources`, taken as it left the battlefield) when the carried object has since changed zones, so Windmill Slam / Foray of Orcs still deal damage equal to the token's / Army's last-known power, while Back for More's fight (RULE 701.14b) with a creature that is gone still does nothing; supersedes M8's "does nothing". (b) New row `any_number_when_you_do`: "[you may] <tap | sacrifice | discard | exile> any number of / one or more <pool>[ from your graveyard]. When you do, <payoff reading that many | that much | -X/-X where X is the number of cards <verb>ed this way>" over the existing MEC-103 mechanism (`choose_objects.then_that_many.trigger`, count bound to the "x" sentinel as the reflexive trigger is made; a "up to that many target" payoff binds `target_count`). Version-masked full-pool spec diff vs 994: +4 newly covered (Miasma Demon, Specter of Mortality, Swashbuckler Extraordinaire, Yotia Declares War), +1 hand-authored card also parser-MODELED (Loamcrafter Faun), 0 lost, 0 changed. Skipped: Resplendent Marshal (payoff filter "shares a creature type with the exiled card"). Known limit: the trigger's own "you may" asks first, then the pick may be declined again. Tests: `test_par286_picked_count_payoff.py`, `test_par286_carried_antecedent.py`.
"996": PAR-286 milestone 10: class-(i) head and cost bundle. (a) Keyword-action events the engine now fires and the heads read: `EVOLVES` (`EvolvedEventEffect`, RULE 702.100b), `CONNIVES` (`ConnivedEventEffect` as the chosen discard's `then_specs` tail or at once without a hand, RULE 701.50e/f), `BECAME_SADDLED` (`BecomeSaddledEffect`, RULE 702.171b), and `RENOWNED` now carries `controller_id` / `object_types` for group heads; heads "~ evolves", "a creature you control connives / becomes renowned", "~ becomes saddled [for the first time each turn]" in both head tables (Renegade Krasis, Iron Monger, Valeron Wardens, Stubborn Burrowfiend). Enlist has no engine action (class iv). (b) "you play a card" = `LAND_PLAYED` + `SPELL_CAST` (Null Profusion, Recycle, Juju Bubble), "play a land from exile or cast a spell from exile" = the same pair filtered on ``from_exile`` (Pia Nalaar). (c) State triggers "when an opponent controls a creature with power N or greater / has N or less life / a player has no cards in hand, if ~ is an enchantment, it becomes ..." (new `any_player_cards_in_hand_at_most` condition, `_STATE_OPENING` widened, the state trigger's intervening "~ is an enchantment" is a trigger-time `active_if`, a state trigger's bare "it" is the source) plus "an opponent plays a nonbasic land" (`played_land_basic_status`) (Hidden Herd, Hidden Predators, Lurking Jackals, Veiled Crocodile). (d) Tap cost "tap N untapped <white and/or blue | attacking> <type> you control [named ~]" and the printed "Tapped four untapped Humans" (`anycolor:` / `attacking` / `named:~` permanent words) (Sky Hussar, Templar Knight, The Cookout Creator). (e) Short first-name self reference as a trigger subject for a comma-less legendary (`normalize._fold_first_name_trigger_subject`: Elanor Gardner, Tarkiran Towelsbane, Hurska Sweet-Tooth). (f) Die heads: "you roll your third die each turn" (`GameState.dice_rolled_this_turn`), "you roll a natural 20", "a 6 is rolled on a 6-sided die" (Resolute Veggiesaur, Critical Hit, Chicken a la King).
"997": PAR-286 milestone 11: linked, delayed-step and qualified cast / counter heads. (a) "whenever that creature <verb> this turn" widened to "attacks 1 of your opponents", "attacks the monarch", "dies under your control" and "is dealt damage by an attacking creature" (`DAMAGE` now carries `source_is_attacking`; the `self` subject honours `controller` / `attacks_opponent` / `attacks_you`), and a trailing "with flying" qualifier on "dealt damage by a creature with flying this turn" (Maeve, Desperate Measures, Glyph of Life, Trophy Hunter); the Howler discard window ("each card discarded this way", `batch_discard_this_way`, `announces_creature_target` reads through `bind`). (b) Delayed-step lines "At the beginning of combat this turn / the next main phase this turn / that turn's end step" (`min_turn_offset` 1 for an extra turn, RULE 603.7) and "the monarch's <step>" phase relation (Intervention of Keranos, Vivien's Stampede, Last Chance, Warrior's Oath, Archivist of Gondor). (c) Qualified cast / counter heads: "a noncreature spell or a dragon spell" unions, "white or blue instant or sorcery", multiword unions ("a Phyrexian creature or artifact creature spell"), "that has the same name as a card in your graveyard", "during your main phase", "a player kicks a spell", "you copy an instant spell", "a spell you cast is countered" / "you counter a spell" (`countered_spell_is_yours`, `during_main_phase`) (Brimaz, Mindsparker, Runescale Stormbrood, Pyromancer Ascension, Dovin's Acuity, Lullmage Mentor, Multani's Presence, Kalamax, Saproling Infestation). Skipped (class ii): seven cards that need a new primitive. (d) Fail-closed guard in `bound_for_each_amount`: a typed "<verb>ed this way" amount whose own scaled effect is that pool's producer stays unclaimed (RULE 608.2c); without it the new delayed-step row completed Foggy Swamp Visions with a bind measuring the pool its own exile fills (hand-authored, so the card stays authored). (e) `splits_inside_gated_sentence` no longer exempts a gated "instead" sentence (RULE 608.2c, 614.6): when `instead_override_specs` declines the whole sentence, a connector cut inside it gated only the first clause and left the rest unconditional (Kamahl's Sledge would have hit the controller at any graveyard size; Careful Consideration, claimed since an earlier milestone, drew 4 and then discarded 2 unconditionally). Both stay unclaimed. Final M11 claim delta vs v996 (full-pool spec diff): +28 newly MODELED parser-side (19 named + 7 incidental + Baral and Final Fortune, which are also hand-authored), 1 lost (Careful Consideration, a wrong claim), 6 specs of already-MODELED cards changed (Flame On!, Infuse with the Elements, Ajani Valiant Protector, Halana and Alena, Ovika, Rionya). Foggy Swamp Visions and Kamahl's Sledge are not claimed.
"998": PAR-287 milestone 1: a SPELL_CAST-triggered body that acts on "that spell" (the cast event's spell) chains ordered steps in `trigger_heads._counter_triggering_spell_effects`: `counter that spell`, bare `copy that spell` (RULE 707.10c: same targets; the "you may choose new targets" form keeps its older row) and the source's own `sacrifice ~` ("sacrifice ~ and counter that spell", "counter that spell and sacrifice ~"), only under a real SPELL_CAST event (not the SPELL_COPIED sibling head). Claim delta vs v997 (full-pool spec diff): +4 newly MODELED (Hesitation, Lunar Force, Double Down, Case of the Shifting Visage) and 1 hand-authored card now also MODELED (Reflections of Littjara), 0 lost, 0 specs of already-MODELED cards changed.
"999": PAR-287 milestone 2: "that creature" / "that player" under a damage head names the damaged object (RULE 120.3 / 603.7c / 400.7). (a) `line_rows_abilities.recipient_body`: under a composed `DAMAGE` head with a `self` or `attached_permanent` subject aimed at creatures ("whenever ~ / equipped creature deals [combat] damage to a creature"), a body whose first sentence names "that creature" and never names "~" is read under the previous-subject reading after the legacy reading declines, behind a `trigger_subject_referent` seeded from the event's `target_id` (zone-visit checked, so a creature that died or left is not acted on). Mercurial Kite, Queen of Ice (tap + "that creature / it doesn't untap during its controller's next untap step"), Obelisk Spider (-1/-1 counter), Sword of Kaldra (exile). Group subjects stay out (dealer and recipient are both creatures). (b) `look_at_hand {damaged_player}` (`LookAtHandEffect`, `effect_conditions` `damaged_player`) for "look at that player's hand" under "deals combat damage to a player" (Walker of Secret Ways). Skipped: Neko-Te (duration "for as long as ~ remains on the battlefield" has no engine primitive), Crimson Honor Guard / Furnace Punisher ("unless they control ..." on an each-player step), The Fall of Kroog (target opponent), the rest of the `that creature` cluster is not under a damage head. Version-masked full-pool spec diff vs 998: +5 newly MODELED (Mercurial Kite, Queen of Ice, Obelisk Spider, Sword of Kaldra, Walker of Secret Ways), 0 hand-authored, 0 lost, 0 changed. Tests: `test_par287_damage_recipient_referents.py`.
"1000": PAR-287 milestone 3: damage-party referents corrected, plus five referent heads. (A) RULE 120.3: (1) a group "<dealer> deals [combat] damage to a <recipient>" head's "that creature / that planeswalker" is the recipient when the noun is the head's recipient noun (`pronoun_stamping.group_damage_referent_party` / `stamp_group_recipient`: the group sentinel is re-keyed to the event's `target_id`); a noun both parties share ("a creature you control ... to a creature ... that creature") is refused, a dealer noun (Liliana's Talent) keeps the dealer reading. Corrected: Toxin Sliver (destroyed the Sliver, now the damaged creature), Zagras, Thief of Heartbeats and Hooded Blightfang (destroyed the dealer, now the damaged planeswalker). (2) "that player" under an equipped / enchanted creature's damage-to-a-player head is the damaged player, not the host's controller (`retarget_that_player_to_damaged` also swaps the attached-controller operand; a mill's previous-clause controller selector becomes `MillEffect.selector="event_damaged_player"`): corrected Elder Mastery and Specter's Shroud (the controller discarded), Sword of Body and Mind (the mill read an empty referent and did nothing); Neko-Te's claim fixed (still UNMODELED: its no-untap duration has no primitive). (B) Nullstone Gargoyle: "the first noncreature spell of a turn is cast" counts every player's spells (`nth_spell_counts_all_players`, `FIRST_SPELL_OF_TURN_CAST_RE`). Decree of Silence: "counter that spell and put a <kind> counter on ~. If there are N or more ... sacrifice it" (`_counter_then_source_bookkeeping`). Volo, Guide to Monsters: spell tail "that doesn't share a creature type with a creature you control or a creature card in your graveyard" (`spell_shares_no_creature_type_with_yours`, changeling-aware via `has_subtype`). "that many": `sacrifice x <pool>` controller row (Phyrexian Negator / Totem) and several "that many" steps in one body bound step by step (Varina, Lich Queen; `bind_each_that_many_step`). Skipped: Common Courtesy (a table-talk "asking your permission" condition, not a game event), Font of Agonies (no pay-life event), Bioessence Hydra / Lonis Genetics Expert / Last Stand (event or back-reference primitives), a global "discard X cards" row (misbinds Felothar's "cards equal to its power"). Version-masked full-pool spec diff vs 999: +6 newly MODELED (Decree of Silence, Nullstone Gargoyle, Phyrexian Negator, Phyrexian Totem, Varina, Volo), 0 hand-authored, 0 lost, 6 corrected (Toxin Sliver, Zagras, Hooded Blightfang, Elder Mastery, Specter's Shroud, Sword of Body and Mind), Neko-Te UNMODELED reshaped. Tests: `test_par287_damage_party_referents.py`, `test_par287_referent_heads_m3.py`.
"1001": PAR-287 milestone 4: a bounded "discards X cards" row, "if you can't", "its controller gains control of ~", "for each of those creatures" and a source-animation "it". (A) RULE 107.3 / 701.8: the `discard` row takes the literal X (`COUNT_X`, `count_or_x_of`): "target player discards X cards [at random]" reads the announced {X} (Mind Twist, Mind Shatter, Greel's activation) and a trailing "where X is ..." binds the count (Mind Burst "1 plus the number of cards named ~ in all graveyards", Arcane Omens' converge count, Cabal Shrine's same-name graveyard count under the cast trigger's player); the discarding player chooses unless the card says random. Tormented Thoughts now claims through the same row. (B) RULE 608.2h: Felothar the Steadfast's "discard cards equal to its power" after "draw cards equal to the sacrificed creature's toughness" names the sacrificed creature (`effect_body.name_sacrificed_object_pronoun` rewrites a later "equal to its <stat>" once the body named "the sacrificed <noun>'s <stat>"); before, a global discard row would have read Felothar's own power. (C) RULE 608.2c: "<action>. If you can't, <effect>." (`action_if_you_cant`, Egon, God of Death): a `seq` whose `if_you_do_from` sits at the end of the list with only `else_effects` (`SeqEffect` accepts an empty payoff when an else branch exists); the else branch runs when the action could not be performed (`antecedent_impossible`) or changed nothing. (D) RULE 608.2h: "its controller gains control of ~" after an exile antecedent (`gain_control_by_source` with `recipient="previous_subject_controller"`, Act of Authority); the new recipient reads the antecedent's controller (never the owner, never the "next opponent" the plain recipient picks). (E) RULE 608.2c: "you gain 1 life for each of those creatures" (Bounding Felidar) is the new amount `counter_recipients_since_mark` (distinct creatures with a COUNTER event since the `mark_event_log` window, which `open_this_way_window` opens in front of the `add_counters` step; `gate._this_way_window_ok` refuses it without a window). (F) A source-only "~ becomes a ... creature until end of turn" keeps "it" meaning the source for the next sentence (`referents.animates_source`): Gideon, Ally of Zendikar and Gideon, Martial Paragon claim "prevent all damage that would be dealt to it this turn". Skipped: Bioessence Hydra / Lonis Genetics Expert (counter-put events), Font of Agonies (no pay-life event), Last Stand (a single "draw for each, then discard that many" card), Great Oak Guardian / Trystan's Command ("untap them" after a target player's group needs the same player shared across two group steps). (G) A nested `seq` body (the "if you can't" / "if you do" node) keeps the parent's "milled this way" pool (`_apply_effects_partitioned(milled_objects=...)`), so Patient Naturalist's "put a land card from among the milled cards into your hand. If you can't, create a Treasure" reads the milled cards. Version-masked full-pool spec diff vs 1000: +20 newly MODELED (the 13 targets plus Contested War Zone, Inventive Iteration, Momentous Fall, Patient Naturalist, Roots of Wisdom, Temp of the Damned, Temporal Conqueror, which the same rows claim), 0 lost, 0 changed. Tests: `test_par287_m4_referents.py`.
"1002": PAR-287 milestone 5: five referent shapes, the Advocate cycle, a gated payment pair and "that opponent". (A) RULE 122.6 / 603.2c: "that many" under a counters-put head is the placement's own count (`pronoun_stamping.HEAD_COUNT_AMOUNTS["COUNTER"]`, the `COUNTER` event's ``amount``, bound through the same X path the damage and batch heads use): Bioessence Hydra ("put that many +1/+1 counters on ~" under "1 or more loyalty counters are put on planeswalkers you control") and Lonis, Genetics Expert ("investigate that many times"); Simic Ascendancy's parse is now claimed too (the hand-authored entry still wins). No new event: `RulesEngine.add_counters` already fires `COUNTER` with ``amount``. (B) RULE 608.2c / 115: "creatures target player controls get +2/+2 until end of turn. Untap them." (Great Oak Guardian, Trystan's Command's last mode): a target-player group pump is now a group the next clause can name (`referents._BARE_PUMP_PARAMS` accepts ``group_player``), and `PumpEffect` hands that clause the player-scoped group (`previous_selector = {scoped_selector, controller_id}`, `TapEffect`'s own idiom), so "untap them" untaps the chosen player's creatures and the pump skips the unscoped replay (`core._apply_effects_partitioned`). (C) RULE 701.17: a mill moves library cards only, so it is referent-transparent (`activation_clauses.REFERENT_TRANSPARENT_TYPES`): "Choose target creature. Mill four cards, then that creature gets -1/-1 for each land card in your graveyard" (Drown in Filth), the counter twin Grave Strength, and Glacial Grasp ("Its controller mills two cards. That creature doesn't untap ..."). The count is read after the mill. (D) "+0/+X" is an X pump row of its own (`pump_x_toughness_only`, the twin of `+X/+0`), so "That creature gets +0/+X ..., where X is its mana value" binds to the creature an earlier clause chose (Subdue, Kry Shield) and Kitsune Loreweaver's self pump is claimed. (E) RULE 400.3: "return [N] target card(s) from an opponent's graveyard to their hand" (`tap_return_zones._THEIR_HAND`): a card goes to its owner's hand, and the owner of a card in an opponent's graveyard is that opponent, so "their hand" is read only for that scope (single and multi-target rows): Forcemage, Nullmage, Pulsemage and Spurnmage Advocate. (F) RULE 608.2c / 117.3: "If C, you may <cost>. If you do, <effect>." (`effect_body` sentence loop, `GATED_MAY_PAY_RE` + `IF_YOU_DO_SENTENCE_RE`): the pair is read as one gated `pay_cost_then` / `optional ... if_you_do_from` instead of leaving the second sentence without its antecedent: Take Out the Trash (Raccoon gate), Chandra's Defeat (Chandra-planeswalker gate), Taborax, Hope's Demise (Cleric gate, "you may draw a card. If you do, you lose 1 life"), and Ral, Monsoon Mage's parse (hand-authored). (G) RULE 120.3 / 603.7c: "that opponent" under a "deals damage to an opponent" head reads as "that player", the damaged player (`line_rows_abilities.THAT_OPPONENT_RE`): Zhang Liao, Hero of Hefei and Fungal Shambler ("you draw a card and that opponent discards a card"). Skipped: Abigale, Eloquent First-Year (a counter list on "that creature" parses, but `continuous` strips keyword counters from any object that loses all abilities regardless of timestamp, so the three keyword counters it puts after "loses all abilities" would do nothing; needs layer-6 timestamps on counters), Laquatus's Champion / Soul Scourge (the leaves-the-battlefield trigger names the enters trigger's target player: no linked-target primitive), Trystan's Command's "destroy target creature or enchantment" is the shared two-type union read as any permanent (`subgrammars` N-way row, a documented simplification older than this ticket). Version-masked full-pool spec diff vs 1001: +21 newly MODELED (Bioessence Hydra, Lonis, Great Oak Guardian, Trystan's Command, Drown in Filth, Grave Strength, Glacial Grasp, Subdue, Kry Shield, Kitsune Loreweaver, the four Advocates, Take Out the Trash, Chandra's Defeat, Taborax, Zhang Liao, Fungal Shambler; Simic Ascendancy and Ral, Monsoon Mage were already hand-authored), 0 lost, 0 changed. Tests: `test_par287_m5_referents.py`.
"1003": PAR-288 (P1-F small modifiers), RULE 706 / 614.6 / 608.2c / 115.1a. (A) "at random": the new row `return_from_graveyard_at_random` ("return a / N `<type>` card[s] at random from your graveyard to your hand / the battlefield") emits the existing `return_from_graveyard` effect in its `at_random` mode, which draws with the engine RNG (`random_choice`, no player pick, no pending choice) from the controller's graveyard only: Charmbreaker Devils, Exalted Flamer of Tzeentch, Ghoulraiser, Haunted Fengraf, Surreal Memoir, Viconia, Drow Apostate, Woodland Sleuth and Make a Wish; Moldgraf Monstrosity's parse now matches its hand-authored spec. (B) "instead": `instead_override_specs` reads a gate on the announced target ("that creature has a +1/+1 counter on it", "that permanent is black", "that creature is attacking": `_target_state_condition` through the shared referent grammar, scoped `of: target`), spells the replacement's object pronoun as the base's own target phrase including its qualifiers ("put 2 +1/+1 counters on it", "exile it", "target attacking creature", "creature defending player controls"), treats an Aura's host ("enchanted creature gets ...") as an unannounced target (`_UNANNOUNCED_TARGET_KINDS`), and scopes a bare "it" state gate to the one announced target (`_scope_pronoun_state_to_target`; previously it read the resolving spell): Bring Low, Burning Hands, Divine Smite, Elder Cathar, Grey Knight Paragon, Purifying Dragon, Sweep Away (the optional library placement falls back to the printed bounce), Will of the All-Hunter, Erebos's Emissary, Everflame Eidolon. Engine: a bestowed object is an Aura (`continuous.BESTOWED_AURA_SUBTYPE`, RULE 702.103b), so "if this permanent is an Aura" holds. Already-MODELED Flare of Faith changes from a Human gate on the spell (never true) to the target. (C) "up to one": `put up to one target card from a graveyard / your graveyard on the bottom of its owner's / your library` (`optional`: Swiftgear Drake, Conjurer's Bauble) and the mana-value slot on "put up to 1 target `<type>` card with mana value N or less from a graveyard onto the battlefield under its owner's control" (Bilbo, Unexpected Adventurer). Claim delta vs v1002 (full-pool spec diff, version-masked): +21 newly MODELED, +1 already authored (Moldgraf Monstrosity), 0 lost, 1 changed (Flare of Faith).
"1004": PAR-289 milestone 1 (P2 continuous statics), RULE 613 / 604.1 / 303.4 / 305.7 / 205.1a. (A) The "Descend 4 | 8 —" ability-word label (RULE 207.2c) is stripped in `normalize`, leaving the plain "as long as there are N or more permanent cards in your graveyard" static or intervening-if. (B) Condition phrases onto kinds the engine already evaluates: "you've completed a dungeon" (`completed_dungeon`), "it entered this turn" (`entered_this_turn`), "an opponent is poisoned" (`opponent_poison_at_least`), "no opponent controls a/an <X>" (`not` over the per-opponent `opponent_count`), "any player controls a/an <X>" (`any` of the controller's and an opponent's count), "a(n) <X> card is in your graveyard" and "a(n) <X> card and a(n) <Y> card are in your graveyard" (`control_count` over the graveyard), and "another <X> entered / [you had] another <X> enter the battlefield under your control this turn" (`event_this_turn` with `other: true`, which never counts the source's own entering; `history_phrase._object_event`). (C) Host pronoun fix, RULE 303.4: "it" in an Aura/Equipment's "as long as it's <creature type|colour|card type>" reads the host (`of: attached`), never the Aura; any other host pronoun phrase now fails the whole clause closed (before, "as long as it's a Human" tested the Aura). (D) New row `conditional_otherwise` for "<static> as long as <cond>. Otherwise, <static>." (Bonds of Faith, Serra's and Phyrexian Boon, Nyx Infusion, Gift of Fangs, Clutch of Undeath, Sea Legs, Tahngarth's Rage, Evolved Spinoderm): two specs whose gates are exact complements (`cond` / `not cond`), the second half's "it" being the first half's subject; a replacement/prevention half (Armament of Nyx) stays unclaimed because it binds on the replacement path. (E) New module `static_rows/rows_attached_transform.py`: "enchanted land is a <basic land type>[, ...]" (layer 4 `type_change` `set_land_types`, RULE 305.7) and "enchanted creature loses all abilities and is a [<colour>] <creature type> [creature] with base power and toughness N/N" / "... and has base power and toughness N/N" / "is a <type> with base power and toughness N/N and loses all abilities" / "has base power and toughness N/N, has <keyword>, and loses all other abilities" (layers 4 `set_types` + `set_creature_types`, 5 `color_change` set, 6 `remove_all_abilities`, 7b `pt_set`). Static matcher order gains `conditional_otherwise`, `attached_loses_abilities_transform`, `attached_land_basic_type`. Claim delta vs v1003 (full-pool spec diff, version-masked): +61 newly MODELED, +2 already authored (Kenrith's Transformation, Sarevok's Tome), 0 lost, 0 changed.
"1005": PAR-289 milestone 2 (P2 continuous statics), RULE 613 / 303.4 / 205.1a / 205.4a / 122.1 / 109.5. (A) Counter-bearing groups: "each [other] <creature|permanent|creature type> [you control] with a <counter> counter on it has <keywords>" (Bushmaster, Exava, Gallia, Namor, Kindred Boon, That Which Was Taken); a global subject without "you control" reaches every player's permanents. (B) "each [other] creature [you control] that's a <type list> gets +N/+N [and has <keywords>] / has <keywords>" (new `rows_group_subjects`: Howlpack Resurgence, Kaheera, Lovisa Coldeyes, Brenard, Immerwolf, Skeleton Crew, Sporecrown Thallid) and "other legendary permanents you control have <keywords>" (Avacyn's Memorial). (C) Host/self condition phrases onto existing kinds: "it isn't attacking or blocking" (Intrepid Ace), "your life total is greater than or equal to your starting life total" (Path of Bravery), "you control enchanted creature" (`is_you` of the host: Mishra's Domination), "enchanted/equipped creature is legendary / isn't legendary / <a> or <b>" (Combat Research, Stunning Strike, Gimli's Axe, Bladed Bracers, Essence Leak). The host-pronoun rewrite now sees through `any`/`all`/`not` gates and spells "it's" out before substituting the subject, and the "Otherwise" half of a leading "as long as <host condition>" pair names the host instead of the Aura (Mishra's Domination: the second sentence used to land on the Aura itself). (D) A3 Aura statements in `rows_attached_transform`: "enchanted creature is a <creature types> [with base power and toughness N/N]" (Oni Possession, Coalition Flag, De-evolve), the card-type replacement "enchanted permanent is an enchantment and loses all other card types" (Enchantmentize, One with the Stars), the colourless type with a granted ability and ability loss (Song of the Dryads, Imprisoned in the Moon, In Too Deep, Sugar Coat), "enchanted permanent is legendary" (In Bolas\'s Clutches), and "enchanted permanent has base power and toughness N/N" (Awakened Awareness). "~ has <keywords> and is a <type> in addition to its other types" (Skyknight Squire, Ezio, Weatherlight Compleated, Aerial and Siege Modification). Engine: the kindless "has N or more counters on it" total no longer counts +1/+1 counters twice (`static_conditions._counter_count`). Spec diff vs 1004: +32 newly MODELED, +3 authored now MODELED, 0 lost, 7 changed (all still partially claimed cards).
"1006": PAR-289 milestone 3 (P2 continuous statics), RULE 613 / 205.3i / 205.3m / 205.3g / 305.7 / 122.1 / 303.4 / 301.5 / 604.1. (A) Scope fix: `parse_scope` read a bare land subtype ("Mountains you control", "forests you control") as a *creature* subtype, so Koth of the Hammer's and Mu Yanling, Sky Dancer's emblem ("Mountains / Islands you control have ...") granted only to Mountain/Island *creatures*; it now scopes to lands of that type (`_Scope.subtype_card_type`, "plains" kept as its own plural). Those two already-MODELED cards change spec (executed on the engine). (B) Coordinated type lists: a list of bare plurals may mix creature types, land types and Vehicle ("other Treefolk and Forests you control", "Mounts and Vehicles you control": a typed `any_of` over permanents) and may repeat the controller phrase ("Goblins you control and Elementals you control"; `requires_controller` fails the clause closed when the closing "you control" is missing): Timber Protector, Caterwauling Boggart, Cloudspire Captain, Miriam. (C) Condition phrases onto existing kinds: "there is/are exactly N <kind> counters on ~" and "~ has exactly N <kind> counters on it" (`source_counters` with `min == max`: Homarid), "~ is enchanted by exactly N Auras / N or more Auras" and "N or more Equipment are attached to it/~" (`source_enchanted` / `source_equipped`, which gain an optional `max`; an equipped-creature host reads `of: attached`: Timber Paladin, Brass Knuckles). The trailing "as long as" condition may hold a comma ("you control no nonartifact, nonwhite creatures", Angelic Voices). (D) Gated self statements: the self-animation ("~ is a 5/5 Golem artifact creature", "it's an artifact creature") now also under "as long as <cond>" (Rusted Relic, War Balloon, Phoenix Fleet Airship, Grond); "has base power and toughness N/N[ and|,] <keywords>" without a second "has" (Timber Paladin); "also get/have" folded in the gated group form (Jetmir); "as long as you control exactly one creature, that creature gets ..." becomes the "creatures you control" group under the same gate (Deadly Wanderings, Homicidal Seclusion). (E) Group rows: "each land / Vehicle [you control] gets +N/+N as long as it's a creature" folds the per-object test into the group filter (Earth Surge); "All Mountains are Plains" (Conversion, Glaciers: `type_change` `set_land_types` over every player's lands of that type, RULE 305.7); "creatures with <keyword> your opponents control get +N/+N" (Smog Elemental, One-Eyed Scarecrow). Static matcher order gains `each_permanent_gets_if_creature` and `all_basic_type_becomes`. Claim delta vs v1005 (full-pool spec diff, version-masked): see the milestone report in the commit body.
"1007": PAR-289 milestone 4 (P2 continuous statics), RULE 613 / 205.1a / 205.1b / 205.3m / 205.4a / 105.2c / 702.73a / 702.164 / 303.4 / 301.5 / 109.5. One composite predicate grammar over a typed group or the host of an Aura / Equipment (`catalogue/static_rows/rows_typed_groups.py`, tried only when every dedicated row answered nothing or declined, `static_handlers._composite_fallback`). The group is read by the shared object grammar (`parse_object_phrase`): "all permanents", "nonland permanents", "noncreature artifacts", "nontoken artifacts you control", "creatures you control with +1/+1 counters on them", "other creatures", "birds", "attacking non-Human creatures you control", "commander creatures you own"; the controller tail picks you / opponents / any. The predicate is a ", and" list of clauses, each its own layer: gets +P/+T [for each X] and gets +X/+0 where X is a live count (7c; a count read per affected object -- "for each other legendary creature you control", "the number of other Skeletons" -- is refused for a group because a group selector counts once against the source's controller), has base power and toughness P/T or X/X where X is a live count, and base toughness T (7b), is/are <types> in addition to its other types (4, adds, RULE 205.1b) and is legendary, is every / all creature types (changeling marker), is/are <colour> (5, replaces), "is a <colour> <creature type>" for a host (replaces creature types and colours), has base power and toughness each equal to its mana value and "is an artifact creature with power and toughness each equal to its mana value" (`pt_selector`), has <keywords> (flags, ward with a mana or life cost, grantable parametric keywords such as toxic / afflict / annihilator), has "<quoted ability>" (the quote grants to the same group), loses <keywords>, doesn't untap during its controller's untap step (host). Cards: Enchanted Evening, Toph, The Flesh Is Weak, Valentina, Kudo, Godhead of Awe, Harmonious Archon, Maha, Raised by Giants, Sigarda's Summons, Dralnu's Crusade, Leyline of Singularity, Opalescence, Starfield of Nyx, March of the Machines, Animate Artifact, Mistform Ultimus, Gravity Sphere, Mystic Decree, Gravitational Shift, Spectral Guardian, Secret Plans, Ferocity of the Wilds, the Aura / Equipment lists (Sky Tether, Octopus Umbra, Nim Deathmantle, Machinist's Arsenal, Stalactite Dagger, Arachnoform, On Serra's Wings, Leaden Fists, Vulshok Gauntlets, T-45 Power Armor, Infectious Bloodlust, Thran Power Suit, Glamdring, Prosthetic Injector, Dagger of the Worthy, Necrogen Communion, Iona's Blessing), parametric group grants (Karumonix, Cyberman Patrol, Lazotep Sliver, Slivdrazi Monstrosity), quoted group grants (Ygra, Ragost, Senator Peacock, Mephidross Vampire, Dismiss into Dream, Callaphe, Clash of Realities, Titan of Eternal Fire, Great Divide Guide, The Juzam Master) and the counter-bearing groups the old subject guard blocked (Aurification, Cathedral Acolyte, Matt Murdock, Time of Heroes, Jiang Yanggu). Fail-closed guards: a ward cost must be mana symbols or a life payment (the ward pattern had swallowed "as long as it was cast"), a granted ability that puts counters on "~" is refused for a host (the folded "~" names the Equipment, a granted "~" binds to the host), and `UNGRANTABLE_FLAG_KEYWORDS` gains `living_weapon` (the RULE 702.92a trigger is only built for a printed keyword, so "Equipment you control have living weapon" would grant nothing). Also Runechanter's Pike, Aettir and Priwen, Champions of Archery, Gornog, Meishin. Spec diff vs 1006 (HEAD worktree, version-masked): +72 newly MODELED, +8 already-authored-now-MODELED, 0 lost, 0 changed. Tests `tests/test_par289_m4_statics.py`.
"1008": PAR-290 milestone 1 (P2 restrictions), RULE 508.1a / 509.1b / 602.5 / 601.3a / 305.1 / 104.3b / 101.2 / 122.1. Restrictions are modeled only where the engine already enforces them for exactly their subject and duration. (A) RULE 509.1b: the combat-object grammar's gate now reads "blocked", so a host buff and an evasion clause compose in one sentence ("Enchanted creature gets +1/+0 and can't be blocked", "...can't be blocked by more than one creature", "During your turn, equipped creature has hexproof and can't be blocked", "Spiders you control get +1/+1 and can't be blocked by creatures with defender"). (B) RULE 508.1a: `rows_restrictions.static_cant_attack_you` reads "<creatures> can't attack you [or planeswalkers you control]" onto `cant_attack_defender`; the engine gained `attacker_filter.attached_to_source` (the Aura/Equipment host, Vow of Flight), `attacker_filter.object_filter` (any `combat.matches_object_filter`, Reverence's power 2 or less), an `active_if` gate (Queen Mother Ramonda) and a fix that `_can_attack` passes the real defender kind (a bare "attack you" no longer bars attacks on the player's planeswalkers, and neither wording bars an attack on a battle, RULE 310.8d). (C) RULE 602.5: `static_attached_activation_ban` adds an `activation_prohibition` on the host to whatever the same sentence says about it (can't block, -1/-1, doesn't untap). (D) RULE 601.3a: "You can't cast <creature|noncreature|permanent> spells." / "<Creature> spells can't be cast." -> `cast_prohibition` with the new controller-only `scope: you`. (E) RULE 305.1: "Players can't play lands." / "You can't play lands." -> the new `land_play_prohibition` static (`continuous.land_play_prohibited`, consulted first by `can_play_land`), and the one-shot "Target player can't play lands this turn." / "Target player can't cast creature spells this turn." -> `restrict_target_player_this_turn` (new `land_plays` / `casts` params). (F) RULE 104.3b: Platinum Angel's pair -> `cant_lose_game` + `opponents_cant_win`. (G) RULE 101.2: "Creature spells can't be countered." / "<Subtype> spells can't be countered." (every controller) and "Instant and sorcery spells you control can't be countered." -> `grant_cant_be_countered` scopes `creature_spells` / `subtype_spells` / `instant_sorcery_spells_you_control`. (H) RULE 122.1: "~ can't have counters put on it." / "Creatures you/your opponents control can't have +1/+1 counters put on them." -> `counter_placement_prohibition`. (I) RULE 601.3: "Cast this spell only during your turn / an opponent's turn / your end step / an opponent's upkeep / the declare attackers step" -> `cast_timing_restriction`, and "Cast this spell only if <condition>" -> `cast_condition` carrying a shared-vocabulary condition (`line_rows_cast_only`, spec validation accepts a ``kind`` condition and the `CAST_TIMING_STEPS` steps). Tests: `tests/test_par290_restrictions.py`.
"1009": PAR-290 milestone 2 (P2 restrictions), RULE 508.1a / 508.1g / 509.1a / 509.1c / 601.3a / 611.2c / 105 / 202.3. (A) Blocker-side bars: "<enchanted creature | creatures with <quality>> can't block creatures you control" rides `cant_block_filtered` with `attacker_you_control` (stamped at recompute with the static's controller, `combat.blocker_may_block`), and a creature group the anthem scope vocabulary lacks ("creatures with flying") now reads through the shared object-phrase grammar as a structured battlefield selector (`static_conditions._structured_group_affects`); "creatures with power greater than ~'s power" joins the "less" reference-power row (Silumgar Assassin, Spitfire Handler). (B) New restriction kinds `attack_cost`/`block_cost` ("can't attack/block unless its controller pays {N}", "{1} for each +1/+1 counter on it", "{1} for each card in your hand", optional attacker `filter` for the block side): `combat.attack_cost_for`/`block_cost_for`, paid with the attack tax / block tax in `declare_attackers`/`declare_blockers` and added to the legal-action offers. (C) "<creature group> can't attack / block / attack or block this turn" over the shared grammar as a floating `grant_keyword` flag (Orim's Chant's primitive; RULE 611.2c: binds later entrants too), and singular "enchanted creature can't block this turn" on the attached-permanent row. The older closed-table group rows (`cant_block_this_turn_group`, `cant_block_this_turn_adjective_group`: "creatures [without flying] [your opponents control] / nonartifact creatures can't block this turn") are retired into that one floating row, as is the fight-sequence "creatures with power N or less can't block this turn", so every untargeted group bar binds later entrants and ends in cleanup (BUG-74); the shared grammar keeps every filter they read (keyword, colour/adjective, power, controller scope). (D) Combat conditions: "an opponent has been dealt damage this turn", "an enchantment is on the battlefield", "there's another creature on the battlefield", "its power is 6 or greater", "you have max speed". (E) `cast_prohibition`: "during combat" (phase gate), "with mana value N or less/greater" (`cmp: le`), "of the chosen color" (`color_from_source`). +28 newly MODELED (Awe for the Guilds, Basandra, Bloodcrazed Goblin, Bower Passage, Brainwash, Brisela, Chaosphere, Cowed by Wisdom, Dense Canopy, Festival, Flash of Defiance, Goblin Locksmith, Hazoret, Hipparion, Infiltrator's Magemark, Iona, Manacles of Decay, Marisi, Myr Prototype, Phyrexian Marauder, Pyrophobia, Qal Sisma Behemoth, Shauku, Silumgar Assassin, Spectral Grasp, Spitfire Handler, Technodrome, Wirecat), 0 authored-now-MODELED, 0 lost, 18 changed (Aragorn King of Gondor, Barrage of Boulders, Cosmotronic Wave, Demoralize, Destructive Tampering, Falter, Fire of Orthanc, Hazardous Blast, Hero of Oxid Ridge, Magmatic Chasm, Mournwillow, Ruthless Invasion, Seismic Elemental, Seismic Stomp, Stoneshock Giant, Sundering Eruption, Tectonic Rift, Temur Charm: marking form to floating form; each executed on a real engine) (version-masked full-pool spec diff against a HEAD worktree).
"1010": ENG-64 (RULE 603.2 / 608.2c / 608.2h / 201.2 / 205.2a / 205.4a). A mass group under a group-subject trigger that compares with "it" / "that creature" now compares with the object the trigger fired for, not the ability's source. (A) Engine: a structured group may carry `reference: trigger_subject` (`effects.core.group_reference_object`, read by `_group_objects` for destroy / exile / return-to-hand / return-to-library and by `TapEffect`; `continuous.group_selector_objects(reference=)`); a subject that left the battlefield is read as last known information (`effect_conditions.last_known_subject`, incl. a token that ceased to exist). New filters `shares_card_type_with_reference` and `same_name_as_another_permanent`; `SacrificeEffect.shares_type_with` (the mass edict's pool is narrowed to the card types of the trigger subject, frozen when the edict starts). (B) Parser: `shared.GROUP_REFERENCE_TAILS` ("that share(s) a color / a creature type with it", "with the same name as that creature", "with that name") stripped by `mass_group_params(group_clause=True)` and `_tap_all_group`, both reading-aware so only a group-subject clause takes the reference; "destroy each permanent with the same name as another permanent, except for basic lands" (`self_join`); `sacrifice_edict_shared_type` ("each opponent sacrifices a permanent of their choice that shares a card type with it"); trigger head "a permanent other than a basic land" (`object_trigger_head._OTHER_THAN_BASIC_LAND`); a "~ or another <group>" head may carry a bare "it" that only follows "shares a ... with" (`pronoun_stamping.SHARES_WITH_IT_RE`). (C) Gate `_group_reference_ok`: a referenced group needs a group / self-or-group enters, dies or leaves trigger, and a relative group (`shares_*_with_reference`, `named_as_reference`) with no reference under a group trigger is refused instead of silently comparing with the source (this also stops modal bullets from binding the source). Claims Spreading Plague, Eye of Singularity, Martyr's Bond; Faces of the Past is hand-authored (a trigger-mode choice). Tests: `test_eng64_trigger_subject_group_reference.py`.
"1011": ENG-65 (RULE 118.9 / 601.2b-h). The alternative-cost rows past the single "two": `ALT_COST_RETURN_TWO_RE` takes any count digit ("return three Islands you control", Thwart); the new `ALT_COST_RETURN_ONE_RE` reads the singular "return an Island you control to its owner's hand" as `alt_cost.return_to_hand` (Tidal Bore; Daze is now also parser-claimed); `ALT_COST_SACRIFICE_COUNT_RE` takes a colour word before the type ("sacrifice three black creatures" -> `sacrifice_count [3, "black_creature"]`, Delraich) and an optional leading "pay N life and" (Demon of Death's Gate: `pay_life` + `sacrifice_count`). Claims Thwart, Tidal Bore, Delraich, Demon of Death's Gate. Engine half: the caster, not the engine, names the returned/sacrificed permanents (`game/cast_alt_cost_payment.py`). Tests: `test_eng65_alt_cost_payment_choice.py`.
"1012": ENG-66 (RULE 613.1f / 702.64 / 702.100 / 702.110 / 702.149). A keyword is granted only when its rules really run on the object that receives it. `keywords.UNGRANTABLE_FLAG_KEYWORDS` drops `exploit` and gains `soulbond`, `job_select`, `haunt`, `ravenous`, `living_metal` and `read_ahead` (every flag keyword whose rules the engine builds only for a printed keyword); `GRANTABLE_PARAMETRIC_KEYWORDS` gains `absorb`. Engine half: `continuous.GRANTED_TRIGGERED_FLAG_KEYWORDS` gains `evolve`, `training` and `exploit` (they used to be granted as bare slugs whose trigger was never built), and a granted `absorb N` builds its damage-prevention replacement per receiving object (`binding.core.parametric_keyword_replacements`, `continuous._grant_parametric_keyword_rules`). Refused on purpose: frenzy, poisonous, afterlife, fabricate, modular, outlast (the engine has no behaviour for even a printed instance). A token created "with absorb N" gets the same replacement (`CreateTokenEffect`). Claims Lymph Sliver and Colonel Autumn; Elder Arthur Maxson, Propagator Drone, Tyranid Prime, Warrior's Resolve were MODELED already and now really grant. Barbara Wright ("Sagas you control have read ahead") is no longer MODELED: read ahead is read from the Saga being cast, so the battlefield grant did nothing. Spec diff vs 1011 (HEAD worktree, version-masked): +2 newly MODELED, 0 authored-now-MODELED, 1 lost (Barbara Wright, a hollow claim), 0 changed. Tests: `test_eng66_granted_keywords.py`.
"1013": ENG-67 (RULE 113.6 / 611.3 / 702.84a / 702.94a). Zone-aware keyword grants to cards outside the battlefield. New row `zone_keyword_grant` (`ZONE_KEYWORD_GRANT_RE`, `object_scope.zone_keyword_grant_specs`, `ZONE_KEYWORD_GRANTS`): "each <filter> card in your graveyard [that's a <subtypes>] has unearth <cost>" becomes `grant_zone_keyword`, and "[each] <filter> card(s) in your hand has/have miracle <cost>" becomes `grant_miracle` (now with `card_types`, `cost`; "nonland" accepted for miracle only). Engine half: `continuous._apply_zone_keyword_grants` (`ZONE_GRANTABLE_KEYWORDS`) stamps the printed Unearth ability (`binding.core.granted_graveyard_keyword_ability`) onto matching cards in the controller's own graveyard while the source stays on the battlefield; `continuous.granted_miracle_cost_for` reads the new params. Refused on purpose (no engine behaviour for even a printed instance, BUG-75): encore (Graywater's Fixer, Sliver Gravemother, Wire Surgeons), jump-start (Niv-Mizzet, Supreme), typecycling (Homing Sliver); scavenge and ninjutsu grants are out of this row. Claims Dregscape Sliver, Sedris the Traitor King, Mishra Tamer of Mak Fawa, Solemn Doomguide, Lorehold the Historian, Molecule Man. Spec diff vs 1012 (HEAD worktree, version-masked): +6 newly MODELED, 0 authored-now-MODELED, 0 lost, 0 changed. Tests: `test_eng67_zone_keyword_grants.py`.
"1014": ENG-68 (RULE 702.6 / 113.6 / 613.6 / 301.5). Granted Equip abilities. New row `group_equipment_grant` (`static_rows/rows_equipment_grant.py`): "<group> are Equipment [in addition to their other types] and have \"equipped creature gets +N/+0\" and equip [<subtype>] {N}[, and equip {M}]" / "<group> is an Equipment with equip {N} and \"...\"" becomes three specs sharing one `locked_group_tag`: a layer-4 `type_change` (adds Equipment), the quoted static as `grant_static_ability`, and the new `grant_equip_ability` (one entry per equip, optional creature-subtype qualifier, or `cost_from: source_mana_value` for Bludgeon Brawl's "equip {X}, where X is that artifact's mana value"). Engine half: `game/granted_equip.py` (RULE 613.6 group lock so the layer-6 parts reach the objects the layer-4 part affected; one real Equip `ActivatedAbility` per receiving object), `continuous` wiring, `source_mana_value` count selector, `_attachment_kind` treats any current Equipment as `equip` (so a granted-Equipment Clue stays attached while the grant holds and unattaches when it ends, RULE 704.5n) and an Equipment that is also a creature cannot be attached (RULE 301.5c). Spec diff vs 1013 (HEAD worktree): +6 newly MODELED (Armed with Proof, Arterial Alchemy, Bludgeon Brawl, Bram Baguette Brawler, Dan Lewis, Gemcutter Buccaneer), 0 lost. Tests: `test_eng68_granted_equip.py`.
"1015": ENG-68 part 2 (RULE 702.6 / 702.122a / 113.2c). Plain group grants of one more ability: new row `group_equip_crew_grant` (`rows_equipment_grant.static_group_equip_crew_grant`): "<group> have equip [<subtype>] {N}" becomes `grant_equip_ability` (no type change, no group lock) and "<group> have crew N" becomes the new `grant_crew_ability`, whose engine half (`granted_equip.grant_crew_abilities`) builds one real Crew ability per receiving Vehicle through the printed Crew binding, separate from any printed Crew (RULE 113.2c). Claims Astor, Bearer of Blades and Syr Gwyn, Hero of Ashvale. Puresteel Paladin (hand-authored) now grants a second Equip {0} under its metalcraft `active_if` instead of zeroing the printed cost; Kotori, Pilot Prodigy stays hand-authored with its equivalent `grant_activated_ability`. Spec diff vs 1013 (HEAD worktree, includes 1014): +8 newly MODELED, 0 lost. Tests: `test_eng68_granted_equip.py`.
"1016": MEC-145 milestone 1 (RULE 608.2h / 601.2b / 602.2b). Recorded referents of cost and effect objects. (A) Engine: one last-known-information record structure, `GameObject.cost_referents` (kind -> records of mana value, power, toughness, number of card types; `game/cost_referents.py`), snapshotted as an activated ability's cost or a spell's additional cost moves the objects (discard incl. random discard, exile from graveyard / top of library / "exile a creature you control", tap another permanent, sacrifice) and read by the `cost_referent_<kind>_<stat>` count-selector family (`continuous.count_selector`), summed over the kind's records. A fresh payment resets the record. (B) Parser: `where X is the discarded / exiled / revealed card's mana value|power|toughness`, "the power of the creature tapped this way", "the <stat> of the card you exiled" become that selector; `gate._cost_referents_ok` admits it only where the ability's cost text (or a spell's `additional_cost`) has that verb, so a trigger, a static or another verb's cost stays unclaimed. When an earlier instruction of the same effect produced the object (Spellbound Dragon's "draw a card, then discard a card", Flesh // Blood's exile, Ruinous Intrusion's "exiled this way") `effect_body.respell_effect_produced_referents` rebinds it to the existing "<verb>ed this way" pool (`this_way_sum`, a one-object phrase via `overrides_and_amounts._THIS_WAY_SINGLE_RE`). The tap-others cost reads the trailing "other than ~" (Impelled Giant). an activated ability whose cost sacrifices a creature reads "that creature's power" as the sacrificed creature's (`activation_clauses.name_sacrificed_cost_creature` respells it onto the existing `sacrificed_cost_*` amount; refused when the effect has a target of its own). Claims Shadowheart, Volrath the Fallen, Necropolis, Impelled Giant, Keldon Battlewagon, Slumbering Tora, Flesh // Blood, Ruinous Intrusion, Spellbound Dragon, plus Corpse Lunge, Dread Defiler, Mercurial Chemister, Pyromancy, Ninja's Blades (same shapes). Spec diff vs 1015 (HEAD worktree): +14 newly MODELED, 0 lost. Tests: `test_mec145_cost_referents.py`.
"1017": MEC-145 milestone 2 (RULE 608.2h / 607.2a / 616). (A) Parser: "the number of card types of the discarded/exiled card" count; the additional cost "exile an instant or sorcery card from your graveyard" (either-type word); a "where X is ..." damage clause (a `bind`) now arms the "if a creature dealt damage this way would die this turn, exile it instead" rider; `gate._link_exile_referents` respells "the exiled card's <stat>" that no cost of its own ability paid onto the new `linked_exile_<stat>` selector (RULE 607.2a: the cards the object exiled with another of its abilities, or with its optional exile additional cost) and flags the exiling effect `track_exiled_with`. (B) Engine: per-activation snapshot of the cost records on the `StackItem` (`cost_stamps`, bound while that item resolves, so two activations on the stack each read their own), `linked_exile_*` count selectors, `BindEffect` hands its damage hit set back (`damaged_sink`), a spell's optional exile additional cost links its card to the spell. Claims Bishop of Binding, Drach'Nyen, Draconic Intervention, Redemptor Dreadnought, Venom, Deadly Devourer. Spec diff vs 1016 (HEAD worktree): +5 newly MODELED, 0 lost (Essence Burn appeared in an intermediate diff and was closed again: its damage sits in a for_each that cannot arm the rider). Tests: `test_mec145_cost_referents.py`.
"1018": MEC-145 milestone 3 (RULE 608.2c / 608.2h / 701.47a). (A) "the toughness|power|mana value of the card returned this way" reads the new `returned_card` pool (`ReturnFromGraveyardEffect` records the cards it moved from a graveyard to a hand in `GameContext.returned_card_objects`, scoped per resolution): Foul Renewal. (B) "the amassed Army's power|toughness" (also under "where X is") becomes the `characteristic` amount `of: "amassed_army"` (the Army the same ability's `amass` fed, read with its counters); `gate._amassed_army_ok` refuses it without an `amass` in the ability: Surrounded by Orcs. New row `amass_then_attach` ("amass Goblins 1, then attach ~ to the amassed Army"): Goblin Plate Mail. (C) "creature with the same mana value as the sacrificed creature" becomes the group filter `exact_mana_value: "sacrificed_cost"` (`combat.SACRIFICED_COST_MANA_VALUE`, read from the recorded per-activation sacrifice stamp); `gate._sacrificed_mv_filter_ok` refuses it unless the ability's cost sacrifices: Sanguine Praetor. Engine: a resolution that pauses for a choice resumes inside its own activation's cost stamps (`deferred_effects` entries carry `cost_stamps`). Tests: `test_mec145_cost_referents.py`.
"1019": MEC-169 (RULE 601.2b / 602.2b, 107.1c, 118.3, 608.2h). Chosen-count sacrifice costs. (A) `sacrifice_clause` reads "any number of [other] <phrase>" as a counted group whose count is `COUNT_ANY` (the player announces it, zero allowed) and a negated subtype "non-Eldrazi" (`non<subtype>`, the engine's `non` prefix word); the activated cost "{T}, sacrifice ~ and any number of other non-Eldrazi creatures" is `sacrifice_with_self` + `sacrifice_count [-2, "other_noneldrazi_creature"]`. (B) The additional-cost line reads "sacrifice any number of creatures" as `additional_cost {"sacrifice_count": [-2, "creature"]}` (the old "any-number costs must be optional" validation is gone: zero is a legal announcement) and "sacrifice an artifact or creature with mana value X" as `additional_cost {"sacrifice_mana_value_x": <word>}` (X is announced with the cast; the sacrificed permanent must have exactly that mana value). (C) `gate._respell_cost_sacrificed_pools`: "for each creature sacrificed this way" / "the total power of the creatures sacrificed this way" after a *cost* that sacrificed is no instruction of the effect, so the `this_way_count` / `this_way_sum` "sacrificed" pool is respelled onto the cost's `sacrificed` referents (`cost_referent_sacrificed_[creature_]count|power|toughness|mana_value`, snapshotted as each object left, the source included). An ability whose own body sacrifices keeps the window reading; a subtype / colour / negated filter is left for the window gate to refuse. Claims Emrakul's Evangel, Vicious Betrayal, Nahiri's Sacrifice (Sword of the Ages is hand-authored: `exile_cost_sacrificed` finds "~ and those creature cards" by recorded graveyard visit). Tests: `test_mec169_chosen_count_sacrifice.py`.

"1020": MEC-173 (RULE 601.2b/f, 602.2b, 608.2c/h). Announce any-number sacrifices before applying cast cost reductions. Activated sacrifice costs can constrain the permanent to mana value X, with graveyard targets compared against X. Sacrifice referents supply subtype counts and total creature power. Counter counts can drive repeated APNAP payments. Models Torgaar, Dargo, Rottenmouth Viper, Scrap Welder, Sidisi, Corpse Cobble, Devouring Greed and Devouring Rage.

"1021": MEC-146 (RULE 118.1 / 608.2d–g). Variable resolution payments bind aggregate or individual contributions to token creation, draw, mill, source pump, a counter tax, or a mana-value ceiling. Added Aether Spike, Alliance of Arms, Illuminate History, Mana-Charged Dragon, Minds Aglow, Plague of Vermin, Shared Trauma, and Wrath of the Skies. Coverage delta +8 / 0 lost.

"1022": MEC-147 (RULE 702.82a–b / 608.2h). Devour N uses a shared pre-entry choice and records sacrificed battlefield visits. Count and condition readers model Marrow Chomper, Skullmulcher, Tar Fiend, and Hellkite Hatchling. Coverage delta +4 / 0 lost.

"1023": MEC-148 (RULE 702.140c–e / 400.7 / 608.2h). The number of times the source has mutated can drive an amount at resolution or a target count at announcement. Models Archipelagore, Huntmaster Liger, Insatiable Hemophage, and Porcuparrot.

"1024": MEC-149 (RULE 601.2h). Shared cast-payment amounts now read mana spent from Cave or Desert sources. Models Bat Colony and Cataclysmic Prospecting.

"1025": MEC-150 (RULE 101.4 / 110.2a / 303.4f–g / 608.2c / 903.9b). Per-player hand choices support APNAP entry batches, controller-first repeated entry, outcome-dependent draws, and the shuffle and exile sequences. Single-player hand entry adds historic permanent filters and subtype-restricted finality entry. Coverage delta +13 / 0 lost.

"1021": PAR-321 event-player and event-amount referents (RULE 603.2c, 109.5, 608.2h, 122.6, 508.3a). (A) "that player" / "they" under more player-event heads: `LAND_PLAYED` and `LIFE_LOST` (both stamp the acting ``player_id``) join `gate._THAT_PLAYER_EVENTS`, `targeting.trigger_player_antecedent`, the `trigger_player` event lists (`where_x.player_scope_specs`, `quantifier_scope.object_set`) and the gate's event-player check, which also admits `STEP_BEGIN` (the active player) for the referent; a leading "they" under a cast / land / life-lost head is re-read as "that player" only when the plain "they" reading declined (`trigger_heads.cast_trigger_segment`, `line_rows_abilities.EVENT_PLAYER_THEY_EVENTS`). Horn of Greed, Pain Distributor ("casts their first spell each turn, they create a Treasure"), Goblin Spymaster (each opponent's end step). (B) "<effect> unless they control <X>" under a phase head (`trigger_heads.active_player_phase_body`) is `not(as_active_player(<you control X>))`: before, the shared "you control" row asked it of the ability's controller, silently wrong for "that player loses 2 life unless they control a commander". Crimson Honor Guard, Furnace Punisher. (C) "that many" over non-counter events (`pronoun_stamping.HEAD_COUNT_AMOUNTS`): `LIFE_LOST` (Mindcrank's "that player mills that many cards") and `COUNTERS_REMOVED` (Chandra, Fire Artisan; also `gate._THAT_MUCH_TRIGGER_FIELDS`). A trailing "Do this only once each turn." stays a top-level marker beside the bound body (Earth Kingdom General). "Whenever one or more <subtype> you control attack, ... that many" re-keys the group head to `ATTACKERS_DECLARED` with the subtype / object filter (`attackers_declared_filter`; Poetic Ingenuity), other group keys stay unclaimed. "up to that many target ..." under a counting head becomes a ``trigger_event`` dict `count_selector` read at announcement (`bind_target_count_to_event`; Cephalid Constable's combat damage). (D) Spell-level counts (RULE 608.2h): "draw <count>, then discard that many cards" binds the draw's count once (Last Stand) and "shuffle all cards from your graveyard into your library. Target player mills that many cards" measures the graveyard once up front (Psychic Spiral). Full-pool probe diff vs 1020: +12 newly MODELED (Horn of Greed, Mindcrank, Pain Distributor, Goblin Spymaster, Crimson Honor Guard, Furnace Punisher, Cephalid Constable, Chandra Fire Artisan, Earth Kingdom General, Poetic Ingenuity, Psychic Spiral, Last Stand), 0 lost. Not done: The Earth King (its search is PAR-292). Tests: `test_par321_event_referents.py`.

"1022": PAR-322 ability-word spell riders (RULE 207.2c, 608.2c). `gate._SPELL_RIDER_PARAGRAPH_RE` now folds a leading-"If" Delirium / Fateful hour / Spell mastery paragraph into the spell ability just like Infusion / Addendum. The eight MODELED cards that already carried such a paragraph (Calculated Dismissal, Clinging Mists, Dark Petition, Exquisite Firecraft, Gideon's Phalanx, Impossible Inferno, Spell Snuff, Unholy Hunger) were re-parsed to merged specs and each was cast on a real engine with the condition true and false. Engine fix found that way: a gated `ConditionalEffect` whose condition did not hold no longer seeds `GameContext.previous_selector`, so Clinging Mists' "those creatures don't untap" no longer froze attackers when life was above 5 (it was wrong before this change too). Full-pool probe diff vs 1021: +4 newly MODELED (Violent Urge, Break of Day, Send to Sleep, Ravaging Blaze), 0 lost. Tests: `test_par322_ability_word_spell_riders.py`.

"1023": PAR-323 attached-host referents (RULE 303.4, 301.5, 701.3b, 603.10a). (A) Under an "enchanted / equipped creature attacks | blocks | becomes blocked | becomes the target of" head (no related-object filter) a body's "that creature" / "it" is the event's creature, i.e. the host, read off the firing event (`pronoun_stamping.attached_host_body`; Mirror Mockery's token copy, Gift of the Woods' pump plus life, Crystallization's exile). (B) "whenever ~ becomes attached to a creature, ... that creature" is the `ATTACHED_TO_CREATURE` event's `target_id`, never the Equipment (`attach_target_body`; Enormous Energy Blade). (C) Maze's Mantle: "if enchanted creature has X, that creature ..." reads the gate's host (`enchanted_gate_referent`). (D) A trailing "if / unless it didn't attack this turn" under an attached-subject clause keeps the attached reading through `peel_condition` and is scoped `of: attached` (`referent_condition._ATTACKED_THIS_TURN_RE`; an "unless" row negates the referent reading); `host_event_gates` rescopes such gates to the event object (`trigger_subject`) under host events and DIES, so a dying host is still the object asked about (Oathkeeper's Samurai gate). Aggression, Insubordination. (E) Side fixes found by execution tests: "Enchant non-Wall creature" no longer drops its quality (keyword regex accepts a hyphen; `targeting.enchant_non_subtype_predicate` is used by both target offering and `_attachment_legal`), so Aggression / Consuming Ferocity / Krovikan Plague can be attached to a non-Wall creature only; `ExileEffect`'s attached mode falls back on the departed visit's snapshot host when the "dies" trigger's stack item carries no attachment LKI (Oathkeeper exiles its host). Guards: a gated clause or host body that would leave an untargeted effect the binder does not repoint at the host ("it can't be blocked", Writ of Passage) stays unclaimed, and a head that names a second creature ("blocks / becomes blocked by a creature") is not read here. Full-pool probe diff vs 1022 (plus a per-card IR hash diff): +12 newly MODELED (Aggression, Crystallization, Enormous Energy Blade, Gift of the Woods, Mirror Mockery, Maze's Mantle, Insubordination, Oathkeeper Takeno's Daisho, Razorfield Ripper, Spiked Ripsaw, Thunderous Might, Parasitic Impetus), 0 lost; four already-MODELED cards changed IR as corrections: Avacyn's Collar and Slayer's Plate (the "if it was a Human" gate now asks about the dying creature, it read a never-resolvable previous target), Krovikan Plague and Puppet Crafting (their Enchant quality is no longer dropped). Tests: `test_par323_attached_host_referents.py`.
"1024": PAR-324 -- kicker riders (RULE 702.33b) on an earlier clause's object (RULE 608.2c). (A) A delayed trigger that only restates the earlier object ("Exile it at the beginning of the next end step", capture `previous_or_self`) chooses nothing, so the clause loop keeps the created / targeted antecedent alive across it: "Create a 7/1 ... token with trample and haste. Exile it at the beginning of the next end step. If this spell was kicked, that creature gets +7/+0 until end of turn." (Elemental Appeal), and the "that creature would leave the battlefield" tail after Gruesome Encore's exile sentence. (B) `GAIN_CONTROL_HASTE_TAIL_RE` accepts the pronoun antecedent ("gain control of that creature until end of turn, untap it, and it gains haste ...", Jet's Brainwashing); the effect-body check recognises the previous-subject referent wrapper around `gain_control_until_eot`. (C) `pump_stats` row `cant_be_target_of_opponents`: "target creature can't be the target of spells or abilities your opponents control this turn" (Vines of Vastwood) is RULE 115.4's targeting restriction, not the hexproof keyword (its rulings: no hexproof is gained), so it is the new `grant_cant_be_target_of_opponents` effect setting the turn-scoped `GameObject.temp_cant_be_target_of_opponents`, checked in `targeting._targetable_by` (opponent-scoped), cleared at cleanup, invisible to `combat.has_hexproof` and to lose-hexproof effects. Full-pool probe diff vs 1023 plus per-card IR diff of every MODELED card: +4 newly MODELED (Elemental Appeal, Jet's Brainwashing, Vines of Vastwood, Gruesome Encore), 0 lost, 0 changed. Not claimed: Obsessive Pursuit (its rider is "if X is three or more" on a where-X count, no kicker; the condition would need the bound X, not `x_paid`) and Waste Management (kicked "instead" swaps the exile for a whole graveyard, but "for each creature card exiled this way" has no pool from `exile_target_graveyard`). Tests: `test_par324_earlier_target_riders.py`.
"1025": PAR-325 random exile feeding a this-turn cast/play window (RULE 706, 608.2c, 614.1, 608.2g, 611.3a). (A) `exile_random_graveyard_card` (new effect, `ExileRandomGraveyardCardEffect`): "exile a [<type>] card [with mana value N or less] at random from your graveyard" picks one eligible card through the engine's seeded `random_choice` and leaves the exiled visit as `GameContext.latest_exiled_visits`, so the existing `casting_window` pair grammar ("you may play/cast that card/it this turn [without paying its mana cost]") finishes it (Tersa Lightshatter, Radiant Scrollwielder, Storm of Memories). (B) The window pair takes a trailing RULE 614.1 rider "If [a|that] spell [cast this way] would be put into [a|your] graveyard, exile it instead" (single cast-spell pool only) as an ``exile_instead`` param on `cast_window_exiled_pool`: a window stamps `exile_after_free_cast` on the pooled card (dropped again when the window lapses uncast, in `_step_cleanup`), a resolution-local offer passes `exile_after_cast`; this also finishes the targeted sibling (Dire Fleet Daredevil, Nita, Forum Conciliator). (C) Static "instant and sorcery spells you control have lifelink | deathtouch" -> `grant_spell_keyword` with a new ``spell_filter`` param (Radiant Scrollwielder, Heartflame Duelist, Pestilent Spirit). (D) The random exile takes a count ("exile 3 cards at random") and the copy-cast grammar (`casting_window._COPY_CAST_RE`) reads "[mill N cards, then] exile ... at random from your graveyard. [Choose <card phrase> from among them and] copy it. You may cast the copy without paying its mana cost" as `copy_imprinted_card` ``from_latest_exiled`` (+ ``card_filter`` for the pick; copies of every eligible card are offered and one is cast, the rest cease to exist, RULE 707.10a/707.12): Wondrous Crucible, Capricious Hellraiser; and "Then copy each card exiled with ~. You may cast any number of the copies" as ``from_linked_exile`` + ``any_number`` over the RULE 607.2a link (random exile ``track_exiled_with``): Arcane Bombardment. Elkin Lair's per-player hand exile stays unclaimed. Tests: `test_par325_random_exile_window.py`.
"1026": PAR-326 -- quoted mana grants and the chosen land type on an Aura/Equipment host (RULE 305.7, 613.1d, 113.7a, 605). (A) The granted mana-ability cost accepts the combined "{T}, Sacrifice this <host>" (`granted_abilities._GRANTED_MANA_ABILITY_RE`; recorded as `granted_mana_cost`, the "~" is the host that holds the ability), and the printed comma that closes a quoted ability inside its quotes is dropped before the quoted body is read (Lotus Ring, Minimus Containment). (B) "Enchanted land is the chosen type." -> `type_change` with `set_land_types_from_source` (new param; layer 4 reads the source Aura's `chosen_type`, stamped by its "choose a basic land type" enter choice, fresh each recompute; no choice yet means no effect) (Convincing Mirage, Phantasmal Terrain).
"1027": PAR-292 M1 -- library-search qualities measured at resolution (RULE 701.19a, 608.2h, 202.3, 201.2a). (A) `filter_slots` peels "with mana value equal to / less than or equal to / greater than or equal to <amount>" from a search's noun phrase when the amount is anything `count_phrase.parse_amount_phrase` reads (a count, a counter tally, "1 plus the sacrificed artifact's / enchantment's mana value"); the carrier wraps the search in a `bind` that measures the amount once (`effect_amounts.amount_of`) and writes it into `min_mana_value` / `max_mana_value` through the `$n` placeholder (Repurposing Bay, Enigmatic Incarnation, Iron Man, Titan of Innovation). "the sacrificed <enchantment / planeswalker>'s power / toughness / mana value" joins the sacrificed-cost amounts (Faith Healer). (B) `, then shuffle` that ends a search is no longer a connector cut, so "<action>, then you may sacrifice ... If you do, search ..., then shuffle." stays one chain (`activation_clauses.CONNECTORS`). (C) "search your library for any number of <cards>" reads as a count capped at `ANY_NUMBER_SEARCH_CAP` (Secret Salvage with its same-name operand; Iname, Death Aspect; Sarkhan Unbroken; The World Tree; Scouting Trek; Battalion Foot Soldier, Gathering Throng, Legion Conquistador). (D) "that each have mana value x" on a multi-card search ("up to X creature cards with different names that each have mana value X", Uncage the Menagerie). (E) "the same name as another creature you control" is a name set over the controller's other creatures (`name_atoms.name_reference` `set` + `creature` / `exclude_source`, read by `game.name_reference.reference_names`; Pattern Matcher). +15 cards at 1027, 0 regressed.
"1028": PAR-292 M2 -- a resolution-time hand pick whose name or mana value feeds the search that follows (RULE 608.2c, 701.20, 701.9, 201.2a, 202.3, 608.2h). `name_reference.pick_then_search_specs`: "reveal a [<type>] card in / from your hand. Search your library for a card with the same name as that card, ..." and "you may discard a nonland card. If you do, search your library for a card with the same mana value as that card, ..." are one `choose_objects` (action `reveal` / `discard`, `pool_zones` hand, the type as `permanent_filter`) whose `then` is the search; the engine seats the pick as the follow-up's `previous_subject` (`_apply_choose_objects_tail`), so the search measures the picked card's name (`name_reference` kind `previous_subject`) or mana value (a `bind` over a `characteristic` operand through `filter_slots.PICKED_CARD_VALUE_PHRASE`, unreachable from printed text) when it opens. Infernal Tutor's hellbent clause is an `if_else` on `cards_in_hand_at_most 0` around that pick (an empty hand offers nothing to pick, so the replacement is decided first). "choose a land you control. Then search ... which have the same name as the chosen land" is the same pick as `select_referent` (primitive only; Canoptek Wraith still needs "you may pay {3} and sacrifice it"). Assembly Hall, Infernal Tutor, Disciple of Deceit; +3 cards at 1028, 0 regressed, 0 changed IR among the 25,251 already-MODELED cards.
"1029": PAR-292 M3 -- "search your library for a basic land card or a <subtype> card" (RULE 205.3i, 305.6, 701.19). `search_basic_or_subtype` (`effect_rows/search_control_attach.py`) reads the union as `{"or": [{"basic": true}, {"type": <subtype>}]}` and reuses every tail of the plain unqualified "a card" search (reveal, into your hand, onto the battlefield [tapped], then shuffle and put it on top) by parsing the tail as that search and swapping only its criteria; a tail the plain search does not read leaves the clause unclaimed. Outcaster Greenblade, Shefet Monitor, Silver Deputy, Spinewoods Armadillo (Desert), Compass Gnome (Cave), District Guide, Gatecreeper Vine, Open the Gates (Gate); Scampering Surveyor also parses (hand-authored already). +8 cards at 1029, 0 regressed, 0 changed IR among the 25,254 already-MODELED cards.
"1030": PAR-292 M4 -- a basic-land (or any) search whose reveal ends the sentence and whose put is a sentence of its own (RULE 701.19, 701.20, 701.22, 608.2c). `search_reveal_split`: "search ... and reveal them. Put N of them <destA> and the other <destB>. Then shuffle." (also "Shuffle, then scry 1." as the search's `then_specs`) maps to the positional `destinations` of the one-sentence split, refusing counts that do not add up to N + 1. `search_reveal_mv_destination`: "Put it <destA> if its mana value is N or less. Otherwise, put it <destB>." is the per-find `destination_if`. `search_reveal_condition`: "If <condition>, put it <destA>. Otherwise, put it <destB>." reuses the two-branch conditional grammar with each branch the plain search, so a condition outside that vocabulary stays unclaimed. +7 (Fork in the Road, Jarad's Orders, Viewpoint Synchronization, Peregrination, Flourishing Bloom-Kin, Guidelight Pathmaker, Stoic Farmer), 0 lost, 0 changed IR.

"1031": Merge the mechanic and parser branches. Entries 1021–1025 record parallel branch histories.

"1032": Merge PAR-292 M4 (1030) into the mechanic branch after its 1031 merge; no new parser behaviour.

"1033": PAR-292 M5 -- a search followed by a conditional replacement search (RULE 608.2c, 701.19). `search_conditional_replacement`: "search your library for <A>[, <tail>]. If <condition>, instead search your library for <B>[, <tail>]" and "... search your library for 2 basic land cards instead of 1" is one `if_else` decided once over two complete plain searches ("instead" replaces the original instruction); a branch printed without its own reveal/put/shuffle tail shares the other's. `search_conditional_destination`: "search ..., reveal it, then shuffle and put that card on top. If <condition>, put that card <destination> instead." = the same `if_else` with the second branch the plain search to that destination. Conditions come from the shared grammar (flag, control_count with power, subtype / planeswalker); "this spell was kicked" is built in the row because its prefix peel cannot see an "otherwise". Aang's Journey stays unclaimed (one search finding two different criteria). Without "instead" (either before the second search or as "instead of N") the second search is additional, so the row refuses it.

"1034": PAR-292 M6 -- riders on the card a search found (RULE 608.2c, 701.19). `search_found_rider`: a complete plain search followed by sentences opening with "it" / "that land|card|creature|permanent" rides the search's own `then_specs` (which seats the found cards as the referent), read with the previous-subject pronoun; only effects that provably act on that card are accepted (animate-previous `grant_until`, `pump`, `tap`, `add_counters` -- whose bare "on it" is stamped `previous_subject` -- `bind`/`for_each` wrappers of those, and a `create_delayed_trigger` capturing `previous_or_self`, which inside the rider captures the found card). +4: Emergent Sequence, Unlucky Cabbage Merchant, Savage Order, Nahiri, the Harbinger; 0 lost. `history_phrase`: "<object> you had enter the battlefield under your control this turn" is the same entry-event tally as "that entered the battlefield under your control" (Emergent Sequence). `search_this_way_self_shuffle`: "[You may] search ... and put it <dest>. If you search your library this way, put ~ on the bottom of its owner's library, then shuffle." (Unlucky Cabbage Merchant) = the search with `then_specs` AND the new `then_specs_if_none` (engine `SearchLibraryEffect`) both `shuffle_self_into_library`, since a search that finds nothing still happened (RULE 701.19b). Thawing Glaciers (a delayed trigger at the next cleanup step, which gives no priority) and Land Aid '04 (a sung song) stay unclaimed; Aang's Journey (two criteria in one search) too. A rider that names the source (`~`) or places counters on a group is refused: "on ~" parses exactly like "on it".
"1035": PAR-292 M7 -- a library search made by a player other than the ability's controller (RULE 701.19a, 101.4, 608.2c). `search_player` (`effect_rows/search_control_attach.py`): "<each player | each opponent | each other player | target player | that player | its controller> [may] search[es] their library for <criteria>, [reveal it,] put[s] it <dest>, then shuffle[s]" (also ending in the sentence "Then each player who searched their library this way shuffles.") is read as the controller's own plain search (every criterion, count and tail the plain rows read, "up to X" included) with only the acting player changed: a `for_each` over the players hands each one in as the searcher (`player: {of: iteration}`), "target player" is a real target who answers (`SearchLibraryEffect.target_searches`, beside `player_from_target`), and "that player / its controller" is `previous_target_controller` (gated on a preceding pick; the destroyed nonbasic land kinds now count as that pick, `CREATURE_TARGET_KINDS`). Pronoun rewording is checked (a leftover their / your / you refuses) and exactly one shuffle instruction is required. +14 cards in the probe pool: Jungle Wayfinder, Old-Growth Dryads, Veteran Explorer, Hired Giant, Boldwyr Heavyweights, Noble Benefactor, New Frontiers, Weird Harvest, Field of Ruin, Fertilid, Fertilid's Favor, Volatile Fault, Magmatic Hellkite, and Borderland Explorer (the existing "each player who did X this way" wrapper now finds its search body); Path to Exile and Boseiju, Who Endures (their "that card" pronoun) join outside the probe pool. 0 regressed, 0 changed IR among the 25,312 already-MODELED cards. Arcum Dagsson stays open (its first sentence, "target artifact creature's controller sacrifices it", is unclaimed).
"1036": PAR-292 M8 -- one library search made of several differently-qualified cards (RULE 701.19b, 701.20, 103.3). `search_multi_criteria` (`effect_rows/search_control_attach.py`): "search your library [and graveyard] for <a/an X card>, <a/an Y card>[,] and[/or] <a/an Z card>[,] [reveal them,] put them <into your hand | onto the battlefield tapped | into your graveyard>, then shuffle" = `search` with the new `criteria_each` list, one slot per "a/an ... card", each read by the plain criteria grammar (colour, subtype, Aura, basic, a named card; an X bound or a mixed destination stays unclaimed). Engine: `SearchLibraryEffect.criteria_each` / `RulesEngine._request_search` / `_next_slot_search_choice`: the player is asked slot by slot for at most one card matching that slot, every slot may be declined (a search for a quality may find nothing), a card found for one slot is not offered for another, a slot nothing matches is skipped, and the library is shuffled once after the last slot (also when nothing was found). +10: Conflux, Shard Convergence, Gem of Becoming, Krosan Verge, Corpse Harvester, Axgard Armory ("and/or"), Lotuslight Dancers (into the graveyard), Aang's Journey (the kicked `if_else` branch), Journey for the Elixir (library and graveyard, a named slot), Alpine Houndmaster ("a card named A and/or a card named B"). `search_union`: "search your library for an <A> or <B> card, <tail>" with A / B one word each (card type, subtype, Aura, "basic land") = `{"or": [{type: A}, {type: B}]}`, the tail parsed as the plain "a card" search exactly like `search_basic_or_subtype`: Shrine Steward, Sun-Spider Nimble Webber, Deadeye Quartermaster, Sazh Katzroy, Treefolk Harbinger (shuffle then top), The Cave of Two Lovers, The Huntsman's Redemption. Two card types or land names ("an artifact or creature card") are left to the plain row's own type list: `search_union` sits after it and writes a list too, so no existing IR changes. +17 probe-pool cards at 1036 (Magda, Brazen Outlaw and Open the Armory outside the probe pool also parse), 0 lost; 0 changed IR among the 25,329 already-MODELED cards.
"1037": PAR-292 M9 -- a search whose found cards are exiled, and two qualities on one card (RULE 701.19, 406, 205.2-205.4). `search_exile` (`effect_rows/search_control_attach.py`): "search your library for <criteria>, [reveal it,] exile it/them, then shuffle" is read as the plain search with the exile clause respelled as a put-clause and only the destination swapped to `exile`, so every criteria and count the plain row reads ("three cards", "any number of land cards") is shared; the gate already stamps `track_exiled_with` on a search to exile beside a linked-name reader (Strata Scythe's imprint). The criteria grammar gains a second type word ANDed with the first (`type` + `all_types`: "an artifact creature card"), a second subtype word ("a spider hero card") and the supertype qualifier "snow" ("a snow land card"). +9 probe-pool cards: Foresight, Manipulate Fate, Mana Severance, Selective Memory, Strata Scythe, Sphinx Summoner, Into the North, Spirit of the Aldergard, Radioactive Spider. 0 regressed, 0 changed IR among the 25,348 already-MODELED cards. Hero's Uncle ("a legendary team-up creature", no "card") and The Champion ("that isn't a creature", a different tail) stay open.

"1032": MEC-151, MEC-153 and MEC-152. Bind printed Plot, Enlist and Outlast to their rules actions. Parse self-scoped becomes-plotted and enlists-a-creature heads, plus general and self-scoped Outlast activation heads. RULE 702.170, 702.154, 702.107.

"1033": MEC-154–160. Final chapter firing and completion, linked regeneration and phasing, public standing reveals, current-visit counter and damage history, library-top/color-dominance/starting-life conditions, and per-recipient anthem amounts. +46 newly covered, 0 coverage losses against 1032.

"1038": Merge MEC-151–160 (mechanic branch 1032–1033) into the PAR branch after PAR-292 M9 (1037); entries 1032–1033 record parallel branch histories. No new parser behaviour.

"1039": PAR-292 milestone 10: the search tail shapes. (A) "... then shuffle and put those cards on top in any order" joins `search_shuffle_then_put_top` (the pick order is the player's order, RULE 701.19e: the shuffle comes first, so the found cards stay on top): Congregation at Dawn, Dwarven Recruiter, Insidious Dreams (count X over the existing discard-X additional cost). (B) `search_discard_random` row: "search your library for <criteria>, [reveal it,] put it into your hand, shuffle, then discard a card at random" and Wild Research's "... and reveal that card. Put it into your hand, then discard a card at random. Then shuffle." = the plain tutor to hand with the random discard as its own follow-up (`then_specs`, and `then_specs_if_none` because the discard still happens when nothing was found, RULE 701.19b); Reckless Handling's "If an artifact card was discarded this way, ~ deals 2 damage to each opponent" rides the existing this-way window over that search. Curse-Marred Demon, Wild Research, Reckless Handling. (D) `search_split_destination` widens to "and put 1 ... and the other / the rest ..." with an "and/or" subtype union, the rest as the fallback destination; `search_conditional_replacement` accepts a "Then shuffle." sentence between the pair (Nissa's Pilgrimage, Navigation Orb). (E) The player-count phrase `controls_compared` (PAR-284 M17) reads the "players" scope ("the number of players who control more lands than you") and an "at least N more" margin (`where.margin`, default 1, spec-validated, `player_counts.DEFAULT_COMPARE_MARGIN`): Oreskos Explorer, Surveyor's Scope. +10 probe-pool cards (+ Goblin Recruiter outside the pool, via the "in any order" tail), 0 regressed, 0 changed IR among the 25,409 already-MODELED cards.
"1040": PAR-292 milestone 11: the inspection half starts with the "look at / reveal the top N, take some, rest on the bottom" dig (`catalogue/dig.py`, one `inspect_top_choose`). The criteria grammar gains a per-item numeric bound ("a creature card with power 2 or less / 5 or greater", toughness, mana value: `max_power` / `min_power` / ..., an "or less / or greater" is no longer split as an alternative), the plural union ("up to 2 instant and/or sorcery cards", "all creature and land cards", "any number of creature and/or land cards": `parse_criteria(union_and=True)`, only under a plural quantity), the one-of-each pick "a creature card and/or a land card" (the engine's `distinct_card_types`, RULE 205.2a; real card types only), "a creature card of the chosen type" (`all_types` with the `chosen_type` placeholder the effect already resolved), and "put it on top of your library" as a pick destination. "On the bottom of your library in any order" is now `rest_destination: library_bottom_order` (RULE 401.4: the player orders the pile; engine `_handle_rest_inspected` opens the existing bottom-ordering choice) instead of the random shuffle, which stays for "in a random order". Militia Bugler, Squad Rallier, Star Charter, Living Phone, Mayael the Anima, Gift of the Gargantuan, Uncovered Clues, Lair Delve, Torsten Founder of Benalia, Tazri Beacon of Unity, Benefaction of Rhonas, In the Presence of Ages, Pieces of the Puzzle, Relentless Pursuit, Icon of Ancestry, Brass Herald, Silhana Wayfinder.
"1041": PAR-292 milestone 12: the dig whose pick is exiled and then cast / played, and the shared-creature-type pick (`catalogue/dig.py`, `catalogue/casting_window.py`). (A) "You may exile a `<kind>` card from among them" / "exile 1 [of them] [face down]" (with "and put the rest ..." or the rest sentence) is the dig's pick with action `exile` / `exile_face_down` (RULE 406.3: set after the move, shown to its owner only) and its window sentence ("Until end of turn, you may cast the exiled card [without paying its mana cost]", "you may play the exiled card this turn", "For as long as it remains exiled, you may cast it [if it's a creature spell]") is `placed_effects`: `parse_pick_cast_window` reuses the pair grammar of `parse_exile_cast_window` behind a synthetic one-card exile and stamps `from_previous` on the `cast_window_exiled_pool`, whose new pool is the card the pick exiled (`GameContext.previous_targets`, face-down included; the window runs only when something was picked, RULE 608.2c). A trailing "if it's a `<type>` spell" is the window's `card_filter`. A bare exile pick without a window, a plural pronoun ("them"), and a cast condition beyond a spell kind stay unclaimed. (B) "a card that shares a creature type with it / ~ / that creature" is the new `card_query` key `shares_creature_type_with` (RULE 205.3m): the parser emits the placeholder `source` / `trigger_creature`, `InspectTopChooseEffect._resolved_criteria` resolves it to the reference's layer-derived creature types as the dig resolves (a changeling card matches any non-empty list, an unresolved placeholder matches nothing), and the gate refuses the placeholder outside a triggered ability (`_dig_x_ok`). Djeru and Hazoret, Vivien Champion of the Wilds, Tajuru Paragon, Conjurer's Mantle. +4 probe-pool cards, 0 regressed.
"1042": PAR-292 milestone 13: "shuffle ... into library" effects (RULE 701.24a, 108.3, 608.2c). (A) `shuffle_target_into_library` row (`effect_rows/tap_return_zones.py`): "<target>'s owner shuffles it into their library", "the owner of <target> shuffles it ...", "choose <target>. Its owner shuffles it ..." = `return_to_library` with the new `position: "shuffle"` (`ReturnToLibraryEffect._place`: the card goes into its owner's library and that library is shuffled); the ", then draws N cards" tail becomes a `draw` whose new `player: "previous_target_owner"` is the owner who shuffled (Oblation: the owner, not the caster, draws). The self row (`search_control_attach.py`) gains "~'s owner shuffles it into their library [and draws N cards]" (the draw's `player: "source_owner"`, Gandalf), "shuffle ~ into your library" (Guan Yu) and the Aura imperative "shuffle enchanted creature into its owner's library". (B) `shuffle_own_graveyard` row (`pump_stats.py`): "shuffle your graveyard into your library" = `shuffle_graveyard_into_library`; `return_from_graveyard_shuffle_up_to` row: "[you may] shuffle up to N target [type] cards from your graveyard into your library" = the bounded optional bottom-and-shuffle pick; the hand-and-graveyard row also reads "graveyard and hand" and the imperative. (C) `shuffle_hand_draw_that_many` row (`draw_discard_cast.py`): "[each player] shuffle[s] the cards from [your / their] hand into [your / their] library, then draw[s] that many cards" = `shuffle_hand_and_graveyard_into_library` with `graveyard: false`, `draw_that_many: true` (each player draws their own hand size). Engine: a self-milled trigger ("when this card is put into your graveyard from your library", `milled_source`) now functions from the graveyard whatever its effect is (it was enabled only for a self-return, so Gaea's Blessing never fired). Blitz Hellion, Lightning Shrieker, Cerulean Sphinx, Ominous Cemetery, Living Library, Deglamer, Unravel the Aether, Oblation, Dramatic Accusation, Stay Hidden Stay Silent, Feldon's Cane, Archangel's Light, Gaea's Blessing, The Mending of Dominaria, Wand of Vertebrae, Put Away, Cathartic Parting, Devious Cover-Up, Finale of Revelation, Gandalf Wandering Wizard, Guan Yu Sainted Warrior, Whirlpool Rider / Drake / Warrior, Winds of Change.
"1043": PAR-292 milestone 14: another player's library dug until a hit (RULE 701.20a, 110.2, 401.3). New `effect_rows/reveal_until_other.py`: "<its controller | that creature's controller | that player> reveals cards from the top of their library until they reveal a <type> card [/ until a <type> card is revealed], [that player / they] puts that card onto the battlefield / into their hand, then shuffles the rest into their library / [puts] the rest on the bottom of their library in a random order" = `dig_until` with `digger: previous_target_controller` (offered only behind a clause that took a permanent, `previous_subject`), the same wording with "target player / target opponent" = `digger: facing` plus a `target_kind`, and "... then puts those cards into their graveyard" = `hit_destination: graveyard` + `rest_destination: graveyard` (new in `_place_dig_hit`: the hit goes with the rest). `for_each` "<creature> exiled this way, its controller reveals ... " (`_for_each_this_way`) = the same dig with the new `digger: iteration_item_controller` (the loop item's last-known controller digs their own library, once per item), and the whole-clause "Exile N target creatures. For each of those creatures, its controller reveals ..." row. Own-library `reveal ... until you reveal a <type or nonland> card, then put all cards revealed this way into your hand` = `dig_until` with the new `rest_destination: hand` (`_hand_remaining`). "In any order" bottoms (Proteus Staff), a hit put under the ability controller's control (Smeagol, Tasha, Jhoira, M'Odo), counted digs (Mind Funeral), "shares a card type with it" hits and a controller-sacrifices head (Shape Anew) stay unclaimed. Blessed Reincarnation, Chaos Mutation, Divergent Transformations, Destroy the Evidence, Balustrade Spy, Undercity Informer, Treasure Hunt; the player-scope adapter reads "each opponent reveals ..." through the target-player row, which also claims Consuming Aberration (Polymorph and Transmogrify now parse-claimed too).

"1044": MEC-161–163 (RULE 508.1c, 508.1h–k, 509.1b, 509.1d–g, 611.2a). Combat restrictions can collect sacrifice, return, tap and life costs across a declaration. Floating mana and life taxes use the existing duration clocks. Companion conditions check qualifying creatures in the declaration. The existing tapped-entry and untap restriction paths now also read their combined wording.
"1044": PAR-292 milestone 15: a card dug out of another player's library that the ABILITY CONTROLLER takes (RULE 110.2a, 108.3, 701.20a), and the comma spelling of a look-at-the-top pick with an exiled rest. Engine: `_place_dig_hit` honours `caster` for `battlefield` / `battlefield_tapped` hits (entrant controlled and announced by the caster, still owned by the digger; no new param, `dig_until` already had `caster="controller"`). `reveal_until_other.py` rows `reveal_until_{controller,target}_mine` ("... until they reveal a <type> card. Put that card onto the battlefield [tapped] under your control" + "then that player shuffles the rest into their library" / ". That player puts the rest of the revealed cards into their graveyard" / "and the rest into their graveyard" / "... on the bottom ... in a random order") and `reveal_until_{controller,target}_telemin` ("that player puts all non<type> cards revealed this way into their graveyard, then you put the <type> card onto the battlefield under your control", both type words must equal the dug type); `trigger_heads.active_player_phase_body` reads "that player reveals cards ... until ... . put that card onto the battlefield [tapped] under your control" as the step player's dig (Curse of Unbinding). `dig.py` `_PICK_OF_THEM_RE` reads ", and exile the rest" as `rest_destination: exile` and `party._DIG_RE` accepts the comma head (Browse). The hand-authored Smeagol Helpful Guide entry (own library, untapped, rest exiled) is deleted: the parser now claims it faithfully. Gains: Browse, Curse of Unbinding, Telemin Performance (+3, 0 regressions; Smeagol was already counted via its hand-authored entry); IR of the 25,480 already-MODELED cards unchanged, 4 new (the 3 plus Smeagol). Unclaimed on purpose: Jhoira (life loss equal to mana value; "historic permanent card" reads as every permanent type), M'Odo (announced-X hit quality, command-zone eminence), Thought Dissector, Tasha.

"1045": Merges both v1044 branches and adds MEC-164–166 (RULE 611.2a, 508.1c, 702.122a). Cast and named land prohibitions use next-turn windows. Prior-own-turn attack conditions retain battlefield visit identity. Arboria reads prior-own-turn spell casts and nontoken battlefield placements. Attached Crew prohibitions affect Creature payment eligibility.
"1045": PAR-292 milestone 16: the Cranial Extraction family's same-name sweep with a name taken from a card of the same spell (RULE 701.19, 701.23, 701.20, 608.2h). Engine: `SameNameSearchEffect` (`game/effects/name_reference.py`) gains `from_previous` (the name operand is the card(s) an earlier clause picked or exiled, `previous_targets`; several names are one sweep and one shuffle), `reference_filter` (Deicide's "if the exiled card is a God card" gates only the sweep, the lead exile happens either way), `condition` (read after the lead resolved: Invasive Surgery's delirium), `then_effects` (new `exiled_from_hand_follow_up`: "that player draws a card for each card exiled from their hand this way", counted from the hand cards measured when the sweep opened) and `zones`. Parser: `name_reference._sweep_specs` reads `<lead>. [if <cond>, ]search <its controller's | that player's | the ... of that spell's controller> graveyard, hand, and library for <all | any number of> cards with the same name as <that spell | that card | the chosen card | the exiled card> <and exile them | , exile those cards,> [then] that player shuffles[, then draws a card for each card exiled from their hand this way]` after the existing counter/exile/destroy rows; the lead is a targeted counter / exile / destroy or a hand pick ("target player|opponent reveals their hand[, then |. ]you choose <a card | a nonland card | a card other than a basic land card> from it [and exile that card]", or "up to X nonland cards ... and exile them" with "for each card exiled this way"), the pick riding `reveal_hand_choose_discard.then_specs`; a combat-damage trigger's "that player reveals their hand" arrives through the existing trigger-player referent. Gains: Deicide, Invasive Surgery, Lobotomy, Pick the Brain, Reap Intellect, Shimian Specter, Test of Talents (+7, 0 regressions). Unclaimed on purpose: Kotose (play permission over the exiled cards), Deadly Cover-Up (non-targeted pick from an opponent's graveyard behind a conditional additional cost), Haunting Echoes ("exile all cards from target player's graveyard other than basic land cards" has no row).
"1046": PAR-292 milestone 17: the Intuition-style "an opponent chooses N of the found cards, then split chosen / rest" search cluster (RULE 701.19, 701.20, 608.2d, 101.4). Engine: `search` gains `opponent_split` (`chosen_count`, `chosen_destination`, `rest_destination`, optional `chooser: "target"`), `distinct_keys` (the general form of `distinct_names`: name, power, toughness, mana value, card type, pairwise), `exact_count` ("you may search for exactly N": declinable only before the first find) and the `library_shuffled` destination; the finished search keeps its finds in their zones, reveals them, and hands the split to the existing `intuition_choose` pending choice owned by an opponent (the caster names which one when there are several, `offer_opponent_decision`; a targeted chooser is a RULE 115 target), after which `_finish_search` moves each pile and shuffles once. `not_name_reference` negates a frozen name operand ("cards not named ~"). Parser: rows `search_opponent_split` ("search your library [and graveyard] for up to N <criteria> with different names / powers | that don't share a mana value, power, toughness, or card type with each other [that each have mana value X or less] [and reveal them]. An opponent | Target opponent chooses M of those cards. Put the chosen cards <A> and the rest <B>, then shuffle | Shuffle the chosen cards into your library and put the rest <B>") and `search_exact_split` (Burning-Rune Demon's "you may search ... exactly N cards not named ~ that have different names"). Gains: Elemental Teachings, Realms Uncharted, Threats Undetected, Ecological Appreciation, The Karst, Enchanted, Burning-Rune Demon. Unclaimed on purpose: Gifts Given (the library owner chooses and the rest goes to the caster's hand), Emergent Ultimatum (exile, then free casts of the rest), Turtles Forever (outside the game).
"1047": PAR-292 milestone 18: the dig whose count is the firing event's quantity ("Whenever this creature deals combat damage to a player, look at | reveal that many cards from the top of your library", RULE 608.2h, 401.2). Parser: `_DIG_RE` (`effect_rows/party.py`) reads "that many cards from the top" as the dig's `count` operand `{"kind": "trigger_event", "field": <sentinel>}` (`dig.THAT_MANY_COUNT`); `gate._resolve_that_much_tree` swaps the sentinel for the enclosing trigger's payload field (the same `_THAT_MUCH_TRIGGER_FIELDS` table as "that much damage") and refuses it under any head that names no payload (a spell, an attack trigger), so the dig never reads 0; the ordered-bottom `look_top_select` shortcut is kept to literal counts. Engine, no new param: `inspect_top_choose.count` already measured an `effect_amounts` operand. Gains: Doomskar Warrior, Garruk's Harbinger, Gishath, Sun's Avatar, Glint Raker, The Key to the Vault (+5, 0 regressions, 0 changed IR over the 25,498 already-MODELED cards). Engine correction: `SameNameSearchEffect` with a failed `reference_filter` gate (Deicide on a non-God) now still shuffles the exiled card's controller, since "Then that player shuffles" is its own sentence (RULE 608.2c). Unclaimed on purpose: Symbiote Spider-Man (Find New Host), Choco (the attack count is not an event payload), Duelist's Flame (a granted trigger), Plunge into Darkness and Karn, Living Legacy ("any amount" payment).
"1048": PAR-292 milestone 19: the dig that casts for free, and the dig bounded by its own X (RULE 608.2g, 118.9, 305.1, 401.4). (A) "Look at the top N cards of your library. You may cast a [<type>] spell [with mana value <cap>] from among them without paying its mana cost. Put the rest on the bottom of your library in a random order." is one `look_top_cast_free` (`catalogue/dig.py` `_parse_cast_dig`; the Velomachus effect `LookTopCastFreeEffect`, generalised, no parallel action): the cap is `max_mana_value` (a literal, an `effect_amounts` operand through `count_phrase`, or X) with `mana_value_below` for "less than"; the cap may stand before or after "from among them"; a land is never offered (it is played, not cast); the count may be a "where X is ..." `bind`. The effect measures count and cap as it resolves. The engine default prompt no longer names instants and sorceries when the pick has no type. (B) "mana value X or less/greater" in a dig's criteria (`dig.MV_X_MARKER`, a bare "x" only in that spelling) is the dig's own count X: `parse_dig` refuses it when the count is not X, `where_x._bind_dig_criteria` rewrites it to `$n` with the count (both bind paths), and `gate._dig_x_ok` (now recursing into `bind` bodies via `_dig_params`) refuses an unbound X under a trigger and any "x" at all on `look_top_cast_free`. Gains: Cosmic Cube, Kiora Sovereign of the Deep, Perception Bobblehead, Hatchery Spider, Vivien's Arkbow, Keldon Flamesage, Saheeli's Directive (+7 probe-pool cards, 0 regressed; Emergent Woodwurm and Genesis Wave, hand-authored, now also parse; 0 changed IR over the 25,503 already-MODELED cards, 9 new). Unclaimed on purpose: Svella Ice Shaper (token ability), Aetherworks Marvel (energy), Genesis Hydra / Knickknack Ouphe (announced X under a cast / enters trigger), Kayla's Reconstruction ("up to X" picks), Birthing Ritual (sacrifice-bound X), Sunbird's Invocation ("from among cards revealed this way").

"1046": Merges both v1045 branches and adds MEC-167, MEC-168 and MEC-170. Printed and granted Fabricate, Afterlife, Modular, Frenzy, Poisonous and Outlast bind to executable abilities. Jump-start, Encore, Typecycling, Scavenge and granted Ninjutsu use their live zone and cost paths. Reveal costs retain the selected hand card’s mana value and publish the reveal.

"1049": Merge MEC-167, MEC-168 and MEC-170 (mechanic branch 1046, which itself merged PAR-292 M15–M16) into the PAR branch after PAR-292 M19 (1048); the two "1046" entries record parallel branch histories. No new parser behaviour.

"1050": PAR-292 M20, the exile-until dig with a free-cast window and the uncast cards to the bottom. "<that player | target opponent | you> exile[s] cards from the top of <their | your> library until <they | you> exile <a nonland | an instant or sorcery | a nonlegendary, nonland | a nonland card with mana value N or less> card. You may cast that card without paying its mana cost. Then <that player> put[s] the exiled cards that weren't cast this way on the bottom of <their | that | your> library in a random order." (and the "reveal ... put all revealed cards not cast this way ..." own-library spelling) is one `dig_until` with `hit_destination: cast_during_resolution`, `rest_destination: library_bottom_random` and `uncast_hit: library_bottom` (RULE 608.2g, 118.9, 401.4, 108.3). `casting_window.parse_dig_cast_free` gained the digger "that player" (`digger: event_player`, the damaged player under a combat-damage head; the gate's `_resolve_event_player_tree` keeps it only there, through the `event_player_events` marker) and the tail sentence; `RulesEngine.dig_until` hands the hit to the shared resolution play with every still-exiled revealed card as its `bottom_remaining` (the exact exile visits, the digger's library), so a cast hit is skipped and an uncast one goes down with the rest; `DigUntilEffect` reads the new digger. Gains: Chaos Wand, Dazzling Sphinx, Gríma Saruman's Footman, Treasure Keeper, Plargg Dean of Chaos. Unclaimed on purpose: Bismuth Mindrender (pay life as the alternative cost), Ryan Sinclair (a conditional free cast), Black Widow Super Spy, Collected Conjuring / Herald of Amity (an exile-the-top-N pool with a cast window), Sunbird's Invocation ("from among cards revealed this way" with a spell-mana-value count).

"1051": PAR-292 M21, the top of a library divided into two piles (RULE 700.3, 101.4, 701.20). "Reveal the top N cards of your library. An opponent separates those cards into two piles. Put one pile into your hand and the other into your graveyard", "reveal the top N cards ... and separate them into two piles. An opponent chooses 1 of those piles. Put that pile into ...", "look at the top N cards ... and separate them into a face-down pile and a face-up pile. An opponent chooses ..." and "target opponent / choose an opponent. they look at the top N cards of your library and separate them into a face-down pile and a face-up pile. Put 1 pile into your hand ..." are one `reveal_split_piles` (new params `count_selector`, `reveal`, `divider`, `face_down`, `opponent`); N is a number, "x plus 1" (the announced X) or "x, where x is the number of basic land types among lands you control". Four new rows (`revealed_piles.py`); the chooser of a face-down pile sees only its size.

"1052": PAR-292 M22, objects in a public zone separated into two piles (RULE 700.3, 101.4, 608.2c). New `catalogue/effect_rows/separated_piles.py` (six rows registered after `revealed_piles`), all one `separate_piles` (`game/effects/piles.py`, the `reveal_split_piles` choice flow with roles and per-pile fates): "separate all creatures | permanents target player controls into two piles. Destroy all creatures in the pile of that player's choice | That player sacrifices all permanents in the pile of their choice" (Do or Die, Liliana of the Veil's -6; "They can't be regenerated" flips the fate through the existing no-regeneration rider, `segmenter/effect_body.py`), "each opponent separates the creatures they control into two piles. For each opponent, you choose one of their piles. Each opponent sacrifices ..." (Make an Example), "separate all creature cards in your graveyard into two piles. Exile the pile of an opponent's choice and return the other to the battlefield" (Death or Glory), "each player separates all nontoken lands they control ... destroy ... chosen piles ... tap ... the other piles" (Bend or Break), "exile up to N target creature cards from graveyards. An opponent separates those cards ... put all cards from the pile of your choice onto the battlefield under your control and the rest into their owners' graveyards" (Boneyard Parley) and "exile up to N target permanent cards from your graveyard and separate them ... put that pile into your hand and the other into your graveyard" (Split the Spoils). `isa.py` maps `separate_piles` to RULE 700.3. No IR change for an already-MODELED card.

"1053": PAR-292 M23, the exiled top of the library as a casting pool with a cap and a bottom tail, the exiled pile one plays from, the library pile that yields one card and the multi-zone search that attaches on entry. (A) `casting_window._CAST_PAIR_RE` reads "you may cast up to N <type> spells [with mana value M or less] from among them without paying their mana costs" (`max_casts`, a cap that only a resolution-local offer can enforce, so a windowed "up to N" stays unclaimed), "an Aura spell" (`subtype: aura`) and the tail "[Then] put the rest | the exiled cards not cast this way on the bottom of your library in a random order" (`rest_to_bottom`, only behind an own-library top exile and a resolution-local window); the `exile_cast_window` row reads the third sentence. `CastWindowFromExiledPoolEffect` hands the offer to the shared resolution play with `max_casts` and the whole exiled batch as `bottom_remaining` (RULE 608.2g, 401.4); `_request_resolution_play` / the repeat follow-up carry the cap and the bottom step through every round, so the bottom follows the last offer instead of the first cast (`keep_bottom`). Collected Conjuring, Herald of Amity (its hand-authored ETB was the old draw-eight simplification and now carries the parser's own specs). (B) `separated_piles`: "Exile the top N cards of your library. An opponent separates those cards into two piles. You may play lands and cast spells from one of those piles. If you cast a spell this way, you cast it without paying its mana cost." is `exile_top_of_library` plus `separate_piles` with the new fate `play_free` (the controller chooses the pile, the chosen pile is offered through the resolution play with repeat, the other stays exiled): Brilliant Ultimatum. (C) `revealed_piles`: "Reveal the top N cards of your library and separate them into two piles. An opponent chooses one of those piles. Put a card from the chosen pile into your hand, then put all other cards revealed this way on the bottom of your library in any order." is `reveal_split_piles` with `fate: pick_one_rest_bottom` (the owner picks one card of the chosen pile through `library_to_hand`, every other revealed card goes down through the shared "any order" bottom step; an empty chosen pile sends all of them down): Truth or Tale. (D) `search_zone_put` reads "... onto the battlefield attached to ~" as the combined-zone search with `then_specs: [attach(source, mover created)]` (the found Aura is the follow-up's referent, RULE 303.4f): Boonweaver Giant, Runed Crown. IR of every already-MODELED card unchanged. Unclaimed on purpose: Arachnus Spinner (attached to a target creature plus an extra cost), Agency Outfitter (two named slots), Fang-Druid Summoner ("with no abilities"), Mishra Artificer Prodigy ("same name as that spell"), Say Its Name (graveyard-exile cost), Whims of the Fates / Stand or Fall / Fight or Flight / Raging River / Camouflage (piles).
"1054": PAR-292 M24, a search of ANOTHER player's library by the controller (RULE 701.19a, 401.2, 400.3, 608.2c). (A) `search_other_library` ("search target opponent's | player's library for <cards> and exile them / put them into their graveyard / put it onto the battlefield under your control. Then that player shuffles.") now reads an amount-bound count, "for x cards | up to x cards, where x is the number of <phrase>, and exile them": the phrase is read by `parse_amount_phrase` (cards in your hand, Swamps you control) and bound to the count by a `bind` (`$n`, the `where_x` idiom), measured for the searcher as the effect resolves; an X count without its "where x" measurement, or a measurement without an X count, stays unclaimed (Neverending Torment, Nightmare Incursion). (B) `segmenter.effect_body` peels a lead instruction off such a search in one sentence, "<instruction>, then search target opponent's library for ... Then that player shuffles." (`SEARCH_OTHER_LIBRARY_LEAD_RE`; an if / when / unless lead is never peeled, so a gate keeps covering both instructions), because the sentence splitter would otherwise cut the shuffle sentence from its search: Life's Finale. (C) `name_reference._choose_target_library_search_specs`: "Choose target permanent an opponent controls. Search that player's library for a card with the same name and put it onto the battlefield under your control. Then that player shuffles." is `choose_targets` plus a `search` with `player: previous_target_controller`, the chosen permanent as the name reference, and the new `searched_by_controller` flag (`SearchLibraryEffect`: whose library vs. who looks through it and controls what enters; the found card stays owned by the library's owner): Mimeofacture. +4 cards in the probe pool: Life's Finale, Mimeofacture, Neverending Torment, Nightmare Incursion. Earwig Squad stays open (its search sentence reads, but "if its prowl cost was paid" has no engine flag: prowl is not a castable alternative cost here).

"1055": BUG-72, a parsed "target opponent" is the engine's `opponent` pool, never the plain `player` pool (RULE 102.3, 115.1: an opponent is another player, so the controller is neither offered nor accepted). `subgrammars.resolve_target_kind("target opponent")` returned `player`; it now returns `opponent`, the kind that edicts, hand-disruption and `life_loss` rows already emitted by hand. Rows that compared the resolved kind with `player` now accept both pools (`draw_discard_cast.PLAYER_TARGET_KINDS` for the look-at-hand / reveal-hand rows, the "gains that much life" row, `_DAMAGE_RECIPIENT_KINDS` for "deals damage equal to its power to target opponent"). 0 MODELED cards lost; every changed card is a correction of the target pool (52 cards, e.g. Bulwark, Brash Taunter, Hedron Detonator, Hired Claw, Sanguine Bond, Keeper of Secrets).
"1056": BUG-80: the reveal-until dig puts "the rest on the bottom of your library in any order" in the player's own order. `pump_stats._DIG_UNTIL_REST_RES` split "in a random order" (`library_bottom_random`, unchanged) from "in any order" (`rest_destination: library_bottom_order`, RULE 401.4); the engine's `dig_until` returns the exiled revealed cards to the library and opens the shared bottom-ordering choice (`_order_remaining_to_bottom`), no prompt for a single card. Recross the Paths, Clifftop Lookout, Atla Palani-shaped reveal-until-a-type cards (about 40).
"1057": BUG-79: a "reveal the top N" dig reveals (RULE 701.20a, 400.2). `catalogue/dig.py` `parse_dig` never set `reveal` on `inspect_top_choose`, so the inspected cards never reached `GameState.public_card_knowledge`. `parse_dig` now takes the first sentence's verb: "reveal the top N cards" / "reveal that many cards" sets `reveal: true` (the engine reveals every inspected card), as do the one-card reveal-and-branch dig (`parse_reveal_top_branch`) and the named "reveal the top N ... put all with that name into your hand" dig (`named_choice`); "look at the top N ... you may reveal a `<kind>` card from among them and put it into your hand" uses the existing `reveal_library_to_hand` action (only the pick is shown); a bare "look at" stays private. A reveal dig that would become `look_top_select` or `look_top_cast_free` (neither has a reveal step) stays unclaimed (0 cards today). Engine: `_handle_rest_inspected` syncs `public_card_knowledge` first so a revealed pick already in hand stays known when the rest re-enters the library. 0 MODELED cards lost, 0 gained; 170 changed IRs, all exactly one added `reveal: true` (54) or `library_to_hand` -> `reveal_library_to_hand` (116).
"1058": BUG-81: a revealing dig no longer moves its cards through the exile zone (RULE 701.20a, 406.1). `dig_until` takes `reveal: true` for "reveal cards from the top of your library until you reveal ..." (`pump_stats._reveal_until_type` and the Doctor / companion / Vehicle row, `reveal_until_other` for the controller / target-player wordings and Treasure Hunt, `casting_window.parse_dig_cast_free` when the verb is "reveal", the named-card dig of Demonic Consultation / Divining Witch): the revealed cards stay in the library (a `REVEAL` event each, no `EXILE`), a hit cast "from among them" is cast from the library, and only an instruction that itself exiles ("exile all other cards revealed this way", "Exile that card") moves cards to exile. "Exile cards ... until you exile" digs, cascade and discover are unchanged. Engine: `RulesEngine.dig_until(reveal=...)`, `_reveal_top_until`; `_request_impulsive_look` keeps the looked-at cards in the library. Full IR diff vs 1057 (35,493 cards, version-masked): 0 MODELED lost, 0 gained, 45 changed, each exactly one added `reveal: true` on a `dig_until` (Treasure Keeper, Plargg, Treasure Hunt, Hermit Druid, Transmogrify, Demonic Consultation, ...).
"1059": BUG-84: the "reveal until ... where X is that card's mana value" dig puts "the revealed cards on the bottom of your library in any order" in the player's own order (RULE 401.4). `pump_stats._reveal_until_amount` emitted `reveal_until` with `library_bottom_random` for both spellings; it now reads the "any" / "a random" group and emits `rest_destination: library_bottom_order` for "any order" (the hit still stays in the library, `hit_destination: library_bottom_random`, so the `+X/+0` body keeps reading it once the order is answered); the engine's `reveal_until_matching` already routed that rest through the shared `_order_library_bottom` choice. Full IR diff vs 1058 (25,598 MODELED cards, version-masked): 0 lost, 0 gained, 1 changed (Goblin Machinist: `library_bottom_random` -> `library_bottom_order`). The other `reveal_until` producers print only "in a random order".
"1060": BUG-83: a same-name sweep whose hand pick finds nothing still ends with "Then that player shuffles" (RULE 608.2c, 701.24a). The sweep's `reveal_hand_choose_discard` lead gains `shuffle_if_none: true` (`name_reference._sweep_specs`); the engine then shuffles the revealed player's library on every path that skips `then_specs` (empty or all-basic hand, X = 0, a declined pick) by queuing a `shuffle` with `player_id`. Full IR diff vs 1059 (MODELED cards, version-masked): 0 lost, 0 gained, 4 changed (Lobotomy, Pick the Brain, Reap Intellect, Shimian Specter: the pick gains `shuffle_if_none`; Pick the Brain also `shuffle_condition` = its delirium gate, which the empty-pick shuffle obeys).
"1061": BUG-73: a `<cost>: Add <mana>.` line is claimed only when every sentence after the Add clause is one the engine carries out (RULE 605.1a, 605.3a, 602.5d). The segmenter used to claim any such line whole (`MANA_EFFECT_RE.match`), so a rider the mana-ability builder never reads (a draw, a life gain, a delayed copy, "Activate only as a sorcery", a spend restriction outside the engine vocabulary, "...and that spell can't be countered") was dropped silently on a MODELED card. New `parser/oracle/mana_riders.py` is the single reader of those riders (moved out of `game/mana_abilities.py`, which now imports it): spend restrictions (`parse_restriction`), the activation limits (once each turn / during your turn / before attackers, "Activate only if `<condition>`" via `activation_condition_dict`), "`~` deals N damage to you", "You get N rad / poison / experience counters", "Put a `<kind>` counter on `~`", the spend / next-cast payoffs (`counter_mana_riders`) and the new "`~` doesn't untap during your next untap step" (`ManaAbility.skips_next_untap` sets `GameObject.skip_next_untap`); `mana_riders_executed` gates the segmenter and `tests/test_bug73_mana_rider_claims.py` checks, over the whole cache, that every claimed rider is carried by the engine's `ManaAbility`. Engine fixes found by that parity check: "This artifact deals 1 damage to you" (Talismans) now matches, and a raw "Activate only if this land entered this turn" (Mirrex, Flywheel Racer) is read as the normalizer's `~`. Full diff vs 1060 (parser_probe, 35,493 cards): 0 gained, 125 lost to UNMODELED (each carries an unexecuted rider), the 10 untap-skip lands stay MODELED and now behave.
"1062": BUG-75: a keyword line is claimed only when the engine does something with the keyword (RULE 702). `catalogue/keywords.KEYWORDS_WITHOUT_BEHAVIOUR` lists the recognised keywords with no consumer in the binder, the casting / combat / turn paths or the layer system (echo, rebound, soulshift, disturb, bloodthirst, craft, overload, sneak, squad, prototype, sunburst, awaken, extort, umbra armor, unleash, graft, assist, cipher, casualty, conspire, reinforce, champion, harmonize, freerunning, amplify, spectacle, ingest, provoke, recover, web-slinging, increment, ripple, prowl, epic, companion, impending, offering, gravestorm, aura swap, transfigure, plus decayed, cleave, aftermath, compleated, space sculptor, infinity, for Mirrodin!). `segmenter.is_keyword_line` rejects a line (or a comma token) opening on one (`names_inert_keyword`), `parse_keywords` still attaches the keyword, and the flag-shaped ones join `UNGRANTABLE_FLAG_KEYWORDS` (a grant or a token "with decayed" adds the slug and nothing else). Partner / Choose a Background (read by `services/commander_legality.py`) and the labelled abilities (Boast, Exhaust, Forecast, Power-up, Solved, Max speed) keep their claim. Full diff vs 1061 (parser, 35,493 cards): 0 gained, 509 lost to UNMODELED (503 with no hand-authored entry; the other 6 stay covered by their catalogue file). `tests/test_bug75_keyword_behaviour.py` fails if a refused slug gains an engine consumer.
"1063": BUG-85: a `<cost>: Add ...` line is claimed as a mana ability only when its Add clause is one `game/mana_abilities` builds an ability from (RULE 605.1a). `mana_riders.add_clause_readable` (called from `segmenter/line_rows_abilities.py` next to the rider check) refuses a symbol that is not a mana symbol (`{T}{T}`, `{∞}`, `{HR}`), "mana of different colors", an "any type" referent other than a land / Gate you control, an X mana in any combination sized by "Remove X counters" in the cost (the storage lands built a wrong one-of-each ability), and an X-combination over a subject the builder cannot count. The builder learned "any type that a land / Gate you control could produce" (Reflecting Pool, Naga Vitalist, Cactus Preserve, Plaza of Harmony), a clause with no closing period (Artist Alley), and a basic-typed land's own mana line (Murmuring Bosk). Full diff vs 1062 (parser, 35,493 cards): 0 gained, 15 lost to UNMODELED (Sole Performer, Mox Lotus, Mons's Goblin Waiters, Interplanar Beacon, Firemind Vessel, Guild Globe, Component Pouch, Crucible of the Spirit Dragon, Calciform Pools, Dreadship Reef, Fungal Reaches, Molten Slagheap, Saltcrusted Steppe, Axebane Guardian, Squandered Resources). `tests/test_bug85_add_clause_claims.py` fails when a claimed mana line yields no `ManaAbility`.
"1064": BUG-86: the card-level verdict reads every half the engine binds, not the front face alone. `gate.castable_back_half` names the other half of a split / aftermath / fuse, Adventure, modal DFC, transform or prepare card (`Card.back_face`, RULE 709.3, 716.2b, 712.8b, 712.6, 723.3c); `card_registry.card_coverage` / `is_card_covered` (the one rule, used by `api/cards.coverage_for` and so the saved-deck coverage, `scripts/coverage_report.py`, `deck_coverage.py`, `commander_tail_report.py`, `parser_probe.py`, `find_fragments.py`) call a card `MODELED` only when the front is and the back half is hand-authored (registered under its own name) or parser-`MODELED`; a hand-authored whole card stays trusted wholesale. `parse_oracle` itself still returns the front's verdict (only the registry knows a hand-authored half); Rooms and flip cards were already merged inside it. The ledger hash also keys on the back half's registration. Full diff vs 1063 (35,493 cards, card verdict = authored or MODELED): 0 gained, 123 lost to UNMODELED (split 31 of 106 incl. all 20 Aftermath backs, transform 56 of 401, adventure 20 of 171, modal DFC 14 of 101, prepare 2 of 72). `tests/test_bug86_every_half_verdict.py`.
"1065": MEC-171 (RULE 603.12 + 608.2h): a reflexive "When you do" payoff reads what the instruction before it moved. Engine: `_request_choose_objects(record_referent=True)` snapshots each pick onto the source's `cost_referents` before it moves (`cost_referents.CHOSEN_ACTION_REFERENT_KINDS`: discard, exile, sacrifice, tap); `_pay_player_cost` (the `pay_cost_then` payment, "sacrifice ~ unless you discard", ward) now makes a plain discard, a graveyard exile and a sacrifice the payer's own recorded choice (a plain discard used to throw away the last card of the hand and record nothing); `ActivationCost.exile_from_graveyard_other` ("another": the dying source is no legal pick); `enqueue_reflexive_trigger` snapshots the source's stamps onto `TriggeredAbility.cost_stamps` and `_place_trigger` copies them onto the `StackItem` (bound while it resolves; MEC-172 binds them while targets are announced); `ChooseObjectsEffect.record_referent`; filter key `shares_creature_type_with_referent` (`combat.matches_object_filter`). Parser: `gate._cost_referents_ok` admits a referent read where a `pay_cost_then` of the same ability pays that verb; `_action_when_you_do` reads a plain "Sacrifice a creature. When you do, ... that creature's power" as `choose_objects{record_referent}` plus a payoff on `sacrificed_cost_*` (a later "draw X cards" folds into the `bind`); `pay_cost_then` costs "exile another <type> card from your graveyard" (only when the payoff names the exiled card) and "discard a nonland card"; "When you discard a card this way" links like "When you do"; a payoff reading a recorded referent is a `then_trigger` (a real reflexive trigger on the stack) even without a target; "that shares a creature type with the exiled / sacrificed card" is a count-phrase tail. Full diff vs 1064 (parser_probe, 35,493 cards): +7 gained (Mount Velus Manticore, Resplendent Marshal, Minsc & Boo Timeless Heroes, Hypothesizzle, Serum-Core Chimera, Endemic Plague, Wolf of Devil's Breach), 0 lost. `tests/test_mec171_reflexive_referents.py`.
"1066": MEC-172 (RULE 601.2c + 603.3d): a target bound measured from an amount that exists when the targets are announced. Engine: `triggers_mixin._place_or_pause_trigger` / `_continue_trigger_multi_target` bind `ability.cost_stamps` while a reflexive trigger's targets are announced; `cost_referents` kinds `amassed` (`AmassEffect` records the Army) and `excess` (`ReflexiveTriggerEffect.record_excess`, stat `amount`); `count_selector` `cost_counters_removed` (the announced X of "remove X counters"); `legal_actions` offers `targets_by_x` when the bound reads the announced X; `artifact_or_enchantment_you_dont_control` frame honours `max_mana_value`. Parser: `where_x._MV_REFERENT_BOUND_RE` (MV bound from the discarded/exiled/revealed/tapped card, converge, excess), `subgrammars._STAT_REFERENT_AMOUNT` (power/toughness bound from a tapped/discarded referent, the amassed Army, counters removed this way), `costs_mana_limits._sacrifice_self_unless_then`, `_damage_excess_when`, an amassed-bound branch in `_action_when_you_do`, leading "until end of turn, gain control" steal; gate `_cast_payment_bounds_ok`, `_referent_bounds_announceable_ok`, `amassed` / `excess` in `_cost_referents_ok`. Full diff vs 1065 (parser_probe, 35,493 cards): +5 gained (Argentum Masticore, Grishnakh Brash Instigator, Simic Manipulator, Sundering Archaic, Unleash the Inferno), 0 lost. `tests/test_mec172_target_bounds_from_referents.py`.
"1067": MEC-174 (RULE 605.3a): the "Spend this mana only ..." vocabulary of `mana_riders.parse_restriction` widens, with the payment check (`game/mana_abilities._restriction_allows_cast` / `_allows_activation`) in the same change. New restriction kinds: `ability_only` ("to activate abilities [of <source>]", Omen Hawker, Cryptic Trilobite, Sunken Citadel, Soldevi Machinist, Shang-Chi), `type_list_spell` (a list of card types, subtypes or "colorless" joined by `,` / `or` / `and` / `and/or`, optionally with "or [to] activate an ability [of <source>]": Base Camp, Gallifrey Council Chamber, Woodland Weavemaster, Master of Dark Rites, Cormela, Sage of the Unknowable, Guidelight Optimizer), `spell` ("to cast spells", Klauth), `x_spell` ("spells with {X} in their mana costs"; unlike `contains_x` no ability qualifies) and `spell_from_zone` ("from your graveyard" / "from exile" / "from anywhere other than your hand", read off the card's zone while it is cast, RULE 601.2a; "your" binds `owner_id` at tap time through `resolve_restriction_owner`, shared with `your_commander`). The older "... or activate an ability of <source>" tail now checks the named source against the spell half (an unreadable source no longer claims). `ManaAbility.restriction` is what the segmenter claim and the engine both read, so a claimed shape is always one the payment enforces. Full diff vs 1066 (parser_probe, 35,493 cards): +23 gained (Automated Artificer, Avengers Tower, Base Camp, Cormela Glamour Thief, Cryptic Trilobite, Fili and Kili Joyous, Gallifrey Council Chamber, Guidelight Optimizer, Interdimensional Web Watch, James Wandering Dad, Lord of the Forsaken, Maelstrom of the Spirit Dragon, Master of Dark Rites, Omen Hawker, Purple Dragon Punks, Sage of the Unknowable, Shang-Chi Master of Kung Fu, Soldevi Machinist, Steelswarm Operator, Sunken Citadel, Seance Board, Villainous Hideout, Woodland Weavemaster), 0 lost. `tests/test_mec174_mana_spend_restrictions.py`.
"1068": MEC-175 (RULE 605.1a / 605.3b / 608.2c / 603.7 / 106.6): the BUG-73 rider shapes after a mana ability's Add clause become `ManaAbility` fields read through `mana_riders.py`, so the segmenter claims a sentence exactly when `game/mana_abilities.py` builds it and `tap_for_mana` (and a copied mana ability, RULE 707.10) runs it through `game/mana_ability_extras.py`. Shapes: "If <condition>, add <mana> instead." / "..., instead add <mana>." (`instead` + `instead_when`, resolved by `resolve_options`; the replacement is built by the line grammar; Urza lands, Leafkin Druid, Raucous Audience, Ilysian Caryatid, River of Tears, Gemstone Caverns, Command Mine / Power Plant, Tower Worker); "You gain N life." with an optional "If <condition>," (`gain_life`; Pristine Talisman, The Great Henge, Black Tom Cassidy, Avid Reclaimer); "Draw a card." (`draw_cards`; Chromatic Sphere, the Eggs) and "Draw a card at the beginning of the next turn's upkeep." (`delayed_draw_cards`, a `DelayedTrigger` on the stack, RULE 603.7; Astrolabe, Barbed Sextant); "If there are no <kind> counters on this land, sacrifice it." (`sacrifice_when_no_counters`; Peat Bog, Gemstone Mine, Sandstone Needle, Hickory Woodlot, Remote Farm, Saprazzan Skerry); "Activate only if" now reads through `mana_condition_dict` (the activation vocabulary plus "A or if B", "you control A, B, or C" lists, card-name conjunctions of two or more parts as `control_named`, and `control_same_name_at_least`; Dark Fortress, Gathering Place, Hidden Lair, Gleaming Bastion, Training Compound, Sceptre of Eternal Glory); spend / next-cast payoffs (`_spent_payoff_riders`): "when you spend this mana to cast <spell>, you gain N life / scry N / draw a card" (Scaled Nurturer, Lapis Orb of Dragonkind, Gilanra, Study Hall, Path of Ancestry) as a triggered `ManaRiderEffect`, "if that mana is spent on a creature spell, it gains haste [until end of turn]" as a keyword grant applied as the spell is cast (Arena of Glory, Generator Servant, Carnelian Orb of Dragonkind, Hall of the Bandit Lord), and Brass Infiniscope's next-cast "draw a card and gain half X life". `control_named` compares hyphen-insensitively (oracle "Urza's Power-Plant" vs the printed name). Full diff vs 1067 (parser_probe, 35,493 cards): +44 gained (Arena of Glory, Astrolabe, Avid Reclaimer, Barbed Sextant, Black Tom Cassidy, Brass Infiniscope, Carnelian Orb of Dragonkind, Chromatic Sphere, Command Mine, Dark Fortress, Darkwater Egg, Gathering Place, Gemstone Caverns, Gemstone Mine, Generator Servant, Gilanra Caller of Wirewood, Gleaming Bastion, Hall of the Bandit Lord, Hickory Woodlot, Hidden Lair, Ilysian Caryatid, Lapis Orb of Dragonkind, Leafkin Druid, Mossfire Egg, Path of Ancestry, Peat Bog, Pristine Talisman, Raucous Audience, Remote Farm, River of Tears, Sandstone Needle, Saprazzan Skerry, Scaled Nurturer, Sceptre of Eternal Glory, Shadowblood Egg, Skycloud Egg, Study Hall, Sungrass Egg, The Great Henge, Tower Worker, Training Compound, Urza's Mine, Urza's Power Plant, Urza's Tower), 0 lost. `tests/test_mec175_mana_riders.py`.
"1069": MEC-176 (RULE 702.30 / 702.46 / 702.54 / 702.44 / 702.101 / 702.98 / 702.147 / 702.58 / 702.115 / 702.39 / 702.191 / 702.69 / 702.72 / 702.38): twelve of the BUG-75 refused keywords leave `KEYWORDS_WITHOUT_BEHAVIOUR` because the engine now executes them, each on the real cards (`tests/test_mec176_keywords.py`). Binder (`binding/core.py`, `_KEYWORD_TRIGGERED_BUILDERS`; one ability per printed instance): Echo (`_kw_echo`, upkeep trigger whose intervening "if" reads `GameObject.control_since_turn` / `echo_settled_turn`, stamped on entry and by `control.gain_control`; payment is the shared sacrifice-unless-pay choice; dash costs "Discard a card" and "Sacrifice two lands" are claimed, any other dash cost leaves the line unclaimed), Soulshift, Extort (the shape Crypt Ghast's entry hand-authored, now a keyword spec), Graft (entry counters + the move-a-counter trigger), Ingest, Provoke, Increment (reads the cast event's `mana_spent`), Decayed (attack trigger arming an end-of-combat sacrifice; can't block via `combat.keyword_bars_blocking`), Champion (`keyword_mechanics.ChampionEffect` through the general object chooser + the linked-exile return). Entry (`casting_mixin`): Bloodthirst N / X (`_add_bloodthirst_counters`, damage dealt to opponents this turn), printed Sunburst (`_add_printed_sunburst_counters`, +1/+1 for a creature, charge otherwise), Unleash (an as-enters `ChooseEnterCounterReplacement` whose zero-count option declines; can't block while it has a +1/+1 counter), Amplify (`effects/amplify_entry.py`, a Devour-shaped as-enters hand reveal). Gravestorm copies per DIES event this turn (`triggers_mixin._collect_storm_triggers`). Grants: extort, decayed, provoke, ingest and increment join `GRANTED_TRIGGERED_FLAG_KEYWORDS` (Hunter Sliver, "with decayed" tokens); unleash, sunburst and gravestorm stay in `UNGRANTABLE_FLAG_KEYWORDS`. Still refused: ripple, epic, offering, conspire and the cost / designation keywords. Full diff vs 1068 (parser_probe, 35,493 cards): +207 gained, 0 lost (echo 50, soulshift 26, bloodthirst 21, sunburst 15, graft 13, unleash 13, extort 11, champion 11, amplify 9, ingest 8, provoke 8, increment 6, gravestorm 3, plus 14 cards that only hand out the keyword: decayed tokens and grants (Diregraf Horde, Ghoulish Procession, Wilhelt the Rotcleaver ...) and Hunter Sliver's provoke grant; Feral Throwback counts under both amplify and provoke).
"1070": MEC-176–179. Printed Ripple, Epic, Offering and Conspire now bind to their reveal, copy and payment paths. Printed Rebound, Overload, Sneak, Squad, Prototype, Awaken, Assist, Cipher, Casualty, Harmonize, Spectacle, Freerunning, Web-slinging, Impending, Prowl, Aura swap and Transfigure execute through the shared casting and choice pipeline. Overload verifies both readings of the spell body. Squad supports the repeatable discard and graveyard-exile costs. Disturb, Craft, Umbra armor, Reinforce, Recover and Aftermath bind their actual zones, choices and replacements. Companion stays unclaimed until MEC-144. The Add-clause gate accepts two different colored pips and storage-counter X now that both build payable mana abilities. The full-pool parser diff against v1069 measured 304 newly modeled cards and zero regressions across 35,493 cached cards.
"1071": PAR-291 (RULE 119.5 / 701.8): "<player>'s life total becomes <amount>" is one row (`life_loss._SET_LIFE_TOTAL_RE`) for "your" / "target player's" / "target opponent's" / "each player's" / "each opponent's" and a number, a fraction of the starting life total ("equal to your starting life total", "half ..., rounded up"), "the highest / lowest life total among all players" (measured once) or "the number of <objects> they control" (measured per player); `SetLifeEffect` gains `selector`, `measure_per_player`, `round_up` and an operand `amount`. "each player / each opponent discards their hand" and the wheel that draws "the greatest number of cards a player discarded this way" are claimed (`draw_discard_cast._MASS_DISCARD_HAND_RE`). The third-person "creates that many <tokens>" row (a trigger-event amount) is now imperative only, so a split-off "..., then creates that many" after a player-scoped discard is no longer claimed with a wrong amount (Awaken the Erstwhile stays unmodeled). Full diff vs 1070 (parser_probe, 35,493 cards): +14 gained (Arbiter of Knollridge, Biorhythm, Blessed Wind, Jace's Archivist, Magister Sphinx, Mindslicer, Myojin of Night's Reach, Repay in Kind, Shaman of Forgotten Ways, Sire of Insanity, The Darkhold, The Endstone, Vraska Relic Seeker, Whispering Madness), 0 lost. `tests/test_par291_set_life_total.py`.
"1072": PAR-291 M2 (RULE 701.17 / 701.21 / 101.4): the non-sacrifice edicts over "they control" are one row (`edicts._OWN_POOL_PICK_RE`): "<each player | each opponent | target player | target opponent | that player> exiles a <pool> they control" and "... returns a <pool> they control to its owner's hand", with the shared `edict_pool` vocabulary; a bounce must name the hand and an exile must not. "that player" is the firing event's player (a step's active player, a damaged player; the gate keeps it only under such a head). `SacrificeEffect.action` gains `return_to_hand` and the plain (non-"greatest") pick now honours `exile` / `return_to_hand`: the affected player picks from their own matching permanents, each in APNAP order, and "can't be sacrificed" does not stop an exile or a bounce. The "unless they pay" punisher takes the bounce spelling and a life payment ("that player returns a permanent they control to its owner's hand unless they pay 2 life", Blood Clock); `EachPlayerPayOrEffect` scope `event_player` now reads a step / damage head's player through `targeting.trigger_player_antecedent` when the event has no `player_id` (before, such a trigger silently asked nobody). Full diff vs 1071 (parser_probe, 35,493 cards): +7 gained (Blizzard Specter, Blood Clock, Curfew, Debt to the Kami, Doomfall, Early Winter, Sunken Hope), 0 lost. `tests/test_par291_own_pool_picks.py`.
"1073": PAR-291 M3 (RULE 701.13 / 701.8 / 305.6): three small player-scoped shapes. (A) "<each player | each opponent | target player | target opponent> exiles the top N cards of their library [face down]" is the existing library-exile slice (`draw_discard_cast._LIBRARY_EXILE_RE`), the subject now supplying the `exile_top_of_library` selector and target (the exiling player and the library owner are the same player), so the following cast / play rider and "if it's a land card" tail attach as they do for "exile the top card of target opponent's library" (Fathom Feeder, Thought Harvester, Dimensional Infiltrator, Knacksaw Clique, Ornate Kanzashi, Sifa Grent, Doom Reigns Supreme). (B) "<player> [reveals their hand and] discards all <class> cards" is one row (`_DISCARD_ALL_CLASS_RE`): `DiscardEffect.hand_criteria` is a `card_query` criteria (shared dig vocabulary; "multicolored" is the new `min_color_count` key, RULE 105.2c) discarded without a choice through `discard_matching(criteria=)`, after `reveal_hand` publishes the whole hand when the text says "reveals their hand" (Amnesia, Trapfinder's Trick, Shatter Assumptions). (C) `_CHOOSE_KEEP_TYPES_RE` also reads the choices after the pool ("chooses from among the permanents they control an artifact, a creature, an enchantment, and a land", Cataclysm) and "from the lands they control a land of each basic land type" (Global Ruin) on the MEC-127 `keep_types` machinery. Full diff vs 1072 (parser_probe, 35,493 cards): +12 gained, 0 lost. `tests/test_par291_m3_player_scoped.py`.
"1074": PAR-291 M4 (RULE 101.4, 608.2c, 109.5): the tempting offer and the shared damage draw. (A) `catalogue/tempting_offer.py` reads "<X>. Each opponent may <X'>. For each opponent who does, <X''>." (Tempt with Glory / Immortality / Reflections, Tempting Contract) as one body-level sequence: the controller's own sentences (absent for Tempting Contract), then a `bind` event window holding a `for_each` over the opponents that asks each one an `optional` run as the asked player (`optional.acting = "chooser"`; the chosen player is the choice's `acting_player_id`, so "you control" reads as that opponent) whose first step is the new `accept_offer` marker (fires `EventType.OFFER_ACCEPTED`), and the payoff, a `for_each` over the opponents filtered by `action_result` on that event (`player_action_outcome_specs`' machinery, now also counting `OFFER_ACCEPTED`). Every opponent decides in turn order before the payoff runs; the payoff count is the number who said yes. The opponent's sentence must equal the controller's last sentence with "you control / your" turned to "they control / their" and the payoff must equal it too (fail closed otherwise); a body that announces its own target is refused. Engine: `for_each over.carry_previous` keeps the previous clause's referent through the iteration frames ("a copy of that creature" for each acceptor), and `AddCountersEffect`'s group selector reads `acting_player_id` first. (B) `normalize._fold_shared_damage_draw`: "whenever ~ deals (combat) damage to <player>, you and that player each draw <a card | N cards | that many cards>" is read as "you draw X. that player draws X." (Black Widow, Diviner Spirit, Sergeant John Benton, Xyris); only a damage head names "that player", so Yume's assist trigger stays open. Full diff vs 1073 (parser_probe, 35,493 cards): +8 gained, 0 lost. `tests/test_par291_m4_tempting_offer.py`.
"1075": PAR-291 milestone 5: "each opponent exiles cards from the top of their library until <they exile a nonland card | they have exiled cards with total mana value N or greater [this way]>" with the controller's cast rider (RULE 701.13, 406, 108.3, 601.2, 202.3). One row (`effect_rows/dig_each_opponent.py`) emits `dig_until` with the new `digger: each_opponent` (`DigUntilEffect` -> `RulesEngine._dig_each_opponent`): every opponent digs their own library in turn order from the active player (RULE 101.4), the stop is either the shared dig predicate table (`casting_window.DIG_PREDICATES`) or the new running `total_mana_value` (a land adds 0; only this instruction's own exiles count), and `track_exiled_with` links the source to every exiled card (RULE 607.2a). Rider `hit_destination`: `exile` (none), `cast_pool_resolution` ("you may cast any number of spells from among those nonland cards without paying their mana costs": one repeating `play_during_resolution` choice for the controller over the hits) or `cast_pool_window` ("until end of turn, you may cast cards exiled this way without paying their mana costs": the free-cast window per exiled nonland card, the controller casting an opponent-owned card). `normalize._fold_each_opponent_dig_that_player` reads "until that player has exiled" as "they have exiled". Cards: Fevered Suspicion, Dream Harvest, Tasha's Hideous Laughter, Krang & Shredder (its linked "Disappear" pool reads the tracked exile). Not built: Bismuth Mindrender (cast "by paying life equal to the spell's mana value"), Black Widow Super Spy (counter-or-cast rider), Wand of Wonder (d20 result table, shuffle), Umbris (static "cards your opponents own in exile"), Guff Rewrites History, Seek Bolas's Counsel. Full diff vs 1074 (parser_probe, 35,493 cards): +4 gained, 0 lost. `tests/test_par291_m5_dig_each_opponent.py`.
"1076": PAR-292 M25 (RULE 401.4 / 701.20a / 701.24a / 603.4): four shared pieces. (A) `put_hand_cards_on_library` {count, position top|bottom}: "put N cards from your hand on top of / on the bottom of your library [in any order]" is one row (`draw_discard_cast._HAND_TO_LIBRARY_RE`) over the Brainstorm primitive (`RulesEngine.put_hand_cards_on_library`, `PutHandCardsOnTopEffect.position`); the pick order is the owner's order for the bottom too (`_request_choose_objects` now asks for the order when every hand card moves to the bottom), and `IF_YOU_DO_ANTECEDENT_TYPES` gains it ("you may put a card from your hand on the bottom ... If you do, draw a card", Fire Prophecy). (B) "you don't / do not control <objects>" in `static_condition` is `not` of the positive "you control <objects>" for every positive reading the grammar has (Errand-Rider of Gondor, Dire Tactics, Ego Drain, Takenuma Bleeder, Gutwrencher Oni, Scourge of Numai, Glimmer Seeker); engine fix: `control_legendary_subtype` accepts a card type as its noun ("a legendary creature") besides a subtype. (C) `reveal_any_number_hand_cards` takes a structured `card_filter` (`_REVEAL_ANY_NUMBER_HAND_RE`, shared `parse_object_phrase` quality) and "revealed" joins `_THIS_WAY_VERBS`: the pool reads `source.revealed_with_ids` (`effect_amounts.this_way_objects`), so "for each card revealed this way" / "the number of cards revealed this way" use the existing `this_way_count` bind (the Seer and Scent cycles, Rofellos's Gift; Metalworker's untargeted reveal-then-Add is a mana ability (RULE 605.1a) that cannot use the stack, so `gate._reveal_mana_ability_ok` leaves it and Sacellum Godspeaker unclaimed); `choose_objects` tolerates a `$n` count while a bind builds its target view. (D) a bare "shuffle your library" is the `shuffle` effect with `of_controller` (Soothsaying, Myr Mindservant, Madblind Mountain, Mind's Desire, The Great Juggernaut; the controller, not the active player). Not built: peeking at another player's top card (15 cards / 10 solo), "exile the top N cards" without "of your library" after a shuffle (Hazoret's Undying Fury), Random Encounter, Unexpected Results, Sacellum Godspeaker ("from your hand"), Arsenal Thresher and Kamahl's Summons (reveal replacement / each-player reveal), Into the Fire (any number to the bottom, "that many plus 1"). Full diff vs 1075 (parser_probe, 35,493 cards): +34 gained, 0 lost. `tests/test_par292_m25_hand_to_library.py`.
"1077": PAR-292 M26 (RULE 701.20 / 400.2 / 400.3 / 406.3): peeking at another player's top card. (A) `catalogue/inspection.py`: the look lead takes "target player's / target opponent's / each player's library" and "you may look at ..." (`optional_look`: a yes/no `look_gate` choice that shows nothing, redaction-checked in `_resolution_visible_library_ids`; a following "if you do," only repeats it), and after a one-card look a bare "[you may] put that card into their / that player's graveyard | on the bottom of that player's library" is the looker's own optional one-card choice plus a move (the card goes to its owner's zone, RULE 400.3). A look stays private (not in `public_card_knowledge`); only a reveal is public. Eye Spy, Lurking Informant, Draugr Thought-Thief, Precognition, Case the Joint. (B) `casting_window.py`: "look at the top card of <that player's | each player's> library, then exile it / those cards face down" is the face-down top exile it ends in, followed by the play window (`face_down_pool`: the window names exactly the cards that exile turned face down; every other exile pool still skips face-down cards); `ExileTopOfLibraryEffect` makes a face-down card of another library visible to the exiler only (`face_down_exile_viewers` explicit). The exile-window row is now `reading_aware` so "that player" reads through the trigger's referents. Extract Power, Rev. (C) `gate._that_player_head_ok`: under a SPELL_CAST head "you cast ..." the antecedent is the caster (you), not the opponent the printed "that player" means, so Blightwing Bandit stays unclaimed (the previous reading would have exiled your own card). Not built: Wand of Denial (pay-life rider), S.N.E.A.K. Dispatcher, Jace TMS / Edward Kenway / Gonti / Klaw / Medomai's Prophecy (other clauses). Full diff vs 1076 (parser_probe, 35,493 cards): +7 gained, 0 lost. `tests/test_par292_m26_peek_other_library.py`.
"1078": PAR-292 M27 (RULE 400.3 / 701.24a / 400.7 / 601.2c): owner-scoped multi-object library moves. (A) `effect_rows/library_owner_moves.py`: "shuffle | put ~ and <objects> into | on top of their owners' libraries[, then those players shuffle [their libraries]]" is one `return_to_library` with `with_source`: the source plus a RULE 115 creature target (with the shared quality slot, Floodpits Drowner's stun counter), a combat-relation group read before anything moves ("each creature it's blocking" = `blocked_by_source`, "each creature blocking or blocked by it" = `blocking_or_blocked_by_source`: Gomazoa, Vortex Elemental) or "up to N target cards from a single graveyard" (`same_graveyard`: Serene Remembrance). A "put ... on top" with the shuffle tail is a shuffle; without it a placement. Engine: `RulesEngine.shuffle_objects_into_libraries` moves each object to its own owner's library and shuffles each affected library once; a source that already left play (RULE 400.7) is not moved. "shuffle ~ and your graveyard into their owner's library" (Elixir of Immortality) is `shuffle_graveyard_into_library` with `with_source`. (B) The shared operand layer (`object_phrase._operation`) never distributes a source-moving body over a group or a plural pick, and never re-reads another noun (a land operand) as the creature the row names. (C) Choosing graveyard cards to shuffle in: `shuffle_target_graveyard_cards_into_library` takes "any number of" (Loaming Shaman) and the untargeted "you shuffle up to N cards from your graveyard into your library" (Stream of Thought, `own`); the picks are shuffled in with one `then_specs` shuffle instead of one shuffle per card (Quandrix Command now shuffles once). `condition_riders.LOOK_TOP_SELECT_RE` accepts an explicit "you look at the top N ..." (Witness the Future). Not built (single cards, singletons.md "Library residue"): Elixir (shuffle all nonland cards + "cards shuffled this way" life), Campfire, Time Spiral / Diminishing Returns (side clauses), Glimpse of Tomorrow; the "its owner shuffles it" cards fail on other clauses (Etrata, Fblthp, Inferno Hellion, Mirror-Mad Phantasm, Riftsweeper, This Is How It Ends). Full diff vs 1077 (parser_probe, 35,493 cards): +9 gained, 0 lost. `tests/test_par292_m27_owner_scoped_moves.py`.

"1079": PAR-292 M28 (RULE 701.23a / 701.23b / 701.24a / 701.20a / 201.2a): the multi-zone search. "search your graveyard, hand, and/or library for <criteria>. If you search your library this way, shuffle." is read through the library search grammar (`search_multi_zone`: the clause becomes "search your library for <criteria>, then shuffle" and only `zones` plus `choose_zones` are added, so named cards, "A and/or B" slots, reveal, destination and counts are the library search's own); the existing "library and/or graveyard" row (`search_zone_put`) carries `choose_zones` too and a "reveal it" in either now sets `reveal`. Engine: `choose_zones` makes `zones` the set the player may pick from. `RulesEngine._ask_search_zones` offers every combination of the zones worth naming (the library and hand whenever non-empty, a public zone only when it holds a possible find; one candidate means no prompt), the `search_zones` choice answers with the chosen zones, and only the chosen zones are looked through: the library is shuffled and `LIBRARY_SEARCHED` fired only when it was one of them, so a find from the graveyard alone leaves the library unshuffled. Naming only public zones makes the find mandatory (RULE 701.23b: only a hidden zone may be searched without finding a match). `card_query` gains `no_abilities` ("a creature card with no abilities", Fang-Druid Summoner); "with the same name as that spell" binds the SPELL_CAST event's object under a "you"-subject trigger and `_NAME_SEARCH` takes any zone union and "and put" (Mishra, Artificer Prodigy). Gained: Agency Outfitter, Fang-Druid Summoner, Mishra, Artificer Prodigy. Not built (each prints a second new clause, in `singletons.md`): Arachnus Spinner ("attached to target creature" on a search), Say Its Name (the cost "exile this card and two other cards named ~ from your graveyard"); The Five Doctors, The Hunger Tide Rises, Vision Quest carry other clauses. `tests/test_par292_m28_multi_zone_search.py`.
"1080": PAR-292 M29 (RULE 608.2c / 701.20 / 401.4 / 701.24a): the "from among them" picks after a dig. (A) one card per class slot: `dig.parse_pick_slots` reads "a <A> card[,] [and/or] a <B> card ..." (2 to 4 slots, subtype / qualified items) into `pick_slots` (one `card_query` dict per slot, `criteria` their `or` union); the engine generalises `distinct_card_types` into `pick_slots` (`RulesEngine._pick_labels`: a card stands for the slots it meets, `_distinct_card_type_assignment` finds a distinct assignment, so a Demon Dragon fills one slot only), threaded through `_request_choose_objects` / `inspect_top_n_choose` / `InspectTopChooseEffect` / `ChooseObjectsEffect` (the mill route, `draw_discard_cast._milled_pick_slots`, in the object-filter vocabulary: Sludge Titan). Harper Recruiter, Kaalia Zenith Seeker, Sludge Titan. (B) "reveal up to N / any number of <class> cards from among them, then put them on top of your library [in any order] and the rest on the bottom": the existing inspection grammar (`inspection.py`) only needed ", then put those cards on top" split into its own step and the ellipsis destinations ("on top of your library", "on the bottom in any order / a random order"): Fertile Thicket, Planar Atlas, Munda. (C) the only bound shape serving 3 solo cards is the "..., then shuffle" tail after a pick (`dig._SHUFFLE_REST_RE`, selection regex `, then shuffle`): the rest stays in the library, which is shuffled once (`library_shuffled`): Ajani Outland Chaperone, Famished Worldsire, Through the Forest Gate. The other "from among them" bounds (total mana value, "up to X", "different powers", snow permanent, a power-valued mana value cap, "mill that many") serve at most two cards each: `singletons.md`.
"1081": BUG-88 (RULE 102.3 / 115.1 / 115.4): "target opponent <verb>" announces an `opponent` target, never any player. The edict rows (`edicts._target_player_edict`, `_sacrifice_greatest_power`) emitted `target_kind: player` for "target opponent sacrifices ..." (the caster could target themselves); a shared `edicts._edict_target_kind` now maps the subject, and the draw (`draw_discard_cast._draw`), "exiles N cards from their hand" and "exchange life totals with target opponent" rows use `resolve_target_kind`. 43 cards changed IR (target_kind player -> opponent only, no verdict change).
"1082": PAR-293 (RULE 702.16a): characteristic changes can grant protection from a named color or colorless alongside other keywords through the existing layer-6 protection static.
"1083": PAR-293 (RULE 611.2c / 613.4b): the base-P/T row handles setting only power or toughness, leading fixed durations, and keyword grants. Target qualities remain in the target filter and group recipients are captured on resolution.
"1084": PAR-293 (RULE 109.5 / 613.4b): pronouns in temporary base-P/T changes read the previous target or created object when the clause establishes one, and decline an unresolved "it".
"1085": PAR-293 (RULE 608.2c): a leading "you may put ... counters" keeps its own scope when followed by a separate duration-first instruction (Sephiroth, Fallen Hero).
"1086": PAR-293 (RULE 400.7): temporary self base-P/T changes bind to the source's original battlefield visit.
"1087": PAR-293 (RULE 115.1 / 608.2b): an exact P/T adjective on a creature target uses equal lower and upper bounds on both current stats, checked at announcement and resolution. Applies to Pendelhaven, Aegis of the Meek and The Seedcore.
"1088": PAR-293 (RULE 107.3a, 603.4, 608.2h, 613.4b): characteristic changes snapshot the cast spell's mana value, the source's power and toughness, or announced X plus a constant. The source-type and cast-entry intervening conditions gate the trigger itself as well as resolution. Tested on Veiled Sentry, Woodcaller Automaton, and Fractalize.
"1089": PAR-293 (RULE 400.7, 608.2c, 608.2h): transformations snapshot counters on their source. The following damage shield reads the same source visit. A guarded counter placement can continue into a source transformation or quoted ability without splitting compound characteristic names.
"1090": PAR-293 (RULE 608.2c): check a source-type condition once for the complete effect sequence. Repeated Ascendant Spirit upgrades grant independent combat-damage triggers.
"1091": PAR-293 (RULE 109.5): the pronoun of a quoted ability grant inherits the counter recipient only when the preceding effect put counters on the source. A cast spell's pronoun stays unclaimed by the source-grant row.
"1092": PAR-293 (RULE 608.2h, 702.16k): characteristic changes can grant protection from opponents or from the cast spell's colors. The former follows control, with spell and ability controller checks for targets. The latter reads the live stack spell or its last known colors and retains the measured colors in the grant.
"1093": PAR-293 (RULE 702.6a, 514.3a): a characteristic effect that creates Equipment can grant Equip with a fixed mana cost. Cleanup checks state-based actions when the temporary type expires and schedules a further cleanup after any required priority window.
"1094": PAR-293 (RULE 608.2h, 701.27a, 611.2a): an untargeted counter recipient ("put three +1/+1 counters on a Cave you control") is the next sentence's "it", also across the recipient choice and repeated modes (Cosmium Confluence). "Turn target permanent you control to its other face" transforms the chosen permanent. A source characteristic change and a group keyword grant sharing one end-of-turn duration are read as two effects (Optimus Prime, Inspiring Leader).
"1095": PAR-293 (RULE 611.2a, 608.2c): a bare keyword grant after an antecedent ("Put a +2/+2 counter on target Chimera creature. It gains first strike.") lasts indefinitely for any plain keyword list, not only haste. A counter group that no counter can change ("each attacking creature", "each creature token you control") is the next sentence's "they", and a trailing "and untap it" keeps the counter recipient as "it".
"1096": PAR-293 (RULE 702.16a, 611.2): "<target/~> gains [flag keywords and] protection from <colour/artifacts/creatures/each color>[ and from ...] until end of turn" is one parked layer-6 protection grant (Crimson Acolyte, Keeper of Kookus, Tel-Jilad Defiance, Eldritch Immunity), +13 cards.
"1097": PAR-293 (RULE 107.1b, 611.2a): "<target> [gains <keywords> and] gets <+/-x>/<+/-x> until end of turn, where X is <amount>" takes free per-axis signs, an optional keyword grant and a leading or trailing duration (Warped Physique, Yuriko, Eldrazi Linebreaker, Fatal Frenzy, Strength in Numbers), +20 cards.
"1098": PAR-293 (RULE 107.1b, 611.2a): the "where X is" pump takes any pump subject (a group, "~", enchanted creature) and the source's own power/toughness as the measurement (Craterclaw Colossus, Elspeth Undaunted Hero, Roilmage's Trick, Charix, Storm Queen of Wakanda), +5 cards.
"1099": PAR-293 (RULE 613.4b, 702.16a): "<subject> has base power and toughness N/M until end of turn" (one `pt_set` parked for the turn, with "other than ~"), and "protection from artifacts / colorless or from the color of your choice" and "the color of its controller's choice" on the interactive protection pick (Flatline, Serendib Sorcerer, Sorceress Queen, Apostle's Blessing, Angelic Intervention, Razor Barrier, Jeweled Spirit, Pale Wayfarer, Wishmonger).
"1100": PAR-293 (RULE 613.7f, 611.2c, 613.4b): "<each creature | creatures> <you control | your opponents control | target player controls> lose(s) all abilities [and has/have base power and toughness N/M | and becomes a <colour> <Type> with base power and toughness N/M] [until end of turn]" is one locked-group `grant_until` (Sudden Spoiling, Vedalken Humiliator, Polymorphist's Jest); "you may have <target X | ~ | it | plural creature group> get/gain ..." reads as the plain pump or grant when no "if you do" downside rider follows, "you may have ~ become a N/M ..." and "you may have ~'s base power and toughness become N/M" fold to their plain rows (Cultivator of Blades, Akoum Battlesinger, Anointed Deacon, Angel's Tomb, Glint Hawk Idol, Mirkwood Meditator).
"1101": PAR-293 (RULE 608.2c, 603.5): "you may have <target creature | it | ~> get ... . If you do, sacrifice it/that creature at the beginning of the next end step." is one `optional` unit over the plain pump and the delayed end-step sacrifice, so declining skips both (Hazoret's Favor, Junkyo Bell, Attack-in-the-Box), +3 cards.
"1102": PAR-293 shadowing repair (no card change expected): the widened `pump_target_x_amount` yields to the older dedicated rows (`group_pump_count_selector`, `group_pump_other_source_power`, `pump_target_source_power`, `group_pump_devotion`) so their `amount_from_count_selector` pump stays the IR for those clauses (RULE 107.1b); the v1099 subject row is renamed `base_pt_until_eot_subject` (fallback for the older `base_pt_until_eot`) and locks its group (RULE 611.2c).
"1103": PAR-294 (RULE 614.1, 616.1, 615): "if <a|another> [colour/type] source [you control] | ~ | enchanted creature would deal [combat|noncombat] damage [to <a permanent or player | an opponent [or a permanent an opponent controls] | a player>], it deals double that damage | twice that much damage | that much damage plus N [to that ...] instead" is one `double_damage` / `additional_damage` replacement over the shared object phrase (`damage_modifier_statics`; new scope params `self_only`, `attached_only`, `exclude_self`, `source_filter`, `combat_only`, `noncombat_only`, `players_only`), also behind "as long as ..." and "max speed —" prefixes; Unbreathing Horde's one-sentence "prevent that damage and remove a +1/+1 counter from it" joins the Phantom shield. +20 cards.
"1104": PAR-294 (RULE 104.3, 614.1a, 614.5): "if you would lose the game, instead <body>" is a standing `lose_game_instead` replacement (`catalogue.loss_replacement_statics`; body = whatever `parse_effect_body` fully claims, untargeted) and "the next time you would lose the game this turn, instead <body>" a one-shot `next_loss_replacement` effect (`effect_rows/loss_instead.py`) installing a turn-scoped self-removing replacement of the controller's next loss event; Exquisite Archangel, The Golden Throne, Liliana's Other Contract, Stunning Reversal, Nira, Hellkite Duelist. Lich's Mirror stays unclaimed (the "shuffle ... all permanents you own into your library" body). +4 cards (Exquisite Archangel, The Golden Throne, Stunning Reversal, Nira).
"1105": PAR-294 (RULE 614.1a, 614.5, 603.12, 121.2): (A) "if a creature [an opponent controls | you control] would die this turn, exile it instead" as a spell/ability sentence is a `die_to_exile_this_turn` effect (`effect_rows/die_exile_turn.py`) parking the shared die-to-exile replacement on the controller until cleanup; Flaying Tendrils, Malicious Malfunction, Malicious Eclipse (Cry of the Carnarium's "put there from the battlefield this turn" sentence stays unclaimed). (B) The standing die-to-exile static takes a reflexive tail, "... exile it instead. When you do, <body>" (`catalogue.die_exile_statics`, `die_to_exile` params `then_trigger`, `nontoken_only`): Head of the Hunt, Nemata, Valentin. (C) "if you would draw a card, [instead] <body> [instead]" is a standing `draw_instead` replacement and "the next time you would draw a card this turn, <body> instead" a one-shot `next_draw_replacement` effect (`catalogue.draw_replacement_statics`, `effect_rows/draw_instead.py`; engine `game/effects/draw_replacements.py`); optional ("you may"), skip, targeted and card-drawing bodies stay unclaimed: Eruth, Tomorrow, Sages of the Anima, Underrealm Lich, Words of Waste/Wilding/Wind/Worship. (D) `LOOK_TOP_SELECT_RE` accepts "put N into your hand" without "of them" (Codecracker Hound, Faerie Snoop, Underrealm Lich's body). +16 cards (+17 before dropping Pursuit of Knowledge, an optional replacement).
"1106": PAR-294 (RULE 111.1, 111.5, 614.1a, 614.5, 616.1): token "create / be created" replacements. (A) "if 1 or more tokens would be created under your control, twice that many of those tokens are created instead" is `double_tokens` (Mondrak, Bard, Adrix and Nev, Elspeth Storm Slayer, Exalted Sunborn); (B) "if you would create a Food token, instead create a Food token and a Treasure token" is `additional_named_token` scoped by `only_token` (Bilbo); (C) "... those tokens plus a 1/1 green Frog creature token are created instead" is `additional_creature_tokens` with `fixed_amount` 1 (Quina); (D) "if 1 or more artifact tokens would be created under your control, that many 5/5 red Dragon creature tokens with flying are created instead" is `substitute_token` `from_artifact_tokens` (Draconic Visitor); (E) "if an opponent would create a Clue, they create a Blood instead" is `substitute_token` with `scope` opponents and a catalogue-named substitute (`named_token`, keeps Blood's own ability; Bloodspatter Vampire). Engine: `substitute_token` gains `from_artifact_tokens`/`scope`; `_finish_token_creation` builds a `named_token` substitute from the token database. +9 cards, 0 regressed, 27,072 / 35,444.
"1107": PAR-294 (RULE 608.2c, 601.2a, 601.2b, 702.143d): spell-conditional "instead" is the spell's own conditional alternative text, not a RULE 614 replacement, so it reuses the `if_else` override IR. New cast-record conditions in `static_rows/static_conditions.py`: "this spell was cast from a graveyard" (`was_cast_from_graveyard`), "this spell wasn't cast from your hand" (not `was_cast_from_hand`), "this spell was bargained" (`bargained`), "this spell was foretold" (`foretold`), "this spell's additional cost was paid" (`additional_cost_paid`). `_resolve_override_referents` keeps a token's "with <keywords>" rider when the replacement says "X of those tokens", and `_OVERRIDE_TARGET_RE` reads "target attacking or blocking creature". Plunder the Trollshaws, Twinned Vision, Increasing Savagery, Secrets of the Key, Tidings of War, The Final Days, Starnheim Unleashed, Kellan's Lightblades, Cinder Strike, plus additive riders Nibelheim Aflame, Retrieve the Esper, Ruthless Negotiation. +12 cards, 0 regressed.
"1108": PAR-294 (RULE 614.1, 616.1, 122.6, 119.3, 614.6): three open standing-replacement grammars. (A) `catalogue/counter_replacement_statics.py`: counter-placement modifiers over an open recipient phrase ("if 1 or more <kind> counters would be put on ~ / an army, goblin, or orc you control, that many plus 1 / twice that many / that many minus 1 ... instead") -> `double_counters` gained `recipient_filter`, `self_only`, `minus`, `half`, `opponent_effects_only` (a result of 0 cancels the event); Vorinclex/Halving Season "half that many ... rounded down". Caradora, Mauhur, Mowu, Loading Zone, Vizier of Remedies, Vorinclex Monstrous Raider. (B) "if damage would be dealt to you / ~, put that many <kind> counters on ~ / it instead" and Soul-Scar Mage's noncombat-damage-to-opponent's-creature form -> new `damage_to_counters` replacement: Force Bubble, Lichenthrope, Phytohydra, Soul-Scar Mage. (C) `catalogue/life_replacement_statics.py`: "if an opponent would gain life, that player loses that much life instead" and "if an opponent would lose life during your turn, they lose twice that much life instead" -> new `opponent_life_change` replacement; `lose_life` gained a replaceable `LIFE_LOSS` pre-event (`_finish_life_loss`): Plague Drone, Tainted Remedy, Bloodletter of Aclazotz. +13 cards, 0 regressed.
"1109": PAR-294 (RULE 614.1a, 614.1, 616.1, 120.3, 120.8): three standing-replacement shapes. (A) "damage that would reduce your life total to less than N reduces it to N instead" is a `damage_life_floor_static` static (`life_replacement_statics.damage_life_floor_specs`, `StaticMatcher("damage_life_floor")`; the engine reads it through `emblem_permissions.standing_damage_life_floor` beside Worship's floor, changing only the life lost, not the damage dealt) and its "until end of turn, ..." resolving form reuses the existing `damage_life_floor` effect (`effect_rows/life_floor.py`): Ali from Cairo, Fortune Thief, Sustaining Spirit, Angel of Grace. (B) The damage-modifier grammar (`catalogue/damage_modifier_statics.py`) gained recipient slots (you, ~, enchanted player, a creature you control, equipped creature: `recipient_scope` in `replacements._damage_recipient_scope_ok`), spell sources (`is_spell`), equipped-creature sources and the new `reduce_damage` replacement ("that much damage minus N", "half that damage, rounded down", "<N> or more damage ... deals <M> damage instead"): Goldnight Castigator, Ghosts of the Innocent, Lashknife Barrier, Divine Presence, Curse of Bloodletting, Benevolent Unicorn, Forethought Amulet, Inquisitor's Flail. (C) State-conditioned doublings (`life_replacement_statics.state_conditioned_replacement_specs`): "if you would draw a card while you have no cards in hand, draw two cards instead [and you lose N life]" (`draw_multiplier` `while_hand_empty`/`lose_life`) and "if you would gain life while you have N or less life, you gain twice that much life instead" (`gain_life_replacement` `life_at_most`): Blood Scrivener, Phial of Galadriel.
"1110": PAR-294 (RULE 614.1a, 614.1, 616.1, 609.7a, 611.2b): the damage-modifier grammar (`damage_modifier_statics.py`) takes a trailing "this turn" (a resolving effect `damage_replacement_this_turn` -> `InstallDamageReplacementThisTurnEffect` parks the same `double_damage`/`additional_damage`/`reduce_damage` replacement on the controller until cleanup; row `damage_replacement_this_turn` in `effect_rows/die_exile_turn.py`), the "any source" and "a creature" (recipient_scope `any_creature`) slots, "a <colour> instant or sorcery spell you control" sources, "double all damage that <sources> you control would deal" and Plated Pegasus's "prevent N damage that spell would deal" (a `prevent_damage` shield of N with `source_filter.is_spell`, RULE 615.7/615.12, so "damage can't be prevented" stops it). Equal Treatment, Goblin Goliath, Blind Fury, The Flame of Keld, Fire Servant, Plated Pegasus, Absorbing Man and Titania. +7 cards, 0 regressed.
"1111": PAR-296 (RULE 120.1, 120.3, 115.3, 601.2c, 601.2d, 303.4, 608.2h): five damage shapes of the `P2 Schaden` package. (A) `effect_rows/damage_copy.py::_DAMAGE_EACH_ANY_TARGETS_RE` ("~ deals N|X|N times X damage to each of two / up to N / X targets": the bare "targets" is RULE 115.4's any target; `shared.multi_target_params` gained `kind_override`; `x_multiplier` carries "N times X"): Furious Reprisal, Pinnacle of Rage, Chandra, the Firebrand, Myojin of Roaring Blades, Fall of the Titans, Firestorm, Crackle with Power. (B) "deals damage equal to **twice** its power" (`damage_equal_to_power` gained `amount_multiplier`, `effect_rows/costs_mana_limits.py::_DEALS_POWER`): Animist's Might, Polliwallop, Punishing Punch, Thing Swing, Duggan. (C) `damage_compound_role`: "N damage to <X> and M damage to you / its controller" as two damage effects (only the first half announces a target): Char-Dog, Daredevil's Billy Club, Spicy Oatmeal Pizza, Forge Devil, Neonate's Rush, Shocker, Unshakable. (D) mass damage "each A and each B" joins both noun phrases with the `any_of` filter (`_damage_group_union`), one recipient set so a dual-typed object is damaged once: Battle of Frost and Fire, Hour of Devastation. (E) an Aura's own "~ deals N damage to enchanted creature / enchanted artifact's controller" (`attached_host_damage`, recipient subjects `attached_permanent_object` / `attached_permanent_controller`): Fatal Attraction, Tilonalli's Crown, Gremlin Infestation; plus "target creature blocking it" without the relative clause (`damage_creature_blocking_source`): Flowstone Salamander, Godo's Irregulars, Goblin Javelineer.
"1112": PAR-296 (RULE 608.2d, 118.12, 120.1, 113.7a, 608.2h): "`<effect>` unless `<player>` has ~ deal N damage to them", the damage punisher. `catalogue/unless_damage.py::unless_damage_specs` (hooked first in `_parse_effect_body_stamped`) reads the one targeted main effect and builds an `optional` node: the chooser (the target's controller `{"of": "target", "as": "controller"}`, a spell target's controller, or the target player) is asked on resolution (`acting="chooser"`), accepting runs `damage` with the new `acting_player` selector (the source deals it, so prevention and redirection apply and the main effect is skipped even when it is prevented), declining runs the main effect as `else_effects`; `OptionalEffect` gained `unless` so the else body's target is announced with the ability. The pending choice is the shared `composite_optional` (state-held, snapshot/undo-safe, bots see it through `legal_actions`). `GameSession._dispatch` now also refuses answering another seat's choice in a priority (shared) game (`choice_not_your_pick`). Full-pool diff: +6, 0 regressed: Dwarven Driller, Lava Blister, Molten Influence, Dwarven Scorcher, Blazing Salvo, Skullscorch. Still open: Combustion Man / Craig Boone (amount from the target's power / "that much"), Pia's Revolution (a separate "target opponent"), Barbarian Bully ("a player").
"1113": PAR-296 (RULE 120.1, 109.5, 608.2b, 608.2h, 115.1, 601.2c, 400.7, 205.4a, 506.3): the one-sided bite and its riders, ten shapes of the `P2 Schaden` package. (A) `damage_equal_to_power` "... to **each of** N other target creatures / X target creatures and/or planeswalkers / up to X targets, where X is the number of times it was kicked" (`costs_mana_limits.py::_EACH_OF_RECIPIENTS_RE`; the effect gained `recipient_count` / `recipient_count_max` / `recipient_count_selector`, the dealer's amount goes to every recipient at once, a recipient that left is skipped, "other" is dealer-relative via `distinct`; `targeting.partition_targets` splits a flat list around the one requirement whose size is the announced X / kicker count): Betrayal at the Vault, Spinning Wheel Kick, Batroc the Leaper. (B) reciprocal back-hit: "if ~ / it's on the battlefield" is the new `source_on_battlefield` leading-if row (the ability does nothing once its source left, unlike the last-known-information bite), so the two-hit text of Durkwood Tracker and Stalking Yeti models as bite plus `previous_target` hit on `~`; Cyclops Gladiator's "you may have it deal ... If you do, that creature deals damage equal to its power to ~" is one `optional` unit (`effect_body.OPTIONAL_BITE_BACK_HIT_RE`, sequential per the ruling). (C) "destroy target land. If that land was nonbasic / a snow land, ~ deals N damage to the land's controller": the referent-type vocabulary gained `basic` / `nonbasic` (`is_basic`) and `snow` (`is_supertype`), including the article-less "that land was nonbasic" (Molten Rain, Choking Sands, Icequake). (D) "another target creature, planeswalker, or battle" is a target kind (`creature_planeswalker_or_battle`) and a bite's "another target" is `distinct` from the dealer (Cosmic Hunger, Tandem Takedown). (E) "~ deals N damage to target opponent and N damage to up to one target creature [or planeswalker]" as two requirements (`damage_compound_targets`: Rakdos Firewheeler, Burning Sun's Avatar). (F) "each <creature group> deals damage equal to its power to target creature / that creature" (`dealer_group` from the shared noun-phrase grammar; recipient `previous_target` for "that creature"): Bartz and Boko, Nissa's Judgment. (G) "target creature deals damage equal to its power to itself" (Wisecrack). (H) Chocobo Kick's "if this spell was kicked, the creature you control deals twice that much damage instead" (`amount_multiplier_if_kicked`). (I) "that spell's controller" after a counter (Ionize, Mindswipe); "the player or planeswalker it's attacking" for the attacker itself (Scorch Spitter, Rakdos Roustabout; also fixes `DealDamageEffect`'s `attacked_object` selector for a planeswalker defender, which read the wrong key, so Myr Battlesphere never hurt one); "target creature it's blocking" (Goblin Snowman). (J) "each attacking creature and each blocking creature" / "each blocking creature and each blocked creature" (the `blocked` adjective; the group guard no longer refuses a bare combat adjective): Warpath, Goblin Swine-Rider. Also "unless ... has ~ deal damage to them equal to its power" (`damage_equal_to_power` recipient `acting_player`): Combustion Man; and "~ deals damage to that creature's controller equal to the creature's power" after a destroy (`damage_prev_stat_to_controller`, a `bind` of the earlier pick's power): Agonizing Demise. Full-pool diff: +33, 0 regressed (27,150 -> 27,183), including Helldozer, Kamahl's Will, Roar of Jukai, Smite, Tattermunge Witch, Thermokarst and Invasion of Zendikar picked up by the shared rows.
"1114": PAR-296 (RULE 702.183, 611.2c, 603.5, 608.2h, 701.8b, 105.2, 115.1, 700.2, 120): conditional damage riders, grants and mass counts. (A) `until end of turn, <creatures you control / target creature> gain(s) <keywords> and "<quoted trigger>"` (`destroy_exile_counter._grant_quoted_ability_until_eot` gained the keyword prefix: the keywords are one more static of the same `grant_until`, the group case keeps `lock_group`, so creatures that enter later never gain it): Driven // Despair, Herd Heirloom, Dropkick Bomber (+ Gempalm Incinerator, Infuse with Vitality, Pain 101, Run Wild, Touch of Vitae). (B) "~ deals damage equal to <that spell's / the artifact's> <power / mana value> to <its / that artifact's> controller" after a counter or destroy (`damage_prev_stat_to_controller` generalised over spell / artifact / land / permanent nouns and mana value): Essence Backlash, Viashino Heretic. (C) `When you cycle this card, you may have it deal N damage to <X>`: the causative "may have it deal" peels to an optional trigger on the cycling line (`line_cycle_trig`; a target-less decline is offered): Solar Blast, Slice and Dice, Deem Worthy, Jund Sojourners. (D) `destroy target <creature>. If <that creature / a <colour> creature> dies this way, <rider>` (`catalogue/destroy_riders.py`): the rider is gated on the resolution's `permanents_destroyed_this_way` tally (an indestructible or regenerated creature does not "die this way") plus the colour of the pick; refuses any non-destroy first sentence: Kaervek's Purge, Cinder Cloud. (E) RULE 702.183 Tiered mode blocks (`modal.split_tiered_block`, `gate._process_tiered_block`: a plain choose-one with `modes["tiered"]` and per-mode `mode_costs`): Fire Magic, Thunder Magic, Ice Magic, Tifa's Limit Break. (F) "~ deals damage [to each <group>] equal to <count>" (the `where_x` equal-to rows accept a battlefield-group recipient, so the amount is measured once as it resolves, RULE 608.2h): Skyreaping, Thundercloud Shaman, plus Bloodfire Infusion through the same bind. (G) "target creature or planeswalker that's <colour>[ or <colour>]" respelled as the adjective form the object grammar already reads (`effect_body.colour_adjective_target`): Fry, Devout Decree, Noxious Grasp, Refute Destiny, Terminal Criticism.

"1115": PAR-296 close (RULE 602.5b): a quoted activated ability granted with "Activate only once." (Touch of Vitae) strips the `activate_only_once_marker` out of `grant_effects` into a `once_per_game` param on `grant_activated_ability` (`static_rows/granted_abilities.py`), which layer 6 passes to the granted `ActivatedAbility`; the marker had reached `grant_effects` as an unbindable effect since v1114 (caught by the full-cache bind check). No coverage change.

"1116": PAR-295 (RULE 205.2a, 400.7, 603.6c, 115.1, 208.1): graveyard returns and zone moves. (A) A graveyard pick naming any union of card types ("creature or enchantment card", "artifact, enchantment, or planeswalker cards", "instant and/or sorcery") is one generated target kind per subset of the eight card types, `<scope>_types_<a>_<b>` in alphabetical order (`targeting._GRAVEYARD_UNION_TYPES` builds the predicate and German label; the vocabulary is `spec.GRAVEYARD_UNION_CARD_TYPES`, the parser side `shared.GRAVEYARD_TYPE_UNION` / `_union_type_key`; older hand-named unions keep their keys). (B) "return to your hand / the battlefield [tapped] all <type> cards in your graveyard that were put there from the battlefield | anywhere this turn" (and Fell Shepherd's "that were put into your graveyard from the battlefield this turn") is the mass `return_from_graveyard` with the new `creature_filter` key `arrived_in_graveyard_this_turn` (`combat.matches_object_filter`: this visit's PUT_INTO_GRAVEYARD event of the turn, origin zone checked); the mass branch of `ReturnFromGraveyardEffect` now applies `creature_filter`. (C) "return [up to one] target <type> card and [up to one] target <type> card from your graveyard to <dest>" is two `return_from_graveyard` picks (`return_graveyard_pair`). (D) "with power N or less" on the multi-target and mass return rows. Version-masked probe diff vs 1115: +32 MODELED, 0 lost: Archenemy's Charm, Crime // Punishment, Crop Sigil, Divergent Equation, Dusk // Dawn, Faith's Reward, Fell Shepherd, Garna the Bloodflame, Gerrard's Hourglass Pendant, Gleancrawler, Graceful Restoration, Ishgard the Holy See, Metallurgic Summonings, Neva Stalked by Nightmares, No Rest for the Wicked, Pestilent Cauldron, Pharika's Mender, Possessed Skaab, Pull from the Deep, Repair and Recharge, Rescue Skiff, Restoration Specialist, Reveillark, Rewrite History, Scholar of the Ages, Shreds of Sanity, Smile at Death, Treasury Thrull, Triumphant Reckoning, Twilight Shepherd, Vampire Charmseeker, Wisdom of Ages. Tests `tests/test_par295_graveyard_returns.py`. The named mana-value shape already parsed; its cards (Can't Stay Away, Orzhov Charm, ...) stay blocked by rider sentences, not the slot.

"1117": PAR-295 (RULE 608.2h, 113.7a, 400.7, 202.3): "with lesser mana value" relative to the creature that died or was sacrificed. "return [another] target <type> card with lesser mana value from your graveyard to <dest>" (and Scrap Trawler's "return to your hand target artifact card in your graveyard with lesser mana value") sets `max_mana_value` to the new `targeting.TRIGGER_MANA_VALUE_LESS_THAN_BOUND` sentinel, resolved in `legal_targets` to the firing DIES/SACRIFICE event's last-known `mana_value` minus one (no firing event: nothing is legal). The rows (`return_from_graveyard_lesser_*`, `return_to_hand_from_graveyard_*`) require a firing-creature referent (group subject, or the self half of a compound "~ dies or another X dies" head); the plain row declines the phrase. The untargeted Death's Oasis form "return a creature card with lesser mana value than the creature that died from your graveyard to your hand" is a `choose_objects` pick with the existing `mana_value_less_than_trigger` (`return_own_graveyard_lesser_*`). Version-masked probe diff vs 1116: +6 MODELED, 0 lost: Death's Oasis, Havi the All-Father, Jackdaw Savior, Orah Skyclave Hierophant, Riveteers Ascendancy, Scrap Trawler. Tests `tests/test_par295_graveyard_returns.py`.

"1118": PAR-295 (RULE 303.4i, 301.5c, 205.3m, 601.2c, 608.2b, 701.20): (A) Aura / Equipment cards returned from a graveyard attached to a host. "return [any number of] target <Aura|Equipment|Aura and/or Equipment> card[s] from your graveyard to the battlefield attached to ~ / enchanted creature" sets `return_from_graveyard.attach_host` (`source` / `enchanted`, read when the effect resolves): an Aura that cannot legally enchant the host stays in the graveyard (303.4i), an Equipment with no legal host enters unattached (301.5c; Magnetic Snuffler's ruling). The type word "Aura and/or Equipment" / "Aura or Equipment" is a graveyard type (`graveyard_aura_or_equipment`). "return this card from your graveyard to the battlefield attached to target creature [you control] [with power N or less]" (Eagle's Rescue, Gryff's Boon) gives `return_self_from_graveyard` a `host_target` (a RULE 115 target chosen on activation; a host that is gone or cannot be enchanted leaves the Aura in the graveyard). New activation condition "~ isn't enchanted / equipped" (Hakim's "only during your upkeep and only if ~ isn't enchanted") reads `not source_enchanted` / `not source_equipped`. (B) "return two target creature cards that share a creature type from your graveyard to ..." sets `shared_creature_type` on the multi-target return (the existing `TargetSpec.shared_creature_type` relation, rechecked on resolution). (C) "look at the top card of your library. If it's a <kind> card, you may put it onto the battlefield [tapped]." is a one-card `inspect_top_choose` (not revealed; a miss or declined hit stays on top). Probe diff vs 1117: see the PAR-295 block. Cards: Eagle's Rescue, Gryff's Boon, Hakim Loreweaver, Magnetic Snuffler, Mantle of the Ancients, Raise the Draugr, Return from Extinction, Unbury, Into the Wilds, Mobile Homestead, Raiders' Karve. Known simplification: Mantle of the Ancients' "enchanted creature" is read from the Aura on the battlefield, not its last-known host when it left before the trigger resolved. Tests `tests/test_par295_graveyard_returns.py`.

"1119": PAR-297 (RULE 111.2, 111.10j-r, 303.7a, 704.5z, 107.3, 508.4, 608.2h, 614.1): four token shapes of the `P2 Spielsteine` package. (A) "create an X/X <colours> <type> creature token[ with <keywords>]" (`tokens_animate_misc.py::_CREATE_TOKEN_XX_SIZE_RE`, power and toughness the `"x"` holder) so the shared where-X binder (`where_x.bind_x_specs`) measures any amount phrase once as the effect resolves (608.2h): "where X is ~'s power / the greatest power among creatures you control / the number of creatures destroyed this way / the total power of the creatures sacrificed this way / the sacrificed creature's power / the number of counters on ~"; a bare "create an X/X ... token" takes the X paid for the spell or ability (Wurmcalling, Slime Molding). Cards: Flesh Carver, Miming Slime, Tumbleweed Rising, Kin-Tree Invocation, Arboreal Alliance, Seed Guardian, Grakmaw, Unwilling Vessel, Phyrexian Rebirth, Ooze Garden, Oviya Pashiri, Baru, Abzan Monument, Vulshok Factory, Promise of Power, Experimental Overload, Dance of the Tumbleweeds, Wurmcalling, Slime Molding, Kura the Boundless Sky, Mask of the Jadecrafter. (B) "... token[s] with <keywords> that's / that are attacking" (the untapped `attacking_only` suffix of the main create row; the token is put into combat without being declared, 508.4): Parhelion II, Inquisitorial Rosette, Sigiled Sword of Valeron. (C) two different tokens in one create, "create a A token with <kw> and a B token with <kw>" (`create_two_tokens`: each half is read by the ordinary token grammar and is its own creation for a token doubler): Wurmcoil Engine, Wurmcoil Larva, Forbidden Friendship. (D) predefined Role tokens: Cursed, Monster, Royal, Sorcerer, Virtuous, Wicked and Young Hero are Aura Role enchantment tokens in `data/tokens.json` (111.10j-r; `synthesize_token_card(is_enchantment=True)` without P/T now yields an Enchantment, not an Artifact); "create a <Role> Role token attached to [up to one] [other] target creature [you control | an opponent controls]" and the pronoun forms "... attached to it / that creature" (`create_role_token*`) are one `create_token` carrying `attach_host` (`target` with `attach_target_kind` / `attach_target_optional`, `source`, or `previous_subject`): the host is chosen first and the token enters already attached (one zone entry, RULE 303.4f; `RulesEngine.create_token(attach_to=...)`), and with no legal host (no target chosen for "up to one", host gone, protection from enchantments) no token is created at all (RULE 303.4g, official Role rulings). New SBA in `sba_mixin.py`: RULE 704.5z keeps only the newest Role per controller on a host (known limit: Roles attached at the same moment by a doubler are ranked by entry order, not by their controller's choice). Full-pool diff vs 1118: +60 MODELED, 0 lost (including Besotted Knight, Charmed Clothier, Charming Scoundrel, Cursed Courtier, Cut In, Eriette's Whisper, Faunsbane Troll, Gadwick's First Duel, Lord Skitter's Blessing, Monstrous Rage, Not Dead After All, Return Triumphant, Royal Treatment and the Role cards of the Wilds of Eldraine set). Tests `tests/test_par297_tokens_and_copies.py`. Still open: Brimaz's "that's blocking that creature", Role forms naming a for-each or a created Rat, the Questing / Huntsman / Chef Roles (not predefined), X sizes with a "chosen at random" or a life-total halving.
"1120": PAR-297 round 2 (RULE 111.10, 701.44, 707.2, 707.10, 702.40, 903.8, 121.1, 101.4, 303.4f, 514.2, 611.2c). (A) Predefined Map, Heartwood and Vibranium tokens: Map and Vibranium join `data/tokens.json` (Map: "{1}, {T}, Sacrifice this token: Target creature you control explores. Activate only as a sorcery."; Vibranium: indestructible, "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell."; Heartwood was already there) and all three enter `NAMED_TOKEN_WORDS`, so every Treasure-shaped create row reads them ("create a tapped Vibranium token", "create 2 tapped Heartwood tokens", "enters or attacks"): Cartographer's Companion, Spyglass Siren, Waterwind Scout, Sentinel of the Nameless City, Fanatical Offering, Storm Fleet Negotiator, T'Challa the Black Panther, Vibranium Mining Mech, Dora Milaje Elite, Shuri's Fabricator, The Great Mound, Aerid Konstrari, Hungering Puppetbeast, Konstrari Improviser, Woodwork Prodigy, Tenured Tethermage. (B) Storm-shaped "copy it for each <named count>" (`copy_for_each`, `pump_keywords`): the copy count is the shared amount grammar's named selector read when the trigger resolves (702.40, 903.8: `commander_casts_this_game`), the "you may choose new targets for the copies" rider is optional (707.10c), the copies are created not cast (707.10, no cast trigger): Empyrial Storm, Echo Storm, Fury Storm, Skull Storm, Hatut Zeraze Strike Force (Genesis Storm keeps its other clause). Counts that are not a named selector stay unclaimed. (C) The per-turn draw tally "the number of cards you've drawn this turn" / "for each card you've drawn this turn" is the `cards_drawn_this_turn` count selector (121.1, `GameState.cards_drawn_this_turn`): Elenda and Azor, Thundering Djinn, Duelist of the Mind, Knowledge Is Power. (D) Per-creature Role tokens: `leading_for_each_object_specs` points a pronoun-hosted Role create at the pass's member (`attach_host: iteration_item`, 101.4, 303.4f): Asinine Antics. (E) "each other creature [you control] becomes a copy of it / that creature until end of turn[, except it isn't legendary]" and Loki's "each creature you control other than the chosen creature ..." (`become_copy_group_of_previous_subject`, new effect `become_copy_group_until_eot`, ISA copy_object): the copied creature is the one an earlier clause chose (608.2c), the group is captured on resolution (611.2c), recipients are not targets and keep their counters and token status (707.2), the copy layer ends at cleanup (514.2): Augmenter Pugilist, Loki Lord of Misrule, Nanogene Conversion, Naga Fleshcrafter. Full-pool diff vs 1119: +30 MODELED, 0 lost. Official rulings checked: Skull Storm (copies are not cast, count read as the trigger resolves, copies still made if the spell is countered first), Nanogene Conversion, Naga Fleshcrafter, Asinine Antics (Roles), Cartographer's Companion (Map), Elenda and Azor, Thundering Djinn (draws only), Aerid Konstrari (Heartwood). Tests `tests/test_par297_predefined_tokens_and_commander_storm.py`. Still open: Show of Confidence / Thousand-Year Storm ("for each other instant and sorcery spell you've cast before it this turn"), Storm of Forms, Become Brutes and Twisted Sewer-Witch (Role loops over a chosen or created set), the Questing / Huntsman / Chef Roles (text not predefined), Mirrorweave (target-named copy source), Masterful Replication / Sakashima's Will (modal), Infinite Reflection (permanent copy), Map-token sacrifice riders such as Brackish Blunder's "if it was tapped".

"1121": PAR-297 round 3 (RULE 707.2, 707.9a/b, 707.8, 608.2h, 111.4, 113.1a, 205.4a, 303.4, 301.5, 605, 603.4). Three 3+ wording families of the `P2 Kopie` / `P2 Spielsteine` packages, built as shared shapes. (A) Copy-token "except" tails widened (`damage_copy.py::_copy_except_modifier`, `static_rows/enter_choices.py::copy_exception_params`): "it has \"<quoted ability>\"" (`add_ability_lines`, Aggressive Biomancy, Brenard), "it has <parametric keyword>" ("toxic 1"), "it's a N/N <types> in addition to its other types" (`set_power`/`set_toughness`, carried through `Card.as_copy` and `become_copy` so a later copy of the copy keeps them, 707.9b), subjects "the token(s)", "the copy", "they"; `static_conditions` reads "it/they isn't a token". (B) Referent shapes of the copy row: "you create" head, "it"/"them" under a self-subject ability (Vaultborn Tyrant's death copy from the retained visit 608.2h, Skitterbeam Battalion, The Notary Hobbits, Osgood, Watchful Radstag), "copy of enchanted creature" (`target_kind: attached_permanent`, Followed Footsteps, Ghastly Mimicry, 303.4), "exile it. If you do, create a token that's a copy of that creature, except ..." (`exile_dying_card_copy_with_exceptions`, Brenard, Penumbra Umbra, Genestealer Patriarch's group form). Under a self-subject trigger head ("when ~ enters / dies / evolves", "when you cast this spell") the bare "it"/"them" of a copy is rewritten to "~" by `trigger_heads.spell_self_copies_itself` (only when the body introduces no other object (target, exile, "for each", "that creature" ...; Miss Highwater's loop keeps its "it") and the pronoun ends the copy phrase), so "copy of it" stays closed everywhere else (Welcome to Mini-apolis copies the cast spell, Ochre Jelly's delayed copy keeps its own row). (C) "becomes a copy of <noun phrase>" (`keyword_actions.py::_become_copy_of_np`): `become_copy_until_eot` / `become_copy_permanent` take `creature_filter` (Dinosaur, nonlegendary attacking), `optional` ("up to one") and the tail exceptions incl. base P/T and name (Hulkling, Sunfrill Imitator, Tilonalli's Skinshifter, Cephalid Facetaker). (D) Named noncreature tokens with quoted abilities (`tokens_animate_misc.py::_CREATE_NAMED_NONCREATURE_TOKEN_RE`, `_CREATE_NAME_FIRST_TOKEN_RE`): "create a colorless Equipment artifact token named Sword with \"...\" and equip {2}", Snow artifact tokens (`snow` -> type line "Token Snow Artifact", 205.4a), "create Cragflame, a legendary ... token with ..." (Mabel); each quoted line must be a modeled ability of its own (113.1a) or the clause stays closed, mana lines keep their printed amount words so the mana-ability reader (605) binds them, and `synthesize_token_card` gives a token with a printed "Equip {N}" line the Equip keyword the binder anchors on. +32 MODELED, 0 lost.

"1122": PAR-297 round 4 (RULE 707.10, 707.9b, 707.2, 115.1, 115.3, 608.2b, 611.2b, 514.2, 111.2). (A) Spell copy with the legendary exception: `copy_spell` takes `not_legendary` (`CopySpellEffect`, `RulesEngine.copy_spell` -> `Card.as_copy(not_legendary=True)`, so the copy spell and the token it becomes are nonlegendary, 707.9b); `copy_that_spell` reads "copy it/that spell[, except the copy isn't legendary][. You may choose new targets for the copy]" with either rider alone (a bare "copy it" stays unclaimed), and `targeted_stack_copy` reads "copy target creature spell you control, except it isn't legendary if the spell is legendary" (The Sixth Doctor, Iron Man Bleeding Edge, Storm of Saruman, Double Major). (B) Two-target exchange: `become_copy_pair` -> `become_copy_of_target` (the Saheeli effect class extended with `duration` end_of_turn / your_next_turn / none, `not_legendary`, `distinct` for "another", a creature-subtype filter on the first target; "except" tails limited to the legendary / added-type vocabulary) for "target <thing> becomes a copy of [another|a second] target <thing>[ until end of turn| until your next turn]" (True Polymorph, Shuri, Shapesharer). ISA: `become_copy_of_target` -> `copy_object`. (C) Vehicle tokens: `create_vehicle_token` (tokens_animate_misc) for "create a N/N colorless Vehicle artifact token [named X] with [flying and] crew N" over `create_token`'s existing `vehicle` flag (Mu Yanling, Lita; only plain evasion keywords beside Crew are read, any other ability stays unclaimed).

"1123": PAR-299 (RULE 601.2b, 601.3, 118.9, 509.1b, 702.14b, 702.28b, 400.7): cast permissions and combat "as though" permissions of the `P2 Zauber-Erlaubnis und Alternativkosten` package. (A) A card's own self cast permission carries its additional costs and an exclusivity rider: "you may cast this card from your graveyard by <discarding a card | paying N life | sacrificing an artifact or creature | exiling another <type> card from your graveyard | removing N counters from among creatures you control> in addition to paying its other costs" (`library_permission.py::_SELF_PERMISSION_COST_PIECES`; `self_graveyard_or_exile_cast_permission` gains `additional_cost` and `exclusive` ("..., but not from anywhere else", Haakon)); an instant or sorcery may print the line (`line_spell_cost_static`, Their Number Is Legion). (B) "Creatures with <type>walk can be blocked as though they didn't have <type>walk" / "...landwalk abilities..." (`combat_restriction` kind `landwalk_ignored`, param `landwalk`) and "~ can block creatures with shadow as though it had / they didn't have shadow" (kind `blocks_shadow_as_though_shadow`).

"1124": PAR-299 round 2 (RULE 118.9, 118.9a, 601.2b, 601.2f, 107.3, 400.7, 702.14b): cast permissions and alternative-cost grants. (A) `catalogue/alt_cost_grant.py::parse_granted_alt_cast_cost` reads the standing "[once each turn | once during each of your turns,] you may pay <cost> rather than pay the mana cost for <spells> you cast [from your hand | from exile] [with mana value X or less, where X is the number of <kind> counters on ~ | where X is that spell's mana value]" into `granted_alt_cast_cost` (new params `mana_cost`, `mana_cost_is_mv`, `spell_criteria`, `max_mana_value_counter`, `only_your_turn`; read by `continuous.granted_alt_cast_cost_for`; the granted cost is raised/lowered by cost modifiers, cannot combine with flashback/escape/foretell/plot, and fixes the spell's X at zero): Fist of Suns, Jodah, Leyline of Mutation, Rooftop Storm, Runeforge Champion, Kentaro, As Foretold, Darksteel Monolith, Dragon's Smile, Tlincalli Hunter. (B) `parse_granted_free_cast`: "once during each of your turns, you may cast <kind> spells from your hand without paying its mana cost" is a `free_cast_permission` (new `spell_criteria`, `only_your_turn`): Vision, Zaffai and the Tempests. (C) The graveyard spell permission grammar takes "by sacrificing a creature in addition to paying its other costs" (`sacrifice_type`) and "with mana value less than or equal to the number of <kind> counters on ~" (`max_mana_value_counter`), and "once during each of your turns" now also means only your own turn (`only_your_turn`): Maestros Ascendancy, Arcade Gannon. (D) The Shoal pitch cost "exile a <colour> card with mana value X from your hand" sets `alt_cost.mana_value_x` (the exiled card's mana value is the spell's X, RULE 107.3): Blazing, Nourishing and Sickening Shoal. (E) "You may sacrifice N Eldrazi Spawn rather than ..." (Hand of Emrakul) and "You may pay <mana> and tap an untapped <type> you control rather than ..." (Zahid, row `alt_cost_pay_mana_and_tap`). Engine: a graveyard/exile card's own self-permission extra cost is charged only for the cast that uses it (`CastingMixin._stamp_own_permission_cost`, `GameObject.cast_permission_cost`); once-per-turn grants are keyed by the source's zone visit (RULE 400.7).

"1125": PAR-299 round 3 (RULE 118.9, 119.4, 107.3, 603.6c, 701.5a, 702.6, 702.29): (A) the life-payment rider "if you cast a spell this way, pay life equal to its mana value rather than pay its mana cost" on a temporary play window over exiled cards (`casting_window.LIFE_PAYMENT_RIDER`; `cast_window_exiled_pool` / `impulsive_draw` take `life_payment`, flagging `GameState.life_payment_permission`; `GameEngine._cast_pays_life` generalises the Bolas's Citadel payment, X fixed at 0): Inside Information, Xander's Pact ("each opponent exiles" joins the cast-pair head), Nashi, Moon Sage's Scion (a pick of one card among every player's exiled top card), and "exile the top X cards of <library>" (`exile_top_of_library` count `"x"`: Culmination of Studies, Oona, Villainous Wealth). (B) "you may pay {0} rather than pay the equip / cycling / power-up cost of the first <kind> ability you activate [each turn | during each of your turns]" and "rather than pay cycling costs" (`rows_cost_tax.static_pay_zero_activation_cost` -> `cost_reduction` with `ability_kind`, `set_to_zero`, `first_each_turn`; the `ACTIVATED_ABILITY` event carries `is_cycling_ability` / `attach_kind`): Gavi, Kili, New Perspectives, Advancing the Spirit. (C) Trap tallies as shared condition kinds: `opponent_cards_to_graveyard_this_turn` (Ravenous Trap) and `own_spell_countered_by_opponent_this_turn` (Summoning Trap; `SPELL_COUNTERED` now carries `spell_types`). (D) The Legate cycle: "If <shared-vocabulary condition>, you may cast this spell without paying its mana cost." (`segmenter/line_rows_costs.line_free_cast_if_condition`) reads as the Trap `alt_cost` `{0}` + `condition` spec (Cho-Arrim, Deepwood, Kyren, Rushwood, Saprazzan Legate, Massacre, Mogg Salvage, Refreshing Rain, Sivvi's Ruse).

"1126": PAR-299 round 4 (RULE 602.2, 602.5b, 508.1a, 400.7, 118.9, 118.3, 702.11b, 609.4): four shared primitives, +12 cards. (A) "Any player may activate this ability but only during <window>" (`ANY_PLAYER_MAY_ACTIVATE_RE` gains a `timing` tail fed to the shared "activate only ..." grammar; new atoms "during their <step> step" and "during their turn before the <step> step" = `your_turn` + step gate, judged against the activating player): Armageddon Clock, Infinite Hourglass (any upkeep), Well of Knowledge (the activator's own draw step). Mana Cache stays unclaimed (a mana ability). (B) "During any turn you attacked with <3 or more creatures | a token | ~>, you may play that card" after an exile clause = `grant_conditional_cast_from_exile` (`all_cards`) gated by the new condition kind `you_attacked_with_this_turn` (`scope` creature / token / source, `min`; the source scope stamps the exiling object's id and zone incarnation; `ATTACKS` carries `is_token`; `turn_history.attackers_declared`): Boros Strike-Captain, Goblin Researcher, Neyali, Suns' Vanguard. (C) "If you control a <land>, rather than pay this spell's mana cost, you may have <an opponent | each other player> gain N life" = `alt_cost.others_gain_life` (`ActivationCost.others_gain_life`; `GameEngine._others_gain_life_recipients`: a player who can't gain life makes it unpayable): Invigorate, Reverent Silence, Skyshroud Cutter. (D) "[Your opponents and] <creatures | permanents> your opponents control with hexproof can be the targets of spells and abilities you control as though they didn't have hexproof" = static `hexproof_ignored_permission` (layer `hexproof_ignored`) and the turn-scoped `grant_hexproof_ignored_until_eot` marker (`continuous.hexproof_ignored_for`, read by `targeting._targetable_by` / `legal_targets`; ignores every hexproof form but never shroud or protection): Glaring Spotlight, Kaya, Bane of the Dead, Detection Tower. (E) The Hideaway payoff "[Then if <condition>,] you may play the exiled card without paying its mana cost [if <condition>]" on the existing `play_hideaway_card` effect (`draw_discard_cast._PLAY_HIDEAWAY_RE`; two new shared conditions `each_player_cards_in_hand_at_most` and `any_library_cards_at_most`): Clive's Hideaway, Collector's Cage, Howltooth Hollow, Rabble Rousing, Shelldock Isle, Widespread Thieving's payoff. (F) The unlimited standing free cast "You may cast [<kind>] spells [from your hand] without paying their mana costs" (`parse_granted_free_cast` without the once-per-turn cap): Omniscience, Dracogenesis.

"1127": PAR-299 fix (RULE 118.9, 608.2c): the Legate row `line_free_cast_if_condition` (v1125) now declines the lines the closed `free_cast_condition` rows already own (Deadly Rollick / Fierce Guardianship's commander gate, the other-colour gate, Submerge's land gate), so those keep `AbilitySpec.free_cast_condition`. `exile_top_of_library` counts as a producer of the "exiled this way" pool in the clause-linkage guard (the engine already fills `exiled_objects`; Culmination of Studies and Oona are now tested through the real path).

"1128": PAR-300 (RULE 122.1, 122.6, 306.5b, 608.2c, 608.2h, 715.2b, 704.5i, 704.5s, 303.4, 107.3c): counters. (A) "put a +1/+1 | -1/-1 counter on each creature target player | opponent controls" (Contagion Engine, Meadowboon, Practiced Offense, Twisted Fates, Requisition Raid): `_add_counter_group` reads the player-scoped group as `group_player` (the group is written for "you" and evaluated for the targeted player, `AddCountersEffect.group_player`); "each other ..." stays unclaimed. (B) `loyalty` and `lore` leave `RESERVED_COUNTER_KINDS`: the generic `add_counters` feeds both completely (loyalty counters are the planeswalker's loyalty, 306.5b / 704.5i; a lore placement fires the Saga chapters it crosses, 715.2b / 704.5s), so every counter row now reads them (each planeswalker / red planeswalker / Saga you control, a planeswalker you control via `choose_one`, target Saga, `remove` siblings: Way of the Mentor, Way of the Necromancer, Chandra Acolyte of Flame, Brokers Ascendancy, Ajani Unyielding, Ajani the Greathearted, Settle the Score, Liliana's Scrounger, Keldon Warcaller, Clash of the Eikons, Satsuki, Myth Realized, Scroll of the Masters, Mind Unbound, Pestilent Haze, Teyo x2). (C) New row `add_counters_measured`: "put a number of <kind> counters on <target | ~ | it> equal to <amount>" and "put x <kind> counters on ..., where x is <amount>" over the shared `parse_amount_phrase` (devotion, a counter tally, a life total, a permanent count, the sacrificed cost's power or toughness) -- Reverent Hunter, Kratos Stoic Father, Rhovanion Rampager, Scourge of Skola Vale. (D) Counter gate: "then if there are N or more <kind> counters on it, remove them [all] [and <more>]" is respelled before parsing as "<more>, then remove all <kind> counters from ~" (`segmenter.effect_body.name_counted_counters_referent`); the removal moves last because each gated instruction re-reads the count as it resolves, and an optional ("you may remove them") or other-object count is left unclaimed (Rikala, Cursed Recording, Heirloom Mirror, Ludevic's Test Subject, Hostile Hostel). (E) A step trigger whose body names its host and carries a pronoun gate ("put a +1/+1 counter on equipped creature if it's green") reads the pronoun as the attached host (Ring of Xathrid / Evos Isle / Kalonia / Valkas / Thune). (F) "put a <kind> counter on it if it's a <type>" after a chosen target is stamped on that target (`COUNTERS_ON_IT_RE`), which fixes a latent wrong reading that put the counter on the source (Teyo, Diamondblade Mage / Lightshield Expert). (G) `distribute x <kind> counters among any number of [other] target creatures [you control]` reads the announced X and the source exclusion (Broodlord, Elusive Otter).

"1129": PAR-300 merge. Exact P/T kinds, counter donor and recipient choices, last-known amounts and grouped movement join the existing measured and player-scoped placements. Keyword counters follow layer-6 timestamps. Placement copies retain simultaneous kinds and the placing player. Targeted allocations preserve announced shares through trigger choices, copying and illegal targets.

"1130": PAR-300 adds resolution-time allocations for untargeted counter pools, including target-player groups and measured amounts, plus filtered placement on each of up to N targets.

"1131": PAR-300 adds optional any-number placements, attached and prior-group counter doubling, a Delirium gate for triggered allocations, optional counter removal and transformation, and time counters on cards with Suspend exiled by a play-window effect.

"1132": PAR-300 (RULE 603.2c, 603.7, 513.1a): recognize self counter-removal triggers on the battlefield and schedule counter instructions on the same permanent at the next end step. Protean Hydra gets a separate delayed placement for each counter removed.

"1133": PAR-300 (RULE 115.1a): keep the unbounded each-of target pool instead of routing it through the capped multi-target row. This removes a full-cache handler shadowing conflict.

"1134": PAR-300 scopes delayed self-counter suffixes to the battlefield self-removal trigger. A spell such as Systems Override still requires explicit binding to its earlier target.

"1135": PAR-300 (RULE 603.7c, 608.2c, 514.3a): allocations with a delayed-removal rider record each recipient visit and the counters actually placed after replacements. Shambling Swarm removes those quantities at the next end step and Bounty of the Hunt at the next cleanup.

"1136": PAR-300 (RULE 118.12, 400.7, 603.7c, 608.2c): Systems Override binds the type gate and fixed delayed removal to its earlier target. Crystalline Giant randomly selects a missing kind from its printed list at resolution using the replayable game RNG.

"1137": PAR-300 (RULE 400.7, 608.2b/d): Wicked Slumber and Call of the Death-Dweller choose each counter recipient from the same prior pool. Return riders see only successful battlefield visits and pending recipient choices survive clone/undo.

"1138": PAR-300 (RULE 107.3m, 400.7, 603.4, 608.2c/d/h): Feast of the Victorious Dead counts the gate's deaths once for life gain and allocation. Stumpsquall Hydra allocates its original cast X at resolution, including its original battlefield visit when present and any chosen battlefield commanders.

"1139": PAR-300 (RULE 601.2d, 603.3d): Undercity Upheaval freezes the graveyard count for its cast-time counter allocation. Lathiel can leave part of the announced life-gain budget unused. The shared division walker preserves conditional wrappers while announcing their inner pools.

"1140": PAR-300 (RULE 400.7, 603.12, 608.2h, 610.3, 717.2b): Yannik chooses an untargeted creature to exile, then announces a distinct counter-distribution trigger based on that creature's last battlefield power. Bulwark Ox and Tyrant Guard grant protection to controlled creatures with actual counters.

"1158": BUG-91 (RULE 106.6, 602.5e, 605.1a): mana riders for uncounterable spend payoffs, "activate only as an instant", "of that type instead", opponents' life gain, pips-only and face-up-only mana, and a filtered "where X" count.
"1159": PAR-298 (RULE 208.1, 608.2d, 118.12, 701.20, 707.10c) -- (A) the `creature_stat_extreme` condition ("you control the creature with the greatest / least power or toughness or tied for it", "it has the least power or is tied for least power among creatures on the battlefield"): Triumph of Ferocity / Cruelty, Abzan Beastmaster, Wretched Banquet, Strength-Testing Hammer. (B) "of the creature type / color of your choice" spelled inline (no "target") reads as the lead-in choice of `named_choice` (Extinction, Wash Out, Root Greevil, Riptide Chronologist, Defensive Maneuvers, Tribal Unity, Tribal Forcemage, Witch's Vengeance), whose noun list now includes enchantments / artifacts / lands. (C) "`<target opponent | each opponent | that player>` loses N life unless they sacrifice a nonland permanent of their choice or discard a card" (Thornplate Intimidator, Starseer Mentor, Perforating Artist, Torment of Scarabs, Nicol Bolas, the Deceiver) over `pay_cost_then` / `each_player_pay_or` with `sacrifice_or_discard`. (D) `reveal_random_hand_card` for "target player ..." and "reveal a card from your hand at random", with the "then loses life equal to that card's mana value" rider (Goblin Secret Agent, Singe-Mind Ogre, Merfolk Spy, Ignite Memories). (E) "copy that spell and you may choose new targets for the copy" (Mica, Jeong Jeong); a top-level `copy_spell` that reads the trigger event in a spell or activated ability is refused by the gate (Odds // Ends).
"1160": PAR-298 milestone 2 (RULE 701.38, 706, 608.2c, 701.8) -- (A) spelled vote amounts: "a number of X [on ...] equal to [twice] the number of A votes" / "draw cards equal to the number of A votes" / "choose an opponent at random. ~ deals N damage to that player for each A vote" / "for each card drawn this way, discard a card" read as the per-vote form (scale 2 for "twice"), and "each player secretly votes for A or B, then those votes are revealed" without "starting with you": Emissary Green, Truth or Consequences, Messenger Jays. (B) random recipients of damage: "an opponent chosen at random" (Zaffai), `random_opponent_creature` ("a creature an opponent controls chosen at random": Cinderheart Giant) and `random_any_target` (Goblin Test Pilot) over the engine RNG. (C) "you may have target opponent discard / sacrifice / lose / draw / mill ..." reads as the optional clause (Nath of the Gilt-Leaf, Predatory Nightstalker). (D) "choose up to N creatures [or a creature or planeswalker], then destroy the rest / all other ..." as `choose_objects` over every player's permanents with the new `rest_destination: destroy` (Mount Doom).
"1161": PAR-298 milestone 3 (RULE 706, 701.38, 115.1, 115.7a, 508.1d) -- (A) a random pick in `choose_objects` (`random_pick`: the engine RNG draws the pick, nobody is asked; `rest_destination` still sees the whole pool): "choose a creature at random, then destroy the rest" (Last One Standing). (B) "target opponent loses N life, then reveals a card at random from their hand" (Hired Torturer) as the targeted reveal plus a `previous_player` life loss. (C) The vote spell may carry its own spell target: `vote` takes `target_kind` / `card_types`, `_request_vote(target_ids=...)` applies the outcome effects to that spell instead of the caster; new row `vote_on_spell` ("Choose target instant or sorcery spell. ... if A gets more votes, counter the spell. if B gets more votes or the vote is tied, copy the spell. You may choose new targets for the copy.", a closed outcome table): Split Decision. (D) "choose an opponent at random. ~ attacks that player this combat if able" is `force_attack_unattacked_opponent` with `avoid_last_attacked: false` (Ruhan of the Fomori, Raving Dead, Knight Rampager) and "deals N damage to target opponent chosen at random" reads as the `random_opponent` selector (a hexproof opponent stays eligible: documented simplification). (E) "[you may] choose new targets for target spell [or ability]" is the optional `change_target` (Redirect, Insidious Will; the engine only retargets a single-target stack item, a multi-target one is left alone). Diff vs 1160: +8 (Hired Torturer, Insidious Will, Knight Rampager, Last One Standing, Raving Dead, Redirect, Ruhan of the Fomori, Split Decision), 0 lost.
"1162": PAR-298 milestone 4 (RULE 115.1, 115.4, 115.7d, 702.11, 702.18, 702.16, 118.12, 608.2d) -- (A) a random TARGET is drawn among the legal targets only: "target opponent chosen at random" (Knight Rampager) is the new `random_target_opponent` damage selector and "any target chosen at random" (Goblin Test Pilot) reads `targeting.legal_targets` too (no hexproof / shroud / protection, Leyline of Sanctity respected); the untargeted "an opponent / a creature an opponent controls chosen at random" stay as they were. (B) "You may choose new targets for target spell" against a spell with several targets: `RulesEngine.change_target` runs the copy-target rounds on the stack item itself (`stack_copy_targets.stage_in_place`, the changer re-chooses each target and may keep any), instead of silently doing nothing (Redirect, Insidious Will, Deflecting Swat). (C) New row `payer_may_pay`: "that player may pay {cost} | N life. If they / the player do[es] (don't), <they-effect>" is `pay_cost_then` with `payer: event_player` and the new `effects_as_payer` (the branch runs as the payer): Paralyze (the enchanted creature's controller untaps it), Unifying Theory. (D) Parser fix: the static "You have hexproof" (Leyline of Sanctity) was read as a hexproof grant to creatures of subtype "You" and did nothing; it is now `player_hexproof`. Diff vs 1161: +2 (Paralyze, Unifying Theory), 0 lost.
"1163": PAR-298 milestone 5 (RULE 608.2d, 107 glossary "even", 701.20a, 601.2c) -- the backlog-named residue, built or hand-authored (never routed on again). (A) `choose_for_source` takes two new kinds, ``parity`` ("Choose odd or even.", stamped `GameObject.chosen_parity`, placeholder `$chosen_parity`) and ``card_type`` ("Choose a card type.", `chosen_card_type`, `$chosen_card_type`). `named_choice` reads "[<head clauses>.] Choose odd or even. <Destroy | Exile> each [other] creature with mana value of the chosen quality[. <rest>]" as the plain mass clause plus the new `mana_value_parity` group filter key (`combat.matches_object_filter`; zero is even): Extinction Event, Mutinous Massacre, Thanos the Mad Titan (power-up, with its counters head). The gain-control rider ("gain control of all creatures until end of turn. Untap them. They gain haste ...") now accepts the mass form and turns untap and haste on (the mass row reads both off by itself). (B) "Choose a card type. Target opponent reveals their hand. <~ deals N damage to that player | Create N <tokens>> for each card of the chosen type revealed this way." is the new `reveal_hand_tally` effect (Blood Oath, Fertile Imagination). (C) Engine, hand-authored (`game/card_catalogue/`): `TargetSpec.group_relation` (RULE 601.2c cross-target relation, checked at announcement and as the spell resolves: `no_shared_creature_type`, `equal_toughness`) with `fight{pair_relation}` (Rivals' Duel) and `destroy{any_number, group_relation}` (V.A.T.S.); `destroy{at_random}` (Wild Swing); Temporal Firestorm (`choose_objects` phase_out sized by `source_kicker_count`, then the 5 damage); Power of Persuasion (`choose_targets` + d20 table acting on the chosen creature, `owner_puts_on_top_or_bottom{previous_subject}`). Diff vs 1162: Extinction Event, Mutinous Massacre, Thanos the Mad Titan, Blood Oath, Fertile Imagination parser-MODELED; Rivals' Duel, V.A.T.S., Wild Swing, Temporal Firestorm, Power of Persuasion hand-authored; 0 lost.
"1164": PAR-298 milestone 6 (RULE 601.2c, 608.2d, 701.20, 105.1) -- (A) the Keeper cycle: "Choose target opponent who has more life | controls more creatures | has at least N more cards in hand | has at least N fewer creature cards in their graveyard than you do as you activate this ability" is `choose_targets{kinds: [opponent], player_relation}` (`TargetSpec.player_relation`, `targeting.PLAYER_MEASURES`; judged when the ability is announced, never as it resolves: `_announce_relative`); Keeper of the Beasts, Dead, Flame, Light, Mind. (B) `becomes` row: "enchanted creature becomes ..." (`grant_until{attached_subject}`, the Aura's host as the effect resolves), "any number of target creatures become ...", "the creature type of your choice" (`choose_for_source` creature_type + `type_change{set_subtypes_from_source}`) and "~ gets +N/+M and becomes <body> until end of turn" (row `gets_and_becomes`): Dream Coat, Mistform Mask, Sway of Illusion, Wild Mongrel, Trickery Charm. (C) "you choose a nonland card from that player's graveyard or hand and exile it" (`reveal_hand_choose_discard{include_graveyard, graveyard_filtered}`: one filter over both zones): Memory Leak, Never Happened. (D) divided damage over "target white and/or blue creatures" style colour-pair pools (`creature_filter.color_any`): Ignite Disorder. Engine wire: a relation option for a changeling is the flag `all_creature_types` and an `equal_toughness` option carries only its toughness (the cast draft stays under the 20,000-character cap); the board UI persists a plain target form without its repeated option lists.

"1165": BUG-92 (RULE 205.3, 205.3m, 702.94b, 702.18b, 111.9, 506.4) -- no MODELED spec names a subtype that does not exist. (A) `parser/oracle/subtype_forms.py`: plural spellings are generated forward from the subtype vocabulary (never by stripping a suffix), a collective term (Outlaw) expands to its members, and `impossible_subtype_values` is the one check behind `AbilitySpec.validate` (raises) and the coverage gate (leaves the clause unclaimed). (B) Soulbond "both creatures have / get ..." (and "have protection from ...") is the pair selector `paired_with_reference`, not a creature subtype `Both`: Silverblade Paladin, Lightning Mauler, Nearheath Pilgrim, Elgaud Shieldmate, Hanweir Lancer, Nightshade Peddler, Pathbreaker Wurm, Spectral Gateguards, Diregraf Escort, Geist Trappers, Wingcrafter. (C) `parse_scope` reads a scope noun through the vocabulary: Mice, Allies, Pegasus, Oxen, Armies, Detectives, Heroes resolve, "Eldrazi Spawn creatures" is the intersection of two subtypes, "outlaws" the union of five, "blocking creatures" a combat status (Mabel, Sokka and two more, Archon of Sun's Grace, Ox Drover, Great Goblin, Private Eye, Zarda, At Knifepoint, Hellspur Posse Boss, Broodwarden, Crescendo of War). (D) "You have shroud." is the player static `player_shroud` (Ivory Mask, True Believer, Solitary Confinement), read by `continuous.player_has_shroud` in `targeting.legal_targets`: it stops the player's own spells too. (E) "regenerate target artifact" is an artifact target (Loxodon Mender, Metallurgeon, Pteron Ghost, Welding Jar), "an attacking nontoken creature" a `nontoken` criterion. Withdrawn false claims: Hish of the Snake Cult (Naga) and Lord of Atlanta (Playtest), no CR subtype; at this version also Mirror Room // Fractured Realm and the Forest Dryad Land token cards, both rebuilt in 1166 / 1167. A token's own defining creature type (Gorilla Tactics, Windmill Slam, The Crafter, Sagrada Familiar) stays accepted in `create_token.subtypes`; only a card-type word there fails. Model counts: handler rows 1,081 -> 1,081; registered effect types 807 -> 808 (`player_shroud`, the player-subject sibling of `player_hexproof`, RULE 702.18b differs from 702.11b by stopping the controller too; ISA: static, same list as `player_hexproof`); distinct param keys 788 -> 788.

"1166": BUG-92 follow-up (RULE 205.2a, 305.6, 702.16, 105.2c) -- (A) a card type in a token's words is a type flag, not a subtype: "Forest Dryad land creature token" is `create_token{subtypes: [Forest, Dryad], is_land: true}` (`shared.split_token_mid_words(land_flag=True)` on the inline and X/X creature-token rows; `token_database.synthesize_token_card` builds a Land Creature, whose Forest subtype brings the intrinsic {T}: Add {G}): Autumn Willow, Awaken the Woods, Chatterstorm and Awaken the Woods, Jyoti, Staff of Titania, Verdant Kraken are MODELED again. (B) "protection from <quality>" qualities are checked like subtype values (`subtype_forms.protection_quality_ok`, shared by `validate()` and the gate, keyword specs included): a creature-type quality resolves through the vocabulary ("elves", "wolves", `combat._quality_matches_type` no longer strips a trailing "s"), "multicolored" / "monocolored" are judged by the source's colour count, and a quality nothing judges ("god creatures", "legendary creatures", "non-Spirit creatures", "mana value 3 or greater", a bare protection keyword with no quality) leaves the clause unclaimed. Withdrawn: Sigrid God-Favored, Tsabo Tavoc, Harbinger of Spring, Mistmeadow Skulk, Reaver Titan, Frenemy of the Guildpact and the other cards listed by the zero-loss diff. Model counts unchanged from 1165 (808 effect types, 1,081 handler rows, 788 param keys; `is_land` already existed).

"1167": BUG-92 follow-up (RULE 707.9, 205.3m) -- a copy's "except it's a <subtype> in addition to its other creature types" (the wording with "creature") reads through the same type-addition grammar as "... other types", so Mirror Room // Fractured Realm adds the single vocabulary subtype Reflection instead of capturing the rest of the sentence as seven subtypes (it was withdrawn at 1165). Model counts unchanged (808 effect types, 1,081 handler rows, 788 param keys).

"1168": BUG-93 -- a refused keyword (an `equip legendary creature {2}`, `equip -- pay {3} or discard a card`, a warp it cannot carry) unclaims its own printed line, not a neighbour. The keyword spec located its line with an unbounded `\bequip`, which also matched "Equipped creature gets +10/+0 and has vigilance." on an earlier line (Excalibur, Sword of Eden; likewise Hand of Vecna's "equipped creature ..."), so the correct refusal landed on a line whose specs were emitted and bound; it is now a whole-word match, and the refusal is recorded once in normalized form (it listed the line again in raw case). No card changes coverage (+0 / -0 at full-pool diff): the cards stay UNMODELED for the unbound equip cost; only the reported unclaimed lines change. Model counts unchanged (808 effect types, 1,081 handler rows, 788 param keys).

"1169": BUG-94 (RULE 702.6a, 702.6e) -- "Equip <quality> {N}" is its own restricted equip ability beside the plain "Equip {M}", not a dropped or unrestricted one. Segmenter `line_equip_qualified` binds each such line as an activated `attach{target_kind: creature_you_control, creature_filter}` with `cost{text, sorcery_speed_only, attach_kind: equip}` (the Wrecking Ball Arm shape); the quality maps onto existing filter keys only (`legendary creature` -> `legendary`, `creature token` -> `token`, `commander` -> `is_commander`, a subtype or a list of them through `subtype_forms.subtype_set` -> `subtype` / `subtype_any`); any other word ("worthy", "planeswalker", "creature or planeswalker") leaves the line unclaimed. The plain keyword regex now skips every qualified line (it used to read the first cost after any word), the keyword spec records the plain line, and a card whose every equip line is qualified emits no plain equip keyword. Brotherhood Regalia, Steelclaw Lance, Team Pennant, Unstable Molecule Suit and 8 more equipment bind both equips; Excalibur, Sword of Eden and Robe of the Archmagi are newly MODELED (+2 / -0 at full-pool diff); Blackblade Reforged (hand-authored) gains its dropped "Equip legendary creature {3}". Model counts unchanged (808 effect types, 1,081 handler rows, 788 param keys).

"1170": ENG-70 milestone 2 (RULE 105.1, 205.2a, 205.4a, 400.1, 702, 608.2d; §9 rule 3) -- the closed value vocabularies. New parser-side module `parser/oracle/vocabulary.py` maps every categorical param KEY to the vocabulary its values must resolve through: card types and supertypes (CR 205.2a/205.4a; a type-line word key also accepts subtypes), colors (CR 105), RULE 702 keyword slugs (catalogue slugs and aliases, any spelling, the engine grant flags, `<type>walk`, "protection from <quality>", a numbered "Crew 3"), zones (CR 400.1) and the `$chosen_*` sentinels (legal only under a key of their own family). `AbilitySpec.vocabulary_violations()` = `subtype_violations()` + these; `validate()` raises on it and `gate.spec_subtype_violations` leaves the clause unclaimed, so a card is never MODELED through a value outside its vocabulary. Withdrawn false claims (4): Battlegate Mimic, Nightsky Mimic, Shorecrasher Mimic, Woodlurker Mimic ("... and gains first strike until end of turn" filed the duration inside the keyword word, `pump{keywords: ["first strike until end of turn"]}`, which grants no keyword). Hand-authored: Dragon's Prey names the Dragon in `reduce_if_targets` as `subtype` (it was filed under `card_type`). No new effect types, param keys or handler rows (808 effect types, 1,081 handler rows, 788 param keys).

"1171": ENG-70 milestone 3a (RULE 205.1, 205.3; §9 rule 3) -- the card-type-valued `subtype` key of the condition kinds `control_legendary_subtype`, `subtype_in_graveyard` and `another_subtype_entered_this_turn` becomes `types`, the existing type-line-word key (a list; any listed word qualifies; the value is a card type or a subtype, e.g. "legendary Assassin" / "legendary creature", "Lesson card" / "land card", so `card_type`, whose family is card types only, would reject real subtypes). One key replaced by one key use: `subtype` stays a key elsewhere, `types` already existed, so distinct param keys are unchanged (788). Readers (`game/static_conditions.py`, `effect_conditions.graveyard_has_type`, `mana_riders`), parser rows, descriptions and tests follow; no compatibility alias (the coverage ledger stores verdicts, never spec params; session snapshots are in-memory clones of the same build). `subtype_forms._TYPE_WORD_CONDITION_KINDS` is gone: no kind is tolerated by name. `SUBTYPE_PARAM_KEYS` gains the 14 inventoried subtype-only keys (`set_creature_types`, `set_subtypes`, `set_land_types`, `subtypes_any`, `spell_subtype`, `spell_subtype_any`, `excluded_subtypes`, `controls_none_of_type`, `behold`, `behold_exile`, `cycling_type`, `previous_target_has_subtype`, `only_token`, `from_token`); `penguin` joins the vocabulary as an Un-set subtype (hand-authored Curse of the Fire Penguin). Zero-loss at the full-pool diff against 1170 (26,486 parser-MODELED both). Model counts unchanged (808 effect types, 1,081 handler rows, 788 param keys).

"1172": ENG-70 milestone 3b (RULE 122.1, 102; §9 rule 3) -- counter kinds and player scopes join the closed vocabularies. `catalogue/counter_vocabulary.py` is generated offline from the card cache by `scripts/build_counter_vocabulary.py` (every word before "counter(s)" in a printed oracle text, minus a grammar stoplist kept beside the generator; 272 kinds); `vocabulary.counter_kind_ok` also accepts any signed "+N/+N" pair (RULE 122.1), the RULE 122.1b keyword counters, the any-kind markers "*" / "all" the engine reads, the Class designation `class_level` (RULE 717.2b) and Frodo's `frodo_stage` bookkeeping counter. 15 counter-valued keys register in `KEY_CHECKS`; the polymorphic `kind` is checked by parent path only (15 counter effect types, and the dicts under `extra_counters`, `kind_options`, `counter_choices_on_return`, `typed_entry_counters`, `event_counter_gate`, `source_counter_reaches`); elsewhere `kind` names a condition or amount kind and is not judged. `PLAYER_SCOPES` is one closed union (61 words) registered under the 25 player-scope keys; a test pins every word to a literal the engine's resolvers read; per-key subsets stay with ENG-71. No new effect type, no new param key, no handler row: 808 effect types, 1,081 handler rows, 788 param keys, unchanged. Zero-loss at the full-pool diff against 1171 (26,486 parser-MODELED both, no card gained, none withdrawn: the inventory had shown no false claim under these keys).
"1173": ENG-71 milestones 1-2 (section 9 rule 2) -- typed parameter frames. `parser/oracle/frames.py` (pure data, generated offline by `scripts/build_param_frames.py` from the full pool, the hand-authored catalogue, and the factories' own recorded reads) declares, for every registered effect type (808 `EffectRegistry`, 39 `ReplacementRegistry`, 12 binder-read marker types: 859), the param keys it may carry; each key has a role (`isa.ROLES`) or modifier class and the value types observed. `parser/oracle/frame_check.py` rejects a key outside the type's frame (`AbilitySpec._clamp_params`, so `validate()` raises) and a value outside the key's domain, and the coverage gate leaves the clause unclaimed through `AbilitySpec.vocabulary_violations`. Keys the binder reads for every type (`excludes_source`, `target_chooser*`, `per_player`, `excluding_trigger_subject*`, `distinct_from_others`, `choose_new_targets`; `active_if` on replacements) are universal. 28 emitted-but-unread (type, key) pairs are NOT frame entries: they sit in `UNREAD_KEYS_PENDING_M3` until M3 wires, drops or withdraws each. No new effect type, no new param key, no handler row: 808 effect types, 1,081 handler rows, 788 param keys, unchanged. Zero-loss at the full-pool diff against 1172 (26,486 parser-MODELED both, none gained, none withdrawn, no spec changed; all 2,160 hand-authored cards validate).
"1174": ENG-71 milestone 3 (section 9 rule 2) -- every emitted key is read. The 28 emitted-but-unread (type, key) pairs parked in `UNREAD_KEYS_PENDING_M3` are resolved (the allowlist and `OPEN_FRAME_TYPES` are deleted; a type that keeps its params declares its consumer's reads in the generator's `CONSUMER_READS`): wired (`cant_block_this_turn.count_max`, cost-line `active_if`, `extra_etb_counter.active_if`/`from_graveyard`, pump `target_group_index`, `lose_all_player_counters.selector`/all kinds incl. poison), no longer emitted (`add_counters.self`, `create_token.name`, `draw.optional`, `linked` on static linked-exile permissions, and others), or the clause left unclaimed (Unlucky Witness). Twelve hand-authored cards that put a key in the wrong place were corrected. No new effect types or param keys.
"1175": ENG-71 milestone 4 (section 9 rule 2) -- roles, per-key player scopes, counter kinds, first synonym merges. (1) Every param key now has a hand-assigned role or modifier class in `scripts/param_key_roles.py` (the generator has no default class and fails on an unclassified or stale key; `rider` is kept for genuine riders: nested bodies, granted characteristics, costs, optionality switches). (2) ENG-70 residue: each player-scope key declares its own subset of `PLAYER_SCOPES` (`vocabulary.PLAYER_SCOPE_SUBSETS`: the words its consumers handle, read off the consumer code, united with the words the pool and the catalogue emit); a word outside the key's subset leaves the clause unclaimed. The counter-valued `kind` is checked where the node names its context: a dict carrying `counters_on` (under `selector`, `power_count`, `toughness_count`, `terms`, `amount_from_count_selector`), the `filter` of a trigger with a counter event, and the `options` of `choose_enter_counter`. (3) Synonym merges onto an existing key, in emitters, factories and authored cards: `tap.selector_player` -> `group_player`; `enter_as_copy.enter_tapped` and `graveyard_cast_permission.enters_tapped` -> `tapped`; `sacrifice` / `sacrifice_with_riders` `exclude_source` -> `exclude_self`; `discard_to_battlefield.counters` -> `count`. No new effect type, no new param key, no handler row: 808 effect types, 1,081 handler rows; parser-MODELED distinct param keys 785 -> 782.
"1176": ENG-72 milestone 3b (section 9 rule 4) -- specs carry target requirements as frames. The parser still composes with kind names internally; `gate._parse_oracle_uncached` ends by rewriting every kind string under a kind slot (`target_frames.KIND_SLOT_KEYS`: `target_kind` and the 17 per-slot patient keys) into its `Frame.to_dict()` (`target_frames.frame_node`), and `AbilitySpec._clamp_params` does the same for hand-authored specs at validation. A referent word (`trigger_subject`, `created`, ...) and `None` stay as written. The registry hands effect classes the canonical kind of the frame (M3a), so behaviour is unchanged. No new effect type, param key or handler row: 808 effect types, 1,081 handler rows, 782 param keys, unchanged.
"1177": ENG-73 milestone 2 (RULE 702.11b, 702.18b, section 9 rules 1 and 5) -- the player-keyword statics are one type. "You have hexproof." (Leyline of Sanctity, Shalai) and "You have shroud." (Ivory Mask, True Believer, Solitary Confinement) are both `player_hexproof` with a `keywords` param (`["hexproof"]` / `["shroud"]`, the existing key, no new one); `continuous.player_has_hexproof` / `player_has_shroud` read the one `player_keywords` static, so shroud still also stops its controller. The retired `player_shroud` name is removed from the registry outright: only the parser row emitted it, and no hand-authored spec did. Handler rows unchanged (the two `static_grant` branches now emit the merged type). Counts before -> after: handler rows 1,081 -> 1,081; effect types 808 -> 807 (`player_shroud` retired); param keys 782 -> 782. Model counts: handler rows 1,081, effect types 807, param keys 782.
"1178": ENG-73 milestone 3 (section 9 rules 1 and 5) -- the aliases that only parameterized their instruction's class are collapsed; the rest are measured and stay. Retired: `put_hand_cards_on_top` (Brainstorm, Brainstone; now `put_hand_cards_on_library`, whose `position` defaults to "top"), `return_self_from_graveyard_to_library_top` (parser row "put this card from your graveyard on top of your library"; now `return_self_from_graveyard_to_hand` with the existing `destination: "library_top"`, which the factory now reads and which absent keeps the hand), `become_copy_of_target_until_eot` (Saheeli, Gwyndala; now `become_copy_of_target`, whose factory also reads the existing `group_word`; the two catalogue emitters pass the former defaults explicitly: `target_kind`, `copy_target_kind`, `duration: "end_of_turn"`, `distinct: true`). The retired names left the registry and `isa.py` outright (no parser row or catalogue file emits them); `frames.py` regenerated. Measured and left: `create_continuous_effect` 84 (not a registered type; P=0), `exile` 39 (P=0), the 12-type `StaticAbility("ability")` family (not mergeable without a discriminator key). Counts before -> after: handler rows 1,081 -> 1,081; effect types 807 -> 804; param keys 782 -> 782. Model counts: handler rows 1,081, effect types 804, param keys 782.

"1179": ENG-73 milestone 5 (RULE 109.5, 701.21a, 701.34, 702.6, 702.67, 702.151; section 9 rules 1, 2, 3, 4 and 5) -- the routed param spellings and a row sizing. (1) `exclude_self` is the universal `excludes_source` ("another" / "other": the ability's own source leaves the choice or the scope) on every node that carried it: `sacrifice`, `sacrifice_chosen_then`, `sacrifice_with_riders`, `choose_objects`, `additional_damage`, `double_damage`; the readers (`registry.py` factories, `replacements._damage_source_scope_ok`, `edict_riders`, `life_sacrifice`) and 8 authored cards moved; the key left `frames.py`, `param_key_roles.py` and `_SELECTOR_KEYS` (a flat `exclude_self` on a static selects nothing, as since ENG-61, and now fails the frame check too). The object-filter word `exclude_self` inside `recipient_filter` / `recipient_union` entries is vocabulary of the filter dict, not a param key, and stays. (2) "proliferate twice / N times" carries `count` (`ProliferateEffect.times` is the attribute, `count` the spelling); `times` stays on `connive` (a second magnitude beside its `count`) and `discard_or_lose_life` (the repeat count of the whole procedure beside `count` and `amount`). (3) `kind_if_flag["kind"]` is a nested kind slot (`target_slots.NESTED_KIND_SLOTS`): `frame_slots` / `validate()` rewrite it into a frame, `slot_problems` judges it, `kind_names` reads it back, and the vocabulary walks skip it. (4) `attach_kind` has the closed vocabulary `vocabulary.ATTACH_KINDS` (equip, fortify, reconfigure; one source for `costs.parse_activation_cost`, `gate._ATTACH_KEYWORDS` and the `KEY_CHECKS` entry). (5) Row sizing: 11 handler rows that claim no clause of any card in the cache (counted with a recording `EffectHandler.match` over all 35,493 cards) and no test are removed (two more such rows, `mill_spell_mv` and `becomes_measured_pt`, stay: tests pin them) with their now unused regexes and builders: `prevent_next_damage_target_creature`, `damage_each_range`, `put_self_graveyard_top`, `gain_control_while_tapped`, `become_unprepared_self`, `pump_target_x`, `x_power_unblockable`, `becomes_aura_self`, `reveal_until_controller_mine`, `reveal_until_controller_telemin`, `reveal_until_target_put`. Parsed output identical for every card. Counts before -> after: handler rows 1,081 -> 1,070; effect types 804 -> 804; param keys 782 -> 780. Model counts: handler rows 1,070, effect types 804, param keys 780.
"1180": ENG-75: the 12 effect types ENG-73 left pinned under `game/effects/`. (1) Seven become aliases of a named instruction (`isa._ALIAS_TYPES`, each with a frame): `connived_event` (connive), `become_aura` (create_continuous_effect), `dies_return_as_enchantment` (move_object), `time_counters` (put_counter), `expropriate_gain_control` (gain_control), `draw_lose_life_counter_removed_delta` and `draw_mill_if_discarded` (draw). (2) `trained_event` is retired: nothing emitted it (`TrainedEventEffect` stays, built directly by the Training ability). (3) `crewed_event` registers from Kotori's catalogue module; Sin, Spira's Punishment and Lamplight Phoenix are hand-authored with their own runtime modules, so the two parser rows `random_graveyard_exile_copy_loop` and the Lamplight body in `segmenter/effect_body.py` are removed (both cards stay covered, as AUTHORED instead of MODELED). (4) `action_stamp` (bookkeeping half of the folded once-per-turn gate) is the only pinned special left. (5) The filter-dict word `exclude_self` in prevention `recipient_filter` / `recipient_union` entries is now `excludes_source` (RULE 109.5), emitted by `prevention_statics` and `catalogue/replacements`, read by `effects/replacements.py`, which matches nothing for the retired spelling. Counts before -> after: handler rows 1,070 -> 1,069; effect types 804 -> 803; param keys 780 -> 780. Model counts: handler rows 1,069, effect types 803, param keys 780.
"1181": PAR-336 milestone 1: spell-cost discounts by colour pair / colour and type / historic, and the mana-retention static. (1) `static_spell_cost_tax_color_type` ("white creature spells you cast cost {1} less", Oketra's Monument and Kefnet's Monument: `spell_color` + `spell_type`); `static_spell_cost_tax_color_union` ("each spell you cast that's red or green costs {1} less", "blue spells and red spells you cast cost {1} less": `spell_color` as a list, ORed by `continuous.cost_reduction_for`, frame domain `list of str`); "historic" joins `SPELL_TYPE_WORDS` and `continuous._spell_type_matches` (RULE 700.6, Jhoira's Familiar). (2) `static_retain_mana` ("you don't lose unspent red mana as steps and phases end", RULE 500.4 + 106.4) emits the existing `retain_mana` static `continuous.empty_mana_pool` reads (Electro, Ashling). Urza's Incubator is hand-authored (`card_catalogue/u/urza_s_incubator.py`) so the parser does not gain the `spell_subtype_from_source` key for one unscoped chosen-type discount. Version-masked full-pool diff vs 1180: +10 MODELED (Goblin Anarchomancer, Jhoira's Familiar, Nightscape Familiar, Oketra's Monument, Kefnet's Monument, Sunscape / Thornscape / Thunderscape Familiar, Ashling, Flame Dancer, Electro, Assaulting Battery), 0 lost. Counts before -> after: handler rows 1,069 -> 1,069; effect types 803 -> 803; param keys 780 -> 780. Model counts: handler rows 1,069, effect types 803, param keys 780.
"1182": PAR-336 milestone 2: copy a stack object, counter with a stack-item qualifier, one-turn group grants. (1) `copy target triggered ability you control` (Strionic Resonator, Mister Fantastic, Kirol) is `copy_target_ability` with the new target kind `triggered_ability_you_control` (frame: ability pool, scope you, `stack_category` "triggered_ability", RULE 603.1; `STACK_CATEGORIES` gains the member, `Frame.names_triggered_abilities` mirrors the activated one, checked at announcement and at resolution). (2) "permanent spell" joins the spell-target type words (Lithoform Engine, Myojin of Cryptic Dreams): `card_types: ["permanent"]`, read by `targeting._spell_matches_filter` as any spell that is not an instant or a sorcery (RULE 110.1). (3) "copy it for each other instant and sorcery spell you've cast before it this turn" (Thousand-Year Storm) is `copy_spell` with `count_from_trigger_event: prior_instant_sorcery_casts`, a tally stamped on the SPELL_CAST event at cast time (RULE 601.2, 707.10). (4) Spell-target phrases gain "multicolored" (RULE 105.2a) and the tail "that targets you / a creature you control / a permanent you control" (RULE 115.1, closed vocabulary `target_frames.STACK_TARGET_CLASSES`); both travel in the existing `spell_filter` param (now read by `counter`) as the filter keys `multicolored` / `targets_any`, so no param key is added. `counter target spell or ability that targets ...` (Siren Stormtamer) is a counter on the `spell_or_ability` kind whose ability pool also honours `targets_any`. (5) `you and permanents you control gain hexproof until end of turn` (Dawn's Truce, Lazotep Plating) adds the existing `grant_player_hexproof_until_eot`; `your life total can't change, and permanents you control gain <keywords> until end of turn` (Flare of Fortitude) uses the new alias type `lock_player_life_until_eot` (RULE 119.6, a turn-stamped `PlayerShieldEffect` life lock swept at cleanup); the group pump accepts "also gain" (Heroic Charge, Kytheon's Tactics, When We Were Young, Sanctified Charge). Illusionist's Bracers is hand-authored (`card_catalogue/i/illusionist_s_bracers.py`). Version-masked full-pool diff vs 1181: +29 MODELED, 0 lost. Counts before -> after: handler rows 1,069 -> 1,072; effect types 803 -> 804; param keys 780 -> 780. Model counts: handler rows 1,072, effect types 804, param keys 780.
"1183": PAR-336 milestone 3: cast or play the exiled card, a chosen creature type, reanimation with a bound. (1) `You exiled a land card this way` joins the this-way producers for `exile_top_of_library` (Bonehoard Dracosaur, RULE 608.2c). (2) `{N}: shuffle your library, then exile the top card. Until end of turn, you may play that card without paying its mana cost` prepends `shuffle` to the cast window (Urza). (3) `as this enters, choose a creature type; enters with a counter for each creature you control of the chosen type` is an entry-counter condition (Banner of Kinship, RULE 614.1c). (4) `put any number of creature cards from your hand onto the battlefield` reuses `put_from_hand_onto_battlefield` with the search cap (Ghalta). (5) `return any number of permanent cards with different names` / `up to N creature cards with total mana value M from your graveyard to the battlefield` widen `return_from_graveyard` (pick count and budget, existing key `distinct_names` now framed; Eerie Ultimatum, Lively Dirge). (6) The solved-Case top-of-library permission lead is accepted (Case of the Locked Hothouse). (7) Valgavoth, Wild-Magic Sorcerer, Ugin Eye of the Storms, Patriarch's Bidding and Chandra Torch of Defiance are hand-authored; engine support: `graveyard_redirect` scope `opponent_uncontrolled` (a closed-vocabulary categorical value) with `track_exiled_with` linking, `life_payment` on the linked-exile permission (RULE 118.9), `grant_keyword` `from_zone`, and `if_not_cast_specs` on the resolution play offer (RULE 608.2g). New effect types `each_player_chooses_type_return_all` (move_object) and `chandra_exile_cast_or_burn` (exile); no new param key. Counts before -> after: handler rows 1,072 -> 1,072; effect types 804 -> 806; param keys 780 -> 780. Model counts: handler rows 1,072, effect types 806, param keys 780.
"1184": PAR-336 milestone 4: the open top-1,000 singletons, Morophon and Cavern-Hoard Dragon. (1) `the greatest number of <things> an opponent controls` is the count selector `{..., "of": "opponents", "aggregate": "max_per_player"}` (RULE 102.2: the largest single opponent's count, `continuous._count_structured`), so the self "costs {X} less, where X is ..." row claims Cavern-Hoard Dragon. (2) `during your turn, nonland permanent cards in your graveyard have retrace` widens the graveyard retrace grant: a leading "during your turn" is the `active_if: your_turn` gate (RULE 613.6, read by `continuous.granted_retrace_for`; the frame of `grant_retrace` gains the existing key `active_if`) and "permanent" expands to the non-land permanent types (Six). (3) `repeat the following process x times. each opponent loses N life unless that player sacrifices a nonland permanent of their choice or discards a card` reuses the counter pay-or-lose row with the spell's announced X as the repeat count (Torment of Hailfire). Engine: `continuous.cost_reduction_for` returns a coloured channel (`colored` on a contributor, "reduces only the amount of colored mana you pay", RULE 601.2f) that `GameEngine._adjust_cost` applies beside the self discount's, and `mana_produced_includes: chosen_color` reads the source's chosen colour live. Hand-authored: Morophon, the Boundless (coloured discount for the chosen type), Hammer of Nazahn (`attach_triggering_permanent`), Trouble in Pairs (three opponent triggers that each draw), Unbreakable Formation (Addendum counters and vigilance on the creature group), Caged Sun (chosen-colour extra mana), Descent into Avernus (one `bind` of X over tokens and damage), Spelunking (`placed_effects` life for a Cave, `lands_enter_untapped`). No new effect type, handler row or param key. Counts before -> after: handler rows 1,072 -> 1,072; effect types 806 -> 806; param keys 780 -> 780. Model counts: handler rows 1,072, effect types 806, param keys 780.
"1185": PAR-336 M5 (RULE 601.2, 104.2a, 201.2, 506.4, 614.1d, 702.126a, 702.73a, 102.2). (1) `base_pt_until_eot` takes "... and gain all creature types" as the layer-4 `type_change` changeling marker over the same group (Mirror Entity). (2) `loses_life_unless_sac_or_discard` takes the plain "unless they discard a card" (one `discard a card` cost; Painful Quandary). (3) `parse_count_condition`: "that player controls more <X> than you" is `opponent_has_more` with `of_player: active_player` (a new key on a condition dict, read by `static_conditions`; compares only the player whose step it is; Keeper of the Accord). Engine: `grant_flash_until_eot` carries `keyword` (a one-shot Convoke/Delve/Improvise grant on the next-spell record, read by `GameEngine._help_pay_keyword` and not a flash permission; the key already exists on `grant_help_pay_to_spells`, so no new param key, frame regenerated); `tap` honours `remove_from_combat` for a targeted creature; `GameState.spell_names_cast_this_game` and the effect condition `source_name_cast_this_game_at_least`; the trigger key `entered_untapped` reads the entering permanent for a group head; `create_token` `creators` gains the value `source_controller` (the ability's controller while the branch runs as another player). Hand-authored from existing types: Imp's Mischief, Reconnaissance, Archway of Innovation, Approach of the Second Sun, Mechanized Production, Charismatic Conqueror, Valakut the Molten Pinnacle, Dark Deal. No new effect type, handler row or param key. Counts before -> after: handler rows 1,072 -> 1,072; effect types 806 -> 806; param keys 780 -> 780. Model counts: handler rows 1,072, effect types 806, param keys 780.
"1186": PAR-336 M6 (RULE 105.2, 119.3, 121.1, 107.2, 603.2, 608.2d, 701.23, 701.10). (1) `double_pt_possessive` takes "... and it gains <keyword>" (Legion Leadership; one `pump` with `self_multiplier` and `keywords`). (2) New row `pump_gains_then_gets` for the keyword-first order "gains trample and gets +1/+0 until end of turn" (Fists of Flame); the new row exists because one regex cannot repeat the `kw`/`p`/`t` group names of the `pump` row. (3) `static_condition`: "you've drawn more than N cards this turn" is `drawn_cards_at_least` N+1 (Proft's Eidetic Memory), and "it escaped" is the `cast_via_escape` flag (Uro, Kroxa). (4) New row `each_opponent_loses_life_they_lost` (`lose_life` `measure_per_player` over the new categorical `resource` value `life_lost_this_turn`, read per player in `effect_amounts`; Wound Reflection), new row `draw_half_x` (`draw` count `{"kind": "x_paid", "divide": 2}`, Wan Shi Tong). (5) `player_event_head` verbs "search your/their library" -> `LIBRARY_SEARCHED`. (6) `amount_payment`: "discard any number of cards, then draw that many cards plus 1" -> two draws (Brass's Tunnel-Grinder front face). (7) `destroy_color_adj` and `_mass_group` read "that's one or more colors" as the five-colour `colors` / `color_any` filter, and `_mass_group` takes an announced-X mana-value ceiling (Ugin, the Spirit Dragon; Ugin, the Ineffable's -3), and a repeated owner scope "all A you don't control and all B you don't control" folds to one group (In Garruk's Wake). (8) A cast-trigger "counter that spell. This ability triggers only once each turn." carries the trigger limit (Jin-Gitaxias). (9) `split_effect_connector` keeps a two-colour "blue and black" token description together (Bitterbloom Bearer). (10) Temur Battle Rage hand-authored. Model counts: handler rows 1,075, effect types 806, param keys 780.
"1187": PAR-336 M9 (RULE 106.6, 122.6, 205, 508.1, 614.1, 702.2). (1) `mana_riders._type_word` / `_type_list` read a list of creature types ("Eldrazi spell or activate an ability of an Eldrazi" -> a list; Eldrazi Temple's colorless rider with a conjunction), and `mana_abilities._matches_type_word` accepts that list. (2) Hand-authored: Caduceus, Staff of Hermes, Dark Depths, Galadriel's Dismissal, Sting, the Glinting Dagger, The Skullspore Nexus, Marvin, Murderous Mimic, Valakut Exploration. Engine pieces without parser rows: static condition kind `source_in_combat_with`, `phase_out` over a `group_player`, `matching_power` in the EVENT_BATCH capture, combat filter key `without_same_name_as_reference`, and played lands now receive their printed entry counters (`_finish_land_entry`, RULE 122.6). No new effect type, handler row or param key. Model counts: handler rows 1,075, effect types 806, param keys 780.
"1188": PAR-330 M1-M3 (RULE 406.3, 700.3, 701.20, 701.40, 706, 508.1a, 509.1a). (1) New effect type `face_down_pile` (alias of `exile`, `game/effects/face_down_piles.py`): a pile of the resolving source, the top N cards of the library or a targeted graveyard's creature cards is exiled face down, shuffled with the seeded RNG, then manifested or put back on top; three rows claim Ghastly Conscription, Jeskai Infiltrator and Triumph of Saint Katherine. (2) `separate_piles` gains `piles: 3` with the existing `at_random` rider (Whims of the Fates), owners `active_player`, and the fates `only_attack` / `only_block` (Stand or Fall, Fight or Flight) backed by `GameState.pile_combat_limits_this_turn`, read by `_can_attack` and `can_block`. Reason for the new type: the pile is one object set across a source, a library top and a graveyard that no `exile` param or composition node carries; new key `piles`: the pile count of a separation; `from_zone` (existing source_zone key) is newly emitted by `face_down_pile`. Triumph's row carries the existing `all_or_nothing` rider (ruling: fewer than six cards, or the source gone, does nothing). Two pile combat limits in one turn intersect (each resolution opens its own allowed set). PAR-330 M4-M5 ship under the same version (hand-authored cards, no parser output change): the one-card `abstract_performance` special is retired for `reveal_split_piles` params (prebuilt `piles`, closed `fate` vocabulary). Model counts: handler rows 1,081, effect types 807, param keys 782.
"1189": BUG-98 (RULE 110.4). `_put_from_hand` read "put a permanent card from your hand onto the battlefield" as the type-line word `permanent`, which no card has, so Ugin the Spirit Dragon (-10), Emergency Powers, Kona Rescue Beastie, Redshift Rocketeer Chief offered nothing. A bare "permanent" segment now expands to the six RULE 110.4 permanent types (`card_query.PERMANENT_CARD_TYPES`), as the "historic permanent" branch beside it already did; `max_mana_value` and the other riders are unchanged. No new effect type, param key or target kind. Model counts: handler rows 1,081, effect types 807, param keys 782.
"1190": MEC-181 (RULE 508.1c, 509.1b, 506.2). Three static rows claim the attack and block restrictions the declaration check lacked, all as the existing effect type `combat_restriction` (an attribute of the source permanent, riding it via `affects: "self"`): `combat_count_cap` ("no more than N creatures can attack / block each combat", optionally "attack you" or "attack ~") emits `kind: max_attackers` / `max_blockers_total` with `count` and, for the aimed form, `defender_kind` (`player` = attackers aimed at the source's controller, `planeswalker` = attackers aimed at the source itself); `self_defender_bar` ("~ can't attack its owner" / "a player it has already attacked this turn") emits `cant_attack_owner` / `cant_attack_attacked_player`; `cant_be_attacked` ("~ can't be attacked") emits `cant_be_attacked`. The five new `kind` values join the closed `combat.COMBAT_RESTRICTIONS` vocabulary; `GameEngine.declare_attackers` / `declare_blockers` enforce them (counted per defender), `legal_actions` offers only legal declarations (new view keys `attack_headroom` / `block_headroom`, bots trim to them), Port Razer's memory is read from the turn's ATTACKS events (`turn_history.players_attacked_by`). No new effect type or target kind (ISA: `combat_restriction` stays a state-attribute effect). New param key: `defender_kind` is declared in the `combat_restriction` frame (existing "patient" key, `str`) but no MODELED parser spec emitted it before, like `from_zone` at 1188 (ceiling 782 -> 783). Newly MODELED: Silent Arbiter, Crawlspace, Port Razer, Bloodthirster, Caverns of Despair, Dueling Grounds, Judoon Enforcers, Tomik, Orzhov Lawmage; The Aetherspark hand-authored. Alexios, Assault Suit, The Eternal Wanderer and Mirri stay UNMODELED for other clauses. Model counts: handler rows 1,081, effect types 807, param keys 783.
"1191": MEC-183 (RULE 701.21a, 101.2, 108.3, 513.1). One static row `cant_be_sacrificed` claims "can't be sacrificed" as the existing effect type `sacrifice_prohibition` (a state-attribute static, ISA unchanged): the subject is `~` (`affects: "self"`), the host ("equipped creature", `attached_permanent`) or a group "<phrase> you control [but don't own]" (structured selector, the existing `controlled_not_owned` object filter), either as the clause's own subject, as one item of a predicate list (the remaining predicates go back to the static table and fail the clause if unread), or as a quoted grant with an optional "during your end step" gate (`active_if`: the existing `all` / `your_turn` / `during_step` kinds). The engine already stamps `cant_be_sacrificed_this_turn` for every sacrifice cost and effect. No new effect type, param key, target kind or condition kind. Newly MODELED: Zurgo, Thunder's Decree, Stilt-Man Towering Terror. Hithlain Rope, Garland Royal Kidnapper, Assault Suit and Alexios stay UNMODELED for other clauses. Model counts: handler rows 1,081, effect types 807, param keys 783.
"1192": MEC-182 (RULE 509.1, 509.1a-c). No parse behaviour changes; the version moves because the generated `frames.py` gained the effect type `choose_blocks_this_turn` (alias of `create_continuous_effect`, ISA: a turn-scoped who-declares modifier; no params) and `combat_restriction` gained the categorical kind `attacking_player_chooses_blocks` (a global, source-borne who-declares modifier, like `max_blockers_total`). Odric, Master Tactician, Brutal Hordechief and Invasion Plans are hand-authored (singleton clauses); the engine resolves the declarer in `GameEngine.block_declaration_chooser`, the session routes/refuses the declaration, and `legal_actions`/bots project it to the chooser. Model counts: handler rows 1,081, effect types 808, param keys 783.
"1193": ENG-76 and the first PAR-339 batch (RULE 601.2f, 109.5, 701.6a, 708.4). (1) A class of spells is one `spell_filter` read by `spell_phrase.parse_spell_class` and judged by `game/spell_class.py`; the static rows that each read "creature spells you cast", "the first <class> spell each turn" or "spells with mana value N" with keys of their own are merged (`rows_spell_class.py`). Retired keys in effect params: `from_graveyard_or_exile`, `spell_color(s)`, `spell_is_commander`, `spell_legendary`, `spell_max_mana_value`, `spell_min_mana_value`, `spell_min_power`, `spell_subtype`, `spell_subtype_from_source`, `spell_type` (still a condition key); new key `spell_not_owned`. Retired condition kinds: `first_subtype_spell_this_turn`, `first_legendary_creature_spell_this_turn` (now `first_each_turn` beside the filter). (2) "This spell costs <amount> less / more to cast <gate>" is one row for generic and one-colour amounts with the gate before or after it (`static_self_cost_gated`); new cost-gate wordings on existing condition kinds, `opponent_has_more` gains `margin`. Diff vs 1192: +78, 0 lost. Model counts: handler rows 1,081, static rows 188, line rows 81, effect types 808, param keys 780.
"1194": PAR-339 batch 2, granted spell keywords (RULE 702.51, 702.126, 702.66, 702.85, 702.144, 702.88, 702.61, 702.15, 601.2). (1) "<class> spells you cast / control have <keyword>" and "the first <class> spell you cast each turn has <keyword>" are one row (`static_spell_class_keyword_grant`) that reads the class with `spell_phrase.parse_spell_class` and emits `grant_spell_keyword` with the class keys `cost_reduction` already carries (`spell_filter`, `spell_cast_from`, `not_from_hand`, `spell_not_owned`, `first_each_turn`) plus `active_if` and `mana_source_kind`; the keyword list is closed per pair (`type_key_words`: convoke, improvise, delve, cascade, storm, demonstrate, rebound, split second, lifelink, deathtouch, a repeated word is that many instances). "Affinity for <quality>" over a class is RULE 702.41a's "costs {1} less for each <quality> you control", a `cost_reduction`. Casualty, conspire, replicate and one-shot "the next spell" grants stay unclaimed. The row replaces `static_storm_grant` and `static_instant_sorcery_spell_damage_keyword`. (2) Engine: `spell_class.keyword_grant_instances` is the one hook for every granted spell keyword (cost helpers through `granted_help_pay_keyword`, cast triggers through `granted_cast_keyword_instances`, demonstrate once per instance, rebound at cast and at resolution, lifelink / deathtouch / split second through `_apply_spell_keyword_grants`); "first each turn" counts the matching casts before the spell's own `SPELL_CAST` event, those before the source arrived included. The retired parallel paths are `grant_help_pay_to_spells` (effect type, layer `spell_help_pay_grant`) and the `grant_keyword` ``affects: spells_you_cast`` branch with its filter keys; their cards (Inspiring Statuary, Party Thrasher, Dazzling Theater, Wildsear, Wild-Magic Sorcerer, Rain of Riches, Hoarding Broodlord) use `grant_spell_keyword`, and the three whose text the row now reads are no longer hand-authored. Diff vs 1193: +21, 0 lost. Counts before -> after: static rows 188 -> 187; effect types 808 -> 807. Model counts: handler rows 1,081, static rows 187, line rows 81, effect types 807, param keys 780.

"1195": PAR-339 batch 3, additional costs to cast a spell (RULE 601.2b, 601.2f-h, 118.8, 701.17, 701.9, 122.1). The additional-cost line reads the shared activation-cost grammar (`catalogue/cost_text.scan_cost_text`) and maps each hit to a structured `additional_cost` key, so the gate's cost-referent logic keeps working and the engine pays a real cost: one or more of sacrifice N <permanent phrase>, discard N / a <colour/type> card / your hand / X creature cards, tap N untapped <permanent list> you control, exile a creature you control, put a -1/-1 counter on a creature you control (`blight_required`, blocks casting without a creature), put an exiled card of an opponent's into its owner's graveyard. A conjunction ("sacrifice a creature and discard a card") is one multi-key `additional_cost` dict (`spec.ADDITIONAL_COST_CONJUNCT_KEYS`). "Any number" costs announce once and shrink the price per object: tap any number, exile any number of <qualified> cards from your hand, remove any number of counters from among creatures you control (`exile_from_hand`, `remove_counters` dict forms); the "this spell costs {N} less for each <verb> this way" tail now reads sacrificed, tapped, exiled and removed, and the selector `announced_sacrifice_count` is renamed `announced_cost_object_count`. Optional "you may behold ..." costs gate the paying variant on a real candidate. Four singletons are hand-authored in `game/card_catalogue`: Treacherous Greed (`sacrifice_filter` cast-path), Caller of the Hunt (`choose_creature_type`, announced with the cast), Kaervek's Spite (`sacrifice_all` + `discard: "hand"`), Swallow Whole (`add_counters` with `referent: "cost:tapped"`). Growth: no handler rows, no effect types, no param keys (`add_counters` gained the existing key `referent`; frames regenerated). New `additional_cost` kinds (not param keys): `exile_creature`, `put_opponent_exile_to_graveyard`, `blight_required`, `exile_from_hand`, `remove_counters`, `choose_creature_type`, `sacrifice_all`, `sacrifice_filter`; the `discard` dict form. Model counts: handler rows 1,081, static rows 187, line rows 81, effect types 807, param keys 780.

"1196": PAR-339 batch 4, cost changes of activated abilities and keyword costs (RULE 601.2f, 602.2b, 601.2c, 107.3f, 606.4, 702.6, 702.37, 702.143, 702.168, 702.170, 508.1a). (1) One reader `catalogue/ability_cost_clause.py` parses "this ability costs <N | {X}> less/more to activate <gate>" with the gates of "this spell costs ..." (`static_condition`, the windows, the per-counts) plus "if it targets <object>" (`if_targets`, `min_matching_targets`) and "where X is the power of the creature it targets" (`per_target_value`); activated abilities and equip lines share it, replacing six regexes in `segmenter/activation_clauses.py`. (2) Static rows widened, no new row: a colour adjective in the group of "activated abilities of <group>" (Gloom), "enchanted creature" as `attached_permanent` (Oppressive Rays), "abilities your opponents activate that target <object>" (Kopala), "the first activated ability of an <type> you activate each turn" (Tezzeret), the equip slots "that target enchanted creature" and "equip costs you pay" (Strong Back, Auriok Steelshaper), the spell-side "that target enchanted creature" (Strong Back), keyword-cost rows for "plotting / foretelling cards from your hand" (`any_turn` for foretell on any player's turn), "all morph costs" and a card's own "This cost is reduced by ..." on disguise (Fugitive Codebreaker, self-scoped, read while face down), "planeswalkers' loyalty abilities you activate cost an additional [+1]" as `additional_cost: {loyalty: N}` (Carth the Lion), "equipped creature's power" as the `equipped_creature_power` count (Glamdring), "you attacked with a <type or subtype> this turn" (`you_attacked_with_this_turn` with `card_type` / `subtype`; the ATTACKS event records `subtypes`) (Thaumaton Torpedo, Avengers Assemble!), and "sacrifice ~ unless you pay {N}. This cost is reduced by {M} for each <basic land type>" as `sacrifice_unless_pay` with the existing keys `generic` and `per` (Draco). (3) Engine: `ManaCost.reduce_generic` reaches the mana an announced {X} became (RULE 601.2f, 107.3f; `reduce_generic_and_x` retired), floors and `max_affordable_x` count it, a pure floor (Trinisphere) no longer carries a hidden "{1} less", activation reductions judge chosen targets after they are chosen (`TargetProbe` for the offer), morph / plot / foretell / disguise costs read `keyword_cost_changes`. 23 cards newly MODELED (Arm-Mounted Anchor, Auriok Steelshaper, Avengers Assemble!, Baru, Belt of Giant Strength, Carth the Lion, Cosmos Charger, Doc Aurlock, Draco, Exiled Doomsayer, Fugitive Codebreaker, Ghostfire Blade, Glamdring, Gloom, Hylda's Crown of Winter, Kopala, Loreseeker's Stone, Oppressive Rays, Raft Security Officer, Strong Back, Tezzeret, Thaumaton Torpedo, Wayta), 0 lost; Crown of Gondor, Warrior's Blades and Plate Armor keep their meaning (Crown of Gondor's "costs {3} less if you're the monarch" had been dropped silently and is now modeled). Growth: param keys +1 for 23 cards (`any_turn` is new, `per_target_value` replaces `per_target_plus_one_counter`; the 23 newly modeled cards pay for the one net key). No handler rows, effect types, static rows or line rows. Model counts: handler rows 1,081, static rows 187, line rows 81, effect types 807, param keys 781.

"1197": PAR-339 batch 5, "<effect> unless <player> pays <cost>" (RULE 118.12, 608.2b, 601.2c, 101.4). (1) One row `catalogue/effect_rows/unless_pays.py::unless_pays` (last in `HANDLERS`, `fallback_for` the older self / counter / damage "unless you pay" rows) parses the body of the last sentence and wraps it in the existing payment nodes, no new effect type: payer "you" -> `pay_cost_then` with the body as `else_effects`; "its controller" / "that player" -> `pay_cost_then` with `payer` `target_controller` (one announced object target) or `previous_target_controller` (the object a trigger, an iteration or an earlier clause names, through `trigger_subject_referent` / `for_each`); "any player" -> `all_players_decline_or` (turn order, one payment ends the sweep). An unconditional sentence before it stays unconditional (Wild Might, Rhystic Shield, Withdraw); "an additional" before a P/T pump is read as the plain pump. (2) Engine: `pay_cost_then` and `all_players_decline_or` gained `unless` (the existing key name of `optional`): the else / main body announces its targets (RULE 601.2c) and resolution asks nobody once its sole target is illegal (RULE 608.2b); the sweep runs the main effect on the announced targets and keeps `previous_selector` across the question; the `all_decline_or` prompt names its source and cost. "that player" names the player the body named last: after "its owner's ..." it is the owner (Cut the Tethers), so `pay_cost_then.payer` gains the closed value `previous_target_owner` (the owner of the object the previous clause chose, RULE 108.3; declared in `vocabulary.py` and `type_key_words.py`, the name already used by `draw.player`); after "its controller" / "that creature's controller" or with no antecedent it stays the controller, and an announced target whose owner would be asked fails closed. Counter bodies stay with their own rows. A `trigger_subject_referent` (acting `controller`) whose subject has left the battlefield still runs a body that only concerns a player, with the subject's last-known controller from the event (RULE 608.2h; `GameContext.last_known_controller_id`, read by the `previous_target_controller` payer): Seizures still asks and hurts the creature's controller, while a body acting on the object ("destroy it", Plague Fiend) asks nobody. (3) Goblin Flotilla hand-authored (`pay_cost_then` around a `grant_until` of two granted BLOCKS triggers until end of combat). 16 cards newly MODELED (Cut the Tethers, Erratic Portal, Goblin Flotilla, Heroism, Icy Prison, Nakaya Shade, Plague Fiend, Power Taint, Rhystic Deluge, Rhystic Shield, Rush of Inspiration // Crackling Falls, Seizures, Vaporous Djinn, Warping Wurm, Wild Might, Withdraw), 0 lost. Growth: handler rows +1 for 16 cards (the one "unless <player> pays" row replaces a row per card). No new effect type or param key name (`unless` is declared on two more frames). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 781.
"1198": PAR-339 batch 6: cost changes of the remaining cards (RULE 601.2b, 601.2c, 601.2f, 611.2, 118.7, 118.12, 602.2b, 702.6a, 702.33b). (1) Self cost gates read the open target vocabulary of the ability side (`ability_cost_clause.parse_target_gate`, now also "that was dealt damage this turn", "whose controller <state>", "A or B <noun>", "<types> spell", "a spell or ability that targets <X>" as `stack_object_targets`): `cost_reduction` `affects: self` with `if_targets`, judged on the chosen targets (`continuous._self_if_targets_ok`; the offer shows the best case, a tax needs targets). "If it's bargained" is decided at 601.2b (`effective_cast_cost(bargained=)`). Two modifiers in one clause ("{1} less ... and {1} less ...", ". it also costs ...") are two statics; a coloured symbol can scale with a count (`_colored_cost_amount`). (2) Coloured reductions follow RULE 118.7b/c: "{U} less" takes the blue pips and the excess (all of it when the cost has no blue pip) comes off the generic part (`ManaCost.reduce_mana_of_type`, spells, a spell's own discounts and activated abilities); the param `colored_only` carries "This effect reduces only the amount of colored mana you pay" (Morophon, Edgewalker, Ragemonger, Bard Class) and keeps the colour-only reading; `colored_or_generic` never shipped. Eluge, the Shoreless Sea is read by the parser. (3) RULE 601.2f order: `effective_cast_cost` adds commander tax, kicker, buyback, entwine, modal, strive and the other mana additions (`_added_cast_costs`) before the one `_adjust_cost`, for the alternative-cost paths too; Henzie, the exile discount and Harmonize reduce through it, cost floors come last. (4) Counts: `{"events_this_turn": <trigger>}` (history phrases now also for an opponent or any player, "cycled or discarded"), named selectors `opponents_you_are_attacking`, `opponents_you_have`, `counters_among_players_and_permanents`, `starting_life_above_life_total`, `commander_casts_this_game` for a spell class, the spell-relative `graveyard_cards_named_like_spell` and `card_types_shared_with_linked_exile` (read with the spell being cast; the gate stamps `track_exiled_with`), "instant, sorcery or Adventure card" as one count noun. Conditions: `opponent_attacked_you_last_turn`, `creature_card_to_graveyard_this_turn`, `spells_cast_this_turn` with scope `opponents` (cost gate only). Filter keys: `controller_where`, `could_produce_mana`; spell tail `that shares a creature type with ~`. (5) A static cost modifier under a clock is a floating static (`duration_composition.timed_cost_modifier`): Tax Collector, Elspeth Conquers Death. "Kicked" is a spell-class word for cost changes only (`parse_spell_class(cost_modifier=True)`; the kicker count is priced at 601.2b and stamped on the cast event). (6) "This spell costs N life more to cast for each target" (self life tax per target); "if any player pays {N}, <effect>" shares the unless-pays row (`all_players_decline_or` with `paid_effects`); "Equip--Pay {A} or <cost B>" binds two equip abilities (not with "Activate only once each turn"). (7) "Spells / activated abilities cost an additional \"sacrifice a Swamp\" for each black mana symbol in their mana / activation costs" (Drought) shares the additional-activation-cost row: `cost_reduction` `scope: cast_additional` (new scope word, a spell side) or `scope: activation`, with `additional_cost: {sacrifice, per_symbol}`; the engine adds one sacrifice slot per symbol (`continuous.imposed_additional_cast_cost`, `additional_activation_costs(cost=)`, `ActivationCost.with_additional_costs` ``count``; a spell's imposed cost joins its own through `GameObject.additional_cast_cost`). (8) Engine: `TriggerSubjectReferentEffect` reads the last-known controller from the field of its event key (Repercussion); `GameState.tapped_to_pay_this_turn` records the permanents tapped for a source's ability costs (filter key `tapped_to_pay_for_reference`, read with the visit the source left: Vodalian War Machine, hand-authored); a spell's frozen target may be a stack object whose own targets are judged (Not of This World). Hand-authored: Kaervek's Torch (`cost_reduction` `from_stack`: the static functions while its spell is on the stack), Vodalian War Machine. `crystal_shard.py` removed (the parser reads it). Cards: Assassin's Ink, Astral Confrontation, Avatar of Growth, Avenge, Bitter Downfall, Bloodthorn Flail, Brush Off, Cemetery Prowler, Delightful Discovery, Dire Downdraft, Drought, Elspeth Conquers Death, Eluge, Ertai's Scorn, Font of Magic, Geistlight Snare, Hamlet Glutton, Hearth Elemental // Stoke Genius, Hollow One, Hum of the Radix, Ice Out, Johann's Stopgap, Kaervek's Torch, Khalni Hydra, Locket of Yesterdays, Lullmage's Domination, Lumbering Megasloth, Macabre Reconstruction, Mistform Warchief, No One Left Behind, Not of This World, Obsidian Charmaw, Phyrexian Purge, Revoke Demise, Rhystic Scrying, Roadside Blowout, Sailors' Bane, Shadow of Mortality, Tax Collector, The Balrog, Thrasta, Vine Gecko, Vodalian War Machine, plus Frantic Firebolt, Gavel of the Righteous and Titanic Brawl (hand-authored, now also read by the parser). Full-pool diff vs 1197: 44 cards UNMODELED -> MODELED (Vodalian War Machine is hand-authored), 0 lost; the only already-MODELED cards whose IR changed gained the flag `colored_only` (Bard Class, Edgewalker, Ragemonger, Morophon). Growth: param keys +1 for 4 cards (`colored_only` is the exception to the RULE 118.7b/c spill that every other coloured reduction has by default, read from the sentence "This effect reduces only the amount of colored mana you pay" on Bard Class, Edgewalker, Ragemonger and Morophon). No handler row, static row, line row or effect type added (the Drought rows and the stack-object gate extend existing rows). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1199": BUG-104: a keyword line claims only the parts it can read (RULE 702, 702.19c-g, 702.82a). Cause: `_KEYWORD_TOKEN_RE` anchored the keyword word and ended in a greedy `.*$`, so any text after a keyword word was claimed with it ("trample over planeswalkers" read as a plain "trample" token while `parse_keywords` only knew the Scryfall array). `keyword_tail_is_read` now judges the tail by the keyword's shape: a flag keyword carries none (closed exceptions: Partner's named variants and the "Partner with" / "Bands with other" alias spellings), a number keyword only N or X, "Devour [quality] N" a quality the sacrifice can name (`devour_sacrifice_what`: a sacrificable card type or a subtype of the closed vocabulary) and "Crew N. Activate only once each turn." its carried rider; cost and quality keywords keep their own extractors. `is_keyword_line` splits a list on `;` as well as `,` (old printings: "Flying; banding"). New keyword row "Trample over planeswalkers" (702.19, flag, slug `trample_over_planeswalkers`): Scryfall folds it into "Trample", so `parse_keywords` reads it off the printed keyword line (`keyword_line_prints`) and drops the folded plain "Trample" when only the variant is printed (Kevin, Questing Dragon). Engine: `combat.has_trample_over_planeswalkers` / `combat.tramples`; `combat_damage_division` tiers (blocker, attacked, planeswalker's controller) with a loyalty floor that counts other creatures' damage (702.19c), the defending player in place of a planeswalker that left combat (702.19e), plain trample never reaching the player of an attacked planeswalker (702.19f); unblocked variant attackers divide too. "Devour [quality] N" now sacrifices that quality (`DevourEntryEffect.quality`; frame key `quality` added to `devour_entry`, a key that already exists elsewhere). Full-pool diff vs 1198 (35,493 cards, specs compared one by one): 0 gained, 1 lost to UNMODELED: Arcbound Wanderer (EDHREC 20206; "Modular--Sunburst" carries no N, the sunburst count was dropped and Sunburst itself has no engine behaviour). Spec changes on the other 4 cards: Thrasta, Tempest's Roar (9742) gains the variant keyword; Famished Worldsire (3575), Feasting Hobbit (4028) and Caprichrome (26881) now carry the Devour quality they used to drop (they sacrificed creatures for it); Kevin, Questing Dragon (UNMODELED) trades the folded plain trample for the variant. Growth: none in the five counted measures; the closed keyword vocabulary +1 row for 2 cards (Thrasta, Kevin), 702.19c is a CR keyword. Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1200": BUG-105: a keyword's cost is mana and whatever else it prints (RULE 601.2b, 118.8, 702.37e). Cause: the keyword extractor's COST shape (`_COST_RUN`) read only `{...}` symbols, so "Flashback--{1}{U}, Pay 3 life" stored `{1}{U}` (Deep Analysis charged no life) and a cost with no mana ("Buyback--Sacrifice a land", "Cycling--Pay 2 life", "Kicker--Sacrifice a creature", "Morph--Discard a card") stored no cost at all, so the option was never offered. New `catalogue/keyword_costs.py` (pure, no `game/` imports): a closed table of the keywords that print a dash cost and, per keyword, the cost components the engine pays (`scan_cost_text` hits); `keywords.parse_keywords` stores the WHOLE dash cost in the keyword's existing `cost` param when every part is paid and otherwise emits no spec, and `is_keyword_line` refuses the line, so the card is UNMODELED instead of cheaper than printed (the same gate rule as BUG-75/BUG-104). Ward keeps its text via the same reader for the two mangled shapes ("{2}, Pay 2 life": Captain Howler, Ovika, Gisa; "Discard a card or pay {2}" is a choice no payer asks, so Titania is UNMODELED; "Waterbend {4}" keeps its documented plain-{4} simplification). Morph reads "Reveal a <colour> card in your hand" as a cost of turning the permanent face up (`KEYWORD_REVEAL_RE`, no new cost component in the shared grammar). The additional-cost payers pay no energy (RULE 107.14), so a flashback/kicker/buyback/morph/replicate cost with `{E}` is refused; unearth keeps "Pay eight {E}" whole (Salvation Colossus stored `{E}`). Landwalk: only a land subtype or "<quality> land" before "walk" is a landwalk (Bane's Invoker's ability word "Wind Walk" read as a landwalk with the quality "wind_"; "loses first strike or swampwalk" read the slug `first_strike_or_swampwalk` as one). Engine (no new effect type, param key or target kind): `game/keyword_costs.py` splits a printed cost into its mana and an `ActivationCost`; flashback's non-mana part is the cast permission's additional cost, kicker's and buyback's are folded into the cast's additional cost (`_additional_cost_with_escalate`), all paid by `_pay_additional_cast_cost` with the caster's picks and X bound to the spell's X, also on a free cast (RULE 118.9: kicker and buyback still owed); buyback is its own offer (`buyback: true`); cycling/eternalize/embalm/unearth already paid the activation cost text; madness/freerunning/dash/miracle use the alt-cost payer; morph/disguise turn-face-up options carry an additional cost, one offer per legal set of picks (`turn_face_up` takes `sacrifice_choice(s)`, `discard_choices`, `hand_card_choices`). `combat.protections_of_text` reads "Protection from Vampires, from Werewolves, and from Zombies" as three qualities (Elite Inquisitor, Oversoul of Dusk). Full-pool diff vs 1199 (35,493 cards, specs compared one by one): 0 gained, 15 lost to UNMODELED, 68 spec changes (every keyword that printed more than mana now carries the whole cost; Bane's Invoker loses the bogus landwalk). Lost: Urborg (9216, was MODELED through the bogus landwalk slug), Exterminate! (10009) and Psionic Ritual (10437, replicate "Tap an untapped <type>"), Kindle the Inner Flame (12898, "behold"), Escape Detection (13569, freerunning "return a blue creature"), Veil of Secrecy (15770), Roar of Jukai (25669), Hundred-Talon Strike (26694), Horobi's Whisper (22361) and Torrent of Stone (28503) (splice with a non-mana cost), Reiterating Bolt (18322, replicate in energy), Solar Tide (20256) and Betrayal of Flesh (22330, entwine "Sacrifice N lands"), Flash of Insight (21452, "exile X blue cards"), Titania, Rugged Rumbler (27206, ward choice). Reconfigure "Pay {2} or {E}{E}{E}" (Razorfield Ripper) is read like the equip idiom: one attach ability per cost (`RECONFIGURE_DASH_COST_RE`, `equip_dash_alternatives`), the energy one paid by the activation payer, where only the {2} was bound before. Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1201": MEC-187: the keyword costs that print more than mana are paid whole (RULE 601.2b, 118.8, 702.21a, 702.42a, 702.47a, 702.56a, 701.4a). Cause: the BUG-105 reader refused splice, entwine, replicate, flashback "behold"/"exile X <colour> cards", freerunning "return a <colour> creature" and ward "Discard a card or pay {2}" because no payer asked them. `catalogue/keyword_costs.py`: entwine and splice read the additional-cost components, replicate those plus energy; `keyword_behold` reads "Behold three Elementals" and `KEYWORD_OPPONENT_LIFE_RE` "An opponent gains 5 life" (keyword-only shapes, stripped before the shared grammar like the morph reveal); `cost_choice_alternatives` reads a ward "A or pay B" and every alternative must be payable. `cost_text`: a return-to-hand cost may name a colour ("a blue creature"), and "exile X blue cards from your graveyard" is read. Splice stores `quality` (`arcane` / `instant_or_sorcery`) from "Splice onto <quality>"; 26 splice cards (Glacial Ray, Everdream, Through the Breach, Fell Beast's Shriek ...) change spec by that one param and now actually splice. Engine (no new effect type, param key or target kind): `ActivationCost.behold_count` (cost component), energy / opponent-gains-life / behold paid by `_pay_additional_cast_cost`; Entwine, each announced Splice card and each Replicate payment join the cast's additional cost (`_keyword_additional_costs`); printed Replicate is an announced instance (`replicate.costs_for`, it had been granted-only, so Pyromatics-shaped cards never replicated) and parser Entwine/Splice are offered at all (the binder falls back to the printed entwine cost; `splice.options` honours `quality`; spliced text is targeted); flashback "exile X" takes X and the pool filter; ward keeps `cast_alternatives` and the paying player picks `pay:<n>`. Full-pool diff vs 1200 (35,493 cards, specs compared one by one): 14 gained, 0 lost, 26 spec changes (the splice `quality` param). Gained: Horobi's Whisper, Roar of Jukai, Hundred-Talon Strike, Torrent of Stone, Veil of Secrecy, Solar Tide, Betrayal of Flesh, Exterminate!, Psionic Ritual, Reiterating Bolt, Kindle the Inner Flame, Flash of Insight, Escape Detection, Titania, Rugged Rumbler. Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1202": BUG-107: "clash with defending player" names the player the source attacks instead of choosing one (RULE 508.5, 506.4, 701.30b). `keyword_actions._clash` emits `clash` with `player: {"of": "defending_player"}` for that phrasing (the existing player operand and the existing param key `player`; `with an opponent` stays the plain `clash` and now asks the controller, RULE 608.2d). Engine (no new effect type, param key or target kind): `ClashEffect` reads the operand; a defending player who is gone leaves a clash nobody else takes part in; the chosen opponent now fires its own `CLASHED` (own `won`) and `WON_CLASH` (RULE 701.30b/d). Full-pool diff vs 1201 (35,493 cards, specs compared one by one): 0 gained, 0 lost, 1 spec change: Marvo, Deep Operative. Growth: none in the five counted measures (the key `player` already exists; the frame of `clash` gains it). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1203": BUG-108: "forage or pay {B}" is an either/or additional cost (RULE 601.2b, 701.61a, 118.9). Cause: `_ADDITIONAL_COST_FORAGE_RE` swallowed "or pay {M}" and returned a bare `{"forage": True}`, so Feed the Cycle's cast never foraged and never paid the {B} either. `additional_cost_dict` now emits the existing `or_mana` shape with `forage` as the inner cost (`_or_mana_inner_cost`, `spec._OR_MANA_COST_KEYS`), the way "discard a card or pay {5}" already reads. Engine (no new effect type, param key or target kind): the forage branch is announced with the cast (a Food id or three graveyard cards in `graveyard_exile_choices`, `_split_exile_picks` reads several graveyard-exile costs of one cast in order), validated before anything is paid; a free cast now owes the additional cost's mana (`_free_cast_cost`). The generated `frames.py` gains the existing key `target_kind` on the hand-authored `memory_vampire_combat` (its reflexive trigger now targets a nonland card of the damaged player's graveyard; the trigger's own run targets any number of players). Full-pool diff vs 1202 (35,493 cards, specs compared one by one): 0 gained, 0 lost, 1 spec change: Feed the Cycle. Growth: none in the five counted measures (no new handler, static or line row, effect type or param key; `forage` joins an existing closed cost vocabulary). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1204": BUG-109: a printed "may" the engine took without asking is the right player's question. No parser handler changed; the generated `frames.py` gains the existing key `optional` on the hand-authored `taxed_draw` ("you may draw a card unless that player pays": Rhystic Study, Mystic Remora ask their controller after the payer has decided, RULE 118.12 and the 2023-09-01 ruling; Esper Sentinel's mandatory "draw a card unless" does not). Engine and catalogue (no new effect type, param key name or target kind): `DrawIfTriggerObjectGreatestPowerEffect` asks the entering creature's controller through an `optional` node after its power check (Selvala, Heart of the Wilds); Arcane Denial's delayed draw is two chained `optional` nodes (its controller may draw up to two); Ral, Monsoon Mage's won flip asks before the exile-and-return; the discard-exile triggers (Containment Construct, Currency Converter, Conspiracy Theorist), Runic Armasaur, Counterbalance and Powerbalance carry `AbilitySpec.optional`; Armored Skyhunter is `inspect_top_choose` (look at six, optional pick, the rest to the bottom at random). Round 2 (same version, unreleased): the quoted-grant row for "If this permanent would be put into a graveyard, you may put it on top of its owner's library instead" is removed from `static_rows/granted_abilities.py` (the replacement is optional and the graveyard funnel cannot wait for the answer: Pulmonic Sliver is UNMODELED; the mandatory self shuffle of Blightsteel Colossus is untouched), and seven hand-authored entries that took or dropped a printed "may" are removed (Songbirds' Blessing, Chain of Vapor, Chain Lightning, Zimone's Hypothesis, Noble Heritage, Battletide Alchemist) or rewritten (Ponder `look_reorder_top` with `may_shuffle`, Voltage Surge optional sacrifice cost, Misdirection `alt_cost`, Delver of Secrets "your" upkeep); the wrong authored entries of Renewed Faith and Dismantling Wave are removed so the parser's own reading (with the cycle trigger) applies. Engine only: "may assign combat damage as though it weren't blocked" is asked in the combat-damage division dialog (no spec change); Whirlpool Whelm asks through an `optional` node. Full-pool diff vs 1203 (35,493 cards, specs compared one by one, version stamp masked): 0 gained, 7 lost (Battletide Alchemist, Chain Lightning, Chain of Vapor, Noble Heritage, Pulmonic Sliver, Songbirds' Blessing, Zimone's Hypothesis: all now UNMODELED on purpose), 17 spec changes (Arcane Denial, Armored Skyhunter, Conspiracy Theorist, Containment Construct, Counterbalance, Currency Converter, Delver of Secrets, Dismantling Wave, Misdirection, Mystic Remora, Ponder, Powerbalance, Ral Monsoon Mage, Renewed Faith, Rhystic Study, Runic Armasaur, Voltage Surge). Growth: none in the five counted measures (no new handler, static or line row, effect type or param key; `optional` is an existing key). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.

"1205": PAR-342 milestone 1: a mass grant of keywords plus fixed protection (RULE 702.16a, 611.2c, 611.2). The existing `grant_fixed_protection` row (target / self subjects) also reads a group subject ("creatures you control gain lifelink, indestructible, and protection from each color until end of turn", Akroma's Will) and the "until your next turn" clocks, and strips the "and " an Oxford-comma list leaves on its last part. Emits the existing `grant_until` with each static carrying the group selector as `affects`; no new effect type, param key or target kind. Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.

"1206": PAR-342 milestone 2: the most popular static / quoted-grant / copy-exception / base-P/T sentences, each widening an existing row. (1) A copy's "except" list (`enter_as_copy_tail`) takes myriad (RULE 702.116a, granted instances are read by `_check_myriad`) and an article-less "it's legendary in addition to its other types" (RULE 707.9a: Auton Soldier, Sakashima the Impostor; Sarkhan, Soul Aflame now carries Legendary inside the copy instead of a second permanent type change), and the delayed "return ~ to its owner's hand at the beginning of the next end step" tail names the source itself (`capture: self`; Sakashima's granted ability, Rakalite). (2) `COUNT_X` reads "2 times X" as the existing `twice_x` sentinel (RULE 107.1b: Debt to the Deathless). (3) The typed-group "gets -1/-1 for each <kind> counter on them" reads "them" like "it" (`counters_on: affected`, RULE 613.4c: Toxrill). (4) The `base_pt_until_eot` row reads "~'s base power becomes equal to the number of <things> you control" as a layer-7b `pt_set` with a live `power_count` and the toughness half left alone (RULE 613.4b: PuPu UFO). (5) The compact inline "gets A or B until end of turn" modal (RULE 700.2) is read as ONE ability whose half is chosen as it resolves (RULE 608.2d; the official ruling for Liliana of the Dark Realms): a single `choose_effect_on_resolution` over the two halves, in loyalty and ordinary activated abilities alike. The effect gains the existing key `target_kind` (frame only): the ability's one target is announced when it goes on the stack (an Aura's "enchanted creature" is its host, not a target), `ChooseEffectOnResolutionEffect` carries the announced targets in the pending `effect_option` choice, and the chosen half applies to them on resolution (a gone target does nothing, RULE 608.2b). It replaces the earlier two-abilities reading, which made the choice at activation. Liliana of the Dark Realms is gained; Brightling, Endling, Greater Morphling, Multiform Wonder, Pemmin's Aura and Shorecrasher Elemental change from two abilities to one (the hand-authored Pemmin's Aura entry is rewritten the same way). (6) A group "have "A" and "B"" grant of two quoted abilities splits at the quote pair (planeswalker loyalty abilities, RULE 113.6: Ichormoon Gauntlet). (7) `grant_spell_keyword` takes ripple with its number as the existing key `amount` (RULE 702.60a: Thrumming Stone) and the engine collects a granted ripple per instance (`TriggersMixin._collect_granted_ripple_triggers`, `spell_class.keyword_grant_amounts`). Engine: `lands_enter_untapped` takes an optional structured `affects` group selector (existing key; `continuous.enters_untapped_from_static`). Hand-authored: Gond Gate (`lands_enter_untapped` over Gates you control) and Sphinx of the Second Sun (the existing `additional_beginning_phase` at each of your `main2` step begins). Full-pool diff vs 1205 (35,493 cards, specs compared one by one, version stamp masked): 12 newly modeled by the parser (Auton Soldier, Debt to the Deathless, Ichormoon Gauntlet, Liliana of the Dark Realms, PuPu UFO, Sakashima the Impostor, Thrumming Stone, Toxrill the Corrosive, plus Lazav Dimir Mastermind, Lazav the Multifarious, Muddle the Ever-Changing and Rakalite as side gains of the same rows), 2 hand-authored (Gond Gate, Sphinx of the Second Sun), 0 lost, 7 spec changes (Sarkhan, Soul Aflame; the six modal cards above). Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1207": PAR-342 milestone 3: static and quoted grants, each widening an existing row. (1) The gain-control-and-haste tail's antecedent reads "all creatures with power N or greater/less" (Mob Rule). (2) `earthbend X` reads "X is the number of experience counters you have" through the existing `experience_counters_you_have` selector (Toph, Earthbending Master). (3) A triggered modal block hands its subject's reading to every mode body (attached-permanent and self subjects), so a bare "it" in a mode resolves (The Spear of Leonidas, Pip-Boy 3000). (4) Protection qualities may carry a hyphen, and the closed protection vocabulary gains "ring-bearers" (RULE 701.54: Lord of the Nazgul), read in `combat.protection_qualities_cover` from the new `GameObject.is_ring_bearer` flag that `continuous` stamps for any player's Ring-bearer. (5) The exile-and-play pair takes "you may look at and play" and a multi-card face-down top exile (RULE 406.3: Expensive Taste, Mindleecher, Predators' Hour). Engine, no parser row: `die_to_exile` links its exile to its source (`track_exiled_with`, RULE 607.2a) and `linked_exile_move` grants `keywords` for the rest of the game (Gisa, Glorious Resurrector); `mill` takes the `enchanted_player` selector and creature filters the `has_tap_cost_ability` key. Full-pool spec diff (HEAD vs working tree, version stamp masked): 15 newly modeled (Mob Rule, Toph, The Spear of Leonidas, Lord of the Nazgul, Mindleecher, Pip-Boy 3000, Predators' Hour as parser gains; Alandra, Fraying Sanity, Gisa, Magewright's Stone, Nuclear Fallout, Oviya, Quest for Renewal, Shadow of the Second Sun hand-authored), Decadent Dragon // Expensive Taste newly MODELED on its Adventure face, 0 lost, 2 spec changes (Headliner Scarlett, Kogla and Yidaro: still unmodeled, one more claimed line each). Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1208": PAR-342 milestone 4: static and quoted grants, each widening an existing row. (1) `enters_tapped_static` reads a negated-subtype group through the shared characteristic grammar ("Non-Phyrexian creatures enter tapped", Phyrexian Censor; "nonbasic lands" keeps its own row). (2) The group type-addition row takes "but don't own" (`not_owned_by_you`, RULE 108.3: Laughing Jasper Flint) and reads irregular plurals through `singular_subtype` ("Mercenaries"). (3) "~ and other <group> you control have <keywords>" under an "as long as"/"during your turn" gate splits into the self grant and the group grant (Dion, Bahamut's Dominant). (4) A quoted grant may carry the "becomes tapped" trigger (`TAPPED` joins `GRANTABLE_TRIGGER_EVENTS`; Unctus, Grand Metatect; side gain Dionus, Elvish Archdruid). (5) The pump group subject takes "creatures you control with <keyword>" (Rammas Echor; side gains Rally of Wings, Mu Yanling, Serra the Benevolent). (6) The "each creature that's ..." row also reads "each creature you control has vigilance if it's white, hexproof if it's blue, ..." as one keyword grant per colour clause (Scion of Draco). (7) The group-protection row reads "You have protection from each of your opponents" as the existing `grant_protection_static` with `protects_controller` and the quality "each of your opponents", which `continuous.player_static_protection_covers` now answers for both targeting and damage (RULE 702.16k: Absolute Virtue). (8) Normalize folds "it and <group> you control gain <keywords> until end of turn" into the two grants (Wand of Orcus). (9) The referent condition grammar reads "its power/toughness/mana value is exactly N" (Amalia Benavides Aguirre). (10) The "dominate monster" ability word is stripped (Mind Flayer). (11) The variable-payment payoff reads "each player searches their library for up to X basic land cards, where X is the total amount of mana paid this way, puts them onto the battlefield tapped, then shuffles" (Collective Voyage). Hand-authored: The Ten Rings (hand size ten, end-step draw of the difference as one bound `10 - hand size`). Full-pool spec diff (HEAD vs working tree, version stamp masked): 16 newly modeled (Absolute Virtue, Amalia Benavides Aguirre, Collective Voyage, Dion, Bahamut's Dominant // Bahamut, Warden of Light, Laughing Jasper Flint, Mind Flayer, Phyrexian Censor, Rammas Echor, Scion of Draco, Unctus and Wand of Orcus as targets; Dionus, Mu Yanling, Rally of Wings and Serra the Benevolent as side gains; Legolas's Quick Reflexes already hand-authored), plus 1 hand-authored (The Ten Rings), 0 lost, 3 spec changes (Labyrinth Raptor, Nog, Ambitious Cadet, Rinoa, Angel Wing: still unmodeled, one more claimed line each). Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
"1209": PAR-342 milestone 5: static and quoted grants, characteristics and type changes, each widening an existing row. (1) The group type-addition row reads "but don't own" (`not_owned_by_you`) and irregular plurals ("mice"), and the typed-group anthem takes "other than ~" and "each creature ... gets" (Don Andres, Spider-Ham, Lifecraft Engine). (2) "<group> get +N/+N. As long as <cond>, they also have <keyword>." is one line of two gated statics (Radiant Destiny). (3) The self type-addition row takes a base P/T and a trailing "has <keyword>" ("~ is a 0/0 Eldrazi creature in addition ... and has annihilator 2", Idol of False Gods). (4) The becomes-in-addition row takes "and has no abilities" (`remove_all_abilities`, RULE 613.1f: Xu-Ifit, whose returned creature never triggers its own enters ability, RULE 603.6a, dropped by the same grant instruction), "(its|their) other" and the plural "they're" referent of a mass return (Grimoire of the Dead, Tangletrove Kelp with "other Clues you control"). (5) A delayed dying-return carries a rider list (`return_effects`, run on the returned object: Grave Betrayal). (6) "target creature gains / loses all creature types" (`add_subtypes [Changeling]` / `set_creature_types []`, RULE 205.3m; the empty replacement list is no longer dropped, and the every-type marker leaves with the types: Amoeboid Changeling, Oko, Lorwyn Liege). (7) The pump group subject reads "creatures defending player controls" (`group_player: event_player`, RULE 506.2: Silumgar, the Drifting Death). (8) "draw cards equal to the difference" below a hand size reads as `N - hand size` floored at zero (Iymrith, Damia, Doctor Octopus, Krang, The Ten Rings). (9) "the next spell you cast this turn has convoke / improvise / delve" is the one-shot help-pay grant (Wand of the Worldsoul, Archway of Innovation, Flockchaser Phantom). (10) "an opponent / a player discarded a card this turn" is an event-log gate and "each opponent with no cards in hand" a player-set predicate (Tinybones, Trinket Thief; side gain The Raven Man). Mirror Shield stays open (a granted "becomes blocked" trigger is not grantable). Full-pool spec diff (HEAD vs working tree): 22 newly modeled, 0 lost, 5 spec changes (Garland, Royal Kidnapper, Kozilek, the Great Distortion, Princess Twilight Sparkle, Thurid, Mare of Destiny, Valley Questcaller: still unmodeled, one more claimed line each). Growth: handler rows +3 for 9 cards (draw_hand_shortfall, grant_help_pay_next_spell and creature_types_target each name a shape with no existing row to widen). Model counts: handler rows 1,085, static rows 187, line rows 81, effect types 807, param keys 782.
"1210": PAR-342 milestone 6: static and quoted grants, group statements and condition phrases, each widening an existing row. (1) The typed-group statement grammar (`rows_typed_groups`) reads "lose(s) all abilities" as the layer-6 `remove_all_abilities` (RULE 613.7f; Poppet Stitcher's back face, side gain Humility, Akroma's Memorial, Dress Down), a keyword list ending in "protection from <quality>" as a `grant_keyword` plus a `grant_protection_static` (RULE 702.16a; Katilda's Rising Dawn), ", and it gets +X/+X" after an attached "has" clause, the relative-clause group "creature you control that's a Zombie or Mutant" (RULE 205.3m; Hancock, Ghoulish Mayor; a relative-clause group takes no ward or parametric grant), "where X is the number of counters on ~" (RULE 122.1, `total_counters_on_source`) and "where X is the number of creatures that entered the battlefield under your control this turn" (the new `count_selector` value `creatures_you_entered_this_turn`, read off the turn's event log, tokens included; Kinbinding). (2) The condition "it was cast" joins "you cast it" (`was_cast`; The Tarrasque), "no other creature has greater power" is the `creature_stat_extreme` reading of the chosen creature (Getaway Glamer), and `BECOMES_BLOCKED` joins `GRANTABLE_TRIGGER_EVENTS` (Stormsurge Kraken, side gain Mirror Shield). (3) Normalize: an attached sentence's later "As long as it's <quality>, it ..." names the host and becomes its own line (Tenza, Godo's Maul), and "~ enters tapped and with N counters on it" is the two entry statements it is (Noble's Purse). (4) "for each opponent you have" (`opponents_you_have`; Blazing Sunsteel); "snow lands your opponents control enter tapped" (RULE 205.4c; Reidane, God of the Worthy); the group subject "other creatures you control with power N or greater" (Cactusfolk Sureshot); the becomes row takes "Treasures you control" (Vihaan, Goldwaker); and "you may have it / <plural group> you control become <characteristics> in addition to its other types" is the optional additive change (Shadow Puppeteers, Vihaan; a copy, "no longer suspected" and the source's own "become" keep their rows). Hand-authored: Energybending (the lands you control gain all five basic land types until end of turn, locked group, then draw a card). Full-pool spec diff (HEAD worktree vs working tree, version stamp masked): 24 parser-modeled gains (Akroma's Memorial, Anti-Venom, Blazing Sunsteel, Cactusfolk Sureshot, Doomsday Excruciator, Dress Down, Getaway Glamer, Gustrider Exuberant, Hancock, Humility, Kinbinding, Mirror Shield, Noble's Purse, Reidane, Shadow Puppeteers, Sight of the Scalelords, Sludge Monster, Smuggler's Surprise, Sphere of the Suns, Stormsurge Kraken, Tenza, The Tarrasque, Vihaan, Wispdrinker Vampire; Katilda and Poppet Stitcher gain through their back faces), 0 lost, 1 spec change (Taught by Bruce Tarl: still unmodeled, one more claimed line). Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,085, static rows 187, line rows 81, effect types 807, param keys 782.
"1211": PAR-342 milestone 7: static and quoted grants, group statements and one-shot riders, each widening an existing row. (1) A later "Until end of turn, creatures you control get / gain ..." sentence of a multi-sentence line folds to the trailing duration like a line-leading one (Heroic Reinforcements; every other later "Until end of turn," sentence keeps its reading). (2) "<group> gain <keyword>" with no duration is the indefinite group grant (RULE 611.2a / 611.2c: `grant_until` ``rest_of_game`` over the group as it resolves; Chance for Glory) -- the existing `pump_and_grant_indefinite` row now takes a group subject without P/T. (3) "target creature gets +3/-3 and loses all creature types until end of turn" is the pump plus a layer-4 `type_change` ``set_creature_types: []`` on the same target (RULE 205.3m; Nameless Inversion; a "creatures target player controls" group stays unclaimed because the type grant would read the caster's group). (4) The count-phrase grammar and the group subject read the singular relative clause "each creature you control that's an artifact or Human" (Paladin Danse; side gains Hollowhenge Overlord, Moonlight Hunt, Pallid Mycoderm, Spirit of the Hunt, Finneas, Gray Harbor Merfolk), and "other attacking creatures you control with flying" (Steel-Plume Marshal). (5) "<host> has <keyword> during your turn. Otherwise, it has <keyword>." is the existing "otherwise" static pair with a turn gate (`your_turn` / its complement; Hunter's Blowgun), and "<host> has <kw> if <cond>, <kw> if <cond>, and ..." is one gated static per keyword (Multiclass Baldric). (6) The Aura "Enchanted creature is a <type> with base power and toughness N/M. It has <keyword> and loses all other abilities." (Spider-Man No More) and the opponent-scoped group "each creature target opponent controls loses all abilities, becomes a <type> in addition to its other types, and has base power and toughness N/M" (Curious Colossus; RULE 611.2c locked group). (7) "Artifacts and creatures entering don't cause abilities to trigger" is one `trigger_prohibition` per card type (Doorkeeper Thrull). (8) "you may have it connive" is "it connives" with the ability optional (Baron Strucker, with the existing "do this only once each turn" marker). (9) "put up to one target creature card from that player's graveyard onto the battlefield under your control. It enters tapped and attacking that player." is the existing tapped-and-attacking reanimation (RULE 508.4; Shark Shredder). (10) "Until your next turn, whenever <event>, <effect>" is a `create_turn_trigger` ``duration: your_next_turn`` (RULE 611.2b; Don't Move). (11) An announced-X "amass Orcs X" is sound in a spell (RULE 107.3c; Assault on Osgiliath, Summons of Saruman); engine: `AmassEffect` still creates the Army at X = 0 and makes an existing Army of another type the named type for good (official rulings 2023-06-16). Skipped as needing a new mechanism (see the ticket's residue): Change of Plans, Painter's Servant, Jin Sakai, Barbara Wright, Silverquill, Marina Vendrell's Grimoire, Storm, Shilgengar, TARDIS, Summoner's Grimoire, Overwhelming Victory. Full-pool spec diff (HEAD worktree vs working tree, version stamp masked): 21 newly modeled (14 target cards plus the 7 side gains named above and Summons of Saruman), 0 lost, 7 spec changes (Colorless Ultimatum, Jace, Architect of Thought, Jace, Reality Sculptor, Kibo, Uktabi Prince, Nightmares and Daydreams, Tamiyo Meets the Story Circle, Vault 12: The Necropolis: all still unmodeled, one more claimed line each). Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,085, static rows 187, line rows 81, effect types 807, param keys 782.
"1212": PAR-342 milestone 8: five widenings of existing rows, no new row. (1) The opponents' enter-tapped list accepts the Oxford-comma form "artifacts, creatures, and lands your opponents control enter tapped" (RULE 614.1; Frozen Aether, plus Kismet and Loxodon Gatekeeper as side gains). (2) The tapped-entry condition vocabulary gains `unless_your_turn` ("~ enters tapped unless it's your turn", Horned Loch-Whale; RULE 614.1, read as it enters against the active player), consulted by `enter_land_tapped`, its preview and the permanent-spell path in `_resolve_permanent_spell`. (3) The leading "Until end of turn," fold also applies behind a loyalty-cost prefix ("+1: Until end of turn, up to one target creature gets ..."; Arlinn Kord). (4) The typed-group predicate grammar accepts a quoted ability after a keyword list ("creatures you control have haste and "...""; the emblem single-quote nesting accepts the same shape): Arlinn Kord's emblem plus Tocasia, Dig Site Mentor, Esika, Sliv-Mizzet, The Knight of Land Drops, Criminal Past and Dancer's Chakrams as side gains. (5) The lockdown rider accepts the plural referent ("Those creatures don't untap during their controllers' untap steps for as long as you control ~"; Shipbreaker Kraken). Hand-authored: Sylvan Advocate, Gideon Blackblade, Aurelia, Exemplar of Justice, Life and Limb, Malboro. Skipped as needing a new mechanism (see the ticket's residue). Model counts: handler rows 1,085, static rows 187, line rows 81, effect types 807, param keys 782.
"1213": PAR-342 milestone 9: conditional grants ("<subject> has/gets <keyword or P/T> as long as <condition>"), seven widenings of the shared condition and subject grammar, no new handler row. (1) Condition vocabulary (`static_rows/static_conditions.py`, `count_phrase.py`, `history_phrase.py`): "a creature has a -1/-1 counter on it", "there are N or more cards in a single graveyard" (`max_per_player` over the graveyards), "an opponent owns a card in exile", "N or more different kinds of counters among <creatures>" (`distinct: counter_kind`), "N or more creatures are blocking it", "a creature with N or more level counters on it" (`has_counter_kind` + `counter_min`), "a transformed permanent" (RULE 701.27h), "it has <keyword>" (`has_keyword`), "you control a permanent named A or a permanent named B" (`control_named`), "an Equipment named X is attached to a creature you control" (the Equipment's controller is "you", official ruling 2021-11-19; `attached_to_creature: you_control`), "another Aura is attached to enchanted creature", "enchanted land is a basic Mountain", "{G}{W} was spent to cast this spell" (per-colour `mana_color_spent_to_cast_at_least`, with "if A or if B" disjunctions), "you attacked with N or more <subtype> this turn", "you've surveilled / rolled N or more dice this turn" (RULE 706.6 kept dice), "an opponent was dealt noncombat damage this turn". (2) New condition kind `as_attached_controller` (`game/static_conditions.py`): "its controller controls another creature / has seven or more cards in their graveyard" for an Aura or Equipment's host (Favorable Destiny, Predator's Gambit, So Tiny). (3) "<static>. It gets <X> instead as long as <cond>." (Precipitous Drop, Mind Carver, So Tiny: the base static gated on the complement) and the folded "additional" form (Bride's Gown, Groom's Finery) are two specs with complementary gates (`conditional_instead_specs`); "~ gets X as long as <c1>, has Y as long as <c2>, ... and has Z as long as <cN>" is one static per part (Tek, Tribal Golem). (4) "you and ~ have hexproof" / "you and other Heroes you control have hexproof" is the player static plus the object grant, gated together (Gruul Spellbreaker, Captain America); `player_hexproof` carries `active_if` (frame gains the existing key) and `continuous._player_static_grants` reads it. (5) The leading "Until end of turn," fold also applies behind a mana / tap cost prefix (Manor Gargoyle). (6) "protection from artifacts and from each color" in one list (Pristine Angel). (7) "destroy target <X> if it's a creature" reads "it" as the announced target (`of: chosen`) instead of the spell (Mythos of Nethroi). Engine: `combat._ORACLE_PATTERNS` no longer reads "<keyword> as long as ..." in a list of conditional grants as a printed keyword (Tribal Golem leaked haste, first strike and flying); `turn_history.attacked_with_matching` takes a minimum. Gained (parser): Mythos of Nethroi, Face of Divinity, Precipitous Drop, Deepway Navigator, Goblin Caves, Pristine Angel, Favorable Destiny, The Space Family Goblinson, Manor Gargoyle, Mind Carver, Goblin Shrine, Bride's Gown, Darkblade Agent, Groom's Finery, Whiplash Wordsmith // Vicious Verse, So Tiny, Predator's Gambit, Hundred-Battle Veteran, Liu Bei, Tenacious Hunter, Oculus Whelp, Tek, Swimmer in Nightmares, Champion's Drake, Warden of the Beyond, Rampaging Cyclops, Tribal Golem, Gruul Spellbreaker, Captain America. Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,085, static rows 187, line rows 81, effect types 807, param keys 782.
"1214": PAR-342 milestone 10: grants to a group or another subject ("<group> get(s) +N/+N / gain(s) <keyword>"). Shared group grammar (`effect_rows/shared.py` `_GROUP`, exported as `GROUP`): "other creatures you control with <keyword>", "creatures with / without <keyword or no counters on them>", "each N/N creature you control", "<type>s you control other than ~", "<colour> creatures and <colour> creatures you control"; `characteristic_phrase._word_fragment` reads an exact "N/N" word as the four min/max power/toughness bounds. `PT_DELTA` takes "an additional +N/+N" (RULE 613.4c, Take to the Streets). New `catalogue/pump_duration_rewrites.py`, tried by `segmenter/effect_body` only when the plain body is unclaimed: a pair "A gets X and B gets Y until end of turn" is two sentences (refused when A is a target and B an "other" group, since "other" must exclude that target), a leading "Until end of turn," moves to the tail (refused when a second subject follows an "and"), and one target's coordinated predicates ("gets +1/+0, becomes black, and gains shadow") are one sentence per predicate about "it" (RULE 608.2c). "target <X> other than ~" is the trailing spelling of "another target <X>" (`subgrammars.OTHER_THAN_SOURCE_TAIL`, `excludes_source`). The `pump_x` row takes a mixed "+X/-X" / "-X/+X" (one signed sentinel per axis, RULE 107.1b; Flowstone Slide, Belbe's Armor), and "for each <phrase> until end of turn" closes with the duration before the count so the amount grammar reads it (Tromp the Domains). Static groups (`rows_typed_groups`): "<~ or you> and <group you control> have/get ..." is two standing grants (Sigarda, Henry Wu); "creatures blocking or blocked by ~" / "attacking you" through `parse_count_phrase` (Alms Beast, Boarded Window); "cards in its controller's graveyard/hand" for an attached subject counts `of: attached_controller` (Righteous Authority, Death's Approach, Disturbing Conversion); an Aura's "all creatures able to block it do so" is `grant_keyword all_must_block` (Indrik Umbra); a quoted grant may end in ", \"" (Swashbuckler's Whip). Protection qualities "each of your opponents", "instant spells", "sorcery spells" and "non-<type> creatures" (`subtype_forms.negated_creature_quality_types`, judged by `combat._quality_matches_type`, RULE 702.16a) are read by the keyword-grant rows. `normalize` strips the "Beacon of Hope" ability word. Gained (parser): Sigarda Heron's Grace, Righteous Authority, Cliffside Rescuer, Viridescent Wisps, Triceraton Commander, Mirkwood Channeler, Sprite Noble, Swashbuckler's Whip, Stegron the Dinosaur Man, Devoted Caretaker, Rise of the Hobgoblins, Indrik Umbra, Skulduggery, Zealous Persecution, Elegant Entourage, Spare from Evil, Death's Approach, Disturbing Conversion, Junkyard Genius, Stronghold Overseer, Tromp the Domains, Devoted Paladin, Traitor's Clutch, Pendelhaven Elder, Alms Beast, Weed-Pruner Poplar, Take to the Streets, Flowstone Slide, Rookie Mistake, Hazardous Conditions, Chariot of the Sun. Side gains (no clause of their own in the batch): Belbe's Armor, Cultist of the Absolute, Disciple of Kangee, Gift of the Deity, Jump Scare, K'Vort-Class Raider, Lovestruck Beast, Ral's Staticaster, Strength of Night, Sylvan Advocate, Thran Forge, Watchdog, Yuna Hope of Spira. Growth: none in the five counted measures (no new handler, static or line row, effect type or param key). Model counts: handler rows 1,085, static rows 187, line rows 81, effect types 807, param keys 782.
"1215": PAR-342 milestone 11: characteristic-setting and scaled power/toughness. (1) New row `becomes_base_pt_equal` (`effect_rows/becomes.py`): "~'s / its base power and toughness become equal to ~'s or that creature's power and toughness until <duration>" and "...become x/x until <duration>, where x is ~'s power" (RULE 613.4b, 611.2c; Eldrazi Mimic, Galion Elvenking's Butler, Unruly Krasis), the donor measured once through the existing `bind` / `$becomes_p` placeholders; a missing duration or an unavailable donor stays unclaimed. (2) `pump_duration_rewrites`: the per-predicate split takes `~` and "that creature" as subjects and "loses" as a predicate ("~ becomes a Dragon, gets +5/+3, and gains flying and trample", Dragonsoul Knight, Paragon of the Amesha, Wishful Merfolk, Scuttling Sentinel, Primordial Plasm), a leading "Until end of turn," body may contain commas (RULE 611.2) and a sentence cut at its period regains it, "for each counter removed, ~ gets +2/+0" is the pump with the cost's tally (Blademane Baku). (3) The "becomes ..." body reads "<colour> <type> in addition to its other types" as a layer-5 colour set plus added types (RULE 105.3, 205.1b) and a keyword list after a base P/T ("with base power and toughness 4/4, flying, and haste", Bogardan Dragonheart; `has` no longer blocks "haste"); "you may have target land become ..." and a bare "have ~ become ..." are read (Graceful Antelope, The Fantasticar). (4) A copy's "except" tail keeps a keyword list whole and reads "they're 3/3 creatures in addition to their other types" as the added card type (Rebuild the City, The Jolly Balloon Man). (5) Count vocabulary: " in your opponents' hands" and "color among <group>" (Enemy of Enlightenment, Earthen Ally, Conqueror's Flail, Faeburrow Elder). (6) Statics: the Aura "has base power and toughness P/T, has K, loses all other abilities, and is a <colour> <type> in addition to its other colors and types" (Deep Freeze), "enchanted land is every basic land type in addition to its other types" (Nylea's Presence), (Alloy Golem's "~ is the chosen color" is hand-authored on the existing `color_change` / `colors_from_source`, not a parser row). (7) Vocabulary: `put_revealed_card.whose` also admits `target` (Duskmantle Seer's reveal, engine side 4cd3b02c). Gained (parser): Eldrazi Mimic, Galion Elvenking's Butler, Unruly Krasis, Dragonsoul Knight, Paragon of the Amesha, Wishful Merfolk, Mizzium Tank, The Fantasticar, Scuttling Sentinel, Bogardan Dragonheart, Blademane Baku, Earthen Ally, Enemy of Enlightenment, Rebuild the City, Graceful Antelope, Deep Freeze, Nylea's Presence. Side gains: Oko the Trickster, Traitorous Instinct, Invasion of Muraganda // Primordial Plasm; Conqueror's Flail, Faeburrow Elder and The Jolly Balloon Man now also parse (all three are hand-authored and run from the authored entry). Growth: handler rows +1 for 3 cards (becomes_base_pt_equal names the donor-creature shape of Eldrazi Mimic, Galion Elvenking's Butler and Unruly Krasis; the measured-P/T row reads no donor). Model counts: handler rows 1,086, static rows 187, line rows 81, effect types 807, param keys 782.
"1216": PAR-342 milestone 12: the shared shapes left at v1215. (1) Deck-building exceptions: "a deck with this commander can have <any [basic] land cards | <kind> cards of any color identity>[ and ...]" is claimed inertly like `deck_any_number_line` (RULE 100.2a / 903.5; `cost_patterns._COMMANDER_DECK_EXCEPTION_RE`; Grizzlegom, Seluma, Valko Indorian). (2) "if a player has / controls more <X> than each other player, the player who has / controls the most <X> gains control of ~": new static condition kind `any_player_has_most` (selector read per player; `count_phrase.parse_count_condition`, RULE 107.1), new row `gain_control_by_most` (3 cards) emitting `gain_control_by_source` with `recipient: player_with_most` and the existing key `count_selector`; the engine reads both through `static_conditions.player_with_most` (a tie changes nothing). Sokenzan Renegade, Wild Mammoth, Thoughtbound Primoc. (3) Protection from quantified colours: new param `protection_from_colors_among` on `grant_protection_static` (closed values `your_permanents` = "each color among permanents you control", `its_own` = "each of its colors"; read live per layer-6 pass, `continuous._protection_qualities` / `_apply_layer_6_ability`), and the group protection row accepts the singular "has". Pledge of Loyalty, Empty-Shrine Kannushi, Earnest Fellowship. (4) `grant_player_hexproof_until_eot` gains `keywords` (hexproof | shroud, `type_key_words`) and the existing key `duration: your_next_turn` (RULE 611.2b; the marker is kept until the controller's next turn begins); the existing "you and <group> gain hexproof" row now also reads "you gain <hexproof|shroud> until end of turn / your next turn" (Gilded Light, Blossoming Calm). (5) `skip_step` gains `active_if` and the upkeep step ("skip your upkeep step if you have no cards in hand", RULE 604.1; `continuous.skipped_steps_for` honours the gate; Gibbering Descent). (6) `gain_control_until_eot` gains `total_mana_value_max` (the existing `TargetSpec` budget, RULE 601.2c) and the source-bound steal row reads the plural "up to N target creatures with total mana value M or less for as long as this Saga remains on the battlefield" (The Super Hero Civil War). Gained (parser): Grizzlegom, Seluma, Valko Indorian, Sokenzan Renegade, Wild Mammoth, Thoughtbound Primoc, Pledge of Loyalty, Empty-Shrine Kannushi, Earnest Fellowship, Gilded Light, Blossoming Calm, Gibbering Descent, The Super Hero Civil War. Side gain: The Needs of the Many (already hand-authored). Full-pool diff vs 1215: 14 newly modeled, 0 lost, 0 modeled specs changed. Growth: handler rows +1 for 3 cards (`gain_control_by_most` names the "player with the most X gains control of ~" shape of Sokenzan Renegade, Wild Mammoth and Thoughtbound Primoc; no existing row reads a recipient chosen by a count). Growth: param keys +1 for 3 cards (`protection_from_colors_among` names whose colours a standing protection grant reads, for Pledge of Loyalty, Empty-Shrine Kannushi and Earnest Fellowship; classified `rider` in `scripts/param_key_roles.py`, on the existing type `grant_protection_static`). One condition kind (`any_player_has_most`), no new effect type or target kind. Model counts: handler rows 1,087, static rows 187, line rows 81, effect types 807, param keys 783.
"1217": PAR-342 closing batch: the `choose_effect_on_resolution` frame also admits the existing key `optional` ("up to one other target", RULE 115.1a; Ballroom Brawlers, hand-authored). No parser output changes; the bump keeps the verdict caches keyed to the frame table. Model counts: handler rows 1,087, static rows 187, line rows 81, effect types 807, param keys 783.
"1218": BUG-111 / BUG-112. (1) "creatures target player|opponent controls get +N/+N and gain|lose all creature types until end of turn" (`pump_keywords._pump_then_grant`): the layer-4 `type_change` grant was subject `self_subject` (the spell), now it reaches that player's creatures, the shape the "lose all abilities" group row uses (`target_kind` player|opponent, existing keys `group_controller: target_player` and `lock_group`, `affects` the creature selector; RULE 205.3m, 611.2c); an event player's group ("defending player") stays unclaimed. Ego Erasure, whose type loss was declined for the same reason, is now modeled. (2) `singularize` ("caves" read as "caf", so a land group bound a creature group; RULE 205.3i) moved to the shared `subtype_forms.singularize_plural`: "-ves" becomes "-f" only when that is a vocabulary subtype (Elf, Wolf, Dwarf, Werewolf), otherwise the plain "s" strip (Cave). Gained (parser): Ego Erasure. Changed: Shields of Velis Vel. Full-pool diff vs 1217: 1 newly modeled, 0 lost, 1 modeled spec changed. No new effect type, param key or target kind. Growth: effect types +5 for 25 cards (engine-only types from MEC-196 turn_face_down, 7 cards; MEC-194 extra_vote, 4 cards, and extra_villainous_choice, 1 card, a distinct keyword action under RULE 701.55c; MEC-193 grant_player_protection_from_everything, 1 card, the player sibling of grant_player_hexproof_until_eot; MEC-189 text_change_chosen, 12 cards; no parser row emits them). Model counts: handler rows 1,087, static rows 187, line rows 81, effect types 812, param keys 783.
"1219": PAR-354 spike milestone 1: the compositional slot-frame fallback. New `catalogue/slot_frames.py`, tried last by `segmenter/effect_body._parse_effect_body_unstamped` and only for a body that the plain grammar and the pump rewrites left unclaimed, so it cannot shadow a claim. A frame reads one verb's sentence as role slots filled from closed sub-grammars (`inspection.parse_criteria` for the card filter, closed destination tables for zones) and returns `None` when a slot, the chooser or the timing is unclear. Frame 1 (verb family "put", the top candidate family: 196 of the 1,807 PAR-354 cards open with a put frame): the top card of the library sorted by a conditional put (RULE 701.20, 401.5) -- lead "look at | reveal the top card of your library", branch "if it's a <kind> card, [you may] [reveal it and] put it onto the battlefield [tapped] | into your hand", rest "if you don't put it <dest>, put it into your hand | graveyard" (also "otherwise" after a forced put). Emits only `inspect_top_choose` with existing params (`reveal_library_to_hand`, `rest_destination: hand`). Fail closed: an optional rest ("you may put it into your graveyard", "on the bottom"), "otherwise" after an optional put (a declined hit would stay on top while a miss moves), a negation naming a different move, an unreadable kind. Gained (parser): Parcelbeast, Wickerfolk Thresher, N'Yami-Class Mother Ship, Dryad Greenseeker, Domri Rade, Frost Augur, Momir Vig, Simic Visionary. Full-pool diff vs 1218: 7 newly modeled, 0 lost, 0 modeled specs changed. No new effect type, param key or target kind. Model counts: handler rows 1,087, static rows 187, line rows 81, effect types 812, param keys 783.
"1220": PAR-354 spike milestone 2: the multi-card reveal-and-sort chain within the "put" family. No new frame file: the pieces are widenings of the existing `inspect_cards` step grammar and of the milled-pool pick, found by scanning every open PAR-354 body that starts with a look/reveal/mill lead and bisecting its first failing sentence. (A) `catalogue/inspection.py` (RULE 701.20, 401.4): "any number of them / of those cards" reads as "any number of cards from among them"; "<pick> and put the other <dest>" splits into the pick and the rest step; the pile spellings "on the bottom of that library in any order", "on top of the library in any order", "back in any order" and "back on top of that player's / that library in any order" map to the existing `top` / `bottom` destinations; "put a random <kind> card from among them" is the existing `random` pick (the engine draws, the player does not choose). (B) `segmenter/cost_line_patterns.FROM_AMONG_THEM_RE` and the PAR-254 mill pick (`MILL_CHOOSE_FROM_MILLED_RE`) accept "from among those cards" and bare "from among them" for the milled pool (RULE 701.17), so "mill N cards. you may put a <kind> card from among them into your hand. if you don't, <effect>" and the "those cards" spelling are claimed. (C) `effect_rows/draw_discard_cast._RECOVER_MILLED_RE` accepts "onto the battlefield tapped" (the existing `tapped` param of `return_from_graveyard`, RULE 110.5b). Fail closed (unchanged): a face-down exile, a kind the characteristic vocabulary cannot read ("playtest", "snow permanent", "double-faced"), "mana value 2 or 3", an optional second choice for the rest. Gained (parser): Dimir Machinations, Ransack, Getaway Barrel, Ainok Wayfarer, Ostrich-Horse, Rick Jones, Destined Sidekick (and Ripples of Undeath, hand-authored already). Full-pool diff vs 1219: 7 newly modeled (6 not already hand-authored), 0 lost, 1 unclaimed card changed (Ashiok, Wicked Manipulator: its first sentence now parses, the card stays unmodeled). No new effect type, param key or target kind. Model counts: handler rows 1,087, static rows 187, line rows 81, effect types 812, param keys 783.
"1221": MEC-204 (RULE 702.148): cleave is an alternative cost, no longer recognition-only. `catalogue/cleave.py`: `base_view` (cast normally, the square brackets are dropped and their words stay; a bracketed "X is ..." sentence reads as ", where X is ...") and `variant` (cast for the cleave cost: bracketed words and the cleave line removed, `cleave_payment` set), the shape of `catalogue/overload.py`. `gate.parse_oracle` parses the base view and goes UNMODELED unless the cleaved variant is MODELED too; `cleave` leaves `KEYWORDS_WITHOUT_BEHAVIOUR`; `keyword_lines` accepts only a well-formed cleave line. Engine: face "cleave" in the casting path and `legal_actions` (both casts offered, own costs, own targets, `{X}` in the cleave cost), `GameObject.cleaved`. Gained (parser): Dig Up, Dread Fugue, Fierce Retribution, Lantern Flare, Lunar Rejection, Parasitic Grasp, Path of Peril, Winged Portent (Alchemist's Retrieval stays hand-authored for the normal cast). Still unmodeled for other clauses: Alchemist's Gambit, Inspired Idea, Wash Away. Full-pool diff vs 1220: 8 newly modeled, 0 lost. No new effect type, param key or target kind. Model counts: handler rows 1,087, static rows 187, line rows 81, effect types 812, param keys 783.
"1222": MEC-201: an optional rest for an inspected top card (RULE 608.2d). `slot_frames.top_card_sort` reads "if you don't put it into your hand / onto the battlefield, you may put it into your graveyard / on the bottom of your library" and "otherwise, you may put it ..." as the new `inspect_top_choose` param `rest_optional` (a rider on the existing type; the engine asks the controller a yes/no `rest_optional` choice for whatever the pick left, and declining leaves the card on top); a forced "put it on the bottom of your library" rest maps to `library_bottom_random` (one card has no order to choose). "Otherwise, you may ..." after an optional put is read only with an optional rest, because the official Aid from the Cowl ruling lets a declined hit be moved too. "... onto the battlefield tapped" followed by "if you don't put the card onto the battlefield" is the same put. Fail closed (unchanged): a three-way branch (Bison Whistle), the "exactly 0 or 7 cards in hand" activation restriction (The Biblioplex). Gained: Territory Culler, Sarinth Steelseeker, Traveling Botanist, Vivien's Grizzly, Lurking Predators, Nylea Keen-Eyed, Lantern of Revealing, Aid from the Cowl, Archghoul of Thraben, Bucolic Ranch, Cabaretti Ascendancy. Full-pool diff vs 1220: 11 newly modeled, 0 lost. Growth: param keys +1 for 11 cards (`rest_optional` makes the rest step of an inspected top card its own may-choice, RULE 608.2d; classified `rider` in `scripts/param_key_roles.py`, on the existing type `inspect_top_choose`, so no new effect type or target kind). Model counts: handler rows 1,087, static rows 187, line rows 81, effect types 812, param keys 784.
