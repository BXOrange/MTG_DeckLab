from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _dune_chanter() -> list[AbilitySpec]:
    """Reach
    Lands you control and land cards you own that aren't on the battlefield are Deserts in addition to their other types.
    Lands you control have "{T}: Add one mana of any color."
    {T}: Mill two cards. You gain 1 life for each land card milled this way.

    — RULE 613.4a / 205.3i: a layer-4 `type_change` adding the Desert subtype to the lands you control, with
    ``off_battlefield: cards_you_own`` for the "land cards you own that aren't on the battlefield" half (the Maskwood
    Nexus / Arcane Adaptation shape; the card type that half names is the one the battlefield half's selector names). The
    mana grant and the mill ability are the parser's own claims.
    """
    lands_you_control = {'zone': 'battlefield', 'of': 'you', 'filter': {'card_type': 'land'}}
    return [
        AbilitySpec("static", [EffectSpec("type_change", {
            "affects": dict(lands_you_control), "add_subtypes": ["Desert"], "off_battlefield": "cards_you_own",
        })]),
        AbilitySpec(
            'static',
            [EffectSpec('grant_mana_ability', {"mana": [{'W': 1}, {'U': 1}, {'B': 1}, {'R': 1}, {'G': 1}], "affects": dict(lands_you_control)})],
            raw_text='lands you control have "{t}: add 1 mana of any color."',
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('mill', {"count": 2}), EffectSpec('bind', {"name": 'n', "amount": {'kind': 'this_way_count', 'pool': 'milled', 'card_type': 'land'}, "effects": [{'type': 'gain_life', 'params': {'amount': '$n'}}]})],
            cost={"text": '{t}'},
            raw_text='{t}: mill 2 cards. you gain 1 life for each land card milled this way.',
        ),
    ]


register("Dune Chanter", _dune_chanter)
