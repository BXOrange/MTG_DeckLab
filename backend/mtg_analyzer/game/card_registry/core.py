"""Card → `AbilitySpec` catalogue: the bind-on-load source of card behaviour.

The engine turns a card's abilities into behaviour by binding `AbilitySpec`s
(the IR, `parser/oracle/spec.py`) onto its `GameObject`. Until the oracle-text
NLP parser (docs/09) exists, those specs come from the **hand-authored,
name-keyed registry here**. `specs_for(card)` is the single entry point the
binder (`effect_binder.bind_from_catalogue`) consults when a game is built.

This is deliberately the seam the future parser plugs into: when it lands,
`specs_for` can fall back to it for any card not in the registry, and nothing
else in the engine has to change. Register a card with `register(name, factory)`
where ``factory`` returns fresh specs each call (specs are mutated when bound —
their effects get a source — so each object must get its own copies).

`enters_tapped(card)`/`land_tap_condition(card)` are a separate, *oracle-derived*
rule (RULE 614.1): they read the printed text (delegating the actual clause
recognition to `parser.oracle.catalogue.lands`, the coverage gate's own
source of truth for these shapes), so every plain tap-land — and the shock/
check/fast/slow/Battlebond-land conditional shapes `GameEngine.play_land`
resolves via `RulesEngine.enter_land_tapped` — works without being registered.
`entry_counters(card)` is the same split for a RULE 614.1-style "enters with
N counters" clause (`parser.oracle.catalogue.counters`), resolved by
`RulesEngine`'s battlefield-entry paths. `kicker_x_mana_restriction(card)`
is the same split again, for Kicker's own ``{X}`` payment restriction
(`parser.oracle.catalogue.kicker_mana`, PAR-7), resolved by
`GameEngine.can_cast`/`cast_spell`. `opening_hand_battlefield_permission
(card)` is the same split for RULE 103.6a's "you may begin the game with
it on the battlefield" pregame permission (`parser.oracle.catalogue.
opening_hand`, PLR-11), resolved by `services/game_session.py`'s
opening-hand handling; `pregame_setup_permission(card)` generalizes it to
that module's conditional/graveyard shapes (Gemstone Caverns/Buried Ogre).
"""

from __future__ import annotations

import copy
import inspect
from pathlib import Path
from typing import Any, Callable, Optional

from ...models.game.events import EventType
from ..costs import SACRIFICE_COUNT_X
from ...parser.oracle.catalogue.counters import entry_counters as _entry_counters
from ...parser.oracle.catalogue.keywords import parse_keywords
from ...parser.oracle.catalogue.kicker_mana import kicker_x_mana_restriction as _kicker_x_mana_restriction
from ...parser.oracle.catalogue.lands import land_tap_condition as _land_tap_condition
from ...parser.oracle.catalogue.opening_hand import (
    opening_hand_battlefield_permission as _opening_hand_battlefield_permission,
    PregameSetupPermission,
    pregame_setup_permission as _pregame_setup_permission,
)
from ...parser.oracle.gate import UNMODELED, ParseResult, castable_back_half, parse_oracle
from ...parser.oracle.spec import AbilitySpec, EffectSpec

#: name (lowercased) → factory producing that card's specs, fresh each call.
_REGISTRY: dict[str, Callable[[], list[AbilitySpec]]] = {}
_TOKEN_REGISTRY: dict[tuple[str, str], Callable[[], list[AbilitySpec]]] = {}
_ENTRY_COUNTER_OVERRIDES: dict[str, dict[str, Any]] = {}
_ABILITY_LINE_REGISTRY: dict[str, Callable[[], list[AbilitySpec]]] = {}


#: Keywords a registered card must *not* get from Scryfall's ``keywords`` array: that array lists a keyword the card only
#: has conditionally ("Celebration — … Goddric is a Dragon with … flying"), which the fold-in would otherwise grant always.
_SUPPRESSED_KEYWORDS: dict[str, frozenset[str]] = {}


