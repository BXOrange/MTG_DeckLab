"""Standing damage multipliers and bonuses over an open source phrase (PAR-294).

"If `<source>` would deal [combat|noncombat] damage to `<recipient>`, it deals double that damage / that much damage plus N
[to that `<recipient>`] instead" is a replacement effect on the damage event (RULE 614.1, 616.1). `replacements.py` owns
the closed vocabulary (Furnace of Rath, Torbran, ...); this module is the open grammar behind it: the source slot is a
host word or a `parse_object_phrase` noun phrase ("another red source you control", "a giant source you control", "a
creature you control that entered this turn"), the recipient slot a small closed set, and the answer a `double_damage` /
`additional_damage` / `reduce_damage` replacement spec (`game/effects/replacements.py`; the reduction answers are "that
much damage minus N", "half that damage, rounded down" and "<N> or more damage ... deals <M> damage instead"). Anything the slots do not fully parse returns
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
    "you": {"recipient_scope": "you"},
    "~": {"recipient_scope": "self"},
    "enchanted player": {"recipient_scope": "enchanted_player"},
    "a creature you control": {"recipient_scope": "your_creature"},
    "equipped creature": {"recipient_scope": "equipped"},
    "a creature": {"recipient_scope": "any_creature"},
}
#: The optional "to <that recipient>" tail repeats the recipient slot; it never changes the amount's recipient. Each
#: recipient names the tails it may repeat itself with (an unrelated tail fails the whole clause).
_GENERIC_TAILS = frozenset({"that permanent or player", "that player or permanent", "that player", "that permanent"})
_RECIPIENT_TAILS: dict[str, frozenset[str]] = {
    "you": frozenset({"you"}),
    "~": frozenset({"~"}),
    "enchanted player": frozenset({"that player"}),
    "a creature you control": frozenset({"that creature"}),
    "equipped creature": frozenset({"equipped creature"}),
    "a creature": frozenset({"that creature"}),
}

_DAMAGE_MODIFIER_RE = re.compile(
    r"if (?P<source>.+?) would deal (?:(?P<min>\d+) or more |(?P<combat>combat |noncombat )?)damage(?: to (?P<recipient>.+?))?(?P<turn> this turn)?, "
    r"(?:it|that source) deals (?:(?P<mult>double that damage|twice that much damage)"
    r"|(?P<half>half that damage, rounded down)"
    r"|that much damage (?P<op>plus|minus) (?P<n>\d+)"
    r"|(?P<cap>\d+) damage)"
    r"(?:,? to (?P<tail>that [a-z ]+|you|~|equipped creature))? instead",
    re.IGNORECASE,
)

#: The singular source noun phrase's head word, to be pluralised for `parse_object_phrase` (which reads plural heads).
#: "double all damage that <sources> you control would deal" (Absorbing Man and Titania): the same RULE 616.1 doubling.
_DOUBLE_ALL_RE = re.compile(r"double all damage that (?P<source>[a-z ]+?)s (?P<ctrl>you control )?would deal", re.IGNORECASE)
#: Plated Pegasus: "if a spell would deal damage to <recipient>, prevent N damage that spell would deal to that <...>".
_PREVENT_N_RE = re.compile(
    r"if a spell would deal damage to a permanent or player, prevent (?P<n>\d+) damage that spell would deal to "
    r"that permanent or player", re.IGNORECASE)

_SINGULAR_HEAD_RE = re.compile(r"^(?P<lead>(?:(?:a|an) )?)(?P<head>[a-z]+(?: [a-z]+)*?)(?P<tail>(?: you control)?(?: with .+| that .+)?)$")


_SPELL_SOURCE_RE = re.compile(
    r"(?P<art>a|an) (?P<pre>(?:[a-z]+ )?)instant or sorcery spell(?P<ctrl> you control)?")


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
    """The source slot -> scope params (``your_sources_only`` / ``excludes_source`` / ``self_only`` / ``source_filter``)."""
    text = text.strip()
    if text == "~":
        return {"self_only": True}
    if text == "any source":
        return {}
    # "a red instant or sorcery spell you control" (Fire Servant): a spell dealer (RULE 609.7a) narrowed by the rest.
    spell_m = _SPELL_SOURCE_RE.fullmatch(text)
    if spell_m is not None:
        narrowed = _source_params(f"{spell_m.group('art')} {spell_m.group('pre')}source{spell_m.group('ctrl') or ''}")
        return None if narrowed is None else {**narrowed, "is_spell": True}
    if text in ("enchanted creature", "equipped creature"):
        return {"attached_only": True}
    if text in ("a spell", "an instant or sorcery source"):
        return {"is_spell": True}  # RULE 609.7a: a resolving instant or sorcery is the dealer
    params: dict[str, Any] = {}
    if text.startswith("another "):
        params["excludes_source"] = True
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


def damage_modifier_specs(text: str, *, this_turn: bool = False) -> Optional[list[EffectSpec]]:
    """Specs for a damage multiplier/bonus line (final period already stripped), else ``None``.

    A standing line (``this_turn`` False) is a static replacement; "... this turn" is a resolving effect that parks the
    same replacement on its controller until end of turn (RULE 614.1a, 611.2b), the two never sharing a sentence."""
    specs = _damage_modifier_specs(text, this_turn)
    if specs is None or not this_turn:
        return specs
    return [EffectSpec(THIS_TURN_EFFECT, {"replacement": s.type, "params": dict(s.params)}) for s in specs]


#: The resolving effect that parks a damage replacement until end of turn (`game/effects/die_replacements.py`).
THIS_TURN_EFFECT = "damage_replacement_this_turn"


def _damage_modifier_specs(text: str, this_turn: bool) -> Optional[list[EffectSpec]]:
    if not this_turn:
        extra = _standing_forms(text)
        if extra is not None:
            return extra
    m = _DAMAGE_MODIFIER_RE.fullmatch(text)
    if m is None or bool(m.group("turn")) != this_turn:
        return None
    # No recipient named ("if a creature you control that entered this turn would deal damage") means any recipient.
    recipient_text = None if m.group("recipient") is None else m.group("recipient").lower()
    recipient = _RECIPIENTS["a permanent or player"] if recipient_text is None else _RECIPIENTS.get(recipient_text)
    source = _source_params(m.group("source").lower())
    if recipient is None or source is None:
        return None
    tail = m.group("tail")
    if tail is not None:
        allowed = _RECIPIENT_TAILS.get(recipient_text or "", _GENERIC_TAILS)
        if tail.lower() not in allowed:
            return None
    params: dict[str, Any] = {**source, **recipient}
    combat = (m.group("combat") or "").strip().lower()
    if combat == "combat":
        params["combat_only"] = True
    elif combat == "noncombat":
        params["noncombat_only"] = True
    # "<N> or more damage ... deals <M> damage instead" is the only form with a threshold, and vice versa.
    if (m.group("min") is None) != (m.group("cap") is None):
        return None
    if m.group("cap") is not None:
        return [EffectSpec("reduce_damage", {**params, "at_least": int(m.group("min")), "cap_to": int(m.group("cap"))})]
    if m.group("min") is not None:
        return None
    if m.group("half"):
        return [EffectSpec("reduce_damage", {**params, "half": True})]
    if m.group("op") == "minus":
        return [EffectSpec("reduce_damage", {**params, "minus": int(m.group("n"))})]
    if m.group("mult"):
        # "twice that much" / "double that damage" are the same RULE 616.1 doubling.
        return [EffectSpec("double_damage", params)]
    return [EffectSpec("additional_damage", {**params, "amount": int(m.group("n"))})]


def _standing_forms(text: str) -> Optional[list[EffectSpec]]:
    """The two standing phrasings that are not "it deals ... instead": "double all damage that ... would deal" and
    Plated Pegasus's "prevent N damage that spell would deal" (a `prevent_damage` shield of N on a spell dealer)."""
    m = _DOUBLE_ALL_RE.fullmatch(text)
    if m is not None:
        source = _source_params(f"a {m.group('source')}{' you control' if m.group('ctrl') else ''}")
        return None if source is None else [EffectSpec("double_damage", source)]
    m = _PREVENT_N_RE.fullmatch(text)
    if m is not None:
        # RULE 615.7: a prevention shield, not a reduction -- "damage can't be prevented" (RULE 615.12) must stop it.
        return [EffectSpec("prevent_damage", {"to": "any", "amount": int(m.group("n")),
                                              "source_filter": {"is_spell": True}})]
    return None
