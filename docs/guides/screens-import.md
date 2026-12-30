# Into your project

This page brings your screens from Python to the running panel, with C-more 9.03, the EA9 editor or C-more Micro. It also has the translations, the names of the objects, and how pycmore finds C-more.

On this page, `conveyor.eap9` is the file that your script wrote, and `plant` is the folder of `pycmore pull`. If you installed pycmore with `uv add`, write `uv run pycmore` for `pycmore`.

Nobody has tested these steps on a panel. If you have no project yet, read [A new panel without an old project](#a-new-panel-without-an-old-project) first.

1. **Make a copy of the project file and open the copy.** Keep the old file until the new screens work on the panel. C-more can save by itself, so closing without saving is not a safe way back.
2. **Choose free screen numbers.** Give each new screen a number that your project does not have, such as 101. [Screen numbers](#screen-numbers) says why.
3. **Write the file with the PLCs of your project.** Run `pycmore pull plant`, and pass `workspace="plant"` to `write_ea9` or `write_micro`.
4. **Add the tags.** Run `pycmore add-screens conveyor.eap9 plant`, or the same with your `.mgp` file. It adds the missing tags to `plant/tags.csv`. For a C-more Micro, it also adds missing messages to `plant/messages.json`. If the import would use a wrong tag or an old recipe sheet, it refuses and says why. Then run `pycmore push plant`, which writes them into the open project, and save the project.
5. **For a CM5 panel, convert the file.** `pycmore convert-screens conveyor.eap9` makes `conveyor.cmpv`. The other two programs import the file as it is.
6. **Import the screens.** Choose File > Import > Project Data and open the file. Tick Screen Data and Tag Name Database, and nothing else. Without the second tick, new tags get no address in the PLC. Select all screens and press OK.
7. **Check the project and save it.** [After the import](#after-the-import) says what to check.
8. **Choose the first screen.** When the panel starts, it shows the screen with the Start Screen Number. You set that number in the Panel Manager. It is under Home in C-more 9.03 and under Setup in the other two programs. Leave the old number there if the operators still need the old screens, and [try the new ones first](#try-the-new-screens-first). Otherwise write the number of your first screen, such as 101.
9. **Transfer the project** with File > Project Transfer. This replaces the project on the panel.
10. **Delete the old screens** when nobody needs them any more. First check whether the PLC, an event or a button on another screen opens one of them ([Screen numbers](#screen-numbers)), and whether they have function keys or passwords that you need. Then use Screen > Delete Screen, change the Start Screen Number if that screen is gone, and transfer the project again.

`add-screens` also compares the size of the screens with the panel, if C-more 9.03 or the EA9 editor shows the whole screen at a zoom of 100%. Otherwise it prints the size that the screens need, and you must check the panel yourself. [The pycmore command](command.md#check-screens-before-an-import) describes `add-screens`, `push` and `convert-screens`.

For a CM5 panel, you can also convert the file by hand. C-more 9.03 opens an `.eap9` file, and you do not need the EA9 software. Open `conveyor.eap9`, confirm the conversion, and use Save Project As to save it as a `.cmpv` file. Then open your own project and import that file.

## The numbers of the PLCs

C-more gives each PLC of a project a number. An import finds the tags of your project by this number, not by the name of the PLC. So pass your project when you write the file: `write_ea9("conveyor.eap9", hmi, workspace="plant")`. `workspace` is the folder of `pycmore pull`. It can also be the `.eap9` file of a project for the EA9 editor, or for `write_micro` the `.mgp` file. The file then has the numbers of your project. Tags from an old project go to the PLC with the same name in your project. If that is another machine, give each of these tags a `Device` with another name: `dataclasses.replace(tag, device=Device("click", "LINE2"))`. If you also use the old screens, give the old project the changed tags first: `old = dataclasses.replace(old, tags=tags)`. Then pass `old.screens`. A PLC that your project does not have gets a number that follows from its name.

If `workspace` is a project file, pycmore compares its screens with yours. You get a warning if a new screen without a password takes the place of one that has, or may have, a password. To protect the new screen, pass [`password=`](screens.md#a-password-for-a-screen) to `Screen`. You also get one if an object on the old screen has a password, an interlock or a press delay, and yours does not. A new screen takes the place of the old one with the same title. If no new screen has that title, the one with the same number counts. In an `.mgp` file, a screen with another title and a number that is 100 higher counts too, because `write-script` adds 100. It does not count if another old screen has its title or its number. A folder of `pycmore pull` has no screens, so you get no such warning.

A file can have the parts of only one old project. [`write_ea9`](../reference/api/screens.md#pycmore.screens.write_ea9) says why, and what to do if you have two.

You can also pass the screens of several `Panel` blocks as a list. pycmore refuses an object that would then use a tag with the same name on another PLC. This also protects the screens and the alarms of an old project. To write the same screens for a second machine, pass the `hmi` of the block and the other tags: `write_ea9("line2.eap9", hmi, tags=line2_tags)`.

Without `workspace`, `DEV001` has the number 2, as in a new project. Each other PLC has the number that follows from its name. If the screens or the tags are from an old EA9 project, the PLCs have the numbers of that project instead. Two things can then go wrong, and C-more shows no message:

- **A button runs the wrong machine.** This happens if the number 2 is another PLC than `DEV001` in your project. It also happens if two names give the same number. That is so for about 1 in 190 pairs of names. If both are in one file, pycmore gives one of them the next number, which can be that of a third name. If the other PLC has a tag with the same name and address, the imported screens use it.
- **The import adds second tags.** This happens if your project has the PLC with another number. For a tag `Jog` that the project has, the import adds `Jog(1)`. It is on the right PLC, but a recipe sheet uses `Jog`.

## After the import

Check these before you save:

- **Tags.** Look in the Tag Name Database for a name such as `Jog(1)`. C-more adds such a tag without a message if your project has a tag `Jog` with another address or data type. The imported screens then use `Jog(1)`, but a recipe sheet uses the `Jog` that your project had before. If a recipe has such a tag, start again with a new copy of the old project file, with the same file name. Give the tag in your code the same PLC, address, data type, text length and retentive setting as the project's tag, or another name. Then convert and import again.
- **Recipe sheets.** Compare each sheet in the Recipe Database with your code. If your project had a sheet with the same name, C-more 9.03 kept the old one without a message.
- **Every screen.** Open each one and compare it with the preview.

## Screen numbers

An import never replaces a screen. If your project has the number of a new screen already, this happens:

| Program | The new screen | The imported buttons to it |
|---|---|---|
| C-more 9.03 | It gets another number. | They open the new screen. |
| EA9 editor, C-more Micro | It gets the lowest free number, without a message. | They open the old screen that has the number. |

In C-more 9.03 and the EA9 editor, the same holds for the imported windows and screen lists.

**Does your PLC use the screen numbers?** Look in Setup > PLC <-> Panel. If "Current Screen" is set, the panel writes the number of its screen to the PLC. If "Switch to Screen Number" is set, the PLC changes the screen. For a CM5 or an EA9 panel, also look for events with the action Screen Change in the Event Manager. If the PLC uses the numbers, change them in the PLC program and in the events, or give the new screens the old numbers.

To give the new screens the old numbers, rename them in C-more:

1. Import the new screens with the numbers from 101, and try them.
2. Delete the old screens with Screen > Delete Screen. Keep the new ones.
3. Open screen 101 and choose Screen > Rename Screen. Under To, write 1 as the Screen Number, and press Rename. Do the same with each new screen.
4. Look at the Start Screen Number in the Panel Manager, and at the events with the action Screen Change. Then transfer the project again.

C-more then changes the number in each button to that screen too, also in Back and Next. C-more 9.03 and the EA9 editor do the same in the screen lists, the windows of `Popup` and the events. If another screen has the number, C-more shows an error. We ran these steps in C-more Micro and in the EA9 editor. In C-more 9.03, we tested only Rename Screen.

Leave the numbers from 101 in your script. The next import then finds them free.

**Do not delete the last screen of a project.** C-more Micro then makes an empty screen 1. The import after it gave our screen 1 the number 2, and its buttons opened wrong screens.

## Try the new screens first

With numbers from 101, the old and the new screens can be in one project. While the panel still starts with screen 1, choose a way to the new ones:

- **A button on the old first screen.** Use it if the operators go on with the old screens. In C-more, add a button to screen 1 that opens screen 101, and one to screen 101 that goes back. C-more 9.03 calls the object Screen Change, and the other two programs call it Screen Change Pushbutton. You must add both by hand, because pycmore refuses a button to a screen that is not in its file.
- **The Start Screen Number.** Use it if nobody needs the panel during the test. Set it to 101 and transfer the project, and later back to 1. If your PLC changes the screens already, it can write 101 instead.

The new buttons write to the same addresses as the old ones. So a press on a new screen runs the machine. File > Simulation shows the screens on your computer first.

## Import the screens again

An import only adds screens. So if you change your script later, the screens of the last import must give up their numbers first:

1. Open a new copy of the project. If the copy has another file name than the last one, run `pycmore pull plant --force` once, because a workspace belongs to one file name. If the screens of the last import still have the numbers of your script, such as 101, delete them. If the project has no other screen, give them other numbers with Screen > Rename Screen instead, such as 1.
2. If you changed the recipes of a `recipe_table_button`, delete its sheet in the Recipe Database.
3. Do steps 3 to 7 of [Into your project](#into-your-project) with the new file.
4. Delete the screens of the last import that are left. Then give the new ones their numbers, as in [Screen numbers](#screen-numbers).

What you added by hand to a deleted screen is gone. Check each button on your other screens that opened one. We ran this order in C-more Micro, for a project with no other screen.

## A new panel without an old project

**For a C-more Micro**, `write_micro` writes a whole project. Open the `.mgp` file in C-more Micro with File > Open Project. It has the panel type, the orientation, the screens, the tags, the PLCs, and the messages and the alarms that you passed. Save it under another name, because your script replaces its file at the next run. Then check these before the transfer:

- **The first screen.** The Start Screen Number is 1, also if your file has no screen 1. Give your first screen the number 1, or change it in Setup > Panel Manager.
- **The PLC.** Select it in the Panel Manager. Without `ip=` in `Device`, it has no IP address. For a PLC on the serial port, compare the port, the baud rate and the parity with the PLC. pycmore writes those of a new project.
- **The passwords.** If a screen has `password=`, set the password of each of its groups under Setup > Configure Password. Until then, the groups probably have the passwords of a new project.
- **What pycmore does not write:** function keys, and the settings in Setup > PLC <-> Panel.

Do you add an EA3-T6CL beside an EA3-T4CL that works? Pass the project of the first panel, as in `write_micro("small.mgp", hmi, workspace="large.mgp")`. The new project then has the PLC settings of the first one. C-more Micro opened such files on our computers. We have not transferred one to a panel.

**For a CM5 or an EA9 panel**, the file of `write_ea9` is only for an import, because it is always a project for a 7 inch panel. So choose File > Start Project and Make a New Project. Select your Panel Type, the Orientation and the PLC Protocol, and set the address of the PLC with Protocol Setup. Save the project and follow [the steps for a project](#into-your-project). A new project has an empty screen 1 already.

## Import into an EA9 project

Use the EA9 editor 6.80. Follow [the steps for a project](#into-your-project), with these differences:

- Pass the constant of your panel to `Panel`, such as `PANEL_EA9_7IN`.
- If your project has a recipe sheet with the same name and other recipes, the editor adds yours as a second sheet, such as `Recipes(1)`. The new button opens that one.

The editor shows no warning if something does not match. If you forget the tick at Tag Name Database, it makes each missing tag as an internal tag. The screens then look right, but they show no values from the PLC.

The preview and the warnings show how C-more 9.03 draws the objects. The EA9 editor draws many texts wider, so a text that only just fits can break into two lines. In our test, Arial and Verdana were up to 13% wider at 9 points and up to 7% at 16 points. A `trend`, a `gauge` and an `up_down` look a little different. Open each screen in the editor and look at it.

**This was tested only in the EA9 editor.** An object of each type arrived there with all its settings. Nobody has run the screens on an EA9 panel.

## Names in C-more

Each object has a name in C-more. The Property List shows it, and C-more's Language Edit finds a text by the title of the screen and the name of the object. These rules make the name:

1. `name=` is the name.
2. Without it, a call with `tag=`, `tags=` or `opened=` gets the kind and the first tag there: `button("Start", tag="P1_Start")` is `PB_P1_Start`.
3. Any other call gets the kind and the text: `text("Hello")` is `ST_Hello`, and `recipe_button("Cola", values=cola)` is `RC_Cola`.
4. If a name is taken on the screen, the next object gets `_2`, or the next free number.

The kind is two letters, such as `PB` for `button`. An object without a text gets only the kind, and a picture gets the kind and the name of its file. In rules 2 and 3, `_` replaces everything that is not a letter from A to Z or a digit, and a name has at most 40 characters. If you change the text of an object with a tag, its name stays the same. The name of an object without a tag, such as a `text` or a `screen_button`, changes, and Language Edit no longer finds its translations. If you change the title of a screen, Language Edit no longer finds the translations of any text on it. If two objects of the same kind have the same tag, their order in your code decides which one gets `_2`. Pass `name=` to both to avoid that.

## Translations

A CM5 panel can show each text in nine languages. pycmore writes your text in all nine. To translate the texts, you edit a file of C-more in Excel:

1. Import the screens into your project, as [above](#into-your-project).
2. In C-more, choose File > Export > Language Edit and save the file as `texts.xls`.
3. Open it in Excel. `Language1` has the texts of your code. Write the translations into `Language2` to `Language9`, and leave the other columns as they are. Save the file with the type Excel 97-2003 Workbook (*.xls).
4. Run `pycmore check-languages conveyor.eap9 texts.xls`. It finds a translation that is too long for its button, for example. Correct the file and run the command again.
5. In C-more, export Language Edit again, to another file. Then choose File > Import > Language Edit and open `texts.xls`. Without an export since you opened the project, C-more can [stop the import](../limits.md#export-language-edit-just-before-an-import).

You can also check the file in Python, where `hmi` is your panel. Each problem has a `kind`, a `screen`, an `object` and a `language`:

```python
from pycmore.screens import check_languages

for problem in check_languages(hmi, "texts.xls"):
    if problem.language in (None, 2):
        print(problem)
```

[What `check-languages` checks](command-details.md#what-check-languages-checks) lists the problems.

**Keep `texts.xls`.** If you change your screens and import them again, their texts are not translated. Check the old file against the new `.eap9` file, and import the old file again. An object without a tag has a new name if you changed its text. The command then says which translation has no object. Pass the old name as `name=` in your code to keep it. If you changed the title of a screen, change it in the column Key1 of the file too.

If two screens have the same title, C-more finds their texts by the number of the screen too. The numbers in C-more must then be those in your code.

## Where C-more is installed

`pycmore convert-screens` needs the installed C-more 9.03, and a [drawing of a lamp](screens-micro.md#drawings-of-a-lamp) needs C-more Micro 4.51. pycmore looks for them in Windows' list of installed programs, and then in the usual folders. If it does not find yours, name the folder in `pycmore.toml`:

```toml
[programs]
cm5 = "D:/HMI/C-more HMI Ver9.03"
ea9 = "D:/HMI/C-more_EA9_V6"
micro = "D:/HMI/C-more micro"
```

`cm5` is C-more 9.03, `ea9` is the EA9 editor and `micro` is C-more Micro. Nothing uses `ea9`. Write only the lines that you need. A relative path counts from the folder of the file. A command looks for the file in the current folder, and `Panel` looks in the folder of your Python file. Inside a repository or your home folder, it also looks in the folders above, up to the repository or the home folder. It reads the nearest file that has `[programs]`. In `pyproject.toml`, the header is `[tool.pycmore.programs]`. If a folder that you set does not have the program, pycmore says so and does not look anywhere else.
