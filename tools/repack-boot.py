#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ganti kernel di boot.img stock X666.

Hanya kernel, ukurannya dan ID header yang berubah. Ramdisk, DTB, cmdline,
alamat muat dan metadata AVB stock dipertahankan. Hash AVB tidak lagi cocok,
jadi hasilnya hanya bisa dipakai di bootloader yang terbuka.
"""
import argparse
import gzip
import hashlib
import re
import struct
import sys
import zlib
from pathlib import Path

BASES = {
    "bc82706fcf48e5f4f0587b69cecf2111bf7d67e4a435d1dcbf5e837c11b479c7":
        "X666-GL 240611V1062",
    # Kernelnya sudah dipatch APatch, tetapi kernel memang diganti.
    "f92ae0e4c55406dc0ddbeef1ece7ffcea5a16f3e57f51c37668eef33ada6add9":
        "X666B-OP 230421V964",
}
HEADER = 1660
# Pengisian cepat nonaktif sampai M5, lihat docs/archive/4.19/PLAN.md.
RELEASE = "4.19.325-cip138-st22-x666-rama982"
NEEDED = ("LTO_CLANG", "CFI_CLANG", "MODVERSIONS", "ARCH_MEDIATEK",
          "MTK_CHARGER_BASIC_CURRENT", "TOUCHSCREEN_OMNIVISION_TCM",
          "DRM_PANEL_TIANMA_TD4375_VDO_120HZ", "PSTORE_CONSOLE")
FORBIDDEN = ("MTK_PUMP_EXPRESS_PLUS_SUPPORT",
             "MTK_PUMP_EXPRESS_PLUS_20_SUPPORT", "KASAN", "PROVE_LOCKING",
             "MODULE_FORCE_LOAD")
ID = 576


class Boot:
    def __init__(self, data):
        if data[:8] != b"ANDROID!":
            raise SystemExit("Bukan boot image")
        self.page, version = struct.unpack_from("<2I", data, 36)
        if version != 2 or struct.unpack_from("<I", data, 1644)[0] != HEADER:
            raise SystemExit("Hanya header versi 2 yang didukung")
        sizes = [struct.unpack_from("<I", data, at)[0]
                 for at in (8, 16, 24, 1632, 1648)]
        self.header = data[:HEADER]
        self.parts, offset = [], self.page
        for size in sizes:
            self.parts.append(data[offset:offset + size])
            offset += self.pad(size)
        self.end = offset

    def pad(self, size):
        return -(-size // self.page) * self.page

    def digest(self):
        sha = hashlib.sha1()
        for part in self.parts:
            sha.update(part + struct.pack("<I", len(part)))
        return sha.digest()


def check_kernel(image, release):
    if f"Linux version {release} ".encode() not in image:
        raise SystemExit("Kernel bukan " + release)
    start = image.find(b"IKCFG_ST")
    if start < 0:
        raise SystemExit("Config tidak tertanam di kernel")
    config = zlib.decompressobj(31).decompress(image[start + 8:]).decode()
    enabled = set(re.findall(r"^CONFIG_(\w+)=y$", config, re.M))
    wrong = [f"{x} mati" for x in NEEDED if x not in enabled]
    wrong += [f"{x} aktif" for x in FORBIDDEN if x in enabled]
    if wrong:
        raise SystemExit("Config salah: " + ", ".join(wrong))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", help="boot.img stock")
    parser.add_argument("kernel", help="Image.gz hasil build")
    parser.add_argument("output")
    parser.add_argument("--release", default=RELEASE,
                        help="nama rilis kernel, bawaan %(default)s")
    args = parser.parse_args()

    data = Path(args.stock).read_bytes()
    base = BASES.get(hashlib.sha256(data).hexdigest())
    if base is None:
        raise SystemExit("boot.img tidak dikenal")
    print(f"Basis: {base}")
    boot = Boot(data)
    if boot.header[ID:ID + 20] != boot.digest():
        raise SystemExit("ID header stock tidak cocok dengan isinya")
    footer = data[-64:]
    magic, _, _, original, avb, avb_size = struct.unpack(
        ">4sIIQQQ", footer[:36])
    if magic != b"AVBf" or data[avb:avb + 4] != b"AVB0":
        raise SystemExit("Metadata AVB tidak ditemukan")

    kernel = Path(args.kernel).read_bytes()
    check_kernel(gzip.decompress(kernel), args.release)
    boot.parts[0] = kernel
    header = bytearray(boot.header)
    struct.pack_into("<I", header, 8, len(kernel))
    header[ID:ID + 20] = boot.digest()
    out = b"".join(part.ljust(boot.pad(len(part)), b"\0")
                   for part in [bytes(header), *boot.parts])
    if len(out) > avb:
        # Geser metadata seperti avbtool. Isinya tidak berubah, jadi hash
        # boot tetap tidak cocok dan image hanya untuk bootloader terbuka.
        new_avb = -(-len(out) // 4096) * 4096
        if new_avb + avb_size > len(data) - len(footer):
            raise SystemExit("Isi baru tidak muat di partisi boot")
        moved = bytearray(footer)
        struct.pack_into(">QQ", moved, 12, len(out), new_avb)
        out = out.ljust(new_avb, b"\0") + data[avb:avb + avb_size]
        out = out.ljust(len(data) - len(footer), b"\0") + moved
        print(f"Metadata AVB digeser dari {avb} ke {new_avb}")
    else:
        out = out.ljust(avb, b"\0") + data[avb:]

    old, new = Boot(data), Boot(out)
    changed = {*range(8, 12), *range(ID, ID + 20)}
    assert len(out) == len(data) and new.parts[0] == kernel
    assert new.parts[1:] == old.parts[1:]
    assert all(a == b for i, (a, b) in enumerate(zip(old.header, new.header))
               if i not in changed)
    Path(args.output).write_bytes(out)
    print(f"{hashlib.sha256(out).hexdigest()}  {Path(args.output).name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
