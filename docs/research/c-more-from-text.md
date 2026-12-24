# C-more from Text: Build List & Gaps

This plan is from before pycmore, and nobody updates it. pycmore does not need the template project that
the plan starts with, because [`pycmore.screens`](../guides/screens.md) writes the screens from Python.
[Files from Python](../guides/files.md) covers the tags, events, messages and texts, and
[the `pycmore` command](../guides/command.md) covers a project that is open in C-more.
[Language Edit](../formats/language.md) says what C-more did with the rows of such a file.

Oct 20, 2026 · @Sam

## The idea

Build the C-more screens once as a slot template, then let pyrung fill everything else through C-more's own imports and through PLC registers the objects read at runtime.

*Diagram: pyrung is the single source: files set up the panel, the PLC drives it (pipeline · one source, two paths to the panel)*

The template never changes per job. What changes is which address each slot name points at, what each label says, and the limits, decimals and visibility bits the PLC writes on first scan.

## What C-more already imports as text

Six import paths cover tags, alarms, messages, labels, screens and recipes; only tags have a public CSV spec, the rest are .xls you learn by exporting a sample.

| Import | Format | Job in the pipeline | Notes |
| --- | --- | --- | --- |
| [Tag Name Database](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5/Content/523.htm) | CSV with a CLICK preset; also .xls, L5K, L5X | Point template slot names at real Click addresses | Reads Click's nickname export. "Overwrite Existing Tags" replaces same-name tags. "Append" adds a suffix per device. |
| [Event Manager Database](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/499.htm) | .xls | Alarms in bulk | "Simple (Alarm)" format exists for large alarm sets. Tags must already exist. Same-name events are [overwritten on import](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/504.htm). A sample-template export button exists. |
| Message Database | .xls | Status and state text | Feeds the Message Display object (v9 merged Multi-State Text and Lookup Text). Up to 255 messages per object. |
| Language Edit | .xls | Object labels and on/off text in bulk | Meant for translations. Column layout is not documented; see Known gaps. |
| [Screens from another project](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5/Content/038.html) | .eap9 / .eapv | Pull template screens into a new project | Pick screens one by one. Also pulls tag, message, event and recipe databases. |
| Libraries | Library export file | Reuse screen and object library items | Can include screen, object, graphic and sound libraries. |
| Recipe sheets | Unicode CSV | Recipe data | Excel must save as Unicode text, then rename to .csv. |

v9 also added [Find and Replace](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/222.htm) for tags, labels and control text. Its scope is the active screen or selected objects, not the whole project, and it runs once per language.

## What objects can take from PLC tags at runtime

On CM5 v9, visibility, entry limits, decimals, meter ranges and displayed text can all come from tags, so pyrung can own them instead of the object dialog.

| Property | Objects | Source |
| --- | --- | --- |
| Visibility (show/hide on a tag condition) | Almost all objects | [Behavior](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/232.htm) |
| Entry min/max | Numeric Entry, Slider | [Numeric Entry/Display](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/277.htm), [Slider](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/193.htm) |
| Decimal places (implied for integers, shown for floats) | Numeric Entry/Display, Slider, meters | Overrides the static display format |
| Display range min/max | Bar/Circle Meter, Analog Meter | [Bar/Circle Meter](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/056.htm), [Analog Meter](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/051.htm) |
| Separate button and indicator tags | Button/Indicator | [Button/Indicator](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/165.htm) |
| Separate entry and display tags | Numeric Entry | Enter the setpoint, show the actual |
| Displayed text from a PLC string | Text Entry/Display | [Text Entry/Display](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/423.htm), with per-object byte swap |
| Text chosen by a numeric state | Message Display | Messages can embed live tag values |
| Input focus | Numeric/Text Entry (Style 2) | Object Focus tag, for scanners |
| Write handshake | Entry objects | Notification and Handshake tags |

Still fixed per object: total digits, prefix/suffix, comma separator, scaling points, fonts, colors, button type (toggle, momentary, set) and press delays. Treat those as slot variants in the template.

## Build list

One hand-built template, six generators, a test suite and an optional import runner; everything except the template comes from the pyrung source.

