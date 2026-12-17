# Live round trips (issue #16)

Each folder holds the `result.json` of one run of `devtools/cmore_runner.py roundtrip` with C-more 9.03 (EA-PGM file version 9.3.0.111). The folder name is the project and the case. `T4W` runs used a copy of `base/base_T4W.cmpv`, and `T7W` runs a copy of `base/base_T7W.cmpv`. Language Edit runs used a copy of `fixture.cmpv`, because the base projects have no screen objects, messages or alarms.

The candidates are not fixtures. `tests/roundtrip_candidates.py` writes each one from dataclasses:

```text
uv run python -m tests.roundtrip_candidates OUT
```

`test_roundtrip_evidence.py` checks that the candidate, each `--pre` file and each `--expect` file of every run has the sha256 of the file that `roundtrip_candidates.py` writes. It also checks each run's verdict. Every run was made from commit `67ebd4c`, with a clean worktree, on December 17, 2026.

## Runs

The runs that import events or messages into a base project first import `project_tags.csv` with `--pre tags`. That file holds the five tags that the events and messages name. Its import added the tags and showed no import log in every run.

| Case | Kind | Candidate | T4W | T7W |
| --- | --- | --- | --- | --- |
| `tags` | `tags` | `tags.csv` | accepted | accepted |
| `jet_tags` | `tags` | `jet_tags.csv` | accepted | accepted |
| `tags_limits` | `tags` | `tags_limits.csv` | refused | refused |
| `click` | `tags-click` | `click.csv`, with `--expect click_expect.csv` | accepted | accepted |
| `events` | `events-simple` | `events.xls` | accepted | accepted |
| `events_limits` | `events-simple` | `events_limits.xls` | refused | refused |
| `events_missing_tag` | `events-simple` | `events_missing_tag.xls` | refused | refused |
| `events_duplicate` | `events-simple` | `events_duplicate.xls` | refused | refused |
| `events_overwrite_off` | `events-simple` | `events_new.xls`, after `--pre events-simple events_old.xls` | refused | refused |
| `events_overwrite_on` | `events-simple` | the same, with `--overwrite` | accepted | accepted |
| `messages` | `messages` | `messages.xls` | accepted | accepted |
| `messages_255` | `messages` | `messages_255.xls` | accepted | accepted |
| `jet_messages` | `messages` | `jet_messages.xls` | accepted | accepted |
| `messages_limits` | `messages` | `messages_limits.xls` | refused | refused |

| Case | Candidate | fixture |
| --- | --- | --- |
| `language_text` | `language_text.xls` | accepted |
| `language_long` | `language_long.xls` | accepted |
| `language_jet` | `language_jet.xls` | accepted |
| `language_line_breaks` | `language_line_breaks.xls` | accepted |
| `language_markup` | `language_markup.xls` | mismatch |
| `language_limits` | `language_limits.xls` | refused |

Every T4W run had the same verdict, import log and diff as its T7W run.

## Cases that C-more refused

A `refused` case holds rows at a limit and rows one past it. C-more imported the rows at the limit. It refused each row past the limit with a row in its import log, and it imported the other rows of the file. The format notes in `docs/formats/` list the limits.

- `tags_limits`: a tag name of 129 characters ("Error GUI-180 : Tag Name has more than 128 characters."), and `Ascii_String` tags of 0, 1, 3 and 129 characters.
- `events_limits`: an event name of 41 characters ("EventName is an illegal character string."), and an alarm text of 65 characters in Text1 and in Text2. C-more also dropped event 1000, without a row in its import log.
- `events_missing_tag`: event 30 names a tag that the project lacks. The log row says "Unable to add to Event Manager Database." C-more imported event 31.
- `events_duplicate`: the file holds event 40 twice. C-more imported the first row and refused the second ("Event with Event No 40 is already exists").
- `events_overwrite_off`: the project holds events 50 and 51, and the file holds events 50 and 52. With Overwrite off, C-more refused event 50 with the same message and imported event 52. With Overwrite on (`events_overwrite_on`), it replaced event 50.
- `messages_limits`: a text of 201 characters in String1 and in String2, a Numeric value of 6 total digits for a `Signed_int_16` tag ("String1.Numeric.TotalDigits Data Range Error."), and message 1000 ("MsgID is already exists in the Message Database or Data range Error.").
- `language_limits`: an OffText of 501 characters, a LabelText of 41, a message text of 201 and an alarm text of 65. The log row names the language column, such as "The maximum number Language1 characters was exceeded."

## The mismatch

`language_markup` imports message 5 with the embedded value `<!<Numeric> (Tag Name="Speed SP")!>`. C-more accepted the row with no import log. The export after the import holds the value with all nine keys: `Display Data Type=Signed Decimal`, `Justify=Leading Spaces`, `Use 1000 Separator=FALSE`, `Left Format=""`, `Right Format=""`, `Auto Check=FALSE`, `Total Digits=5` and `Fractional Digits=0`. These are also the settings that message 5 had before the import. The run does not show whether C-more kept the old settings or applied its defaults.
