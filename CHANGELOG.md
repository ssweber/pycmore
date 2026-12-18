# Changelog

## Unreleased

### Added

- `read_tags_csv`, `write_tags_csv` and `format_tags_csv` read and write the Tag Name Database CSV that C-more exports. `format_tags_csv` returns the text of the file that C-more wrote for the same tags. A row is a `Tag`, and its data type is a `TagDataType`.
- `read_events_xls`, `write_events_xls` and `format_events_xls` read and write the Event Manager file in C-more's Simple (Alarm Only) layout, and `read_events_all_xls`, `write_events_all_xls` and `format_events_all_xls` in the All layout, with every trigger and action of each event. An `Event` holds a trigger (`TagTrigger`, `ScheduleTrigger`, `ScreenTrigger` or `TagCombinationTrigger`) and a tuple of actions, such as `AlarmAction`, `TagAction` or `MathAction`. The All writer refuses an `FTPAction` unless you pass `check_limits=False`, because C-more refused every FTP action that a run imported.
- `read_messages_xls`, `write_messages_xls` and `format_messages_xls` read and write C-more's Message Database `.xls` file. A row is a `Message`: the number, the text in each language, the colors, the blink flags, the text size, Log and the sound. An embedded tag value stays in the text as markup.
- `read_language_xls`, `write_language_xls` and `format_language_xls` read and write C-more's Language Edit `.xls` file. A row is a `LanguageRow`: a `LanguageKey` (screen, name, property) and the text in each language. The writers refuse a screen object's row with an empty Language 1, unless you pass `allow_empty_object_text=True`, because EA-PGM ended after importing one. They accept an empty Language 1 in the Title or Text row of a Message Box action (`LanguageRow.kind` is `"message_box"`), as C-more exports it. They do not check the length of those rows.
- Every reader returns a dict keyed by tag name, event number, message number or `LanguageKey`, in file order. Every writer accepts that dict or any iterable of records, refuses two records with the same key and returns the number of records written. Each `format_*` function returns the file's content: text for the tag CSV and bytes for an `.xls` file.
- `Message`, `AlarmAction` and `LanguageRow` hold one text for each of the `LANGUAGES` (9) languages. If you give fewer, the rest are "". `set_language_text` returns records with one language's text changed and every other language kept.
- `click_tag` returns the `Tag` that C-more's CLICK import preset creates for one nickname and address. `tags_from_nicknames` returns the tags for pyclickplc's `AddressRecord` objects. Both need pyclickplc (`pip install pycmore[click]`). Pass the device name and protocol id as keyword arguments. Both raise `ValueError` for a named address in the CT, SC, DH, XD, YD, TD, CTD or SD bank, because no C-more run has shown what the preset does with those banks.
- `Color` converts C-more's signed 32-bit color integers.
- The `pycmore` command reads and changes the tags, messages and alarm events of the project that you have open in C-more 9.03 on Windows. `pull`, `diff` and `push` work through a folder, and `push` backs up the project's database and never deletes. `screenshot` saves the screen that C-more shows, the screen that you name with `--screen N`, or every screen with `--all DIR`. Save the project in C-more after a push. See [docs/cli.md](docs/cli.md).
- `pycmore add-nicknames NICKNAMES.csv DIR` adds the tags of a CLICK nickname CSV to a workspace, and updates the address of a tag that moved. Then `pycmore push DIR` writes them into C-more. It needs pyclickplc (`pip install pycmore[click]`). See [docs/cli.md](docs/cli.md#add-nicknames).
- The format notes in `docs/formats/` list the limits that C-more 9.03's imports showed on a CM5-T4W and a CM5-T7W project, such as message numbers up to 999 and tag names up to 128 characters. The Simple event import drops an event numbered 1000 or more without a row in its import log.
- The tag, event, message and Language Edit writers raise `ValueError` for a value past a limit that C-more refused or dropped in a round trip, and write nothing. The message names the record, the field, the value's size and the limit. Pass `check_limits=False` to write the value anyway.

### Changed

- pycmore now depends on xlrd 2.0 or later, to read the `.xls` files that C-more exports.
