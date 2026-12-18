# Quickstart

Add a tag and an alarm to a project that is open in C-more. You need Windows and C-more Programming Software 9.03. Use a copy of a project the first time.

## Install

Install the `pycmore` command with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv tool install "pycmore[click]"
```

The `click` extra installs pyclickplc, which `add-nicknames` uses. Every other command works without it.

If the terminal does not find `pycmore`, run `uv tool update-shell` and open a new terminal.

To use pycmore from your own Python code, install it in your environment with `pip install "pycmore[click]"`. It needs Python 3.11 or later.

## Check that pycmore finds your project

Open the project in C-more and close every dialog. Then run:

```text
> pycmore list tags
Batch Count	Signed_int_32	<INTERNAL>
Pump Fault	Discrete	C10
Tank Level	Signed_int_16	DS20
Valve Open	Discrete	C3
4 tags
```

Only `push` changes the project. If pycmore cannot find the project, the message says why. `pycmore status` shows which C-more and which project pycmore found. It calls C-more by its program name, EA-PGM.

pycmore has no undo. Before you go on, save the project in C-more and copy its `.cmpv` file in File Explorer. [Undo a push](../limits.md#undo-a-push) says how to go back.

## Pull the project into a folder

```text
> pycmore pull plant
Pulled plant.cmpv into plant:
  4 tags
  1 messages
  1 events
```

The folder `plant` is your workspace. It holds three files that you can edit: `tags.csv`, `messages.json` and `events.json`.

If the project holds something that pycmore cannot change, such as an event with a Sound action, `pull` lists it and leaves it out. `push` never touches it.

## Edit the files

Add a tag to the end of `tags.csv`. The columns are the protocol, the device, the name, the data type, the data count, Retentive, the address and two array numbers that stay 0. 113 is the protocol of a CLICK. Copy the protocol and the device from another CLICK tag of your project.

```csv
113,"DEV001","Tank High","Discrete",1,0,"C100",0,0
```

If the project has no CLICK tag yet, use the name that its CLICK device has in C-more. If you get the name wrong, `diff` lists the project's devices. If the project has no CLICK device, add an internal tag instead: use 0 for the protocol, `"<INTERNAL>"` for the device and `""` for the address.

Keep the encoding when you save. `tags.csv` is in Windows-1252, and the two JSON files are in UTF-8.

Add an alarm to the `events` list in `events.json`. Put a comma after the event before it. The number must be one that no event of the project uses.

```json
{
  "number": 2,
  "name": "Tank high",
  "trigger": {"type": "tag", "tag_name": "Tank High", "state": "ON"},
  "actions": [{"type": "alarm", "texts": ["Tank level high"]}]
}
```

A key that you leave out takes pycmore's default. [The workspace](../guides/command.md#the-workspace) describes the files.

## See what would change

```text
> pycmore diff plant
tags: 1 to add, 0 to update, 4 unchanged
messages: 0 to add, 0 to update, 1 unchanged
events: 1 to add, 0 to update, 1 unchanged
  + tag Tank High
      data_type: Discrete
      address: C100
      device_name: DEV001
      protocol_id: 113
  + event 2
      name: Tank high
      trigger.tag_name: Tank High
      trigger.state: ON
      actions[0].texts: ["Tank level high"]
      actions[0].show_in_list: True
      actions[0].show_banner: True
```

`diff` changes nothing. If it says that pycmore cannot add events yet, see [If an event number is already taken](../guides/command.md#if-an-event-number-is-already-taken).

## Push, then save in C-more

```text
> pycmore push plant
Wrote to plant.cmpv: 1 tag added, 1 event added.
Backup of EA_.mdb: plant\.pycmore\backups\plant-EA_-20261217-093000.mdb
C-more's Tag Name Database opened and closed with OK.
Save the project in C-more to keep the changes.
```

You see C-more's Tag Name Database open and close. pycmore does that so that C-more asks you to save the project.

Check the new tag and the new event in C-more, then save the project there. pycmore never saves it. C-more may save a pushed change before you do: see [C-more may save by itself](../limits.md#c-more-may-save-by-itself).

`push` never deletes a record. To delete or rename one, do it in C-more, then run `pull` again.

## Next steps

- [The pycmore command](../guides/command.md): every command and option, and what `push` checks
- [CLICK nicknames](../guides/nicknames.md): add the tags of a whole CLICK program
- [Screen pictures](../guides/screenshots.md): save each screen as a PNG file
- [Files from Python](../guides/files.md): write files that you import in C-more yourself
