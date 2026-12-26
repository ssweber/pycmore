# Tags of a Productivity PLC

C-more 9.03 (EA-PGM file version 9.3.0.111) wrote `productivity.cmpv` and `productivity_tags.CSV` on December 26, 2026, on a hidden desktop. A script pressed the buttons. Do not edit these files.

| File | Made with |
| --- | --- |
| `productivity.cmpv` | Start a Project, Make a New Project. Panel type CM5-T7W. PLC protocol "Productivity Ethernet". Saved with Save Project As. It has one blank screen and the 79 tags. |
| `productivity_tags.CSV` | Tag Name Database, Export, File Type CSV, with all tags. |

The PLC is `DEV001`, with the protocol 212. The script typed these settings into the Protocol Manager:

| Setting | Value | Column of the table `Device` |
| --- | --- | --- |
| PLC IP Address | 192.0.2.11 | `PLCIPAddress` |
| PLC Port | 503 | `PLCPort` |
| PLC Slave Number | 7 | `StationNumber` |
| Retries | 4 | `Retries` |
| Timeout Time | 12 | `DataTimeout` |
| Poll Time | 250 | `PollTime` |

`productivity_tags.CSV` is the export of `productivity.cmpv`. No test reads the project. It is here so that you can open it and export the CSV again.

Nobody typed the tags. The script imported them from a CSV that pycmore wrote, and C-more reported no problem. The names say what each tag is:

- `S16 tag` has the address type S16 and the data type that the help of C-more names for it. There is one such tag for each of the 38 address types.
- `S16 other sign` has the same address and the other data type that the dialog "Tag Name - Add" offers.
- `S16 bit` is a bit of the same address.
- `Bit "Q", kept` has Retentive 1. The dialog does not offer Retentive for a tag of a PLC, but the import accepts it.
- `Array cells` has `ArrayStart` 5 and `ArrayEnd` 9, so these two columns differ. What they mean is not known. They are 0 in every other tag.
- `First` and `Last` have the lowest and the highest address of the type C.
- `Internal` is an internal tag.

`STR tag` has 17 characters. C-more 9.03 accepts an odd number for a Productivity.
