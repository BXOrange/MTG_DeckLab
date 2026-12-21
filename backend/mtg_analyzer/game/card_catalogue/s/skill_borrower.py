from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _skill_borrower() -> list[AbilitySpec]:
    """Play with the top card of your library revealed.
    As long as the top card of your library is an artifact or creature card, this creature has all activated abilities of that card. (If any of the abilities use that card's name, use this creature's name instead.)

    PAR-342. The reveal is the parser's own reading. The grant is `grant_borrowed_activated_ability` in
    ``top_of_library`` mode (Conspicuous Snoop's shape) with the donor type test ``source_affects["filter"]``
    ("artifact or creature card"), re-read on every pass so it follows the top card as it changes.
    """
    return [
        AbilitySpec("static", [EffectSpec("reveal_top_library", {})]),
        AbilitySpec("static", [EffectSpec("grant_borrowed_activated_ability", {
            "affects": "self", "source_mode": "top_of_library", "creature_only": False,
            "source_affects": {"filter": {"any_of": [{"card_type": "artifact"}, {"card_type": "creature"}]}},
        })]),
    ]


register("Skill Borrower", _skill_borrower)
