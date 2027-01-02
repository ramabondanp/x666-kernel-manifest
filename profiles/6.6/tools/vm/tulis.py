#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Jalankan image boot biasa di QEMU untuk menguji pemeriksaan tulis eMMC di /init.

Disk baik: Android dijalankan dan isi disk kembali seperti semula. Tulisan hilang
atau salah isi: Android tidak dijalankan, log tersimpan lewat crash dan boot
berikutnya ke fastboot. Jalur CQE eMMC X666 tidak ada di VM.
"""
import argparse
import gzip
import hashlib
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

# Harus sebelum load, yang membuka jalan ke recovery.py milik tahap image.
from recovery import DRIVERS, read_newc

from load import HARDWARE, MACHINE, QEMU, RAMOOPS, TROUBLE, kasan_missing, make_dtb, place_like_lk
from pack import KERNEL, RAMDISK, load_boot, newc
from ram import DISK, PARTITIONS, SIZE, make_disk

CASES = ("baik", "hilang", "tanpa-expdb")
# Tulisan ke sektor ini dibuang tanpa galat. Deret acak tetap di acak.h menulisnya
# beberapa kali lewat proses kedua, yang mulai dari 20 MB di expdb.
BAD = (2048 * 512 + PARTITIONS.index("expdb") * SIZE + (20 << 20)) // 512 + 1092


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path, help="image tanpa akhiran -probe, -ram atau -recovery")
    parser.add_argument("drivers", type=Path, help="hasil vm/modules.sh")
    parser.add_argument("end", type=Path, help="vm-end dari tahap image")
    parser.add_argument("case", choices=CASES)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--init", type=Path, help="ganti /init tanpa mengemas ulang")
    parser.add_argument("--expect-failure", action="store_true",
                        help="dengan --init yang sengaja merusak data")
    args = parser.parse_args()
    good = args.case == "baik" and not args.expect_failure

    parts = load_boot().Boot(args.boot.read_bytes()).parts
    ramdisk = subprocess.run(["zstd", "-dqc"], input=parts[RAMDISK], check=True,
                             stdout=subprocess.PIPE).stdout
    names = [f"{x}.ko" for x in DRIVERS]
    listing = read_newc(ramdisk, "x666/modules.load").decode()
    read_newc(ramdisk, "x666/tulis")
    extra = newc([*((f"x666/{x}", 0o100644, (args.drivers / x).read_bytes()) for x in names),
                  ("x666/modules.load", 0o100644, "\n".join([*names, listing]).encode()),
                  *([("init", 0o100755, args.init.read_bytes())] if args.init else []),
                  ("system/bin/init", 0o100755, args.end.read_bytes())])
    layout = PARTITIONS if args.case != "tanpa-expdb" else (*PARTITIONS[:3], "lain", "misc")
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "Image").write_bytes(gzip.decompress(parts[KERNEL]))
        (tmp / "initrd").write_bytes(ramdisk.ljust(-(-len(ramdisk) // 512) * 512, b"\0") + extra)
        disk = tmp / "disk.img"
        make_disk(disk, tmp, layout)
        before = hashlib.sha256(disk.read_bytes()).hexdigest()
        drive = f"file={disk}"
        if args.case == "hilang":
            rule = tmp / "hilang.conf"
            rule.write_text(f'[inject-error]\nevent = "none"\niotype = "write"\n'
                            f'sector = "{BAD}"\nerrno = "5"\n')
            drive = f"file.driver=blkdebug,file.config={rule},file.image.filename={disk}"
        append = f"console=ttyAMA0 loglevel=7 panic=-1 kvm-arm.mode=none {RAMOOPS}"
        command = [*(x for x in QEMU if x != "-no-reboot"), "-M", MACHINE, "-serial", "stdio",
                   *place_like_lk(tmp, tmp / "Image", tmp / "initrd", make_dtb(tmp), append),
                   "-device", "sdhci-pci", "-device", "sd-card,drive=emmc",
                   "-drive", f"if=none,id=emmc,format=raw,werror=report,{drive}"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as vm:
            timer = threading.Timer(280, vm.kill)
            timer.start()
            text = b""
            for line in vm.stdout:
                text += line
                if b"reboot: Restarting system" in line:
                    vm.kill()
            timer.cancel()
        changed = hashlib.sha256(disk.read_bytes()).hexdigest() != before
    text = text.decode(errors="replace")
    args.log.write_text(text)

    first, again, second = text.partition("Booting Linux on physical CPU")[2].partition(
        "Booting Linux on physical CPU")
    result = re.search(r"x666-init: uji tulis eMMC (-?\d+)", first)
    print("hasil", result and result[1])
    wrong = ["KASAN tidak aktif"] if kasan_missing(text) else []
    if not result or (result[1] == "0") != good:
        wrong.append("hasil uji tulis salah")
    if good:
        if changed:
            wrong.append("isi disk tidak dikembalikan")
        if again or "reboot: Restarting system" not in first:
            wrong.append("init Android tidak berjalan sampai selesai")
        for line in first.splitlines():
            failed = re.search(r"x666-init: gagal (\S+)", line)
            if failed and failed[1] not in HARDWARE or TROUBLE.search(line):
                wrong.append(line.strip())
    else:
        if "sysrq triggered crash" not in first:
            wrong.append("log tidak disimpan lewat crash")
        if "uji tulis sudah gagal, ke fastboot" not in second or \
                "with command 'bootloader'" not in second:
            wrong.append("boot kedua tidak ke fastboot")
    for line in wrong:
        print("MASALAH", line)
    print("GAGAL" if wrong else "LULUS")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
