# pycmore

Read and write the files that AutomationDirect C-more HMI programming software (CM5, v9.03) imports and exports: the tag name database, the Event Manager database, the message database and Language Edit.

Early work. The plan is in [docs/prd.md](docs/prd.md); progress is tracked in the GitHub issues.

## Example

```python
from pycmore import (
    AlarmAction,
    Color,
    Event,
    Message,
    SoundAction,
    Tag,
    TagAction,
    TagTrigger,
    write_events_all_xls,
    write_events_xls,
    write_messages_xls,
    write_tags_csv,
)

tags = [
    Tag("Pump Fault", "Discrete", "C10", device_name="DEV001", protocol_id=113),
    Tag("Tank Level", "Signed_int_16", "DS20", device_name="DEV001", protocol_id=113),
    Tag("Batch Count", "Signed_int_32"),  # an internal tag
]
events = [
    Event(
        number=1,
        name="Pump fault",
        trigger=TagTrigger.for_tag(tags[0]),  # Discrete, going ON
        actions=[AlarmAction(["Pump fault", "Pumpenstörung"], require_confirmation=True)],
    ),
    Event(
        number=2,
        name="Tank level",
        trigger=TagTrigger.for_tag(tags[1], "Outside", 100, 900),
        actions=[AlarmAction(["Tank level out of range"], text_color=Color(255, 0, 0))],
    ),
]
# The All layout also writes the other actions of the Event Manager.
all_events = [
    *events,
    Event(
        number=3,
        name="Count batches",
        trigger=TagTrigger.for_tag(tags[0]),
        actions=[
            TagAction("Batch Count", "S32", value="1", value_format="Signed Decimal"),
            SoundAction(),
        ],
    ),
]
messages = [
    Message(1, texts=["Filling"]),
    Message(2, texts=["Tank full", "Tank voll"], log=True),
]

write_tags_csv("tags.csv", tags)  # Tag Name Database, Import, C-more (Default)
write_events_xls("events.xls", events)  # Event Manager, Import, Simple (Alarm Only)
write_events_all_xls("events_all.xls", all_events)  # Event Manager, Import, All
write_messages_xls("messages.xls", messages)  # Message Database, Import
```

Each format has a `read_*` function that returns a dict keyed by tag name, event number, message number or `LanguageKey`, in file order. Each `write_*` function accepts that dict or a list, refuses two records with the same key, and returns the number of records written. The Event Manager has two layouts: `read_events_xls` and `write_events_xls` handle Simple (Alarm Only), which holds tag triggers and alarm actions, and `read_events_all_xls` and `write_events_all_xls` handle All, which holds every trigger and action. Each `format_*` function returns the file's content without writing it: text for the tag CSV and bytes for an `.xls` file. `Message`, `AlarmAction` and `LanguageRow` hold one text for each of C-more's nine languages (`LANGUAGES`). If you give fewer texts, the rest are "". `set_language_text` changes one language of many messages, events or Language Edit rows. `click_tag` and `tags_from_nicknames` build the tags that C-more's CLICK preset creates (`pip install pycmore[click]`). The notes in [docs/formats](docs/formats) describe each file.

## Development

```bash
uv sync --all-extras --dev    # Install dependencies
make test                     # Run tests
make lint                     # Lint (ruff, ty)
make                          # Install, lint and test
```

`devtools/` holds a runner that drives C-more on a hidden Windows desktop to check each format against C-more itself. It needs C-more 9.03 installed and is not part of the package.
