# Add an object type

This page takes you from the name of an EA9 object type to a merged Python function. Issue #108 has the list of the types, with a box for each. Follow the steps in this order.

[AGENTS.md](../../AGENTS.md) and [devtools/AGENTS.md](../../devtools/AGENTS.md) have the rules of the runner. The steps for the code are in the docstring of `src/pycmore/ea9/kinds/__init__.py`.

## 1. Decide if the type needs a function

- What does the object do on a panel? Say it in two sentences.
- Does a function do the job already? `box` and `group` cover Frame, for example.
- Does it need more than the object, such as a recipe sheet or an alarm? Then find out if an import of the screen brings that along. If it does not, the function must say so. `pycmore add-screens` (`src/pycmore/live/_add_screens.py`) may have to check it too, as it does for a recipe sheet.
- Does C-more Micro have the type? Its name can differ: LineTrendGraph is `LineGraph` there, and its editor calls it Real Time Graph. `HistoricalGraph` is another object, which draws the values of consecutive addresses of the PLC. Look for `EATx<NAME>.dll` in the program folder of C-more Micro, then run `uv run python devtools/micro_bindings.py NAME`.

## 2. Look at what C-more does

1. Read the type in C-more's help: `Help/Content/*.htm` in the program folder of 9.03. `004.htm` says what the conversion makes of each EA9 type.
2. Read the settings of the type in `devtools/ea9_settings.json`. If `nodes` of a setting is empty, the table does not know its label and its choices. Take them from the help, and check them with a sheet.
3. Print a sheet, and remove the rows that do not matter: `uv run python devtools/ea9_sheet.py --type TYPE --rows > sheet.csv`
4. Run the sheet: `uv run python devtools/ea9_sheet.py sheet.csv --out DIR`. A hidden C-more 9.03 converts it and says what became of each setting.
5. Look at the pictures yourself. "Nothing visible changed" does not prove that the setting works.

Answer these questions with a run, and not from the name of a setting:

- Which settings does the conversion lose or change? Does C-more make another type of the object?
- Which data types does each tag accept?
- What does the object look like in the frames `none`, `simple`, `raised` and `double`? How much room is left inside?
- When does C-more leave something out without a message? It shows only a part of a number that is too wide, and leaves out the last words of a label that is too long.
- Is a flag off when it is missing in the file? C-more and the EA9 editor can have different defaults.

The editor does not show what an object does with a value or a press. C-more's simulator does. `devtools/cmore_simulator.py` runs a project in it, presses and types there, and reads the tags. The simulator has no PLC either, so use internal tags.

## 3. Design the call

Write the example first, as a user would type it. Then compare it with its neighbors in `src/pycmore/ea9/build.py`.

- The first argument is the text or the label. A tag is `tag=`. A look is `role=`, `style=` or `settings=`.
- A label that is the first argument goes through `Call.label`. With `""`, the object has no label. Its standard height is then lower by `LABEL_BAR` of `src/pycmore/ea9/_sizes.py`, or by `SMALL_LABEL_BAR` on a 4 inch panel.
- If users will try another name for an argument, add that name to the table in `src/pycmore/ea9/_arguments.py`. The error for an unknown argument then names the right one.
- Start with few arguments. Every other setting is in `settings=`. A setting gets an argument when real screens show that users often need it, and the argument then has the same name as in `settings=`.
- Four arguments are shared by many functions: `look=`, `press_delay=`, `label=` and `font=`. `OPTIONS` in `src/pycmore/ea9/_schema.py` connects each to a setting. `look=` must never change what a press does. If C-more's setting does that for your type, leave it in `settings=`.
- A choice is a word, such as `action="toggle"`. Users import no enum.
- Use the words that the other functions use. `WORDS` in `tests/test_ea9_feel.py` lists them. Ask before you add a word.
- A name says what happens. Keep C-more's word where it is clear. Do not use a word that means something else in a PLC program, such as hold, latch, set or timer. A rare setting keeps C-more's name.
- A limit or a scale is the number that the operator sees, also with `decimals=`. Extend `Pointed` in `src/pycmore/ea9/kinds/numbers.py`, which converts the numbers for the file. In a message about such a number, use `self.said`.
- A tag is one number to the operator on the whole panel. Say in `tag_points` where the type puts the point, and in `IN_TAG` which numbers C-more compares with the tag or writes to it. `Pointed` does both for `tag`. The panel then warns if another object of the tag does not fit. If C-more scales a number, or shows it in another format, yield a member of `Shows` in `tag_points`. If a press writes the number of one tag to another, yield both tags in `tag_copies`. An argument with a number of `IN_TAG` also accepts a `Decimal`. Add the argument and the paths of its fields to `PLACES` in `src/pycmore/ea9/_decimals.py`.
- With `digits=`, the object can show fewer digits than the type of the tag has. Yield `too_long` with the text of `few_digits` in `number_warnings`, but not if `limits=` say what the tag holds.
- If the type has no visibility, frame or label, ask before you write the function. Every function accepts `visible=`.
- If a press does one certain thing to a tag, the function accepts `role="stop"`. Say in `press_effect` what the press does. pycmore then warns if a window or another object covers such a Stop.
- Choose a default that is safe on a machine. A `button` without `action=` is on only while the operator presses it.

