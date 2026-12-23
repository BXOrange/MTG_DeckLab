"""Replacement-effect factories and their secure registry."""
from __future__ import annotations

from .core import GameEffect, ReplacementEffect
from ._runtime import install, register

install(globals())


#: The retired spelling of a recipient filter's "another" word (ENG-75): `excludes_source` is the one word for it
#: everywhere now, so a stale spec fails closed instead of matching a wider group than it names.
RETIRED_FILTER_SOURCE_EXCLUSION = "exclude_self"


def _resolve_source_exclusion(filt: Optional[dict], src: Any) -> Optional[dict]:
    """A copy of the object filter ``filt`` with ``excludes_source`` (RULE 109.5: "another"/"other" leaves the shield's own
    source out) resolved to a ``without_instance_id`` against ``src`` -- that id isn't known until bind time. ``None`` when
    the filter still spells the retired word, which matches nothing."""
    resolved = dict(filt or {})
    if RETIRED_FILTER_SOURCE_EXCLUSION in resolved:
        return None
    if resolved.pop("excludes_source", False) and src is not None:
        resolved["without_instance_id"] = src.instance_id
    return resolved


#: PAR-216: the source-side vocabulary of a standing damage shield that is relative to the shield's own permanent or
#: to an arbitrary object class, kept out of `_prevent_damage_replacement` so the redirect sibling reuses it.
def _source_relation_matches(source_filter: dict, event: GameEvent, context: GameContext, shield_source: Any) -> bool:
    """Whether the DAMAGE event's source satisfies ``source_filter``'s relational keys.

    ``attached`` -- the damage source is the permanent ``shield_source`` is attached to ("damage that would be dealt
    by enchanted creature", RULE 303.4); ``self_source`` -- it is the shield's own permanent ("damage that ~ would
    deal"); ``blocked_by_self`` / ``blocking_self`` -- a creature ``shield_source`` is blocking / that is blocking it
    (RULE 509.1); ``unblocked`` -- an attacking creature no creature blocks (RULE 509.1h); ``object_filter`` -- any
    `combat.matches_object_filter` class; ``source_instance_id`` -- exactly one announced object ("damage that would be
    dealt to you this turn by target unblocked creature", Mirror Strike); ``max_amount`` -- only a hit of at most that much ("if a source would deal
    3 or less damage to ~", the amount the event carries).
    """
    object_keys = ("attached", "self_source", "blocked_by_self", "blocking_self", "unblocked", "object_filter")
    if source_filter.get("max_amount") is not None and int(event.get("amount", 0) or 0) > int(source_filter["max_amount"]):
        return False
    # Compared on the event's own id: a resolving spell is no longer on the stack or battlefield (RULE 608.2).
    if source_filter.get("source_instance_id") is not None and event.get("source_id") != source_filter["source_instance_id"]:
        return False
    if not any(source_filter.get(k) for k in object_keys):
        return True
    source_id = event.get("source_id")
    src_obj = context.state.find_object(source_id) if source_id is not None else None
    if src_obj is None or shield_source is None:
        return False
    if source_filter.get("attached") and src_obj.instance_id != getattr(shield_source, "attached_to", None):
        return False
    if source_filter.get("self_source") and src_obj.instance_id != shield_source.instance_id:
        return False
    if source_filter.get("blocked_by_self") and src_obj.instance_id not in (
        [shield_source.blocking, *shield_source.additional_blocking]
    ):
        return False
    if source_filter.get("blocking_self") and shield_source.instance_id not in (
        [src_obj.blocking, *src_obj.additional_blocking]
    ):
        return False
    if source_filter.get("unblocked") and not (src_obj.attacking and not src_obj.blocked_by):
        return False
    if source_filter.get("object_filter"):
        from .. import combat  # local: avoid the combat<->effects import cycle

        if not combat.matches_object_filter(
            src_obj, source_filter["object_filter"], reference=shield_source, state=context.state,
        ):  # reference: "of the chosen color" reads the shield permanent
            return False
    return True


def _prevent_damage_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """A standing damage-prevention shield (RULE 615/616.1) — the *permanent*
    sibling of `PreventDamageEffect`'s one-shot spell grant (registered
    separately as ``"prevent_damage_shield"``, Riot Control/Thought Lash;
    unrelated despite the shared name prefix).

    ``to`` selects the recipient, read off the effect's own source: ``"self"``
    (the source permanent itself), ``"controller"`` (its controller — a
    player), ``"any_player"`` (any player at all — Battletide Alchemist),
    ``"opponent_player"`` (any player who isn't the controller — Hostility's
    "an opponent"), ``"attached_permanent"`` (an Aura/Equipment's own host —
    Shield of the Realm/Avatar), or ``"controlled_permanent"`` (any permanent this
    effect's controller controls, optionally narrowed by ``recipient_filter``
    — a `combat.matches_object_filter`-shaped dict, e.g. Daunting Defender's
    ``{"subtype": "cleric"}``, Djeru's ``{"card_type": "planeswalker"}``,
    Temple Altisaur's ``{"subtype": "dinosaur", "excludes_source": True}`` for
    "**another** Dinosaur" — ``excludes_source`` (RULE 109.5) resolves to a
    ``without_instance_id`` filter against the shield's own source at match
    time, since that id isn't known until bind time). ``recipient_union`` (a
    list of ``"controller"``/``"any_player"``/filter-dict entries) is the
    "you or a `<X>` you control" shape (Hyperion/Ajani Steadfast's emblem) —
    matches if *any* entry matches; a filter-dict entry always means "a
    controlled permanent matching this filter", the same as
    ``"controlled_permanent"`` above.

    ``source_filter`` narrows *who's dealing* the damage — ``color`` (a
    single WUBRG letter, checked against the event's own precomputed
    ``source_colors``), ``card_type`` (looked up fresh off the source object
    via `GameState.find_object`, mirroring `_additional_damage_replacement`'s
    own "artifact" check — the event carries no type flag of its own),
    ``is_creature``/``is_spell`` (the event's own ``source_is_creature``/
    ``source_is_instant_or_sorcery`` — RULE 609.7a: a resolving instant/
    sorcery *is* "a spell" for this purpose), and ``controller`` (``"you"``/
    ``"opponent"``, against the event's own ``source_controller_id``).

    ``amount`` is an ``int`` (prevent up to that much — ``dealt - amount``
    survives), the string ``"all"`` (fully prevented), ``{"all_but": N}``
    (Temple Altisaur/Hyperion/Ajani's emblem — only ``N`` survives), or
    ``{"half": "up"|"down"}`` (Gisela's "prevent half, rounded up"; Dark
    Sphere's "rounded down"). ``amount_count_selector`` resolves the ``int``
    amount live via `continuous.count_selector` instead (Shield of the
    Avatar/Battletide Alchemist's "X is the number of creatures/Clerics you
    control").

    ``rider`` (``{"kind": ..., "recipient": ...}``) fires a follow-up off the
    *actual* prevented amount once it's known — see
    `RulesEngine.apply_prevent_rider` (Swans of Bryn Argoll/Hostility-shaped
    "…and `<X>` this way").

    Consulted through the same `RulesEngine.apply_replacements` path
    `deal_damage` already runs, so it needs no new plumbing.
    """
    amount = params.get("amount", "all")
    amount_count_selector = params.get("amount_count_selector")
    to = params.get("to", "self")
    recipient_filter = params.get("recipient_filter")
    recipient_union = params.get("recipient_union")
    source_filter = params.get("source_filter")
    rider = params.get("rider")
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,  # replaced below once `effect` exists
        description=str(params.get("description", "prevent damage")),
    )
    #: MEC-30: marks this as a prevention-shaped effect for "damage can't be
    #: prevented this turn" (Insult // Injury/Isengard Unleashed) to filter
    #: out generically — distinct from `damage_prevention_shield` (which
    #: means "sweep me at cleanup, I'm one-turn-only" and would be *wrong*
    #: to set here: this factory also builds Family A's standing, permanent
    #: shields and Absorb's structural one, none of which expire after one
    #: turn). Covers Absorb for free — `effect_binder.attach_to_object`'s
    #: Absorb branch reuses this exact factory.
    effect.prevents_damage = True
    # A rider may be a list of independent follow-ups (New Way Forward); any counter-removal entry is unpreventable.
    effect.unpreventable_rider = any(
        one.get("kind") == "remove_self_counter" for one in (rider if isinstance(rider, list) else [rider]) if one
    )

    def _source(context):
        # The closures survive deepcopy; resolve their source in this state.
        source = effect.source
        return (context.state.find_object(source.instance_id) or source) if source is not None else None

    def _controlled_permanent_matches(
        filt: Optional[dict], event: GameEvent, context: GameContext, src: Any,
    ) -> bool:
        if event.get("is_player") or src is None:
            return False
        target_obj = context.state.find_object(event.get("target_id"))
        if target_obj is None or target_obj.controller_id != src.controller_id:
            return False
        from .. import combat  # local: avoid the combat<->effects import cycle

        resolved_filt = _resolve_source_exclusion(filt, src)
        return resolved_filt is not None and combat.matches_object_filter(target_obj, resolved_filt)

    def _recipient_entry_matches(entry: Any, event: GameEvent, context: GameContext, src: Any) -> bool:
        if entry == "controller":
            return bool(event.get("is_player")) and src is not None and event.get("target_id") == src.controller_id
        if entry == "any_player":
            return bool(event.get("is_player"))
        if entry == "opponent_player":
            return (
                bool(event.get("is_player")) and src is not None
                and event.get("target_id") != src.controller_id
            )
        return _controlled_permanent_matches(entry, event, context, src)

    def _recipient_matches(event: GameEvent, context: GameContext) -> bool:
        src = _source(context)
        if recipient_union is not None:
            return any(_recipient_entry_matches(e, event, context, src) for e in recipient_union)
        if to == "self":
            return (
                not event.get("is_player") and src is not None
                and event.get("target_id") == src.instance_id
            )
        if to == "attached_permanent":
            host_id = getattr(src, "attached_to", None)
            return (
                not event.get("is_player") and host_id is not None
                and event.get("target_id") == host_id
            )
        if to == "controlled_permanent":
            return _controlled_permanent_matches(recipient_filter, event, context, src)
        # PAR-78: "Prevent all damage that would be dealt to creatures[ you
        # control]." (Bubble Matrix/Inner Sanctum/Iroas/Emmara Tandris) —
        # every creature (``"all_creatures"``) or only this shield's
        # controller's own (``"creatures_you_control"``), optionally
        # narrowed further by ``recipient_filter`` (a `combat.
        # matches_object_filter`-shaped dict, e.g. Iroas' ``{"attacking":
        # True}``, Emmara's ``{"token": True}``). Distinct from
        # ``"controlled_permanent"`` above, which has no creature-only
        # reading in `matches_object_filter`'s own vocabulary.
        if to in ("all_creatures", "creatures_you_control"):
            if event.get("is_player"):
                return False
            target_obj = context.state.find_object(event.get("target_id"))
            if target_obj is None or not target_obj.is_creature:
                return False
            if to == "creatures_you_control" and (
                src is None or target_obj.controller_id != src.controller_id
            ):
                return False
            if not recipient_filter:
                return True
            from .. import combat  # local: avoid the combat<->effects import cycle

            resolved_filter = _resolve_source_exclusion(recipient_filter, src)  # "other creatures you control"
            return resolved_filter is not None and combat.matches_object_filter(target_obj, resolved_filter)
        if to in ("any_player", "opponent_player"):
            return _recipient_entry_matches(to, event, context, src)
        if to == "any":
            return True
        return _recipient_entry_matches("controller", event, context, src)  # "controller", the default

    def _source_matches(event: GameEvent, context: GameContext) -> bool:
        if not source_filter:
            return True
        src = _source(context)
        color = source_filter.get("color")
        if color is not None and color not in (event.get("source_colors") or ()):
            return False
        # "…by sources of the chosen color." (Prismatic Ward, PAR-78) — the
        # standing sibling of `combat.matches_object_filter`'s own
        # ``color_from_source`` (Story Circle/Prismatic Circle's identical
        # RULE 601.2b ETB colour pick, read live off this shield's own
        # source rather than a literal colour baked in at parse time).
        if source_filter.get("color_from_source"):
            chosen = getattr(src, "chosen_color", None)
            if not chosen or chosen not in (event.get("source_colors") or ()):
                return False
        card_type = source_filter.get("card_type")
        if card_type is not None:
            source_id = event.get("source_id")
            src_obj = context.state.find_object(source_id) if source_id is not None else None
            if src_obj is None or not bool(getattr(src_obj.card, f"is_{card_type}", False)):
                return False
        if source_filter.get("is_creature") and not event.get("source_is_creature"):
            return False
        # PAR-139: "if noncombat damage would be dealt to …" (Purity, Stormwild Capridor) — the event's
        # own ``combat`` flag, which `RulesEngine.deal_damage` stamps on every DAMAGE event.
        if "combat" in source_filter and bool(event.get("combat")) != bool(source_filter["combat"]):
            return False
        if source_filter.get("is_spell") and not event.get("source_is_instant_or_sorcery"):
            return False
        # PAR-78: "…by deserts."/"…by creatures with first strike."/"…by
        # enchanted creatures." — a subtype/keyword/enchanted source filter,
        # alongside the pre-existing ``card_type``/``is_creature`` checks
        # above.
        subtype = source_filter.get("subtype")
        keyword = source_filter.get("keyword")
        enchanted = source_filter.get("enchanted")
        if subtype is not None or keyword is not None or enchanted:
            source_id = event.get("source_id")
            src_obj = context.state.find_object(source_id) if source_id is not None else None
            if src_obj is None:
                return False
            if subtype is not None and not src_obj.has_subtype(subtype):
                return False
            if keyword is not None:
                from .. import combat  # local: avoid the combat<->effects import cycle

                if not combat.has(src_obj, keyword):
                    return False
            if enchanted and not any(
                o.attached_to == src_obj.instance_id and o.has_subtype("aura")
                for o in context.state.permanents()
            ):
                return False
        if not _source_relation_matches(source_filter, event, context, src):
            return False
        controller = source_filter.get("controller")
        if controller is not None:
            shield_controller_id = getattr(src, "controller_id", None)
            if shield_controller_id is None:
                return False
            if controller == "opponent" and event.get("source_controller_id") == shield_controller_id:
                return False
            if controller == "you" and event.get("source_controller_id") != shield_controller_id:
                return False
        return True

    def _survives(dealt: int, src: Any, context: GameContext) -> int:
        if amount_count_selector:
            from .. import continuous  # local: avoid the continuous<->effects import cycle

            n = continuous.count_selector(
                context.state, getattr(src, "controller_id", None), amount_count_selector, source=src
            )
            return max(0, dealt - n)
        if isinstance(amount, dict):
            if "all_but" in amount:
                return min(dealt, int(amount["all_but"]))
            if "half" in amount:
                # "rounded up" prevents the larger half, so survives is the
                # floor; "rounded down" prevents the smaller half, so
                # survives is the ceiling.
                return dealt // 2 if amount["half"] == "up" else (dealt + 1) // 2
            return dealt
        if amount == "all":
            return 0
        return max(0, dealt - int(amount))

    #: PAR-139: "if damage would be dealt to ~ **while it has a +1/+1 counter on it**, prevent that damage and
    #: remove …" (Oathsworn Knight, Undergrowth Champion, Ugin's Conjurant) — the shield only exists while its
    #: own permanent holds a counter of this kind.
    requires_counter = params.get("requires_counter")

    def _applies(event: GameEvent, context: GameContext) -> bool:
        if requires_counter and not (getattr(_source(context), "counters", None) or {}).get(str(requires_counter)) and not (
            str(requires_counter) == "+1/+1" and getattr(_source(context), "plus_one_counters", 0)
        ):
            return False
        return _recipient_matches(event, context) and _source_matches(event, context)

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        dealt = int(event.get("amount", 0) or 0)
        damage_source = context.state.find_object(event.get("source_id")) if event.get("source_id") is not None else None
        disabled = context.engine.damage_prevention_is_disabled(damage_source, bool(event.get("combat")))
        survives = dealt if disabled else _survives(dealt, _source(context), context)
        prevented = dealt - survives
        # RULE 615.12: counter removal still happens when prevention fails.
        rider_amount = dealt if disabled and effect.unpreventable_rider else prevented
        if rider is not None and rider_amount > 0:
            context.engine.apply_prevent_rider(
                rider, rider_amount, event, getattr(_source(context), "controller_id", None),
                shield_source=_source(context),
            )
        if survives <= 0:
            return None  # fully prevented — the event doesn't happen
        return event.copy_with(amount=survives)

    effect.replacement_fn = replace
    #: RULE 616.1e (MEC-30 fourth pass): `can_replace` must reflect the
    #: card's real printed condition, not just "same event type" — without
    #: this, Gisela's two unrelated replacements (one scoped to opponents,
    #: one to her own side) both reported "applicable" for *every* damage
    #: event, opening a pointless ordering choice each time only one of them
    #: could ever actually do anything.
    effect.condition = _applies
    return effect


