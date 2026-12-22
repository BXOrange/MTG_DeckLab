from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from .._shared import destroy_exile_then_controller_reveal_creature_runtime  # noqa: F401  (registers this card's runtime effect types)


def _wild_magic_surge() -> list[AbilitySpec]:
    """Destroy target permanent an opponent controls. Its controller reveals cards from the top of their library
    until they reveal a permanent card that shares a card type with that permanent. They put that card onto the
    battlefield and the rest on the bottom of their library in a random order.

    -- PAR-353. Polymorph's primitive (`destroy_exile_then_controller_reveal_creature`, ``mode: "destroy_regenerable"`` since it has no "can't be regenerated" sentence: the dig is run by the
    destroyed permanent's controller, read before it leaves, RULE 400.7) with two existing keys given a second value:
    ``shares_type_with: "target"`` (the revealed card must share a card type with the destroyed permanent, its types
    read before the destroy, RULE 608.2h; only permanent card types count, so the hit is a permanent card) and
    ``rest_destination: "library_bottom_random"``. The reveal does not depend on the permanent actually being
    destroyed (an indestructible target still has its controller reveal), as the sentences are independent.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("destroy_exile_then_controller_reveal_creature", {
                "target_kind": "permanent_you_dont_control", "mode": "destroy_regenerable",
                "shares_type_with": "target", "rest_destination": "library_bottom_random",
            })],
            raw_text="destroy target permanent an opponent controls. its controller reveals cards from the top of "
                     "their library until they reveal a permanent card that shares a card type with that permanent. "
                     "they put that card onto the battlefield and the rest on the bottom of their library in a "
                     "random order.",
        ),
    ]


register('Wild Magic Surge', _wild_magic_surge)
