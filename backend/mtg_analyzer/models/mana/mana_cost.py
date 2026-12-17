"""Structured mana cost model (RULE 202, RULE 601.2f).

Reference: docs/concepts/07_GAME_LOOP_EFFECT_SYSTEM.md (PART 2, `ManaCost` used by
`ActivatedAbility`/casting), docs/implementation-state/Done_Backend.md "Mana cost model".

The `Card.mana_cost` dict (`models/card.py`) flattens a cost to a plain
per-color pip tally and loses *how* a pip can be paid — a hybrid `{W/U}`
becomes indistinguishable from a plain `{W}`, a Phyrexian `{W/P}` loses
that it can be paid with life, and generic `{2}` is dropped entirely.
That is fine for the "how many colored pips" displays the frontend does
today, but the game engine has to know the *actual legal ways* to pay a
cost before it can decide whether a `ManaPool` can afford a spell.

This module models a cost faithfully as an ordered list of
`ManaSymbol`s parsed from a Scryfall mana-cost string (e.g.
``"{2}{W}{U/B}{G/P}"``). Each symbol knows the concrete payment
*options* it offers; `ManaPool.can_pay`/`pay` (models/mana_pool.py)
consume that to solve payment, including hybrid choice and Phyrexian
life payment.
"""

from __future__ import annotations

import re
from typing import Any, Optional

#: The five colors plus generic colorless mana, as single-letter symbols.
_COLORS: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})
#: The key a reduction uses for colourless mana ({C}, RULE 107.4c).
COLORLESS_SYMBOL = "C"

#: Regex capturing the contents of each ``{...}`` token in a mana string.
_TOKEN_RE = re.compile(r"\{([^}]+)\}")

# Symbol kinds.
GENERIC = "generic"        # {2} — pay N mana of any type
VARIABLE = "variable"      # {X} — chosen when cast; 0 until set
COLOR = "color"            # {W} — pay 1 of that color
COLORLESS = "colorless"    # {C} — pay 1 colorless specifically
HYBRID = "hybrid"          # {W/U} — pay 1 of either color
MONO_HYBRID = "mono_hybrid"  # {2/W} — pay N generic OR 1 of that color
PHYREXIAN = "phyrexian"    # {W/P} — pay 1 of that color OR 2 life


class ManaSymbol:
    """A single symbol within a mana cost, and the ways it can be paid.

    A *payment option* is a ``(color, generic, life)`` tuple: pay one
    mana of ``color`` (or ``None`` for no colored-mana spend), plus
    ``generic`` additional generic mana, plus ``life`` life. Exactly the
    combinations a payer may legally choose between for this symbol.
    """

    __slots__ = ("kind", "color", "amount")

    def __init__(self, kind: str, color: Optional[str] = None, amount: int = 0) -> None:
        self.kind = kind
        self.color = color
        self.amount = amount

    @property
    def cmc(self) -> int:
        """This symbol's contribution to the mana value (RULE 202.3)."""
        if self.kind in (GENERIC, MONO_HYBRID):
            return self.amount
        if self.kind == VARIABLE:
            return 0
        return 1  # color, colorless, hybrid, phyrexian each count as 1

    @property
    def colors(self) -> set[str]:
        """Colors this symbol can contribute to a color identity.

        Hybrid symbols store both halves as ``"W/U"``; both count.
        """
        if not self.color:
            return set()
        return {half for half in self.color.split("/") if half in _COLORS}

    def payment_options(self) -> list[tuple[Optional[str], int, int]]:
        """Legal ``(color, generic, life)`` ways to pay this symbol.

        Generic/variable symbols return ``[]`` — they are not paid by a
        single fixed choice but as a lump of "any N mana", handled by the
        payer after the constrained symbols are assigned.
        """
        if self.kind == COLOR:
            return [(self.color, 0, 0)]
        if self.kind == COLORLESS:
            return [("C", 0, 0)]
        if self.kind == HYBRID:
            # color holds "W/U"; either half pays it.
            return [(half, 0, 0) for half in self.color.split("/")]
        if self.kind == MONO_HYBRID:
            return [(self.color, 0, 0), (None, self.amount, 0)]
        if self.kind == PHYREXIAN:
            return [(self.color, 0, 0), (None, 0, 2)]
        return []  # generic / variable

    def __repr__(self) -> str:
        return f"ManaSymbol(kind={self.kind!r}, color={self.color!r}, amount={self.amount!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ManaSymbol):
            return NotImplemented
        return (self.kind, self.color, self.amount) == (other.kind, other.color, other.amount)


