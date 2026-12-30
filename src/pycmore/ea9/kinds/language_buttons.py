"""The buttons that choose the language of the panel."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from .._calls import Call, Common, adds
from .._draw import Face, text_lines
from .._object import Caption, Label, ProjectContents, StyledObject, colored
from .._schema import (
    END,
    FRAME_TYPE,
    LABEL,
    NAME,
    NO_INTERLOCK,
    PASSWORD,
    STYLE,
    VISIBILITY,
    Int,
    ObjectStyle,
    Prop,
    content_rows,
    rows,
)
from .._sizes import BUTTON, LABELED_BUTTON, SMALL_BUTTON
from .._values import plain

if TYPE_CHECKING:
    from .._settings import LanguageButtonSettings
    from ..themes import Theme

__all__ = ["SetLanguage", "language_button"]

_LANGUAGES = 9


@dataclass(frozen=True)
class SetLanguage(StyledObject):
    """A button that shows every text of the panel in another language.

    `language_index` counts from 0. So the first language of the project has the index 0.

    `write_ea9` refuses every `password`, because pycmore cannot set the password group of an object yet. It also
    refuses an interlock in `extra`, because C-more drops it.
    """

    # The table has only the IDs of most of these settings. Each rule is that of the same ID in
    # PushButton or ChangeScreen.
    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(("language_index", 0x26BE, Int(0, _LANGUAGES - 1))),
        *STYLE,
        *content_rows(40),
        *LABEL,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("secondary",)
    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    # Which language a press shows, PASSWORDMASTER and PASSWORDGROUP.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"language_index", 0x141C, 0x241D})
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"SET LANGUAGE"})

    _: KW_ONLY
    language_index: int | None = None
    object_style: ObjectStyle | None = None
    content: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    password: bool = False

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.language_index is None:
            yield f"language_index is None. Pass 0 to {_LANGUAGES - 1}. The first language is 0."

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("content", theme.colors(role), theme.button_font),
        }

    def face(self, state: str) -> Face:
        content = self.content
        lines = text_lines(content.text, content.font)
        return Face(lines, content, content.alignment, narrow=True)


@adds(SetLanguage, size=BUTTON, small=SMALL_BUTTON, labeled=LABELED_BUTTON, prefix="LG")
def language_button(
    text: str,
    *,
    language: int,
    label: str | None = None,
    look: Literal["rectangle", "round"] | None = None,
    **common: Unpack[Common[LanguageButtonSettings]],
) -> None:
    """Add a push button that shows the texts of the panel in the language with the number *language*.

    *language* is 1 to 9, as in the project that you import the screen into. `write_ea9` does not
    know the languages of that project.

    A press changes only the texts that have a translation in that project. pycmore writes each text
    of your screens for all nine languages, so a text from `button`, `lamp` or another function here
    stays the same. In C-more's simulator, the panel kept the language after a change of the screen.
    """
    call = Call("language_button", text, common, label=label, look=look)
    call.text("text", text, "content.text")
    language = plain(language)
    if type(language) is int and 1 <= language <= _LANGUAGES:
        call.set("language", language, {"language_index": language - 1})
    else:
        call.wrong("language", language, f"Pass the number of a language, 1 to {_LANGUAGES}.")
    call.place("secondary")
