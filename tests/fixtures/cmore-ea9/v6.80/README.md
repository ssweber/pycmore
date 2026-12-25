# Files that the EA9 editor 6.80 wrote

The EA9 editor (EA-PGM file version 6.80) exported these files on December 24, 2026, on a hidden desktop. `write_project` in `tests/ea9_tables.py` wrote the project. Nobody typed the tags, the message and the event in the dialogs of the editor. `test_ea9` in `tests/test_cli_programs_live.py` makes the exports again and compares them with these files.

| File | Export |
| --- | --- |
| `tags.CSV` | Tag Name Database, with all tags |
| `messages.XLS` | Message Database |
| `events-simple.XLS` | Event Manager, `Simple(Alarm)` |
| `events-all.XLS` | Event Manager, `All` |

The records have the values of `TAGS`, `MESSAGE` and `ALARM` in `tests/ea9_tables.py`. The color cells have numbers of the EA9 palette:

| Record | Text color | Back color |
| --- | --- | --- |
| Message 5 | 24 (yellow) | 12 (grey) |
| Event 1 | 0 (black) | 24 (yellow) |

The Message Database of the editor showed the message in yellow on grey. C-more 9.03 writes ARGB numbers in these cells, such as `-16777216` for black.
