# Add an object type

This page takes you from the name of an EA9 object type to a merged Python function. Issue #108 has the list of the types, with a box for each. Follow the steps in this order.

[AGENTS.md](../../AGENTS.md) has the rules of the runner. The steps for the code are in the docstring of `src/pycmore/ea9/kinds/__init__.py`.

## 1. Decide if the type needs a function

- What does the object do on a panel? Say it in two sentences.
- Does a function do the job already? `box` and `group` cover Frame, for example.
- Does it need more than the object, such as a recipe sheet or an alarm? Then find out if an import of the screen brings that along. If it does not, the function must say so. `pycmore add-screens` (`src/pycmore/live/_add_screens.py`) may have to check it too, as it does for a recipe sheet.
- Does C-more Micro have the type? Its name can differ: LineTrendGraph is `HistoricalGraph` there, and `LineGraph` is something else. Look for `EATx<NAME>.dll` in the program folder of C-more Micro, then run `uv run python devtools/micro_bindings.py NAME`.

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
- Start with few arguments. Every other setting is in `settings=`. A setting gets an argument when real screens show that users often need it, and the argument then has the same name as in `settings=`.
- Four arguments are shared by many functions: `look=`, `press_delay=`, `label=` and `font=`. `OPTIONS` in `src/pycmore/ea9/_schema.py` connects each to a setting. `look=` must never change what a press does. If C-more's setting does that for your type, leave it in `settings=`.
- A choice is a word, such as `action="toggle"`. Users import no enum.
- Use the words that the other functions use. `WORDS` in `tests/test_ea9_feel.py` lists them. Ask before you add a word.
- A name says what happens. Keep C-more's word where it is clear. Do not use a word that means something else in a PLC program, such as hold, latch, set or timer. A rare setting keeps C-more's name.
- A limit or a scale is the number that the operator sees, also with `decimals=`. Extend `Pointed` in `src/pycmore/ea9/kinds/numbers.py`, which converts the numbers for the file. In a message about such a number, use `self.said`.
- If the type has no visibility, frame or label, ask before you write the function. Every function accepts `visible=`.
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

Never let one of these pass without a sign. A message names the object, what it has, what it needs and what to change. Do not warn about something that C-more shows correctly.

## 5. Prove it

- **Fields:** give each setting its own value, and check that it arrives in the right field. `tests/ea9_types.py` has the checks.
- **The function:** one call with every argument, compared with the whole object that you expect.
- **The table of settings:** `check_settings` of `tests/ea9_types.py` names each setting without a field. Pass it those names, and give the reasons in a comment.
- **C-more:** a live test imports the object into a hidden C-more 9.03. A value that reaches the PLC must also be read back from C-more, as `tests/test_ea9_recipe_live.py` does.
- **Behavior:** a test in `tests/test_simulator_live.py` presses the object in the simulator and compares the tags and the picture. Add a screen for it to `tests/simulator_project.py`. Test the behavior on a CM5-T4W only. The other panels need tests of places and sizes.
- **Sizes:** try the smallest size in all four themes, with and without a label.
- **Messages:** follow the advice of each message in a test. The next call must be accepted.
- **`look=`:** a type with `object_style` goes into `LOOKS` or `STYLES` in `tests/test_ea9_options.py`, with the reason.
- **List of all functions:** `tests/test_ea9_sizes.py` has a call for each function. Add yours.
- **The preview:** a picture of the preview beside one of C-more, for the pull request. Look at the size for a 4 inch panel too.
- **C-more Micro:** a row in `TYPES` of `src/pycmore/ea9/_micro.py` and a live test in EA1-PGM, or no row. Without a row, `write_micro` refuses the type by itself. Then add the function to `WITHOUT_A_ROW` in `tests/test_micro_project.py`. If something else does the job on a C-more Micro, set `MICRO_ADVICE` on the class and add a row to the table in the guide.

Take the expected values from C-more or from the table, and never from the output of the code. For each fact, say whether you know it from a run, from the help or only from a name. If you find a fault, look for it in the similar types too.

The simulator is not a panel. Say in the docstring whether something was tried in the simulator or on a panel, if the reader could rely on it.

## 6. Finish

- Add the function to `src/pycmore/screens.py`, and the names that C-more gives the object to `OBJECTS` in `docs/gen_reference.py`.
- Run `uv run python devtools/gen_settings.py`. It writes the type of `settings=`, from which an editor suggests names and words.
- Name the function in [the guide](../guides/screens.md). Add an example only if the call is not obvious.
- Write what you measured into [ea9-architecture.md](ea9-architecture.md).
- Write a line in `CHANGELOG.md`.
- Tick the type in issue #108 after the merge.

Do not put a file, a text or a picture of an AutomationDirect sample into the repository.
