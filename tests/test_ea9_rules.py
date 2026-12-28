"""Test the rules for arrays and for flags that can be on when the file does not have them.

No object type uses these rules yet, so the tests have a type of their own, `Several`. Its property
IDs are those of a RadioButton, a StepSwitch and a ScreenSelector of the editor.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import KW_ONLY, dataclass, field, replace
from pathlib import Path
from typing import Any, ClassVar, Unpack

import pytest

from pycmore.ea9 import _calls, build, project
from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._calls import Call, Common, adds
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import Caption, ProjectContents, StyledObject
from pycmore.ea9._panels import PANEL_7IN
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._schema import (
    COMPARED,
    DISCRETE,
    END,
    FLAG,
    FONT,
    NAME,
    ON_OFF,
    UNKNOWN,
    VISIBILITY,
    Each,
    Int,
    LanguageText,
    Prop,
    TagRef,
    TagTypes,
    group,
    rows,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.objects import Screen, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import Theme
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report
from .ea9_types import FONTS, RECT, TAGS, properties, read, screen_of, write

TAG_ARRAY, TEXT_ARRAY, FONT_ARRAY = 0xB08D, 0xE2A3, 0xB141
ALL_SCREENS, DATA_TYPE, SCREEN_ARRAY = 0x1730, 0x267D, 0xB731
ONE, TWO = tuple(FONTS)[:2]


@dataclass(frozen=True)
class Several(StyledObject):
    """An object with several tags, and a setting that depends on the type of the first."""

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *rows(
            ("tags", TAG_ARRAY, Each(TagRef(COMPARED, writes=False), 8)),
            ("texts", TEXT_ARRAY, Each(LanguageText(40), 8)),
            ("fonts", FONT_ARRAY, Each(FONT, 8)),
            ("all_screens", ALL_SCREENS, ON_OFF),
            ("data_type", DATA_TYPE, Int(0, 5)),
            ("screens", SCREEN_ARRAY, Each(Int(1, 999), 8, gaps=False)),
        ),
        # The caption has only a text.
        *group("on", ("text", 0x6290, LanguageText(40))),
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("secondary",)

    _: KW_ONLY
    tags: tuple[str | None, ...] | None = None
    texts: tuple[Any, ...] | None = None
    fonts: tuple[Font | None, ...] | None = None
    all_screens: bool | None = None
    data_type: int | None = None
    screens: tuple[int, ...] | None = None
    on: Caption = field(default_factory=Caption)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"fonts": (theme.button_font,) * len(self.tags or ())}

    def fitted(self, project: ProjectContents) -> Several:
        names = [name for name in self.tags or () if name is not None]
        unsigned = project.tags[names[0]].data_type is TagDataType.UNSIGNED_INT_16
        found = replace(self, data_type=int(unsigned))
        # For the test of the check after `fitted`.
        return replace(found, tags=(*names, "Gone")) if self.description == "Add a tag" else found

    def tag_types(self, path: str, types: TagTypes) -> TagTypes:
        # With texts, each tag is a bit. This is the choice that a RadioButton has.
        if path == "tags" and self.texts is not None:
            return DISCRETE
        return super().tag_types(path, types)

    def draw(self, canvas: Any, state: str) -> None:
        pass


@pytest.fixture(autouse=True)
def several_is_a_type(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(CLASSES, "Several", Several)


def rule_of(path: str) -> Any:
    return next(prop.rule for prop in Several.SETTINGS if prop.path == path)


# Flags.


def test_a_flag_that_can_be_on_by_default_writes_false() -> None:
    plain = Several("S", RECT)

    assert ALL_SCREENS not in properties(plain)
    assert properties(replace(plain, all_screens=False))[ALL_SCREENS] is False
    assert properties(replace(plain, all_screens=True))[ALL_SCREENS] is True


@pytest.mark.parametrize("value", [None, False, True])
def test_a_flag_that_can_be_on_by_default_reads_back(value: bool | None) -> None:
    screen = screen_of(Several("S", RECT, all_screens=value))

    assert read(write(screen)) == screen


@pytest.mark.parametrize("value", [0, 1, "on"])
def test_a_flag_takes_only_true_and_false(value: Any) -> None:
    with pytest.raises(ValueError, match="all_screens is .* Pass True or False"):
        Several("S", RECT, all_screens=value)


# Arrays.


def test_an_array_has_an_entry_for_each_value() -> None:
    nine = tuple("abcdefghi")
    obj = Several(
        "S", RECT, tags=(None, "tag2", "tag1"), texts=("Off", nine), fonts=(TWO, None, ONE)
    )
    found = properties(obj)

    # The index of the first button is 0. A part without a value has no entry.
    assert found[TAG_ARRAY] == ((1, TAGS["tag2"]), (2, TAGS["tag1"]))
    assert found[TEXT_ARRAY] == ((0, "\t".join(["Off"] * 9)), (1, "\t".join(nine)))
    assert found[FONT_ARRAY] == ((0, FONTS[TWO]), (2, FONTS[ONE]))
    assert read(write(screen_of(obj))).objects == (obj,)


@pytest.mark.parametrize(
    ("tags", "problem"),
    [
        ((), "Pass a tuple of 1 to 8 values."),
        (["tag1"], "Pass a tuple of 1 to 8 values."),
        (("tag1",) * 9, "Pass a tuple of 1 to 8 values."),
        (("tag1", 5), "[1] is 5. Pass the name of a tag."),
        (("tag1", None), "The last value is None. Leave it out"),
        ((None,), "The last value is None. Leave it out"),
    ],
)
def test_a_tuple_that_an_array_cannot_hold(tags: Any, problem: str) -> None:
    with pytest.raises(ValueError) as caught:
        Several("S", RECT, tags=tags)

    assert "Several 'S': tags is " in str(caught.value)
    assert problem in str(caught.value)


@pytest.mark.parametrize(
    "stored",
    [
        (),
        ((1, 1), (0, 2)),  # The indexes go down.
        ((0, 1), (0, 2)),  # An index is there twice.
        ((8, 1),),  # There are at most 8 parts.
        ((0, 1), (1, 999)),  # No tag has the number 999.
    ],
)
def test_an_array_that_no_tuple_holds_stays_in_extra(stored: Any) -> None:
    record = ObjectRecord(
        "Several", (10, 20, 210, 110), (Property(0x61F6, "S"), Property(TAG_ARRAY, stored))
    )
    template = write(screen_of())
    screen = read(replace(template, objects=(record,)))

    (obj,) = screen.objects
    assert isinstance(obj, Several)
    assert (obj.tags, obj.extra) == (None, (Property(TAG_ARRAY, stored),))
    assert write(screen).objects == (record,)


def test_an_array_in_extra_that_the_field_holds_is_refused() -> None:
    texts = Property(TEXT_ARRAY, ((0, "\t".join(["a"] * 9)),))
    with pytest.raises(ValueError, match="Set the field texts instead"):
        Several("S", RECT, extra=(texts,))

    tags = Several("S", RECT, extra=(Property(TAG_ARRAY, ((0, 1),)),))
    with pytest.raises(ValueError, match="Set the field tags instead"):
        write(screen_of(tags))


def test_an_array_without_numbers_of_the_project() -> None:
    rule = Each(Int(0, 9), 4)

    assert rule.encode((1, None, 3)) == ((0, 1), (2, 3))
    assert rule.decode(((0, 1), (2, 3))) == (1, None, 3)
    assert rule.decode(((0, 10),)) is UNKNOWN
    assert rule_of("tags").decode(((0, 1),)) is UNKNOWN


def test_an_array_can_refuse_gaps() -> None:
    rule = Each(Int(1, 9), 4, gaps=False)

    assert rule.check((1, 2)) is None
    assert rule.check((1, None, 3)) == "[1] is None. Each value is needed."
    assert rule.decode(((0, 1), (2, 3))) is UNKNOWN
    with pytest.raises(ValueError, match="screens is .* Each value is needed"):
        Several("S", RECT, screens=(1, None, 3))  # ty: ignore[invalid-argument-type]


def test_a_flag_in_an_array_can_be_false() -> None:
    assert Each(ON_OFF, 4).encode((True, False)) == ((0, True), (1, False))
    with pytest.raises(TypeError, match="Use OnOff"):
        Each(FLAG, 4)


def test_a_text_of_an_array_can_differ_in_another_language() -> None:
    obj = Several("S", RECT, texts=("a", tuple("abcdefghi")))

    assert "The other languages differ" in to_svg(Screen(1, "T", (obj,)), PANEL_7IN)


def test_a_group_that_a_type_uses_in_part_refuses_the_other_fields() -> None:
    assert Several("S", RECT, on=Caption(text="On")).on.text == "On"
    with pytest.raises(ValueError, match="on.back_color is 5. Several does not have this setting"):
        Several("S", RECT, on=Caption(back_color=5))
    with pytest.raises(ValueError, match="frame is 16. Several does not have this setting"):
        Several("S", RECT, frame=16)


# Projects.


@pytest.fixture
def uses(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Return the number of uses of each tag of the project that `write_ea9` writes."""
    found: dict[str, int] = {}

    def add_tags(section: bytes, plan: Any, counts: Any, *_: Any) -> bytes:
        found.update(counts)
        return section

    monkeypatch.setattr(project, "_system_tags", dict)
    monkeypatch.setattr(project, "_add_tags", add_tags)
    return found