def register(
    name: str, factory: Callable[[], list[AbilitySpec]], suppress_keywords: tuple[str, ...] = (),
    entry_counters: Optional[dict[str, Any]] = None,
) -> None:
    """Register a card's ability specs under its (case-insensitive) name.

    ``suppress_keywords`` names keyword slugs the card's own authored specs grant (conditionally) and the keyword
    catalogue's fold-in must therefore skip for this card. ``entry_counters``
    supplies trusted entry metadata when the printed clause has an unsupported
    rider; it is copied on registration and on every read.
    """
    key = name.strip().lower()
    _REGISTRY[key] = factory
    if entry_counters is not None:
        _ENTRY_COUNTER_OVERRIDES[key] = copy.deepcopy(entry_counters)
    if suppress_keywords:
        _SUPPRESSED_KEYWORDS[key] = frozenset(suppress_keywords)


def register_token(name: str, oracle_text: str, factory: Callable[[], list[AbilitySpec]]) -> None:
    """Author a token definition without granting its abilities to same-named tokens.

    RULE 111.3/707.2: name and printed rules text travel with copies; binding
    the definition again must recover its intrinsic abilities.
    """
    _TOKEN_REGISTRY[(name.strip().lower(), oracle_text.strip())] = factory


def register_ability_line(line: str, factory: Callable[[], list[AbilitySpec]]) -> None:
    """Bind an exact hand-authored RULE 707.9a ability on later copies too."""
    _ABILITY_LINE_REGISTRY[line.strip()] = factory


def registry_signature() -> str:
    """A short, stable fingerprint of *which* cards are hand-`AUTHORED`.

    A hand-authored catalogue entry makes a card fully playable without any
    `parser/oracle/` change, so it never bumps `PARSER_VERSION`. Anything
    that caches "how many of this deck's cards aren't modeled yet" keyed on
    `PARSER_VERSION` alone (`api/saved_decks.py`'s `Deck.unmodeled_coverage`)
    would therefore keep reporting a card as unmodeled forever after it's
    registered, until the decklist text next changes. Folding this
    signature into that cache key is the missing "reassess" trigger.

    Only the *set of registered names* matters here (adding/removing a card),
    not a factory's internal edits — those are picked up by the engine
    directly, and a coverage count can't see them anyway.
    """
    import hashlib

    joined = "\n".join(sorted(_REGISTRY))
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()[:12]


def is_authored_card(card: Any) -> bool:
    """Whether ``card`` counts as hand-`AUTHORED` for coverage: its catalogue entry, or — for a Room (RULE 709.5, MEC-111),
    whose two halves are separate abilities — every half covered (registered or parser-`MODELED`) with at least one of
    them registered. A whole-name lookup (`is_registered`) says nothing about the half the front-face fallback skips."""
    from .. import rooms  # function-scoped: rooms imports the parser, this module is imported by the binder

    from ...models.cards.support_policy import unsupported_reason
    if unsupported_reason(card):
        return False
    if rooms.has_doors(card):
        halves = [rooms.door_card(card, door) for door in rooms.DOORS]
        return (
            all(is_registered(half.name) or parse_oracle(half).modeled for half in halves)
            and any(is_registered(half.name) for half in halves)
        )
    return is_registered(getattr(card, "name", "") or "")


def card_coverage(card: Any) -> ParseResult:
    """The parser's card-level verdict with every separately bound half counted (BUG-86).

    ``parse_oracle`` reads the front face only, but a split / aftermath / fuse, Adventure, modal DFC, transform or
    prepare card binds its other half through `specs_for` of that half as its own card when it is cast, played or turned
    face up (RULE 709.3, 712.8b, 712.6, 716.2b, 723.3c); a front that is `MODELED` while that half is not left the card
    counted as playable with an unbound half. The card is `MODELED` here only when the front is and the back half is
    hand-authored (registered under its own name) or parser-`MODELED`; otherwise `UNMODELED`, carrying the back half's
    unclaimed lines. Rooms (RULE 709.5) and flip cards (RULE 710) are merged inside ``parse_oracle`` already; a
    hand-authored whole card is judged by `is_authored_card`, not here -- call `is_card_covered` for the full answer."""
    from .. import rooms  # function-scoped: rooms imports the parser, this module is imported by the binder

    result = parse_oracle(card)
    if not result.modeled or rooms.has_doors(card):
        return result
    back = castable_back_half(card)
    if back is None or is_registered(back.name) or parse_oracle(back).modeled:
        return result
    back_result = parse_oracle(back)
    return ParseResult(specs=list(result.specs), coverage=UNMODELED, unclaimed=[*result.unclaimed, *back_result.unclaimed])


