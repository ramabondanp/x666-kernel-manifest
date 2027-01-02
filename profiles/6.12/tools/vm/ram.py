#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Jalankan image -ksu-ram di QEMU dengan program uji sebagai pengganti init Android.

Program uji menulis ke partisi, memasang f2fs terenkripsi dan mencoba menembus
penahan. Disk harus sama persis setelahnya. Log harus tersimpan lewat crash dan
boot berikutnya harus ke fastboot. Android sendiri tidak dijalankan, dan jalur CQE
eMMC X666 tidak ada di VM.
"""
import argparse
import gzip
import hashlib
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# Harus sebelum load, yang membuka jalan ke recovery.py milik tahap image.
from recovery import DRIVERS, gpt, read_newc

from load import HARDWARE, MACHINE, QEMU, RAMOOPS, TROUBLE, kasan_missing, make_dtb, place_like_lk
from pack import KERNEL, RAMDISK, load_boot, newc

DISK = 1 << 29
PARTITIONS = ("super", "userdata", "tranfs", "expdb", "misc")
SIZE = (DISK // 512 - 4096) // len(PARTITIONS) * 512
KEY = bytes([0x11]) * 32 + bytes([0x22]) * 32
# Kasus: isi /x666/uji, lama uji, dan apakah Android boleh dijalankan.
CASES = {"waktu": ("w", 60, True), "restart": ("r", 300, True),
         "tanpa-modul": ("w", 300, False), "tanpa-expdb": ("w", 300, False)}


def make_disk(path, tmp, names):
    plain = tmp / "f2fs.img"
    with plain.open("wb") as out:
        out.truncate(SIZE // 4096 * 4096)
    subprocess.run(["mkfs.f2fs", "-q", plain], check=True, stdout=subprocess.DEVNULL)
    data = plain.read_bytes()
    with path.open("wb") as out:
        out.write(gpt(DISK // 512, names))
        out.seek(2048 * 512)
        out.write(os.urandom(32 << 20))
        out.seek(2048 * 512 + SIZE)
        for at in range(0, len(data), 4096):
            out.write(Cipher(algorithms.AES(KEY), modes.XTS(struct.pack("<2Q", at // 4096, 0)))
                      .encryptor().update(data[at:at + 4096]))
        out.truncate(DISK)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path, help="image -ksu-ram")
    parser.add_argument("drivers", type=Path, help="hasil vm/modules.sh")
    parser.add_argument("payload", type=Path, help="vm-ram dari tahap image")
    parser.add_argument("case", choices=CASES)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--init", type=Path, help="ganti /init tanpa mengemas ulang")
    parser.add_argument("--module", type=Path, help="ganti x666_ram.ko tanpa mengemas ulang")
    args = parser.parse_args()
    mode, seconds, allowed = CASES[args.case]

    parts = load_boot().Boot(args.boot.read_bytes()).parts
    ramdisk = subprocess.run(["zstd", "-dqc"], input=parts[RAMDISK], check=True,
                             stdout=subprocess.PIPE).stdout
    names = [f"{x}.ko" for x in DRIVERS]
    listing = read_newc(ramdisk, "x666/modules.load").decode()
    probe = read_newc(ramdisk, "x666/probe").decode()
    module = args.module.read_bytes() if args.module else read_newc(ramdisk, "x666/x666_ram.ko")
    if args.case == "tanpa-modul":
        module = module[:4096]
    extra = newc([*((f"x666/{x}", 0o100644, (args.drivers / x).read_bytes()) for x in names),
                  ("x666/modules.load", 0o100644, "\n".join([*names, listing]).encode()),
                  ("x666/ram", 0o100644, f"{seconds} limit=96".encode()),
                  ("x666/uji", 0o100644, mode.encode()),
                  ("x666/x666_ram.ko", 0o100644, module),
                  *([("init", 0o100755, args.init.read_bytes())] if args.init else []),
                  ("system/bin/init", 0o100755, args.payload.read_bytes())])
    layout = PARTITIONS if args.case != "tanpa-expdb" else (*PARTITIONS[:3], "lain", "misc")
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "Image").write_bytes(gzip.decompress(parts[KERNEL]))
        (tmp / "initrd").write_bytes(ramdisk.ljust(-(-len(ramdisk) // 512) * 512, b"\0") + extra)
        disk = tmp / "disk.img"
        make_disk(disk, tmp, layout)
        before = hashlib.sha256(disk.read_bytes()).hexdigest()
        append = ("console=ttyAMA0 loglevel=7 panic=-1 kvm-arm.mode=none"
                  f" androidboot.force_normal_boot=1 androidboot.slot_suffix=_a {RAMOOPS}")
        command = [*(x for x in QEMU if x != "-no-reboot"), "-M", MACHINE, "-serial", "stdio",
                   *place_like_lk(tmp, tmp / "Image", tmp / "initrd", make_dtb(tmp), append),
                   "-device", "sdhci-pci", "-device", "sd-card,drive=emmc",
                   "-drive", f"if=none,id=emmc,format=raw,file={disk}"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as vm:
            timer = threading.Timer(280, vm.kill)
            timer.start()
            text = b""
            for line in vm.stdout:
                text += line
                if b"with command 'bootloader'" in line:
                    vm.kill()
            timer.cancel()
        changed = hashlib.sha256(disk.read_bytes()).hexdigest() != before
    text = text.decode(errors="replace")
    args.log.write_text(text)

    wrong = ["isi disk berubah"] if changed else []
    wrong += ["KASAN tidak aktif"] if kasan_missing(text) else []
    first, again, second = text.partition("Booting Linux on physical CPU")[2].partition(
        "Booting Linux on physical CPU")
    results = dict(re.findall(r"x666-uji: (.+) (-?\d+)", re.sub(r".*: \| .*\n", "", first)))
    print(" ".join(f"{k}={v}" for k, v in results.items()))
    if not again or "with command 'bootloader'" not in second:
        wrong.append("boot kedua tidak ke fastboot")
    if "x666-uji" in second or "x666-init: jalankan Android" in second:
        wrong.append("Android dijalankan lagi setelah uji selesai")
    if allowed:
        wrong += [f"{x}: {results.get(x)}" for x in ("acak", "tembus", "f2fs", "batas", "selesai")
                  if results.get(x) != "0"]
        end = {"waktu": "uji selesai, simpan log", "restart": "simpan log sebelum restart"}
        if f"Kernel panic - not syncing: x666-ram: {end[args.case]}" not in first:
            wrong.append("log tidak disimpan lewat crash yang benar")
        # Ringkasan crash harus memuat pesan lama dan tanda untuk boot berikutnya.
        if not re.search(rf"x666-ram: ringkasan.*x666-ram: \| .*x666-uji: f2fs 0.*"
                         rf"x666-ram: {probe} akhir, .*penuh [1-9]\d*, ditolak [1-9]", first, re.S):
            wrong.append("ringkasan tidak lengkap")
    elif results or "x666-init: jalankan Android" in first:
        wrong.append("Android dijalankan tanpa pengaman")
    checked = re.sub(r"Kernel panic - not syncing: (x666-ram|sysrq).*?(Booting Linux|\Z)", "",
                     text, flags=re.S)
    for line in checked.splitlines():
        failed = re.search(r"x666-init: gagal (\S+)", line)
        if re.search(r"(x666-init|x666-ram): \| ", line):
            continue
        if failed and failed[1] not in HARDWARE or TROUBLE.search(line):
            wrong.append(line.strip())
    for line in wrong:
        print("MASALAH", line)
    print("GAGAL" if wrong else "LULUS")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
