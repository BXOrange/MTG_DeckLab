"""Standing damage multipliers and bonuses over an open source phrase (PAR-294).

"If `<source>` would deal [combat|noncombat] damage to `<recipient>`, it deals double that damage / that much damage plus N
[to that `<recipient>`] instead" is a replacement effect on the damage event (RULE 614.1, 616.1). `replacements.py` owns
the closed vocabulary (Furnace of Rath, Torbran, ...); this module is the open grammar behind it: the source slot is a
host word or a `parse_object_phrase` noun phrase ("another red source you control", "a giant source you control", "a
creature you control that entered this turn"), the recipient slot a small closed set, and the answer a `double_damage` /
`additional_damage` replacement spec (`game/effects/replacements.py`). Anything the slots do not fully parse returns
``None`` (fail-closed). Pure -- no ``game/`` imports (parser security boundary).
"""

from __future__ import annotations

import re
from typing import Any, Optional

from ..spec import EffectSpec
from .characteristic_phrase import parse_object_phrase

#: Recipient phrase -> the recipient-scope params both replacement effects share (RULE 615.1 "dealt to").
_RECIPIENTS: dict[str, dict[str, Any]] = {
    "a permanent or player": {},
    "an opponent or a permanent an opponent controls": {"to_opponent_only": True},
    "an opponent": {"to_opponent_only": True, "players_only": True},
    "a player": {"players_only": True},
}
#: The optional "to that `<recipient>`" tail repeats the recipient slot; it never changes the amount's recipient.
_TAIL_WORDS = ("permanent or player", "player or permanent", "player", "permanent")

_DAMAGE_MODIFIER_RE = re.compile(
    r"if (?P<source>.+?) would deal (?P<combat>combat |noncombat )?damage(?: to (?P<recipient>.+?))?, "
    r"(?:it|that source) deals (?:(?P<mult>double that damage|twice that much damage)"
    r"|that much damage plus (?P<plus>\d+))"
    rf"(?: to that (?:{'|'.join(_TAIL_WORDS)}))? instead",
    re.IGNORECASE,
)

#: The singular source noun phrase's head word, to be pluralised for `parse_object_phrase` (which reads plural heads).
_SINGULAR_HEAD_RE = re.compile(r"^(?P<lead>(?:(?:a|an) )?)(?P<head>[a-z]+(?: [a-z]+)*?)(?P<tail>(?: you control)?(?: with .+| that .+)?)$")


def _pluralise_source(text: str) -> Optional[str]:
    """"red source you control" -> "red sources you control" (the noun just before the controller/qualifier tail)."""
    m = _SINGULAR_HEAD_RE.match(text)
    if m is None:
        return None
    head = m.group("head")
    tail = m.group("tail").replace(" on it", " on them")
    if head.endswith("y"):
        return None  # no real card needs the "-ies" plural; fail closed rather than guess
    return f"{head}s{tail}"


def _source_params(text: str) -> Optional[dict[str, Any]]:
    """The source slot -> scope params (``your_sources_only`` / ``exclude_self`` / ``self_only`` / ``source_filter``)."""
    text = text.strip()
    if text == "~":
        return {"self_only": True}
    if text == "enchanted creature":
        return {"attached_only": True}
    params: dict[str, Any] = {}
    if text.startswith("another "):
        params["exclude_self"] = True
        text = text[len("another "):]
    elif text.startswith(("a ", "an ")):
        text = text.split(" ", 1)[1]
    else:
        return None
    plural = _pluralise_source(text)
    if plural is None:
        return None
    parsed = parse_object_phrase(plural, plural=True)
    if parsed is None:
        return None
    filt, controller = parsed
    if controller == "you":
        params["your_sources_only"] = True
    elif controller is not None:
        return None
    if filt:
        params["source_filter"] = filt
    return params


def damage_modifier_specs(text: str) -> Optional[list[EffectSpec]]:
    """Specs for a standing damage multiplier/bonus line (final period already stripped), else ``None``."""
    m = _DAMAGE_MODIFIER_RE.fullmatch(text)
    if m is None:
        return None
    # No recipient named ("if a creature you control that entered this turn would deal damage") means any recipient.
    recipient = _RECIPIENTS["a permanent or player"] if m.group("recipient") is None else _RECIPIENTS.get(m.group("recipient").lower())
    source = _source_params(m.group("source").lower())
    if recipient is None or source is None:
        return None
    params: dict[str, Any] = {**source, **recipient}
    combat = (m.group("combat") or "").strip().lower()
    if combat == "combat":
        params["combat_only"] = True
    elif combat == "noncombat":
        params["noncombat_only"] = True
    if m.group("mult"):
        # "twice that much" / "double that damage" are the same RULE 616.1 doubling.
        return [EffectSpec("double_damage", params)]
    return [EffectSpec("additional_damage", {**params, "amount": int(m.group("plus"))})]
