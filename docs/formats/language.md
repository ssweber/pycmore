# Language Edit

`fixture_language.XLS` in `tests/fixtures/cmore/v9.03/` is C-more's File, Export, Language Edit
of the fixture project. `src/pycmore/language.py` reads and writes it.

```python
from pycmore import (
    LanguageKey,
    format_language_xls,
    read_language_xls,
    set_language_text,
    write_language_xls,
)

rows = read_language_xls("fixture_language.XLS")  # {LanguageKey(...): LanguageRow(...), ...}
pump = LanguageKey("Screen 1", "PB_Pump", "OnText")
rows = set_language_text(rows, 2, {pump: "Pumpe ein"})
write_language_xls("out.xls", rows)  # returns 17
data = format_language_xls(rows)  # the bytes of the file
```

`read_language_xls` returns a dict keyed by `LanguageKey`, in file order.
`format_language_xls` and `write_language_xls` accept that dict or any iterable of
`LanguageRow` objects. `format_language_xls` returns the bytes of the file, and
`write_language_xls` returns the number of rows written. `LanguageRow.texts` accepts up to
nine texts and fills the rest with "".

A selector has a text for each of its buttons, and all these texts have the same screen, object
and property. The fourth part of the key is the index of the text, counted from 0:

```python
medium = LanguageKey("Pumps", "SE_Speed", "OnTextArray", 1)  # the second button
```

