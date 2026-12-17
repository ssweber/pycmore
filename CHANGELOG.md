# Changelog

## Unreleased

### Added

- `read_messages_xls`, `write_messages_xls` and `format_messages_rows` read and write C-more's Message Database `.xls` file. A row is a `Message`: the number, the text in each of nine languages, the colors, the blink flags, the text size, Log and the sound. An embedded tag value stays in the text as markup.
- `read_language_xls` and `write_language_xls` read and write C-more's Language Edit `.xls` file. A row is a `LanguageRow`: a `LanguageKey` (screen, name, property) and the text in each of the nine languages.
- `read_tag_csv`, `write_tag_csv` and `format_tag_csv` read and write the Tag Name Database CSV that C-more exports. `format_tag_csv` returns the bytes that C-more wrote for the same tags. `Tag` is the record.
- `read_events_xls` and `write_events_xls` read and write the Event Manager file of C-more's Simple (Alarm Only) layout as `Event` objects, each with a `TagTrigger` and an `AlarmAction`. `Color` converts C-more's signed 32-bit color integers.
- `tags_from_nicknames` returns the `Tag` objects that C-more's CLICK import preset creates from a CLICK nickname file. It takes pyclickplc's `AddressRecord` objects, so install `pycmore[click]`. It raises `ValueError` for a named record in the CT, SC, DH, XD, YD, TD, CTD or SD bank, because no C-more file shows what the preset does with those banks.

### Changed

- pycmore now depends on xlrd 2.0 or later, to read the `.xls` files that C-more exports.
