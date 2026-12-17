# Changelog

## Unreleased

### Added

- `read_language_xls` and `write_language_xls` read and write C-more's Language Edit `.xls` file. A row is a `LanguageRow`: a `LanguageKey` (screen, name, property) and the text in each of the nine languages.

### Changed

- pycmore now depends on xlrd 2.0 or later, to read the `.xls` files that C-more exports.
