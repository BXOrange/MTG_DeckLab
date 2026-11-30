"""Standing counter-placement modifiers over an open recipient phrase (PAR-294).

"If 1 or more `<kind>` counters would be put on `<recipient>`, that many plus 1 / twice that many / that many minus 1
`<kind>` counters are put on it instead" and the opponent form "if an opponent would put 1 or more counters on a permanent
or player, they put half that many of each of those kinds of counters ... instead, rounded down" are replacement effects
on the counter event (RULE 614.1, 616.1, 122.6). `replacements.py` owns the closed vocabulary (Hardened Scales, Doubling
Season, ...); this module is the open grammar behind it: the recipient slot is ``~`` or an article plus a
`parse_object_phrase` noun phrase naming a controller ("an army, goblin, or orc you control"), and the answer is a
`double_counters` spec with ``recipient_filter`` / ``self_only`` / ``plus`` / ``minus`` / ``half``. Anything the slots
do not fully parse returns ``None`` (fail-closed). Pure -- no ``game/`` imports (parser security boundary).
"""

from __future__ import annotations

import re
from typing import Any, Optional

from ..spec import EffectSpec
from .characteristic_phrase import parse_object_phrase

_KIND = r"(?:\+1/\+1|-1/-1)"

_COUNTER_MODIFIER_RE = re.compile(
    rf"if 1 or more (?P<kind>{_KIND} |)counters would be put on (?P<who>~|an? [a-z, ]+? you control), "
    rf"(?:that many plus (?P<plus>\d+) (?P=kind)counters"
    rf"|that many (?P<kind_minus>{_KIND}) counters minus (?P<minus>\d+)"
    rf"|(?P<twice>twice that many) (?:of each of those kinds of |(?P=kind))counters"
    rf") are put on (?:it|that (?:creature|permanent))(?: instead)",
    re.IGNORECASE,
)

#: "an opponent would put 1 or more counters on a permanent or player, they put half that many of each of those kinds
#: of counters on that permanent or player instead, rounded down" (Halving Season, Vorinclex, Monstrous Raider).
_HALVE_OPPONENT_COUNTERS_RE = re.compile(
    r"if an opponent would put 1 or more counters on a permanent or player, they put half that many of each of those "
    r"kinds of counters on that permanent or player instead, rounded down",
    re.IGNORECASE,
)


def _recipient_params(who: str) -> Optional[dict[str, Any]]:
    """``~`` -> the host itself; "an army, goblin, or orc you control" -> an object filter scoped to the controller."""
    if who == "~":
        return {"self_only": True}
    parsed = parse_object_phrase(who.split(" ", 1)[1])
    if parsed is None:
        return None
    filt, controller = parsed
    if controller != "you" or not filt:
        return None
    return {"recipient_filter": filt}


def counter_modifier_specs(text: str) -> Optional[list[EffectSpec]]:
    """Specs for a standing counter-placement modifier line (final period already stripped), else ``None``."""
    if _HALVE_OPPONENT_COUNTERS_RE.fullmatch(text):
        return [EffectSpec("double_counters", {"opponent_effects_only": True, "half": "down"})]
    m = _COUNTER_MODIFIER_RE.fullmatch(text)
    if m is None:
        return None
    recipient = _recipient_params(m.group("who").lower())
    if recipient is None:
        return None
    params: dict[str, Any] = dict(recipient)
    kind = (m.group("kind") or m.group("kind_minus") or "").strip()
    if kind:
        params["kind"] = kind
    if m.group("plus"):
        params["plus"] = int(m.group("plus"))
    elif m.group("minus"):
        params["minus"] = int(m.group("minus"))
    # "twice that many" keeps the engine's default multiplier of 2.
    return [EffectSpec("double_counters", params)]


#: "if damage would be dealt to you / ~, put that many `<kind>` counters on ~ / it instead" and Soul-Scar Mage's
#: "if a source you control would deal noncombat damage to a creature an opponent controls, put that many -1/-1
#: counters on that creature instead": the damage becomes counters (RULE 614.1a).
_DAMAGE_TO_COUNTERS_RE = re.compile(
    rf"if (?:damage would be dealt to (?P<to>you|~), put that many (?P<kind>[a-z]+|{_KIND}) counters on (?P<host>~|it)"
    rf"|a source you control would deal noncombat damage to a creature an opponent controls, put that many "
    rf"(?P<kind_foe>{_KIND}) counters on that creature) instead",
    re.IGNORECASE,
)


def damage_to_counters_specs(text: str) -> Optional[list[EffectSpec]]:
    """Specs for a damage-becomes-counters replacement line (final period already stripped), else ``None``."""
    m = _DAMAGE_TO_COUNTERS_RE.fullmatch(text)
    if m is None:
        return None
    if m.group("kind_foe"):
        return [EffectSpec("damage_to_counters", {
            "to": "opponent_creature", "kind": m.group("kind_foe"), "counters_on": "recipient",
            "your_sources_only": True, "noncombat_only": True,
        })]
    return [EffectSpec("damage_to_counters", {
        "to": "you" if m.group("to") == "you" else "self", "kind": m.group("kind").lower(), "counters_on": "host",
    })]
