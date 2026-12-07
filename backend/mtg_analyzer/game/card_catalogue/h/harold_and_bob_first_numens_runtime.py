"""Runtime effects for the `return_dies_as_new_permanent` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect
from ...targeting import TargetSpec


class ReturnDiesAsNewPermanentEffect(GameEffect):
    """"When ~ dies, return it to the battlefield. It's a[n] <type> with
    '<ability>'. ~ loses all other abilities." (Harold and Bob, First
    Numens) — a genuinely *different* card, not RULE 712.11a's ordinary
    "return transformed" (`ReturnFromGraveyardTransformedEffect`, which
    needs a real printed back face): see `RulesEngine.return_dies_as_new_
    permanent`'s docstring for the mechanics (a synthetic `Card` built from
    ``new_type_line``/``new_oracle_text``, same name/owner/set).

    ``target_kind``, when given, is a real RULE 115 target this dies
    trigger resolves before returning (RULE 303.4a's "enchant Forest you
    control" — the specific permanent the new Aura form attaches to);
    mandatory (no ``target_spec.optional``), so a dying object with no
    legal target at all simply fizzles like any other single-target
    triggered ability, rather than returning unattached.
    """

    def __init__(
        self,
        new_type_line: str,
        new_oracle_text: str,
        target_kind: Optional[str] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.new_type_line = new_type_line
        self.new_oracle_text = new_oracle_text
        self.target_spec = TargetSpec(kind=target_kind) if target_kind else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None or self.source.zone != Zone.GRAVEYARD:
            return
        attach_to = None
        if self.target_spec is not None:
            attach_to = targets[0] if targets else None
            if attach_to is None:
                return  # no legal target — the ability fizzles (RULE 608.2b)
        context.return_dies_as_new_permanent(
            self.source, self.new_type_line, self.new_oracle_text, attach_to=attach_to
        )


EffectRegistry.register(
    # "return it to the battlefield. It's a[n] <type> with '<ability>'. ~
    # loses all other abilities." (Harold and Bob, First Numens) —
    # hand-authored only, no oracle-text grammar for this shape yet.
    "return_dies_as_new_permanent",
    lambda p: ReturnDiesAsNewPermanentEffect(
        new_type_line=p.get("new_type_line", ""),
        new_oracle_text=p.get("new_oracle_text", ""),
        target_kind=p.get("target_kind"),
    ),
)
