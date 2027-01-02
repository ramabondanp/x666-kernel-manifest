#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Susun boot image 6.12 dari boot.img stock X666.

Kernel dan DTB diganti. Ramdisk stock ditambah /init pemuat modul dan modulnya,
lalu dikompresi ulang dengan zstd. Cmdline, alamat muat dan metadata AVB stock
dipertahankan. Hash AVB tidak lagi cocok, jadi hasilnya hanya untuk bootloader
yang terbuka.
"""
import argparse
import gzip
import hashlib
import importlib.util
import struct
import subprocess
import sys
from pathlib import Path

import recovery

# Lama Android boleh berjalan sebelum log disimpan lewat crash.
RAM_SECONDS = 600

KERNEL, RAMDISK, DTB = 0, 1, 4
SIZES = {KERNEL: 8, RAMDISK: 16, DTB: 1648}


def load_boot():
    path = Path(__file__).resolve().parents[4] / "tools/repack-boot.py"
    spec = importlib.util.spec_from_file_location("repack", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def newc(entries):
    """Arsip cpio dengan pemilik root dan waktu tetap."""
    out = bytearray()
    for number, (name, mode, data) in enumerate([*entries, ("TRAILER!!!", 0, b"")], 1):
        raw = name.encode() + b"\0"
        fields = (0x10000 + number, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(raw), 0)
        out += b"070701" + b"".join(b"%08X" % x for x in fields) + raw
        out += bytes(-len(out) % 4) + data
        out += bytes(-len(out) % 4)
    return bytes(out)


def dt_table(stock, dtb):
    """Ganti DTB di dalam tabel DT stock. ID papan tetap sama."""
    magic, _, head, entry, count, at, page, _ = struct.unpack_from(">8I", stock)
    if magic != 0xd7b7ab1e or count != 1 or (head, entry, at) != (32, 32, 32):
        sys.exit("Tabel DT stock tidak dikenal")
    size, offset = struct.unpack_from(">2I", stock, at)
    if offset != 64 or stock[offset:offset + 4] != b"\xd0\x0d\xfe\xed":
        sys.exit("DTB stock tidak ditemukan")
    dtb = dtb.ljust(-(-len(dtb) // 4) * 4, b"\0")
    out = bytearray(stock[:offset] + dtb)
    struct.pack_into(">I", out, 4, len(out))
    struct.pack_into(">I", out, at, len(dtb))
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("kernel", type=Path, help="Image.gz")
    parser.add_argument("dtb", type=Path)
    parser.add_argument("init", type=Path)
    parser.add_argument("modules", type=Path, help="direktori x666 dari select.py")
    parser.add_argument("output", type=Path)
    parser.add_argument("--release", required=True)
    parser.add_argument("--kernelsu", type=Path, help="kernelsu.ko untuk varian -ksu")
    parser.add_argument("--probe", action="store_true",
                        help="uji kernel tanpa menjalankan Android")
    parser.add_argument("--recovery", type=Path, nargs=3,
                        metavar=("HDL_FIRMWARE", "UJI_GPU", "UJI_KUNCI"),
                        help="uji hardware lewat recovery, dengan firmware layar sentuh stock"
                        " dan program uji GPU serta kunci")
    parser.add_argument("--ram", type=Path, metavar="X666_RAM_KO",
                        help="jalankan Android dengan semua tulisan eMMC ditahan di RAM")
    args = parser.parse_args()

    repack = load_boot()
    data = args.stock.read_bytes()
    base = repack.BASES.get(hashlib.sha256(data).hexdigest())
    if base is None:
        sys.exit("boot.img tidak dikenal")
    boot = repack.Boot(data)
    footer = data[-64:]
    magic, _, _, _, avb, avb_size = struct.unpack(">4sIIQQQ", footer[:36])
    if magic != b"AVBf" or data[avb:avb + 4] != b"AVB0":
        sys.exit("Metadata AVB tidak ditemukan")

    kernel = args.kernel.read_bytes()
    if f"Linux version {args.release} ".encode() not in gzip.decompress(kernel):
        sys.exit("Kernel bukan " + args.release)
    files = sorted(args.modules.iterdir()) + [x for x in [args.kernelsu, args.ram] if x]
    # Penanda percobaan. modinit.c hanya melanjutkan log dari image yang sama.
    digest = hashlib.sha256(kernel + args.init.read_bytes() + bytes([bool(args.recovery)]))
    for path in files:
        digest.update(path.read_bytes())
    probe = digest.hexdigest()[:12].encode()
    stock = gzip.decompress(boot.parts[RAMDISK])
    extra = newc([("init", 0o100755, args.init.read_bytes()), ("x666", 0o40755, b""),
                  *((f"x666/{x.name}", 0o100644, x.read_bytes()) for x in files),
                  # Tanpa mode uji, Android menulis ke eMMC setelah /init menguji drivernya.
                  ("x666/probe" if args.probe or args.recovery or args.ram else "x666/tulis",
                   0o100644, probe),
                  *([("x666/ram", 0o100644, str(RAM_SECONDS).encode())] if args.ram else []),
                  *(recovery.entries(stock, *(x.read_bytes() for x in args.recovery)) if args.recovery
                    else [])])
    # Kernel membaca arsip berurutan, jadi /init ini menggantikan symlink stock.
    ramdisk = subprocess.run(["zstd", "-19", "-T0", "-q", "-c"], input=stock + extra,
                             stdout=subprocess.PIPE, check=True).stdout

    header = bytearray(boot.header)
    for part, value in ((KERNEL, kernel), (RAMDISK, ramdisk),
                        (DTB, dt_table(boot.parts[DTB], args.dtb.read_bytes()))):
        boot.parts[part] = value
        struct.pack_into("<I", header, SIZES[part], len(value))
    header[repack.ID:repack.ID + 20] = boot.digest()
    out = b"".join(part.ljust(boot.pad(len(part)), b"\0")
                   for part in (bytes(header), *boot.parts))
    used = len(out)
    new_avb = max(avb, -(-used // 4096) * 4096)
    limit = len(data) - len(footer) - avb_size
    for name, part in (("Image.gz", KERNEL), ("ramdisk", RAMDISK), ("DTB", DTB)):
        print(f"{name:9} {len(boot.parts[part]):>10} bita")
    print(f"{'sisa':9} {limit - new_avb:>10} bita dari {len(data)}")
    if new_avb > limit:
        sys.exit("Isi baru tidak muat di partisi boot")
    moved = bytearray(footer)
    struct.pack_into(">QQ", moved, 12, used, new_avb)
    out = out.ljust(new_avb, b"\0") + data[avb:avb + avb_size]
    out = out.ljust(len(data) - len(footer), b"\0") + moved

    check = repack.Boot(out)
    assert len(out) == len(data) and check.parts == boot.parts
    args.output.write_bytes(out)
    print(f"Basis {base}\n{hashlib.sha256(out).hexdigest()}  {args.output.name}")


if __name__ == "__main__":
    main()
