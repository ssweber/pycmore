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

EA_PGM = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\EA-PGM.exe")
# EA-PGM.exe of C-more 9.03 has the file version 9.3.0.111. pycmore accepts any build of 9.3.
SUPPORTED_VERSION = (9, 3)

#: The commands of `pycmore` that only read the open project and its database.
READING = ("status", "list", "get", "pull", "diff")
# Text10 to Text32 of an alarm. Only C-more 9.03 has these columns, and it leaves them empty.
_LATE_TEXTS = frozenset(f"Text{n}" for n in range(10, 33))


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
    start_dialog: str = "Start a Project"  # The start of the title of its first dialog.
    # Classes of windows that it has and that no session has to answer.
    ignored_classes: frozenset[str] = frozenset()
    key: str = "cm5"  # Its name in `.pycmore/base.json` and in the output of `--json`.
    product: str = "C-more"  # Its name in a message.
    release: str = "9.03"
    # The commands of `pycmore` that work on a project that is open in it.
    commands: tuple[str, ...] = (*READING, "screenshot", "push", "undo", "add-screens")
    # The WM_COMMAND that opens its Tag Name Database.
    tag_name_database: int = 40396
    # The numbers of the user's tags. The system tags have the other numbers. In the fixture project of
    # C-more 9.03, the system tags have 1 to 655. In EA9 and C-more Micro, they start at 30001.
    user_tag_ids: range = range(10001, 2**31)
    # The columns that its database lacks, by table.
    missing_columns: Mapping[str, frozenset[str]] = field(default_factory=dict, hash=False)
    # The kinds of record that its database does not have, each with a sentence for the user.
    missing_kinds: Mapping[str, str] = field(default_factory=dict, hash=False)
    # The colors by their numbers, or None if a color is an ARGB number.
    palette: tuple[str, ...] | None = None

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


CM5 = Editor(
    "EA-PGM 9.03",
    EA_PGM,
    SUPPORTED_VERSION,
    "C-more HMI (Ver9.03)",
    "C-more HMI (Ver9.03)",
    "CMv9",
    ".cmpv",
)
EA9 = Editor(
    "EA-PGM 6.80",
    Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\EA-PGM.exe"),
    (6, 80),
    "C-more",
    "C-more Programming Software (Ver6.80)",
    "EA9",
    ".eap9",
    key="ea9",
    product="C-more EA9",
    release="6.80",
    commands=READING,
    user_tag_ids=range(1, 30001),
    missing_columns={"AlarmActionAlarm": _LATE_TEXTS},
    palette=PALETTE,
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
    key="micro",
    product="C-more Micro",
    release="4.51",
    commands=READING,
    tag_name_database=40397,
    user_tag_ids=range(1, 30001),
    missing_kinds={
        "events": "C-more Micro writes the alarms only into the saved .mgp file, so pycmore cannot "
        "read them from the open project."
    },
    palette=PALETTE,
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
