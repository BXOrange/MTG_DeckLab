from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _destiny_spinner() -> list[AbilitySpec]:
    """Creature and enchantment spells you control can't be countered.
    {3}{G}: Target land you control becomes an X/X Elemental creature with
    trample and haste until end of turn, where X is the number of
    enchantments you control. It's still a land.

    — MEC-43. Only the first clause is authored here (`GrantCantBeCountered
    Effect` with a two-type ``spell_filter``); the
    land-animation activated ability is the recurring "animate a
    noncreature permanent into an X/Y creature" gap `BACKLOG.md` already
    tracks as its own open item, deliberately left unbound rather than
    stubbed here.
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("grant_cant_be_countered", {"spell_filter": {"card_type_any": ["creature", "enchantment"]}})],
        ),
    ]


register("Destiny Spinner", _destiny_spinner)