def is_card_covered(card: Any) -> bool:
    """Whether the engine plays ``card``: hand-`AUTHORED` (trusted wholesale), or parser-`MODELED` on every half
    (`card_coverage`). The one rule behind the coverage report, the saved-deck / card-list badges and the probe."""
    return is_authored_card(card) or card_coverage(card).modeled


def is_registered(name: str) -> bool:
    """Whether ``name`` (a card's own ``.name``) has a catalogue entry.

    Mirrors `specs_for`'s own DFC/MDFC/split "//" front-face fallback — a
    card registered under its front face's name alone (Halvar, God of
    Battle // Sword of the Realms is registered as just "Halvar, God of
    Battle") must still report registered when looked up by its full
    combined name, or a caller that only checks this (e.g. `api/cards.py`'s
    coverage badge) wrongly reports a fully-bound card as unmodeled.
    """
    lowered = name.strip().lower()
    if lowered in _REGISTRY:
        return True
    return "//" in lowered and lowered.split("//")[0].strip() in _REGISTRY


def authored_source_files(name: str) -> list[Path]:
    """The source files behind a registered card name (same "//" front-face fallback as `is_registered`), sorted: the
    module that defines its factory plus that module's ``*_runtime`` sibling. Empty for an unregistered card."""
    lowered = name.strip().lower()
    factory = _REGISTRY.get(lowered) or (_REGISTRY.get(lowered.split("//")[0].strip()) if "//" in lowered else None)
    if factory is None:
        return []
    shard_path = getattr(factory, "shard_path", None)  # ENG-80: a declarative shard has no code object, its file is the source
    if shard_path is not None:
        return [shard_path] if shard_path.is_file() else []
    code = getattr(inspect.unwrap(getattr(factory, "func", factory)), "__code__", None)
    if code is None:
        return []
    path = Path(code.co_filename)
    return sorted(p for p in (path, path.with_name(f"{path.stem}_runtime.py")) if p.is_file())


def suppressed_keywords_for(card: Any) -> frozenset[str]:
    """The keyword slugs ``card``'s registration says Scryfall's ``keywords`` array must not grant (see ``register``)."""
    name = getattr(card, "copy_ability_name", None) or getattr(card, "name", "") or ""
    return _SUPPRESSED_KEYWORDS.get(name.strip().lower(), frozenset())


