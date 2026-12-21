from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _trazyn_the_infinite() -> list[AbilitySpec]:
    """Deathtouch
    Prismatic Gallery — As long as Trazyn is on the battlefield, it has all activated abilities of all artifact cards in your graveyard.

    PAR-342. Deathtouch is the keyword catalogue's. The grant is `grant_borrowed_activated_ability` in ``group`` mode
    with a graveyard donor selector (``source_affects``: artifact cards in the controller's own graveyard), read live
    every pass; only activated abilities (including mana abilities) are borrowed, with self-references redirected to
    Trazyn (RULE 113.7c, official ruling).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "deathtouch"}, raw_text="Deathtouch"),
        AbilitySpec("static", [EffectSpec("grant_borrowed_activated_ability", {
            "affects": "self", "source_mode": "group", "creature_only": False,
            "source_affects": {"zone": "graveyard", "of": "you", "filter": {"card_type": "artifact"}},
        })]),
    ]


register("Trazyn the Infinite", _trazyn_the_infinite)
