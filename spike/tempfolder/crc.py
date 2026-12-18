"""Compare a .cmpv's zip entries (size, CRC-32 of the plain bytes) with files in folders."""

import sys
import zipfile
import zlib
from pathlib import Path

z = zipfile.ZipFile(sys.argv[1])
folders = [Path(p) for p in sys.argv[2:]]
for info in z.infolist():
    enc = "encrypted" if info.flag_bits & 1 else "plain"
    match = []
    for folder in folders:
        for f in folder.rglob(Path(info.filename).name):
            data = f.read_bytes()
            ok = len(data) == info.file_size and zlib.crc32(data) == info.CRC
            match.append(f"{folder.name}/{f.relative_to(folder).as_posix()}={'same' if ok else 'differs'}")
    print(f"{info.filename:24} {info.file_size:8} {enc} m={info.compress_type} {' '.join(match)}")
