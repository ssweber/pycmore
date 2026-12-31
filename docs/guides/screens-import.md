# Into your project

These steps bring the screens of your script into a project that you have, in C-more 9.03, the EA9 editor or C-more Micro. If you have no project yet, start with [a new panel](#a-new-panel-without-an-old-project).

On this page, your script writes `conveyor.eap9`. For a C-more Micro, it is `conveyor.mgp`. If you installed pycmore with `uv add`, write `uv run pycmore` for `pycmore`.

## Write the file

**Make a copy of the project file and open the copy in C-more.** Keep the original until the new screens work on the panel. C-more [can save by itself](recovery.md#c-more-can-save-by-itself), so closing without saving is not a safe way back.

```bash
# Copy the PLCs and the tags of the open project into the folder plant.
pycmore pull plant
```

Give your screens numbers that the project does not have, such as 101. [Screen numbers](#screen-numbers) says why. Then pass the folder in the last line of your script, and run the script:

```python
from pycmore.screens import write_ea9

write_ea9("conveyor.eap9", hmi, workspace="plant")
```

For a C-more Micro, it is `write_micro("conveyor.mgp", hmi, workspace="plant")`. **Do not leave out `workspace=`.** Without it, a button can run [the wrong machine](#the-right-plc).

## Add the tags

```bash
# Check the tags against the project, and write the missing ones into plant/tags.csv.
pycmore add-screens conveyor.eap9 plant

# See what the push will change.
pycmore diff plant

# Add the tags to the open project. Then save it in C-more.
pycmore push plant
```

If the import would use a wrong tag, `add-screens` refuses and says what you can do. For a C-more Micro, it also brings missing messages.

## Convert the file for a CM5 panel

The EA9 editor and C-more Micro import the file of your script as it is. For C-more 9.03, convert it first. This starts a C-more that you cannot see. Like each start of C-more 9.03, it [can connect to the panel](command.md#convert-screens) whose address C-more saved last.

```bash
# Make conveyor.cmpv, which C-more 9.03 can import.
pycmore convert-screens conveyor.eap9
```

## Import the screens

1. In C-more, choose File > Import > Project Data and open the file.
2. Tick Screen Data and Tag Name Database, and nothing else. Without the second tick, new tags get no address in the PLC. Select all screens and press OK.

    In C-more Micro, a tick at Message Database can give your messages other numbers. The panel then shows wrong texts.

3. Open each new screen and compare it with the preview. Then save the project.

## Before you transfer

File > Project Transfer replaces the project on the panel. Nobody has tested these steps on a panel, so check first:

- **The start screen opens without a password**, also if it has `password=`. Choose one that anyone may open.
- **The Start Screen Number** is in the Panel Manager. It is under Home in C-more 9.03 and under Setup in the other two programs. Keep the old number while the operators need the old screens.
- **Passwords and interlocks.** If the new screens replace old ones, check that they have each password, interlock, press delay and function key of the old ones. [This table](screens-old-project.md#before-you-import) says how to replace a lost one.
- **Tags.** If the Tag Name Database has a new tag such as `Jog(1)`, your screens use that one and not your `Jog`. Start again with a new copy, and run `add-screens` before the import.
- **Recipe tables.** C-more 9.03 keeps an old sheet with the same name, without a message. Compare each sheet in the Recipe Database with your code.
- **The panel size.** C-more imports screens for another panel without a message. If `add-screens` could not compare the sizes, it prints the size that your screens need. Compare it with your panel.

## Try the new screens first

With numbers from 101, the old and the new screens can be in one project. **A press on a new screen runs the machine**, because its buttons write to the same addresses as the old ones. File > Simulation shows the screens on your computer first.

- **The operators go on with the old screens:** in C-more, add a button to screen 1 that opens screen 101, and one to screen 101 that goes back. The object is Screen Change in C-more 9.03, and Screen Change Pushbutton in the other two programs.
- **Nobody needs the panel during the test:** set the Start Screen Number to 101 and transfer the project. Afterwards, set it back to the old number and transfer again.

When nobody needs the old screens any more:

1. Check that no button, event or PLC program opens one of them.
2. Delete them with Screen > Delete Screen.
3. Change the Start Screen Number if that screen is gone.
4. Transfer the project again.

## Screen numbers

An import never replaces a screen. If your project has the number of a new screen already, this happens:

| Program | The new screen | The imported buttons to it |
|---|---|---|
| C-more 9.03 | It gets another number. | They open the new screen. |
| EA9 editor, C-more Micro | It gets the lowest free number, without a message. | They open the old screen that has the number. |

**Does your PLC use the screen numbers?** Look in two places:

- Setup > PLC <-> Panel. With "Current Screen", the panel writes its screen number to the PLC. With "Switch to Screen Number", the PLC changes the screen.
- The Event Manager of a CM5 or an EA9 panel, for events with the action Screen Change.

If so, change the numbers in the PLC program and in the events, or give the new screens the old numbers:

1. Import the new screens with the numbers from 101, and try them.
2. Delete the old screens. Keep the new ones.
3. Open screen 101 and choose Screen > Rename Screen. Under To, write 1 as the Screen Number, and press Rename. Do the same with each new screen. C-more changes the buttons to it too.
4. Check the Start Screen Number and the events with the action Screen Change.

Leave the numbers from 101 in your script. The next import then finds them free. We tried these steps in the EA9 editor and in C-more Micro. In C-more 9.03, we tried only Rename Screen.

**Do not delete the last screen of a project.** C-more Micro then makes an empty screen 1. If you import a screen 1 after that, it gets the number 2, and buttons open the wrong screens.

## Import the screens again

An import only adds screens. If you change your script later, the screens of the last import must give up their numbers first:

1. Open a new copy of the project. If the copy has another file name than the last one, run `pycmore pull plant --force` once.
2. Delete the screens of the last import that still have the numbers of your script, such as 101. If the project has no other screen, give them other numbers with Screen > Rename Screen instead, such as 1.
3. If you changed the recipes of a `recipe_table_button`, delete its sheet in the Recipe Database.
4. Follow this page again from `pycmore pull`. Add `--force` to `convert-screens`, which replaces the old `.cmpv` file.
5. Delete the screens of the last import that are left. If the new ones need the old numbers, [rename them](#screen-numbers).

What you added by hand to a deleted screen is gone. Also check each button on your other screens that opened one.

## The right PLC

C-more gives each PLC of a project a number, and an import finds your tags by this number and not by the name of the PLC. `workspace=` puts the numbers of your project into the file. Without it, two things can go wrong, and C-more shows no message:

- **A button runs the wrong machine.** This happens if another PLC of the project has the number, and a tag with the same name and address.
- **The import adds second tags**, such as `Jog(1)`. This happens if your PLC has another number.

`workspace` is the folder of `pycmore pull`. It can also be the project file itself: an `.eap9` file for the EA9 editor, or an `.mgp` file for C-more Micro. pycmore then also warns you if a new screen lacks a password, an interlock or a press delay of the old one.

**Tags from another project** go to the PLC with the same name in yours. If that is another machine, give each tag its own PLC: `dataclasses.replace(tag, device=Device("click", "LINE2"))`.

## Import into an EA9 project

Follow the steps above in the EA9 editor 6.80, without `convert-screens`. These things differ:

- Pass the constant of your panel to `Panel`, such as `PANEL_EA9_7IN`.
- If the project has a recipe sheet with the same name and other recipes, the editor adds yours as `Recipes(1)`. The new button opens that one.
- The editor draws many texts wider than the preview, up to 13% at 9 points. A text that only just fits can break into two lines, so look at each screen.

Our test screens ran in the simulator of the EA9 editor 6.80, but nobody has run them on an EA9 panel.

## A new panel without an old project

**For a C-more Micro**, `write_micro` writes a whole project. Open the `.mgp` file with File > Open Project, and save it under another name, because your script replaces its file at the next run. Before the transfer, check these:

- **The first screen.** The Start Screen Number is 1, also if your file has no screen 1. Give your first screen the number 1, or change it in Setup > Panel Manager.
- **The PLC.** Without `ip=` in `Device`, it has no IP address. For a PLC on the serial port, compare the port, the baud rate and the parity in the Panel Manager with the PLC.
- **The passwords.** If a screen has `password=`, set the password of each of its groups under Setup > Configure Password.
- **By hand:** function keys, and the settings in Setup > PLC <-> Panel.

For a second panel on the same machine, pass the project of the first one: `write_micro("small.mgp", hmi, workspace="large.mgp")`. The new project then has its PLC settings. Nobody has transferred such a project to a panel.

**For a CM5 or an EA9 panel**, the file of `write_ea9` is only for an import, because it is always a project for a 7 inch panel. So make a project in C-more first:

1. Choose File > Start Project and Make a New Project.
2. Select your Panel Type, the Orientation and the PLC Protocol. Set the address of the PLC with Protocol Setup.
3. Save the project, and follow [the steps above](#write-the-file). A new project has an empty screen 1 already.

## Next steps

- [Translations](translations.md){#translations}: show the texts in other languages
- [Names in C-more](translations.md#names-in-c-more){#names-in-c-more}: find an object in the Property List
- [Where C-more is installed](command-details.md#where-c-more-is-installed){#where-c-more-is-installed}: if pycmore does not find C-more
- [Undo and recovery](recovery.md): if something went wrong