The names of these properties end with `Array`.
[Objects with several texts](#objects-with-several-texts) lists them. `LanguageKey` raises
`ValueError` if you name one of them without an index, or if you pass an index for another
property.

## Changing one language

`set_language_text(records, language, texts)` returns new records in which language
*language* (1 to 9) holds the text that *texts* gives for each record. Every other language
keeps its text, and a record that *texts* does not name is returned unchanged. It accepts
`LanguageRow` objects keyed by `LanguageKey`, `Message` objects keyed by number, or `Event`
objects keyed by number (the Alarm action's text). It raises `ValueError` if *texts* names a
record that *records* does not hold.

To change one language in C-more, start from C-more's own export:

```python
rows = read_language_xls("export.XLS")  # File, Export, Language Edit
pump = LanguageKey("Screen 1", "PB_Pump", "OnText")
fan = LanguageKey("Screen 1", "PB_Fan", "OnText")
texts = {pump: "Pumpe ein", fan: "Lüfter ein"}
changed = set_language_text(rows, 2, texts)
write_language_xls("import.xls", [changed[key] for key in texts])
```

The file holds only the rows that you change, and each row holds all nine texts. Importing
every row works too.

**Export Language Edit just before the import, and do not close the project in between.** Without
an export since the project was opened, C-more stops the import of a row of the fifth or a later
screen with "Failed to open document." The rows of the first four screens worked in every run.
After an export, the rows of all screens worked. In the test of the simulator, a row of a later
screen also worked without an export. There, the screens were imported after the project was
opened. It made no difference whether two screens had
the same title.

C-more's File, Import, Language Edit replaces all nine texts of each row in the file. A blank
cell empties that language's text; it does not keep the old one. A row that the file
does not hold keeps its texts. So never import a row that you built with only the texts you
changed. `LanguageRow` fills the texts that you leave out with "", and the import empties
them.

### After you change Language1 of an OffText, a valve text or a box text

If your import changes Language1 of a screen object's OffText, save the project with Save
Project As. Then close C-more, start it again and open the project that you saved. Until
then, do not run `pycmore push`, and do not open the Tag Name Database or the Message
Database. `push` opens the Tag Name Database and presses OK. In the one run that saved and
opened the project in this way, the runner exported Language Edit between the import and the
save. No run saved with no export first.

In the runs of issue #39, EA-PGM crashed after such an import, when the runner next exported
the Tag Name Database. The crash happened with a new text and with an empty one, with
pycmore's file and with a file that C-more exported, and on a visible desktop as well as on
the runner's hidden one. A row that changed only Language2 to Language9 of the OffText did
not lead to the crash. Nor did a changed Language1 of an OnText or a LabelText. In the runs with
`arrays.cmpv`, a changed Language1 of an `OnTextArray`, an `EmbeddedDataArray` or a
`LegendsArray` did not lead to it either, nor of the OffText of a selector with `off=`.

The same crash followed a changed Language1 of an `OffTextArray` (selector), a `TextArray`
(valve) and the `Text` of a box. Runs with `arrays.cmpv`, the project of
`tests/language_project.py`, tested one object of each kind. EA-PGM ended when the runner next
opened the Tag Name Database, or after the export of Language Edit that followed the import.
Nobody has tested the steps above for these texts.

C-more 9.03 has this fault without pycmore. The crash also happened by hand, in a new project
with one indicator, after the import of a Language Edit file that was exported from C-more and
changed in Excel.

C-more applies the change. In the run that exported only Language Edit, the export after the
import held the new text, and that run saved the project. In a second run,
`saved_offtext_l1`, a new EA-PGM opened that saved project and exported every kind without a
crash. The automated runs tested one object, `Lamp_Run` in `fixture.cmpv`.
`tests/fixtures/cmore/v9.03/offtext/README.md` lists the runs and the steps that reproduce
the crash by hand. go/no-go Q7 in
`tests/fixtures/cmore/v9.03/go-no-go/README.md` lists what no run has tested.

The writers do not refuse an OffText row. They cannot tell whether a row changes the
project's text, and the crash followed a file that C-more wrote as well.

Do not empty Language1 of a screen object's text. `write_language_xls` and
`format_language_xls` refuse a screen object's row with an empty Language1, unless you pass
`allow_empty_object_text=True`.

They accept a row whose Language1 was empty in the file that you read. C-more exports such a row
for each box, circle and group with no text, and for each other text that is empty in the project.
`read_language_xls` sets `was_empty` of these rows to True. `set_language_text` sets it to False
if it writes a text into Language1.

The writers cannot tell whether the text is empty in the project too. If you emptied Language1
in Excel, `was_empty` is True as well. If you import "Box" for an empty text and then the row of
the first export, the second import empties the text. The writers refuse neither. So import a
file only into the project that it was exported from, before that project changes.

Two runs used a project whose texts were empty before the import. One run imported its export
unchanged. The other changed Language2 of the empty texts on one screen. C-more then exported the
Tag Name Database and the Message Database without a crash.

In go/no-go Q6, every import that emptied Language1 of `PB_Pump`'s OffText was followed by a
failure. EA-PGM ended, or its Open dialog went away, when the next step imported into the
Message Database. This happened in six runs out of six. The OffText runs of issue #39 crashed
in the same way after an empty Language1 as after a new text. So the Q6 failures were probably
the crash above. This is a guess. The Q6 runs recorded no crash.

The refusal covers every object row, not only an OffText. In the runs with `arrays.cmpv`, EA-PGM
ended after an import that emptied Language1 of an `OffTextArray` or a `TextArray`. It also ended
after the import of a file that emptied one text each of an `OnTextArray`, an
`EmbeddedDataArray` and a `LegendsArray`, before the next export was complete. It did not end
when three files emptied them one at a time, or after an import that emptied an OnText, a
LabelText or the `Text` of a text object. So nobody knows which of them are safe.

An empty Language1 for the one message and the one alarm that the runs tested did not lead to
a failure. The writers do not refuse an empty Language1 in a Message Box row
(`LanguageRow.kind` is `"message_box"`), because C-more exported an empty Title for a Message
Box action that has no title. No run has imported such a row through Language Edit. An empty
Language1 for a message empties its String1 in the Message Database. A cell that holds one
space stores one space.
go/no-go Q6 in `tests/fixtures/cmore/v9.03/go-no-go/README.md` records these runs.

## File

- One sheet, `Lang`, with a workbook-level defined name `Lang` over the used range. Every cell
  is text. `_xls.write_xls` writes this layout.
- Row 1 is the header: `Key1`, `Key2`, `Key3`, `Language1` to `Language9`, `Key4`.
- Row 2 is the marker row. Key1 is `_DO NOT MODIFY THIS ROW_`, Key2 and Key3 are empty, and
  each of the nine language cells and the Key4 cell holds 256 asterisks. The asterisks are
  probably there so that Jet types the language columns as long text. That is a guess, and
  nothing in the files confirms it.
- Each row after the marker row holds one text in the nine languages. The export lists the
  alarm rows first, then the Message Box rows, then the messages, then each screen's
  objects.

## Columns

| Column | Holds |
| --- | --- |
| Key1 | The screen's name, `<Message>`, `<AlarmActionAlarm>` or `<AlarmActionMsgBox>`. When two screens share a name, `1:Main Panel` and `2:Main Panel`. An import finds the right one. For a screen without a title, such as a popup, Key1 is empty, and an import finds that screen too. |
| Key2 | The object's name, the message number, or the number of an Alarm or Message Box action, as the next section says. |
| Key3 | The property: `OnText`, `OffText`, `LabelText`, `Text` or another name for an object, `Text` for a message or an alarm, `Title` or `Text` for a Message Box action. |
| Language1 to Language9 | The text in each language. An empty cell means no text. |
| Key4 | A running row number of ten digits, from `0000000001`, over the whole file. For an object with several texts, a vertical bar and the index of the text follow. |

## Objects with several texts

The rows of these texts have the same Key1, Key2 and Key3. Key4 ends with the index of the text,
such as `0000000005|1`:

| Object | Key3 | The texts |
| --- | --- | --- |
| `selector` | `OnTextArray`, `OffTextArray` | One for each button. C-more always exports 32 rows for each, and the unused ones hold `On #4`, `Off #4` and so on. |
| `text_display` with `states=` | `EmbeddedDataArray` | One for each state |
| `valve` | `TextArray` | Open, closed and moving |
| `trend` | `LegendsArray` | One for each line |
| `trend` | `YAxis_Label_TextArray` | The title of the left axis and of the second one |

In every export that C-more wrote for pycmore's tests, the rows of a Key3 that ends with `Array`
have an index, and no other rows have one. `LanguageKey` and `read_language_xls` rely on this rule.
They do not check the names in the table.

The index counts the texts from 0. It is not the number of the state. A text display with the
states -5, 0, 3 and 40 has the indexes 0 to 3.

A selector with `off=` has the text of that button in `OnText` and `OffText`. Its arrays start with
the text of the first tag. In the other selectors, `OnText` and `OffText` hold `Reset`.

`tests/fixtures/cmore/v9.03/language-arrays/` has an export with all of these objects.

## Alarm and Message Box rows

Key2 of an `<AlarmActionAlarm>` row is not the event number. C-more numbers the Alarm
actions of the project from 1, and Key2 is that number. A Message Box action has two rows,
`Title` and `Text`, and C-more numbers the Message Box actions from 1 in the same way.

In `fixture.cmpv`, events 1 to 4 each have one Alarm action, and their rows are numbered 1
to 4. The pipeline run of issue #17 then imported events 31 to 34 and 999 in a Simple file,
and events 101 to 124 and 998 in an All file. The Language Edit export numbered their
Alarm actions 5 to 11, in the order of the events in each file: 31, 32, 33, 34, 999, 101
and 120. It numbered the six Message Box actions of events 102, 119 and 120 from 1 to 6,
in the same order. The numbers were the same after the project was saved and opened again.
`tests/fixtures/cmore/v9.03/pipeline/README.md` names the run.

To change an alarm text, export Language Edit and find the alarm's row. In the runs, the
Alarm actions were numbered from 1: the fixture's events first, then the imported events in
the order of the import files. Find the row by its text, or count the Alarm actions in that
order. Two alarms may have the same text, or none. No run has tested how C-more numbers the
actions after an event is deleted or an action is moved, or for events added in the Event
Manager dialog. A row whose Key2 names no Alarm action is refused with "Data couldn't be
found in this project."

`LanguageKey` is Key1, Key2, Key3 and the index in Key4, or None. `LanguageRow` is a key and the
nine texts. The reader and the writers raise `ValueError` for two rows with the same key.

## Key4

C-more matches an imported row by Key1, Key2, Key3 and the index at the end of Key4. It ignores
the row number at the start of Key4 and the order of the rows. Three runs changed one text each
of a selector, a text display and a trend. Their files had the three rows in another order with
each other's row numbers, no row number (`|1`), or the same row number in each row. The same three
texts changed each time.

**If a row whose Key3 ends with `Array` has no index, C-more changes the text at index 0 and
reports no error.** So `read_language_xls` refuses such a row, and `write_language_xls` writes the
index of the key. A plain text can have a blank Key4 (go/no-go Q4).

In some rows, Key4 ends with a default text of C-more's editor, such as `0000000322|PUSHBUTTON`.
C-more ignores this end. An import changed the right text with it in one row, and without it in
another. After an import of such a row, the next export has only the row number, also if the
import was C-more's own unchanged file. `read_language_xls` leaves this end out. If the
end is a number and none of the row's texts is that number, `read_language_xls` raises `ValueError`,
because the number can be an index.

The writer numbers the rows from 1 in the order it receives them, which is what C-more's own
export holds.

## What C-more never exports

- A numeric id for an object, or its place on the screen.
- A row for a `line`, which has no text.
- A row for an object's prefix or suffix. `NE_Speed` has a row for its `LabelText` only.

## Embedded values

A message's text can hold C-more's embedded-value markup, for example
`<!<Numeric> (Tag Name="Speed SP", ...)!>`. The reader and writer keep this text as it is. The
Message Database format (#12) parses it.

C-more completes a Numeric value that leaves out keys. A round trip imported message 5 with
`<!<Numeric> (Tag Name="Speed SP")!>`. C-more showed no import log and exported the value with
all nine keys, such as `Total Digits=5`. These were also the settings that message 5 had
before the import, so the run does not show whether C-more kept them or applied its
defaults. Write every key if you need to compare the export with your file.

## What Import does

The round trips of issue #16 imported the rows of `tests/language_candidates.py` into a copy
of `fixture.cmpv`, a CM5-T7W project. The runs are in `tests/fixtures/cmore/v9.03/roundtrip/`,
and their README lists them.

C-more imported these rows unchanged:

- Unicode, commas, quotes, leading and trailing spaces, and texts such as `=1+1`, `0007`,
  `1E3` and `TRUE`.
- A line feed, and a carriage return with a line feed, inside a cell.
- Texts that look like numbers, such as `007` and `1E3`, in the first rows of Language1 and
  in the last rows of Language2. Jet did not change them.
- An OnText of 255 and 256 characters, ASCII and not.

C-more refused a row with a text longer than these limits, with a row in its import log such as
"The maximum number Language1 characters was exceeded.":

| Row | Longest text |
| --- | --- |
| A screen object's `OffText` | 500 characters |
| A screen object's `LabelText` | 40 characters |
| A message (`<Message>`) | 200 characters, as in the Message Database |
| An alarm (`<AlarmActionAlarm>`) | 64 characters, as in the Event Manager |

C-more refuses a row whose object the project does not have with "Data couldn't be found in this
project." It still imports the other rows of the file.

An `OnText` of 500 characters was accepted. No run tested a longer one.

pycmore applies the limits to every language. A later run imported each of the four rows with a text at its limit
in Language2 and in Language9, and C-more accepted them. It refused each text with one character more.
On a CM5-T4W project, C-more refused a `LabelText` of 41 characters and an `OffText` of 501 in
Language2 too. No run tested Language3 to Language8.

The first runs tested the limits in Language1, with one row at each limit and one row past it:

- `PB_Pump`'s OnText of 500 characters was accepted, and its OffText of 501 was refused.
- `PB_Pump`'s LabelText of 40 characters was accepted, and `PB_Fan`'s of 41 was refused.
- C-more accepted 200 characters for message 5 and refused 201 for message 8.
- C-more accepted 64 characters for alarm 1 and refused 65 for alarm 2.

`format_language_xls` and `write_language_xls` raise `ValueError` if one of the nine texts is past
these limits, and nothing is written. Pass `check_limits=False` to write the row anyway. The writers
check an OffText, a LabelText, a message row and an alarm row. They do not
check an OnText, because no run showed C-more refuse one, or any other property.
They do not check the Title or Text of a Message Box row either. No run measured a limit for
them.

C-more counts a text after it expands each embedded value. The writers cannot know the length
of the expanded value, so they count only the text outside each complete `<!<` ... `!>`. An
unclosed `<!<` counts as plain text. C-more exported a message text of 225 characters with an
embedded value in `fixture_language.XLS`.

## Not confirmed

- What C-more does with an imported row whose index the object does not have.
- What else fails after an empty Language1 for a screen object, such as a save or a transfer.
- Whether the limits differ for other kinds of objects.
