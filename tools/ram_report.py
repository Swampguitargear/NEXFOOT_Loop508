#!/usr/bin/env python3
"""How the linked firmware uses the chip's RAM. What is left is the heap BLE and USB share."""
import json
import struct
import sys
from pathlib import Path


def symbols(elf: bytes):
    if elf[:6] != b"\x7fELF\x01\x01":
        raise ValueError("expected a 32-bit little-endian ELF")
    shoff, shentsize, shnum = struct.unpack_from("<I", elf, 32)[0], *struct.unpack_from("<HH", elf, 46)
    sections = [struct.unpack_from("<10I", elf, shoff + i * shentsize) for i in range(shnum)]
    for section in sections:
        if section[1] != 2:  # SHT_SYMTAB
            continue
        strings = sections[section[6]][4]
        for at in range(section[4], section[4] + section[5], 16):
            name, value, size, info = struct.unpack_from("<IIIB", elf, at)
            start = strings + name
            yield elf[start:elf.index(b"\0", start)].decode("utf-8", "replace"), value, size, info & 15


def report(elf: bytes, top: int = 80) -> dict:
    found = list(symbols(elf))
    values = {name: value for name, value, _, _ in found}
    begin, end = values["_HEAP_BEGIN"], values["_HEAP_END"]
    # Objects below the heap live in RAM; code runs from 0x1E00120.
    objects = {(value, name): size for name, value, size, kind in found if kind == 1 and size and value < end}
    largest = sorted(((size, name) for (_, name), size in objects.items()), reverse=True)
    return {"heapBytes": end - begin, "ramBytes": end, "largest": [[name, size] for size, name in largest[:top]]}


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1]).read_bytes()), indent=1))
