# Changelog

## Unreleased

### Added

- `read_language_xls` and `write_language_xls` read and write C-more's Language Edit `.xls` file. A row is a `LanguageRow`: a `LanguageKey` (screen, name, property) and the text in each of the nine languages.
- `read_tag_csv`, `write_tag_csv` and `format_tag_csv` read and write the Tag Name Database CSV that C-more exports. `format_tag_csv` returns the bytes that C-more wrote for the same tags. `Tag` is the record.
- `read_events_xls` and `write_events_xls` read and write the Event Manager file of C-more's Simple (Alarm Only) layout as `Event` objects, each with a `TagTrigger` and an `AlarmAction`. `Color` converts C-more's signed 32-bit color integers.

### Changed

- pycmore now depends on xlrd 2.0 or later, to read the `.xls` files that C-more exports.
