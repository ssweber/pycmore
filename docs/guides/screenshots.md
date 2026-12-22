# Screen pictures

Save the screens of the open project as PNG files. You can save the screen that C-more shows, one screen by its number, or all of them.

```text
> pycmore screenshot screen.png
Saved 480x272 of plant.cmpv - #1 Main to screen.png.
> pycmore screenshot settings.png --screen 2
Saved 480x272 of plant.cmpv - #2 Settings to settings.png.
> pycmore screenshot --all pictures
Saved 480x272 of plant.cmpv - #1 Main to pictures\1 - Main.png.
Saved 480x272 of plant.cmpv - #2 Settings to pictures\2 - Settings.png.
2 screens
```

The picture shows the screen as C-more's editor draws it. `screenshot` does not change the project.

`--all` makes the folder if it is missing, and replaces a picture that has the same file name. A file name is the screen's number and name. Each of the characters `< > : " / \ | ? *` in the name becomes `_`.

## Before you start

`--screen` and `--all` switch C-more from screen to screen, and switch back at the end. You see the screens change. Do not work in C-more while the command runs. pycmore does not move the mouse and does not bring C-more to the front.

- Close any dialog of C-more. pycmore stops if one is open. Here, a tooltip does not count.
- Restore C-more's window if it is minimized. It can stay behind other windows. Also restore or close a screen window that is minimized inside C-more.
- Choose the Screen tab of C-more's Navigation panel. pycmore opens screens from the Screen List there. It can scroll the list and select an item in it. `--screen N` does not need the list if screen `N` is already open.
- If 12 screens are open and you want a picture of one that is not, close one first. C-more keeps at most 12 screens open, and closes another one without a message when it opens one more. So pycmore opens none and exits with 3. It still saves screens that are already open.

## What C-more looks like afterwards

C-more shows the screen that it showed at the start. Screens that you had open stay open, in the same order. pycmore closes the screens that it opened.

You can stop the command with Ctrl+C. pycmore then closes the screens that it opened and goes back to the first screen. This takes some seconds, or some minutes if C-more is slow. If you press Ctrl+C again, pycmore stops without putting C-more back, and the output lists the screens that stay open. If C-more does not answer, this can take some seconds.

If C-more does not show a screen as expected, or opens a dialog, pycmore stops. It puts C-more back, unless a dialog prevents that. The output lists the pictures that it saved, and everything that it could not put back.

If you opened or closed a screen during the run, pycmore opens no more screens and goes back to the first one. A screen that you opened stays open. pycmore cannot see a screen that you opened and closed again between two checks. C-more remembers that screen too, so it can then close one of yours.

With `--screen` or `--all`, the exit code is 3 in these cases:

- C-more is busy or minimized, or a screen window inside it is minimized.
- C-more does not show the Screen List, and pycmore needs it.
- 12 screens are open, and pycmore must open one more.
- C-more did not show a screen as expected, did not answer in time, or opened a dialog.
- You opened or closed a screen during the run.
- You pressed Ctrl+C. The exit code is then 3 without these options too.
- pycmore could not write a picture, and could not put C-more back as it was.

The exit code is 1 if the project has no screen `N`, and the output then lists the screens. It is also 1 if pycmore could not write a picture but put C-more back.

## If a part of the screen is missing

pycmore leaves out the grey area that C-more draws to the right of the screen and below it. Use `--full` to save the whole canvas, with the grey area.

pycmore does not read the size of the screen from the project. It finds the size in the picture. It leaves out the columns at the right and the rows at the bottom that are entirely C-more's grey (192, 192, 192). It crops the picture only if what remains has the size of a CM5 panel, upright or not: 480x272, 800x480, 1024x600, 1280x800, 1366x768 or 1920x1080. For a screen that is larger than C-more's view, the part of that size that fits in the view is enough.

| What C-more shows | What `screenshot` saves |
|---|---|
| The screen has the same grey along its whole right or bottom edge, as a screen with that background color does. | The whole canvas. The output says so. |
| C-more's zoom is not 100%, or the view is scrolled so that a part of the screen is out of sight. | The whole canvas, in most cases. The output says so. |
| The screen is larger than C-more's view. | The part that the view shows, without the grey. The output says that a part may be missing. |

The check can be wrong in two cases, and the picture then leaves out a part of the screen:

- The screen ends in the same grey, and the part that is not grey has exactly the size of a smaller CM5 panel.
- The zoom is not 100% or the view is scrolled, and the part that C-more shows has the size of a CM5 panel.

Both are more likely when the screen is larger than C-more's view, because only the width or the height has to match.

If every pixel of the canvas has the same color, the output says that the capture is blank. The exit code is 0 in all of the cases in this section.

## How pycmore waits for a screen

pycmore saves a picture once C-more shows the right screen and the picture has stopped changing. If the picture is the same as the one of an earlier screen, pycmore waits 2 seconds longer. If it is still the same, pycmore saves it and says so.

Usually, this takes some seconds for each screen. If C-more has not answered for 20 seconds, pycmore gives up. A slow C-more can take many minutes, because each step, such as opening a screen, may take 20 seconds.

C-more can stop answering for a while, for example when the computer is busy. Until it answers, pycmore does not open, close or switch a screen. If pycmore gives up after it had switched to another screen, it waits up to a minute more to put C-more back. If C-more still does not answer, the output says which screens pycmore opened and which screen C-more showed at the start.

pycmore does not wait if C-more does not answer when you start the command. It then stops at once and saves nothing.

C-more remembers the last 12 screens that it showed, also those that are closed again. To show another one, it closes the screen that it showed longest ago. So pycmore switches to each of your open screens before it opens others, again after some of them, and at the end. C-more then closes none of yours if you do not work in C-more during the run.

## JSON output

| Key | Meaning |
|---|---|
| `path` | The file that pycmore wrote |
| `width`, `height` | The size of the saved picture |
| `cropped` | `true` if the picture leaves out a part of the canvas |
| `note` | The text about an uncertain crop, or `""` |
| `blank` | `true` if every pixel of the canvas has the same color |
| `window` | The project and the screen that C-more showed |
| `screen` | With `--screen` and `--all`: the `number` and the `name` of the screen |
| `same_as` | With `--screen` and `--all`: the number of a screen whose picture pycmore read earlier in the run and that looks the same, or `null` |

With `--all`, `--json` prints the `folder` and a list `screens`. Each entry has the keys above. When `--screen` or `--all` fails, `saved` lists the pictures in the same form.
