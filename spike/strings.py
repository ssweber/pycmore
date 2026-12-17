"""Dump a PE's string table (RT_STRING) as id<TAB>text."""
import sys, pefile
sys.stdout.reconfigure(encoding="utf-8")
pe = pefile.PE(sys.argv[1], fast_load=True)
pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
    if t.id != 6: continue
    for block in t.directory.entries:
        for lang in block.directory.entries:
            data = pe.get_data(lang.data.struct.OffsetToData, lang.data.struct.Size)
            pos = 0
            for i in range(16):
                n = int.from_bytes(data[pos:pos+2], "little"); pos += 2
                s = data[pos:pos+2*n].decode("utf-16-le"); pos += 2*n
                if s: print(f"{(block.id-1)*16+i}\t{s!r}")
