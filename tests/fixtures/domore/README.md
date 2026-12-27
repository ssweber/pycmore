# Do-more fixtures

`line.csv` is a tag file that Do-more Designer 2.11.2 wrote with File > Export > C-more Tags, "Built-ins Only" and "All Nicknames". It is shortened: a script took out whole rows and changed nothing else. It keeps the 38 made-up nicknames, three names of Designer that start with `$`, and the structures and memory blocks that they use. The lists of the user blocks and of the single structures are empty.

`bits.csv` is another export of the same kind, shortened in the same way. It has a made-up nickname for each bit of `DLV2000`, and three more. Designer accepts `DLV2000:0` to `DLV2000:15` and refuses `DLV2000:16` and `DLV2000:17`, so it counts the bits in decimal.

`tests/test_domore_live.py` imports the files into C-more 9.03, the EA9 editor and C-more Micro. Do not edit them.
