# Changelog

## Unreleased

### Added

- `read_language_xls` and `write_language_xls` read and write C-more's Language Edit `.xls` file. A row is a `LanguageRow`: a `LanguageKey` (screen, name, property) and the text in each of the nine languages.
- `read_tag_csv`, `write_tag_csv` and `format_tag_csv` read and write the Tag Name Database CSV that C-more exports. `format_tag_csv` returns the bytes that C-more wrote for the same tags. `Tag` is the record.

### Changed

- pycmore now depends on xlrd 2.0 or later, to read the `.xls` files that C-more exports.
