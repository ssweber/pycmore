# Message Database

`pycmore.messages` reads and writes the file that C-more writes with Message Database, Export.
Message Database, Import reads the same layout. The fixture is `fixture_messages.XLS` in
`tests/fixtures/cmore/v9.03/`.

```python
from pycmore import Message, format_messages_xls, read_messages_xls, write_messages_xls

messages = read_messages_xls("fixture_messages.XLS")  # {5: Message(...), 8: ..., 12: ...}
write_messages_xls("out.xls", messages)  # the rows that C-more wrote; returns 3

messages[20] = Message(20, texts=["Tank full"], log=True)  # languages 2 to 9 are ""
data = format_messages_xls(messages)  # the bytes of the file
```

`read_messages_xls` returns a dict keyed by message number, in file order. It raises
`ValueError` if two rows have the same MsgID. `format_messages_xls` and `write_messages_xls`
accept that dict or any iterable of `Message` objects, write the messages in the order given,
and raise `ValueError` if two messages have the same number. `format_messages_xls` returns
the bytes of the file. `write_messages_xls` returns the number of messages written.
`Message.texts` accepts up to nine texts and fills the rest with "".

## File

- A BIFF8 `.xls` workbook with one sheet, `Message`.
- The cells have types. MsgID, the two colors, TextSize and SoundRepeat are number cells.
  TextForeBlink, TextBackBlink, Log and Sound are boolean cells. SoundFile and String1 to
  String9 are text cells. The writer writes the same types. C-more 9.03 also imported the
  same messages with every value written as text (go/no-go Q5), but the writer does not do
  that, and the reader refuses it. The reader reads only typed cells, as C-more exports them.
- The rows are:
  1. The header, with 19 column names.
  2. The marker row. Its first ten cells hold the empty value of each column's type: an empty
     text for MsgID, the colors, TextSize, SoundFile and SoundRepeat, and `False` for the four
     flags. String1 holds `_DO NOT MODIFY THIS ROW_` followed by asterisks up to 256
     characters. String2 to String9 hold 256 asterisks each.
  3. One row for each message.
- The file has no end row.

One Message Display object can show at most 255 messages. pycmore does not check that.

## Columns

| Column | Field | Values in the fixture |
| --- | --- | --- |
| `MsgID` | `Message.number` | 5, 8, 12 |
| `TextForeColor` | `Message.text_color` | Signed 32-bit ARGB integer, for example `-65536` for red. See `pycmore.colors.Color`. Black is the default. |
| `TextForeBlink` | `Message.text_blink` | `True` or `False` |
| `TextBackColor` | `Message.back_color` | A color as above. The default is grey, `-3750970`. |
| `TextBackBlink` | `Message.back_blink` | `True` or `False` |
| `TextSize` | `Message.text_size` | 12, 16, 20 |
| `Log` | `Message.log` | `True` or `False` |
| `Sound` | `Message.sound` | `True` or `False` |
| `SoundFile` | `Message.sound_file` | `1-SpeakerTest.wav<1>`, or empty for no sound and for a built-in sound |
| `SoundRepeat` | `Message.sound_repeat` | 1 (the default), 3 for three times, 0 for a loop |
| `String1` to `String9` | `Message.texts` | The text in each language. An empty cell is an empty string. |

## Embedded values

A text can hold the live value of a tag. C-more writes it inside the text, and
`Message.texts` keeps the markup as it is. The fixture holds two kinds:

```text
<!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal, Justify=Leading Spaces,
  Use 1000 Separator=FALSE, Left Format="", Right Format="", Auto Check=FALSE,
  Total Digits=5, Fractional Digits=0)!>
<!<String> (Tag Name="Recipe Name", ByteSwap=False)!>
```

Each value is one line in the file. The syntax:

- A value starts with `<!<Numeric> (` or `<!<String> (` and ends with `)!>`. The text around
  it is ordinary text.
- Inside the parentheses is a list of `Name=Value` pairs, separated by a comma and a space. A
  value that may hold text, such as `Tag Name` and `Left Format`, is in double quotes.
- A Numeric value has these keys, in this order: `Tag Name`, `Display Data Type`, `Justify`,
  `Use 1000 Separator`, `Left Format`, `Right Format`, `Auto Check`, `Total Digits` and
  `Fractional Digits`. The fixture holds one Numeric value, with `Signed Decimal`,
  `Leading Spaces` and `FALSE` for the booleans.
- A String value has `Tag Name` and `ByteSwap`. It writes its boolean as `False`,
  where a Numeric value writes `FALSE`.
- The Language Edit export holds the same markup for a message's text, in the row
  `<Message>`, the message number and `Text`.

pycmore does not parse the markup. The fixture holds only these two values, so the other
display data types, justifications and keys are not known.

