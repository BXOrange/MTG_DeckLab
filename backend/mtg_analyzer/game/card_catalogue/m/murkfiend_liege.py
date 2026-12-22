from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "green and/or blue": a creature of at least one of the two colours (RULE 105.2).
_GREEN_OR_BLUE = ["G", "U"]


def _anthem(color: str, text: str) -> AbilitySpec:
    return AbilitySpec(
        "static",
        [EffectSpec("anthem", {"power": 1, "toughness": 1, "affects": {
            "zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "not_reference": True, "color": color}}})],
        raw_text=text,
    )


def _murkfiend_liege() -> list[AbilitySpec]:
    """Other green creatures you control get +1/+1.
    Other blue creatures you control get +1/+1.
    Untap all green and/or blue creatures you control during each other player's untap step.

    -- PAR-353. The two anthems are the parser's own specs. The untap is Seedborn Muse / Quest for Renewal's
    `untap_each_untap_step` (RULE 502.3: read by every other player's untap step) over the controller's creatures
    that are green or blue (``color_any``, RULE 105.2: a green-and-blue creature qualifies once; Murkfiend itself is
    both), the colours read live at each untap step.
    """
    return [
        _anthem("G", "other green creatures you control get +1/+1."),
        _anthem("U", "other blue creatures you control get +1/+1."),
        AbilitySpec(
            "static",
            [EffectSpec("untap_each_untap_step", {"affects": {
                "zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "color_any": _GREEN_OR_BLUE}}})],
            raw_text="untap all green and/or blue creatures you control during each other player's untap step.",
        ),
    ]


register('Murkfiend Liege', _murkfiend_liege)
