# Changelog

<!-- Entries follow the CHANGELOG rule in the bob plugin's `writing` skill. -->

## Unreleased

### Breaking changes

- `write_micro` now refuses scaling on a `numeric_display` or a `numeric_entry`, and a `display_tag` on a `numeric_entry`. C-more Micro ignores both, so it shows and writes the number in the tag without the scaling, and an entry shows the tag that it writes. 0.4.0 accepted them without a warning.
  - Scale the number in the PLC, or pass `decimals=` if only the point is wrong. For a `display_tag`, put a `numeric_display` with that tag next to the entry.
  - `read_micro` and `move_screens` now remove these settings from an old project and list them in `losses`. After a move, a number that the C-more Micro showed whole shows the same value. A longer one can show as `#####`, and a `Floating_PT_32` number can have an exponent. A note in `losses` of `move_screens` names the exponent.
  - Check the limits of each entry in `losses`, because somebody may have meant them for the scaled number. If the tag cannot hold a limit, such as 950.5 for a `Signed_int_16` tag, `read_micro` rounds it, and the operator can enter the same numbers as before. If at most one number is left, it keeps the limits, and `write_micro` warns.
- `numeric_display` and `numeric_entry` are now wider if you pass no `width=`, so a full row may no longer fit. C-more shows a very small or a very large `Floating_PT_32` number with an exponent, such as -0.004 as -4.0e-03, and at the old width the operator saw almost nothing of it. If a row has no room, pass the real range of the tag as `limits=`, or fewer `decimals=`. `Panel(..., exponents=False)` brings the old widths back, except where a last digit was missing.
  - On a 4 inch panel, a `Floating_PT_32` number with a label and 0 to 3 decimals needs 120, 139, 152 and 165 pixels instead of 110. With a suffix, larger panels are affected too. On a 7 inch CM5, 2 decimals and " bar" need 238 pixels instead of 200.
  - On an EA9 panel, a whole number needs up to 9 pixels more, because the last digit was missing. A `Floating_PT_32` number with the suffix " MWh" can need 65 more.
  - `font="grow"` now chooses a smaller font for a `Floating_PT_32` number, so that the exponent fits too. A `numeric_display` of 200 x 96 pixels with 1 decimal on a 7 inch CM5 gets 26 points instead of 32. A `bar` of 290 x 200 pixels with `limits=(0, 100)` gets 40 instead of 48 there. It also gets 40 on an EA9 panel, where `exponents=False` does not bring 48 back.
- `numeric_display` and `numeric_entry` on an EA9 panel now refuse a `width=` at which the last digit is missing. In the simulator of the EA9 editor, -8888.888 showed as -8888.88, and 0.4.0 gave no error. Pass the width that the message names, or leave `width=` out.
- `bar` with `look="up"` or `look="down"` is now up to 10 pixels wider on a 6 inch EA9 panel if you pass no `width=`, and up to 17 with decimals. With the theme `CLASSIC`, it is up to 18 pixels wider on the larger EA9 panels, and up to 28 with decimals. In the simulator of the EA9 editor, a bar that is a little too narrow shows no digits at all.
  - A screen of a 6 inch panel has no room for two such bars side by side if they have the theme `CLASSIC`, decimals and a `Signed_int_32` tag. You then get a warning. Use a 16-bit tag, leave out the decimals or put the bars on two screens.
- `bar` with `look="up"` or `look="down"` and a `Floating_PT_32` tag can now be wider on a CM5 if you pass no `width=`. In the simulator of C-more 9.03, such a bar showed no digits if its screen opened with a very small or a very large number. `Panel(..., exponents=False)` brings the old widths back.
  - With `CLASSIC` and a label on a 4 inch panel, 1, 2 and 3 decimals need 126, 134 and 142 pixels instead of 117 to 120. On larger panels, 3 decimals need 177 instead of 168. The other themes need more only on a 4 inch panel from 3 decimals on, or with 5 decimals. With a larger font, every theme and every `look=` except a ring can need more on every CM5.
  - Some full rows no longer fit, and you then get a warning. Examples with 3 decimals are four bars with a `MATERIAL` theme on a 4 inch panel, and seven with `CLASSIC` on a 15 inch panel. Pass fewer `decimals=`.
