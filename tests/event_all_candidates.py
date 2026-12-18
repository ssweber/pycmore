"""Events for the live round trip of the Event Manager All layout (issue #11)."""

from __future__ import annotations

from datetime import time

from pycmore import (
    LANGUAGE_COUNT,
    AlarmAction,
    BacklightAction,
    Color,
    Event,
    FTPAction,
    MathAction,
    MessageBoxAction,
    ScheduleTrigger,
    ScreenCaptureAction,
    ScreenChangeAction,
    ScreenTrigger,
    SoundAction,
    SpecialScreen,
    Tag,
    TagAction,
    TagCombinationTrigger,
    TagCopyAction,
    TagTrigger,
)


def build_all_tags() -> list[Tag]:
    """Return the internal tags that the events of `build_candidate_events_all` name.

    An internal tag needs no device, so the same file imports into either base project.
    """
    return [
        Tag("Ev Bit", "Discrete"),
        Tag("Ev Bit2", "Discrete"),
        Tag("Ev S16", "Signed_int_16"),
        Tag("Ev S16b", "Signed_int_16"),
        Tag("Ev S32", "Signed_int_32"),
        Tag("Ev U16", "Unsigned_int_16"),
        Tag("Ev U32", "Unsigned_int_32"),
        Tag("Ev BCD16", "BCD_int_16"),
        Tag("Ev BCD32", "BCD_int_32"),
        Tag("Ev Float", "Floating_PT_32"),
        Tag("Ev Text", "Ascii_String", data_count=4),
    ]


def _languages(*texts: str) -> tuple[str, ...]:
    return texts + ("",) * (LANGUAGE_COUNT - len(texts))


_BIT = TagTrigger("Ev Bit")
_BIT2_OFF = TagTrigger("Ev Bit2", "D", "OFF")
_S16 = TagTrigger("Ev S16", "S16", "Range", -5, 5)
_S32 = TagTrigger("Ev S32", "S32", "Outside", -7, 7)


