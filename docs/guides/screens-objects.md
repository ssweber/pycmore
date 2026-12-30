# Objects and roles

This page shows what you can put on a screen, and which role gives an object its color. The [cheat sheet](cheatsheet.md#the-objects) has every object with a short call. [Rows, columns, grids and groups](screens.md#rows-columns-grids-and-groups) shows how to place them. If you installed pycmore with `uv add`, write `uv run pycmore` for `pycmore`.

## Buttons, lamps and other objects

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, alarm_list, button, gauge, lamp, row
from pycmore.screens import selector, switch, text, when

plc = Device("click")
tags = [
    plc.tag("Auto", "C1"),
    plc.tag("Reverse", "C2"),
    plc.tag("Fault", "C3"),
    plc.tag("Speed", "DS1"),
    plc.tag("Mode", "DS2"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Mixer", next="Alarms"):
        with row():
            switch("Automatic", tag="Auto")
            button("Forward", on="Reverse", tag="Reverse", action="toggle")
            lamp("Fault", tag="Fault", role="danger", on="FAULT", off="OK")
            text("Too fast", width=160, visible=when("Speed", ">", 1500))
        with row(grow=1):
            gauge("Speed, rpm", tag="Speed", limits=(0, 1800), grow=1)
            selector("Mode", tag="Mode", states={1: "Off", 2: "Slow", 4: "Fast"}, grow=1)
    with Screen(2, "Alarms", back="Mixer"):
        alarm_list(grow=1)

hmi.save_preview("preview")
```

![A switch, a button, a lamp, a text, a gauge and a selector with three buttons](images/objects.svg)

- A `button` keeps its tag on only while the operator presses it. With `action="toggle"`, each press changes the tag to its other state. Such a button looks the same in both states unless you pass `on=`. Then pycmore gives a warning, unless something else on the screen shows the tag. [`ActionName`](../reference/api/screens.md#pycmore.screens.ActionName) lists the other actions.
- A `button` with the tag of an output, such as Y1, writes the output itself. If the PLC program writes it too, the press has no effect or only a short one. So on a page that turns on outputs by hand, give each button a bit of its own, such as C1. [Inputs and outputs](examples.md#inputs-and-outputs) shows such a page.
- `button("Start", tag="Pump1_Start", lamp="Pump1_Run", on="Runs")` writes one bit and shows another. It has the text "Runs" and the color of a running pump only while Pump1_Run is on. That color is the one of the role `success`, which a button with `lamp=` has if you pass no `role=`. A Stop keeps its color in both states, so pass `on=` there. Use `lamp=` if your PLC decides whether a press has an effect. The operator then sees that the pump runs, and not only that the button was pressed.
- `picture_button("gear.png", tag="Setup")` is a button with a picture from a PNG or BMP file. With `on=` and `off=`, it has a picture for each state of its bit. With `lamp=`, its pictures show the state of another bit, and its color stays the same. `role="stop"` gives it the color of a Stop.
- An `alarm_list` shows the active alarms. An alarm that ends leaves the list, also if nobody has confirmed it. To keep such an alarm in sight, add a list with `alarm_list(history=True)`.
- `visible=` takes a Discrete tag, or a comparison with `when`. The object shows only while it is on or true.
- The numbers of a `selector` are 1, 2, 4, 8 and so on, because C-more gives each button one bit.
- For Hand, Off and Auto with a bit for Hand and one for Auto, use `selector("Pump 1", tags={"P1_Hand": "Hand", "P1_Auto": "Auto"}, off="Off")`. Its first button is Off and turns both bits off. Off is not a Stop. For a Stop, add a `button` with `role="stop"`.
- With `tags=`, two bits of a `selector` can be on at the same time. The PLC can turn both on, and for a press the panel writes one bit after the other. Both buttons are then lit, and Off is not. So use the bits in the PLC in a way that only one of them counts.
- A `lamp` is a status with a color, such as RUN in green. With `look="lock"`, it is [a drawing](screens-micro.md#drawings-of-a-lamp) of C-more Micro. A `text_display` is words to read. It shows the text in a tag, one of two texts for a bit, or a text for each number.
- `numeric_display`, `numeric_entry`, `gauge`, `bar` and `slider` accept `digits=` and `decimals=`. Their `limits=` are the numbers that the operator sees, and so are the `zones=` of a `gauge`. A `bar` has one color and no `zones=`. With `numeric_entry("Level, %", tag="Level", limits=(0, 100), decimals=1)`, the operator can enter 0.0 to 100.0. If the tag holds whole numbers, C-more only puts a point into the number, so the PLC gets 505 for 50.5. Then pass the same `decimals=` to each object of the tag. pycmore gives a warning if one object shows 505 as 50.5 and another one as 505 or 5.05. If a tag sets the point of an object, pycmore can only compare it with an object without a point.
- If the tag of a `numeric_display` can have more digits than `digits=`, pycmore gives a warning. If your PLC never sends such a number, say so with `limits=`, as in `digits=3, limits=(0, 999)`. The warning then ends. Nothing checks this promise, and C-more does not get it.
- A `trend`, an `up_down`, a recipe and `when` use the number in the tag, such as 505 for 50.5. In a new project, use a floating point tag for a number with a point, because the tag then has 50.5. `when` refuses such a tag, so let the PLC compare it. If an object shows whole numbers with decimals, a warning asks you to check these numbers. `index.html` of `save_preview` lists them all. The warning stays when they are right. To avoid it, pass what the operator reads as a `Decimal` of Python's `decimal` module, such as `Decimal("50.5")` for 505. Write the quotes and each digit that the operator reads, as in `Decimal("50.0")`. If every object that shows the tag scales it or gets its point from a tag, pass the number in the tag. Pass the tags to `Panel(tags=...)`, because pycmore must know their types.

Here the PLC writes a number for each step, and the panel shows its text. The step 9 has the color of a fault:

```python
from pycmore.screens import PANEL_7IN, Panel, Screen, row, text_display
from pycmore.tags import Tag, TagDataType

tags = [Tag("Step", TagDataType.SIGNED_INT_16), Tag("Guard_Open", TagDataType.DISCRETE)]
STEPS = {0: "Ready", 1: "Filling", 2: "Heating", 9: "Too hot"}

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Mixer"), row():
        text_display("Step", tag="Step", states=STEPS, roles={9: "danger"})
        text_display("Guard", tag="Guard_Open", on="Guard open", off="Guard closed")
```

While the tag has a number without a text, such as 3, the object is empty and gray. So give each number that the PLC can write a text.

The steps can also be the members of an `IntEnum`, as in `states={Step.FILL: "Filling", Step.HEAT: "Heating"}`.

Some inputs are on while everything is good, such as the contact of an emergency stop. A `lamp` is gray while its bit is off, so give this one the colors of a fault:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, PLANT_LIGHT, Panel, Screen, lamp, row

bad = PLANT_LIGHT.danger
red_when_off = {"off.text_color": bad.text, "off.back_color": bad.back}

with Panel(PANEL_7IN, tags=[Device("click").tag("EStop_OK", "X1")]) as hmi:
    with Screen(1, "Safety"), row():
        lamp("Emergency stop", tag="EStop_OK", on="OK", off="PRESSED", settings=red_when_off)
```

The lamp says OK in green while the bit is on, and PRESSED in red while it is off. The same call works for a C-more Micro.

These objects need no tag:

- `clock("Time")` shows digits, and `clock("Time", look="analog")` a round clock with hands.
- `qr("https://example.com/manual", label="Manual")` shows a QR code. The text can have only ASCII characters. The preview shows no real code, so scan the code on the panel before you rely on it.
- `system_button("Screen off", action="screen_off")` turns the screen off, for example to clean it. The actions `hour_up` and `hour_down` change the clock of the panel by an hour.
- `brightness("Brightness")` and `volume("Volume")` have arrows that change the brightness of the screen and the volume. A CM5 panel needs a USB audio adapter to play a sound file.
- `language_button("Deutsch", language=2)` changes the language of the panel. It changes only texts that have a translation, so [translate the project](files.md#translate-a-project) after the import.

The [API reference](../reference/api/screens.md) lists every object, such as `bar`, `slider` and `picture`, with its arguments.

## The roles

A role says what a color means. The words are those of Bootstrap, and only `start` and `stop` are from pycmore:

| Role | On a machine, for example | Color in the default theme |
|---|---|---|
| `success` | running, OK, guard closed | green |
| `info` | the operator has to do something, held | blue |
| `warning` | suspended, close to a limit | yellow |
| `danger` | fault, aborted | red |
| `light` | on, and nothing to do: done, control power | white |
| `primary` | the main button of a screen, such as Reset | dark blue |
| `secondary` | any other button | gray |
| `start`, `stop` | the buttons that start and stop something, such as a pump | green, red |

Pass `role="stop"` to every button that stops something, also to the Stop of a single pump. Only for such a button does pycmore check everything that can cover it, also a popup. `danger` is red too, but it is for a fault.

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_4IN, Panel, Screen, lamp, row

bits = [Tag("On", TagDataType.DISCRETE), Tag("Off", TagDataType.DISCRETE)]

with Panel(PANEL_4IN, tags=bits) as hmi:
    with Screen(1, "Roles"), row():
        for role in ("success", "info", "warning", "danger", "light"):
            lamp(role, tag="On", role=role, width=68)
        lamp("off", tag="Off", width=68)

hmi.save_preview("preview", values={"On": 1})
```

![Five lamps that are on, in green, blue, yellow, red and white, and a gray lamp that is off](images/roles.svg)

- The first five are for a state. `lamp`, `text`, `box`, `circle` and `line` accept them as `role=`. A `text_display` with `states=` accepts them in `roles=`, and a `gauge` in `zones=`.
- `button`, `switch`, `picture_button` and `recipe_button` accept all nine. A `screen_button` accepts all except `start` and `stop`. These objects always have the color of their role, so a `switch` with `role="success"` is green while it is off too. A `button` with `lamp=` is different: it has the color only while its bit is on, unless its role is `stop`.

You decide which state gets which role. This display shows some of the states of PackML:

```python
from pycmore.screens import PANEL_7IN, text_display

STATES = {2: "Stopped", 4: "Idle", 5: "Suspended", 6: "Execute", 9: "Aborted", 11: "Held", 17: "Complete"}
ROLES = {2: "light", 5: "warning", 6: "success", 9: "danger", 11: "info", 17: "light"}

with Panel(PANEL_7IN, tags=[Tag("State", TagDataType.SIGNED_INT_16)]) as hmi:
    with Screen(1, "Filler"):
        text_display("State", tag="State", states=STATES, roles=ROLES)
```

- Idle has no role here, so it has the colors of any other value to read. In the default theme that is a light gray, close to the white of `light`.
- The screen should match the lights on the machine. If the machine shows blue while it is held, give Held the role `info`. If its lights have other colors, change the colors of the roles in [your theme](screens-look.md#your-own-look).

## Recipes

A `recipe_button` writes a value to each of several tags. With `values=`, the values are fixed:

```python
from pycmore.screens import PANEL_7IN, Panel, Screen, recipe_button

with Panel(PANEL_7IN) as hmi, Screen(1, "Drinks"):
    recipe_button("Cola", values={"Speed": 100, "Heat": True})
```

With `values_from=`, each tag gets the value that another tag has at the press. Here `Speed` gets the value of `Cola_Speed`. As in `values=`, the button writes to the tag before the colon:

```python
from pycmore.screens import PANEL_7IN, Panel, Screen, column, numeric_entry, recipe_button

with Panel(PANEL_7IN) as hmi, Screen(1, "Drinks"), column():
    numeric_entry("Cola speed", tag="Cola_Speed", limits=(0, 200))
    recipe_button("Cola", values_from={"Speed": "Cola_Speed"})
```

- **Use `values=`** if the recipe never changes, or if nobody may change it on the panel. To change it, change your code and transfer the project again.
- **Use `values_from=`** if an operator may change the recipe on the panel, or if your PLC calculates it. Add a `numeric_entry` for each tag that the button copies. Limit what the operator can enter with `limits=`, because the button copies any value. If these tags are those of the PLC, the recipe is in the PLC, and a new transfer of the project does not change it.

One button can have both. The two tags of a copy need the same data type. If an object shows one of them with `decimals=`, show the other one with the same number of decimals.

A `recipe_table_button` is a button that opens a table of recipes on the panel. The operator selects a row and presses Write. [`recipe_table_button`](../reference/api/screens.md#pycmore.screens.recipe_table_button) has the steps:

```python
from pycmore.screens import PANEL_7IN, Panel, Screen, recipe_button, recipe_table_button, row, write_ea9
from pycmore.tags import Tag, TagDataType

tags = [
    Tag("Speed", TagDataType.SIGNED_INT_16),
    Tag("Heat", TagDataType.DISCRETE),
    Tag("Temp", TagDataType.FLOATING_PT_32),
]
DRINKS = {
    "Cola": {"Speed": 100, "Heat": True, "Temp": 82.5},
    "Water": {"Speed": 140, "Heat": False, "Temp": 4.0},
}

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Recipes"), row():
        recipe_button("Cola", values=DRINKS["Cola"])
        recipe_table_button("All drinks", sheet="Drinks", recipes=DRINKS)

write_ea9("drinks.eap9", hmi)
```

C-more calls the table a recipe sheet. `sheet=` is its name in your project. With `edit=True`, the operator can also change the values and save them on the panel. Anyone who can open the screen can do that. [A password for a screen](screens.md#a-password-for-a-screen) limits who that is. The next transfer of the project overwrites the values that the operator saved.

The table opens with up to 10 recipes and 5 tags in view. The operator drags the table to see the others, and pycmore warns that this is necessary. To show up to 20 of each, set `sheet_rows` and `sheet_columns`, as in `settings={"sheet_rows": 14}`. If you have more than 20 recipes, split them over several sheets, each with its own `recipe_table_button`. If a recipe has more than 20 tags, use a `recipe_button` for each recipe. It can write 99 tags.

**An import does not replace a recipe sheet.** If your project has a sheet with the same name, C-more 9.03 keeps that one and shows no message. The table on the panel then has the old values. `pycmore add-screens` compares the sheets and refuses if they differ. If you import by hand, compare them yourself in C-more, in the Recipe Database.

**A recipe sheet can write to a wrong tag.** The sheet names its tags by text. If your project has a tag `Speed` with another address or data type than the `Speed` in your code, an import by hand adds yours as `Speed(1)`. The sheet still says `Speed`, so it uses the tag of the project. C-more shows no message. To avoid this, run `pycmore add-screens` before each import. It refuses if one of the tags differs. Without it, compare each tag of your recipes with the Tag Name Database before you import: the exact name, the PLC, the address, the data type, the length of a text and the retentive setting.

**Test each recipe on the panel.** One recipe from a `recipe_table_button` was loaded on a CM5-T4W. In the simulators of C-more and of C-more Micro, a `recipe_button` wrote and copied numbers, bits and texts. Nobody has tested either with a PLC.

## Trends

A `trend` draws the last minutes of a number as a line:

```python
from pycmore.screens import PANEL_4IN, PANEL_7IN, Panel, Screen, row, trend, write_ea9
from pycmore.tags import Tag, TagDataType

names = {"Boiler_PV": "Boiler", "Supply_PV": "Supply", "Return_PV": "Return"}
tags = [Tag(name, TagDataType.SIGNED_INT_16) for name in ("Level", *names)]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "History"), row(grow=1):
        trend("Level", tag="Level", limits=(0, 100), grow=1)
        trend("Temperatures", tags=names, limits=(0, 120), minutes=60, grow=1)

hmi.save_preview("preview")
write_ea9("history.eap9", hmi)
```

![A graph with one line, and a graph with three lines and their names](images/trend.svg)

- `minutes=` is the time from the left edge to the right edge. It is 10 if you leave it out.
- `limits=` is the scale of all lines of the graph. A line leaves the graph while its number is outside.
- The panel also records while it shows another screen. C-more's simulator does this. Nobody has tried it on a panel. C-more's help says that the panel loses the numbers when its power goes off.
- An operator can drag the lines to look at the past. **The graph then stays in the past until the operator presses the button `>>|`.** So keep the scroll buttons. They are on unless you turn them off.
- `settings={"buttons.pause": True, "buttons.stop": True, "buttons.clear": True}` adds three more buttons. Stop and Clear lose numbers, so think about who can press them.
- `settings={"record_tag": "Record"}` lets the PLC decide when the panel records. **The panel records only while that bit is on.** This was seen in C-more's simulator.
- `settings={"times": False}` removes the times and leaves more room for the lines. It also removes the cursor, which shows the value at the finger.

A `trend` on a C-more Micro remembers nothing and has no buttons. [Other objects on a C-more Micro](screens-micro.md#other-objects-on-a-c-more-micro) lists the differences.

If a graph is too small, C-more leaves out the legend, the scale and the times, or some buttons, and shows no message. pycmore warns about it and says what helps, and the preview leaves out the same parts. A graph with several lines has no room for everything below the title bar of a 4 inch panel. The title bar can say what the graph shows. So leave out the label, and make the space above and below the graph 2 pixels smaller:

```python
with Panel(PANEL_4IN, tags=tags) as hmi:
    with Screen(1, "Temperatures", padding=(8, 6)):
        trend(tags=names, limits=(0, 120), minutes=60, grow=1)
```

## Valves

A `valve` shows the two limit switches of a valve:

```python
from pycmore.screens import PANEL_7IN, Panel, Screen, row, stack, valve

with Panel(PANEL_7IN) as hmi:
    with Screen(1, "Valves"):
        with row():
            for n in (1, 2, 3):
                valve(f"V{n}", opened=f"V{n}_Open", closed=f"V{n}_Closed")
        with row():
            v4 = {"opened": "V4_Open", "closed": "V4_Closed"}
            with stack():
                fault = {"texts": ("OPEN", "CLOSED", "FAULT"), "back_colors": (15, 8, 17)}
                valve("V4", **v4, visible="V4_Open", settings=fault)
                valve("V4", **v4)

hmi.save_preview("preview")
```

It says OPEN while only the first tag is on, and CLOSED while only the second one is on. Otherwise it says MOVING.

**MOVING can also mean a fault of the switches.** C-more has the same look for both tags off and for both tags on. If you want to see the fault, use two valves in a `stack`, as for V4. The upper one shows only while `V4_Open` is on, so its third text and its third color, red, show only while both tags are on. C-more's simulator showed MOVING for a single valve, and FAULT for the stack.

For a valve with one limit switch, use a `lamp`, such as `lamp("V5", tag="V5_Open", on="OPEN", off="NOT OPEN")`. pycmore refuses a `valve` with one tag, because C-more then shows a wrong state.

An open valve is white, a closed one is gray, and any other one is yellow. None of the colors says that a state is safe. `settings={"back_colors": (33, 18, 24)}` changes them, in the same order as the texts. `look="left"` puts the actuator at the left side.

## Several objects in one spot

`stack` places objects in one spot, one above the other. `visible=` says when each of them shows:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, button, lamp, row, stack, text, when

plc = Device("click")
tags = [
    plc.tag("Pump1_Run", "Y1"),
    plc.tag("Pump1_Manual", "C1"),
    plc.tag("Pump1_Fault", "C2"),
    plc.tag("Pump1_Start", "C3"),
    plc.tag("Pump1_Stop", "C4"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Pump 1"):
        with row():
            with stack():
                lamp("Pump 1", tag="Pump1_Fault", role="danger", on="FAULT", visible="Pump1_Fault")
                lamp("Pump 1", tag="Pump1_Manual", role="warning", on="MANUAL", visible="Pump1_Manual")
                lamp("Pump 1", tag="Pump1_Run", on="RUN", off="STOP")
            with stack():
                button("Stop", tag="Pump1_Stop", role="stop", visible="Pump1_Run")
                button("Start", tag="Pump1_Start", role="start", visible=when("Pump1_Run", "==", 0))
            text("Call service", visible="Pump1_Fault")

hmi.save_preview("preview", values={"Pump1_Fault": True, "Pump1_Manual": False, "Pump1_Run": True})
```

![A lamp that says FAULT, a Stop button and the text Call service](images/stacks.svg)

The picture shows a fault while the pump runs. `values=` leaves out each object whose `visible=` is false. A value is the number in the tag, so 725 shows as 72.5 on a number with `decimals=1`. `Decimal("72.5")` is the same.

The first object lies on top. So the lamps read like `if`, `elif` and `else`: FAULT if there is a fault, else MANUAL in manual, else RUN or STOP. Write the most important object first, and the one without a `visible=` last. Outside a stack it is the other way round: with `at=` and `on_top=True`, a later object lies above an earlier one.

Stop shows while the pump runs, and Start shows while it stands still. The text shows that `visible=` also works without a stack.

All objects of a stack get the size of the largest one. In C-more, they lie in one place. The list at the top of the Property List selects one by its [name](screens-import.md#names-in-c-more), such as `IL_Pump1_Fault`. Without `values=`, the preview draws only the last object of a stack, with a blue dotted outline. Point at the object in a browser to read how many objects the stack has. The editor of C-more shows the first one, because it draws them all.

Two stacks were tried on a CM5-T4W. In the first one, a button was hidden by its own bit during the press, and the bit went off at the release. In the second one, a Start and a Stop button took turns, as here. When the pump's bit changed during a press, the press did not go on to the button that appeared there. No PLC was connected. So try yours before you use it, and let your PLC act on the rising edge of a button's bit. Then a bit that stays on does not start the pump again.

Here the operator has no Stop while `Pump1_Run` is off. If you need one that always shows, place it beside the stack, without `visible=`.

If another object can lie above a button with `role="stop"`, pycmore gives a warning with the names of both. That is so in a stack, and also outside one. There is no warning if the two never show at the same time, if the upper one does the same as the Stop, or if the upper one is a button with `role="start"` and a `visible=` of its own. The Stop shows only while that Start is hidden, so hide the Start while the pump runs. There is also no warning if the screen has the same Stop a second time, always visible and with nothing above it. A fault lamp above a Stop gets the warning, also if your PLC never has a fault while the pump runs. pycmore does not know that.

The help of C-more warns that `visible=` slows down the update of a screen. So use it where the operator needs it, and not for every object.

## A window over a screen

`Popup` makes a window that opens over a screen while a bit is on:

```python
from pycmore import Device, Tag, TagDataType
from pycmore.screens import PANEL_7IN, Panel, Popup, Screen, button, lamp, numeric_display
from pycmore.screens import numeric_entry, row, screen_button

plc = Device("click")
tags = [
    Tag("Show_Pump1", TagDataType.DISCRETE),  # an internal tag of the panel
    plc.tag("Pump1_Run", "Y1"),
    plc.tag("Pump1_Start", "C1"),
    plc.tag("Pump1_Stop", "C2"),
    plc.tag("Pump1_Speed", "DS1"),
    plc.tag("Pump1_Hours", "DS2"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Pumps"):
        with row():
            lamp("Pump 1", tag="Pump1_Run", on="RUN", off="STOP")
            button("Stop", tag="Pump1_Stop", role="stop")
            screen_button("Details", to="Pump 1")
    with Popup(101, "Pump 1", tag="Show_Pump1"):
        with row():
            numeric_entry("Speed, rpm", tag="Pump1_Speed", limits=(0, 1800))
            numeric_display("Hours", tag="Pump1_Hours")
        with row():
            button("Start", tag="Pump1_Start", role="start")
            button("Stop", tag="Pump1_Stop", role="stop")

hmi.save_preview("preview")
```

![A window with the title Pump 1, a Close button, two numbers, Start and Stop, over a paler screen](images/popup.svg)

**While the window is open, no button of the screen below works, not even Stop.** So this window has a Stop of its own. Without it, pycmore gives a warning. pycmore knows a Stop only by `role="stop"`, so pass that to each Stop. `button`, `picture_button`, `recipe_button` and `switch` accept it. A Stop in the window does not count if another object can cover it. [Several objects in one spot](#several-objects-in-one-spot) says when an object counts. If the operator needs the screen beside the window, pass `modal=False`. Then place the window with `at=` where it covers no Stop.

- A `screen_button` to the title of the popup turns the bit on. So does a `button` with `action="set_on"`, and so can your PLC.
- The Close button in the title bar turns the bit off. `close="No"` gives it another text, for example in a window that asks "Start pump 1?". Never put a question before a Stop. The operator must be able to stop the pump with one press.
- The window opens over each screen that has a button for its bit. If only the PLC turns the bit on, name the screens, as in `over=["Pumps", "Tanks"]`.
- The window is as large as its objects need. `width=`, `height=` or `at=` changes that.
- The window opens without a password. To protect it, pass [`password=`](screens.md#a-password-for-a-screen) to each `Screen` that opens it. The start screen opens without a password too, so open the window from another screen.

In C-more, the contents of the window are a screen of your project, here with the number 101. The screen below has an object `PW_101`, which C-more calls a Popup Window Frame. That object is hidden in the editor, because it would cover the screen. The Object Layer List shows it.

These windows were tried only in C-more's simulator, and not on a panel.

## Other settings

`settings=` sets what no other argument decides. Three settings are arguments too, on the objects that have them: `look=`, `press_delay=` and `label=`. `font=` sets the font of an object that shows text. On a `row` or another block, it is the font for each object inside. A separate label, such as the one above a number, keeps its own font. With `font="grow"`, the text is [as large as it fits](screens-look.md#as-large-as-it-fits).

`press_delay=2` is the same as `settings={"press_delay": 2}`. If you pass both, the error names both. `None` in `settings=` is C-more's own default, which can differ from what you get without the setting.

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Font, Panel, Screen, button, row, switch, text

plc = Device("click")
tags = [plc.tag("Light", "C1"), plc.tag("Reset", "C2")]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Settings"):
        text("Hall 3", height=40, font=Font("Verdana", 24))
        with row():
            switch("Light", tag="Light", look="lever_up", settings={"sound": "beep"})
            button("Reset", tag="Reset", press_delay=2)
```

`look=` changes how C-more draws an object, and never what a press does. The operator must press Reset for 2 seconds before the button reacts. C-more has the times 0.5 to 10 seconds, in steps of 0.5.

With `look="round"`, a button or a lamp is a circle as large as the shorter side of the object. A C-more Micro draws an ellipse instead. The text has less room than in a rectangle.

Without `width=` and `height=`, pycmore chooses the smallest circle that shows the whole text. C-more breaks the text at its spaces, so "Valve open" has two lines. The object is at least as high as a rectangle, and it is wide enough for its label. The buttons of a round `selector` all have the same circle. If you pass only `width=` or only `height=`, the other side has the size that this circle needs. If your size is too small for the text, a warning names one that is enough. In a title bar, the warning asks for a shorter text or a rectangle, because the bar has a fixed height.

On a C-more Micro, a round object starts with the size of a rectangle. It becomes larger only if the text has too little room in the ellipse.

[Screen settings API](../reference/api/screen-settings.md) lists the settings of each object, their values and what C-more calls them. A value from a list is a word in small letters, such as `"lever_up"`. C-more's number for it is an error. If you mistype a setting or a word, the error suggests the right one. An editor that uses Pyright also suggests the settings and the words while you type, if you write the dict in the call. It does not mark a wrong one.

## Objects without a function

pycmore has no function for these objects of the EA9 editor. Another function does the job, or you add the object in C-more after the import:

| Object in the EA9 editor | What you can do |
|---|---|
| Step Switch | A `button` and a `text_display`, as below. |
| Triggered Text | `text_display` with `on=` and `off=`. |
| Bitmap Text | A `picture` from a PNG file. |
| Triangle | `box(look="triangle")`. It can point up, down, left or right. On a C-more Micro, it can only point up. |
| Frame | A `box`, or a `group` with a label. |
| Key Button | `numeric_entry` and `text_entry` open a keypad of C-more. |
| Volume Control or Increment/Decrement Hour in another style | `volume` always shows the bars, and `system_button` always one button for the hour. Add another style in C-more. |
| PID Faceplate Bar Meter, PID Faceplate Trend Graph | C-more 9.03 removes them when it converts the file. Use a `bar` for each number, and a `trend` for the graph. |

A Step Switch goes one step on at every press, whichever step the operator presses. It remembers its own position and does not read the tags. Use a button instead, and let the PLC do the steps:

```python
from pycmore.screens import PANEL_7IN, Panel, Screen, button, row, text_display

with Panel(PANEL_7IN) as hmi:
    with Screen(1, "Fan"), row():
        button("Next speed", tag="Fan_Next")
        text_display("Fan", tag="Fan_Speed", states={1: "Low", 2: "Medium", 3: "High"})
```

C-more 9.03 also has objects and settings that the EA9 editor does not have, such as the Pipe and the Polyline. No `.eap9` file can have them, so pycmore cannot write them.

**Put what you add by hand on a screen of its own, if you can.** If you change your code later, you delete the old screens in C-more and import the new ones. Everything that you added to an old screen is then gone.