- `slider` with `CLASSIC` is now 10 pixels higher on a 6 inch EA9 panel if you pass neither a label nor a `height=`. With the `PLANT` themes, it is 2 pixels higher. With `look="up"` or `look="down"` and `CLASSIC`, it is up to 4 pixels wider. In the simulator of the EA9 editor, the slider with `CLASSIC` showed no digits.
- `lamp` with `on=""`, `off=""`, a label of two lines and the theme `CLASSIC` is now 14 pixels higher on an EA9 panel if you pass no `height=`, and 2 pixels higher on a 6 inch panel. In the simulator of the EA9 editor, the middle of a lower lamp can be gray instead of the color of its state. With a label of three lines, it is up to 34 pixels higher. A `text_display` without texts is up to 22 pixels higher, and a `text_lookup` up to 5.
- The functions of `pycmore.screens` now refuse two kinds of settings on a C-more Micro, because its simulator does not show them as their names say. 0.4.0 accepted both without a warning. `read_micro` still reads an old project that has them.
  - Nothing blinks there, so leave out settings such as `on.text_blink`.
  - The light fill effects, such as `vertical_1a`, are as dark as the others there. Use the effect without the `a`.
- `bar`, `slider` and `thumbwheel` now give a warning on an EA9 panel if your `width=` or `height=` is so small that the panel may show no digits. Pass the size that the message names, or a smaller font.

### Added