def build_candidate_events_all() -> list[Event]:
    """Return events for a live round trip of the All layout, built from dataclasses.

    Each trigger and action type is here except Mail and FTP. The base projects have no
    address book, and a Mail or FTP action names an entry of one. The formulas are spaced as
    in C-more's exports, such as "SIN ( 1 ) ", and the round trip shows that C-more keeps
    that form.

    The events hold cases that no fixture holds: every trigger data type but A, decimal
    limits, each value format that C-more accepted, both ends of the combination numbers
    for two, three and four tags, every icon and special screen, every capture quality, a
    sound repeat of 0 and 10, byte swaps set on one side of a Tag Copy action, an event of
    11 actions with its Alarm action last, unchecked actions, unicode, commas and quotes, a
    name of 40 characters and event 999.
    """
    return [
        Event(
            101,
            'Alarm, "sound"; write',
            _BIT,
            [
                AlarmAction(
                    texts=_languages('Größe, "außerhalb"', "温度が高い", "", "Ñ" * 64),
                    require_confirmation=True,
                    save_to_sd=True,
                    text_color=Color(255, 0, 0),
                    back_color=Color(255, 255, 0),
                    text_blink=True,
                ),
                SoundAction(repeat=0),
                TagAction("Ev Bit2", "D", on=False, value="0", value_format="Discrete"),
            ],
        ),
        Event(
            102,
            "Ünïcödé 温度 событие",
            TagTrigger("Ev S16", "S16", "Outside", -32768, 32767),
            [
                MessageBoxAction(
                    "ERROR",
                    _languages(*(f"Title {n}" for n in range(1, LANGUAGE_COUNT + 1))),
                    _languages('Text, with "quotes"', "", "Текст"),
                ),
                ScreenChangeAction(SpecialScreen.PREVIOUS),
            ],
        ),
        Event(
            103,
            "Copy",
            TagTrigger("Ev S32", "S32", "Range", -2147483648, 2147483647),
            [
                TagCopyAction("Ev S16", "S16", "Ev S16b", "S16"),
                TagCopyAction("Ev S16b", "S16", "Ev S16", "S16", enabled=False),
            ],
        ),
        Event(
            104,
            "Unsigned 16",
            TagTrigger("Ev U16", "U16", "Range", 1, 9),
            [
                TagAction("Ev U16", "U16", value="65535", value_format="Unsigned Decimal"),
                TagAction("Ev U16", "U16", value="777", value_format="Octal"),
            ],
        ),
        Event(
            105,
            "Unsigned 32",
            TagTrigger("Ev U32", "U32", "Range", 0, 7),
            [TagAction("Ev U32", "U32", value="4294967295", value_format="Unsigned Decimal")],
        ),
        Event(
            106,
            "Float",
            TagTrigger("Ev Float", "F32", "Range", -1.5, 2.5),
            [
                TagAction("Ev Float", "F32", value="1.5", value_format="Floating Point"),
                TagAction("Ev S16", "S16", value="-32768", value_format="Signed Decimal"),
            ],
        ),
        Event(
            107,
            "BCD",
            TagTrigger("Ev BCD16", "B16", "Range", 1, 9),
            [
                TagAction("Ev BCD16", "B16", value="9999", value_format="BCD"),
                TagAction("Ev BCD32", "B32", value="99999999", value_format="BCD"),
                TagAction("Ev Text", "A", value="AB", value_format="Ascii String"),
            ],
        ),
        Event(
            108,
            "Weekdays",
            ScheduleTrigger(["FRI", "MON", "WED"], time(8, 15), time(17, 45), False, 2, 0),
            [BacklightAction(on=False)],
        ),
        Event(
            109,
            "Every day",
            ScheduleTrigger(
                start_time=time(0, 0),
                end_time=time(23, 59),
                all_day=True,
                every_hour=0,
                every_minute=1,
            ),
            [BacklightAction(on=True)],
        ),
        Event(
            110,
            "Screen opened",
            ScreenTrigger(1, "Opened"),
            [ScreenCaptureAction(0, "Cap A, 1.jpg", 20)],
        ),
        Event(
            111,
            "Screen closed",
            ScreenTrigger(1, "Closed"),
            [ScreenCaptureAction(1, "Cap40.jpg", 40)],
        ),
        Event(
            112,
            "Combine 2 tags 1",
            TagCombinationTrigger(1, [_BIT, _BIT2_OFF]),
            [SoundAction(repeat=10)],
        ),
        Event(113, "Combine 2 tags 2", TagCombinationTrigger(2, [_S16, _S32]), [SoundAction()]),
        Event(
            114,
            "Combine 3 tags 3",
            TagCombinationTrigger(3, [_BIT, _BIT2_OFF, _S16]),
            [SoundAction()],
        ),
        Event(
            115, "Combine 3 tags 6", TagCombinationTrigger(6, [_S32, _S16, _BIT]), [SoundAction()]
        ),
        Event(
            116,
            "Combine 4 tags 7",
            TagCombinationTrigger(7, [_BIT, _BIT2_OFF, _S16, _S32]),
            [SoundAction()],
        ),
        Event(
            117,
            "Combine 4 tags 11",
            TagCombinationTrigger(11, [_S32, _S16, _BIT2_OFF, _BIT]),
            [SoundAction()],
        ),
        Event(
            118,
            "Math",
            _BIT,
            [
                MathAction("Ev S16", "<Ev S16b> + 1"),
                MathAction("Ev S16", "SIN ( 1 ) "),
                MathAction("Ev S16", " ( 1 + 2 )  * 3"),
                MathAction("Ev Float", "1.5 * 2"),
                MathAction("Ev S16", "1H", "Hex"),
            ],
        ),
        Event(
            119,
            "Boxes",
            _BIT2_OFF,
            [
                MessageBoxAction("INFORMATION", _languages("Info"), _languages("i")),
                MessageBoxAction("QUESTION", _languages("Question"), _languages("?")),
                MessageBoxAction("EXCLAMATION", _languages("Look"), _languages("!"), False),
                ScreenChangeAction(SpecialScreen.FORWARD),
            ],
        ),
        Event(
            120,
            "Eleven actions",
            _S16,
            [
                SoundAction(),
                ScreenChangeAction(1),
                MessageBoxAction("QUESTION", _languages("Step three"), _languages("3")),
                BacklightAction(),
                TagAction("Ev Bit"),
                TagAction("Ev Bit2", on=False, enabled=False),
                MathAction("Ev S32", "10 / 3 - 1"),
                TagCopyAction("Ev S16", "S16", "Ev S16b", "S16"),
                ScreenCaptureAction(),
                MessageBoxAction(),
                AlarmAction(texts=_languages("Step eleven"), enabled=False),
            ],
        ),
        Event(
            121,
            "Capture 60",
            _BIT,
            [
                ScreenCaptureAction(1, "Cap60.jpg", 60),
                ScreenChangeAction(SpecialScreen.POWER_UP, enabled=False),
            ],
        ),
        Event(122, "Capture 80", _BIT, [ScreenCaptureAction(1, "Cap80.jpg", 80)]),
        Event(123, "Capture 100", _BIT, [ScreenCaptureAction(1, "Cap100.jpg", 100)]),
        Event(
            124,
            "BCD 32, byte swaps",
            TagTrigger("Ev BCD32", "B32", "Outside", 1, 99999999),
            [
                TagAction(
                    "Ev U16", "U16", value="1", value_format="Unsigned Decimal", byte_swap=True
                ),
                TagCopyAction("Ev S16", "S16", "Ev S16b", "S16", source_byte_swap=True),
                TagCopyAction("Ev S16b", "S16", "Ev S16", "S16", destination_byte_swap=True),
            ],
        ),
        Event(999, "N" * 38 + ',"', _S32, [SoundAction()]),
    ]


