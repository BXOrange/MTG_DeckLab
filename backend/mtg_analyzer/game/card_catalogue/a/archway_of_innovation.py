from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _archway_of_innovation() -> list[AbilitySpec]:
    """{T}: Add {U}.
    {U}, {T}: The next spell you cast this turn has improvise.

    -- PAR-336. The enters-tapped clause and the mana ability are read off the oracle text by the land machinery
    (`land_tap_condition`, RULE 605), so only the second ability is authored. It is a one-shot Improvise grant
    (RULE 702.126a) on the existing next-spell record (`grant_flash_until_eot` ``next_only``, which Hardened
    Berserker-style "next spell" riders already share); ``keyword`` is the same key `grant_help_pay_to_spells` uses
    (Inspiring Statuary). The record is used up by the next cast and is not a flash permission.
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("grant_flash_until_eot", {"next_only": True, "keyword": "improvise"})],
            cost={"text": "{u}, {t}"},
            raw_text="{u}, {t}: the next spell you cast this turn has improvise.",
        ),
    ]


register("Archway of Innovation", _archway_of_innovation)
