"""PAR-335: the generated effect-type reference lists every registered type and is not stale."""

from scripts import effect_type_reference as ref
from mtg_analyzer.game.effects import EffectRegistry


def test_reference_lists_every_registered_effect_type():
    text = ref.render()
    assert all(f"| `{name}` |" in text for name in EffectRegistry._factories)
    assert f"{len(EffectRegistry._factories)} registered effect types" in text


def test_reference_file_is_current():
    assert ref.OUTPUT.read_text(encoding="utf-8") == ref.render(), (
        "run: python backend/scripts/effect_type_reference.py")