def build_refused_events_all() -> list[Event]:
    """Return events that C-more's All-layout import refused, and one event that it imported.

    `format_events_all_xls` refuses events 702, 706 to 711 and 717 to 721 unless
    `check_limits=False` is passed. The other refusals depend on the project, so the writer
    cannot check them:

    - 701: a trigger data type that does not match the tag's.
    - 703 to 705: a screen trigger, a Screen Change action and a Screen Capture action on
      screen 99, which the base projects lack.
    - 712 to 715: Tag action values that do not suit the tag: Octal for S16, BCD for U16,
      and the Hex values 1F and FFFF for U16.
    - 716: a Tag Copy action from U16 to F32.

    The writer refuses these:

    - 702: a Date & Time trigger with no day.
    - 706 to 711: a combination of one tag, and the combination numbers next to the range
      that C-more accepted for two, three and four tags.
    - 717 and 718: an event with no action, and an event whose only action is unchecked.
    - 719 and 720: a Sound action that repeats 11 and -1 times.
    - 721: an FTP action. The base projects have no FTP address book.

    Event 799 is a plain event that C-more imported.
    """
    u16 = TagTrigger("Ev U16", "U16", "Range", 1, 9)
    return [
        Event(701, "Type mismatch", TagTrigger("Ev S16", "S32", "Range", 0, 1), [SoundAction()]),
        Event(702, "No day", ScheduleTrigger([]), [SoundAction()]),
        Event(703, "No screen 99", ScreenTrigger(99), [SoundAction()]),
        Event(704, "Change to 99", _BIT, [ScreenChangeAction(99)]),
        Event(705, "Capture 99", _BIT, [ScreenCaptureAction(99)]),
        Event(706, "One tag", TagCombinationTrigger(1, [_BIT]), [SoundAction()]),
        Event(707, "Two tags 3", TagCombinationTrigger(3, [_BIT, _S16]), [SoundAction()]),
        Event(708, "Three tags 2", TagCombinationTrigger(2, [_BIT, _S16, _S32]), [SoundAction()]),
        Event(709, "Three tags 7", TagCombinationTrigger(7, [_BIT, _S16, _S32]), [SoundAction()]),
        Event(
            710,
            "Four tags 6",
            TagCombinationTrigger(6, [_BIT, _BIT2_OFF, _S16, _S32]),
            [SoundAction()],
        ),
        Event(
            711,
            "Four tags 12",
            TagCombinationTrigger(12, [_BIT, _BIT2_OFF, _S16, _S32]),
            [SoundAction()],
        ),
        Event(
            712, "S16 Octal", _BIT, [TagAction("Ev S16", "S16", value="7", value_format="Octal")]
        ),
        Event(713, "U16 BCD", _BIT, [TagAction("Ev U16", "U16", value="9", value_format="BCD")]),
        Event(714, "U16 Hex 1F", u16, [TagAction("Ev U16", "U16", value="1F", value_format="Hex")]),
        Event(
            715, "U16 Hex FFFF", u16, [TagAction("Ev U16", "U16", value="FFFF", value_format="Hex")]
        ),
        Event(716, "U16 to F32", _BIT, [TagCopyAction("Ev U16", "U16", "Ev Float", "F32")]),
        Event(717, "No action", _BIT, []),
        Event(718, "Only unchecked", _BIT, [SoundAction(enabled=False)]),
        Event(719, "Repeat 11", _BIT, [SoundAction(repeat=11)]),
        Event(720, "Repeat -1", _BIT, [SoundAction(repeat=-1)]),
        Event(721, "FTP", _BIT, [FTPAction()]),
        Event(799, "Control", _BIT, [SoundAction()]),
    ]