| # | Piece | Input | Output | Lands in |
| --- | --- | --- | --- | --- |
| 1 | Slot template project (by hand, once) | Your layouts: CPU I/O, per-module I/O pages, PackML screens | .eapv with every object bound to slot tags (`X001`, `C_X001`, `NUM_01`, `NUM_01_MIN` …) and a visibility tag per slot | C-more, reused every job |
| 2 | Slot assigner | pyrung TagMap + template slot list | Real tag per slot; unused slots marked | Feeds 3–6 |
| 3 | Tag DB generator | Slot assignment | CLICK-format nickname CSV (via pyclickplc) mapping slot names to addresses, incl. passthru C-bits | Tag Name Database import, Overwrite on |
| 4 | PLC config block | Slot assignment + per-tag limits, decimals, labels | pyrung rungs: first-scan writes of `_MIN`/`_MAX`/`_DP`, visibility bits, optional label strings | Click program (via laddercodec) |
| 5 | Label generator | Slot assignment + descriptions | Language Edit .xls rows | Language Edit import |
| 6 | Alarm generator | pyrung alarm bits + text | Event Manager .xls in Simple (Alarm) format | Event Manager import, after tags exist |
| 7 | Message generator | State enums (PackML states, mode words) | Message Database .xls | Message Database import |
| 8 | Contract tests | All of the above | pytest: every slot tag resolves, types match, min < max, unused slots hidden, soft-PLC Modbus round trip | CI |
| 9 | Import runner (optional) | Generated files | pywinauto script that drives File → Import in the right order | Your PC |

Import order matters: tags first, then events and messages, then labels, because event import needs the tags to exist.

## Known gaps

The biggest unknown is Language Edit; everything else is a format to copy from a sample export or a limit to accept.

### Experiments to run (small test project: two buttons, one lamp, one numeric entry)

- [ ] **Language Edit layout.** Export, then check: does each row carry a screen and object ID or just row order? Can Language 1 (base text) be changed on import? What happens to rows for objects that don't exist?
- [ ] **Tag overwrite keeps bindings.** Import a tag DB that re-points an existing slot name with Overwrite on. Confirm objects stay bound and read the new address.
- [ ] **Slot names through the CLICK preset.** The preset takes Click nicknames as C-more tag names. Confirm a generated Click-format CSV whose nicknames are slot names (`NUM_01`) imports cleanly, or switch to C-more's native CSV format.
- [ ] **Generated .xls is accepted.** Event, message and Language Edit imports are legacy .xls. Write one with Python (xlwt), byte-match column order to a real export, and import it.
- [ ] **Simple (Alarm) columns.** Use the sample-template export to pin the alarm column layout.
- [ ] **Click strings on screen.** Check how Click text registers map over Modbus into a C-more string tag, and which byte-swap setting is right.
- [ ] **Hidden-slot cost.** Load a full template with most slots hidden on the target panel and watch screen update time. A forum answer warns that stacked, visibility-controlled objects [cost panel CPU](https://community.automationdirect.com/s/question/0D53u0000320XFjCAM/cmore-numeric-entry-object-min-and-max-range).
- [ ] **Import automation.** Run Inspect.exe on the import dialogs to see whether pywinauto can drive them (standard controls) or needs UI Automation.

### Limits to accept

- Layout stays frozen. Digits, fonts, colors and button types are fixed per slot, so build a few variants of each slot kind.
- The template project stays a binary file. Only the generated files diff cleanly in git.
- Find and Replace works per screen, so duplicating a screen per machine instance is still a manual step.
- Formats can move between C-more releases; v9 merged several object types. Pin the C-more version per project.

## Sources

C-more CM5 and CM5 v9 help (AutomationDirect):

- [Import Projects & Databases](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5/Content/038.html)
- [Import Tags from the CLICK PLC to C-More](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5/Content/523.htm)
- [Import a Tag Name Database (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/418.htm)
- [Event Manager Database Export (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/499.htm)
- [Event Manager Database Import (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/504.htm)
- [Export Language Edit Database](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5/Content/239.html)
- [Find and Replace (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/222.htm)
- [Behavior: visibility, scaling, focus, handshake (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/232.htm)
- [Numeric Entry/Display (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/277.htm)
- [Slider (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/193.htm)
- [Bar/Circle Meter (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/056.htm)
- [Analog Meter (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/051.htm)
- [Button/Indicator (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/165.htm)
- [Text Entry/Display (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/423.htm)
- [Common Object Settings (v9)](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5v9/Content/116.htm)
- [Multi-State Text Indicator](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5/Content/273.html)
- [C-more V9.0 Overview (PDF)](https://cdn.automationdirect.com/static/support/techqa/C-more%20V9.0%20Overview.pdf)

Other:

- [AutomationDirect community: numeric entry min/max range](https://community.automationdirect.com/s/question/0D53u0000320XFjCAM/cmore-numeric-entry-object-min-and-max-range)
- [C-more FAQ: Language Database export](https://library.automationdirect.com/?p=1243)
