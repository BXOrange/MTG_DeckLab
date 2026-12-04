"""Deck persistence endpoints: save, list, fetch, delete a saved decklist.

Distinct from `decks.py`'s `POST /api/decks`, which only parses and
structurally validates decklist text without storing anything.

Reference: docs/concepts/04_SERVER_CLIENT_ARCHITECTURE.md (PART 4, REST
endpoints), docs/implementation-state/Done_Backend.md "Deck persistence".
"""

from __future__ import annotations

from typing import Optional

import httpx2 as httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from mtg_analyzer import config
from mtg_analyzer.services import network_gate
from mtg_analyzer.i18n import api_error, localize_validation, request_lang
from mtg_analyzer.api.auth import AuthContext, current_account
from mtg_analyzer.api.cards import coverage_for
from mtg_analyzer.api.dependencies import get_deck_database, get_lazy_card_loader, get_scryfall
from mtg_analyzer.api.viewer import Viewer, viewer
from mtg_analyzer.api.schemas import SaveDeckRequest
from mtg_analyzer.game.card_registry import registry_signature
from mtg_analyzer.models.decks.deck import Deck
from mtg_analyzer.parser.deckliste_parser import parse_deck_sections
from mtg_analyzer.parser.oracle import PARSER_VERSION


def _coverage_cache_key() -> str:
    """The version stamp `Deck.unmodeled_coverage` is cached under.

    Folds the hand-`AUTHORED` catalogue's own state (`registry_signature`)
    into `PARSER_VERSION` so registering a card — which never bumps
    `PARSER_VERSION` — still invalidates every deck's stale "N cards not
    modeled" count on the next read, rather than freezing it until the
    decklist text changes.
    """
    return f"{PARSER_VERSION}+cat{registry_signature()}"
from mtg_analyzer.services.archetype_database import default_archetype_database
from mtg_analyzer.services.deck_database import SCOPE_GLOBAL, DeckDatabase
from mtg_analyzer.services.deck_printings import PRINTING_ID_PREFIX, printing_images
from mtg_analyzer.services.scryfall_client import ScryfallIntegration, ScryfallNotFoundError, card_from_scryfall_data
from mtg_analyzer.services.deck_validation import apply_legality, compute_deck_identity
from mtg_analyzer.services.lazy_card_loader import LazyCardLoader

router = APIRouter(prefix="/api/decks", tags=["decks"])

#: A deck may describe itself with at most this many archetypes — the
#: deck-edit UI offers exactly two `<select>`s, so this is a defensive
#: server-side cap rather than a load-bearing check (see CLAUDE.md "No
#: magic numbers").
MAX_DECK_ARCHETYPES = 2


def _clean_archetypes(archetypes: Optional[list[str]]) -> Optional[list[str]]:
    """Drop any id not in the archetype catalogue and cap at
    `MAX_DECK_ARCHETYPES`, preserving the caller's order."""
    if archetypes is None:
        return None
    db = default_archetype_database()
    known = [a for a in archetypes if db.get(a) is not None]
    return known[:MAX_DECK_ARCHETYPES]


def deck_not_found(deck_id: str) -> HTTPException:
    """The one 404 for a missing id *and* a foreign private deck (plan §4: no existence oracle)."""
    return api_error(404, "deck_not_found", deck_id=deck_id)


def global_read_only() -> HTTPException:
    """A player tried to write a global deck through a player endpoint (copy it to edit)."""
    return api_error(403, "global_deck_read_only")


def deck_view(deck: Deck) -> dict[str, object]:
    """Wire form of a deck: the serialized blob plus its visibility (never the owner id)."""
    view = deck.to_dict()
    view["scope"] = deck.scope
    return view


def _ensure_identity(deck: Deck, database: DeckDatabase, loader: LazyCardLoader) -> Deck:
    """Fill in `deck.color_identity`/`deck.commanders` if not already cached.

    Resolving cards to compute these is the expensive part (a Scryfall/cache
    lookup per card), so once computed they're persisted back to the
    database and this becomes a no-op for that deck until its decklist text
    changes (`save_deck` resets both to `None` when it does).
    """
    if deck.color_identity is not None and deck.commanders is not None:
        return deck
    parsed = parse_deck_sections(deck.commander_text, deck.mainboard_text, deck.sideboard_text)
    resolved = loader.load_cards([e.name for e in parsed.commanders] + [e.name for e in parsed.all_cards])
    deck.color_identity, deck.commanders = compute_deck_identity(parsed, resolved)
    # Derived cache write: fixed fields only, allowed on global decks too (plan §4).
    database.store_derived(deck, {"colorIdentity": deck.color_identity, "commanders": deck.commanders})
    return deck


