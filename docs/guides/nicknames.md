# CLICK nicknames

Add the nicknames of a CLICK program to the open project as C-more tags. pycmore reads a nickname CSV that CLICK, ClickNick or pyclickplc wrote.

This needs pyclickplc, which the `click` extra installs:

```bash
uv tool install "pycmore[click]"
```

## Add the nicknames to a project

Pull the project, add the nicknames to the workspace, look at the changes, and push:

```text
> pycmore pull plant
Pulled plant.cmpv into plant:
  4 tags
  1 message
  1 event
Wrote AGENTS.pycmore.md, AGENTS.md and CLAUDE.md for AI agents.
> pycmore add-nicknames nicknames.csv plant
tags: 1 to add, 1 to update, 1 unchanged, 1 skipped (device DEV001)
  ~ tag Tank Level
      address: DS20 -> DS21
  + tag Pump Run
      data_type: Discrete
      address: Y001
      device_name: DEV001
      protocol_id: 113
  skipped Valve 2 Open (C3): C3 is the address of 'Valve Open'. Did you rename it to 'Valve 2 Open' in CLICK? If so, push your edits, rename the tag in C-more, then pull again.
Wrote plant\tags.csv. Run pycmore diff plant to see what push would change.
> pycmore push plant
Wrote to plant.cmpv: 1 tag added, 1 tag updated.
Backup of EA_.mdb: plant\.pycmore\backups\plant-EA_-20261217-093000.mdb
C-more's Tag Name Database opened and closed with OK.
Save the project in C-more to keep the changes.
```

Then save the project in C-more.

`add-nicknames` changes only the workspace's `tags.csv`, so C-more does not have to run for that step. Pull before you run it. The workspace does not know which tags you put on a screen since the last pull, and `push` refuses to change the data type of such a tag.

`--dry-run` shows the changes and writes nothing.

## Choose the nicknames

The command uses every row that has a nickname. To choose the tags, choose the rows that you export. In ClickNick, you can export just [the tags that you marked as public](#put-only-the-public-tags-on-the-panel), or just the rows that a filter shows.

A full export of CLICK also holds CLICK's own system nicknames, such as `_Always_ON` at SC1. The command leaves them out and prints one line with their number.

In a workspace of C-more Micro, the command writes the name of a new tag in capitals, because C-more Micro does. `Pump Run` becomes `PUMP RUN`. It refuses nicknames that differ only in case.

The command uses the CLICK device that the workspace's tags use. If they use none, it uses the project's only CLICK device. If there is more than one to choose from, name the device with `--device NAME`.

## Put only the public tags on the panel

In [pyrung](https://pyrung.com/pyrung/), you can mark a tag as public. The mark is in the comment of the tag's CLICK address, for example `[public] Run lamp` or `[readonly, public] Tank level`. You can write the same mark in an address comment yourself. Then give `add-nicknames` a CSV with only those tags.

With the CLICK project open in [ClickNick](https://pyrung.com/clicknick/), run:

```bash
clicknick-cli tag export --file public.csv --flag public
```

This command needs a ClickNick version newer than 0.30.0. The file also holds the edits in ClickNick that CLICK does not have yet.

In an older ClickNick, turn on Filter in the Address Editor and type `public`. Check the rows that are left, because the filter also finds "public" in a nickname or in other comment text. Then choose File, Export to CSV, turn on "Export only visible rows", and save the file as `public.csv`. ClickNick exports the rows of the current tab only.

Without ClickNick, use a script. It needs pyrung (`pip install pyrung pyclickplc`):

```python
import pyclickplc
from pyrung.click import parse_tag_meta

records = pyclickplc.read_csv("nicknames.csv")
public = {}
for key, record in records.items():
    meta = parse_tag_meta(record.comment)[0]
    if meta is not None and meta.public:
        public[key] = record
pyclickplc.write_csv("public.csv", public)
```

The script reads the mark itself, so it does not pick a comment that only contains the word "public". If pyrung cannot read a mark, such as `[min=abc]`, the script stops with a `ValueError` and writes nothing. A `public.csv` from an earlier run is then still the old one.

Then add the tags to the workspace:

```bash
pycmore add-nicknames public.csv plant
```

If you renamed a tag in CLICK, `add-nicknames` skips its new name, because the old tag has the address. [Skipped nicknames](#skipped-nicknames) lists the reasons.

## What happens to each nickname

| Nickname | What the command does |
|---|---|
| The workspace has no such tag. | It adds the tag that C-more's own CLICK nickname import creates. |
| The workspace has the tag at the same address. | It leaves the tag as it is. |
| The workspace has the tag at another address. | It updates the address. If the new bank cannot hold the tag's data type, it also sets the bank's data type and data count. The other fields stay as they are. |

The command never removes a tag whose nickname is gone from the CSV.

## Rename a tag

pycmore does not rename tags. To rename one, or to change the data type of a tag in use, follow this order:

1. Run `push`, so that the workspace holds no edits.
2. Change the tag in C-more.
3. Run `pull`.

If you change the tag in C-more first, `push` refuses. If you pull before you push, `pull` refuses.

## Skipped nicknames

The command skips a nickname in the cases below. It lists each one with the reason, writes the others, and exits with 0.

- The address belongs to a tag whose name is not in the CSV. You probably renamed it in CLICK.
- The address belongs to a tag that the CSV has at another address, and the command skipped that move.
- The address belongs to a tag that the project has and `tags.csv` does not. The command cannot see this for a tag that `pull` left out.
- The name differs from another tag or nickname only in case.
- The project has a tag with the name, but `tags.csv` does not. It can be a system tag or a tag that `pull` left out.
- The tag is an internal tag or belongs to another device.
- The address is in the CT, SC, DH, XD, YD, TD, CTD or SD bank, and the nickname is not one of CLICK's system nicknames. Nobody has checked what C-more's CLICK import does with these banks. You can add a CT, DH, TD or CTD address to `tags.csv` yourself. A tag that the workspace already has can still move to one of these four if the bank can hold the tag's data type.
- The tag is at the same address, but the bank cannot hold the data type that the tag has in `tags.csv`.
- The new address changes the data type of a tag that the project or an event uses.
- The name holds a character that `tags.csv` cannot hold, or it holds only spaces.

The command writes nothing and exits with 1 in these cases:

- The CSV or the workspace is not valid.
- The CSV has the same nickname on two addresses, or an address with a nickname on two rows.
- It cannot tell which CLICK device to use.

`--json` lists the changes as `diff --json` does, and the skipped nicknames in `skipped`, each with a `code` and a `reason`. `counts.tags.system` is the number of system nicknames that the command left out.

## From Python

`tags_from_nicknames` builds the tags from the records that pyclickplc reads. `write_tags_csv` writes them to a file that you import in C-more's Tag Name Database with CSV Format "C-more (Default)":

```python
import pyclickplc

from pycmore import tags_from_nicknames, write_tags_csv

records = pyclickplc.read_csv("nicknames.csv")
tags = tags_from_nicknames(records)
write_tags_csv("tags.csv", tags)
```

The tags belong to the device `DEV001` unless you pass `device_name`. `tags_from_nicknames` skips records without a nickname and CLICK's system nicknames. It raises `ValueError` for any other nickname in one of the eight banks above. `click_tag` builds one tag from a nickname and an address.

C-more can also import a nickname CSV itself, without pycmore: choose CSV Format CLICK in the Tag Name Database import. [The CLICK notes](../formats/click.md) describe that import.
