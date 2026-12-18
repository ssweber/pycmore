# pycmore

Change the tags, messages and alarm events of an AutomationDirect C-more project as text, while the project is open in C-more Programming Software 9.03. Save pictures of its screens. Read and write C-more's import and export files from Python.

pycmore works on the C-more panel. [ClickNick](https://pyrung.com/clicknick/) and [pyrung](https://pyrung.com/pyrung/) work on the CLICK PLC's program. ClickNick adds tools to the CLICK software, and pyrung lets you write the ladder logic in Python. pycmore adds the tags that you choose from that program to the panel's project.

Documentation: https://pyrung.com/pycmore/

## Is it for you?

- The `pycmore` command needs Windows and C-more Programming Software 9.03. It refuses any other C-more version.
- The command adds and changes tags of CLICK PLCs, and C-more's internal tags. It refuses to write a tag of any other PLC.
- It cannot open a `.cmpv` project file, and it cannot add or change the objects on a screen.
- The Python functions work on any system, and C-more does not have to run.

AutomationDirect did not make pycmore and does not support it. The [known limits](https://pyrung.com/pycmore/limits/) list what pycmore does not do, and the faults of C-more 9.03 that you should know about.

## Installation

For the `pycmore` command, with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv tool install "pycmore[click]"
```

To use pycmore from Python:

```bash
pip install "pycmore[click]"
```

The `click` extra adds tags from CLICK nicknames. Leave it out if you do not need that. Requires Python 3.11 or later.

## Change an open project

Save your project in C-more and copy its `.cmpv` file in File Explorer, because pycmore has [no undo](https://pyrung.com/pycmore/limits/#undo-a-push). Close every dialog of C-more. Then copy the project's tags, messages and events into a folder:

```text
> pycmore pull plant
Pulled plant.cmpv into plant:
  4 tags
  1 messages
  1 events
```

Edit `plant/tags.csv`, `plant/messages.json` or `plant/events.json`. Keep `tags.csv` in Windows-1252 and the JSON files in UTF-8. This line in `tags.csv` adds a tag:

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

Check the change in C-more, then save the project there. pycmore never saves it, but C-more may [save by itself](https://pyrung.com/pycmore/limits/#c-more-may-save-by-itself).

`push` adds and updates records and never deletes one. It refuses to write while C-more is busy, or if the project changed since the `pull`. The [quickstart](https://pyrung.com/pycmore/getting-started/quickstart/) also adds an alarm.

## Write import files from Python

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
- **File formats**: the columns and limits of each file, with what C-more 9.03 did when it imported them. [Notes](https://pyrung.com/pycmore/formats/)

## Development

```bash
uv sync --all-extras --dev    # Install dependencies
make test                     # Run tests
make lint                     # Lint (ruff, ty)
make docs-check               # Build and check the docs site
make                          # Install, lint and test
```

`devtools/` holds a tool that drives C-more on a hidden Windows desktop, to check each format against C-more itself. It needs C-more 9.03 and is not part of the package.

## License

[MIT](https://github.com/ssweber/pycmore/blob/main/LICENSE)
