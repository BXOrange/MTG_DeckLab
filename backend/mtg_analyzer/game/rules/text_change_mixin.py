"""RULE 612.2: the staged picks of a chosen text change ("replace all instances of one color word with another").

The effect (`effects/text_change_choice.py`) opens the first stage; each answer opens the next, and the last one parks a
floating layer-3 `StaticAbility("text")` on the chosen objects (RULE 611.2b: no stated duration lasts indefinitely).
Stages: ``class`` (only when the card offers several word classes), ``old`` (any word of the class: it need not appear in
the text), ``new`` (any other word of the class, never the old one and never an excluded one).
"""

from __future__ import annotations

from typing import Any, Optional

from .. import continuations, durations
from ..effects.core import StaticAbility
from ..effects.text_change_choice import (
    CLASS_BASIC_LAND_TYPE, CLASS_COLOR, CLASS_CREATURE_TYPE, CLASS_LABELS, WORD_CLASSES, replacement_map,
    type_line_word, words_of_class,
)

#: The stage names a ``text_change_pick`` choice moves through.
STAGE_CLASS = "class"
STAGE_OLD = "old"
STAGE_NEW = "new"

#: German prompts per stage.
STAGE_PROMPTS = {
    STAGE_CLASS: "Welche Art von Wort soll ersetzt werden?",
    STAGE_OLD: "Welches Wort soll ersetzt werden?",
    STAGE_NEW: "Wodurch soll das Wort ersetzt werden?",
}


class TextChangeRulesMixin:
    def _open_text_change_stage(self, frame: dict[str, Any]) -> None:
        """Open the next unanswered stage of ``frame`` (the class pick is skipped for a single-class card)."""
        classes = list(frame["word_classes"])
        if not frame.get("word_class") and len(classes) > 1:
            stage, options = STAGE_CLASS, [{"id": c, "label": CLASS_LABELS[c]} for c in classes]
        else:
            word_class = frame.get("word_class") or classes[0]
            frame = {**frame, "word_class": word_class}
            if not frame.get("old_word"):
                words = [w for w in words_of_class(word_class) if w != frame.get("fixed_new_word")]
                stage, options = STAGE_OLD, [{"id": w, "label": type_line_word(w)} for w in words]
            else:
                banned = {frame["old_word"], *frame.get("excluded_new_words", [])}
                words = [w for w in words_of_class(word_class) if w not in banned]
                stage, options = STAGE_NEW, [{"id": w, "label": type_line_word(w)} for w in words]
        self.open_choice({**frame, "stage": stage, "prompt": STAGE_PROMPTS[stage], "options": options})

    @continuations.choice("text_change_pick", answer=continuations.ANSWER_STR, rule="612.2")
    def _resume_text_change_pick(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Record one stage's answer (an unoffered answer falls back to the first option), then ask on or apply."""
        offered = [str(option["id"]) for option in choice["options"]]
        picked = answer if answer in offered else (offered[0] if offered else None)
        frame = {k: v for k, v in choice.items() if k not in ("options", "prompt", "stage")}
        stage = choice["stage"]
        if picked is None:
            return  # nothing legal to name (cannot happen: every class has several words)
        if stage == STAGE_CLASS:
            frame["word_class"] = picked
            self._open_text_change_stage(frame)
            return
        if stage == STAGE_OLD:
            frame["old_word"] = picked
            if frame.get("fixed_new_word"):
                frame["new_word"] = frame["fixed_new_word"]
                self._apply_text_change(frame)
            else:
                self._open_text_change_stage(frame)
            return
        frame["new_word"] = picked
        self._apply_text_change(frame)

    def _apply_text_change(self, frame: dict[str, Any]) -> None:
        """Park the chosen change (and any rider statics) on the objects chosen at announcement."""
        from ..effects.counters_tokens import GrantUntilEffect  # function-scoped: effects import rules

        word_class, old, new = frame["word_class"], frame["old_word"], frame["new_word"]
        source = self._object_by_instance_id(frame.get("source_id"))
        targets = [obj for obj in (self.state.find_object(i) for i in frame["target_ids"]) if obj is not None]
        visits = {int(k): v for k, v in frame["target_visits"].items()}
        targets = [obj for obj in targets if obj.zone_incarnation == visits.get(obj.instance_id)]
        if not targets:
            return  # RULE 608.2b: every target is gone, so the change does nothing
        params: dict[str, Any] = {
            "replace": replacement_map(word_class, old, new),
            "protect_card_name": True, "preserve_case": True,
            "type_words": [[type_line_word(old), type_line_word(new)]]
            if word_class in (CLASS_BASIC_LAND_TYPE, CLASS_CREATURE_TYPE) else [],
        }
        ability = StaticAbility("text", affects="objects", params=params)
        ability.source = source
        ability.timestamp = self.state.next_timestamp()
        ability.duration = durations.normalize_duration(frame.get("duration"))
        ability.duration_data = {"player_id": frame["player_id"], "turn": self.state.internal_turn.number}
        ability.object_ids = [obj.instance_id for obj in targets]
        # RULE 611.2c / 400.7a: a text change to a spell continues on the permanent it becomes.
        ability.params["include_stack"] = any(obj.zone.name == "STACK" for obj in targets)
        ability.params["object_incarnations"] = {obj.instance_id: obj.zone_incarnation for obj in targets}
        self.state.floating_statics.append(ability)
        riders = GrantUntilEffect(source=source)
        for payload in frame.get("granted_statics") or []:
            riders._park_static(self.context, durations, payload, frame["player_id"], [o.instance_id for o in targets])
        self.context.recompute()
