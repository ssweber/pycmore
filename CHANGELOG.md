# Changelog

<!-- Entries follow the CHANGELOG rule in the bob plugin's `writing` skill. -->

## Unreleased

### Added

- `pycmore add-screens` checks the tags of an `.eap9` file against the project that is open in C-more, before you import its screens. It lists every tag for which C-more would add a second one, such as `Pump1_Cmd(1)`. It adds the tags that the project lacks to the workspace. [Guide](https://pyrung.com/pycmore/guides/command/#check-screens-before-an-import)
- `pycmore convert-screens` makes a `.cmpv` file from an `.eap9` file that pycmore wrote. You can import its screens and tags into your project with C-more 9.03. The Python module that writes `.eap9` files, `pycmore.ea9`, is not public yet and can change. [Guide](https://pyrung.com/pycmore/guides/command/#convert-screens)

### Fixed

- If `pycmore add-nicknames` cannot write `tags.csv`, such as on a full disk, the file stays as it was. If you save the file while the command runs, the command writes nothing and asks you to run it again.
- `pycmore push` and `diff` now name every tag whose name or string length C-more would refuse. 0.1.0 named only the first of them. They now also refuse a tag with an empty name, and a `data_count` or an array number outside 0 to 32767. 0.1.0 did not check these.
- `pycmore push`, `diff` and `add-nicknames` now refuse a color with a line break after it, such as `"#112233\n"`. 0.1.0 accepted it and read another color.

## 0.1.0 - 2026-12-18

The first release. Edit the tags, messages and alarms of the project that you have open in C-more 9.03 as text. The [quickstart](https://pyrung.com/pycmore/getting-started/quickstart/) shows how.

### Added

- **Edit an open project:** `pycmore pull`, `diff` and `push`. `status`, `list` and `get` show the project. `pycmore undo` takes the last push back out. `pycmore restore` brings back edits that a `pull` replaced. [Guide](https://pyrung.com/pycmore/guides/command/)
- **CLICK nicknames as tags:** `pycmore add-nicknames`. [Guide](https://pyrung.com/pycmore/guides/nicknames/)
- **Screen pictures:** `pycmore screenshot`, for one screen or all of them. [Guide](https://pyrung.com/pycmore/guides/screenshots/)
- **C-more's import and export files from Python:** tags, events, messages and Language Edit. [Guide](https://pyrung.com/pycmore/guides/files/)

See also the [known limits](https://pyrung.com/pycmore/limits/).
