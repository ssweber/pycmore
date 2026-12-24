# pycmore

**Edit your C-more project as text.** Pull the tags, messages and alarms out of the project that you have open, change them in any editor or with an AI agent, and push them back.

It can also bring your CLICK nicknames over as tags, and save a picture of every screen. From Python, it reads and writes the files that C-more imports and exports.

You stay in charge: pycmore never saves your project. You check the changes in C-more, and save when you're happy.

pycmore is for the panel. For the PLC, see [ClickNick](https://pyrung.com/clicknick/), which adds tools to the CLICK software, and [pyrung](https://pyrung.com/pyrung/), which lets you write and test ladder logic in Python. [CLICK nicknames](guides/nicknames.md) shows how to add the tags of your PLC to the panel.

## Start here

The [quickstart](getting-started/quickstart.md) adds a tag and an alarm to an open project. You need C-more Programming Software 9.03 on Windows.

## Guides

| | |
|---|---|
| [The pycmore command](guides/command.md) | Every command, the workspace files, how to take a push back |
| [CLICK nicknames](guides/nicknames.md) | Add and move C-more tags from a CLICK nickname CSV |
| [Screen pictures](guides/screenshots.md) | Save one screen or every screen as PNG files |
| [Screens from Python](guides/screens.md) | Write screens as Python code, look at a preview and import them. Early work |
| [Screen examples](guides/examples.md) | Input and output pages, pumps, tanks, valves and more, to copy and change |
| [Files from Python](guides/files.md) | Write files that C-more imports, and read the files that it exports |

## Reference

- [File formats](formats/index.md): the columns and limits of each C-more file.
- [API reference](reference/index.md): every public function and class.
- [Known limits](limits.md): what pycmore does not do, and how to undo a push.

## API stability

In 0.1, only the names in `pycmore.__all__` are stable. If a release renames or removes one, the [changelog](https://github.com/ssweber/pycmore/blob/main/CHANGELOG.md) lists it under Breaking changes. `pycmore.screens` can still change in any release.

The keys of the `--json` output, the error codes and the files of the workspace may still change in any release.

pycmore is an independent project, not affiliated with or endorsed by AutomationDirect.
