#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan CRC build dengan stock dan dengan simbol yang diminta modul stock."""
from pathlib import Path
import re
import subprocess
import sys


def symvers(path):
    rows = (line.split("\t") for line in path.read_text().splitlines())
    return {row[1]: int(row[0], 16) for row in rows if len(row) > 2}


def build(path):
    """Read Module.symvers, or the per-object files of an unfinished LTO build."""
    if path.is_file():
        return symvers(path)
    found = {}
    for file in path.rglob("*.symversions"):
        for name, value in re.findall(r"__crc_(\w+)\s*=\s*(0x[0-9a-f]+)", file.read_text()):
            found[name] = int(value, 16)
    return found


def main():
    if len(sys.argv) != 4:
        sys.exit("Pemakaian: compare-crc.py STOCK.symvers MODULE.symvers|DIR_BUILD DIR_MODUL")
    stock, ours = symvers(Path(sys.argv[1])), build(Path(sys.argv[2]))
    if not stock or not ours:
        sys.exit("CRC tidak ditemukan")
    common = stock.keys() & ours.keys()
    different = {name for name in common if stock[name] != ours[name]}
    print(f"Ekspor stock {len(stock)}, ada di build {len(common)}, "
          f"cocok {len(common) - len(different)}, beda {len(different)}")
    failed = bool(different)
    for module in sorted(Path(sys.argv[3]).glob("*.ko")):
        rows = subprocess.check_output(["modprobe", "--dump-modversions", module], text=True)
        need = {row.split()[1]: int(row.split()[0], 16) for row in rows.splitlines()}
        need = {name: value for name, value in need.items() if name in stock}
        missing = need.keys() - ours.keys()
        bad = {name for name in need.keys() - missing if need[name] != ours[name]}
        failed |= bool(missing or bad)
        print(f"{module.name}: perlu {len(need)}, beda {len(bad)}, belum ada {len(missing)}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
