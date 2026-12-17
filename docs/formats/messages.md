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
  number: `1-SpeakerTest.wav<1>`. What C-more does with a name that the project lacks is not known.
- A built-in sound's name. Message 12 has the Beep sound and exports an empty `SoundFile`.

## Limits not confirmed

Issue #16 tests these in C-more with the messages of `build_candidate_messages` and
`build_max_messages` in `tests/message_candidates.py`.

- The largest message number and the largest text size. A Message Display object shows up to
  255 messages, but nothing says a message number stops at 255.
- The longest text. The 256 asterisks of the marker row suggest 256 characters.
- A sound repeat count above 3, and the meaning of a repeat count of 0 when Sound is off.
- What Import does with a `SoundFile` that the project's sound library lacks, with a message
  number that exists, with Overwrite off, and with a tag name that the project lacks.
- Colors with an alpha channel other than 255.
- A text that holds only digits, or a number cell mixed with text in one column. Jet chooses a
  column's type from its first rows.
