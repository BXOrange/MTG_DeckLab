"""Runtime registration of the `crewed_event` effect type, owned by the card catalogue (ENG-75).

Every Crew ability fires `CrewedEventEffect` by direct construction (`binding/core.py`); only Kotori, Pilot Prodigy's
*granted* Crew ability names the type in a spec, so the registry entry lives with that card."""

from __future__ import annotations

from ...effects.attachments_transforms import CrewedEventEffect
from ...effects.core import EffectRegistry

EffectRegistry.register("crewed_event", lambda p: CrewedEventEffect())  # RULE 702.122e — a Vehicle becomes crewed
