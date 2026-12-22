"""RULE 612.2: "Change the text of target <object> by replacing all instances of one <word class> with another."

The static `text_change` fixes its replacement at bind time. Sleight of Mind, Mind Bend, Magical Hack, Artificial
Evolution, New Blood and their relatives instead let their controller *choose the words as the spell or ability
resolves* (the rulings: "You choose the words to change on resolution"; the old word need not appear in the text, and a
word cannot become itself). So this one-shot effect only asks: class (when the card allows several), the old word, the
new word. The answers are applied by `TextChangeRulesMixin` as a floating layer-3 `StaticAbility("text")`, which the
existing layer-3 pass (`continuous._apply_layer_3_text`) folds into the object's effective text and type line, so every
reader of that text (protection, landwalk) and of the type line (land types and their mana abilities) follows it.

The choice carries only ids and strings, so clone/undo keeps it intact.
"""
from __future__ import annotations

from typing import Any, Optional

from ...models.cards.creature_types import CREATURE_SUBTYPES
from ...models.game.game_object import Zone
from ..targeting import TargetSpec
from .core import EffectRegistry, GameContext, GameEffect, _controller_of

#: The word classes a text change may be chosen from.
CLASS_COLOR = "color"
CLASS_BASIC_LAND_TYPE = "basic_land_type"
CLASS_CREATURE_TYPE = "creature_type"
WORD_CLASSES: tuple[str, ...] = (CLASS_COLOR, CLASS_BASIC_LAND_TYPE, CLASS_CREATURE_TYPE)

#: RULE 105.1: the five colour words.
COLOR_WORDS: tuple[str, ...] = ("white", "blue", "black", "red", "green")
#: RULE 205.3i: the five basic land types.
BASIC_LAND_TYPES: tuple[str, ...] = ("plains", "island", "swamp", "mountain", "forest")

#: The affix a land type word also carries in rules text ("Islandwalk", RULE 702.14) and a plural suffix.
LANDWALK_SUFFIX = "walk"
PLURAL_SUFFIX = "s"

#: German UI labels for the class picker.
CLASS_LABELS = {CLASS_COLOR: "Farbwort", CLASS_BASIC_LAND_TYPE: "Basic-Landtyp", CLASS_CREATURE_TYPE: "Kreaturentyp"}


def words_of_class(word_class: str) -> list[str]:
    """Every word of ``word_class`` a player may name, lowercase and in a stable order.

    RULE 205.3m: a multi-word creature type ("Time Lord") is one type but cannot be matched as a single type-line
    token, so only one-word types are offered."""
    if word_class == CLASS_COLOR:
        return list(COLOR_WORDS)
    if word_class == CLASS_BASIC_LAND_TYPE:
        return list(BASIC_LAND_TYPES)
    if word_class == CLASS_CREATURE_TYPE:
        return sorted(word for word in CREATURE_SUBTYPES if " " not in word)
    return []


def replacement_map(word_class: str, old: str, new: str) -> dict[str, str]:
    """The word substitutions one choice stands for (lowercase keys, see `_apply_layer_3_text`).

    RULE 612.2 / 702.14: a basic land type also rewrites its landwalk word ("Islandwalk"); a type word also rewrites
    its regular plural ("Rats"), which is how a text such as Hungry Lynx's "protection from Rats" is written."""
    replace = {old: new}
    if word_class == CLASS_BASIC_LAND_TYPE:
        replace[old + LANDWALK_SUFFIX] = new + LANDWALK_SUFFIX
    if word_class in (CLASS_BASIC_LAND_TYPE, CLASS_CREATURE_TYPE):
        replace[old + PLURAL_SUFFIX] = new + PLURAL_SUFFIX
    return replace


def type_line_word(word: str) -> str:
    """The printed form of a type word on a type line ("island" -> "Island")."""
    return word[:1].upper() + word[1:]


class TextChangeChosenEffect(GameEffect):
    """Target (or the previous clause's subject) gets a text change whose words its controller picks on resolution."""

    def __init__(
        self,
        word_classes: Optional[list[str]] = None,
        target_kind: Optional[str] = "spell_or_permanent",
        target_color: Optional[str] = None,
        creature_filter: Optional[dict[str, Any]] = None,
        duration: str = "rest_of_game",
        fixed_new_word: Optional[str] = None,
        excluded_new_words: Optional[list[str]] = None,
        previous_subject: bool = False,
        granted_statics: Optional[list[dict[str, Any]]] = None,
        source: Optional[Any] = None,
    ) -> None:
        super().__init__(source)
        self.word_classes = [c for c in (word_classes or [CLASS_COLOR]) if c in WORD_CLASSES] or [CLASS_COLOR]
        self.duration = duration
        self.fixed_new_word = fixed_new_word.lower() if fixed_new_word else None
        self.excluded_new_words = [w.lower() for w in (excluded_new_words or [])]
        self.previous_subject = previous_subject
        #: `EffectSpec`-shaped statics ("That enchantment gains cumulative upkeep {1}", Balduvian Shaman) parked with
        #: the text change on the same target, under the same duration.
        self.granted_statics = [dict(s) for s in (granted_statics or [])]
        self.target_spec = (
            TargetSpec(kind=target_kind, color=target_color, creature_filter=creature_filter)
            if target_kind is not None and not previous_subject else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        chosen = list(context.previous_targets) if self.previous_subject else list(targets or [])
        chosen = [obj for obj in chosen if getattr(obj, "instance_id", None) is not None
                  and obj.zone in (Zone.BATTLEFIELD, Zone.STACK)]
        player = _controller_of(self.source, context)
        if not chosen or player is None:
            return
        frame = {
            "kind": "text_change_pick", "player_id": player.id,
            "source_id": getattr(self.source, "instance_id", None),
            "target_ids": [obj.instance_id for obj in chosen],
            "target_visits": {str(obj.instance_id): obj.zone_incarnation for obj in chosen},
            "word_classes": list(self.word_classes), "duration": self.duration,
            "fixed_new_word": self.fixed_new_word, "excluded_new_words": list(self.excluded_new_words),
            "granted_statics": [dict(s) for s in self.granted_statics],
        }
        context.engine._open_text_change_stage(frame)


EffectRegistry.register(
    # RULE 612.2 — one-shot "change the text of target ... replacing all instances of one <word class> with another".
    "text_change_chosen",
    lambda p: TextChangeChosenEffect(
        word_classes=p.get("word_classes"),
        target_kind=p.get("target_kind", "spell_or_permanent") if "target_kind" in p else "spell_or_permanent",
        target_color=p.get("target_color"),
        creature_filter=p.get("creature_filter"),
        duration=str(p.get("duration") or "rest_of_game"),
        fixed_new_word=p.get("fixed_new_word"),
        excluded_new_words=p.get("excluded_new_words"),
        previous_subject=bool(p.get("previous_subject", False)),
        granted_statics=p.get("granted_statics"),
    ),
)