def tag(name: str, data_type: TagDataType = TagDataType.DISCRETE) -> Tag:
    return Tag(name, data_type)


def test_the_uses_of_a_tag_in_an_array_count(tmp_path: Path, uses: dict[str, int]) -> None:
    obj = Several("S", RECT, tags=("A", "B", None, "A"), visibility=Visibility(True, "A"))
    write_ea9(tmp_path / "a.eap9", [Screen(1, "T", (obj,))], [tag("A"), tag("B")])

    assert uses == {"A": 3, "B": 1}


def test_the_tags_of_an_array_are_checked(tmp_path: Path, uses: dict[str, int]) -> None:
    obj = Several("S", RECT, tags=("A", "Gone", "Float"))
    tags = [tag("A"), tag("Float", TagDataType.FLOATING_PT_32)]
    with pytest.raises(ValueError) as caught:
        write_ea9(tmp_path / "a.eap9", [Screen(1, "T", (obj,))], tags)

    gone, wrong = str(caught.value).splitlines()
    assert "Several 'S': tags[1] is 'Gone'. There is no tag with that name in tags." in gone
    assert "Several 'S': tags[2] is 'Float', a tag of the type Floating" in wrong


@pytest.mark.parametrize(
    ("data_type", "code"), [(TagDataType.UNSIGNED_INT_16, 1), (TagDataType.SIGNED_INT_16, 0)]
)
def test_a_type_can_set_a_field_that_depends_on_its_tag(
    data_type: TagDataType,
    code: int,
    tmp_path: Path,
    uses: dict[str, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written: list[Screen] = []
    convert = project.screen_to_record

    def keep(screen: Screen, **options: Any) -> Any:
        written.append(screen)
        return convert(screen, **options)

    monkeypatch.setattr(project, "screen_to_record", keep)
    screen = Screen(1, "T", (Several("S", RECT, tags=("N",)),))
    write_ea9(tmp_path / "a.eap9", [screen], [tag("N", data_type)])

    (obj,) = written[0].objects
    assert isinstance(obj, Several) and obj.data_type == code


def test_the_types_of_a_tag_can_depend_on_the_object(tmp_path: Path, uses: Any) -> None:
    number = Several("N", RECT, tags=("N",))
    bits = Several("B", RECT, tags=("N",), texts=("a",))
    tags = [tag("N", TagDataType.UNSIGNED_INT_16)]

    write_ea9(tmp_path / "a.eap9", [Screen(1, "T", (number,))], tags)
    with pytest.raises(ValueError, match=r"tags\[0\] is 'N', .* Pass a Discrete tag"):
        write_ea9(tmp_path / "b.eap9", [Screen(1, "T", (bits,))], tags)


def test_what_fitted_returns_is_checked(tmp_path: Path, uses: Any) -> None:
    obj = Several("S", RECT, tags=("A",), description="Add a tag")
    with pytest.raises(ValueError, match=r"tags\[1\] is 'Gone'. There is no tag"):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "T", (obj,))], [tag("A")])
    assert not (tmp_path / "a.eap9").exists()


