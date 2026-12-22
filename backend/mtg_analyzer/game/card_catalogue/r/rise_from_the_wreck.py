from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _rise_from_the_wreck() -> list[AbilitySpec]:
    """Return up to one target creature card, up to one target Mount card, up to one target Vehicle card, and up to
    one target creature card with no abilities from your graveyard to your hand.

    MEC-197. Four independent "up to one" targets (the `reconstruct_history.py` shape: one optional return per
    target). The Mount is a creature-card target narrowed to the Mount subtype, the Vehicle an artifact-card target
    narrowed to Vehicle, and the last a creature card whose ``no_abilities`` filter reads the card as it sits in the
    graveyard (RULE 113, 613.1f).
    """
    def pick(kind: str, **narrow) -> EffectSpec:
        return EffectSpec("return_from_graveyard", {
            "target_kind": f"graveyard_{kind}", "destination": "hand", "optional": True, **narrow,
        })

    return [AbilitySpec("spell_effect", [
        pick("creature"),
        pick("creature", subtype="Mount"),
        pick("artifact", subtype="Vehicle"),
        pick("creature", creature_filter={"no_abilities": True}),
    ])]


register("Rise from the Wreck", _rise_from_the_wreck)
