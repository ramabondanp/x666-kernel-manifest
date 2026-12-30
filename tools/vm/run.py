#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Boot kernel VM di QEMU dan nilai hasil uji dari init.c.

Hanya untuk Image dengan config VM. Hasilnya tidak membuktikan image HP bisa
boot.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = ["pid 1", "anon_vma", "binder", "bpf array", "swap zram", "ext4",
         "f2fs", "f2fs opsi data"]
TROUBLE = re.compile(
    r"\b(BUG|WARNING|Oops|Kernel panic|UBSAN|INFO: task|Unable to handle"
    r"|possible .* deadlock|suspicious RCU|Call trace|bad unlock)\b", re.I)


def judge(log):
    """Kembalikan daftar masalah. Daftar kosong berarti lulus."""
    problems = []
    for name in TESTS:
        found = re.search(rf"UJI {re.escape(name)}: (\w+)", log)
        if not found:
            problems.append(f"{name}: tidak dijalankan")
        elif found[1] != "LULUS":
            problems.append(f"{name}: gagal")
    if "SELESAI gagal=0" not in log:
        problems.append("init tidak selesai dengan bersih")
    problems += [f"log: {line.strip()}" for line in log.splitlines()
                 if TROUBLE.search(line)]
    return problems


def make_initrd(tmp):
    root = tmp / "root"
    root.mkdir()
    subprocess.run(["aarch64-linux-gnu-gcc", "-static", "-O2", "-Wall",
                    "-o", root / "init", Path(__file__).with_name("init.c")],
                   check=True)
    archive = tmp / "initrd"
    with archive.open("wb") as out:
        subprocess.run(["cpio", "-o", "-H", "newc", "--quiet"], cwd=root,
                       input=b"init\n", stdout=out, check=True)
    return archive


def make_disk(tmp, kind):
    disk = tmp / kind
    with disk.open("wb") as out:
        os.truncate(out.fileno(), 128 << 20)
    subprocess.run([f"mkfs.{kind}", "-q", disk], check=True,
                   stdout=subprocess.DEVNULL)
    return disk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="arch/arm64/boot/Image dengan config VM")
    parser.add_argument("--log", help="simpan log konsol di luar repo")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        cmd = ["qemu-system-aarch64", "-M", "virt,gic-version=3",
               "-cpu", "cortex-a76", "-smp", "4", "-m", "512",
               "-nic", "none", "-display", "none", "-monitor", "none",
               "-serial", "stdio", "-no-reboot", "-kernel", args.image,
               "-initrd", str(make_initrd(tmp)), "-append",
               "console=ttyAMA0 rdinit=/init panic=-1 loglevel=7"]
        # virtio-mmio dipasang dari slot terakhir, jadi disk pertama = vda.
        for i, kind in enumerate(("f2fs", "ext4")):
            cmd += ["-drive", f"if=none,format=raw,id=d{i},"
                              f"file={make_disk(tmp, kind)}",
                    "-device", f"virtio-blk-device,drive=d{i}"]
        try:
            done = subprocess.run(cmd, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL,
                                  timeout=args.timeout)
            raw = done.stdout
        except subprocess.TimeoutExpired as err:
            raw = (err.stdout or b"") + b"\nVM melewati batas waktu\n"
    log = raw.decode(errors="replace").replace("\r", "")
    if args.log:
        Path(args.log).write_text(log)
    for line in log.splitlines():
        if re.search(r"(INIT pid|UJI |INFO psw|SELESAI|batas waktu)", line):
            print(line)
    problems = judge(log)
    for problem in problems:
        print("MASALAH", problem)
    print("GAGAL" if problems else "LULUS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
