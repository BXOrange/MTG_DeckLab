"""``<effect> unless <player> has ~ deal N damage to them`` (RULE 608.2d / 118.12's "unless" punisher, PAR-296).

Dwarven Driller / Lava Blister / Molten Influence / Dwarven Scorcher / Blazing Salvo / Skullscorch: the player named
in the tail *chooses on resolution* whether the source deals them the damage (RULE 120, so it can be prevented or
redirected like any damage). If they take it the main effect does not happen; otherwise it does. Composes the
existing ``optional`` node with the chooser as the asked player, the damage as the accepted body and the main effect
as the declined (``else_effects``) body, so the pending choice is the shared snapshot/undo-safe ``composite_optional``
one and bots see it through ``legal_actions`` like every other yes/no.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from ..spec import EffectSpec

#: The chooser phrase. "its controller" / "that <permanent>'s controller" name the controller of the main effect's
#: target; "that player" names the target player of the main effect (Skullscorch).
_UNLESS_DAMAGE_RE = re.compile(
    r"^(?P<body>.+?) unless (?P<who>its controller|that (?:creature|permanent|land|artifact)'s controller|that player)"
    r" has ~ deal (?:(?P<n>\d+) damage to them|damage to them equal to (?P<power>its power))\.?$",
    re.IGNORECASE | re.S,
)

#: Target kinds whose single target has a controller who can be asked (a spell's controller included).
_CONTROLLED_TARGET_KINDS = frozenset({
    "creature", "land", "permanent", "nonland_permanent", "artifact", "enchantment", "planeswalker", "spell",
    "nonbasic_land", "attacking_creature", "blocking_creature", "tapped_creature",
})


def unless_damage_specs(
    body: str, parse: Callable[[str], Optional[list[EffectSpec]]],
) -> Optional[list[EffectSpec]]:
    """The ``optional`` node for the whole clause, or ``None`` (fail closed) when the main effect is not one targeted
    effect whose target the named player owns."""
    m = _UNLESS_DAMAGE_RE.match(body.strip())
    if m is None:
        return None
    main = parse(m.group("body"))
    if not main or len(main) != 1 or main[0].condition is not None:
        return None
    # A counterspell's target is a spell on the stack and carries no ``target_kind`` of its own (RULE 701.5).
    kind = "spell" if main[0].type == "counter" else main[0].params.get("target_kind")
    who = m.group("who").lower()
    if who == "that player":
        if kind != "player":
            return None
        chooser: object = "target"
    elif kind in _CONTROLLED_TARGET_KINDS:
        chooser = {"of": "target", "as": "controller"}
    else:
        return None
    if m.group("power"):
        # PAR-296 (Combustion Man): the damage is the source's own power as the player takes it (RULE 608.2h).
        damage = EffectSpec("damage_equal_to_power", {"target_kind": None, "recipient": "acting_player"})
    else:
        damage = EffectSpec("damage", {"amount": int(m.group("n")), "selector": "acting_player"})
    return [EffectSpec("optional", {
        "player": chooser, "acting": "chooser", "unless": True,
        "effects": [damage.to_dict()], "else_effects": [main[0].to_dict()],
    })]