def build_limit_events_all() -> list[Event]:
    """Return events at and past the limits that C-more's All-layout import showed.

    `format_events_all_xls` refuses this list unless `check_limits=False` is passed.

    - Event 601 has 17 actions. C-more imported the first 16.
    - Events 602 to 606 each hold two actions of one type: Alarm, Sound, Backlight, Screen
      Change and Screen Capture. C-more imported the first of each.
    - Events 607 and 608 hold an alarm text of 65 characters in language 1 and in language
      2. C-more refused each event with a row in its import log.

    C-more dropped the actions past the limits with no row in its import log. It imported
    event 0, event 1000, a name of 60 characters and alarm texts of 64 characters. The
    Simple layout's import refuses a name of 41 characters and drops event 1000.
    """
    many = [TagAction("Ev Bit" if step % 2 else "Ev Bit2", on=bool(step % 2)) for step in range(17)]
    return [
        Event(0, "Number 0", _BIT, [TagAction("Ev Bit")]),
        Event(601, "Seventeen actions", _BIT, many),
        Event(
            602, "Two alarms", _BIT, [AlarmAction(_languages("a" * 64, "b" * 64)), AlarmAction()]
        ),
        Event(603, "Two sounds", _BIT, [SoundAction(repeat=2), SoundAction(repeat=3)]),
        Event(604, "Two backlights", _BIT, [BacklightAction(False), BacklightAction(True)]),
        Event(
            605, "Two changes", _BIT, [ScreenChangeAction(1), ScreenChangeAction("Previous Screen")]
        ),
        Event(606, "Two captures", _BIT, [ScreenCaptureAction(0), ScreenCaptureAction(1)]),
        Event(607, "Text1 65", _BIT, [AlarmAction(_languages("c" * 65))]),
        Event(608, "Text2 65", _BIT, [AlarmAction(_languages("d", "e" * 65))]),
        Event(609, "N" * 60, _BIT, [TagAction("Ev Bit2")]),
        Event(1000, "Number 1000", _BIT, [TagAction("Ev Bit")]),
    ]
