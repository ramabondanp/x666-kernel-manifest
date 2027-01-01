#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ambil overlay X666 dari dtbo.img stock untuk memeriksa penggabungan DT."""
import struct
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 3:
        sys.exit("Pemakaian: dtbo.py DTBO_IMG HASIL")
    data = Path(sys.argv[1]).read_bytes()
    magic, _, _, entry, count, at = struct.unpack_from(">6I", data)
    if magic != 0xd7b7ab1e or entry != 32 or not count:
        sys.exit("dtbo.img tidak dikenal")
    overlays = set()
    for index in range(count):
        size, offset = struct.unpack_from(">2I", data, at + index * entry)
        overlays.add(data[offset:offset + size])
    if len(overlays) != 1:
        sys.exit(f"dtbo.img berisi {len(overlays)} overlay berbeda")
    Path(sys.argv[2]).write_bytes(overlays.pop())


if __name__ == "__main__":
    main()
