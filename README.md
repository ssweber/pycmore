# pycmore

**Edit your C-more project as text.** Pull the tags, messages and alarms out of the project that you have open, change them in any editor or with an AI agent, and push them back.

It can also bring your CLICK nicknames over as tags, and save a picture of every screen. From Python, it reads and writes the files that C-more imports and exports.

You stay in charge: pycmore never saves your project. You check the changes in C-more, and save when you're happy.

pycmore is for the panel. For the PLC, see [ClickNick](https://pyrung.com/clicknick/), which adds tools to the CLICK software, and [pyrung](https://pyrung.com/pyrung/), which lets you write and test ladder logic in Python.

Documentation: https://pyrung.com/pycmore/

## Install

With [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv tool install "pycmore[click]"
```

Works with C-more Programming Software 9.03 on Windows, and CLICK PLCs. To use pycmore from your own Python code, on any system: `pip install "pycmore[click]"`. Requires Python 3.11 or later.

## Quick example

Open your project in C-more, then copy its tags, messages and alarms into a folder:

```text
> pycmore pull plant
Pulled plant.cmpv into plant:
  4 tags
  1 message
  1 event
```

Edit `tags.csv`, `messages.json` or `events.json` in that folder. This line in `tags.csv` adds a tag:

```csv
113,"DEV001","Tank High","Discrete",1,0,"C100",0,0
```

See what would change, then write it into the open project:

```text
> pycmore diff plant
tags: 1 to add, 0 to update, 4 unchanged
messages: 0 to add, 0 to update, 1 unchanged
events: 0 to add, 0 to update, 1 unchanged
  + tag Tank High
      data_type: Discrete
      address: C100
      device_name: DEV001
      protocol_id: 113
> pycmore push plant
Wrote to plant.cmpv: 1 tag added.
Backup of EA_.mdb: plant\.pycmore\backups\plant-EA_-20261217-093000.mdb
C-more's Tag Name Database opened and closed with OK.
Save the project in C-more to keep the changes.
```

Look it over in C-more, then save there. Changed your mind? See [Undo a push](https://pyrung.com/pycmore/limits/#undo-a-push). The [quickstart](https://pyrung.com/pycmore/getting-started/quickstart/) adds an alarm too.

## From Python

pycmore also reads and writes the files that C-more imports and exports:

```python
from pycmore import AlarmAction, Event, Tag, TagTrigger, write_events_xls, write_tags_csv

pump_fault = Tag("Pump Fault", "Discrete", "C10", device_name="DEV001", protocol_id=113)
alarm = Event(
    number=1,
    name="Pump fault",
    trigger=TagTrigger.for_tag(pump_fault),  # starts when the tag goes ON
    actions=[AlarmAction(["Pump fault", "Pumpenstörung"])],  # languages 1 and 2
)

write_tags_csv("tags.csv", [pump_fault])
write_events_xls("events.xls", [alarm])
```

Import `tags.csv` in C-more's Tag Name Database, then `events.xls` in the Event Manager with the Simple (Alarm Only) layout.

## What's included

- **The command**: `pull`, `diff` and `push` change an open project. `status`, `list` and `get` show it. [Guide](https://pyrung.com/pycmore/guides/command/)
- **CLICK nicknames**: `pycmore add-nicknames` adds tags from a nickname CSV of CLICK or ClickNick, and moves the tags whose address changed. [Guide](https://pyrung.com/pycmore/guides/nicknames/)
- **Screen pictures**: `pycmore screenshot` saves one screen or every screen of the open project as PNG files. [Guide](https://pyrung.com/pycmore/guides/screenshots/)
- **Files from Python**: read and write the files of the Tag Name Database, the Event Manager, the Message Database and Language Edit. [Guide](https://pyrung.com/pycmore/guides/files/)
- **File formats**: the columns and limits of each file. [Notes](https://pyrung.com/pycmore/formats/)

See also the [known limits](https://pyrung.com/pycmore/limits/).

pycmore is an independent project, not affiliated with or endorsed by AutomationDirect.

## Development

```bash
uv sync --all-extras --dev    # Install dependencies
make test                     # Run tests
make lint                     # Lint (ruff, ty)
make docs-check               # Build and check the docs site
make                          # Install, lint and test
```

## License

[MIT](https://github.com/ssweber/pycmore/blob/main/LICENSE)
