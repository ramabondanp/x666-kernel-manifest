#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Pastikan batas pengisian dan data baterai di DTB baru sama dengan stock.

Kedua DTB digabung dengan overlay stock dulu, karena overlay itu mengganti
banyak batas. Nilai yang berbeda atau hilang di sisi baru membuat uji gagal.
"""
import argparse
import importlib.util
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

# Node stock, node baru, lalu perbedaan yang sudah diperiksa. Nilai yang
# diawali "<" adalah nilai yang harus dipakai, selain itu alasan melewatinya.
NODES = (
    # Overlay stock hanya mengisi nama dengan garis bawah.
    ("charger", "charger", {
        "bootmode": "phandle",
        "tran_chg_en_gpio": "phandle",
        "ta_12v_support": "tidak dibaca driver 6.12",
    }),
    ("lk_charger", "lk_charger", {}),
    # Driver 6.6 mengartikan 0 sebagai empat tabel, driver stock sebagai lima.
    ("battery", "mtk-gauge", {"ACTIVE_TABLE": "<0x05>"}),
    ("tran_battery", "tran_battery", {}),
    ("tran_battery_aging", "tran_battery_aging", {}),
)


def load_boot():
    path = Path(__file__).resolve().parents[4] / "tools/repack-boot.py"
    spec = importlib.util.spec_from_file_location("repack", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stock_dtb(boot):
    table = load_boot().Boot(boot.read_bytes()).parts[4]
    size, offset = struct.unpack_from(">II", table, struct.unpack_from(">I", table, 20)[0])
    return table[offset:offset + size]


def properties(tree, name):
    found = re.search(r"\n(\t+)(?:\w+: )?" + re.escape(name) + r" \{\n(.*?)\n\1\};", tree, re.S)
    if not found:
        return None
    lines = (line.strip().rstrip(";") for line in found[2].split("\n"))
    return {key: value for key, _, value in (line.partition(" = ") for line in lines)
            if key and key not in ("compatible", "phandle", "status", "}")}


def effective(new, key):
    """Nilai yang dibaca driver. Ejaan dengan tanda hubung didahulukan."""
    bat = re.fullmatch(r"Q_MAX_SYS_VOLTAGE_BAT(\d)", key)
    if bat:
        values = new.get("g_Q_MAX_SYS_VOLTAGE", "<>").strip("<>").split()
        return f"<{values[int(bat[1])]}>" if values else None
    return new.get(key.lower().replace("_", "-"), new.get(key))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("boot", type=Path, help="boot.img stock")
    parser.add_argument("overlay", type=Path, help="overlay stock yang dipakai")
    parser.add_argument("dtb", type=Path, help="DTB baru yang sudah digabung overlay")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        base, merged = Path(tmp, "stock.dtb"), Path(tmp, "merged.dtb")
        base.write_bytes(stock_dtb(args.boot))
        subprocess.run(["fdtoverlay", "-i", base, "-o", merged, args.overlay], check=True)
        stock, new = (subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", path], check=True,
                                     stdout=subprocess.PIPE, text=True).stdout
                      for path in (merged, args.dtb))
    failed = False
    for old_name, new_name, known in NODES:
        old, now = properties(stock, old_name), properties(new, new_name)
        if old is None or now is None:
            print(f"GAGAL node {old_name} atau {new_name} tidak ada")
            failed = True
            continue
        for key, value in old.items():
            value, found = known.get(key, value), now.get(key)
            if old_name == "battery":
                found = effective(now, key)
            if found != value and (key not in known or value.startswith("<")):
                print(f"GAGAL {old_name}/{key}: seharusnya {value[:80]}, baru {str(found)[:80]}")
                failed = True
        print(f"{old_name}: {len(old)} properti stock diperiksa")
    return failed


if __name__ == "__main__":
    sys.exit(main())
