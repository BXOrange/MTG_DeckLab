from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_ALL_LANDS = {"zone": "battlefield", "of": "any", "filter": {"card_type": "land"}}
_ANY_COLOR = [{color: 1} for color in ("W", "U", "B", "R", "G")]


def _toxicrene() -> list[AbilitySpec]:
    """Reach, deathtouch
    Hypertoxic Miasma -- All lands have "{T}: Add one mana of any color" and lose all other abilities.

    MEC-197. One effect grants and removes (RULE 613.1f), so the grant must survive its own removal and every other
    ability (mana abilities included) must go: the removal is listed before the grant, and layer 6 applies same-source
    effects in that order (RULE 613.7), so the grant is the later one and stays. Reach and deathtouch are the keyword
    catalogue's, merged in automatically.
    """
    return [AbilitySpec("static", [
        EffectSpec("remove_all_abilities", {"affects": dict(_ALL_LANDS)}),
        EffectSpec("grant_mana_ability", {"affects": dict(_ALL_LANDS), "mana": [dict(o) for o in _ANY_COLOR]}),
    ], raw_text='all lands have "{t}: add 1 mana of any color" and lose all other abilities.')]


register("Toxicrene", _toxicrene)
