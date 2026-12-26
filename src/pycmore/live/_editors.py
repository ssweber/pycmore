"""The three programs that pycmore drives, and everything in which they differ.

C-more 9.03, the EA9 editor and C-more Micro keep an open project in the same way: a working folder in
`%TEMP%`, with the tags and the messages in the Jet database `EA_.mdb`. `EDITORS` has the differences as
data. The code that uses an `Editor` does not ask which of the three it is. To change what a command does
for one program, change its `Editor` here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

from ..colors import Color
from ..ea9._palette import PALETTE
from ..ea9._panels import EA9_PANELS
from ..tags import CLICK_PROTOCOL, SERIAL_CLICK_PROTOCOL

EA_PGM = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\EA-PGM.exe")

# EA-PGM.exe of C-more 9.03 has the file version 9.3.0.111. pycmore accepts any build of 9.3.
SUPPORTED_VERSION = (9, 3)

#: The screen sizes of the CM5 panels, from `HMIType.ini` in the C-more 9.03 install folder.
PANEL_SIZES = ((480, 272), (800, 480), (1024, 600), (1280, 800), (1366, 768), (1920, 1080))
#: The commands of `pycmore` that only read the open project and its database.
READING = ("status", "list", "get", "pull", "diff")
# Text10 to Text32 of an alarm. Only C-more 9.03 has these columns, and it leaves them empty.
_LATE_TEXTS = frozenset(f"Text{n}" for n in range(10, 33))


@dataclass(frozen=True)
class Limits:
    """The limits of the tags and messages of a program that takes less than C-more 9.03.

    Such a program also writes tag names in capitals. A message has one text of printable ASCII
    characters, a text color, a size and a beep, and nothing else.
    """

    tag_name: int  # The most characters in the name of a tag.
    string: int  # The most characters in a string tag.
    message_number: int  # The highest number of a message.
    message_text: int  # The most characters in the text of a message.
    message_sizes: tuple[str, ...]  # The sizes of a message by their numbers.
    beeps: int  # The most beeps of a message.


@dataclass(frozen=True)
class Dialog:
    """A dialog that `push` opens with a WM_COMMAND and closes with its OK button."""

    command: int
    title: str
    name: str  # What a message calls it, in the middle of a sentence.
    key: str  # Its name in the output of `--json`.
    # Whether it shows settings of the project. Then pycmore presses OK only if they did not change
    # while the dialog was open.
    settings: bool = False


@dataclass(frozen=True)
class AutoSave:
    """How a program saves a changed project by itself, at an interval that the user sets."""

    place: str  # Where the user finds the setting.
    suffix: str  # The suffix of the copy that its Backup Save makes of the old project.


@dataclass(frozen=True)
class Editor:
    """A version of a program that edits C-more projects.

    The fields up to `ignored_classes` are what a session on a hidden desktop needs too. The others
    describe an open project to the `pycmore` command. Their defaults are those of C-more 9.03.
    """

    name: str
    exe: Path
    version: tuple[int, int]  # The first two numbers of the file version.
    title: str  # The main frame's title with no project open.
    open_title: str  # The start of that title while a project is open.
    folder: str  # The start of the name of its working folder in %TEMP%.
    suffix: str  # The suffix of the projects that it saves.
    # A regular expression that matches the start of its DisplayName in Windows' list of installed
    # programs.
    installed_name: str = field(kw_only=True)
    start_dialog: str = "Start a Project"  # The start of the title of its first dialog.
    # Classes of windows that it has and that no session has to answer.
    ignored_classes: frozenset[str] = frozenset()
    key: str = "cm5"  # Its name in `.pycmore/base.json` and in the output of `--json`.
    product: str = "C-more"  # Its name in a message.
    release: str = "9.03"
    # The commands of `pycmore` that work on a project that is open in it.
    commands: tuple[str, ...] = (*READING, "screenshot", "push", "undo", "add-screens")
    # The WM_COMMAND that opens its Tag Name Database, and the start of the class of the buttons
    # there, in lower case.
    tag_name_database: int = 40396
    button_class: str = "windowsforms10.button."
    # The dialog whose OK makes it ask to save the project, or None if OK in the Tag Name Database
    # does that.
    save_dialog: Dialog | None = None
    # Its Auto Save, or None if no run has shown what Auto Save does with a push.
    auto_save: AutoSave | None = None
    # What it counts in `Tag.Ref`.
    counted_uses: str = "screens, events and messages"
    # The numbers of the user's tags. The system tags have the other numbers. In the fixture project of
    # C-more 9.03, the system tags have 1 to 655. In EA9 and C-more Micro, they start at 30001.
    user_tag_ids: range = range(10001, 2**31)
    # The protocols of the PLCs whose tags `push` writes.
    click_protocols: tuple[int, ...] = (CLICK_PROTOCOL,)
    # The limits of its tags and messages, or None if they are those of C-more 9.03.
    limits: Limits | None = None
    # The `text_size` of a message in `messages.json` that has none.
    message_size: int = 12
    # The columns that its database lacks, by table.
    missing_columns: Mapping[str, frozenset[str]] = field(default_factory=dict, hash=False)
    # The kinds of record that its database does not have, each with a sentence for the user.
    missing_kinds: Mapping[str, str] = field(default_factory=dict, hash=False)
    # The colors by their numbers, or None if a color is an ARGB number.
    palette: tuple[str, ...] | None = None
    # The function of pycmore that writes screens for it, and the suffix of the files of that function.
    writer: str = "write_ea9"
    screens_suffix: str = ".eap9"
    # What an import of screens does. `add-screens` goes by these, and docs/research/screen-import-tags.md
    # has the runs. Whether it adds a second tag if only the data count of a number differs.
    compares_counts: bool = False
    # Whether it adds a recipe sheet whose name is taken under another name. If not, it leaves the sheet out.
    renames_sheets: bool = False
    # Whether a button still goes to its screen if the import gives that screen another number.
    keeps_links: bool = True
    # The sizes of its panels, if pycmore can measure the open screen, and the start of the class of the window
    # that shows the screen. Without the class, `canvas` finds the window.
    panel_sizes: tuple[tuple[int, int], ...] = PANEL_SIZES
    view_class: str = ""

    @property
    def exe_name(self) -> str:
        """The file name of `exe`, such as "EA-PGM.exe"."""
        return PureWindowsPath(self.exe).name

    @property
    def full_name(self) -> str:
        """The product with its release, such as "C-more 9.03"."""
        return f"{self.product} {self.release}"

    @property
    def title_start(self) -> str:
        """The start of the main frame's title in any version, such as "C-more HMI (Ver"."""
        return self.open_title.partition("(Ver")[0] + "(Ver"

    def shows(self, title: str) -> bool:
        """Return whether *title* is that of its main frame, with a project open or without."""
        return title.startswith(self.title_start) or title == self.title

    def color(self, number: int) -> Color:
        """Return the color that the database has as *number*.

        Raises:
            ValueError: *number* is not a color of this program.
        """
        if self.palette is None:
            return Color.from_cmore(number)
        if not 0 <= number < len(self.palette):
            raise ValueError(f"its color {number} is not in the palette of {self.product}")
        return Color(*bytes.fromhex(self.palette[number]))

    def color_number(self, color: Color) -> int:
        """Return the number that the database has for *color*.

        Raises:
            ValueError: *color* is not a color of this program.
        """
        if self.palette is None:
            return color.to_cmore()
        numbers = range(len(self.palette))
        for number in numbers:
            if self.color(number) == color:
                return number

        def distance(number: int) -> int:
            other = self.color(number)
            pairs = ((color.red, other.red), (color.green, other.green), (color.blue, other.blue))
            return sum((a - b) ** 2 for a, b in pairs)

        closest = self.palette[min(numbers, key=distance)].upper()
        raise ValueError(
            f"is not one of the {len(self.palette)} colors of {self.product}. The closest one is "
            f"#{closest}"
        )


