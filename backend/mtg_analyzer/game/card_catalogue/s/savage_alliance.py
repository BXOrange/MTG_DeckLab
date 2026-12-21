from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _savage_alliance() -> list[AbilitySpec]:
    """Escalate {1} (Pay this cost for each mode chosen beyond the first.)
    Choose one or more —
    • Creatures target player controls gain trample until end of turn.
    • Savage Alliance deals 2 damage to target creature.
    • Savage Alliance deals 1 damage to each creature target opponent controls.

    PAR-342. Escalate is the printed keyword; the spell is a "one or more" modal (``at_least``). Mode one is a `pump`
    granting trample to the creatures the targeted player controls (``group_player``, RULE 115.1, fixed as it resolves),
    mode two a targeted `damage`, mode three a group `damage` to the creatures a targeted opponent controls.
    """
    return [
        AbilitySpec("spell_effect", [],
            modes={"or_both": False, "at_least": True, "choose": 1, "options": [
                [EffectSpec("pump", {"keywords": ["trample"], "group_player": "player", "selector": {
                    "zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}})],
                [EffectSpec("damage", {"amount": 2, "target_kind": "creature"})],
                [EffectSpec("damage", {"amount": 1, "group_player": "opponent", "group": {
                    "zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}})]],
                "descriptions": ["creatures target player controls gain trample until end of turn.",
                                 "~ deals 2 damage to target creature.",
                                 "~ deals 1 damage to each creature target opponent controls."]}),
    ]


register('Savage Alliance', _savage_alliance)
