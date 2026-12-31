# pycmore

**Write the screens of your C-more panel in Python.** Say what goes on a screen, look at it in your browser, and import it into your project. pycmore picks the places, sizes, colors and fonts, and warns you if a text does not fit.

It works for CM5, EA9 and C-more Micro panels, with the same functions. A C-more Micro has [fewer of them](guides/screens-micro.md). pycmore can also turn an old EA9 or C-more Micro project into a Python script.

![The preview of a screen: the state Filling in green, an open valve, two numbers, Start and Stop](guides/images/readme.svg)

pycmore also edits the tags, messages and alarms of the project that you have open, as text files that you or an AI agent can change.

You stay in charge: pycmore never transfers a project to a panel, and it does not save the project that you have open. You check the changes in C-more, and save when you're happy. Only `pycmore push --alarms` changes a saved project file, and it copies the file first. But [C-more may save a change by itself](guides/recovery.md#c-more-can-save-by-itself), so work on a copy of your project.

pycmore is for the panel. For the PLC, see [ClickNick](https://pyrung.com/clicknick/), which adds tools to the CLICK software, and [pyrung](https://pyrung.com/pyrung/), which lets you write and test ladder logic in Python. [CLICK nicknames](guides/nicknames.md) shows how to add the tags of your PLC to the panel.

## Start here

- To write a screen in Python and import it, follow [Your first screen](getting-started/first-screen.md).
- To bring over the screens of an old project, read [Start from an old project](guides/screens-old-project.md).
- To add a tag and an alarm to an open project, follow the [quickstart](getting-started/quickstart.md).

## Guides

| | |
|---|---|
| [Screens from Python](guides/screens.md) | Write screens as Python code, look at a preview and import them. The first page lists the others, such as [Into your project](guides/screens-import.md) |
| [Cheat sheet for AI agents](guides/cheatsheet.md) | The panels, every object with a short call, and what costs time, on one page |
| [Screen examples](guides/examples.md) | Input and output pages, pumps, tanks, valves and more, to copy and change |
| [The pycmore command](guides/command.md) | Every command, and the workspace files |
| [Undo and recovery](guides/recovery.md) | Take a push back, also when `undo` refuses |
| [Translations](guides/translations.md) | Show the texts of a CM5 panel in other languages |
| [CLICK nicknames](guides/nicknames.md) | Add and move C-more tags from a CLICK nickname CSV |
| [Screen pictures](guides/screenshots.md) | Save one screen or every screen as PNG files |
| [Files from Python](guides/files.md) | Write files that C-more imports, and read the files that it exports |

## Reference

- [File formats](formats/index.md): the columns and limits of each C-more file.
- [API reference](reference/index.md): every public function and class.
- [Known limits](limits.md): which programs, PLCs and panels work, and what nobody has tested.

## API stability

Only the names in `pycmore.__all__` are stable. If a release renames or removes one, the [changelog](https://github.com/ssweber/pycmore/blob/main/CHANGELOG.md) lists it under Breaking changes. `pycmore.screens` can still change in any release.

The keys of the `--json` output, the error codes and the files of the workspace may still change in any release.

pycmore is an independent project, not affiliated with or endorsed by AutomationDirect.
