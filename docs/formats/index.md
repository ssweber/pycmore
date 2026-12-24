# File formats

These notes describe each file that C-more Programming Software 9.03 exports and imports: its columns, its limits and what C-more did with it. You need them if you write such a file yourself, or if you want to know why a pycmore function refuses a value. To read and write the files with pycmore, start with [Files from Python](../guides/files.md).

| Note | File | In C-more |
|---|---|---|
| [Tags](tags.md) | CSV | Tag Name Database, Import and Export |
| [Messages](messages.md) | `.xls` | Message Database, Import and Export |
| [Events](events.md) | `.xls` | Event Manager, Import and Export, in the Simple (Alarm Only) and All layouts |
| [Language Edit](language.md) | `.xls` | File, Import and Export, Language Edit |
| [CLICK nicknames](click.md) | CSV | Tag Name Database, Import, with CSV Format CLICK |

The File menu of C-more Micro 4.51 can export and import tags and messages too. [Tags](tags.md#the-csv-of-c-more-micro) and [Messages](messages.md#the-file-of-c-more-micro) say how its files differ. Its menus have no Event Manager and no Language Edit file. It exports the texts of its alarms, but it cannot import them.

## Where the facts come from

AutomationDirect does not document these files. The notes rest on files that C-more 9.03 wrote and on what it did when it imported files that pycmore wrote. They are in the repository, under [tests/fixtures/cmore/v9.03](https://github.com/ssweber/pycmore/tree/main/tests/fixtures/cmore/v9.03). A path in a note that starts with `tests/` is a path in the repository. The notes use these names:

| Name | What it is |
|---|---|
| Fixture | A file that C-more wrote, or a C-more project. pycmore's tests read it. |
| Round trip | One import of a file that pycmore wrote, and the export after it. A test compares the two. The [round trip README](https://github.com/ssweber/pycmore/blob/main/tests/fixtures/cmore/v9.03/roundtrip/README.md) lists the runs. |
| Candidate | The file that a round trip imported. |
| Runner | The development tool in `devtools/` that drives C-more for the round trips. |
| Go/no-go Q1 to Q7 | The first questions that were put to C-more. The [go/no-go README](https://github.com/ssweber/pycmore/blob/main/tests/fixtures/cmore/v9.03/go-no-go/README.md) has the answers. |
| Issue #16, for example | An [issue of the repository](https://github.com/ssweber/pycmore/issues). |
| Jet | The Windows database driver through which C-more reads and writes these files. |

The round trips used projects for the panels CM5-T4W and CM5-T7W. A note says so if a fact is known for only one of them.
