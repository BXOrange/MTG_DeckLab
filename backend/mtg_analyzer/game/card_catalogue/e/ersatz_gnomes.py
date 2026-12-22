from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Target spell/permanent becomes colorless": the layer 5 setter with no colors, aimed at the chosen object.
_COLORLESS = {"type": "color_change", "params": {"colors": [], "set": True, "affects": "self"}}


def _ersatz_gnomes() -> list[AbilitySpec]:
    """{T}: Target spell becomes colorless.
    {T}: Target permanent becomes colorless until end of turn.

    MEC-192. Both are RULE 611.2c continuous colour changes fixed to the object chosen when the ability resolves. The
    spell one has no duration (RULE 611.2a: it lasts) and follows the spell onto the battlefield as the same
    permanent (RULE 400.7a, the ruling), ending when that permanent leaves it.
    """
    return [
        AbilitySpec("activated", [EffectSpec("grant_until", {
            "static": _COLORLESS, "duration": "rest_of_game", "target_kind": "spell"})],
            cost={"text": "{t}"}),
        AbilitySpec("activated", [EffectSpec("grant_until", {
            "static": _COLORLESS, "duration": "end_of_turn",
            "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                       "honours": ["color", "mana_value", "creature_filter"],
                                       "emit_controller": True, "attach_host": True}]}})],
            cost={"text": "{t}"}),
    ]


register("Ersatz Gnomes", _ersatz_gnomes)
