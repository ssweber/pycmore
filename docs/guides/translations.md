# Translations

A CM5 panel can show each text in nine languages. pycmore writes the text of your code in all nine. You translate the texts in Excel, in a Language Edit file of C-more.

## Translate the texts

1. [Import the screens](screens-import.md) into your project.
2. In C-more, choose File > Export > Language Edit and save the file as `texts.xls`.
3. Open it in Excel. Write the translations into `Language2` to `Language9`. **Leave `Language1` and the other columns as they are**, because a change to `Language1` [can crash C-more](#language-edit-can-crash-c-more).
4. Save the file with the type Excel 97-2003 Workbook (*.xls), and check it:

```bash
# Find the translations that are too long for their button, are empty or have no object.
pycmore check-languages conveyor.eap9 texts.xls
```

Correct the file until it has no problem. Then import it:

1. In C-more, export Language Edit once more, to another file. Without an export since you opened the project, C-more can stop the import with "Failed to open document."
2. Choose File > Import > Language Edit and open `texts.xls`.

Keep `texts.xls`. You need it again if you change your screens.

## If you change your screens

Screens that you import again have no translations.

1. Export Language Edit again, to a new file.
2. Copy your translations from the old `texts.xls` into the new file. `Key1` is the screen, `Key2` the object and `Key3` the kind of text. For a selector, a valve or a trend, the end of `Key4` also counts, such as `|1`.
3. Check and import the new file as before.

**Do not import the old file again.** An import replaces all nine languages of each row, so it would also bring back old messages and alarm texts.

## Names in C-more

Each object has a name. Language Edit shows it in `Key2`, and C-more in the Property List.

| Your code | The name in C-more |
|---|---|
| `button("Start", tag="P1_Start")` | `PB_P1_Start`: the kind and the tag |
| `text("Hello")` | `ST_Hello`: the kind and the text |
| `button("Start", tag="P1_Start", name="Start 1")` | `Start 1` |
| A second object with the same name on the screen | `PB_P1_Start_2` |

- **An object without a tag**, such as a `text` or a `screen_button`, gets another name if you change its text. Pass the old name as `name=` to keep it.
- **Two objects of one kind with the same tag** get their names by their order in your code. Pass `name=` to both.
- **Give each screen its own title.** If two have the same one, Language Edit also needs the number of the screen, and the numbers in C-more must be those of your code.

## Check the file in Python

`hmi` is your panel. Each problem has a `kind`, a `screen`, an `object` and a `language`:

```python
from pycmore.screens import check_languages

for problem in check_languages(hmi, "texts.xls"):
    if problem.language in (None, 2):
        print(problem)
```

[What `check-languages` checks](command-details.md#what-check-languages-checks) lists the problems.

## Language Edit can crash C-more

This is a fault of C-more 9.03, and it happens without pycmore too. An import can change `Language1` of one of these texts:

- the text of a button or a lamp while it is off (`OffText`)
- the text of a selector while the button is off (`OffTextArray`)
- a text of a valve (`TextArray`)
- the text of a box (`Text`), which is empty unless you wrote one

C-more can then crash when you next use the Tag Name Database or the Message Database. **`pycmore push` and `pycmore undo` open the Tag Name Database.** So do this right after such an import:

1. Save the project with Save Project As.
2. Close C-more and start it again.
3. Open the project that you saved. If it has another name, run `pycmore pull` into a new folder.

Until then, do not run `push` or `undo`, and do not open the two databases.

In a test with an `OffText`, C-more did not crash after these steps. Nobody has tested them for the other three texts, or a `push` after them. A change to only `Language2` to `Language9` of an `OffText` did not lead to the crash.

[The Language Edit notes](../formats/language.md#after-you-change-language1-of-an-offtext-a-valve-text-or-a-box-text) have the details, and [issue #39](https://github.com/ssweber/pycmore/issues/39) tracks the fault.