# Functions that take one of several groups of arguments.


@pytest.fixture
def several() -> Iterator[Any]:
    """Return a function that needs `tag` and `states`, or `tags`."""

    @adds(Several, size=(100, 80), prefix="SV", forms=(("tag", "states"), ("tags",)))
    def several(
        *, tag: object = None, states: Any = None, tags: Any = None, **common: Unpack[Common]
    ) -> None:
        call = Call("several", None, common)
        form = call.form(tag=tag, states=states, tags=tags)
        count = 1
        if form == ("tags",):
            count = len(call.tags(tags, "tags", "texts") or ()) or 1
        elif form:
            call.tag(tag, path="tags", array=True)
            count = len(states)
        call.place("secondary", size=(60 * count, 60), parts=(count, 1))

    yield several
    del _calls.KINDS["several"]


def test_a_function_takes_each_of_its_forms(several: Any) -> None:
    with build.panel(PANEL_7IN) as hmi, build.screen(1, "T", title_bar=False):
        several(tag="N", states={1: "Hand"})
        several(tags={"A": "Hand", "B": "a\nb", "C": "Auto"})

    _, one, two = hmi.screens[0].objects
    assert isinstance(one, Several) and isinstance(two, Several)
    assert (one.tags, two.tags) == (("N",), ("A", "B", "C"))
    assert two.texts == ("Hand", "a\r\nb", "Auto")
    # The standard size depends on the number of buttons.
    assert (one.rect.width, two.rect.width) == (60, 180)