def specs_for(card: Any, include_granted: bool = True) -> list[AbilitySpec]:
    """The `AbilitySpec`s a card contributes, or ``[]`` if none are known.

    Three sources, in precedence order:

    1. the hand-authored registry (by card name) — trusted wholesale when a
       card is registered;
    2. the RULE 702 **keyword catalogue** parsed off the card's own
       text/keywords (always folded in, since each keyword is safe on its own);
    3. the **oracle-effect parser** (docs/09) for the effect/triggered clauses
       of an *unregistered* card — but only when the parser marks the whole
       card `MODELED` (fail-closed: a half-parsed card contributes no effects).

    Any keyword the registry already authored wins, so it isn't duplicated.
    """
    from ...models.cards.support_policy import unsupported_reason
    if unsupported_reason(card):
        return []
    name = (getattr(card, "copy_ability_name", None) or getattr(card, "name", "") or "").strip().lower()
    factory = _REGISTRY.get(name)
    if factory is None:
        factory = _TOKEN_REGISTRY.get((name, str(getattr(card, "oracle_text", "") or "").strip()))
    if getattr(card, "is_split", False) and getattr(card, "back_name", "") and "//" in name:
        # RULE 709.3/709.4: the printed card exposes its front half until a fused face is selected.
        factory = _REGISTRY.get(name.split("//")[0].strip(), factory)
    # A DFC/MDFC/split card's ``name`` is the combined "Front // Back"; a
    # registration keyed on the (castable) front face's own name should still
    # match (e.g. Shatterskull Smashing, whose back is a land). Fall back to
    # the pre-"//" front name — the same slice `Card.fuse_face` reads.
    if factory is None and "//" in name:
        factory = _REGISTRY.get(name.split("//")[0].strip())
    # RULE 702.96: authored effects describe the original target text, not its overloaded rewrite.
    # RULE 702.148b: likewise the cleaved text is the printed text without its bracketed words.
    if getattr(card, "overload_payment", None) or getattr(card, "cleave_payment", None):
        factory = None
    registered = factory is not None
    specs: list[AbilitySpec] = list(factory()) if registered else []

    authored = {
        s.keyword.get("name")
        for s in specs
        if s.ability_kind == "keyword" and s.keyword
    }
    suppressed = (_SUPPRESSED_KEYWORDS.get(name, frozenset()) if registered else frozenset())
    suppressed = suppressed | frozenset(getattr(card, "copy_removed_keywords", ()))
    for kw_spec in parse_keywords(card):
        if kw_spec.keyword and (kw_spec.keyword.get("name") in authored or kw_spec.keyword.get("name") in suppressed):
            continue
        specs.append(kw_spec)

    # For an unregistered card, add parser-derived effect abilities — but only
    # from a fully MODELED card, so we never resolve half of what a card says.
    if not registered:
        result = parse_oracle(card)
        if result.modeled:
            specs.extend(result.effect_specs)

    # RULE 707.9a: a copy's "except it has \"<ability>\"" lines are parsed like the card's own text, on top of
    # whatever the copied card contributes (hand-authored or parsed).
    # Each line is parsed on its own so a bound ability's description and `printed_line` are that line, not the
    # concatenation of every granted line.
    # ``include_granted=False`` is for `bind_from_catalogue`, which binds each granted line itself so it can give the
    # ability the line as its description.
    for line in tuple(getattr(card, "granted_ability_lines", ()) or ()) if include_granted else ():
        specs.extend(granted_line_specs(card, line))
    return [spec for spec in specs if not (spec.keyword and spec.keyword.get("name")
            in getattr(card, "copy_removed_keywords", ()))]


def granted_line_specs(card: Any, line: str) -> list[AbilitySpec]:
    """Fresh specs for an exact registered or fully parsed RULE 707.9a ability line.

    Shared by `specs_for` and by `copy_mechanics.keep_as_copiable`, so a line is only ever stored in a copy's copiable
    values when binding it back will really produce the ability."""
    factory = _ABILITY_LINE_REGISTRY.get(line.strip())
    if factory is not None:
        return factory()
    extra = copy.copy(card)
    extra.oracle_text = line
    extra.keywords = []
    extra.granted_ability_lines = ()
    result = parse_oracle(extra)
    return list(result.effect_specs) if result.modeled else []


def land_tap_condition(card: Any) -> dict[str, Any]:
    """How ``card``'s RULE 614.1 tapped-entry resolves, read off its text.

    One of:

    - ``{"kind": "never"}`` — no tapped-entry clause (a normal land), or an
      unrecognized conditional shape (fails safe: untapped rather than wrong).
    - ``{"kind": "always"}`` — a plain tap-land, unconditionally tapped.
    - ``{"kind": "pay_life", "amount": N}`` — a shock land: the controller may
      pay ``N`` life to keep it untapped, a genuine choice the caller must
      offer interactively.
    - ``{"kind": "optional_bonus_rad", "amount": N}`` — the mirror image
      (Mariposa Military Base): untapped by default, with the controller
      able to choose tapped instead for ``N`` rad counters.
    - ``{"kind": "unless_types", "types": [...]}`` — a check land: untapped
      iff the controller already controls a land of one of these types.
    - ``{"kind": "unless_count", "cmp": "le" | "ge", "count": N, "basic": bool}``
      — a fast land (``"le"``) or slow land (``"ge"``): untapped iff the
      count of *other* lands (or, when ``basic`` is set, *basic* lands) the
      controller controls compares as stated.
    - ``{"kind": "unless_opponents", "count": N}`` — a Commander
      "Battlebond" land: untapped iff the game has at least ``N`` opponents.
    - ``{"kind": "unless_opponents_count", "cmp": "le" | "ge", "count": N}``
      — the "Turbulent" land cycle: untapped iff the *total* count of lands
      across all opponents compares as stated.

    The conditional shapes are deterministic on game/board state at entry —
    no player decision, unlike the shock land's payment. Delegates to the
    oracle-text front-end's `parser.oracle.catalogue.lands.land_tap_condition`
    (the coverage gate's single source of truth for these clause shapes, so
    the engine can never resolve a shape the gate doesn't also claim, or
    vice versa) — see that module for the full clause-recognition logic.
    """
    return _land_tap_condition(card)


