# Live round trips (issues #16 and #11)

Each folder holds the `result.json` of one run of `devtools/cmore_runner.py roundtrip` with C-more 9.03 (EA-PGM file version 9.3.0.111). The folder name is the project and the case. `T4W` runs used a copy of `base/base_T4W.cmpv`, and `T7W` runs a copy of `base/base_T7W.cmpv`. Language Edit runs used a copy of `fixture.cmpv`, because the base projects have no screen objects, messages or alarms. `arrays_language_arrays` used a copy of `arrays.cmpv`, which `language-arrays/README.md` describes.

The candidates are not fixtures. `tests/roundtrip_candidates.py` writes each one from dataclasses:

```text
uv run python -m tests.roundtrip_candidates OUT
```

`test_roundtrip_evidence.py` checks that the candidate, each `--pre` file and each `--expect` file of every run has the sha256 of the file that `roundtrip_candidates.py` writes. It also checks each run's verdict. Every run of issue #16 was made from commit `67ebd4c`, with a clean worktree, on December 17, 2026. The `events_all` and `events_all_refusals` runs of issue #11 were made from commit `4a0744b`, on the same day with a clean worktree. The `events_all_limits` runs were made earlier that day from a clean worktree, on a commit that a later rebase replaced. Their candidate still has the sha256 of the file that `roundtrip_candidates.py` writes.

## Runs

The runs that import events or messages into a base project first import `project_tags.csv` with `--pre tags`. That file holds the five tags that the events and messages name. Its import added the tags and showed no import log in every run. The `events_all` cases import `events_all_tags.csv` in the same way. It holds the eleven internal tags that their events name, one of each data type.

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
| `events_all` | `events-all` | `events_all.xls` | accepted | accepted |
| `events_all_limits` | `events-all` | `events_all_limits.xls` | refused | refused |
| `events_all_refusals` | `events-all` | `events_all_refusals.xls` | refused | refused |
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

`arrays_language_arrays` imported `language_arrays.xls`, and its verdict is accepted. The file changes at least one text of each property with several texts, never the first one, and two plain texts. The run was made on December 24, 2026, from a clean worktree, on the commit `d394223`, which a later rebase replaced. Its candidate still has the sha256 of the file that `roundtrip_candidates.py` writes. The runner compares the index at the end of Key4 in this run. When the other Language Edit runs were made, it left Key4 out.

Every T4W run had the same verdict, import log and diff as its T7W run.

## Cases that C-more refused

A `refused` case holds rows at a limit and rows one past it. C-more imported the rows at the limit. It refused each row past the limit with a row in its import log, and it imported the other rows of the file. The format notes in `docs/formats/` list the limits.

- `tags_limits`: a tag name of 129 characters ("Error GUI-180 : Tag Name has more than 128 characters."), and `Ascii_String` tags of 0, 1, 3 and 129 characters.
- `events_limits`: an event name of 41 characters ("EventName is an illegal character string."), and an alarm text of 65 characters in Text1 and in Text2. C-more also dropped event 1000, without a row in its import log.
- `events_missing_tag`: event 30 names a tag that the project lacks. The log row says "Unable to add to Event Manager Database." C-more imported event 31.
- `events_duplicate`: the file holds event 40 twice. C-more imported the first row and refused the second ("Event with Event No 40 is already exists").
- `events_overwrite_off`: the project holds events 50 and 51, and the file holds events 50 and 52. With Overwrite off, C-more refused event 50 with the same message and imported event 52. With Overwrite on (`events_overwrite_on`), it replaced event 50.
- `events_all_limits`: an alarm text of 65 characters in Text1 (event 607) and in Text2 (event 608). The log row names the event as `607-1`. C-more also dropped six action rows with no row in its import log: the 17th action of event 601, and the second action of each of events 602 to 606 (Alarm, Sound, Backlight, Screen Change and Screen Capture). `SILENT_DROPS` in `test_roundtrip_evidence.py` lists them. C-more imported events 0 and 1000 and a name of 60 characters.
- `events_all_refusals`: one event for each value that C-more refused, from `build_refused_events_all`. It holds no limit and no row at a limit. C-more refused all 21 events, 701 to 721, with a row in its import log and imported only event 799. The log names a trigger as `<event>-0`, an action as `<event>-1`, and an event with no checked action by its number alone. The refused values are a trigger data type that does not match the tag, an empty `Week`, screen 99 in a Screen trigger, a Screen Change action and a Screen Capture action, a combination of one tag, five combination numbers outside their range, `Octal` for `S16`, `BCD` for `U16`, the Hex values `1F` and `FFFF`, a Tag Copy from `U16` to `F32`, an event with no action, an event whose only action is unchecked, sound repeats of 11 and -1, and an FTP action.
- `messages_limits`: a text of 201 characters in String1 and in String2, a Numeric value of 6 total digits for a `Signed_int_16` tag ("String1.Numeric.TotalDigits Data Range Error."), and message 1000 ("MsgID is already exists in the Message Database or Data range Error.").
- `language_limits`: an OffText of 501 characters, a LabelText of 41, a message text of 201 and an alarm text of 65. The log row names the language column, such as "The maximum number Language1 characters was exceeded."

## The mismatch

`language_markup` imports message 5 with the embedded value `<!<Numeric> (Tag Name="Speed SP")!>`. C-more accepted the row with no import log. The export after the import holds the value with all nine keys: `Display Data Type=Signed Decimal`, `Justify=Leading Spaces`, `Use 1000 Separator=FALSE`, `Left Format=""`, `Right Format=""`, `Auto Check=FALSE`, `Total Digits=5` and `Fractional Digits=0`. These are also the settings that message 5 had before the import. The run does not show whether C-more kept the old settings or applied its defaults.