@pytest.mark.parametrize(
    ("tags", "problem"),
    [
        (5, "tags is 5. Pass a mapping from each tag to its text, with at least one."),
        ("A", "tags is 'A'. Pass a mapping"),
        (["A"], "tags is ['A']. Pass a mapping"),
        ({}, "tags is {}. Pass a mapping"),
        ({"A": "a", 5: "b"}, "tags has 5, which is not a Tag or the name of a tag."),
        ({"A": 5}, "tags has 5 for 'A'. Pass a string."),
    ],
)
def test_the_tags_of_a_call_are_checked(several: Any, tags: Any, problem: str) -> None:
    with pytest.raises(LayoutError) as caught:
        with build.panel(PANEL_7IN), build.screen(1, "T"):
            several(tags=tags)

    assert problem in str(caught.value)


def test_a_layout_error_names_the_tags_of_an_array(several: Any) -> None:
    with pytest.raises(LayoutError, match=r"several \(A, B\) at"):
        with build.panel(PANEL_7IN), build.screen(1, "T"):
            several(tags={"A": "a", "B": "b"}, width=-1)


def test_each_button_must_be_large_enough_for_a_finger(several: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(Several, "PRESSABLE", True)
    tags = {name: name for name in "ABCDEFGH"}

    def fill(**size: int) -> None:
        with build.panel(PANEL_7IN), build.screen(1, "T"):
            several(tags=tags, **size)

    errors, (found,) = report(lambda: fill(width=200))
    assert errors == ()
    assert "is 200 x 60 pixels. Each of its 8 buttons is 25 x 60 pixels." in found
    assert report(fill) == ((), ())


@pytest.mark.parametrize(
    ("arguments", "got"),
    [
        ({}, "This call has none of them."),
        ({"tag": "N"}, "This call has tag=."),
        ({"states": {1: "a"}, "tags": ["A"]}, "This call has states= and tags=."),
        (
            {"tag": "N", "states": {1: "a"}, "tags": ["A"]},
            "This call has tag=, states= and tags=.",
        ),
    ],
)
def test_the_arguments_of_two_forms_do_not_mix(several: Any, arguments: Any, got: str) -> None:
    with pytest.raises(LayoutError) as caught:
        with build.panel(PANEL_7IN), build.screen(1, "T"):
            several(**arguments)

    (problem,) = caught.value.problems
    assert problem.endswith(f"Pass tag= and states=, or tags=. {got}")
    assert __file__ in problem