class ManaCost:
    """An ordered cost, faithfully preserving hybrid/Phyrexian/generic.

    Build from a Scryfall mana-cost string with :meth:`parse`. The empty
    string (lands, most tokens) parses to a free cost (``is_free``).
    """

    def __init__(self, symbols: Optional[list[ManaSymbol]] = None, raw: str = "") -> None:
        self.symbols: list[ManaSymbol] = list(symbols) if symbols else []
        self.raw = raw

    @classmethod
    def from_card(cls, card: Any) -> "ManaCost":
        """The cost of a card, from its raw ``mana_cost_string``.

        Falls back to reconstructing a plain cost from the card's lossy
        per-color pip tally (``mana_cost``) plus its mana value
        (``converted_mana_cost``) when no raw string is stored — e.g. a
        row cached before ``mana_cost_string`` existed. Without this, an
        empty raw string is indistinguishable from a genuinely free cost,
        so such a card would be castable for *no mana* (the Sol Ring bug).

        The reconstruction can't recover hybrid/Phyrexian nuance (that was
        never in the flat dict), but it gets the total and colors right
        for plain costs, so the card correctly costs *something*. Freshly
        resolved cards carry the exact ``mana_cost_string`` and skip this.
        """
        raw = getattr(card, "mana_cost_string", "") or ""
        if raw:
            return cls.parse(raw)

        counts = getattr(card, "mana_cost", None) or {}
        pip_types = ("W", "U", "B", "R", "G", "C")
        colored_total = sum(counts.get(pip, 0) for pip in pip_types)
        generic = max(0, int(getattr(card, "converted_mana_cost", 0) or 0) - colored_total)

        parts: list[str] = []
        if generic:
            parts.append(f"{{{generic}}}")
        for pip in pip_types:
            parts.extend([f"{{{pip}}}"] * counts.get(pip, 0))
        return cls.parse("".join(parts))

    @classmethod
    def parse(cls, mana_cost: str) -> "ManaCost":
        """Parse a Scryfall cost string like ``"{2}{W}{U/B}{G/P}"``.

        Unknown/unsupported tokens (e.g. ``{S}`` snow) are treated as a
        single generic pip so the total mana value stays sane rather than
        raising — this engine doesn't model those payment types yet.
        """
        symbols: list[ManaSymbol] = []
        for token in _TOKEN_RE.findall(mana_cost or ""):
            symbols.append(cls._parse_token(token))
        return cls(symbols, raw=mana_cost or "")

    @staticmethod
    def _parse_token(token: str) -> ManaSymbol:
        token = token.strip().upper()

        # MB2 release notes: {D} is an additional land-drop cost, not mana.
        if token == "D":
            return ManaSymbol(GENERIC, amount=0)
        if token.isdigit():
            return ManaSymbol(GENERIC, amount=int(token))
        if token in {"X", "Y", "Z"}:
            return ManaSymbol(VARIABLE)
        if token in _COLORS:
            return ManaSymbol(COLOR, color=token)
        if token == "C":
            return ManaSymbol(COLORLESS)

        if "/" in token:
            parts = token.split("/")
            if "P" in parts:
                # Phyrexian: the other half is the payable color.
                color = next((p for p in parts if p != "P"), None)
                if color in _COLORS:
                    return ManaSymbol(PHYREXIAN, color=color)
            elif any(p.isdigit() for p in parts):
                # Monocolored hybrid, e.g. {2/W}.
                amount = int(next(p for p in parts if p.isdigit()))
                color = next((p for p in parts if p in _COLORS), None)
                if color is not None:
                    return ManaSymbol(MONO_HYBRID, color=color, amount=amount)
            elif all(p in _COLORS for p in parts):
                return ManaSymbol(HYBRID, color="/".join(parts))

        # Unknown symbol (snow {S}, {C/W} oddities, etc.): count as one
        # generic pip so mana value is preserved.
        return ManaSymbol(GENERIC, amount=1)

    @property
    def converted_mana_cost(self) -> int:
        """Total mana value (RULE 202.3). {X} counts as 0."""
        return sum(s.cmc for s in self.symbols)

    @property
    def color_identity(self) -> set[str]:
        """Colors appearing anywhere in the cost (hybrid halves included)."""
        identity: set[str] = set()
        for symbol in self.symbols:
            identity |= symbol.colors
        return identity

    @property
    def is_free(self) -> bool:
        """A cost with no symbols at all (e.g. a land's ``""``)."""
        return not self.symbols

    @property
    def has_variable(self) -> bool:
        """Whether this cost contains an unset ``{X}`` (RULE 107.3c)."""
        return any(s.kind == VARIABLE for s in self.symbols)

    @property
    def resolved_value(self) -> int:
        """This cost's real mana value once any ``{X}`` is resolved (RULE
        202.3b: on the stack/battlefield, X *is* the chosen value — unlike
        `converted_mana_cost`, which deliberately keeps reporting 0 for an
        unresolved ``{X}`` per the printed-cost model `ManaSymbol.cmc` uses).
        Equal to `converted_mana_cost` for a cost with no ``{X}``, or one
        that hasn't been through `with_x` yet. "How much mana was actually
        spent" trackers (`GameObject.mana_spent_to_cast`) want this, not
        the static `converted_mana_cost`.
        """
        return self.converted_mana_cost + sum(
            s.amount for s in self.symbols if s.kind == VARIABLE
        )

    def with_x(self, x: int) -> "ManaCost":
        """A copy with every ``{X}`` symbol resolved to the announced value.

        RULE 601.2b: a player announces X when casting a spell with {X} in
        its cost, before paying. `ManaSymbol.cmc` still reports 0 for a
        `VARIABLE` symbol regardless (RULE 202.3b only counts the chosen
        value on the stack/battlefield, not in this static cost model), but
        `ManaPool` sums `amount` when solving payment, so this is enough to
        make X actually cost something.
        """
        if x < 0:
            raise ValueError("X must be >= 0")
        resolved = [
            ManaSymbol(s.kind, s.color, x) if s.kind == VARIABLE else s
            for s in self.symbols
        ]
        return ManaCost(resolved, raw=self.raw)

    def with_x_colored(self, x: int, color: str) -> "ManaCost":
        """A copy with every ``{X}`` symbol resolved to ``x`` pips of
        ``color`` specifically, instead of ``x`` generic (RULE 605.3a
        "Spend only `<color>` mana on X." — Drain Life, MEC-43).

        Unlike `with_x` (which keeps the resolved symbol ``VARIABLE``-kind,
        so `mana_pool.ManaPool._find_payment` still pools it with ordinary
        generic mana — any color pays it), this replaces the symbol with
        ``x`` separate `COLOR`-kind pips. Those are ``constrained`` symbols
        to that same solver, so the existing colored-pip backtracking
        machinery enforces the restriction for free — no `ManaPool` changes
        needed. The printed cost's own non-``{X}`` pips (Drain Life's
        ``{1}{B}``) are untouched, so only the *X* portion is actually
        colour-locked, not the whole cost (unlike `costs.ActivationCost.
        spend_only_chosen_color`, which locks an activated ability's entire
        cost — a spell-level, X-only sibling of that shape).

        Simplification: the result reports `has_variable` as ``False``
        (no `VARIABLE`-kind symbol survives), so a *mana source* restricted
        to "spend only on a spell with `{X}` in its cost" (the
        ``contains_x`` `mana_abilities` restriction kind) would no longer
        recognize this cost as containing one. No cached card combines that
        source-side restriction with a spell printing this clause, so this
        is accepted rather than threading a second "was there ever an X"
        marker through `ManaCost` for a case nothing exercises.
        """
        if x < 0:
            raise ValueError("X must be >= 0")
        resolved = []
        for s in self.symbols:
            if s.kind == VARIABLE:
                resolved.extend(ManaSymbol(COLOR, color, 1) for _ in range(x))
            else:
                resolved.append(s)
        return ManaCost(resolved, raw=self.raw)

    def reduce_generic(self, amount: int) -> "ManaCost":
        """A copy with generic mana lowered by ``amount`` (floored at 0).

        Cost reductions like "this spell costs {2} less" reduce the *generic* part of the total cost
        (RULE 601.2f): printed generic pips first, then the mana an announced ``{X}`` became (RULE 107.3f,
        a ``VARIABLE`` symbol whose ``amount`` `with_x` set; an unannounced one carries 0 and absorbs
        nothing). Coloured/hybrid/Phyrexian pips and X mana spent only on one colour (`with_x_colored`
        replaces the symbol by coloured pips) are untouched. ``amount <= 0`` returns an equivalent copy.
        """
        if amount <= 0:
            return ManaCost(list(self.symbols), raw=self.raw)
        remaining = amount
        reduced: list[ManaSymbol] = []
        for symbol in self.symbols:
            if remaining > 0 and symbol.kind in (GENERIC, VARIABLE):
                take = min(remaining, symbol.amount)
                remaining -= take
                if symbol.kind == VARIABLE:
                    # Keep the symbol even at 0 so `has_variable` still reports the X cost.
                    reduced.append(ManaSymbol(VARIABLE, amount=symbol.amount - take))
                elif symbol.amount - take > 0:
                    reduced.append(ManaSymbol(GENERIC, amount=symbol.amount - take))
            else:
                reduced.append(symbol)
        return ManaCost(reduced, raw=ManaCost(reduced).render())

    def reduce_colored(self, color: str, amount: int) -> "ManaCost":
        """Remove up to ``amount`` exact pips of one color from this cost.

        A reduction written ``{U}{U}{U}`` removes blue symbols only. Hybrid,
        Phyrexian and generic symbols retain their payment choices.
        """
        if color not in _COLORS or amount <= 0:
            return ManaCost(list(self.symbols), raw=self.raw)
        remaining = amount
        reduced: list[ManaSymbol] = []
        for symbol in self.symbols:
            if remaining and symbol.kind == COLOR and symbol.color == color:
                remaining -= 1
            else:
                reduced.append(symbol)
        return ManaCost(reduced, raw=ManaCost(reduced).render())

    def symbol_count(self, color: str) -> int:
        """How many mana symbols of this cost are of ``color`` ("for each black mana symbol in its mana cost", RULE 202.1):
        a coloured, hybrid or Phyrexian symbol counts once for each colour it names, so ``{B/G}`` is a black symbol and a
        green one. Generic, colourless, snow and variable symbols are of no colour."""
        return sum(1 for symbol in self.symbols if symbol.kind in (COLOR, HYBRID, PHYREXIAN) and color in symbol.colors)

    def reduce_mana_of_type(self, color: str, amount: int) -> "ManaCost":
        """A reduction by ``amount`` mana of one type, the default reading of "costs {U} less" (RULE 118.7b/c/d).

        The pips of that colour (``"C"``: the colourless ones) come off first (RULE 118.7); whatever the cost has fewer of
        than ``amount`` (none at all included, RULE 118.7b) reduces the generic component by the difference (RULE 118.7c,
        118.7d), an announced {X} counted as generic (RULE 107.3f). Only "This effect reduces only the amount of colored
        mana you pay" (Morophon) keeps `reduce_colored`'s colour-only reading."""
        if amount <= 0:
            return ManaCost(list(self.symbols), raw=self.raw)
        if color == COLORLESS_SYMBOL:
            remaining, kept = amount, []
            for symbol in self.symbols:
                if remaining and symbol.kind == COLORLESS:
                    remaining -= 1
                else:
                    kept.append(symbol)
            removed = amount - remaining
            reduced = ManaCost(kept, raw=ManaCost(kept).render())
        else:
            reduced = self.reduce_colored(color, amount)
            removed = len(self.symbols) - len(reduced.symbols)
        return reduced.reduce_generic(amount - removed)

    def with_phyrexian_pips(self, color: str, amount: int) -> "ManaCost":
        """Turn up to ``amount`` plain ``{<color>}`` pips into ``{<color>/P}`` — pay that mana *or* 2 life
        (RULE 107.4f). The cost a "you may pay 2 life instead of {G}" permission (Defiler of Vigor) leaves
        the payer, so the existing Phyrexian payment path does the rest."""
        if color not in _COLORS or amount <= 0:
            return ManaCost(list(self.symbols), raw=self.raw)
        remaining = amount
        converted: list[ManaSymbol] = []
        for symbol in self.symbols:
            if remaining and symbol.kind == COLOR and symbol.color == color:
                converted.append(ManaSymbol(PHYREXIAN, color))
                remaining -= 1
            else:
                converted.append(symbol)
        return ManaCost(converted, raw=ManaCost(converted).render())

    def increase_generic(self, amount: int) -> "ManaCost":
        """A copy with ``amount`` generic mana added (a "cost {N} more" tax).

        Merges into an existing generic symbol so the cost keeps one ``{N}``.
        """
        if amount <= 0:
            return ManaCost(list(self.symbols), raw=self.raw)
        symbols = [
            ManaSymbol(GENERIC, amount=s.amount + amount) if s.kind == GENERIC else s
            for s in self.symbols
        ]
        if not any(s.kind == GENERIC for s in self.symbols):
            symbols.insert(0, ManaSymbol(GENERIC, amount=amount))
        return ManaCost(symbols, raw=ManaCost(symbols).render())

    def add(self, other: "ManaCost") -> "ManaCost":
        """A copy with ``other``'s symbols appended (RULE 601.2f-style stacking).

        Unlike `increase_generic`, this concatenates the full symbol list —
        including colored/hybrid/Phyrexian pips, not just generic ones — so
        it composes a printed cost with an independent additional cost (e.g.
        Kicker, Buyback) that may carry its own colors. `ManaPool.can_pay`/
        `pay` iterate every symbol regardless of which cost it came from, so
        no merging beyond concatenation is needed.
        """
        symbols = list(self.symbols) + list(other.symbols)
        return ManaCost(symbols, raw=ManaCost(symbols).render())

    def render(self) -> str:
        """Reconstruct a Scryfall-style ``{…}`` cost string from the symbols."""
        parts: list[str] = []
        for s in self.symbols:
            if s.kind == GENERIC:
                parts.append(f"{{{s.amount}}}")
            elif s.kind == VARIABLE:
                parts.append("{X}")
            elif s.kind == COLORLESS:
                parts.append("{C}")
            elif s.kind == MONO_HYBRID:
                parts.append(f"{{{s.amount}/{s.color}}}")
            elif s.kind == PHYREXIAN:
                parts.append(f"{{{s.color}/P}}")
            else:  # COLOR, HYBRID ("W/U")
                parts.append(f"{{{s.color}}}")
        return "".join(parts)

    def __repr__(self) -> str:
        return f"ManaCost({self.raw!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ManaCost):
            return NotImplemented
        return self.symbols == other.symbols

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw": self.raw,
            "converted_mana_cost": self.converted_mana_cost,
            "color_identity": sorted(self.color_identity),
        }
