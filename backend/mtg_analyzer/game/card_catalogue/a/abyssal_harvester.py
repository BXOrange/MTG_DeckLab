from __future__ import annotations

from ....parser.oracle.spec import ARRIVAL_ANYWHERE, AbilitySpec, EffectSpec
from ...card_registry.core import register

_NIGHTMARE = "Nightmare"


def _abyssal_harvester() -> list[AbilitySpec]:
    """{T}: Exile target creature card from a graveyard that was put there this turn. Create a token that's a copy of it, except it's a Nightmare in addition to its other types. Then exile all other Nightmare tokens you control.

    — PAR-353 batch 5. `exile` of a creature card from any graveyard (target kind ``any_graveyard_creature``) that
    ``arrived_in_graveyard_this_turn`` from anywhere (RULE 400.7: this visit's PUT_INTO_GRAVEYARD event). `copy_permanent`
    ``referent: previous_each`` makes the token a copy of exactly the card just exiled (RULE 707.2, copiable values from that
    card) with ``add_subtypes`` Nightmare (RULE 707.9b: "except" is part of the copy). The last clause is a mass `exile` of the
    Nightmare tokens you control, skipping the token created by the previous clause (``exclude_created``: "other").
    """
    return [AbilitySpec(
        "activated",
        [
            EffectSpec("exile", {"target_kind": "any_graveyard_creature",
                                 "creature_filter": {"arrived_in_graveyard_this_turn": ARRIVAL_ANYWHERE}}),
            EffectSpec("copy_permanent", {"referent": "previous_each", "target_kind": None,
                                          "add_subtypes": [_NIGHTMARE]}),
            EffectSpec("exile", {
                "group": {"zone": "battlefield", "of": "you", "filter": {"subtype": _NIGHTMARE, "token": True}},
                "exclude_created": True,
            }),
        ],
        cost={"text": "{T}"},
    )]


register("Abyssal Harvester", _abyssal_harvester)