@router.post("/save")
def save_deck(
    request: SaveDeckRequest,
    database: DeckDatabase = Depends(get_deck_database),
    ctx: AuthContext = Depends(current_account),
) -> dict[str, object]:
    """Create a new private deck, or update the caller's own private deck by `id`.

    A fresh UUID is generated when `id` is omitted; the response's `id`
    is what a client should send back on later saves to update this
    same deck instead of creating another one. The owner is always the verified
    account (PLR-9b): a client never names it. An `id` that is global is read-only
    here (403, copy it first); a foreign private or unknown id is the same 404.
    """
    return _save_deck(request, database, ctx.account.player_uuid)


singleplay_router = APIRouter(prefix="/api/decks", include_in_schema=False)


@singleplay_router.post("/save")
def save_singleplay_deck(
    request: SaveDeckRequest,
    http_request: Request,
    database: DeckDatabase = Depends(get_deck_database),
) -> dict[str, object]:
    peer = http_request.client.host if http_request.client else None
    if config.RUN_MODE != "localdev" or not network_gate.is_local_request(peer, dict(http_request.headers)):
        raise api_error(403, "singleplay_local_only")
    return _save_deck(request, database, None)


def _save_deck(request: SaveDeckRequest, database: DeckDatabase, owner: Optional[str]) -> dict[str, object]:
    existing = None
    if request.id:
        existing = database.get_global(request.id) if owner is None else database.get_deck(request.id, owner)
        if existing is None:
            raise deck_not_found(request.id)
        if owner is not None and existing.scope == SCOPE_GLOBAL:
            raise global_read_only()
    text_changed = existing is None or (
        existing.commander_text,
        existing.mainboard_text,
        existing.sideboard_text,
    ) != (request.commander_text, request.mainboard_text, request.sideboard_text)
    is_cube = request.is_cube if request.is_cube is not None else (existing.is_cube if existing else False)
    # `validation_result` depends on `is_cube` too (a cube skips the RULE
    # checks entirely — `deck_validation.py`'s `apply_legality`), so a
    # cube-flag flip is exactly as invalidating for it as decklist text
    # changing, even though it doesn't touch `color_identity`/`commanders`/
    # `unmodeled_coverage` (none of those read `is_cube`).
    validation_stale = text_changed or (existing is not None and existing.is_cube != is_cube)
    printings = existing.card_printings if existing else {}
    if request.card_printings is not None:
        parsed = parse_deck_sections(request.commander_text, request.mainboard_text, request.sideboard_text)
        names = {entry.name.lower() for entry in [*parsed.all_cards, *parsed.sideboard]}
        printings = {}
        for name, printing_id in request.card_printings.items():
            key = name.lower()
            if key not in names:
                continue
            if not database.get_printing_images(printing_id, key):
                raise api_error(422, "invalid_deck_printing", name=name)
            printings[key] = printing_id
    deck = Deck(
        id=existing.id if existing else None,
        name=request.name,
        commander_text=request.commander_text,
        mainboard_text=request.mainboard_text,
        sideboard_text=request.sideboard_text,
        created_at=existing.created_at if existing else None,
        # Settable via this same endpoint (the saved-decks list re-saves the
        # full deck with a new sleeveId), but preserved across unrelated
        # edits (e.g. re-saving decklist text) when the caller omits it.
        sleeve_id=request.sleeve_id if request.sleeve_id is not None else (existing.sleeve_id if existing else None),
        # Same preserve-on-omission treatment as sleeve_id above.
        author=request.author if request.author is not None else (existing.author if existing else None),
        # Reset when the decklist text actually changed (stale cache), keep
        # the cached values otherwise (e.g. a sleeve-only re-save).
        color_identity=None if text_changed else existing.color_identity,
        commanders=None if text_changed else existing.commanders,
        # Same preserve-on-omission treatment as sleeve_id/author above.
        is_cube=is_cube,
        # Same preserve-on-omission treatment, plus catalogue validation/cap
        # (see `_clean_archetypes`) — applied on every save, not just when
        # the caller sends a fresh value, so a stale/renamed catalogue id
        # from an old save can't linger forever.
        archetypes=_clean_archetypes(
            request.archetypes if request.archetypes is not None else (existing.archetypes if existing else None)
        ),
        card_printings=printings,
        favorite_cards=(
            request.favorite_cards if request.favorite_cards is not None else (existing.favorite_cards if existing else None)
        ),
        # Same reset-only-when-stale treatment as color_identity/commanders
        # above — see `Deck`'s own docstring for why these two exist.
        validation_result=None if validation_stale else (existing.validation_result if existing else None),
        unmodeled_coverage=None if text_changed else (existing.unmodeled_coverage if existing else None),
        unmodeled_coverage_version=(
            None if text_changed else (existing.unmodeled_coverage_version if existing else None)
        ),
    )
    if owner is None:
        saved = database.save_global(deck)
        deck.scope, deck.owner = SCOPE_GLOBAL, None
    else:
        saved = database.save_private(deck, owner, update_printings=request.card_printings is not None)
        deck.scope, deck.owner = "private", owner
    if not saved:
        raise deck_not_found(deck.id)
    return deck_view(deck)


