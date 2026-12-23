from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "second from the top" (RULE 401.7: one card stays above it).
_SECOND_FROM_TOP = 2


def _commit() -> list[AbilitySpec]:
    """Commit: Put target spell or nonland permanent into its owner's library second from the top.
    Memory (Aftermath): Each player shuffles their hand and graveyard into their library, then draws seven cards.

    PAR-353 batch 7. Registered under the front half's name (the registry's "//" fallback, as for Sink into Stupor);
    Memory is the parser's own `MODELED` back half. The put is `return_to_library` at depth 2 over the shared
    ``spell_or_nonland_permanent`` target kind: a permanent moves from the battlefield, a spell is pulled off the stack
    without resolving and without being countered (rulings 2017-04-18: it works against "can't be countered"; a copy or
    token put into a library ceases to exist), and a library with fewer than two cards takes it as its only card.
    """
    return [AbilitySpec("spell_effect", [EffectSpec("return_to_library", {
        "target_kind": "spell_or_nonland_permanent", "position": "top", "depth": _SECOND_FROM_TOP})])]


register("Commit // Memory", _commit)