def _prevent_damage_convert_counters_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """Prevent damage to the source while it has >=1 ``remove_kind`` counter,
    remove up to that many (capped by how many it actually has), then grant
    ``grant_kind`` counters equal to however many were actually removed
    (RULE 615/616 compound shield — Bloatfly Swarm: "If damage would be dealt
    to this creature while it has a +1/+1 counter on it, prevent that
    damage, remove that many +1/+1 counters from it, then give each player a
    rad counter for each +1/+1 counter removed this way").

    "That many" ties the removed-counter count to the damage amount that
    would have been dealt (not a flat number), so this can't be expressed as
    a plain `_prevent_damage_replacement` + a separate one-shot — the removal
    and the grant both need the *actual* damage amount, known only inside
    the replacement itself. ``to`` is always ``"self"`` in practice (the
    only real card needing this protects only its own source); ``grant_
    selector`` reuses `AddPlayerCountersEffect`'s vocabulary (``"each_
    player"``/``"each_opponent"``), read live off `context.state.players`
    rather than through that effect class, since this fires mid-replacement
    (before any stack item exists to carry an `EffectSpec`).
    """
    remove_kind = str(params.get("remove_kind", "+1/+1"))
    grant_kind = str(params.get("grant_kind", "rad"))
    grant_selector = str(params.get("grant_selector", "each_player"))
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,  # replaced below once `effect` exists
        description=str(params.get("description", "")),
    )
    effect.prevents_damage = True  # MEC-30: "damage can't be prevented" filter

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None or event.get("is_player") or event.get("target_id") != src.instance_id:
            return False
        # "…while it has a +1/+1 counter on it" — literally part of the
        # printed condition, not just a value-based no-op.
        return src.counters.get(remove_kind, 0) > 0

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        src = effect.source
        current = src.counters.get(remove_kind, 0)
        dealt = int(event.get("amount", 0) or 0)
        if dealt <= 0:
            return event
        removed = min(current, dealt)
        context.engine.add_counters(src, -removed, remove_kind)
        for player in context.state.players:
            if grant_selector == "each_opponent" and player.id == src.controller_id:
                continue
            context.engine.add_player_counters(player, removed, grant_kind, source=src)
        return None  # fully prevented (RULE 614.5 — the damage never happens)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _damage_to_counters_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """Damage that would be dealt becomes that many counters instead (RULE 614.1a, 616.1, 122.1).

    Force Bubble / Delaying Shield ("if damage would be dealt to you, put that many depletion counters on ~
    instead"), Lichenthrope / Phytohydra ("if damage would be dealt to ~, put that many -1/-1 / +1/+1 counters on it
    instead"), Soul-Scar Mage ("if a source you control would deal noncombat damage to a creature an opponent
    controls, put that many -1/-1 counters on that creature instead"). ``to`` names the recipient the replacement
    watches (``"you"``: the source's controller as a player, ``"self"``: the host permanent, ``"opponent_creature"``);
    ``counters_on`` is where the counters go (``"host"`` or ``"recipient"``); the source-side scope params are the
    shared `_damage_source_scope_ok` vocabulary plus ``your_sources_only``. The damage event never happens
    (RULE 614.6), so nothing is dealt and no damage trigger fires.
    """
    to = str(params.get("to", "self"))
    kind = str(params.get("kind", "+1/+1"))
    counters_on = str(params.get("counters_on", "host"))
    your_sources_only = bool(params.get("your_sources_only", False))
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _recipient_ok(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None:
            return False
        if to == "you":
            return bool(event.get("is_player")) and event.get("target_id") == src.controller_id
        if event.get("is_player"):
            return False
        if to == "self":
            return event.get("target_id") == src.instance_id
        target = context.state.find_object(event.get("target_id"))
        return target is not None and target.is_creature and target.controller_id != src.controller_id

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if your_sources_only and (src is None or event.get("source_controller_id") != src.controller_id):
            return False
        return _damage_source_scope_ok(params, effect, event, context) and _recipient_ok(event, context)

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        dealt = int(event.get("amount", 0) or 0)
        if dealt <= 0:
            return event
        recipient = effect.source if counters_on == "host" else context.state.find_object(event.get("target_id"))
        if recipient is not None:
            context.engine.add_counters(recipient, dealt, kind, source=effect.source)
        return None  # RULE 614.6: the replaced damage is never dealt

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e -- see _prevent_damage_replacement
    return effect


def _damage_source_scope_ok(
    params: dict[str, Any], effect: ReplacementEffect, event: GameEvent, context: GameContext,
) -> bool:
    """The open source/recipient scope params both damage-modifier replacements share (PAR-294).

    RULE 614.1/616.1: the replacement applies only to a damage event whose dealer and recipient fit the printed
    phrase. ``self_only`` ("if ~ would deal damage"), ``attached_only`` ("if enchanted creature would deal ..."),
    ``excludes_source`` ("another source you control"), ``source_filter`` (an object filter over the dealer),
    ``combat_only``/``noncombat_only`` (a property of the event, RULE 510.2) and ``players_only`` ("to an
    opponent": the recipient is a player, not one of their permanents).
    """
    if params.get("combat_only") and not event.get("combat"):
        return False
    if params.get("noncombat_only") and event.get("combat"):
        return False
    if params.get("players_only") and not event.get("is_player"):
        return False
    source = effect.source
    dealer_id = event.get("source_id")
    if params.get("self_only") and (source is None or dealer_id != source.instance_id):
        return False
    if params.get("excludes_source") and source is not None and dealer_id == source.instance_id:
        return False
    if params.get("attached_only") and (source is None or dealer_id != getattr(source, "attached_to", None)):
        return False
    source_filter = params.get("source_filter")
    if source_filter:
        from ..combat import matches_object_filter
        dealer = context.state.find_object(dealer_id)
        # ``reference`` is the replacement's own host, so a dealer filter may read the host's ETB choice
        # (``subtype_from_source``: "sources you control of the chosen type", RULE 601.2b / 614.1).
        if dealer is None or not matches_object_filter(dealer, source_filter, reference=source, state=context.state):
            return False
    # RULE 609.7a: "a spell" / "an instant or sorcery source" -- a resolving instant or sorcery is the dealer.
    if params.get("is_spell") and not event.get("source_is_instant_or_sorcery"):
        return False
    return _damage_recipient_scope_ok(params, effect, event, context)


def _damage_recipient_scope_ok(
    params: dict[str, Any], effect: ReplacementEffect, event: GameEvent, context: GameContext,
) -> bool:
    """``recipient_scope`` (PAR-294): which recipient the printed "would deal damage to <recipient>" names, read off the
    host (RULE 614.1, 615.1). ``you``: the host's controller; ``self``: the host permanent; ``enchanted_player``: the
    player the host Aura is attached to (RULE 303.4b); ``equipped``: the creature the host is attached to;
    ``your_creature``: a creature the host's controller controls. Unset means any recipient."""
    scope = params.get("recipient_scope")
    if scope is None:
        return True
    host = effect.source
    if host is None:
        return False
    target_id = event.get("target_id")
    if scope == "you":
        return bool(event.get("is_player")) and target_id == host.controller_id
    if scope == "enchanted_player":
        return bool(event.get("is_player")) and target_id == getattr(host, "attached_to", None)
    if event.get("is_player"):
        return False
    if scope == "self":
        return target_id == host.instance_id
    if scope == "equipped":
        return target_id == getattr(host, "attached_to", None)
    target = context.state.find_object(target_id)
    if scope == "any_creature":
        return target is not None and bool(target.is_creature)
    if scope == "your_creature":
        return target is not None and bool(target.is_creature) and target.controller_id == host.controller_id
    return False  # an unknown scope never matches (fail closed)


def _reduce_damage_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """Damage that would be dealt is made smaller instead (RULE 614.1, 616.1), the printed amount phrase being
    ``minus`` N (Lashknife Barrier, Benevolent Unicorn: "that much damage minus 1"), ``half`` (Ghosts of the
    Innocent: "half that damage, rounded down") or a cap -- ``at_least`` N becomes ``cap_to`` M (Divine Presence: "4 or
    more damage ... deals 3 damage instead"). A result of 0 means no damage is dealt (RULE 120.8). Source and
    recipient scope are the shared `_damage_source_scope_ok` vocabulary."""
    minus = int(params.get("minus", 0))
    half = bool(params.get("half", False))
    at_least = params.get("at_least")
    cap_to = params.get("cap_to")
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if params.get("your_sources_only") and (src is None or event.get("source_controller_id") != src.controller_id):
            return False
        if at_least is not None and int(event.get("amount", 0) or 0) < int(at_least):
            return False
        return _damage_source_scope_ok(params, effect, event, context)

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        dealt = int(event.get("amount", 0) or 0)
        if dealt <= 0:
            return event
        if cap_to is not None:
            return event.copy_with(amount=int(cap_to))
        if half:
            return event.copy_with(amount=dealt // 2)  # "rounded down" (the only printed rounding)
        return event.copy_with(amount=max(0, dealt - minus))

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e -- see _prevent_damage_replacement
    return effect


def _double_damage_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """Multiplies damage that would be dealt (RULE 614/616), e.g. Furnace of
    Rath/Dictate of the Twin Gods ("if a source would deal damage, it deals
    double that damage instead" — unscoped), Gratuitous Violence ("a
    *creature* you control", ``creature_only``+``your_sources_only``, no
    combat restriction despite the name), or Fiery Emancipation ("a source
    you control", ``multiplier=3``).

    ``combat_only``/``your_sources_only``/``creature_only`` scope the
    effect; ``your_sources_only`` reads the *replacement's own source's*
    controller (``effect.source``, set at bind time) against the damage
    event's ``source_controller_id`` — so it needs the object it's attached
    to on the battlefield to know whose damage counts as "yours".
    ``multiplier`` defaults to 2 (every real "double" card); Fiery
    Emancipation's "triple" is the only real 3.

    ``to_opponent_only`` (MEC-30, Gisela, Blade of Goldnight's own "…deals
    damage to an opponent or a permanent an opponent controls…", paired
    with a separate ``prevent_damage`` replacement for the "you or a
    permanent you control" mirror) scopes the *recipient* side instead —
    mirrors `_additional_damage_replacement`'s own identically-named/-shaped
    param exactly (the *source* qualifiers, on the other hand, stay
    separate concepts: `_additional_damage_replacement`'s ``colors``/
    ``types`` narrow which sources trigger the bonus, orthogonal to which
    recipients count).
    """
    combat_only = bool(params.get("combat_only", False))
    your_sources_only = bool(params.get("your_sources_only", False))
    creature_only = bool(params.get("creature_only", False))
    to_opponent_only = bool(params.get("to_opponent_only", False))
    multiplier = int(params.get("multiplier", 2))
    #: "…would deal damage to **that player** or a permanent that player controls" (Lightning, Army of One's Stagger): one
    #: named player (RULE 109.4), fixed as the effect that installs this replacement resolves (RULE 611.2c).
    recipient_player_id = params.get("recipient_player_id")
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,  # replaced below once `effect` exists
        # Left empty by default so `bind_ability` falls back to the card's
        # own (German) `raw_text` for the RULE 616.1 ordering-choice label —
        # only an explicit `description` param overrides that.
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        if combat_only and not event.get("combat"):
            return False
        if creature_only and not event.get("source_is_creature"):
            return False
        if your_sources_only:
            src = effect.source
            if src is None or event.get("source_controller_id") != src.controller_id:
                return False
        if not _damage_source_scope_ok(params, effect, event, context):
            return False
        if recipient_player_id is not None:
            if event.get("is_player"):
                if event.get("target_id") != recipient_player_id:
                    return False
            else:
                target_obj = context.state.find_object(event.get("target_id"))
                if target_obj is None or target_obj.controller_id != recipient_player_id:
                    return False
        if to_opponent_only:
            src = effect.source
            if src is None:
                return False
            if event.get("is_player"):
                if event.get("target_id") == src.controller_id:
                    return False
            else:
                target_obj = context.state.find_object(event.get("target_id"))
                if target_obj is not None and target_obj.controller_id == src.controller_id:
                    return False
        return True

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        dealt = int(event.get("amount", 0) or 0)
        if dealt <= 0:
            return event
        return event.copy_with(amount=dealt * multiplier)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _additional_damage_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """Damage that would be dealt is increased by a flat ``amount`` instead
    (RULE 614/616), e.g. Torbran, Thane of Red Fell ("if a red source you
    control would deal damage to an opponent or a permanent an opponent
    controls, it deals that much damage plus 2 instead").

    ``your_sources_only`` mirrors `_double_damage_replacement`; ``color``
    (a single RULE 105 letter, e.g. ``"R"``) further restricts to a damage
    source whose printed `Card.color_identity` includes it — a pragmatic
    stand-in for "is that color" (color identity, not true colour, per
    docs/Reference's existing simplifications elsewhere in this engine).
    ``to_opponent_only`` restricts the *target* side ("to an opponent or a
    permanent an opponent controls") to whoever isn't this effect's own
    source's controller — the only notion of "opponent" a 2-player
    goldfish/Replay board has.

    ``colors``/``types`` (Mechanized Warfare's "a red **or** artifact
    source") generalize ``color`` to an OR-combined compound source filter:
    a source qualifies if it matches *any* listed colour (``event``'s own
    ``source_colors``, same as plain ``color``) or *any* listed type word
    (currently only ``"artifact"`` — looked up fresh off the source object's
    printed card via ``event``'s ``source_id``, since `GameEvent.DAMAGE`
    carries no type flag of its own the way it carries ``source_colors``;
    extend the word list here as a real card needs one, mirroring
    `targeting`'s own "extend as needed" precedent). A single legacy
    ``color`` is still accepted standalone (kept for existing callers/tests);
    when either ``colors`` or ``types`` is given, ``color`` is ignored.
    """
    bonus = int(params.get("amount", 0))
    #: "...plus an amount of damage equal to the number of fire counters on ~" (Fated Firepower): the bonus is the
    #: replacement source's counters of this kind, counted when the damage is replaced (RULE 614.1a / 122.1).
    bonus_counter_kind = params.get("amount_from_source_counters")
    your_sources_only = bool(params.get("your_sources_only", False))
    to_opponent_only = bool(params.get("to_opponent_only", False))
    #: "…noncombat damage to an opponent" (Torture Pit): combat damage is untouched and the recipient must be
    #: the opponent *player* itself, not a permanent they control.
    noncombat_only = bool(params.get("noncombat_only", False))
    players_only = bool(params.get("players_only", False))
    colors = list(params.get("colors") or ([params["color"]] if params.get("color") else []))
    types = list(params.get("types") or [])
    is_spell = bool(params.get("is_spell", False))
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _source_matches(event: GameEvent, context: GameContext) -> bool:
        # "If a **spell** would deal damage…" (Rem Karolus, Stalwart
        # Slayer, MEC-30) — RULE 609.7a: a resolving instant/sorcery is
        # "a spell" for this purpose, the event's own precomputed flag
        # `_prevent_damage_replacement`'s own ``is_spell`` check already
        # reads for the exact same phrase on this card's paired prevention
        # clause.
        if is_spell and not event.get("source_is_instant_or_sorcery"):
            return False
        if not colors and not types:
            return True
        if colors and any(c in (event.get("source_colors") or ()) for c in colors):
            return True
        if types:
            source_id = event.get("source_id")
            src_obj = context.state.find_object(source_id) if source_id is not None else None
            if src_obj is not None:
                for type_word in types:
                    if type_word == "artifact" and bool(src_obj.is_artifact):
                        return True
        return False

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if your_sources_only:
            if src is None or event.get("source_controller_id") != src.controller_id:
                return False
        if noncombat_only and event.get("combat"):
            return False
        if players_only and not event.get("is_player"):
            return False
        if not _damage_source_scope_ok(params, effect, event, context):
            return False
        if to_opponent_only:
            if src is None:
                return False
            if event.get("is_player"):
                if event.get("target_id") == src.controller_id:
                    return False
            else:
                target_obj = context.state.find_object(event.get("target_id"))
                if target_obj is not None and target_obj.controller_id == src.controller_id:
                    return False
        return _source_matches(event, context)

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        dealt = int(event.get("amount", 0) or 0)
        if dealt <= 0:
            return event
        extra = bonus
        if bonus_counter_kind and effect.source is not None:
            extra += int(effect.source.counters.get(str(bonus_counter_kind), 0) or 0)
        return event.copy_with(amount=dealt + extra)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _damage_floor_from_source_power_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If a red source you control would deal an amount of noncombat
    damage less than ~'s power to an opponent, that source deals damage
    equal to ~'s power instead." (Ojer Axonil, Deepest Might) —
    `_additional_damage_replacement`'s floor-shaped sibling: unlike a flat
    bonus, the *threshold and the replacement amount are the same live
    value* (this ability's own source's current power, RULE 613.1), read
    fresh every firing rather than baked in at bind time.
    """
    colors = list(params.get("colors") or ([params["color"]] if params.get("color") else []))
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None or event.get("source_controller_id") != src.controller_id:
            return False
        if event.get("combat"):
            return False
        if colors and not any(c in (event.get("source_colors") or ()) for c in colors):
            return False
        if event.get("is_player"):
            if event.get("target_id") == src.controller_id:
                return False
        else:
            target_obj = context.state.find_object(event.get("target_id"))
            if target_obj is None or target_obj.controller_id == src.controller_id:
                return False
        # "…damage less than ~'s power" — the threshold comparison is the
        # printed condition itself, not an incidental no-op.
        threshold = int(getattr(src, "power", 0) or 0)
        dealt = int(event.get("amount", 0) or 0)
        return 0 < dealt < threshold

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        threshold = int(getattr(effect.source, "power", 0) or 0)
        return event.copy_with(amount=threshold)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _double_counters_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """Counters that would be placed are doubled instead (RULE 122/614/616),
    e.g. Doubling Season's counter clause: "if an effect would put one or
    more counters on a permanent you control, it puts twice that many
    instead" — deliberately *not* scoped by ``kind`` (omitted, every kind is
    doubled) unless ``kind`` narrows it to one (``"+1/+1"``, ``"loyalty"``, …).

    ``your_effects_only`` (Innkeeper's Talent's "if **you** would put one or
    more counters on a permanent or player, put twice that many… instead")
    is a *different* scoping axis from Doubling Season's own real wording —
    Doubling Season reads the counters' **recipient**'s controller (handled
    by whatever `condition`/binder scoping wraps this replacement, not this
    function), while this flag reads who's **causing** the placement: it
    only doubles a `RulesEngine.add_counters`/`add_player_counters` call
    that named this effect's own source as its ``source`` (via the event's
    ``source_controller_id``, mirroring `_additional_damage_replacement`'s
    ``your_sources_only``) — irrespective of whose permanent or player ends
    up with the counters, which is exactly why the same unscoped
    `EventType.COUNTER` handling below already covers "or player" for free
    once a caller (`RulesEngine.add_player_counters`) fires that event for a
    player recipient too.

    ``plus`` (default ``None``) switches from the multiplicative "twice that
    many" to the *additive* "that many plus N" shape (Hardened Scales/
    Conclave Mentor's "that many plus one +1/+1 counters", RULE 616.1);
    ``multiplier`` (default 2) is the "twice"/"triple" factor otherwise. PAR-294: ``minus`` (Vizier of Remedies'
    "that many -1/-1 counters minus 1") subtracts, ``half`` (``"down"``: Halving Season, Vorinclex) halves rounded
    down -- a result of 0 means no counters are put (RULE 614.6: the event does not happen); ``self_only`` (Mowu's
    "on ~") and ``recipient_filter`` (an object filter over a *permanent you control*: Mauhúr's "an army, goblin, or
    orc you control") scope the recipient; ``opponent_effects_only`` is the causer-scoped inverse of
    ``your_effects_only`` ("if an opponent would put counters").
    ``recipient`` scopes by the counters' recipient rather than the causer:
    ``"creature_you_control"`` (Branching Evolution/Corpsejack Menace/
    Hardened Scales — a creature this effect's source controls) or
    ``"permanent_you_control"`` (Kami of Whispered Hopes — any permanent) or
    ``"artifact_you_control"`` (PAR-264, Geordi La Forge/Optimization Annex);
    read off the event's ``recipient_controller_id``/``recipient_is_
    creature`` against ``effect.source``'s controller.
    """
    kind_filter = params.get("kind")
    your_effects_only = bool(params.get("your_effects_only", False))
    plus = params.get("plus")
    minus = params.get("minus")
    halve = params.get("half") == "down"
    self_only = bool(params.get("self_only", False))
    recipient_filter = params.get("recipient_filter")
    opponent_effects_only = bool(params.get("opponent_effects_only", False))
    multiplier = int(params.get("multiplier", 2))
    recipient = params.get("recipient")
    effect = ReplacementEffect(
        event_type=EventType.COUNTER,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        if kind_filter and event.get("kind") != kind_filter:
            return False
        if your_effects_only:
            src = effect.source
            if src is None or event.get("source_controller_id") != src.controller_id:
                return False
        if opponent_effects_only:
            # A counter placed with no causing player (a Saga's entry lore counter) is nobody's effect.
            src = effect.source
            cause = event.get("source_controller_id")
            if src is None or cause is None or cause == src.controller_id:
                return False
        if self_only:
            src = effect.source
            if src is None or event.get("is_player") or event.get("target_id") != src.instance_id:
                return False
        if recipient_filter:
            src = effect.source
            target = None if event.get("is_player") else context.state.find_object(event.get("target_id"))
            if src is None or target is None or target.controller_id != src.controller_id:
                return False
            from ..combat import matches_object_filter
            if not matches_object_filter(target, recipient_filter, state=context.state):
                return False
        if recipient == "creature":
            # "…put on **a creature**" (Primal Vigor) — any creature, whoever
            # controls it: the recipient-kind test alone, no controller scope.
            if event.get("is_player") or not event.get("recipient_is_creature"):
                return False
        elif recipient is not None:
            src = effect.source
            if src is None or event.get("recipient_controller_id") != src.controller_id:
                return False
            # PAR-109: "…a creature or planeswalker you control or on yourself" (Lae'zel): a permanent of
            # this controller's or the controller themself.
            if recipient == "creature_planeswalker_or_you":
                return bool(
                    event.get("is_player") or event.get("recipient_is_creature") or event.get("recipient_is_planeswalker")
                )
            # PAR-109: a permanent-scoped recipient is never a player ("a permanent you control" is not "you").
            if recipient != "you_player" and event.get("is_player"):
                return False
            if recipient == "you_player" and not event.get("is_player"):
                return False
            if recipient == "creature_you_control" and not event.get("recipient_is_creature"):
                return False
            # PAR-264: "…on an artifact you control" (Lt. Cmdr. Geordi La Forge, Optimization Annex).
            if recipient == "artifact_you_control" and not event.get("recipient_is_artifact"):
                return False
            if recipient == "artifact_or_creature_you_control" and not (
                event.get("recipient_is_creature") or event.get("recipient_is_artifact")
            ):
                return False
        return True

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        amount = int(event.get("amount", 0) or 0)
        if amount <= 0:
            return event
        if plus is not None:
            new_amount = amount + int(plus)
        elif minus is not None:
            new_amount = amount - int(minus)
        elif halve:
            new_amount = amount // 2
        else:
            new_amount = amount * multiplier
        if new_amount <= 0:
            return None  # RULE 614.6: a replaced event with nothing left to do does not happen
        return event.copy_with(amount=new_amount)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _destroy_remove_counters_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If another creature you control with a +1/+1 counter on it would be destroyed, instead remove all +1/+1
    counters from it and all damage already dealt to it is healed." (Dr. McCoy, Surly Surgeon, PAR-264)

    RULE 614.1a: a replacement of the DESTROY event (`RulesEngine.destroy`, which the RULE 704.5g lethal-damage SBA
    also routes through). The event is consumed (``None``), so the creature stays on the battlefield; the side
    effects are removing every counter of ``kind`` (a removal, not a RULE 122.1 placement, so no counter replacement applies) and
    healing the marked damage (RULE 701.69a, `RulesEngine.heal`). ``other`` excludes the source itself ("another").
    The kind requirement is the printed intervening condition: a creature with no such counter is not replaced.
    """
    kind = str(params.get("kind", "+1/+1"))
    other = bool(params.get("other", True))
    heal = bool(params.get("heal", True))
    effect = ReplacementEffect(
        event_type=EventType.DESTROY,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None:
            return False
        victim = context.state.find_object(event.get("target_id"))
        if victim is None or victim.controller_id != src.controller_id or not victim.is_creature:
            return False
        if other and victim is src:
            return False
        return victim.counters.get(kind, 0) > 0

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        victim = context.state.find_object(event.get("target_id"))
        if victim is None:
            return event
        context.engine.add_counters(victim, -victim.counters.get(kind, 0), kind)
        if heal:
            context.engine.heal(victim)
        return None  # the destruction is replaced: nothing is destroyed

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _roll_dice_modifier_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """RULE 706.3-adjacent advantage / disadvantage: "If you would roll one
    or more dice, instead roll that many dice plus one and ignore the lowest
    roll." (Pixie Guide / Barbarian Class / Wilhelt-adjacent) and its
    mirror "…plus one and ignore the highest roll." (Wet Sock / Grim
    Wanderer-adjacent). Rewrites the pre-roll `EventType.ROLL_DICE` event
    that `RulesEngine.roll_die` fires: bumps ``count`` by ``plus`` and adds
    ``ignore_lowest``/``ignore_highest``. Scoped to the *rolling* player
    being this effect's own controller — RULE 706's "if **you** would roll"
    (no in-scope card grants the advantage to an opponent).

    RULE 614.5 (one application per event) is enforced by the replacement
    loop's identity tracking, so two Pixie Guides stack to "plus two, ignore
    the two lowest" without either re-triggering on its own rewritten event.
    """
    plus = int(params.get("plus", 1))
    ignore_lowest = int(params.get("ignore_lowest", 0))
    ignore_highest = int(params.get("ignore_highest", 0))
    effect = ReplacementEffect(
        event_type=EventType.ROLL_DICE,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        return src is not None and event.get("player_id") == src.controller_id

    def replace(event: GameEvent, _context: GameContext) -> Optional[GameEvent]:
        return event.copy_with(
            count=int(event.get("count", 1)) + plus,
            ignore_lowest=int(event.get("ignore_lowest", 0)) + ignore_lowest,
            ignore_highest=int(event.get("ignore_highest", 0)) + ignore_highest,
        )

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _ignore_one_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """RULE 705.3 / 706 "ignore one": Krark's Thumb ("If you would flip a
    coin, instead flip two coins and ignore one of them."), Krark's Other
    Thumb (the die counterpart) and Ichor Elixir (planar dice plus one,
    ignore one). ``params["kind"]`` picks the pre-event: ``coin`` rewrites
    `FLIP_COIN`'s ``flips``, ``die`` bumps `ROLL_DICE`'s
    ``ignore_one_doublings``, ``planar`` raises `PLANAR_DIE_ROLL`'s ``dice``.

    Per the Krark's Thumb ruling each Thumb replaces *every* flip/roll of the
    event, so two coin Thumbs make four flips (the doubling), while Ichor
    Elixir is additive ("plus one"). RULE 614.5 (one application per event)
    is enforced by the replacement loop's identity tracking. Scoped to the
    flipping/rolling player being this effect's own controller ("if *you*
    would"). The ignored results never happened, so only the kept result is
    ever seen by triggers (see `RulesEngine.coin_flip`/`roll_die`).
    """
    kind = str(params.get("kind", "coin"))
    event_type, field = {
        "coin": (EventType.FLIP_COIN, "flips"),
        "die": (EventType.ROLL_DICE, "ignore_one_doublings"),
        "planar": (EventType.PLANAR_DIE_ROLL, "dice"),
    }[kind]
    effect = ReplacementEffect(
        event_type=event_type,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        return src is not None and event.get("player_id") == src.controller_id

    def replace(event: GameEvent, _context: GameContext) -> Optional[GameEvent]:
        if kind == "coin":
            return event.copy_with(flips=int(event.get("flips", 1)) * 2)
        if kind == "die":
            return event.copy_with(ignore_one_doublings=int(event.get("ignore_one_doublings", 0)) + 1)
        return event.copy_with(dice=int(event.get("dice", 1)) + 1)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _heal_others_on_damage_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """RULE 701.69a + Wolverine, Fierce Fighter: "If damage would be dealt
    to ~, instead that damage is dealt, but all other damage already dealt
    to him is healed." The damage itself is unchanged (returned as-is); the
    *side effect* is that every point of damage already marked on the source
    is removed the instant before this new hit lands (`_finish` then marks
    only the new amount, so the permanent's effective toughness for
    lethality is measured against the latest hit alone).

    Scoped to damage whose recipient is this effect's own source, and RULE
    614.5 one-application-per-event so a multi-source damage step heals
    once per hit, not in a loop.
    """
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        return (
            src is not None
            and not event.get("is_player")
            and event.get("target_id") == src.instance_id
        )

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        if effect.source is not None:
            context.engine.heal(effect.source)  # "all other damage … is healed"
        return event  # "that damage is dealt" — unchanged

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _draw_exile_face_up_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If a player would draw a card, that player exiles that card face up
    instead. Each player may play lands and cast spells from among cards
    they exiled with ~ this turn." (Uba Mask, MEC-43) — unscoped (every
    player's every draw), fired per-card since `RulesEngine._single_draw`
    is the choke point every draw (including a multi-draw's own per-card
    loop) already funnels through.

    Consumes the `EventType.DRAW` event (returns ``None``) and performs the
    zone move itself as a side effect — the same "the fn *is* the effect,
    not just a rewrite" shape `_die_to_exile_replacement` uses — since
    there's no sensible rewritten *draw* event to hand back (the card never
    reaches hand at all). Grants `GameState.temp_play_permissions` the
    instant the card lands in exile, the same "castable/playable from
    exile this turn" marker `RulesEngine.grant_free_cast_window_from_exile`
    already uses, so both the land-play and the cast-legality checks pick
    it up with no new permission channel needed. An empty library is left
    to the ordinary draw-from-empty loss path (RULE 104.3c) rather than
    redirected — nothing exists yet to exile.
    """
    effect = ReplacementEffect(
        event_type=EventType.DRAW,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        player_id = event.get("player_id")
        try:
            player = context.state.player_by_id(player_id)
        except (KeyError, ValueError):
            return event
        if not player.library:
            return event  # empty library: let the normal draw-loss path see it
        obj = player.library.pop()
        obj.zone = Zone.EXILE
        player.exile.append(obj)
        context.state.temp_play_permissions[obj.instance_id] = context.state.internal_turn.number
        return None  # event consumed — the card never reaches hand

    effect.replacement_fn = replace
    return effect


def _die_to_exile_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If ~ would die, exile it instead" (RULE 616.1) — redirects a
    creature's battlefield→graveyard move to exile. Modeled like
    regeneration's shield: the fn performs the exile as a side effect and
    returns ``None`` to consume the `EventType.WOULD_DIE` event, so
    `RulesEngine._move_to_graveyard` skips the graveyard move.

    ``subject`` scopes which creatures it covers, read off the event's
    ``target_id``/``controller_id`` against ``effect.source``:
    ``"self"`` (Gloomshrieker — only the source itself), ``"you_control"``
    (a creature its controller controls), ``"opponents_control"``
    (Corpseweaver Prodigy — a creature an opponent controls), ``"any"``, or
    ``"damaged_by_source_this_turn"`` (MEC-49 — "if a creature/permanent
    dealt damage by ~ this turn would die, exile it instead" — Baron
    Sengir's back-face family: the dying object's id must be in
    `GameState.creatures_damaged_by_source_this_turn` keyed under this
    ability's own source).
    """
    subject = params.get("subject", "self")
    nontoken_only = bool(params.get("nontoken_only", False))
    #: RULE 607.2a: the exiled card is linked to the replacement's source ("creature cards exiled with Gisa").
    link_exiled = bool(params.get("track_exiled_with", False))
    #: "…instead exile that card **and create a 2/2 black Zombie creature token**" (Kalitas, Traitor of Ghet) —
    #: a token description (power/toughness/colors/subtypes/token_name) the source's controller creates.
    token = dict(params["create_token"]) if isinstance(params.get("create_token"), dict) else None
    #: "...exile it instead. **When you do**, <body>" (Head of the Hunt, Nemata): RULE 603.12 reflexive trigger of the
    #: replacement's source, queued once the exile has happened (spec dicts, built when it fires).
    then_trigger = [dict(spec) for spec in params.get("then_trigger") or []]
    #: "...instead exile it **and you gain 2 life**" (The Darkness Crystal): part of the same replacement (RULE 614.1a),
    #: so it happens with the exile, not as a later trigger; the source's controller gains it.
    gain_life = max(0, int(params.get("life", 0) or 0))
    effect = ReplacementEffect(
        event_type=EventType.WOULD_DIE,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        controller_id = event.get("controller_id")
        target_id = event.get("target_id")
        if nontoken_only:
            dying = _context.state.find_object(target_id)
            if dying is None or getattr(dying, "is_token", False):
                return False  # a token is not "that card" and would just cease to exist
        if subject == "self":
            return src is not None and target_id == getattr(src, "instance_id", None)
        if subject == "you_control":
            return src is not None and controller_id == src.controller_id
        if subject == "opponents_control":
            return src is not None and controller_id not in (None, src.controller_id)
        if subject in ("damaged_by_source_this_turn", "damaged_by_attached_this_turn"):
            if src is None:
                return False
            source_id = getattr(src, "instance_id", None)
            if subject == "damaged_by_attached_this_turn":
                # "…dealt damage by **enchanted creature**" (Kumano's
                # Blessing) — the source is this Aura's host.
                source_id = getattr(src, "attached_to", None)
            return source_id is not None and source_id in (
                _context.state.creatures_damaged_by_source_this_turn.get(target_id, ())
            )
        return True  # "any"

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        obj = context.state.find_object(event.get("target_id"))
        if obj is None:
            return event  # already gone — let the normal path no-op
        context.engine.exile(obj)
        if link_exiled and effect.source is not None:
            context.state.track_exiled_with(effect.source, obj)
        if gain_life and effect.source is not None:
            context.engine.gain_life(context.state.player_by_id(effect.source.controller_id), gain_life)
        if then_trigger and effect.source is not None:
            context.enqueue_reflexive_trigger(then_trigger, effect.source)
        if token is not None and effect.source is not None:
            from ...services.token_database import synthesize_token_card  # avoid a services↔effects cycle

            card = synthesize_token_card(
                str(token.get("token_name") or "Token"), power=token.get("power"), toughness=token.get("toughness"),
                colors=list(token.get("colors", [])), subtypes=list(token.get("subtypes", [])),
                keywords=list(token.get("keywords", [])),
            )
            context.create_token(effect.source.controller_id, card, 1)
        return None  # event consumed; the graveyard move is replaced by exile

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _discard_to_battlefield_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If a spell or ability an opponent controls causes you to discard this
    card, put it onto the battlefield [with N +1/+1 counters] instead of
    putting it into your graveyard." (MEC-102 — Loxodon Smiter/Obstinate
    Baloth/Nullhide Ferox/Dodecapod) — a self-only RULE 614.1 replacement on
    `EventType.WOULD_DISCARD` (MEC-101's own pre-move pseudo-event, fired by
    `RulesEngine.discard`/`discard_specific`/`discard_random` just before the
    hand→graveyard move).

    Unlike every other entry in this file, this one is never reached through
    `RulesEngine._all_replacement_effects()` (battlefield-only by design,
    RULE 616's ordinary replacement pool) — the card carrying this ability
    is, by definition, still in hand at the moment its own discard would
    happen, so nothing would ever find it there. `draw_discard_mixin.
    _maybe_discard_to_battlefield` checks the discarded object's own
    `GameObject.replacement_effects` directly instead — bound at creation
    time regardless of zone, the same way `triggered_abilities` already is —
    mirroring the self-contained shape `_maybe_madness` already uses for the
    identical "an object's own printed ability intercepts its own discard"
    problem (RULE 702.35a).

    ``count`` (Dodecapod's own "with two +1/+1 counters") stamps that
    many +1/+1 counters before the object is spliced onto the battlefield —
    present in the same event that puts it there, the convention
    `GameState.add_to_battlefield` already uses for a Saga/Class/Battle/
    planeswalker's own starting counters.
    """
    counters = int(params.get("count", 0) or 0)  # ENG-71 M4: `count`, how many
    effect = ReplacementEffect(
        event_type=EventType.WOULD_DISCARD,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        if src is None or event.get("instance_id") != getattr(src, "instance_id", None):
            return False
        cause_controller_id = event.get("cause_controller_id")
        return cause_controller_id is not None and cause_controller_id != src.controller_id

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called — see `_die_to_exile_
        # replacement`'s identical comment just below.
        obj = effect.source
        if obj is None:
            return event
        player = context.state.player_by_id(obj.owner_id)
        # `RulesEngine.discard` has already popped `obj` off `player.hand`
        # by the time it fires `WOULD_DISCARD` (only `obj.zone` itself is
        # still "hand"); `discard_specific`/`discard_random` haven't yet —
        # same dual calling convention `_maybe_madness` already handles.
        if obj in player.hand:
            player.remove_from_zone(obj, Zone.HAND)
        if counters:
            obj.counters["+1/+1"] = obj.counters.get("+1/+1", 0) + counters
        context.state.add_to_battlefield(obj)
        context.state.fire_event(
            GameEvent(
                EventType.ENTERS_BATTLEFIELD,
                from_zone=Zone.HAND.value,
                controller_id=obj.controller_id,
                object=obj.name,
                instance_id=obj.instance_id,
                object_types=sorted(obj.type_words),
            )
        )
        return None  # event consumed — the graveyard move is replaced

    effect.replacement_fn = replace
    effect.condition = _applies
    return effect


def _gain_life_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """A life gain is rewritten instead (RULE 119.3/616.1) — the *additive*
    "you gain that much life plus N instead" (Angel of Vitality, ``plus``)
    or the *multiplicative* "you gain twice that much life instead" (Boon
    Reflection/Alhammarret's Archive/Rhox Faithmender, ``multiplier``,
    default 2). Always scoped to the effect's own controller ("if **you**
    would gain life"), read off the `EventType.LIFE_GAIN` event's
    ``player_id`` against ``effect.source``'s controller — every real card
    with this clause is a permanent whose controller is the gaining player.
    """
    plus = params.get("plus")
    multiplier = int(params.get("multiplier", 2))
    #: Phial of Galadriel's "while you have 5 or less life": the gaining player's life as the gain would happen.
    life_at_most = params.get("life_at_most")
    effect = ReplacementEffect(
        event_type=EventType.LIFE_GAIN,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None or event.get("player_id") != src.controller_id:
            return False
        if life_at_most is None:
            return True
        player = context.state.player_by_id(src.controller_id)
        return player is not None and player.life <= int(life_at_most)

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        amount = int(event.get("amount", 0) or 0)
        if amount <= 0:
            return event
        new_amount = amount + int(plus) if plus is not None else amount * multiplier
        return event.copy_with(amount=new_amount)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _opponent_life_change_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """An opponent's life gain or life loss is rewritten instead (RULE 119.3, 614.1, 616.1).

    ``event`` ``"gain"`` is Plague Drone / Tainted Remedy ("if an opponent would gain life, that player loses that
    much life instead": the gain never happens, the loss happens in its place); ``"loss"`` is Bloodletter of
    Aclazotz ("if an opponent would lose life during your turn, they lose twice that much life instead", scaled by
    ``multiplier``, default 2; ``during_your_turn`` gates it on the host's controller being the active player).
    "Opponent" is read against ``effect.source``'s controller.
    """
    gain = str(params.get("event", "loss")) == "gain"
    multiplier = int(params.get("multiplier", 2))
    during_your_turn = bool(params.get("during_your_turn", False))
    effect = ReplacementEffect(
        event_type=EventType.LIFE_GAIN if gain else EventType.LIFE_LOSS,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None or event.get("player_id") in (None, src.controller_id):
            return False
        return not during_your_turn or context.state.active_player.id == src.controller_id

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        amount = int(event.get("amount", 0) or 0)
        if amount <= 0:
            return event
        if not gain:
            return event.copy_with(amount=amount * multiplier)
        player = context.state.player_by_id(event.get("player_id"))
        if player is not None:
            context.engine.lose_life(player, amount)
        return None  # RULE 614.6: the replaced life gain never happens

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e -- see _prevent_damage_replacement
    return effect


def _mill_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """A mill is rewritten instead (RULE 614.1/701.13) — "if an opponent would mill one or more cards, they mill that
    many cards plus N instead" (The Water Crystal, ``plus``). ``scope`` is whose mills it rewrites, relative to the
    effect's controller: ``"opponents"`` (default) or ``"you"``; read off the `EventType.WOULD_MILL` event's ``player_id``.
    """
    plus = int(params.get("plus", 0))
    #: "they mill twice that many cards instead" (Bruvac the Grandiloquent): the milled count is multiplied before ``plus``.
    multiplier = int(params.get("multiplier", 1))
    scope = str(params.get("scope", "opponents"))
    effect = ReplacementEffect(
        event_type=EventType.WOULD_MILL,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        if src is None:
            return False
        mine = event.get("player_id") == src.controller_id
        return mine if scope == "you" else not mine

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        count = int(event.get("count", 0) or 0)
        return event.copy_with(count=count * multiplier + plus) if count > 0 else event

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _double_tokens_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """Tokens that would be created under *this effect's controller* are
    doubled instead (RULE 111.5/614/616) — Doubling Season's/Parallel
    Lives' token clause: "if an effect would create one or more tokens
    under your control, it creates twice that many instead". Unlike the
    counter clause above this *is* controller-scoped in the real text.

    ``multiplier`` defaults to 2 (every real "double" card); Ojer Taq,
    Deepest Foundation's "three times that many" is the only real 3,
    mirroring `_double_damage_replacement`'s own ``multiplier`` param.
    """
    multiplier = int(params.get("multiplier", 2) or 2)
    #: "If one or more tokens would be created" with no "under your control"
    #: (Primal Vigor) doubles every player's tokens, not just this source's.
    any_controller = bool(params.get("any_controller", False))
    effect = ReplacementEffect(
        event_type=EventType.CREATE_TOKENS,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        if any_controller:
            return True
        src = effect.source
        return src is not None and event.get("controller_id") == src.controller_id

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        amount = int(event.get("amount", 0) or 0)
        if amount <= 0:
            return event
        return event.copy_with(
            amount=amount * multiplier,
            additional_tokens=[{**batch, "amount": batch["amount"] * multiplier}
                               for batch in event.get("additional_tokens", [])],
        )

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _additional_creature_tokens_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """RULE 614/616: add one creature token for each token in this creation.

    Keep the batch in the original event so later doublers apply once to all
    tokens, and an earlier doubler's increased amount is counted correctly.
    """
    effect = ReplacementEffect(EventType.CREATE_TOKENS, lambda event, context: event)
    #: "If one or more **artifact** tokens would be created under your control, those tokens plus an additional
    #: **1/1** Thopter … are created instead." (Stridehangar Automaton): only artifact-token creations match, and
    #: the extra token is one per creation (``fixed_amount``) rather than one per token created.
    only_artifact = bool(params.get("only_artifact", False))
    only_creature = bool(params.get("only_creature", False))
    fixed_amount = params.get("fixed_amount")
    definition = {k: v for k, v in params.items() if k not in ("only_artifact", "only_creature", "fixed_amount")}
    #: RULE 111.10: ``named_token`` takes the extra token from the predefined-token catalogue by ``token_name`` (an
    #: additional Map, Worldwalker Helm), so it keeps its printed ability; the batch consumer reads the flag.
    definition["named_token"] = bool(params.get("named_token", False))

    def applies(event, context):
        return (effect.source is not None
                and event.get("controller_id") == effect.source.controller_id
                and event.get("amount", 0) > 0
                and (not only_artifact or bool(event.get("is_artifact")))
                and (not only_creature or bool(event.get("is_creature"))))

    def replace(event, context):
        batches = list(event.get("additional_tokens", []))
        count = int(fixed_amount) if fixed_amount is not None else (
            event.get("amount", 0) + sum(batch["amount"] for batch in batches))
        batches.append({"amount": count, "definition": dict(definition)})
        return event.copy_with(additional_tokens=batches)

    effect.condition, effect.replacement_fn = applies, replace
    return effect


#: The named-token vocabulary `_create_one_of_each_named_token_replacement`/
#: `_additional_named_token_replacement` build from — same closed
#: Treasure/Clue/Food set `parser.oracle.catalogue.handlers._NAMED_TOKEN_
#: WORDS` trusts (`services/token_database.py`'s curated `TokenDatabase`,
#: so the extra token keeps its own real activated ability).
_NAMED_TOKEN_DISPLAY_NAMES: tuple[str, ...] = ("Clue", "Food", "Treasure")


def _create_one_of_each_named_token_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If you would create a Clue, Food, or Treasure token, instead create
    one of each." (Academy Manufactor) — the original creation goes through
    unmodified (RULE 616 doesn't need to touch ``amount`` here), and the
    *other two* named tokens are created as a side effect alongside it.

    A side-effect `context.create_token` call is itself a new CREATE_TOKENS
    event this same replacement would otherwise see again — the ``_busy``
    re-entrancy guard on the `ReplacementEffect` instance is what stops that
    from looping (a Clue's own creation, made *by* this replacement, must
    not re-trigger it a second time).
    """
    effect = ReplacementEffect(
        event_type=EventType.CREATE_TOKENS,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )
    effect._busy = False  # type: ignore[attr-defined]

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        if src is None or event.get("controller_id") != src.controller_id:
            return False
        if effect._busy:  # type: ignore[attr-defined]
            return False
        return event.get("token_name") in _NAMED_TOKEN_DISPLAY_NAMES

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        src = effect.source
        token_name = event.get("token_name")
        effect._busy = True  # type: ignore[attr-defined]
        try:
            from ...services.token_database import default_token_database

            db = default_token_database()
            for name in _NAMED_TOKEN_DISPLAY_NAMES:
                if name == token_name:
                    continue
                card = db.get_token(name)
                if card is not None:
                    context.create_token(src.controller_id, card, 1)
        finally:
            effect._busy = False  # type: ignore[attr-defined]
        return event

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _substitute_token_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If you would create a Fish token, create a 3/3 blue Shark creature token instead." (Fisher's Talent) —
    a creation of the token named ``from_token`` under this effect's controller becomes a creation of ``to``
    (a token definition: ``token_name``/``power``/``toughness``/``colors``/``subtypes``/``keywords``) instead,
    the same amount. ``min_level`` gates it on the source Class's level (RULE 717, ``counters["class_level"]``).
    Replacements chain (RULE 616.1): the event now names the substitute, so a second effect that replaces *that*
    token (Shark → Octopus) applies to it in turn.

    ``from_creature_tokens`` widens the match from one named token to any creature token: "If one or more
    creature tokens would be created under your control, that many 4/4 white Angel creature tokens with flying
    and vigilance are created instead." (Divine Visitation). A substitute that is itself a creature token is
    not replaced again by this same effect (it would loop; RULE 614.5 — a replacement applies once to an event).

    ``from_any_tokens`` widens it further to every token, creature or not: "If one or more tokens would be created
    under your control, that many 3/3 colorless Illusion artifact creature tokens are created instead." (Holo-Engineer).
    """
    from_token = str(params.get("from_token", ""))
    from_creature_tokens = bool(params.get("from_creature_tokens", False))
    from_any_tokens = bool(params.get("from_any_tokens", False))
    #: "If 1 or more artifact tokens would be created under your control, that many 5/5 Dragons ... instead."
    #: (Draconic Visitor)
    from_artifact_tokens = bool(params.get("from_artifact_tokens", False))
    #: ``"opponents"``: the creating player is an opponent of the source's controller ("If an opponent would create a
    #: Clue, they create a Blood instead." — Bloodspatter Vampire); the default is the controller's own creations.
    scope = str(params.get("scope", "you"))
    to = dict(params.get("to") or {})
    min_level = int(params.get("min_level", 0) or 0)
    effect = ReplacementEffect(
        event_type=EventType.CREATE_TOKENS,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        if src is None:
            return False
        creator = event.get("controller_id")
        if (creator == src.controller_id) == (scope == "opponents"):
            return False
        if min_level and int((getattr(src, "counters", None) or {}).get("class_level", 1) or 1) < min_level:
            return False
        if from_artifact_tokens:
            return bool(to) and bool(event.get("is_artifact")) and not event.get("token_definition")
        if from_any_tokens:
            return bool(to) and not event.get("token_definition")
        if from_creature_tokens:
            return bool(to) and bool(event.get("is_creature")) and not event.get("token_definition")
        return bool(to) and event.get("token_name") == from_token

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        changes: dict[str, Any] = {"token_name": to.get("token_name", from_token), "token_definition": dict(to)}
        if from_artifact_tokens or to.get("named_token"):
            # The substitute's own type line, so a later replacement does not match the original's (a 5/5 Dragon
            # is no artifact token; a Blood is no creature).
            changes.update(is_artifact=bool(to.get("is_artifact", bool(to.get("named_token")))),
                           is_creature=not to.get("named_token"))
        return event.copy_with(**changes)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


class TokenSubstitutionOption(ReplacementEffect):
    """RULE 614.1a/616.1: mutually exclusive choices for one optional token substitution.

    Each alternative is offered by the ordinary replacement chooser. Choosing
    one marks the event for this exact source visit, excluding its siblings;
    unrelated token replacements still apply in the player's chosen order.
    """
    def __init__(self, params):
        super().__init__(event_type=EventType.CREATE_TOKENS, replacement_fn=lambda e, c: e,
                         description=str(params.get("description", "")))
        self.definition = dict(params.get("to") or {})

    def _choice_key(self):
        return (self.source.instance_id, self.source.zone_incarnation)

    def can_replace(self, event, context):
        return (super().can_replace(event, context) and self.source is not None
                and event.get("controller_id") == self.source.controller_id
                and event.get("amount", 0) > 0
                and self._choice_key() not in event.get("token_substitution_choices", ()))

    def apply_replacement(self, event, context):
        changes = {"token_substitution_choices": [*event.get("token_substitution_choices", ()), self._choice_key()]}
        if self.definition:
            changes.update(token_name=self.definition["token_name"], token_definition=dict(self.definition),
                           is_creature=True, is_artifact=False)
        return event.copy_with(**changes)


def _additional_named_token_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If one or more tokens would be created under your control, those
    tokens plus an additional Food token are created instead." (Peregrin
    Took) — ``token_name`` (default "Food") names the extra token; every
    token creation under this effect's controller gets one more of it
    alongside, guarded by the same ``_busy`` re-entrancy flag `_create_
    one_of_each_named_token_replacement` uses (the extra token's own
    creation must not trigger *another* extra token).
    """
    extra_name = str(params.get("token_name", "Food"))
    #: Xorn/Jolene: only a creation of this named token gets the extra one (``None`` = any token).
    only_token = params.get("only_token")
    effect = ReplacementEffect(
        event_type=EventType.CREATE_TOKENS,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )
    effect._busy = False  # type: ignore[attr-defined]

    def _applies(event: GameEvent, _context: GameContext) -> bool:
        src = effect.source
        if src is None or event.get("controller_id") != src.controller_id:
            return False
        if only_token is not None and event.get("token_name") != only_token:
            return False
        return not effect._busy  # type: ignore[attr-defined]

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        src = effect.source
        effect._busy = True  # type: ignore[attr-defined]
        try:
            from ...services.token_database import default_token_database

            card = default_token_database().get_token(extra_name)
            if card is not None:
                context.create_token(src.controller_id, card, 1)
        finally:
            effect._busy = False  # type: ignore[attr-defined]
        return event

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _win_instead_of_empty_draw_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If you would draw a card while your library has no cards in it, you
    win the game instead." (Jace, Wielder of Mysteries/Laboratory Maniac,
    RULE 104.3a-adjacent alternative win condition) — intercepts the DRAW
    event for this effect's own source's controller: if their library is
    already empty, the draw is replaced with an outright win (`RulesEngine.
    player_wins`) and cancelled (returns ``None`` — RULE 614.5, the draw
    itself never happens, so the ordinary "drew from an empty library ⇒
    loses" state-based action never gets a chance to fire either). A draw
    with cards still in the library passes through unchanged.
    """
    effect = ReplacementEffect(
        event_type=EventType.DRAW,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        controller_id = getattr(src, "controller_id", None)
        if controller_id is None or event.get("player_id") != controller_id:
            return False
        try:
            player = context.state.player_by_id(controller_id)
        except Exception:
            return False
        # "…while your library has no cards in it" — the printed condition
        # itself, not an incidental no-op.
        return not player.library

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        # `_applies` is already checked by `can_replace()` (`effect.condition`
        # below) before `replace()` is ever called in this pass.
        player = context.state.player_by_id(getattr(effect.source, "controller_id"))
        context.engine.player_wins(player)
        return None

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _split_multi_draw_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If an opponent would draw two or more cards, instead you and that
    player each draw a card." (Alms Collector, MEC-32, RULE 616.1) —
    intercepts `EventType.DRAW_INSTRUCTION` (`RulesEngine.draw`'s own
    aggregate event, fired once per ``draw()`` call before it's split into
    individual per-card `EventType.DRAW` events) rather than the ordinary
    per-card event every other draw replacement in this file reads: the
    "two or more" test is about the whole attempted instruction, which no
    per-card event can see. ``min_count`` (default 2) is the printed
    threshold. The whole original instruction is cancelled (returns
    ``None``) and replaced by exactly one fresh, un-doubled `draw()` call
    for each player — so neither resulting draw's own count ever reaches
    ``min_count`` again, and this doesn't re-trigger itself.
    """
    min_count = int(params.get("min_count", 2))
    effect = ReplacementEffect(
        event_type=EventType.DRAW_INSTRUCTION,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None:
            return False
        opponent_id = event.get("player_id")
        if opponent_id is None or opponent_id == src.controller_id:
            return False
        return event.get("count", 1) >= min_count

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        src = effect.source
        opponent = context.state.player_by_id(event.get("player_id"))
        controller = context.state.player_by_id(src.controller_id)
        context.draw(opponent, 1)
        context.draw(controller, 1)
        return None

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _steal_non_first_draw_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If an opponent would draw a card except the first one they draw in
    each of their draw steps, instead that player skips that draw and you
    draw a card." (Notion Thief, MEC-32, RULE 616.1) — the per-card sibling
    of Alms Collector's instruction-level replacement above: reads the
    ordinary per-card `EventType.DRAW` event's own ``first_in_draw_step``
    flag (`RulesEngine._single_draw`, computed live off the new
    `GameState.first_draw_done_this_step` per-player tracker reset each
    time a player's own draw step begins, `game/engine/turn_loop_mixin.py`'s
    `_run_step`) rather than re-deriving position from `cards_drawn_this_
    turn`, since a draw from an unrelated spell elsewhere in the same turn
    must not count as "the step's own first draw."
    """
    effect = ReplacementEffect(
        event_type=EventType.DRAW,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None:
            return False
        opponent_id = event.get("player_id")
        if opponent_id is None or opponent_id == src.controller_id:
            return False
        return not event.get("first_in_draw_step")

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        controller = context.state.player_by_id(effect.source.controller_id)
        context.draw(controller, 1)
        return None

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _optional_draw_dig_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """Abundance / Chekov / Salubrious Philosopher: optional reveal-until replacement.

    The rules engine owns the serializable mid-replacement choice; the factory
    only supplies its policy and controller-relative applicability.
    """
    effect = ReplacementEffect(EventType.DRAW, lambda event, context: event,
                               description=str(params.get("description", "")))
    effect.optional_draw_dig = {"random_order": bool(params.get("random_order", False)),
                                "categories": "salubrious" if params.get("categories") == "salubrious" else "land_nonland"}
    effect.condition = lambda event, context: (
        effect.source is not None and event.get("player_id") == effect.source.controller_id
    )
    return effect


def _draw_multiplier_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If you would draw a card, draw two cards instead." (Mr. Spock, Thought Reflection) and the
    "... except the first one you draw in each of your draw steps ..." form (Alhammarret's Archive, Teferi's
    Ageless Insight) — PAR-263, RULE 614.1a/121.6.

    Rewrites the per-card `EventType.DRAW` event's ``count`` (RULE 614.1a: the replaced draw never happens, the
    replacing draws do) to ``count * multiplier`` rather than issuing fresh `draw()` calls, so the cards it produces
    are part of the *same* modified event: RULE 614.5 — this effect never applies to that event again, while a
    second copy (a second Spock) is a distinct effect and applies once more to the already-doubled event
    (1 -> 2 -> 4, the Thought Reflection ruling). ``except_first_in_draw_step`` reads the event's own
    ``first_in_draw_step`` flag (`RulesEngine._single_draw`), exactly as Notion Thief does. Scoped to the effect's
    controller ("if **you** would draw"). Several applicable replacements are ordered by the affected player
    (RULE 616.1) by `_run_replacement_loop`.
    """
    multiplier = int(params.get("multiplier", 2))
    except_first = bool(params.get("except_first_in_draw_step", False))
    #: Blood Scrivener / Phial of Galadriel: "while you have no cards in hand" -- the hand as the draw would happen.
    while_hand_empty = bool(params.get("while_hand_empty", False))
    #: Blood Scrivener's "and you lose 1 life" rider, paid once per replaced draw.
    lose_life = int(params.get("lose_life", 0))
    effect = ReplacementEffect(
        event_type=EventType.DRAW,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None or event.get("player_id") != src.controller_id:
            return False
        if while_hand_empty:
            player = context.state.player_by_id(src.controller_id)
            if player is None or player.hand:
                return False
        return not (except_first and event.get("first_in_draw_step"))

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        if lose_life > 0:
            player = context.state.player_by_id(event.get("player_id"))
            if player is not None:
                context.engine.lose_life(player, lose_life)
        return event.copy_with(count=int(event.get("count", 1)) * multiplier)

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _discard_instead_of_non_first_draw_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If a player would draw a card except the first one they draw in
    each of their draw steps, that player discards a card instead. If the
    player discards a card this way, they draw a card. If the player
    doesn't discard a card this way, they mill a card." (Chains of
    Mephistopheles, MEC-32, RULE 616.1) — reads the same ``first_in_draw_
    step`` flag `_steal_non_first_draw_replacement` reads, but applies
    table-wide (no opponent/you scoping at all, unlike Notion Thief) and
    its own compensating draw is a fresh `RulesEngine.draw` call that can
    (and, per the printed card, should) be replaced by this same effect
    again if the affected player's hand still has a card to discard —
    RULE 616.1f's "repeat this process until there are no more applicable
    replacement effects" loop terminates naturally once their hand empties
    (each recursive discard strictly shrinks it), at which point the
    "doesn't discard this way" branch mills instead of drawing. The
    discarding player picks the card (RULE 701.8, `RulesEngine.discard_choice`, a hand of one is not asked), and
    the compensating draw waits for that pick.
    """
    effect = ReplacementEffect(
        event_type=EventType.DRAW,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        return not event.get("first_in_draw_step")

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        player = context.state.player_by_id(event.get("player_id"))
        if player.hand:
            # "If the player discards a card this way, they draw a card": the draw is the answer's "then", and "they"
            # is the drawing player, not Chains' controller (RULE 109.5: the choice remembers who it resolves for).
            outer = context.acting_player_id
            context.acting_player_id = player.id
            try:
                context.engine.discard_choice(
                    player, 1, source=effect.source, then_specs=[{"type": "draw", "params": {"count": 1}}])
            finally:
                context.acting_player_id = outer
        else:
            context.mill(player, 1)
        return None

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


def _first_draw_look_two_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"The first time you would draw a card each turn, instead look at the
    top two cards of your library. Put one of them into your graveyard and
    the other back on top of your library. Then draw a card." (Scion of
    Halaster, PAR-32/MEC-57) — unlike `_steal_non_first_draw_replacement`'s
    ``first_in_draw_step`` (reset every *draw step*), this gates on a new
    per-*turn* `GameState.first_draw_replaced_this_turn` tracker (cleared in
    `begin_turn`, so it resets every game turn regardless of whose turn it
    is — this ability's own controller can draw off an instant-speed effect
    on someone else's turn too), since the printed text says "each turn",
    not "each draw step".

    Which of the two looked-at cards is binned is the controller's pick (RULE 608.2d, the ordinary object chooser
    over the top two cards; a library of one card just draws it), and the draw waits for it. Consumes the
    original `DRAW` event (returns ``None``, same as every other per-card
    draw replacement in this file) and performs the look/bin/draw itself.
    Marks the turn tracker *before* issuing its own compensating draw, so
    that draw — like every other draw the rest of this turn — is correctly
    not replaced again.
    """
    effect = ReplacementEffect(
        event_type=EventType.DRAW,
        replacement_fn=lambda e, c: e,
        description=str(params.get("description", "")),
    )

    def _applies(event: GameEvent, context: GameContext) -> bool:
        src = effect.source
        if src is None:
            return False
        if event.get("player_id") != src.controller_id:
            return False
        return src.controller_id not in context.state.first_draw_replaced_this_turn

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        src = effect.source
        state = context.state
        player = state.player_by_id(src.controller_id)
        state.first_draw_replaced_this_turn.add(player.id)
        library = player.library  # bottom-first; library[-1] is the top card
        if len(library) >= 2:
            # The two cards are looked at by their owner only (the chooser's own pending choice); the one not binned
            # stays on top, and the draw that follows takes it.
            context.engine._request_choose_objects(
                player, list(library[-2:]), "library_to_graveyard", count=1, source=src,
                prompt="Wähle die Karte, die auf den Friedhof kommt (die andere bleibt oben und wird gezogen)",
                then_specs=[{"type": "draw", "params": {"count": 1}}],
            )
            return None
        context.draw(player, 1)
        return None

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e — see _prevent_damage_replacement
    return effect


class UmbraArmorReplacement(ReplacementEffect):
    """RULE 702.89a: the Aura takes the destruction in place of the enchanted permanent."""

    def __init__(self, source):
        super().__init__(
            EventType.DESTROY, self._replace, self._matches, source, f"{source.name}: Umbra armor",
        )

    def _matches(self, event, context):
        return self.source.attached_to == event.get("target_id")

    def _replace(self, event, context):
        victim = context.state.find_object(event.get("target_id"))
        if victim is not None:
            context.engine.heal(victim)
            victim.dealt_deathtouch_damage = False
            context.engine.destroy(self.source)
        return None


class ShieldCounterDestroyReplacement(ReplacementEffect):
    """RULE 122.1c: a shield counter can replace destruction by an effect."""

    def __init__(self, source):
        super().__init__(
            EventType.DESTROY, self._replace, source=source, description=f"{source.name}: Shield counter",
        )

    def _replace(self, event, context):
        context.engine.add_counters(self.source, -1, "shield")
        return None


class RegenerateSelfReplacement(ReplacementEffect):
    """RULE 701.19b: a standing regeneration replacement is never consumed."""

    def __init__(self):
        super().__init__(event_type=EventType.DESTROY, replacement_fn=self._replace,
                         condition=self._matches)

    def _matches(self, event, context):
        return (event.get('can_be_regenerated', True) and self.source is not None
                and event.get('target_id') == self.source.instance_id)

    def _replace(self, event, context):
        victim = context.state.find_object(event.get('target_id'))
        if victim is not None:
            context.engine.regenerate_instead(victim)
        return None


class RegenerationShield(RegenerateSelfReplacement):
    """One destruction replacement and the instructions tied to its use."""

    regeneration_shield = True

    def __init__(self, source, *, controller_id=None, counter=None, take_control=False, drawer_id=None):
        super().__init__()
        self.source = source
        self.controller_id = controller_id
        self.counter = counter
        self.take_control = take_control
        self.drawer_id = drawer_id
        self.description = f"{source.name}: Regenerationsschild"

    def _replace(self, event, context):
        from ..control import gain_control
        from .composition import OptionalEffect
        from .core import TriggeredAbility
        from .counters_tokens import AddCountersEffect

        victim = self.source
        victim.replacement_effects.remove(self)
        context.engine.regenerate_instead(victim)
        # RULE 701.19a: the conditional control change is part of the
        # replacement. "When it regenerates" instead creates a trigger.
        if self.take_control:
            player = context.state.player_by_id(self.controller_id)
            if player is not None and not player.has_lost:
                gain_control(context.state, victim, player.id, duration="permanent")
        if self.counter:
            effects = [AddCountersEffect(kind=self.counter, source=victim)]
        elif self.drawer_id:
            if context.state.player_by_id(self.drawer_id).has_lost:
                return None
            drawer = {"of": "event_player", "as": "self"}
            effects = [OptionalEffect(
                effects=[{"type": "draw", "params": {"player": drawer}}],
                player=drawer, source=victim, prompt="Eine Karte ziehen?",
            )]
        else:
            return None
        firing = GameEvent(
            EventType.REGENERATED, instance_id=victim.instance_id, player_id=self.drawer_id,
            source_zone_incarnation=victim.zone_incarnation,
        )
        ability = TriggeredAbility(
            trigger_event=firing.type, effects=effects, controller_id=self.controller_id,
            source=victim, description=f"{victim.name}: Regeneration",
        )
        context.engine.pending_triggers.append((ability, firing))
        return None


class CountersInsteadOfEmptyDraw(ReplacementEffect):
    """RULE 614.1a/614.6: replace one empty-library draw with counters."""

    def __init__(self, params):
        self.amount = int(params.get('amount', 5))
        super().__init__(event_type=EventType.DRAW, replacement_fn=self._replace,
                         condition=self._matches)

    def _matches(self, event, context):
        source = self.source
        if source is None or event.get('player_id') != source.controller_id:
            return False
        player = context.state.player_by_id(source.controller_id)
        return player is not None and not player.library

    def _replace(self, event, context):
        context.add_counters(self.source, self.amount, source=self.source)
        return None


class ReplacementRegistry:
    """Maps a whitelisted replacement-type name to a `ReplacementEffect` factory.

    The replacement analogue of `EffectRegistry` (docs/09 security boundary):
    the binder turns a ``replacement`` `AbilitySpec` into behaviour only through
    a name registered here, so nothing derived from card text becomes an
    arbitrary callable."""

    _factories: dict[str, Callable[[dict[str, Any]], ReplacementEffect]] = {}

    @classmethod
    def register(cls, name: str, factory: Callable[[dict[str, Any]], ReplacementEffect]) -> None:
        cls._factories[name] = factory

    @classmethod
    def create(cls, name: str, params: Optional[dict[str, Any]] = None) -> ReplacementEffect:
        if not cls.is_registered(name):
            raise ValueError(f"unknown replacement type: {name!r}")
        return cls._factories[name](params or {})

    @classmethod
    def is_registered(cls, name: str) -> bool:
        if name not in cls._factories:
            # Same lazy catalogue load as `EffectRegistry.is_registered`: card-specific replacements register there.
            from .. import card_registry  # noqa: F401
        return name in cls._factories


def _redirect_damage_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """A standing damage *redirect* (RULE 614.1/616.1): "all damage that would be dealt to `<recipient>` [by `<source>`]
    is dealt to `<X>` instead" (Empyrial Archangel, Pariah, Palisade Giant, Veteran Bodyguard, Treacherous Link).

    ``to`` / ``recipient_filter`` / ``recipient_union`` / ``source_filter`` pick the damage exactly as
    `_prevent_damage_replacement` does (the match is that factory's own predicate, so the two vocabularies cannot
    drift). ``redirect_to`` names the new recipient, read off the shield's own permanent: ``"self"`` (the permanent
    itself), ``"attached_permanent"`` (an Aura/Equipment's host) or ``"recipient_controller"`` (the controller of the
    permanent that would have been damaged, Treacherous Link). The amount is unchanged and the event stays a damage
    event, so it is not a prevention and "damage can't be prevented" does not stop it (RULE 615 vs 616.1). A new
    recipient that is not a permanent on the battlefield any more leaves the damage where it was.
    """
    redirect_to = params.get("redirect_to", "self")
    matcher = _prevent_damage_replacement({k: v for k, v in params.items() if k not in ("redirect_to", "rider", "amount")})
    effect = ReplacementEffect(
        event_type=EventType.DAMAGE,
        replacement_fn=lambda e, c: e,  # replaced below once `effect` exists
        description=str(params.get("description", "redirect damage")),
    )

    def _new_recipient(event: GameEvent, context: GameContext) -> Any:
        src = effect.source
        if redirect_to == "recipient_controller":
            target = context.state.find_object(event.get("target_id"))
            controller_id = getattr(target, "controller_id", None)
            return context.state.player_by_id(controller_id) if controller_id is not None else None
        if redirect_to == "attached_permanent":
            host_id = getattr(src, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
        else:
            host = src
        if host is None or host not in context.state.permanents():
            return None
        return host

    def replace(event: GameEvent, context: GameContext) -> Optional[GameEvent]:
        recipient = _new_recipient(event, context)
        if recipient is None:
            return event
        is_player = not hasattr(recipient, "instance_id")
        new_id = recipient.id if is_player else recipient.instance_id
        if new_id == event.get("target_id") and is_player == bool(event.get("is_player")):
            return event
        overrides: dict[str, Any] = {"target_id": new_id, "is_player": is_player}
        if not is_player:
            overrides["target_controller_id"] = recipient.controller_id
        return event.copy_with(**overrides)

    def _applies(event: GameEvent, context: GameContext) -> bool:
        matcher.source = effect.source  # the predicate reads its shield's source off its own effect object
        return bool(matcher.condition(event, context))

    effect.replacement_fn = replace
    effect.condition = _applies  # RULE 616.1e -- see _prevent_damage_replacement
    return effect


ReplacementRegistry.register("prevent_damage", _prevent_damage_replacement)
ReplacementRegistry.register('regenerate_self', lambda params: RegenerateSelfReplacement())
ReplacementRegistry.register("redirect_damage", _redirect_damage_replacement)
ReplacementRegistry.register("prevent_damage_convert_counters", _prevent_damage_convert_counters_replacement)
ReplacementRegistry.register("double_damage", _double_damage_replacement)
ReplacementRegistry.register("reduce_damage", _reduce_damage_replacement)
ReplacementRegistry.register("damage_to_counters", _damage_to_counters_replacement)
ReplacementRegistry.register(
    "draw_instead", lambda params: _draw_instead_replacement(params))
ReplacementRegistry.register(
    "lose_game_instead", lambda params: _lose_game_instead_replacement(params))
ReplacementRegistry.register("additional_damage", _additional_damage_replacement)
ReplacementRegistry.register("damage_floor_from_source_power", _damage_floor_from_source_power_replacement)
ReplacementRegistry.register("double_counters", _double_counters_replacement)
ReplacementRegistry.register("destroy_remove_counters", _destroy_remove_counters_replacement)
ReplacementRegistry.register("roll_dice_modifier", _roll_dice_modifier_replacement)
ReplacementRegistry.register("ignore_one", _ignore_one_replacement)
ReplacementRegistry.register("heal_others_on_damage", _heal_others_on_damage_replacement)
ReplacementRegistry.register("gain_life_replacement", _gain_life_replacement)
ReplacementRegistry.register("opponent_life_change", _opponent_life_change_replacement)
ReplacementRegistry.register("die_to_exile", _die_to_exile_replacement)
ReplacementRegistry.register("draw_exile_face_up", _draw_exile_face_up_replacement)
ReplacementRegistry.register("mill_replacement", _mill_replacement)
ReplacementRegistry.register("double_tokens", _double_tokens_replacement)
ReplacementRegistry.register("additional_creature_tokens", _additional_creature_tokens_replacement)
ReplacementRegistry.register("create_one_of_each_named_token", _create_one_of_each_named_token_replacement)
ReplacementRegistry.register("additional_named_token", _additional_named_token_replacement)
ReplacementRegistry.register("substitute_token", _substitute_token_replacement)
ReplacementRegistry.register("token_substitution_option", TokenSubstitutionOption)
ReplacementRegistry.register("win_instead_of_empty_draw", _win_instead_of_empty_draw_replacement)
ReplacementRegistry.register("split_multi_draw", _split_multi_draw_replacement)
ReplacementRegistry.register("draw_multiplier", _draw_multiplier_replacement)
ReplacementRegistry.register("steal_non_first_draw", _steal_non_first_draw_replacement)
ReplacementRegistry.register("discard_instead_of_non_first_draw", _discard_instead_of_non_first_draw_replacement)
ReplacementRegistry.register("first_draw_look_two", _first_draw_look_two_replacement)
ReplacementRegistry.register("discard_to_battlefield", _discard_to_battlefield_replacement)

ReplacementRegistry.register("optional_draw_dig", _optional_draw_dig_replacement)

register(globals())

ReplacementRegistry.register('counters_instead_of_empty_draw', CountersInsteadOfEmptyDraw)

from .edict_riders import skip_draw_replacement, life_gain_to_draw_replacement
ReplacementRegistry.register("skip_draw", skip_draw_replacement)
ReplacementRegistry.register("life_gain_to_draw", life_gain_to_draw_replacement)


def _draw_instead_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If you would draw a card, <body> instead" (RULE 614.1a) -- see `DrawInsteadReplacement`."""
    from .draw_replacements import DrawInsteadReplacement
    return DrawInsteadReplacement(params.get("effects"), optional=bool(params.get("optional", False)))


def _lose_game_instead_replacement(params: dict[str, Any]) -> ReplacementEffect:
    """"If you would lose the game, instead <body>" (RULE 104.3 / 614.1a) -- see `LoseGameInsteadReplacement`."""
    from .loss_replacements import LoseGameInsteadReplacement
    return LoseGameInsteadReplacement(params.get("effects"))
