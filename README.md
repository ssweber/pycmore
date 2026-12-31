# pycmore

**Write the screens of your C-more panel in Python.** Say what goes on a screen, look at it in your browser, and import it into your project. pycmore picks the places, sizes, colors and fonts, and warns you if a text does not fit.

It works for CM5, EA9 and C-more Micro panels, with the same functions. A C-more Micro has [fewer of them](https://pyrung.com/pycmore/guides/screens-micro/).

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, button, lamp, numeric_display, numeric_entry
from pycmore.screens import Panel, Screen, row, text_display, write_ea9

plc = Device("click")
tags = [
    plc.tag("Start", "C1"),
    plc.tag("Stop", "C2"),
    plc.tag("Valve_Open", "Y1"),
    plc.tag("State", "DS1"),
    plc.tag("Level", "DS2"),
    plc.tag("Setpoint", "DS3"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Fill tank"):
        with row():
            text_display(
                "State",
                tag="State",
                states={0: "Stopped", 1: "Filling", 2: "Too full"},
                roles={1: "success", 2: "danger"},
                grow=1,
            )
            lamp("Valve", tag="Valve_Open", on="OPEN", off="CLOSED")
        with row():
            numeric_display("Level, %", tag="Level", limits=(0, 100), grow=1)
            numeric_entry("Fill to, %", tag="Setpoint", limits=(0, 90), grow=1)
        with row(grow=1):
            button("Start", tag="Start", role="start", grow=1)
            button("Stop", tag="Stop", role="stop", grow=1)

hmi.save_preview("preview", values={"State": 1, "Valve_Open": True, "Level": 62, "Setpoint": 80})
write_ea9("tank.eap9", hmi)
```

![The preview: the state Filling in green, an open valve, two numbers, Start and Stop](https://raw.githubusercontent.com/ssweber/pycmore/main/docs/guides/images/readme.svg)

Run the script, and open `preview/index.html` in your browser. When you like the screen, `pycmore convert-screens tank.eap9` makes a file that C-more 9.03 imports. [Your first screen](https://pyrung.com/pycmore/getting-started/first-screen/) goes from the install to the imported screen, and [Into your project](https://pyrung.com/pycmore/guides/screens-import/) up to the running panel.

You stay in charge: pycmore never transfers a project to a panel, and it does not save the project that you have open. You check the changes in C-more, and save when you're happy. Only `pycmore push --alarms` changes a saved project file, and it copies the file first. But [C-more may save a change by itself](https://pyrung.com/pycmore/guides/recovery/#c-more-can-save-by-itself), so work on a copy of your project.

Documentation: https://pyrung.com/pycmore/

## What it does

- **New screens**: buttons, lamps, numbers, gauges, trends, recipes, alarm lists and more. [Guide](https://pyrung.com/pycmore/guides/screens/), [examples](https://pyrung.com/pycmore/guides/examples/)
- **Old projects**: `pycmore write-script` turns an `.eap9` project or a C-more Micro `.mgp` project into a Python script. Tidy up the script, and import the new screens. It cannot read the screens of a `.cmpv` project. [Guide](https://pyrung.com/pycmore/guides/screens-old-project/)
- **Tags, messages and alarms**: `pycmore pull` copies them from the open project into text files. Edit the files, by hand or with an AI agent, and `pycmore push` writes them back. [Guide](https://pyrung.com/pycmore/guides/command/)
- **CLICK nicknames**: use them as tags in your screens, or add them to the open project with `pycmore add-nicknames`. [Guide](https://pyrung.com/pycmore/guides/nicknames/)
- **Screen pictures**: `pycmore screenshot` saves every screen of a project that is open in C-more 9.03. [Guide](https://pyrung.com/pycmore/guides/screenshots/)
- **Files from Python**: read and write the files that C-more imports and exports. [Guide](https://pyrung.com/pycmore/guides/files/), [formats](https://pyrung.com/pycmore/formats/)

pycmore is for the panel. For the PLC, see [ClickNick](https://pyrung.com/clicknick/), which adds tools to the CLICK software, and [pyrung](https://pyrung.com/pyrung/), which lets you write and test ladder logic in Python.

## Install

You need Python 3.11 or later, and pycmore 0.4 or later for the screens. Make a folder for your scripts, and add pycmore to it with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv init --bare --python 3.13 plant-hmi
cd plant-hmi
uv add "pycmore[click]"
```

In that folder, `uv run pycmore pull plant` copies the tags, messages and alarms of the open project into the folder `plant`, and `uv run pump.py` runs your script `pump.py`. On a second computer, `uv sync` installs the same version of pycmore from the `uv.lock` in the folder.

Without uv, run `pip install "pycmore[click]"`. If you only want the `pycmore` command and write no scripts, run `uv tool install "pycmore[click]"`.

pycmore works with C-more Programming Software 9.03, the EA9 editor 6.80 and C-more Micro 4.51 on Windows. It makes the tags of a CLICK, a Productivity and a Do-more. For another PLC, it uses [the tags that your project has](https://pyrung.com/pycmore/guides/screens-tags/#a-modbus-device-or-another-plc). You need Windows. Only the preview and [the files from Python](https://pyrung.com/pycmore/guides/files/) work on any system.

**Try your screens on a copy of the project first.** Our test screens ran in the simulators of C-more 9.03, the EA9 editor and C-more Micro, and some of them on a CM5-T4W panel, but on no other panel. The [known limits](https://pyrung.com/pycmore/limits/) say what does not work and what nobody has tested. Read the [changelog](https://github.com/ssweber/pycmore/blob/main/CHANGELOG.md) before you upgrade.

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

Copyright (c) 2026 ssweber. This Source Code Form is subject to the terms of the [Mozilla Public License, v. 2.0](https://github.com/ssweber/pycmore/blob/main/LICENSE).

- You can use pycmore at work and in closed programs.
- If you give somebody a program that contains pycmore, tell them where to get pycmore's source. If you changed files of pycmore, make your changed files available under the MPL.
- The license does not cover the screens and files that you make with pycmore.
- pycmore ships three blank projects (`src/pycmore/ea9/base_*.gz`) that AutomationDirect's software saved. The MPL does not cover what that software put in them.

Versions 0.0.1 and 0.1.0 have the [MIT license](https://github.com/ssweber/pycmore/blob/v0.1.0/LICENSE).