## 4. Write the code

Follow the docstring of `src/pycmore/ea9/kinds/__init__.py`. Choose the message for each problem like this:

| What happens | What pycmore does |
|---|---|
| The panel would show a wrong number or write a wrong value | An error |
| Only some values of the tag would come out wrong, such as those with more digits than the object shows | A warning that says from which number on |
| The operator must drag to see the rest | A warning that names the setting |
| A number or a text from a tag does not fit, or a list has no room for one row | An error (`size_problem`, `problems`) |
| A setting has no effect with the other settings | An error that says why (`ignored`) |
| A fixed text is too long for its box | A warning, and a red mark in the preview |
| The object is too small to press, or extends past its row or the panel | A warning (`size_warning`, or the layout itself), and the object is written |
| The preview cannot draw a setting | An outline in the preview, and the name of the setting in the `<title>` of the object |

A warning is a `Flaw` of `src/pycmore/ea9/_warned.py`. It has the whole text, one of `KINDS`, a short line for the terminal, and the advice that comes once below the lines. Write the short line yourself. Put `NAME` where it names the object. If it names other objects too, put `OTHERS` there and pass their `site_of` in `others=`. Then the line has their places, and it never leaves out a Stop. Never write the number of a line yourself. Without a kind, the warning counts as `layout`, so pass the right one.

Never let one of these pass without a sign. A message names the object, what it has, what it needs and what to change. Do not warn about something that C-more shows correctly. Only a warning about a tight legend or button, or about a text on a C-more Micro, may come a little early.

## 5. Prove it

Test what pycmore decides: the number, the word, the flag and the place that it writes. Do not test C-more's drawing, scrolling or storage for their own sake. The unit tests check the file. They cannot find a setting that means something else on the panel, so section 6 is part of the proof.

- **Fields:** give each setting its own value, and check that it arrives in the right field. `tests/ea9_types.py` has the checks.
- **The function:** one call with every argument, compared with the whole object that you expect.
- **The table of settings:** `check_settings` of `tests/ea9_types.py` names each setting without a field. Pass it those names, and give the reasons in a comment.
- **C-more:** a live test imports the object into a hidden C-more 9.03. A value that reaches the PLC must also be read back from C-more, as `tests/test_ea9_recipe_live.py` does.
- **The program's own file:** make the object in the dialog of the program too, with the same settings, and save the project. Do it in the EA9 editor for an `.eap9` file, and in EA1-PGM for an `.mgp` file. Then compare that file with the one that pycmore writes, record by record and property by property. `parse_project` in `src/pycmore/ea9/_records.py` returns the records of both. Explain each property that only one file has, and each value that differs. This finds settings that `read_micro` does not know and values that pycmore leaves out.
- **Behavior:** see section 6.
- **Places and sizes, exact:** all digits show, nothing covers a button with `role="stop"`, and the file has the size that the layout chose.
- **Places and sizes, rough:** the size at which a warning about a tight text, legend or button starts. For each part that C-more can leave out, test the last size without it and the first size with it. About 25 pictures of C-more are enough for a type.
- **Which sizes:** 4 inch, 4 inch portrait and 7 inch, and EA3-T4CL and EA3-T6CL if a C-more Micro has the type. Write no test of your type for the other panels. `tests/test_ea9_panels.py` checks places there with a few types.
- **Which looks:** the frames `none`, `simple`, `raised` and `double`, the standard font and one larger font, a light theme and `CLASSIC`, with and without a label. `test_a_plain_call_has_no_problem_in_any_frame` in `tests/test_ea9_sizes.py` covers the other frames.
- **Messages:** follow the advice of each message in a test. The next call must be accepted.
- **One number for one tag:** `test_every_number_of_a_type_has_a_tag_or_a_reason` in `tests/test_ea9_tag_numbers.py` finds each number of your type that is not in `IN_TAG`. Add it there, or add a reason to the test. If the type shows the number of a tag, put a call beside an entry with `decimals=1`, once with the right number and once with a wrong one.
- **`look=`:** a type with `object_style` goes into `LOOKS` or `STYLES` in `tests/test_ea9_options.py`, with the reason.
- **List of all functions:** `tests/test_ea9_sizes.py` has a call for each function. Add yours.
- **The preview:** a picture of the preview beside one of C-more, for the pull request. Look at the size for a 4 inch panel too.
- **An old project:** a row in `CALLS` of `src/pycmore/ea9/_script.py`, so that `pycmore write-script` can write the call. If no call can give the object back, add a row to `_OTHER_WAYS` that says what the user can do. `devtools/ea9_field_fixture.py` makes the file that the editor saved again with your type, and `tests/test_ea9_read.py` reads it.
- **What a missing setting means:** the EA9 editor leaves out each setting that has its default. Find these defaults: let the editor open and save an object with each value, and see what the file lacks. Put them into the tables of `src/pycmore/ea9/_ea9_defaults.py`. If you cannot find one, add a reason to `NO_DEFAULT` in `tests/test_ea9_read.py`. Then add the type to `KINDS` in `tests/test_editor_defaults_live.py`, which compares it in the simulators of the EA9 editor and of C-more 9.03.
- **The object of the editor:** add the type to `tests/editor_objects.py` and to `PLAIN` in `tests/editor_differences.py`, and let the editors make it with `devtools/editor_objects.py`. `tests/test_editor_objects.py` then lists each setting that differs. Give each one a reason in `tests/editor_reasons.py`, or change pycmore. The same test reads the project of the editor and writes it again. `REWRITTEN` has the reason for each setting that then differs. Run this test on Windows, because CI skips it.
- **C-more Micro:** a row in `TYPES` of `src/pycmore/ea9/_micro.py` and a live test in EA1-PGM, or no row. Also add the type to `tests/simulator_micro_project.py`, and test in `tests/test_simulator_micro_live.py` that its numbers, limits and actions are what an operator gets. Without a row, `write_micro` refuses the type by itself. Then add the function to `WITHOUT_A_ROW` in `tests/test_micro_project.py`. If something else does the job on a C-more Micro, set `MICRO_ADVICE` on the class and add a row to the table in the guide.

