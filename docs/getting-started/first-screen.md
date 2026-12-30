# Your first screen

Write a screen in Python, look at it in your browser, and import it into a copy of your project. To add only tags and alarms, follow the [quickstart](quickstart.md).

You need Windows, C-more 9.03, a project for a CM5 panel and [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python if you have none. For other panels, see [EA9](../guides/screens-import.md#import-into-an-ea9-project) and [C-more Micro](../guides/screens-micro.md).

## Install

In a terminal, make a folder for your scripts and add pycmore to it. You need pycmore 0.3 or later:

```bash
uv init --bare --python 3.13 plant-hmi
cd plant-hmi
uv add "pycmore[click]"
```

Without uv, make the folder yourself, and run `pip install "pycmore[click]"` in it. Then write `python pump.py` for `uv run pump.py`, and `pycmore` for `uv run pycmore`.

## Copy your project

Copy the project file, open the copy in C-more and close every dialog. Then pull its tags into the folder `plant`:

```text
> uv run pycmore pull plant
Pulled plant.cmpv into plant:
  4 tags
  1 message
  1 event
Wrote AGENTS.pycmore.md, cmore-cheatsheet.md, AGENTS.md and CLAUDE.md for AI agents.
```

## Write the script

Save this as `pump.py` in the folder `plant-hmi`:

```python
from pycmore import Tag
from pycmore.screens import PANEL_7IN, Panel, Screen, button, numeric_display, row, write_ea9

tags = [
    Tag("First_Start", "Discrete"),
    Tag("First_Stop", "Discrete"),
    Tag("First_Speed", "Signed_int_16"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(101, "Pump"):
        with row():
            button("Start", tag="First_Start", role="start")
            button("Stop", tag="First_Stop", role="stop")
        numeric_display("Speed, rpm", tag="First_Speed")

hmi.save_preview("preview", values={"First_Speed": 850})
write_ea9("pump.eap9", hmi, workspace="plant")
```

- `PANEL_7IN` is a CM5-T7W. Use [the constant of your panel](../guides/screens-look.md#another-panel-size).
- 101 is the screen number. Choose one that your project does not have.
- These tags are in the memory of the panel, so the buttons change nothing in your PLC. [Tags and PLCs](../guides/screens-tags.md) shows how to use the tags of your PLC.

## Look at the screen

```bash
uv run pump.py
```

Open `preview/index.html` in your browser:

![A screen with the buttons Start and Stop in a row, and a number below them](../guides/images/first-screen.svg)

The 850 is only a value for the preview, from `values=`. The panel shows the number in the tag. Change the script and run it again until you like the screen.

## Add the tags

```bash
# Write the three tags into plant/tags.csv.
uv run pycmore add-screens pump.eap9 plant

# See what the push will change: 3 tags to add, and nothing else.
uv run pycmore diff plant

# Add them to the open project.
uv run pycmore push plant
```

Save the project in C-more.

## Convert the file

The next command starts a C-more that you cannot see. Like each start of C-more, it [can connect to the panel](../guides/command.md#convert-screens) whose address C-more saved last. pycmore transfers nothing to it.

```bash
# Make pump.cmpv, which C-more can import.
uv run pycmore convert-screens pump.eap9
```

## Import it

In C-more:

1. Choose File > Import > Project Data and open `pump.cmpv`.
2. Tick Screen Data and Tag Name Database, and nothing else.
3. Select all screens and press OK.
4. Open screen 101, and save the project.

The operator cannot reach the screen yet. In C-more, add a button to the first screen that opens screen 101, and [one that goes back](../guides/screens-import.md#try-the-new-screens-first).

## Next steps

- [Into your project](../guides/screens-import.md#before-you-transfer): what to check before you transfer the project
- [Import the screens again](../guides/screens-import.md#import-the-screens-again): if you change the script later
- [Screens from Python](../guides/screens.md): rows, grids, and many screens from one function
- [Screen examples](../guides/examples.md): pumps, tanks and valves to copy