CM5 = Editor(
    "EA-PGM 9.03",
    EA_PGM,
    SUPPORTED_VERSION,
    "C-more HMI (Ver9.03)",
    "C-more HMI (Ver9.03)",
    "CMv9",
    ".cmpv",
    installed_name=r"C-more HMI Ver\d",
)
EA9 = Editor(
    "EA-PGM 6.80",
    Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\EA-PGM.exe"),
    (6, 80),
    "C-more",
    "C-more Programming Software (Ver6.80)",
    "EA9",
    ".eap9",
    installed_name=r"C-more Programming Software Ver\d",
    key="ea9",
    product="C-more EA9",
    release="6.80",
    commands=(*READING, "push", "undo", "add-screens"),
    auto_save=AutoSave("File > Auto Save and Backup", ".bak9"),
    user_tag_ids=range(1, 30001),
    missing_columns={"AlarmActionAlarm": _LATE_TEXTS},
    palette=PALETTE,
    renames_sheets=True,
    keeps_links=False,
    panel_sizes=tuple(sorted({(size.width, size.height) for size in EA9_PANELS.values()})),
    view_class="AfxFrameOrView",
)
MICRO_LIMITS = Limits(
    tag_name=40,
    string=40,
    message_number=255,
    message_text=128,
    message_sizes=(
        "6x6",
        "6x6 bold",
        "6x8",
        "8x16",
        "16x16",
        "32x16",
        "32x32",
        "4x6",
        "8x32",
        "8x64",
        "16x32",
        "16x64",
        "32x64",
    ),
    beeps=10,
)
MICRO = Editor(
    "EA1-PGM 4.51",
    Path(r"C:\Program Files (x86)\AutomationDirect\C-more micro\EA1-PGM.exe"),
    (4, 51),
    "C-more micro",
    "C-more micro (Ver4.51.0.0)",
    "C-more micro",
    ".mgp",
    "Step 1",
    # A window of Internet Explorer with no size, which it has while a project is open.
    frozenset({"Internet Explorer_Hidden"}),
    installed_name=r"C-more micro Programming Software",
    key="micro",
    product="C-more Micro",
    release="4.51",
    commands=(*READING, "push", "undo", "add-screens"),
    tag_name_database=40397,
    button_class="tbutton",
    save_dialog=Dialog(40438, "Project Option", "Project Option", "project_option", settings=True),
    auto_save=AutoSave("Project Option", ".bak"),
    counted_uses="screens and alarms",
    user_tag_ids=range(1, 30001),
    click_protocols=(CLICK_PROTOCOL, SERIAL_CLICK_PROTOCOL),
    limits=MICRO_LIMITS,
    message_size=3,  # 8x16, the default of `MicroMessage` too.
    missing_kinds={
        "events": "C-more Micro writes the alarms only into the saved .mgp file, so pycmore cannot "
        "read them from the open project."
    },
    palette=PALETTE,
    writer="write_micro",
    screens_suffix=".mgp",
    compares_counts=True,
    keeps_links=False,
    # C-more Micro shows a small screen at 200%, so the picture does not tell the size of the panel.
    panel_sizes=(),
)
#: Every program that pycmore drives, by its `key`.
EDITORS = {editor.key: editor for editor in (CM5, EA9, MICRO)}


def program_name(exe: Path) -> str:
    """Return the file name of *exe* in lower case, such as "ea-pgm.exe"."""
    # The tests run on Linux too, where a Path does not split at a backslash.
    return PureWindowsPath(exe).name.casefold()


#: The names of the programs, in lower case. C-more 9.03 and the EA9 editor have the same name.
PROGRAMS = frozenset(program_name(editor.exe) for editor in EDITORS.values())


def closest_editor(exe: Path | None, version: tuple[int, ...] | None) -> Editor:
    """Return the program that is most like the file *exe* with the file version *version*.

    The name of the file counts first, then the first number of the version. If neither matches,
    return `CM5`.
    """
    named = [e for e in EDITORS.values() if exe and program_name(e.exe) == program_name(exe)]
    same = [e for e in named if version and e.version[0] == version[0]]
    return next(iter(same or named), CM5)
