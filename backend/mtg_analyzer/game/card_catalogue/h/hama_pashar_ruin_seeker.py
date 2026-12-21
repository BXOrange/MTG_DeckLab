from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _hama_pashar_ruin_seeker() -> list[AbilitySpec]:
    """Room abilities of dungeons you own trigger an additional time.

    PAR-342. The bare ``dungeon_room_trigger_doubler`` marker static Dungeon Delver grants to Commander creatures, on
    the card itself (RULE 603.3d, RULE 309.4c): `continuous.dungeon_room_trigger_doubler_bonus` counts it for the
    source's controller's own dungeons.
    """
    return [AbilitySpec("static", [EffectSpec("dungeon_room_trigger_doubler", {})])]


register("Hama Pashar, Ruin Seeker", _hama_pashar_ruin_seeker)
