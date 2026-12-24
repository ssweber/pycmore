"""Test the types of `settings=`, which `devtools/gen_settings.py` writes."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._calls import KINDS
from pycmore.screens import PANEL_7IN, LayoutError, panel, picture, screen

PNG = Path(__file__).parent / "fixtures/cmore/v9.03/go-no-go/q1_lamp_run_after.png"

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import gen_settings


def test_the_types_match_the_settings() -> None:
    written = gen_settings.TARGET.read_text(encoding="utf-8")
    assert written == gen_settings.source(), "Run `uv run python devtools/gen_settings.py`."


def test_each_function_has_a_type_with_its_settings() -> None:
    from pycmore.ea9 import _settings

    for function, kind in KINDS.items():
        found = getattr(_settings, gen_settings.class_name(function)).__annotations__
        assert found.keys() == gen_settings.gen_reference.accepted(function).keys()
        assert found.keys() <= {name for cls in kind.classes for name in kind.settings(cls)}
        assert ("look" in found) == ("look" in kind.arguments)


@pytest.mark.parametrize(
    ("function", "arguments", "settings"),
    [
        ("alarm_list", {}, {"count.text_color": 5}),
        ("alarm_list", {}, {"count.back_color": 5}),
        ("circle", {"width": 200, "height": 100}, {"angle": 90}),
        ("line", {"at": (0, 0, 100, 50)}, {"angle": 90}),
        ("screen_list", {"to": (1,)}, {"rollover": True}),
        ("screen_list", {"to": (1,), "look": "grid"}, {"rollover": True}),
        ("screen_list", {"to": (1,)}, {"object_type": "popup", "rollover": True}),
    ],
)
def test_the_settings_that_have_no_type_are_refused(
    function: str, arguments: Any, settings: Any
) -> None:
    (name,) = settings.keys() & gen_settings.gen_reference.REFUSED[function]
    with pytest.raises(LayoutError, match=re.escape(f"settings['{name}'] ")):
        with panel(PANEL_7IN), screen(1, "Test"):
            KINDS[function].function(**arguments, settings=settings)


@pytest.mark.parametrize(
    ("arguments", "settings"),
    [
        ({"file": PNG}, {"angle": 180, "back_color": 5}),
        ({"file": PNG, "visible": "Shown"}, {"back_color": 5}),
        ({"tag": "Run", "on": PNG, "off": PNG}, {"on.back_color": 5, "off.back_color": 5}),
        ({"tag": "Step", "states": {1: PNG}}, {"back_colors": (5,), "frame": "simple"}),
    ],
)
@pytest.mark.filterwarnings("ignore:.* needs .* pixels of")
def test_the_type_of_picture_has_the_settings_of_each_form(arguments: Any, settings: Any) -> None:
    from pycmore.ea9 import _settings

    assert settings.keys() <= _settings.PictureSettings.__annotations__.keys()
    with panel(PANEL_7IN), screen(1, "Test"):
        picture(**arguments, settings=settings)


def test_an_import_of_the_screens_does_not_load_the_types() -> None:
    code = "import sys, pycmore.screens; assert 'pycmore.ea9._settings' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)