@router.get("")
def list_decks(
    database: DeckDatabase = Depends(get_deck_database),
    loader: LazyCardLoader = Depends(get_lazy_card_loader),
    who: Viewer = Depends(viewer),
) -> list[dict[str, object]]:
    """Every global deck and the caller's own private decks, newest first.

    An anonymous visitor sees the global decks only (PLR-18)."""
    return [
        deck_view(_ensure_identity(deck, database, loader))
        for deck in database.list_readable(who.player_uuid)
    ]


@router.get("/printings/options")
def get_printing_options(
    card: str = Query(min_length=1, max_length=200),
    database: DeckDatabase = Depends(get_deck_database),
    scryfall: ScryfallIntegration = Depends(get_scryfall),
) -> dict[str, object]:
    try:
        printings = scryfall.fetch_printings(card)
    except ScryfallNotFoundError:
        return {"printings": []}
    except httpx.HTTPError as exc:
        raise api_error(502, "deck_printings_unavailable") from exc

    options = []
    images = []
    canonical_images = {}
    for printing in printings:
        printed = card_from_scryfall_data(printing)
        if not printed.image_uri_normal:
            continue
        printing_id = PRINTING_ID_PREFIX + printed.id
        image_urls = printing_images(printed)
        images.append((printing_id, image_urls))
        if printed.name.lower() != card.lower():
            canonical_images.setdefault(printed.name, []).append((printing_id, image_urls))
        options.append({
            "id": printing_id,
            "edition": printing["set_name"],
            "collectorNumber": printing["collector_number"],
            "preview": printed.image_uri_small or printed.image_uri_normal,
        })
    database.save_printing_options(card, images)
    for name, entries in canonical_images.items():
        database.save_printing_options(name, entries)
    return {"printings": options}


@router.get("/{deck_id}")
def get_deck(
    deck_id: str,
    database: DeckDatabase = Depends(get_deck_database),
    loader: LazyCardLoader = Depends(get_lazy_card_loader),
    who: Viewer = Depends(viewer),
) -> dict[str, object]:
    deck = database.get_readable(deck_id, who.player_uuid)
    if deck is None:
        raise deck_not_found(deck_id)
    return deck_view(_ensure_identity(deck, database, loader))


@router.post("/{deck_id}/copy")
def copy_deck(
    deck_id: str,
    database: DeckDatabase = Depends(get_deck_database),
    ctx: AuthContext = Depends(current_account),
) -> dict[str, object]:
    """Copy a readable deck (typically a global one) into a new private deck of the caller.

    The source is never changed; the copy has a new id and the caller as owner.
    """
    copy = database.copy_to_private(deck_id, ctx.account.player_uuid)
    if copy is None:
        raise deck_not_found(deck_id)
    return deck_view(copy)


@router.get("/{deck_id}/validation")
def get_deck_validation(
    deck_id: str,
    database: DeckDatabase = Depends(get_deck_database),
    loader: LazyCardLoader = Depends(get_lazy_card_loader),
    who: Viewer = Depends(viewer),
    lang: str = Depends(request_lang),
) -> dict[str, object]:
    """Commander legality of a saved deck (parses + resolves + validates).

    Backs the "illegal deck" badge in the saved-decks list and the
    goldfish deck picker, which only lets *legal* decks start a game. Every
    screen that lists saved decks fires this (and `/coverage` below) for
    *every* deck in parallel, so the result is cached on the deck itself
    (`Deck.validation_result`) once computed — `save_deck` resets it to
    `None` only when the decklist text or `is_cube` actually changed, so an
    unchanged deck is served straight from the database with no parsing, no
    card resolution, and no Scryfall exposure at all on a repeat view.
    """
    # Permission first: a cached result is served only after the read check passed.
    deck = database.get_readable(deck_id, who.player_uuid)
    if deck is None:
        raise deck_not_found(deck_id)
    # The cache holds the language-neutral issue lists (code + params); a result cached before they
    # existed has only German texts, so it is recomputed once (VIS-24).
    cached = deck.validation_result
    if cached is not None and ("errorIssues" in cached or not (cached.get("errors") or cached.get("warnings"))):
        return localize_validation(deck.validation_result, lang)
    parsed = parse_deck_sections(deck.commander_text, deck.mainboard_text, deck.sideboard_text, deck.is_cube)
    resolved = loader.load_cards([e.name for e in parsed.commanders] + [e.name for e in parsed.all_cards])
    parsed = apply_legality(parsed, resolved, deck.is_cube)
    result = parsed.validation.to_dict()
    # Only persist the cache once every card actually resolved (`resolved.
    # not_found` empty) — a card that didn't (network hiccup, a still-cold
    # cache right after a schema wipe, …) means the real ban-list/color-
    # identity checks were skipped entirely (`apply_legality`'s own
    # incomplete-resolution fallback, which only adds a *warning* instead),
    # so this result could be wrong — caching it would freeze that wrong
    # answer until the decklist text next changes instead of self-healing
    # once resolution succeeds on a later view. Deliberately keyed off
    # `resolved.not_found` directly rather than `parsed.validation.warnings`
    # — that list also carries purely structural warnings (e.g. "no
    # commander detected", `deckliste_parser.py`'s own
    # `_validate_commander_deck`) that have nothing to do with resolution
    # and would otherwise block caching a perfectly good, fully-resolved
    # answer forever.
    if not resolved.not_found:
        deck.validation_result = result
        database.store_derived(deck, {"validationResult": result})
    return localize_validation(result, lang)


