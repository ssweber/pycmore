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

C-more's File, Import, Language Edit replaces all nine texts of each row in the file. A blank
cell empties that language's text; it does not keep the old one. A row that the file
does not hold keeps its texts. So never import a row that you built with only the texts you
changed. `LanguageRow` fills the texts that you leave out with "", and the import empties
them.

Do not import an empty Language1 for a screen object's text. After the one such import tested
(`PB_Pump` OffText), EA-PGM ended, or its Open dialog went away, when the next step imported
into the Message Database. This happened in six runs out of six. So `write_language_xls` and
`format_language_xls` refuse a screen object's row with an empty Language1, unless you pass
`allow_empty_object_text=True`. An empty Language1 for the one message and the one alarm that
the runs tested did not lead to this. An empty Language1 for a message empties its String1 in
the Message Database. A cell that holds one space stores one space.
go/no-go Q6 in `tests/fixtures/cmore/v9.03/go-no-go/README.md` records these runs.

## File

- One sheet, `Lang`, with a workbook-level defined name `Lang` over the used range. Every cell
  is text. `_xls.write_xls` writes this layout.
- Row 1 is the header: `Key1`, `Key2`, `Key3`, `Language1` to `Language9`, `Key4`.
- Row 2 is the marker row. Key1 is `_DO NOT MODIFY THIS ROW_`, Key2 and Key3 are empty, and
  each of the nine language cells and the Key4 cell holds 256 asterisks. The asterisks are
  probably there so that Jet types the language columns as long text. That is a guess, and
  nothing in the files confirms it.
- Each row after the marker row holds one text in the nine languages. The export lists the alarm rows first, then the messages, then
  each screen's objects.

## Columns

| Column | Holds |
| --- | --- |
| Key1 | The screen's name, `<Message>` or `<AlarmActionAlarm>`. When two screens share a name, `1:Main Panel` and `2:Main Panel`. |
| Key2 | The object's name, or the message or event number. |
| Key3 | The property: `OnText`, `OffText` or `LabelText` for an object, `Text` for a message or an event. |
| Language1 to Language9 | The text in each language. An empty cell means no text. |
| Key4 | A running row number of ten digits, from `0000000001`, over the whole file. |

`LanguageKey` is Key1, Key2 and Key3. `LanguageRow` is a key and the nine texts. The reader
returns a dict keyed by `LanguageKey`, so two rows with the same key cannot both be in the
result. The writer rejects two rows with the same key.

## Key4

C-more matches an imported row by Key1, Key2 and Key3. It ignores Key4 and the order of the
rows, and it imports a blank Key4 (go/no-go Q4). So `LanguageRow` has no Key4 field. The
writer numbers the rows from 1 in the order it receives them, which is what C-more's own
export holds. The reader does not read Key4.

## What C-more never exports

- A position, or a numeric id, for a screen or an object. A row carries names only.
- A row for an object's prefix or suffix. `NE_Speed` has a row for its `LabelText` only.

## Embedded values

A message's text can hold C-more's embedded-value markup, for example
`<!<Numeric> (Tag Name="Speed SP", ...)!>`. The reader and writer keep this text as it is. The
Message Database format (#12) parses it.

## Limits that are not confirmed

- The longest text that C-more accepts in one language cell. The marker row holds 256
  characters per language. The candidates in `tests/language_candidates.py` hold 255, 256 and
  1,000 characters.
- Whether a cell may hold a line break.
- How C-more exports a popup screen or a group. The fixture holds neither.
- What C-more does with an imported row whose key matches nothing in the project, and with a
  `1:Name` Key1 (go/no-go Q4 did not test the last).
- What else fails after an empty Language1 for a screen object, such as a save or a transfer.

#16 finds these out in C-more.