## What C-more never exports

- The Message Display object that shows a message, and the order in which that object shows
  messages.
- The sound file itself. `SoundFile` names an entry of the project's sound library, with a
  number: `1-SpeakerTest.wav<1>`. C-more imported a message with that name into the base
  projects, which have no sound file added, and showed no import log. The export after the
  import held the same name. Whether the panel plays a sound for that message is not known.
- A built-in sound's name. Message 12 has the Beep sound and exports an empty `SoundFile`.

## What Import does

The round trips of issue #16 imported the messages of `tests/message_candidates.py` into
CM5-T4W and CM5-T7W projects. Both panels gave the same results. The runs are in
`tests/fixtures/cmore/v9.03/roundtrip/`, and their README lists them.

C-more imported the messages of `build_candidate_messages` unchanged. They hold unicode,
commas, quotes, a double space and leading and trailing spaces in texts, texts such as `007`,
`1E3`, `=1+1` and `TRUE`, embedded values at the start, the middle and the end of a text,
colors with alpha 0, the text sizes 1 and 200, and a sound repeat count of 5. It also imported
the 255 messages of `build_max_messages`, numbered 20 to 274, in one file.

C-more refused these messages with a row in its import log, and it imported the other
messages of the file:

- A text of more than 200 characters, in any language: "The maximum number String1
  characters was exceeded." The message names the column.
- A Numeric value with more total digits than its tag's data type allows. For the
  `Signed_int_16` tag `Speed SP`, 5 total digits passed and 6 got "String1.Numeric.TotalDigits
  Data Range Error."
- A message number above 999: "MsgID is already exists in the Message Database or Data range
  Error."

C-more 9.03 also refused message 0 with the same MsgID error.

Another test imported messages into a CM5-T7W project only. C-more refused these:

- A text size below 1 or above 500: "TextSize Data Range Error."
- A sound repeat count below 0 or above 10, also if Sound is off: "SoundRepeat Data Range Error."

`format_messages_xls` and `write_messages_xls` raise `ValueError` for a text of more than
200 characters in any of String1 to String9, and for a number, a text size or a sound repeat
count that C-more refuses. Nothing is written. Pass `check_limits=False` to write the message anyway.
The writers always refuse a control character, such as a zero byte. A text can have a tab and a line break.

C-more counts a text after it expands each embedded value. The writers cannot know the length
of the expanded value, so they count only the text outside each complete `<!<` ... `!>`. An
unclosed `<!<` counts as plain text. C-more exported a message text of 225 characters with an
embedded value in `fixture_language.XLS`.

The writers do not check the Numeric digits, because the limit depends on the tag's data type.

## Jet's type guessing

The writer writes String1 to String9 as text cells. In `build_jet_messages`, messages 40 to 48
hold a String1 that looks like a number, such as `007`, `1E3` and `-5`, and messages 49 to 51
hold such a String2. C-more imported every text unchanged.

## Colors in a file from the EA9 editor

The EA9 editor 6.80 writes a color as a number from 0 to 127. It is the number of a color in the EA9 palette: 12 is grey and 24 is yellow. `read_messages_xls` looks at every color of the file. If each one is a number from 0 to 127, it returns the colors of the palette.

In a file from C-more 9.03, such a number would be an invisible color. So the writers refuse messages whose colors are all invisible with an ARGB number from 0 to 127. Pass `check_limits=False` to write them anyway.

pycmore writes only ARGB numbers. The EA9 editor refused a message with such a color, and its log said `TextForeColor Data Range Error`.

## Not confirmed

- The meaning of a repeat count of 0 when Sound is off.
- What Import does with a message number that the project holds, with Overwrite on and off.
- What Import does with an embedded value whose tag the project lacks.

## The file of C-more Micro

`read_messages_xls` refuses the file that C-more Micro Programming Software 4.51 exports. The fixture is `messages.XLS` in `tests/fixtures/cmore-micro/v4.51/tables/`. It has the same sheet and the same 19 columns, but these things differ:

- It has no marker row. The messages start in the second row.
- A color is a small number and not an ARGB integer. The messages in the installed samples have the colors 0 and 12.
- `TextSize` is a small number too, and not a size in points. The samples have the sizes 0, 2, 3 and 4.

The Message Database of C-more Micro shows one language and none of the other eight. Its help allows 128 characters in a text and 255 messages in a project.

C-more Micro 4.51 imported a message file in this layout, with "My file contains a Header Row" and the box for the overwrite ticked. For some values it stored something else:

- A new message with a `TextSize` above 6 got the size 2.
- A message that the import overwrote kept its old size. Its text color became its back color too. C-more Micro shows no back color for a message.
- A new message with the number 301 went into the project. The panel's simulator shows only the messages 1 to 255.
