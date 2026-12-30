# Start from an old project

`pycmore write-script` writes a Python script that makes the screens of an `.eap9` file of the EA9 editor or an `.mgp` file of C-more Micro. pycmore guesses the rows, so the script is a start and not a finished one. If you installed pycmore with `uv add`, write `uv run` before each command on this page. pycmore cannot read a `.cmpv` file, because C-more encrypts its screens.

1. **Write the script.** The command only reads the project.

    ```bash
    pycmore write-script line3.eap9 line3.py
    ```

2. **Tidy it up.** Run `python line3.py`. It saves a picture of each screen in the folder `preview tidy`, and it writes `line3 tidy.eap9`, or `line3 tidy.mgp` for an `.mgp` file. Both are beside the script, from whichever folder you run it. Read the comments at the top of the script and at the objects. They name what differs from the old project. Change the script and run it again until you like the pictures.
3. **Import the new screens.** Follow [Into your project](screens-import.md) with `line3 tidy.eap9` or `line3 tidy.mgp`. Skip its step 2, because the script has set the screen numbers. For an EA9 project, read [Import into an EA9 project](screens-import.md#import-into-an-ea9-project) too. The new screens use the tags that the project has. If the script has `messages`, read [Messages](#messages-of-an-old-micro-project) first. If it has `alarms`, read [Alarms](#alarms-of-an-old-micro-project).
4. **Check the passwords.** If an old screen has a password, the script passes its groups to `Screen`, as in `password="Managers"`. The passwords of the groups are not in the script. The groups use those of the project that you import into. [A password for a screen](screens.md#a-password-for-a-screen) says how it works, and why the script lists the windows that had one.

    pycmore writes no password of a single object, and no interlock. In an `.mgp` file, it writes no press delay either. The top of the script lists each object that had one. It also lists each screen with a setting that pycmore cannot read, because that can be a password. The new ones have none of these, so anyone at the panel can use them. Keep that list until you have replaced them. If `workspace=` is still the old project file, each run names them again in an `access` line of its warnings. But a run can miss a screen that got another title and another number, and an object that you moved to another screen, gave another tag or made with another function. The list also has the objects that the script cannot make. A run names one of them only after you have added it to the script yourself. With another project or a folder of `pycmore pull`, a run does not name them. You can set the password of an object in C-more after the import, or pass `password=` to its `Screen`. A password for the screen does not replace an interlock or a press delay.
5. **Delete the old screens of an `.mgp` project.** Try the new screens on a panel first. In the Panel Manager, set Start Screen Number to the new first screen, such as 101. pycmore does not write function keys. If the old screens have some, comments in the script name them. Add those keys to the new screens before you delete the old ones. Then delete the old screens with Screen > Delete Screen. The new screens keep their tags. Before you delete tags that you no longer need, open the Tag Name Database and press OK. C-more Micro counts the uses of each tag again only then. [Try the new screens first](screens-import.md#try-the-new-screens-first) says how you reach them while the panel still starts with an old one, and [Screen numbers](screens-import.md#screen-numbers) how the new ones get the old numbers.

For an `.eap9` file, each screen keeps its number, so the old screens must give up theirs before the import. Give one old screen a number that the script does not use, with Screen > Rename Screen. Choose a screen that no event opens, because the events follow the new number. Delete the others, import the new screens, and then delete that one. Then look at the Start Screen Number in the Panel Manager. We ran this order in the EA9 editor. The script says how many events the project has, but it does not make them. To get the events and the messages, open the old project in the EA9 editor 6.80 or in C-more 9.03 and run [`pycmore pull`](command.md#ea9-and-c-more-micro). If you want to `push` them later, open it in the program in which you will push. A folder that you pulled from one program does not work with the other.

For an `.mgp` file, the script adds 100 to the number of each screen, so the old and the new screens can be in one project. If one of those numbers is taken or too high, the new screens get the first free numbers, and the top of the script lists them. A button that goes to another screen goes to the new one.

Parts of such a script look like this:

```text
HERE = Path(__file__).parent

plc = Device("click", ip="192.0.2.10")
tags = [
    plc.tag("P1_START", "C1"),
    plc.tag("P1_STOP", "C2"),
    plc.tag("LEVEL", "DS1"),
]

with Screen(1, "Pumps", back="Main"):
    # The title of the old screen was "SCR1".
    with row():
        button("Start", tag="P1_START", role="start", grow=1)
        button("Stop", tag="P1_STOP", role="stop", grow=1)
    with row():
        numeric_display("Level", tag="LEVEL", digits=3, suffix="%", grow=1)
        # Missing: pycmore has no call for KeyButton 'Enter', 90 x 60 at 380, 60.
        spacer()

hmi.save_preview(HERE / "preview tidy")
write_ea9(HERE / "line3 tidy.eap9", hmi, workspace=HERE / "line3.eap9")
```

`HERE` is the folder of the script. If the old project is in the same folder, you can move the folder, and the script still works. If the project is somewhere else, the script has its whole path.

**The tags and the PLCs:**

- The script has a line for each tag that its objects use. If a PLC has more than 12 of them, they share a table of names and addresses. The other tags stay in the old project, and an import does not change them. The top of the script says how many there are, and how to use one.
- A tag of a PLC that is no CLICK, Productivity or Do-more comes from the old file. A comment says so. Keep the old file in its place then.
- The last line passes the old project as `workspace`. So the PLCs keep their numbers and addresses, and the import adds no second PLC. An import also compares some settings of a tag that have no effect, such as Retentive. pycmore copies these from the old project, but a value that you type in the code stays. Without `workspace=`, the import can add every tag again, as `P1_START(1)`. If you import the screens into another project, pass that one: its file, or the folder of `pycmore pull`.

**What the script changes:**

- A text alone at the top of a screen, or with only screen buttons beside it, becomes the title of the screen. The title is then in a title bar, and a comment names the old one. The text must be larger than the other texts. If it could be the name of an object, such as the number below it, it stays a text and the screen gets no title bar. The same holds for a text with a page number or a date, for one that ends in ":", "!" or "?", and for one that two screens have. It also holds if another object overlaps the text or a button beside it. If the objects would then be outside the panel, need smaller fonts or cause more warnings, the screen gets no title bar either.
- On a screen with a title bar, a button "Back" or `<<` becomes `back=`, and "Next" or `>>` becomes `next=`. A button that says it in another way, such as "Return" or "Zurück", goes into a `title_bar` block and keeps its text. So does a Back that had more settings, such as a condition or a password. A button "Menu" or "Main" goes there too, if the only other buttons that open a screen are for back and next. A button that overlaps another object stays where it is, because that object can be a cover that locks it.
- If the widest object of a row is at most 1.5 times as wide as the narrowest one, all objects of the row get the same `grow=`, usually 1, and the same width. Otherwise each object keeps its width, such as a long text field beside a short number.
- Objects that were nearly in line become a row or a column, so their places and sizes change. A frame gets the size of the objects inside it. If the rows do not fit on a screen, if two objects overlap only in part, if a frame would have other objects inside it, or if a stack would hide a warning about a press, each object of that screen has its old place with `at=`. So does a screen that another one shows in a popup window, because the window shows only a part of it. A comment says so. The upper one of two objects stays on top. On a screen where the objects keep their old places, those that lie in one place are in a `stack(at=...)`, if each has a condition of its own and their places and sizes differ by at most 2 pixels. For a CM5 and an EA9 panel, the script makes no stack if two buttons can show at the same time and one press could work either of them. In a stack, you would get no warning that the press works only the upper one. The top of the script lists the screens on which other objects lie on each other.
- The screens get the standard theme of pycmore. It decides the colors, the fonts, the frames, the alignments and the places of the labels. A label that was below its button can be above it. A number or a text that was much larger than the others stays larger.
- A button gets `role="start"` or `role="stop"` if its whole text says so, such as Start, ON, Stop or HALT. A longer text such as "Fan ON" needs a tag that agrees, such as `FAN_START`. A button that turns its bit off is no start, and a toggle gets no role. Neither does a button with a lamp whose color changes, because the color of the role would hide the lamp. A red, yellow or green lamp or shape gets a role too. So does a `text` with exactly the colors of the role `"success"`, `"info"`, `"warning"` or `"danger"`. The top of the script lists these objects. It also lists each object with a strong color that the theme leaves out, such as a yellow button, a lamp that was red when off, or a red text. If a button no longer changes its color, the list says so too. Give them back what the operator needs.
- The script reads the pictures of the old project from PNG files. The command saves them beside the script, as `line3_picture_1.png` and so on. If a file of yours has that name, the picture gets the next number. Keep them beside the script, because it looks for them there. A picture that did not fill its object, or that had another shape, becomes a file in the size of the object. The rest of that file is clear.
- For an object that pycmore cannot make, the script has a comment that starts with `Missing:`. In a row, a `spacer()` keeps its place. The command prints how many there are. Keep the old screen, or add the object by hand after the import. Examples are a button that opens a popup window, a picture that a tag moves, and a recipe button that copies a number to a tag with fewer bits.
- A number or the text of a tag that does not fit gets a smaller font. If the tag holds more characters than fit, the call has `longest_text=`. If the old object had room for more, a comment says so.
- If a text display showed its text only while a trigger was true, it gets `visible=` with that condition. This hides the frame and the label too, and a comment says so.
- For a setting that pycmore cannot write, such as the text of a button in a second language or a picture that is turned by 90 degrees, the object has a comment that starts with `Different in the old project:`. If pycmore refuses the setting, the comment says why. If pycmore does not know a setting, a comment at the top of the screen names the objects that have it. Compare them with the old screen. For the title, Back and Next, the comment is at the top of the screen.

With `--exact`, the screens look as they were: each object keeps its old place, size, colors, font and frame, and each screen its page color. Such a script saves its pictures in `preview` and writes `line3 new.eap9` or `line3 new.mgp`, so you can compare the two. The comments name what still differs. To keep only some screens as they were and tidy the others, name them after the two files, by the title or by the number in the old project: `pycmore write-script line3.eap9 line3.py --exact Main 5`. If a title has only digits, a screen with that number comes first.

## Messages of an old Micro project

If the script has a `text_lookup`, it also has the messages of the old project, in the list `messages`. You can change them there. A message that `write_micro` refuses is only a comment, such as one with a number above 255.

The old project has these messages already. An import never replaces a message. If the number is taken, C-more Micro gives the new message the number after the highest one and does not warn you. The tag of the `text_lookup` still has the old number, so the panel shows the old text. What you do depends on the script:

- **You changed no message.** Do not tick Message Database when you import. The new screens show the messages of the old project.
- **You changed or added a message.** Do not tick Message Database then either. Work in this order:

    1. Open the copy of the project in C-more Micro, and run `pycmore pull plant`. Write each changed text into `plant/messages.json`.
    2. Run `pycmore add-screens "line3 tidy.mgp" plant`. It adds the messages that the project lacks, and names each text that still differs.
    3. Run `pycmore push plant`. Then save the project and import `line3 tidy.mgp`.

    The old screens also show the new messages then.

If the script has no `text_lookup`, it has no messages. Its top says how many the old project has.

## Alarms of an old Micro project

The script has the alarms of the old project in the list `alarms`, and `line3 tidy.mgp` gets them. An alarm that `write_micro` refuses is only a comment, such as one whose tag is a Signed_int_16.

An import does not bring them along, so the old project keeps its own alarms. To change one there, use Setup > Alarm Control Setup.

## The old project in Python

`write_script` does the same as the command. `read_ea9` reads an `.eap9` file, and `read_micro` an `.mgp` file:

```python
from pycmore.screens import read_ea9, write_script

write_script("drinks old.py", read_ea9("drinks.eap9"), exact=True)
```

`exact=["Main", 5]` keeps only these screens as they were.

## If pycmore refuses the project

The command writes the script for any PLC. But if `write_ea9` or `write_micro` cannot write the project, the last line of the script ends with an error. The command says so, and the top of the script lists the reasons. The script still saves the pictures of the screens.

| Reason | What you can do |
|---|---|
| A tag is a system tag of C-more, such as `SYS SECOND`. | Give the object another tag, or leave the object out and add it in C-more. |