@router.get("/{deck_id}/coverage")
def get_deck_coverage(
    deck_id: str,
    database: DeckDatabase = Depends(get_deck_database),
    loader: LazyCardLoader = Depends(get_lazy_card_loader),
    who: Viewer = Depends(viewer),
) -> dict[str, object]:
    """How many of this deck's cards the rules engine doesn't model yet.

    A goldfishing readiness note, not a legality gate — an UNMODELED card is
    still a perfectly legal include, it just won't behave server-side yet.
    Counted over `parsed.all_cards` (commanders + mainboard, quantity-
    weighted) for both a normal deck and a `is_cube` pool alike; a card that
    failed to resolve is left out rather than counted as unmodeled, same as
    `_coverage_for`'s callers elsewhere. Cached the same way `/validation`
    above is (`Deck.unmodeled_coverage`) — see that docstring; the deck
    picker in every play-mode setup screen calls this once per saved deck in
    parallel (`gameSetup.js`'s `loadUnmodeledDeckIds`), so an unchanged deck
    must be a pure DB read here too.
    """
    deck = database.get_readable(deck_id, who.player_uuid)
    if deck is None:
        raise deck_not_found(deck_id)
    if (
        deck.unmodeled_coverage is not None
        and deck.unmodeled_coverage_version == _coverage_cache_key()
    ):
        return deck.unmodeled_coverage
    parsed = parse_deck_sections(deck.commander_text, deck.mainboard_text, deck.sideboard_text, deck.is_cube)
    resolved = loader.load_cards([e.name for e in parsed.all_cards])
    unmodeled_count = 0
    unmodeled_card_names: list[str] = []
    unsupported_count = 0
    unsupported_card_names: list[str] = []
    for entry in parsed.all_cards:
        card = resolved.cards.get(entry.name)
        if card is None:
            continue
        coverage = coverage_for(card)
        if coverage.get("unsupported"):
            unsupported_count += entry.qty
            unsupported_card_names.append(entry.name)
        elif not coverage["modeled"]:
            unmodeled_count += entry.qty
            unmodeled_card_names.append(entry.name)
    result = {
        "unsupportedCount": unsupported_count,
        "unsupportedCardNames": sorted(unsupported_card_names),
        "unmodeledCount": unmodeled_count,
        "unmodeledCardNames": sorted(unmodeled_card_names),
    }
    # Same "don't cache an incomplete answer" guard as `/validation` above —
    # a card that failed to resolve is silently excluded from the count
    # rather than counted as unmodeled, so caching here would freeze an
    # undercount until the decklist text next changes instead of
    # self-healing once resolution succeeds on a later view.
    if not resolved.not_found:
        deck.unmodeled_coverage = result
        deck.unmodeled_coverage_version = _coverage_cache_key()
        database.store_derived(
            deck, {"unmodeledCoverage": result, "unmodeledCoverageVersion": deck.unmodeled_coverage_version}
        )
    return result


@router.delete("/{deck_id}")
def delete_deck(
    deck_id: str,
    database: DeckDatabase = Depends(get_deck_database),
    ctx: AuthContext = Depends(current_account),
) -> dict[str, object]:
    owner = ctx.account.player_uuid
    if not database.delete_private(deck_id, owner):
        visible = database.get_deck(deck_id, owner)
        if visible is not None and visible.scope == SCOPE_GLOBAL:
            raise global_read_only()
        raise deck_not_found(deck_id)
    return {"deleted": True}