Take the expected values from C-more or from the table, and never from the output of the code. For each fact, say whether you know it from a run, from the help or only from a name. If you find a fault, look for it in the similar types too.

## 6. Try it as an operator

`numeric_entry(limits=(0, 100), decimals=1)` once refused 50.0 on the panel. The file was as intended, and every unit test passed. But the tag held 500, and the panel compared that number with the limit 100. A test in the simulator finds such a fault.

Try every argument at least once in the simulator: press or type, and then read the tag. Before that, write down four things for each argument: what the author types, what the file has, what the operator sees and what the tag has. If two of them differ, or if you guessed one, choose a number that would show the fault. Do the same for a setting of this kind:

- a number that C-more compares with a tag, or a number with `decimals=`
- a time, a count, a position, or one bit of a number
- an order, a filter, or the words "first" and "last"
- something that C-more turns on by itself if the file does not mention it
- a look that could also change what a press does
- something that objects or screens share, such as a bit or a confirmed alarm

Each type needs an answer to these questions, once, in the simulator of a CM5-T4W:

1. What is in the tag after the lowest number, the highest number and one step past each?
2. Does the same hold for a whole-number tag with `decimals=1`? Does a display show the right number, also outside its limits?
3. If the object is pressed in a new way, what happens on the press, on the release and after `press_delay=`?
4. Can the operator always go back, such as close a window or return to the newest data?
5. What does the object do beside a second one, in a popup and over a button with `role="stop"`?

How to write the test:

- Add a screen to `tests/simulator_project.py` and a test to `tests/test_simulator_live.py`. Add the tag to `TAGS`, and give it `marks()` on the screen, which show its value. The test presses or types, and then reads the value with `sim.value`.
- Use numbers that show a fault: 50.0 in a tag that has 500, -5, 12345, one step past the limit. With 0, 1 and whole numbers, a wrong result can look right.
- Take the expected value from what the operator should get, and never from the file.
- Leave out C-more's own parts, such as its keypad, its scrolling and its storage. If you learn something about them, write it into [ea9-architecture.md](ea9-architecture.md) without a test.
- Run the simulator tests also after a change of sizes or fonts. The objects of the test project then move.

Do not merge an argument that no one has tested. Test it, refuse it, or ask the maintainer.

The simulator is not a panel. Fingers, a restart, a power loss and a real PLC need a panel, so write a screen for them and say what to press. The maintainer adds it to a bench project, which is not in this repository, and tries it on a CM5-T4W. If the reader could rely on a fact, say in the docstring whether it was seen in the simulator or on a panel.

## 7. Finish

- Add the function to `src/pycmore/screens.py`, and the names that C-more gives the object to `OBJECTS` in `docs/gen_reference.py`.
- Run `uv run python devtools/gen_settings.py`. It writes the type of `settings=`, from which an editor suggests names and words.
- Name the function in [the guide](../guides/screens-objects.md). Add an example only if the call is not obvious.
- Write what you measured into [ea9-architecture.md](ea9-architecture.md).
- Write a line in `CHANGELOG.md`.
- Tick the type in issue #108 after the merge.

Do not put a file, a text or a picture of an AutomationDirect sample into the repository.
