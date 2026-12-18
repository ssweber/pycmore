# Changelog

## Unreleased

The first release with any features: v0.0.1 is an empty package. The `pycmore` command changes the tags, messages and alarm events of a project that is open in C-more 9.03, and saves pictures of its screens. The Python functions read and write C-more's import and export files. The [documentation](https://pyrung.com/pycmore/) starts with a quickstart and lists the known limits.

### Added

- `pycmore pull`, `diff` and `push` change an open project through a folder of text files. `push` backs up the project's database first, never deletes a record, and leaves it to you to save the project in C-more. `push --dry-run` fails if a push would refuse. `status`, `list` and `get` show the project. See [The pycmore command](https://pyrung.com/pycmore/guides/command/).
- `pycmore pull` backs up the folder's files before it replaces a record that only they hold, and `pycmore restore` puts them back. See [Backups of your edits](https://pyrung.com/pycmore/guides/command/#backups-of-your-edits).
- `pycmore screenshot` saves the screen that C-more shows as a PNG file. `--screen N` saves another screen, and `--all DIR` saves every screen. See [Screen pictures](https://pyrung.com/pycmore/guides/screenshots/).
- `pycmore add-nicknames` adds the tags of a CLICK nickname CSV to the folder, and updates the address of a tag that moved. `tags_from_nicknames` and `click_tag` build the same tags in Python. They leave out CLICK's own system nicknames, so a full CLICK export works. All three need `pip install "pycmore[click]"`. See [CLICK nicknames](https://pyrung.com/pycmore/guides/nicknames/).
- `read_tags_csv`, `write_tags_csv` and `format_tags_csv` read and write the CSV file of C-more's Tag Name Database as `Tag` records. See [Files from Python](https://pyrung.com/pycmore/guides/files/).
- `read_events_xls` and `write_events_xls` read and write the Event Manager's Simple (Alarm Only) file. `read_events_all_xls` and `write_events_all_xls` use the All layout, with every trigger and action. An `Event` holds one trigger, such as a `TagTrigger`, and its actions, such as an `AlarmAction`.
- `read_messages_xls` and `write_messages_xls` read and write the Message Database as `Message` records, with a text for each of C-more's nine languages.
- `read_language_xls` and `write_language_xls` read and write Language Edit, the texts of a whole project in nine languages. `set_language_text` changes one language and keeps the others. An import that changes language 1 of an object's OffText can crash C-more 9.03: see [Known limits](https://pyrung.com/pycmore/limits/#language-edit-can-crash-c-more).
- The writers raise `ValueError` and write nothing for a value that C-more refused or dropped when it was tested, such as a message number above 999. `write_tags_csv` also refuses a tag that has an address but no PLC device. Pass `check_limits=False` to write it anyway.