def enters_tapped(card: Any) -> bool:
    """Whether ``card`` unconditionally enters the battlefield tapped
    (RULE 614.1) — a plain tap-land. Conditional tap-lands (shock/check/
    fast/slow lands, see `land_tap_condition`) are *not* "always" and so
    read as ``False`` here; `GameEngine.play_land` resolves those properly."""
    return land_tap_condition(card)["kind"] == "always"


def entry_counters(card: Any) -> Optional[dict[str, Any]]:
    """``card``'s RULE 614.1-style "enters with N counters" clause, or
    ``None`` if it has none. One of:

    - ``{"is_x": True, "counter_type": "+1/+1"}`` — the amount is the
      object's actual paid X (RULE 107.3c: 0 outside a cast-for-X).
    - ``{"is_x": False, "count": N, "counter_type": "ice"}`` — a fixed
      amount.

    Uses an explicitly registered entry override when present; otherwise
    delegates to `parser.oracle.catalogue.counters.entry_counters`, the same
    split `land_tap_condition` uses for tapped-entry.
    """
    override = _ENTRY_COUNTER_OVERRIDES.get(str(getattr(card, "name", "")).strip().lower())
    return copy.deepcopy(override) if override is not None else _entry_counters(card)


def opening_hand_battlefield_permission(card: Any) -> bool:
    """Whether ``card`` may begin the game on the battlefield straight from
    a kept opening hand (RULE 103.6a — "If this card is in your opening
    hand, you may begin the game with it on the battlefield.", the Leyline
    cycle). A pregame setup permission, not a static or resolve-time
    effect, so it doesn't go through the `EffectRegistry`/binder pipeline
    at all — `services/game_session.py`'s opening-hand handling in
    `_keep_hand` reads this directly once every seat has kept.

    Delegates to `parser.oracle.catalogue.opening_hand` (the coverage
    gate's single source of truth for this clause shape), the same split
    `land_tap_condition`/`entry_counters` use.
    """
    return _opening_hand_battlefield_permission(card)


def pregame_setup_permission(card: Any) -> Optional[PregameSetupPermission]:
    """``card``'s RULE 103.6 pregame setup permission, generalizing
    `opening_hand_battlefield_permission` above to the two conditional/
    costed shapes it deliberately left unclaimed: Gemstone Caverns'
    "...and you're not the starting player...with a luck counter on it. If
    you do, exile a card from your hand." and Buried Ogre's "...in your
    graveyard. If you do, you lose N life." — or ``None`` if ``card`` has
    no pregame setup permission at all.

    Delegates to `parser.oracle.catalogue.opening_hand` (the coverage
    gate's single source of truth for these clause shapes), the same split
    `land_tap_condition`/`entry_counters` use. `services/game_session.py`'s
    opening-hand handling reads this instead of the plain boolean above so
    it can check a permission's own `PregameSetupPermission.condition`
    against who the starting player is before ever queuing the choice.
    """
    return _pregame_setup_permission(card)


def kicker_x_mana_restriction(card: Any) -> Optional[str]:
    """``card``'s Kicker-own-``{X}`` payment restriction (RULE 605.3a-style,
    PAR-7 — Emblazoned Golem's "Spend only colored mana on X. No more than
    one mana of each color may be spent this way."), or ``None`` for an
    ordinary/no-``{X}`` Kicker cost. ``"distinct_colors"`` is the one
    recognized value today, consulted by `GameEngine.can_cast`/`cast_spell`
    via `models.mana.mana_pool.ManaPool.can_pay_distinct_colors`/
    `pay_distinct_colors`.

    Delegates to `parser.oracle.catalogue.kicker_mana` (the coverage gate's
    single source of truth for this clause shape), the same split
    `entry_counters` above uses.
    """
    return _kicker_x_mana_restriction(card)

