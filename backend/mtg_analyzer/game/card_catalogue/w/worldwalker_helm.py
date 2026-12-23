from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _worldwalker_helm() -> list[AbilitySpec]:
    """If you would create one or more artifact tokens, instead create those tokens plus an additional Map token. (It's
    an artifact with "{1}, {T}, Sacrifice this token: Target creature you control explores. Activate only as a
    sorcery.")
    {1}{U}, {T}: Create a token that's a copy of target artifact token you control.

    PAR-353 batch 7. The activated ability is the parser's claim. The replacement (RULE 614 / 616) is the artifact-token
    batch replacement `additional_creature_tokens` (Stridehangar Automaton's shape: ``only_artifact``, one extra per
    creation via ``fixed_amount``) with the extra token named ``Map``: the ``named_token`` flag makes the batch consumer
    take the real predefined Map from the token catalogue (RULE 111.10) so it keeps its own explore ability, while the
    token created in the original event keeps anything else the creating effect specified (rulings 2024-04-12). The extra
    Map rides inside the same creation event, so it is not itself replaced again, and several Helms each add one.
    """
    return [
        AbilitySpec("replacement", [EffectSpec("additional_creature_tokens", {
            "token_name": "Map", "named_token": True, "is_artifact": True, "only_artifact": True, "fixed_amount": 1,
        })]),
        AbilitySpec(
            "activated",
            [EffectSpec("seq", {"effects": [
                {"type": "choose_targets", "params": {
                    "kinds": ["artifact_you_control"], "count": 1, "optional": False,
                    "creature_filter": {"token": True, "card_type": "artifact"}}},
                {"type": "for_each", "params": {"over": {"targets": True, "simultaneous": True}, "effects": [
                    {"type": "copy_permanent", "params": {"target_kind": {"pools": [{
                        "object": "permanent", "zone": "battlefield",
                        "honours": ["color", "mana_value", "creature_filter"], "terms": [{"types": ["artifact"]}]}]}}},
                ]}},
            ]})],
            cost={"text": "{1}{u}, {t}"},
        ),
    ]


register("Worldwalker Helm", _worldwalker_helm)
