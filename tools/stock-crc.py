#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Tulis CRC ekspor kernel stock arm64 4.19 dari Image dan keluaran `nm` ELF-nya."""
import re
import struct
import sys


def exports(image, table):
    base, sections, names = None, {}, {}
    for line in table.splitlines():
        row = line.split()
        if len(row) != 3:
            continue
        address, name = int(row[0], 16), row[2]
        if name == "_text":
            base = address
        elif name.startswith("__ksymtab_"):
            names[address] = name[len("__ksymtab_"):]
        elif re.fullmatch(r"__(start|stop)___k(sym|crc)tab(_gpl)?", name):
            sections[name] = address
    if base is None:
        raise ValueError("_text tidak ditemukan")
    for suffix in ("", "_gpl"):
        start, stop = (sections[f"__{edge}___ksymtab{suffix}"] for edge in ("start", "stop"))
        crc = sections[f"__start___kcrctab{suffix}"]
        # struct kernel_symbol is two pointers and each absolute CRC is 32 bits.
        for index in range((stop - start) // 16):
            value, = struct.unpack_from("<I", image, crc + 4 * index - base)
            yield names[start + 16 * index], value


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Pemakaian: stock-crc.py IMAGE KELUARAN_NM > stock.symvers")
    with open(sys.argv[1], "rb") as file, open(sys.argv[2], encoding="ascii") as table:
        for symbol, checksum in sorted(exports(file.read(), table.read())):
            print(f"0x{checksum:08x}\t{symbol}\tvmlinux")
