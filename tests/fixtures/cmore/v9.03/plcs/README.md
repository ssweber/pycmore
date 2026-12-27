# Tags of ten kinds of PLC connection

`plcs_tags.CSV` is the Tag Name Database export of C-more 9.03. `plcs_cells.json` has the columns `MemoryType`, `Address`, `Bit` and `Flag` of the same tags in the project's `EA_.mdb`. `tests/test_plcs_live.py` wrote both on 2026-12-26, after C-more imported a CSV that pycmore wrote.

The project has one PLC for each of the protocols 100, 107, 111, 113, 201, 211, 212, 407, 903 and 2510. The addresses come from `tests/plc_addresses.py`. No PLC was connected.

`plcs_spellings.json` has the same four columns for about 2900 spellings of addresses, by the protocol. `tests/plc_spellings.py` made them with small changes of the addresses in `plcs_tags.CSV`. They are the ones that `pycmore push` accepts, and C-more 9.03 imported each of them on 2026-12-26.

To write the files again, run the tests for `cm5` with `PYCMORE_LIVE=1` and `PYCMORE_FIXTURES=1`.
