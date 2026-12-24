# Language Edit rows of objects with several texts

C-more 9.03 (EA-PGM file version 9.3.0.111) wrote `arrays_language.XLS` on December 24, 2026, on the runner's hidden desktop. Nobody edited it. It is the result of File, Export, Language Edit (`WM_COMMAND` 40376) for a copy of the project `arrays.cmpv`.

`arrays.cmpv` is not in the repository. To make such a project, pass what `build_project` in `tests/language_project.py` returns to `write_ea9`, and convert the file with `pycmore.ea9.cmpv.convert_ea9`. `tests/test_language_live.py` does this. The hash in `result.json` is that of the project of the runs, and a new one can have another hash.

The project has a selector for a number, selectors with and without `off=`, a text display with four states, a valve and a trend. Screens 4 and 5 both have the title `Tank`. The boxes, the circle and the group have no text. Each text that pycmore wrote is different in each language: language 2 of `Slow` is `Slow /2`.

`tests/test_language.py` lists every row of the export. `tests/test_language_live.py` converts the project again and compares the export with this one. `../roundtrip/arrays_language_arrays/` has a round trip with a copy of `arrays.cmpv`.

## Imports

These imports were made with copies of `arrays.cmpv` and of three other projects that pycmore wrote. Their files are not in the repository. `docs/formats/language.md` says what they showed. After each import, C-more exported Language Edit again. In the runs of the second and the third table, it then exported the Tag Name Database and the Message Database.

### Key4

| File | Result |
| --- | --- |
| Three rows of a selector, a text display and a trend in another order, each with the row number of another | The right texts changed |
| The same rows with `\|1`, `\|2` and `\|1` as Key4 | The right texts changed |
| The same rows, all with the row number `0000000001` | The right texts changed |
| `PB_Close` LabelText with C-more's Key4 `0000000322\|PUSHBUTTON` | The right text changed |
| `UD_Speed` Text without the end `\|UpButton` of its Key4 | The right text changed |
| C-more's own export, unchanged | No text changed. Key4 of `UD_Speed` Text and `PB_Close` LabelText lost its end. |

### A change of Language1

| Row | Afterwards |
| --- | --- |
| OnTextArray, EmbeddedDataArray and LegendsArray in one file | no crash |
| OffText of `SE_Hand`, the selector with `off=` | no crash |
| OffTextArray of `SE_Mode` | EA-PGM ended at the Tag Name Database |
| TextArray of `VA_Inlet` | EA-PGM ended at the Tag Name Database |
| OffText of `PB_Fan` | EA-PGM ended after the export of Language Edit |
| Text of `BX_Plain`, from empty to `Box` | EA-PGM ended after the export of Language Edit |

### An empty Language1

| Row | Afterwards |
| --- | --- |
| OnText and LabelText of `PB_Fan`, Text of `ST_Text`, each emptied in its own file | no crash |
| OnTextArray, EmbeddedDataArray, LegendsArray and YAxis_Label_TextArray, each emptied in its own file | no crash |
| OnTextArray, EmbeddedDataArray and LegendsArray, emptied in one file | EA-PGM ended before the next export was complete |
| OffTextArray of `SE_Mode`, TextArray of `VA_Inlet`, each emptied in its own file | EA-PGM ended at the Tag Name Database |
| The unchanged export of a project whose texts were empty before | no crash, and no text changed |
| The same export with a text in Language2 of the empty rows of one screen | no crash |

### An import right after the project was opened

If Language Edit was not exported since the project was opened, C-more stopped the import of a row of the fifth or a later screen with "Failed to open document." Eight rows of such screens in four projects failed, and so did the unchanged exports of two projects. Rows of the first four screens worked in all of them. The same rows of later screens worked after an export. Closing the project after the export and opening it again brought the error back. The titles of the screens made no difference.