- `Panel(..., exponents=False)` makes screens on which a `Floating_PT_32` number shows without an exponent, such as 0.0 instead of 2.0e-02. After the import, check Disable Exponent Notation in the Panel Manager of your project, because an import does not bring it. On an EA9 panel, a number that is too long then shows without its first digits. [Guide](https://pyrung.com/pycmore/guides/screens-objects/#numbers-without-an-exponent)
  - `read_ea9` and `pycmore write-script` keep the setting of an old EA9 project. 0.4.0 only listed it as a section that pycmore does not decode.
- `pycmore write-script` now lists, at the top of the script, settings of the Panel Manager that differ from those of a new project, such as the Start Screen Number. `losses` of `read_ea9` and `read_micro` names them too. 0.4.0 only said that the section EA-ATR has bytes that pycmore does not decode. [Guide](https://pyrung.com/pycmore/guides/screens-old-project/#what-you-get)

### Fixed

- `numeric_display` and `numeric_entry` now give a warning if a number with an exponent does not fit in your `width=`. At such a width, the simulator of the EA9 editor showed -8.89e+09 as -8.89e+0. A `bar` gives a similar warning on a CM5, where it can show no digits at all.
- `numeric_display` and `numeric_entry` with 3 or more decimals on a `Floating_PT_32` tag now give a warning on a C-more Micro, which has only 7 digits for such a number. In the simulator of an EA3-T4CL, 12345.678 with `decimals=3` showed as 2345.678. Pass fewer `decimals=`, or, on a `numeric_display`, the real range as `limits=`.
- `selector` with `states=` on a 32-bit tag now gives a warning on a C-more Micro, because a press changes only the lower 16 bits of the tag. In the simulator of an EA3-T4CL, the button for 2 wrote -65534 into a tag that held -1. Use a 16-bit tag. It is fine if nothing else writes the tag.
- An object with a label on an EA9 panel now gives a warning if it is so small for its frame that its middle can be gray instead of the color of its state. We saw this on lamps, buttons, switches and text displays in the simulator of the EA9 editor. Pass the size that the message names, or use a thinner frame, such as `simple`.
- `pycmore write-script` now names, in a comment, each setting of an old C-more Micro project that had no effect there, such as the scaling of a number. The script leaves these settings out.
- `write_micro` and `move_screens` now accept an up and down button and a lamp with a drawing that somebody made in C-more Micro. 0.4.0 refused such a button if its tag was unsigned, BCD or floating point, and it refused every such lamp.
- `pycmore write-script` no longer writes a note that the data type of an up and down button was signed, if the old project does not name a type. The old button counted in the type of its tag.
- `write_ea9` now accepts all eight number keypads of the EA9 editor for a `Floating_PT_32` tag. 0.4.0 refused the one that the EA9 editor gives to each new entry.
- `read_micro` no longer reports a Tab Index in another order than the screen just because the screen has a trend. A trend has no Tab Index.
- The preview of a `slider` on a CM5 now shows a small `Floating_PT_32` number as C-more's simulator does, such as 0.0 for 0.02 with `decimals=1`. 0.4.0 drew 2.0e-02.
- `bar` and `slider` with hidden digits now accept a scale with numbers of 8 or more digits for a `Floating_PT_32` tag on an EA9 panel. The simulator of the EA9 editor shows such numbers in full. 0.4.0 refused them.
- `read_ea9` now returns the digits, wheels and decimals that the EA9 editor uses if the file does not name them. With 0.4.0 and older, some objects looked different after `read_ea9` and `write_ea9`. This happened with files of the EA9 editor 6.52, and if you put objects from `read_ea9` into a screen of your own:
  - A `NumericEntry`, a `NumericDisplay` and the number of a slider, a bar or a gauge showed up to 10 digits instead of 5. A `Thumbwheel` with an `Unsigned_int_16` tag had 5 wheels instead of 4, so an operator could set a higher number. The scale of a bar or a gauge with a `Floating_PT_32` tag had other decimals.
  - If you made a project this way, compare these objects with the old project, or read the old project again. The scripts of `pycmore write-script` had the right numbers.
  - `write_ea9` and `write_micro` now warn if an entry, a display, a thumbwheel or the number of a slider, a bar or a gauge from an old project shows fewer digits than its tag can have.
- `write_ea9` now accepts the screens that `read_ea9` returns for a project of the EA9 editor 6.80. 0.4.0 refused every such screen, because it names the version 6.80.
- `write_ea9` and `pycmore write-script` now accept more objects as the EA9 editor makes them: a selector without texts, a trend, an alarm list, a QR code and a multi state indicator. 0.4.0 refused them or left them out of the script.
- `write_ea9` now writes a slider, a bar, a gauge or a screen list of an old EA9 project also if it shows something that a new one may not, such as rounded numbers or too few digits on its scale. It warns about most of these. 0.4.0 could refuse such an object.
- `pycmore write-script` now keeps an old slider, bar or gauge that has room only with its own look or font, such as an upright bar with large digits. If an old one shows fewer digits than its limits need, the script now makes it with more digits. 0.4.0 left both kinds out and put an empty space there.
- On an EA9 panel, a gauge now shows its `high` band in the color that you pass, also if its edge comes from a tag. In the simulator of the EA9 editor, a file of 0.4.0 showed it in red. If `high_high` is on with a fixed edge and another color, you get a warning, because the panel then uses the color of `high_high`.
- `write_ea9` now warns if a slider, a bar or a gauge of an old project shows its number with other decimals on a CM5 than on an EA9 panel, such as 1234.00 instead of 1234.
- `write_ea9` and `pycmore write-script` now accept a transparent picture of the EA9 editor that names no color. C-more leaves out white in such a picture, and pycmore now writes white. 0.4.0 refused these pictures.
- `move_screens` now turns off each blink of an old C-more Micro project, and one note names the objects. In the simulator of C-more Micro, nothing blinks. 0.4.0 kept the setting, so the text started to blink on the new panel.
- `move_screens` now gives an object the dark fill effect that the C-more Micro showed. 0.4.0 kept a light effect of the old project, such as `vertical_1a`.
- The preview now draws the frames of all objects except a picture that shows one of several files. It also draws the fill effects of buttons, lamps, texts, numbers and labels, but not those of other objects, such as a slider. A text or a label at the left or the right, and a label at the bottom, are now where C-more's simulators show them.
- `pycmore write-script` now keeps the texts that a selector shows on its pressed buttons, if they differ from the others. In a script of your own, pass them as `settings={"on_texts": ("Auto on", "Manual on")}`.

## 0.4.0 - 2026-12-31

If you made screens for an EA9 panel with 0.2.0 or 0.3.0, upgrade and make the screens again. The old screens can show and write wrong numbers. Read the section Fixed first: it says which numbers, and what to do. You can now also change the alarms of a C-more Micro project that you have already.

### Breaking changes

- `write_micro` now refuses an alarm with a text of more than 128 characters. 0.3.0 accepted up to 255, but C-more Micro added a wrong character to a longer text when it saved the project. Shorten these texts. A panel shows at most 53 characters.

### Added

- `pycmore pull`, `diff` and `push` with `--alarms` change the alarms of a C-more Micro project that you have already, and `write_micro_alarms` does it from Python. Save the project before the pull, and close C-more Micro before the push. pycmore copies the old file before it writes. [Guide](https://pyrung.com/pycmore/guides/screens-micro/#change-the-alarms-of-a-project)

### Fixed

- `numeric_display` and `numeric_entry` now show and write a `Floating_PT_32` tag correctly on an EA9 panel. In the simulator of the EA9 editor, screens from 0.2.0 and 0.3.0 showed 12.5 as 1.3 with `decimals=1`, and the keys 1, 2 and 5 wrote 125. The keypad had no point and no minus sign. A CM5 and a C-more Micro are not affected.
  - Do not use such old screens on an EA9 panel. Run your script again, delete the old screens in the EA9 editor and import the new file. [Guide](https://pyrung.com/pycmore/guides/screens-import/#import-the-screens-again)
- Some objects, such as a `thumbwheel`, are now higher if you pass the constant of an EA9 panel to `Panel`, such as `PANEL_EA9_7IN`. The simulator of the EA9 editor can show them empty at the old size. Most grow by a few pixels, and more with a large font or in a title bar. If you now get a warning that a screen or a title bar needs more height, make something smaller or move it. You also get a warning if you choose a height that is too low.
- pycmore now warns about two mistakes with the types of tags. `text_display` and `picture` with `states=` can show a wrong state for a BCD tag. For example, they show the state 96 while the tag holds 60. A `numeric_entry` whose tag and `display_tag` have different types can show or write a wrong number.
- With the constant of an EA9 panel, the warnings and the previews now say what an EA9 panel shows. For example, 12345 with `digits=4` shows as 2345, and not as `####`.

## 0.3.0 - 2026-12-30

You can now say which groups can open a screen, with `password="Managers"`, and choose between two Material themes. If you have scripts from 0.2.0, change `panel`, `screen` and `popup` in them to `Panel`, `Screen` and `Popup` when you upgrade. The guides are much shorter, and [Objects and roles](https://pyrung.com/pycmore/guides/screens-objects/) shows a picture of almost every object with the code that makes it.

### Breaking changes

- `panel`, `screen` and `popup` of `pycmore.screens` are now `Panel`, `Screen` and `Popup`. Change these names in your scripts, in the import and in each `with`, as in `with Panel(PANEL_7IN) as hmi, Screen(1, "Pumps"):`. The arguments and the finished screens are the same as in 0.2.0.
  - The files `cmore-cheatsheet.md` and `AGENTS.pycmore.md` in your folder still have the old names. `pycmore pull` writes them again. So does `pycmore write-script`, if you give the script a new file name. Do not use `--force`, because it replaces the script that you have.
- `Message` now raises `ValueError` for a number below 1, because C-more 9.03 does not import message 0. 0.2.0 accepted it. Number your messages from 1. If a `messages.json` or an `.xls` file has such a message, pycmore refuses the whole file until you take it out. `pycmore pull` writes the files of your folder without it, and says so.
- `move_screens` now raises `MoveError` for a message 0. With `allow_loss=True`, `messages` of the result leaves out each message that C-more refuses. 0.2.0 kept these messages in the result.
- `check_languages` now raises `ValueError` if two of the screens have the same number. 0.2.0 accepted them and could mix up their texts. Give each screen its own number. If you pass the block of a screen by mistake, the error now says what to pass.

### Added

- `MATERIAL_LIGHT` and `MATERIAL_DARK` are two flat themes with the colors of Material Design. Pass one to `Panel`, or write `theme = "material_light"` into `pycmore.toml`. [The themes](https://pyrung.com/pycmore/guides/screens-look/#the-themes) shows both.
- `Screen` and `pages` accept `password=`, which names the password groups that can open a screen, such as `password="Managers"` or `password=["Managers", "Engineers"]`. pycmore does not write the passwords of the groups, so set them in C-more. A `Popup` and the first screen of a panel open without a password. [Guide](https://pyrung.com/pycmore/guides/screens/#a-password-for-a-screen)

### Changed

- The text of a plain button is now black in `PLANT_LIGHT`, and white on a lighter gray in `PLANT_DARK`. In 0.2.0 the text was gray, so the button looked disabled. `PLANT_LIGHT_PLAIN_BUTTONS` changes like `PLANT_LIGHT`, and the labels of `PLANT_DARK` are brighter. Your screens change the next time that you run your script. To keep the old text of `PLANT_LIGHT`, pass `replace(PLANT_LIGHT, secondary=Colors(4, 12))` as the theme, or write `secondary = { text = 4, back = 12 }` into `pycmore.toml`.
- A theme with `frame="none"` no longer gives a warning on a C-more Micro. A button still gets a thin edge there.
- `pycmore write-script` and `move_screens` now keep the password groups of an old screen. In 0.2.0, the new screens had no password, and `move_screens` raised `MoveError` for such a screen.

### Fixed

- `write_micro` without any screen now says "There are no screens. Pass at least one." 0.2.0 raised `IndexError`.
- `write_tags_csv` and the other writers now say what to pass if you give them a single record or a path instead of a list.

## 0.2.0 - 2026-12-29

Write the screens of a CM5, an EA9 panel or a C-more Micro in Python, look at them in your browser, and import them into your project. pycmore can also convert the screens of existing EA9 and C-more Micro projects to Python, and the `pycmore` commands now also work in open EA9 and Micro projects. Start with [Your first screen](https://pyrung.com/pycmore/getting-started/first-screen/). If you used 0.1.0, read Breaking changes first.

### Breaking changes

- `Device` now describes a PLC and makes its tags. `click_tag`, `tags_from_nicknames`, the module `pycmore.click` and the arguments `device_name` and `protocol_id` of `Tag` are gone. With `plc = Device("click")`, change an old script like this:
  - `click_tag("Jog", "C1")` becomes `plc.tag("Jog", "C1")`.
  - `tags_from_nicknames(read_csv("nicknames.csv"))` becomes `plc.read_nicknames("nicknames.csv")`.
  - `Tag("Jog", "Discrete", "C1", device_name="LINE2", protocol_id=113)` becomes `Device("click", "LINE2").tag("Jog", "C1")`. For `protocol_id=107`, write `Device("click serial", "LINE2")`.
  - `tag.device_name` becomes `tag.device.name`, and `tag.protocol_id` becomes `tag.device.protocol`. `tag.device` is `None` for an internal tag.
- The functions for C-more's files now raise `ValueError` for more things that C-more refuses or changes. 0.1.0 let these pass. `check_limits=False` still writes a PLC name, a `text_size`, a `sound_repeat` or a text that is past a limit. It does not turn off the other checks.
  - `Tag`: an address without a PLC. 0.1.0 checked this only when it wrote the file.
  - `write_tags_csv`: two PLCs with one name, or a name that is too long for the PLC or has a character that it does not allow.
  - `write_messages_xls`: a `text_size` outside 1 to 500, or a `sound_repeat` outside 0 to 10.
  - `write_language_xls`: a text that is too long in any of the nine languages. 0.1.0 checked only language 1.
  - `LanguageKey`: a property with several texts, such as `OnTextArray`, without the new field `index`. Pass `index=0` for the first text. If 0.1.0 wrote a file with such a text, write it again.
  - `read_tags_csv` and `read_language_xls`: a damaged row. Export the file from C-more again.
  - All functions that write: a control character in a text, such as a zero byte.
- pycmore now has the license MPL-2.0. 0.1.0 had the MIT license. This only matters if you distribute pycmore. It doesn't affect your screens. [What the license asks of you](https://github.com/ssweber/pycmore#license)
- The commands now also see C-more EA9 and C-more Micro. If more than one editor is open, pick one with `--pid` or `--hwnd`.
- `pycmore pull` now refuses a folder that holds a project with another name. Pull into another folder. If you renamed the project yourself, pass `--force` once.
- `pycmore add-nicknames` now also counts a CLICK on the serial port. If your project has one on Ethernet too, pass `--device NAME`.

### Added

- `pycmore.screens` builds the screens of every CM5 and EA9 panel, the EA3-T4CL and the EA3-T6CL, and saves a picture of each one. The module can still change in any release. [Guide](https://pyrung.com/pycmore/guides/screens/), [cheat sheet](https://pyrung.com/pycmore/guides/cheatsheet/)
  - `write_ea9` writes a file for the EA9 editor 6.80, and `write_micro` one for C-more Micro 4.51.
  - `pycmore convert-screens` makes the file for C-more 9.03. [Guide](https://pyrung.com/pycmore/guides/command/#convert-screens)
  - `pycmore add-screens` checks the tags of your screens against the open project. Run it before the import, because C-more adds a second tag if an address differs. If 0.1.0 wrote your folder, pull again first. [Guide](https://pyrung.com/pycmore/guides/command/#check-screens-before-an-import)
- `pycmore write-script` converts the screens of an existing `.eap9` or `.mgp` project to a Python script. Change it, run it and import the new screens. The new screens have no passwords and no interlocks, so set them again in C-more. The top of the script lists them. [Guide](https://pyrung.com/pycmore/guides/screens-old-project/)
- `pycmore status`, `list`, `get`, `pull`, `diff`, `push` and `undo` now also work in open EA9 6.80 and C-more Micro 4.51 projects. In C-more Micro, they leave out the alarms. If Auto Save is on, both programs save a push into your project file without asking. `screenshot` still needs C-more 9.03. [Guide](https://pyrung.com/pycmore/guides/command/#ea9-and-c-more-micro)
- `pycmore push` and `undo` now also work with the tags of a Productivity, a CLICK on the serial port, a DirectLOGIC, a Do-more, a Modbus TCP device, a MicroLogix and a Siemens S7. [Which addresses](https://pyrung.com/pycmore/formats/tags/#bits-and-parts-of-an-address)
- `pycmore check-languages` checks a file with translations against your screens before you import it. [Guide](https://pyrung.com/pycmore/guides/command/#check-translations)
- `pycmore pull` and `write-script` now also write a guide and the cheat sheet for an AI agent into the folder. `--no-agents` leaves them out. [Guide](https://pyrung.com/pycmore/guides/command/#work-with-an-ai-agent)
- `read_tags_csv` now also reads the tag CSV of C-more Micro 4.51. [What differs](https://pyrung.com/pycmore/formats/tags/#the-csv-of-c-more-micro)

### Changed

- `pycmore pull`, `diff`, `push` and `undo` now work without a folder name inside a workspace: `cd plant`, then `pycmore push`.
- `pycmore diff` now lists every change, also if a record is not valid. It says so if an edit changes the data type of a tag.

### Fixed

- `pycmore push` now refuses to change the data type of a tag that a screen you just imported uses. 0.1.0 changed it. If you did this with 0.1.0, check the objects that use the tag. [The rules for tags](https://pyrung.com/pycmore/guides/command-details/#the-rules-that-push-checks)
- `pycmore push` and `undo` now write nothing if C-more stops answering before the write. `push` also stops if a `pull` replaced its files, and `add-nicknames` stops if you save `tags.csv` while it runs. An edit that you save during a push is no longer lost at the next `pull`.
- `pycmore push` and `diff` now name every record that is past a limit of C-more. 0.1.0 named only the first of each kind.
- `pycmore pull` now includes a tag for one bit of a word or a part of a timer, such as `V10/03` or `T4:0.DN`. It names each record that it has to leave out.
- The commands now say so if C-more does not answer. If it stops answering during `screenshot --screen` or `--all`, they wait up to 20 seconds. [How long a run can take](https://pyrung.com/pycmore/guides/screenshots/#how-pycmore-waits-for-a-screen)
- `read_events_xls`, `read_events_all_xls` and `read_messages_xls` now return the right colors of a file from the EA9 editor. [Colors in such a file](https://pyrung.com/pycmore/formats/events/#colors-in-a-file-from-the-ea9-editor)
- `read_language_xls` and `write_language_xls` now handle a selector, a valve, a trend, a text display with states and a screen without a title. 0.1.0 could not read an export with one of them.
- `write_tags_csv` now accepts a string of a Productivity with an odd number of characters.

## 0.1.0 - 2026-12-18

The first release. Edit the tags, messages and alarms of the project that you have open in C-more 9.03 as text. The [quickstart](https://pyrung.com/pycmore/getting-started/quickstart/) shows how.

### Added

- **Edit an open project:** `pycmore pull`, `diff` and `push`. `status`, `list` and `get` show the project. `pycmore undo` takes the last push back out. `pycmore restore` brings back edits that a `pull` replaced. [Guide](https://pyrung.com/pycmore/guides/command/)
- **CLICK nicknames as tags:** `pycmore add-nicknames`. [Guide](https://pyrung.com/pycmore/guides/nicknames/)
- **Screen pictures:** `pycmore screenshot`, for one screen or all of them. [Guide](https://pyrung.com/pycmore/guides/screenshots/)
- **C-more's import and export files from Python:** tags, events, messages and Language Edit. [Guide](https://pyrung.com/pycmore/guides/files/)

See also the [known limits](https://pyrung.com/pycmore/limits/).
