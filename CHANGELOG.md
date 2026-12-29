# Changelog

<!-- Entries follow the CHANGELOG rule in the bob plugin's `writing` skill. -->

## Unreleased

Write the screens of a CM5, an EA9 panel or a C-more Micro in Python, look at them in your browser, and import them into your project. pycmore can also turn the screens of an old EA9 or C-more Micro project into such a script. `pycmore pull`, `diff`, `push` and `undo` now also work on a project that is open in the EA9 editor or in C-more Micro. In C-more Micro, they leave out the alarms. Read Breaking changes before you upgrade, also if you use only the commands. If you want to write a screen, start with [Your first screen](https://pyrung.com/pycmore/getting-started/first-screen/).

### Breaking changes

- `Device` describes a PLC and makes its tags. `click_tag`, `tags_from_nicknames` and their module `pycmore.click` are gone, and so are the arguments `device_name` and `protocol_id` of `Tag`. Change an old script like this:
  - `click_tag("Jog", "C1")` becomes `plc.tag("Jog", "C1")`, with `plc = Device("click")` above it.
  - `tags_from_nicknames(read_csv("nicknames.csv"))` becomes `plc.read_nicknames("nicknames.csv")`.
  - `Tag("Jog", "Discrete", "C1", device_name="LINE2", protocol_id=113)` becomes `Device("click", "LINE2").tag("Jog", "C1")`. For `protocol_id=107`, write `Device("click serial", "LINE2")`.
  - `tag.device_name` becomes `tag.device.name`, and `tag.protocol_id` becomes `tag.device.protocol`. `tag.device` is `None` for an internal tag.
- `Tag` now raises `ValueError` for an address without a PLC. 0.1.0 checked this only when it wrote the file.
- `write_tags_csv` and `format_tags_csv` now raise `ValueError` if two PLCs have one name, or if a CLICK, a Productivity or a Do-more has a name that is not 1 to 8 letters, digits or `_`. Give the PLC another name. To keep the name, pass `check_limits=False`.
- pycmore now has the license MPL-2.0. 0.1.0 had the MIT license. If you give somebody a program that contains pycmore, read [what the license asks of you](https://github.com/ssweber/pycmore#license).
- `LanguageKey` now raises `ValueError` for a property with several texts, such as `OnTextArray`, if you pass no `index`. 0.1.0 accepted it, and C-more then changed the first text. Pass `index=0` for the first text.
  - `read_language_xls` refuses a file that 0.1.0 wrote for such a text. Write the file again with the index.
- `write_language_xls` and `format_language_xls` now raise `ValueError` if a text in any of the nine languages is longer than C-more imports. 0.1.0 checked only language 1. Shorten the text, or pass `check_limits=False`. [Limits](https://pyrung.com/pycmore/formats/language/#what-import-does)
- `read_language_xls` now raises `ValueError` if Key4 of a text that is not one of several ends with a number, such as `0000000005|1`, and the number is none of its texts. 0.1.0 ignored Key4. Export the file from C-more again.
- `write_messages_xls` and `format_messages_xls` now raise `ValueError` for a `text_size` outside 1 to 500 and a `sound_repeat` outside 0 to 10. `pycmore push` refuses them too. 0.1.0 accepted them, and C-more refuses such a message at the import. Change the value, or pass `check_limits=False` to the functions.
- `pycmore status`, `list`, `get` and the first `pull` into a folder now also see C-more EA9 and C-more Micro. If one of them is open beside C-more 9.03, these commands list both and stop. 0.1.0 used C-more 9.03. Pick one with `--pid` or `--hwnd`.
- `pycmore pull` now refuses if the folder is from a project with another name. 0.1.0 replaced its files if you had no unpushed edits. Pull into another folder. If you gave the project a new name with Save Project As, pass `--force` once.
- `pycmore add-nicknames` now also counts a CLICK on the serial port. If your project has a CLICK on Ethernet and one on the serial port, pass `--device NAME`. Without it, the command uses the one whose tags are in the workspace, and stops if the workspace has tags of both or of neither. 0.1.0 always used the one on Ethernet.
- `read_tags_csv` now raises `ValueError` for a line break in a cell, and for a row in which only one of DeviceName and ProtocolID is that of an internal tag. 0.1.0 read such a file. Export it from C-more again.

### Added

- `pycmore.screens` builds the screens of a panel in Python: every CM5 panel, the EA9 panels, the EA3-T4CL and the EA3-T6CL, in landscape or in portrait. It saves a picture of each screen, which can show values that you give your tags. The module can still change in any release. [Guide](https://pyrung.com/pycmore/guides/screens/)
  - `write_ea9` writes an `.eap9` file, which the EA9 editor 6.80 [imports](https://pyrung.com/pycmore/guides/screens-import/#import-into-an-ea9-project). `write_micro` writes an `.mgp` file for C-more Micro 4.51, also with messages and alarms.
  - `pycmore convert-screens` makes a `.cmpv` file from the `.eap9` file, and you import it into C-more 9.03. It needs C-more 9.03 on your computer. [Guide](https://pyrung.com/pycmore/guides/command/#convert-screens)
  - If you pass your project as `workspace=`, the file has the PLCs of that project with their numbers, so the import can find your tags. Run `pycmore add-screens` before the import, because a tag with another address still becomes a second tag. If 0.1.0 wrote the folder, pull again first.
  - You can set the frames, the fonts and the colors in Python or in the file `pycmore.toml`. `font="grow"` makes the texts of a button, a row or a screen [as large as they fit](https://pyrung.com/pycmore/guides/screens-look/#as-large-as-it-fits).
  - The [cheat sheet](https://pyrung.com/pycmore/guides/cheatsheet/) has every object with a short call, and says which ones work on a C-more Micro.
- `pycmore write-script` writes a Python script that makes the screens of an old `.eap9` project of the EA9 editor or an old `.mgp` project of C-more Micro. Change the script, run it and import the new screens into your project. A run warns if a new screen lacks the password of the old one. `write_script` does the same in Python with the result of `read_ea9` or `read_micro`. [Guide](https://pyrung.com/pycmore/guides/screens-old-project/)
- `pycmore add-screens` checks the tags of an `.eap9` or `.mgp` file against your open project before you import its screens. It lists every tag for which the import would add a second one, such as `Pump1_Cmd(1)`, and every recipe sheet or message that would come out wrong. It adds the tags and messages that the project lacks to the workspace. [Guide](https://pyrung.com/pycmore/guides/command/#check-screens-before-an-import)
- `pycmore status`, `list`, `get`, `pull` and `diff` now also work on a project that is open in the EA9 editor 6.80 or in C-more Micro 4.51. `push` and `undo` work in both too, but in C-more Micro only for tags and messages. In `--json`, the new key `program` says which program it is. [Guide](https://pyrung.com/pycmore/guides/command/#ea9-and-c-more-micro)
  - After a `push` or an `undo`, both programs ask to save when you close the project. If Auto Save is on, they also write the change into your project file without asking. Read what Auto Save does in [EA9](https://pyrung.com/pycmore/limits/#ea9-may-save-a-push-by-itself) and in [C-more Micro](https://pyrung.com/pycmore/limits/#c-more-micro-may-save-a-push-by-itself).
  - `screenshot` still needs C-more 9.03. `pull` cannot get the alarms of a C-more Micro project.
- `Device` also makes the tags of a [Productivity](https://pyrung.com/pycmore/guides/screens-tags/#a-productivity) and of a [Do-more or a BRX](https://pyrung.com/pycmore/guides/screens-tags/#a-do-more). `read_tags` reads the file that the Productivity Suite writes when you save, or the C-more tags that Do-more Designer exports with "Built-ins Only".
- `pycmore push` and `undo` now also work with the tags of a Productivity, a CLICK on the serial port, a DirectLOGIC, a Do-more, a Modbus TCP device, a MicroLogix and a Siemens S7. 0.1.0 refused to add or change such a tag. [Which addresses](https://pyrung.com/pycmore/formats/tags/#bits-and-parts-of-an-address)
- `pycmore check-languages` checks the translations in a Language Edit file against an `.eap9` file, before you import them into C-more. It lists each translation that does not fit, that is empty, that its font cannot show or whose object has another name now. [Guide](https://pyrung.com/pycmore/guides/command/#check-translations)
- `pycmore pull` now also writes two files for an AI agent into the folder: `AGENTS.pycmore.md`, a guide to the folder, and `cmore-cheatsheet.md`, the cheat sheet for screens. If the folder has no `AGENTS.md` or no `CLAUDE.md`, `pull` creates it with a link to the guide. `write-script` writes the two files too. `--no-agents` leaves all of this out. [Guide](https://pyrung.com/pycmore/guides/command/#work-with-an-ai-agent)
- `read_tags_csv` now also reads the tag CSV that C-more Micro 4.51 exports. C-more Micro imports the file of `write_tags_csv`, but it writes the names in capitals. [What differs](https://pyrung.com/pycmore/formats/tags/#the-csv-of-c-more-micro)
- `LanguageKey` now has a fourth field, `index`, for an object with several texts, such as a selector. [Guide](https://pyrung.com/pycmore/guides/files/#translate-a-project)

### Changed

- `pycmore pull`, `diff`, `push` and `undo` now work without a folder name inside a workspace: `cd plant`, then `pycmore push`.
- If a record is not valid, `pycmore diff` now also lists every change. 0.1.0 listed only the records that are not valid.
- `pycmore diff` now says so if your edits change the data type of a tag. `diff --json` has the new key `push_counts_uses`.

### Fixed

- `write_tags_csv` and `format_tags_csv` now accept a string of a Productivity with an odd number of characters, as C-more 9.03 does. 0.1.0 raised `ValueError`.
- `pycmore pull` now also writes a tag that uses one bit of a word or a part of a timer to `tags.csv`, such as `V10/03` or `T4:0.DN`. 0.1.0 left it out.
- `read_events_xls`, `read_events_all_xls` and `read_messages_xls` now return the right colors of a file that the EA9 editor exported. 0.1.0 returned invisible colors. If every color in a file from C-more 9.03 has an ARGB number from 0 to 127, and so is invisible, the functions now return EA9 colors for it too. The functions that write these files now raise `ValueError` if every color is invisible and would be read as an EA9 color. [Colors in a file from the EA9 editor](https://pyrung.com/pycmore/formats/events/#colors-in-a-file-from-the-ea9-editor)
- `read_language_xls` and `write_language_xls` now read and write the texts of a selector, a valve, a trend and a text display with states. 0.1.0 could not read an export with one of them. `write_language_xls` now also accepts an empty language 1 of a screen object if it was empty in the file that you read. C-more exports one for a box with no text.
- `read_language_xls` and `LanguageKey` now accept an empty name of a screen. C-more exports one for a screen without a title, such as a popup. 0.1.0 raised `ValueError`.
- If `pycmore add-nicknames` cannot write `tags.csv`, such as on a full disk, the file stays as it was. If you save the file while the command runs, the command writes nothing and asks you to run it again.
- `pycmore push` and `diff` now name every tag, message and event that has a value past a limit of C-more. 0.1.0 named only the first tag, the first message and the first event. They now also refuse a tag with an empty name, and a `data_count` or an array number outside 0 to 32767. 0.1.0 did not check these.
- `pycmore push`, `diff` and `add-nicknames` now refuse a color with a line break after it, such as `"#112233\n"`. 0.1.0 accepted it and read another color.
- `pycmore screenshot --screen` and `--all` now wait up to 20 seconds for a C-more that does not answer. Then they stop and say so. If C-more answers again within a minute, they put its screens back. 0.1.0 could stop at once and say that screens were gone or had changed. [How long a run can take](https://pyrung.com/pycmore/guides/screenshots/#how-pycmore-waits-for-a-screen)
- `pycmore` commands that need an open project now say so if C-more does not answer. 0.1.0 said that C-more showed no main window. If two C-mores run and one does not answer, the commands now ask you to wait, or to pick the other one with `--hwnd` or `--pid`. 0.1.0 used the one that answered and did not tell you. `status --json` has a new key `silent`, which lists the pid of each C-more that does not answer.
- `pycmore push` and `undo` now write nothing if C-more stops answering before the write.
- `pycmore push` and `undo` now say that they wrote nothing after any error before the write, such as a file that they could not read.
- `pycmore push` now gives the first tag of a project the number that C-more gives it. This matters only for a project with no tags of your own.
- `pycmore push` now stops if a `pull` into the same folder replaces its files before the write. If the `pull` replaces them later, its files stay and `push` warns you.
- If you save an edit while `pycmore push` runs, `pull` now sees it as an edit and refuses to replace it without `--force`.
- `pycmore pull` and `list` now leave out a record that pycmore cannot hold, such as a tag with a line break in its name, and say why.
- `pycmore` on Python 3.11, on 3.12 before 3.12.7 and on 3.13.0 now accepts a folder or a time after an option, such as `pycmore restore plant --json TIME`.
- `pycmore push` and the functions that write tags, messages, events and Language Edit now refuse a control character in a text, such as a zero byte. A line break is still allowed in a message.
- `pycmore push` now refuses to change the data type of a tag if a screen that you just imported uses the tag. 0.1.0 changed it, because C-more does not count the uses of your tags when it imports a screen. If you did this with 0.1.0, check the objects that use the tag. [The rules for tags](https://pyrung.com/pycmore/guides/command-details/#the-rules-that-push-checks)

## 0.1.0 - 2026-12-18

The first release. Edit the tags, messages and alarms of the project that you have open in C-more 9.03 as text. The [quickstart](https://pyrung.com/pycmore/getting-started/quickstart/) shows how.

### Added

- **Edit an open project:** `pycmore pull`, `diff` and `push`. `status`, `list` and `get` show the project. `pycmore undo` takes the last push back out. `pycmore restore` brings back edits that a `pull` replaced. [Guide](https://pyrung.com/pycmore/guides/command/)
- **CLICK nicknames as tags:** `pycmore add-nicknames`. [Guide](https://pyrung.com/pycmore/guides/nicknames/)
- **Screen pictures:** `pycmore screenshot`, for one screen or all of them. [Guide](https://pyrung.com/pycmore/guides/screenshots/)
- **C-more's import and export files from Python:** tags, events, messages and Language Edit. [Guide](https://pyrung.com/pycmore/guides/files/)

See also the [known limits](https://pyrung.com/pycmore/limits/).
