# pycmore

Change the tags, messages and alarm events of an AutomationDirect C-more project as text, while the project is open in C-more Programming Software 9.03. Save pictures of its screens. Read and write C-more's import and export files from Python.

pycmore works on the C-more panel. [ClickNick](https://pyrung.com/clicknick/) and [pyrung](https://pyrung.com/pyrung/) work on the CLICK PLC's program. ClickNick adds tools to the CLICK software, and pyrung lets you write the ladder logic in Python. pycmore adds the tags that you choose from that program to the panel's project. [CLICK nicknames](guides/nicknames.md) shows how.

pycmore is a separate project. AutomationDirect did not make it and does not support it.

## Is it for you?

| You want to | What you need |
|---|---|
| Use the `pycmore` command on a project that is open in C-more | Windows, Python 3.11 or later, and C-more Programming Software 9.03. pycmore refuses any other C-more version. |
| Write PLC tags with the command | A CLICK PLC. The command refuses to add or change a tag of any other PLC. |
| Add CLICK nicknames as C-more tags | The `click` extra: `uv tool install "pycmore[click]"` |
| Read and write C-more's import and export files from Python | Python 3.11 or later, on any system. C-more does not have to run. |

pycmore cannot open a `.cmpv` project file, and it cannot add or change the objects on a screen. [Known limits](limits.md) lists the rest.

## Start here

The [quickstart](getting-started/quickstart.md) adds a tag and an alarm to an open project.

## Guides

| | |
|---|---|
| [The pycmore command](guides/command.md) | Every command, the workspace files, what `push` checks, exit codes |
| [CLICK nicknames](guides/nicknames.md) | Add and move C-more tags from a CLICK nickname CSV |
| [Screen pictures](guides/screenshots.md) | Save one screen or every screen as PNG files |
| [Files from Python](guides/files.md) | Write files that C-more imports, and read the files that it exports |

## Reference

- [Known limits](limits.md): what pycmore does not do, problems in C-more 9.03, and what nobody has tested.
- [File formats](formats/index.md): the columns and limits of each C-more file.
- [API reference](reference/index.md): every public function and class.

## API stability

In 0.1, only the names in `pycmore.__all__` are stable. If a release renames or removes one, the [changelog](https://github.com/ssweber/pycmore/blob/main/CHANGELOG.md) lists it under Breaking changes.

The keys of the `--json` output, the error codes and the files of the workspace may still change in any release.
