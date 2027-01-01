# Start from an old project

`pycmore write-script` turns an old EA9 project (`.eap9`) or C-more Micro project (`.mgp`) into a Python script that you can edit:

```bash
# Read the old project and write the script. The project stays as it is.
pycmore write-script line3.eap9 line3.py

# Save a picture of each screen in "preview tidy", and the new screens in "line3 tidy.eap9".
python line3.py
```

Change the script and run it again until you like the pictures.

pycmore cannot read a `.cmpv` file, because C-more encrypts its screens.

## What you get

```text
plc = Device("click", ip="192.0.2.10")
tags = [
    plc.tag("P1_START", "C1"),
    plc.tag("P1_STOP", "C2"),
    plc.tag("LEVEL", "DS1"),
]

with Screen(1, "Pumps", back="Main"):
    with row():
        button("Start", tag="P1_START", role="start", grow=1)
        button("Stop", tag="P1_STOP", role="stop", grow=1)
    with row():
        numeric_display("Level", tag="LEVEL", digits=3, suffix="%", grow=1)
        # Missing: pycmore has no call for KeyButton 'Enter', 90 x 60 at 380, 60.
        spacer()
```

pycmore puts the objects into rows and gives them its own colors and fonts. It guesses, so compare the pictures with the old screens. **To keep the old look instead**, add `--exact`. The new screens are then in `line3 new.eap9`. To keep only some screens as they were, name them: `--exact Main 5`.

The comments in the script tell you what is different:

- `Missing:` is an object that pycmore cannot make. Add it by hand after the import.
- `Different in the old project:` is a setting that pycmore cannot write.
- The list at the top has what concerns the whole project, such as lost colors and passwords. It also names settings of the Panel Manager that differ from those of a new project, such as a Start Screen Number that is not 1. Check them in the project that you import the screens into.

## Before you import

**Some locks are gone.** A button that was locked in the old project can work for anyone at the panel. The comments in the script name each one. Replace them before you transfer the project:

| Lost | What to do |
|---|---|
| The password of a button or an entry | Lock the whole [screen with `password=`](screens.md#a-password-for-a-screen), or set the password of the object again in the EA9 editor or in C-more 9.03. |
| An interlock | Check its condition in the PLC program. A password does not replace it. |
| Function keys (Micro only) | Add them to the new screens in C-more Micro. |

The script keeps the password of a whole screen, as in `password="Managers"`. Two cases need you:

- **A popup window** opens without a password, and so does the start screen. So open the window from another screen that has `password=`.
- **"Maybe a password of the screen"** in the list means that pycmore could not tell. Look at the old screen, and pass `password=` if it had one.

## Import into the old project

Always work on a copy. [Into your project](screens-import.md) shows the import itself. The new screens use the tags that the project already has.

**In C-more Micro**, the new screens get the old number plus 100, so both sets fit into the project.

1. Import the new screens, and add the function keys.
2. [Try the new screens](screens-import.md#try-the-new-screens-first) on the panel.
3. Set the Start Screen Number to the new first screen, such as 101.
4. Delete the old screens.

**In the EA9 editor**, the new screens have the same numbers as the old ones. So the old ones must go first.

1. Give one old screen a number that no new screen has, with Screen > Rename Screen. Take one that no event opens.
2. Delete the other old screens.
3. Import the new screens.
4. Delete the last old screen, and check the Start Screen Number.

**Into another project**, such as one for a CM5 panel:

```bash
# Get the PLCs and the tags of the project that is open in C-more.
pycmore pull plant
```

Then write `workspace="plant"` in the last line of the script. Otherwise a button can end up on the wrong PLC. [Into your project](screens-import.md) has the next steps.

## Good to know

- **Keep the old project file and the saved pictures.** The script reads them at each run.
- **Keep `workspace=`** in the last line of the script. Without it, the import can add every tag a second time.
- **Events of an EA9 project** are not in the script. They stay in the project.
- **From EA9 to a CM5**, C-more itself changes two things at the import. The number of a gauge or a bar with a `Floating_PT_32` tag gets the decimals of its scale, and a whole number with too many digits shows as `#####` instead of its last digits.

## Messages of an old Micro project

**Never tick Message Database when you import.** C-more Micro would add each message again under another number, and the panel would show the old text.

If you changed a message in the script, bring it into the project first. Open the copy in C-more Micro, and then:

```bash
# Get the messages of the project. Then write each changed text into plant/messages.json.
pycmore pull plant

# Add the messages that are new.
pycmore add-screens "line3 tidy.mgp" plant

# Put them into the open project. Then save it in C-more Micro.
pycmore push plant
```

## Alarms of an old Micro project

An import does not bring alarms along. The project keeps the ones that it has. [Change the alarms of a project](screens-micro.md#change-the-alarms-of-a-project) shows how to change them.

## The same in Python

```python
from pycmore.screens import read_ea9, write_script

write_script("drinks old.py", read_ea9("drinks.eap9"), exact=True)
```

For an `.mgp` file, use `read_micro`.

## If pycmore refuses the project

You still get the script and its pictures. But the last line of the script, which writes the new project, can end with an error. The top of the script then says why. The usual reason is an object with a system tag of C-more, such as `SYS SECOND`. Give the object another tag, or leave it out and add it in C-more.
