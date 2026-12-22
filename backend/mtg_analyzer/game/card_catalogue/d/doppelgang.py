from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Upper bound on the "X target permanents" rounds offered at announcement; the real number is the announced X
#: (``target_count_selector="source_x_paid"``, RULE 601.2b/c), so this only has to exceed any reachable X.
MAX_ANNOUNCED_TARGETS = 100


def _doppelgang() -> list[AbilitySpec]:
    """For each of X target permanents, create X tokens that are copies of that permanent.

    — PAR-353 batch 5. One `copy_permanent` with exactly X targets (``target_count_selector="source_x_paid"``, mandatory:
    RULE 601.2b/c, X is announced as the spell is cast; the {X}{X}{X} cost pays three times X) and, for each target, ``count``
    = the announced X copies (RULE 707.2, 111.4: each token copies the permanent as it last existed). The copies are made
    as the spell resolves; a target that left or became illegal makes none (RULE 608.2b).
    """
    return [AbilitySpec("spell_effect", [EffectSpec("copy_permanent", {
        "target_kind": "permanent", "target_count": MAX_ANNOUNCED_TARGETS, "target_count_selector": "source_x_paid",
        "count": {"kind": "x_paid", "of": "source"},
    })])]


register("Doppelgang", _doppelgang)
