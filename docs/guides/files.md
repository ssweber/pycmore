# Files from Python

Write files that C-more imports, and read the files that it exports. C-more does not have to run, so this works on any system. Each function pair matches one import and export dialog of C-more 9.03:

| Read | Write | In C-more |
|---|---|---|
| `read_tags_csv` | `write_tags_csv` | Tag Name Database, with CSV Format "C-more (Default)" |
| `read_events_xls` | `write_events_xls` | Event Manager, Simple (Alarm Only) |
| `read_events_all_xls` | `write_events_all_xls` | Event Manager, All |
| `read_messages_xls` | `write_messages_xls` | Message Database |
| `read_language_xls` | `write_language_xls` | File, Import and Export, Language Edit |

Import the tags before the events and messages that use them. C-more refuses an event whose tag the project does not have. Turn on "My file contains a Header Row" in the import dialog of an `.xls` file.

Each `write_*` function has a `format_*` partner, such as `format_tags_csv`. It returns the content of the file and writes nothing: text for the tag CSV, bytes for an `.xls` file.

## Tags

```python
from pycmore import Tag, write_tags_csv

pump_fault = Tag("Pump Fault", "Discrete", "C10", device_name="DEV001", protocol_id=113)
tank_level = Tag("Tank Level", "Signed_int_16", "DS20", device_name="DEV001", protocol_id=113)
batch_count = Tag("Batch Count", "Signed_int_32")  # an internal tag

count = write_tags_csv("tags.csv", [pump_fault, tank_level, batch_count])
print(count)  # 3
```

A tag of a PLC needs the name of its device in the C-more project, and the protocol number of that device. 113 is AutomationDirect CLICK Ethernet. For another PLC, export the Tag Name Database of a project that uses it, and copy the number. No test has imported a tag of another PLC. If you give an address but leave out the device or the protocol number, `write_tags_csv` raises `ValueError`.

`Tag` accepts a data type as text or as a `TagDataType` member, and raises `ValueError` for any other text. The other classes treat their fixed choices in the same way.

To build the tags from CLICK nicknames, see [CLICK nicknames](nicknames.md#from-python).

## Events with an alarm

```python
from pycmore import AlarmAction, Color, Event, TagTrigger, write_events_xls

alarms = [
    Event(
        number=1,
        name="Pump fault",
        trigger=TagTrigger.for_tag(pump_fault),  # starts when the tag goes ON
        actions=[AlarmAction(["Pump fault", "Pumpenstörung"], require_confirmation=True)],
    ),
    Event(
        number=2,
        name="Tank level",
        trigger=TagTrigger.for_tag(tank_level, "Outside", 100, 900),
        actions=[AlarmAction(["Tank level out of range"], text_color=Color(255, 0, 0))],
    ),
]
write_events_xls("events.xls", alarms)
```

An event has one trigger and a list of actions. The Simple layout holds only events with a `TagTrigger` and one `AlarmAction`. `TagTrigger.for_tag` picks the trigger's data type code from the tag. The state is `"ON"` or `"OFF"` for a Discrete tag, and `"Outside"` or `"Range"` for a number.

You import this `.xls` file in C-more's Event Manager. pycmore has no function yet that puts events built in Python into a workspace for `pycmore push`. `push` reads events from the workspace's `events.json` only.

## Events with other actions

```python
from pycmore import ScheduleTrigger, SoundAction, TagAction, write_events_all_xls

start = Event(
    number=3,
    name="Weekday start",
    trigger=ScheduleTrigger(["MON", "TUE", "WED", "THU", "FRI"]),
    actions=[
        SoundAction(repeat=2),
        TagAction("Batch Count", "S32", value="0", value_format="Signed Decimal"),
    ],
)
write_events_all_xls("events_all.xls", [*alarms, start])
```

The All layout holds every trigger and action.

- Triggers: `TagTrigger`, `ScheduleTrigger`, `ScreenTrigger` and `TagCombinationTrigger`.
- Actions: `AlarmAction`, `TagAction`, `TagCopyAction`, `SoundAction`, `ScreenCaptureAction`, `MailAction`, `FTPAction`, `BacklightAction`, `ScreenChangeAction`, `MessageBoxAction` and `MathAction`.

The [event notes](../formats/events.md#all-layout) say which values C-more accepted for each one, and which ones nobody has confirmed.

## Messages

```python
from pycmore import Message, write_messages_xls

messages = [
    Message(1, texts=["Filling", "Füllen"]),
    Message(2, texts=["Tank full"], log=True),
]
write_messages_xls("messages.xls", messages)
```

C-more holds nine languages for each text. `texts` accepts up to nine strings, language 1 first. The languages that you leave out are empty.

## Read an export

```python
from pycmore import read_messages_xls, read_tags_csv

tags = read_tags_csv("tags.csv")
print(tags["Tank Level"].address)  # DS20

texts = read_messages_xls("messages.xls")
print(texts[2].texts[0])  # Tank full
```

Each reader returns a dict in the order of the file. The key is the tag name, the event number, the message number or a `LanguageKey`. Each writer accepts such a dict or any list of records. The readers raise `ValueError` for a file that does not look like C-more's export. The message names the file and the row.

The records are frozen dataclasses. Use `dataclasses.replace` to change one:

```python
from dataclasses import replace

tags["Tank Level"] = replace(tags["Tank Level"], address="DS21")
write_tags_csv("tags.csv", tags)
```

## Translate a project

Export File, Export, Language Edit in C-more, change one language, and import the result:

```python
from pycmore import LanguageKey, read_language_xls, set_language_text, write_language_xls

rows = read_language_xls("language_export.XLS")
pump = LanguageKey("Screen 1", "PB_Pump", "OnText")  # screen, object, property
texts = {pump: "Pumpe ein"}

changed = set_language_text(rows, 2, texts)  # language 2
write_language_xls("language.xls", [changed[key] for key in texts])
```

Several texts can have the same screen, object and property, such as those of the buttons of a selector. The fourth part of the key is then the index of the text, counted from 0: `LanguageKey("Pumps", "SE_Speed", "OnTextArray", 1)`. The names of these properties end with `Array`. [Objects with several texts](../formats/language.md#objects-with-several-texts) lists them.

Import the file before you close the project. If you closed it, export Language Edit again first. Otherwise C-more can stop with "Failed to open document." [Known limits](../limits.md#export-language-edit-just-before-an-import) says when.

Start from an export. The import replaces all nine texts of each row in the file, and an empty cell empties that text. `set_language_text` keeps the other eight languages. It accepts messages and events too.

**An import that changes language 1 of an object's `OffText`, of an `OffTextArray` (selector), of a `TextArray` (valve) or of the `Text` of a box can make C-more 9.03 crash.** After such an import, save the project with Save Project As, close C-more, start it again and open the saved project. Until then, do not run `pycmore push`, and do not open the Tag Name Database or the Message Database. [Language Edit can crash C-more](../limits.md#language-edit-can-crash-c-more) has the details.

If pycmore wrote the screens of the project, `pycmore check-languages` finds a translation that is too long for its object. [Translations](screens.md#translations) has the steps.

## Limits

The writers refuse a value that C-more refused or dropped when it was tested, such as a message text of more than 200 characters. They raise `ValueError` and write no file. The message names the record and the limit. To write the value anyway, pass `check_limits=False`. [File formats](../formats/index.md) lists the limits of each file.

After an import, read C-more's import log. C-more imports the rows that it accepts and lists the rows that it refuses there.

## See also

- [API reference](../reference/index.md)
- [File formats](../formats/index.md)
- [The pycmore command](command.md): change an open project without an import
