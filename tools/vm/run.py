#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Boot kernel VM di QEMU dan nilai hasil uji dari init.c.

Hanya untuk Image dengan config VM. Hasilnya tidak membuktikan image HP bisa
boot.
"""
import argparse
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = ["anon_vma", "binder", "bpf array", "swap zram", "zram lz4",
         "ext4", "f2fs", "f2fs opsi data"]
EXFAT_TESTS = ["exfat", "exfat berkas", "exfat rusak"]
MMC_TESTS = ["mmc kartu", "mmc pulih", "mmc beban error"]
MEM_TESTS = ["mem swap", "mem pageout", "mem bersama", "mem balapan",
             "mem beku", "mem swapoff"]
EROFS_TESTS = ["erofs polos", "erofs lz4", "erofs lz4 64K", "erofs tolak"]
EROFS_LAST_TESTS = ["erofs lz4 lama", "erofs tanpa cache", "erofs readahead"]
KSU_TESTS = ["ksu driver", "ksu tolak", "ksu tolak sistem", "ksu izinkan",
             "ksu seccomp"]
POLICY_TESTS = ["selinux muat", "ksu policy", "ksu aturan modul",
                "ksu policy utuh", "ksu aturan ulang", "ksu wrapper fd",
                "ksu su setelah policy", "ksu umount", "ksu selinux asli",
                "ksu selinux hide", "ksu selinux hide mati"]
TROUBLE = re.compile(
    r"\b(BUG|WARNING|Oops|Kernel panic|UBSAN|INFO: task|Unable to handle"
    r"|possible .* deadlock|suspicious RCU|Call trace|bad unlock)\b", re.I)


def judge(log, tests):
    """Kembalikan daftar masalah. Daftar kosong berarti lulus."""
    problems = []
    for name in tests:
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


def make_initrd(tmp, policy=None, loader=None, kernelsu=None):
    """loader menjadi /init, memuat kernelsu, lalu menjalankan uji sebagai init."""
    root = tmp / "root"
    target = "system/bin/init" if loader else "init"
    (root / target).parent.mkdir(parents=True)
    here = Path(__file__).parent
    subprocess.run(["aarch64-linux-gnu-gcc", "-static", "-O2", "-Wall",
                    "-o", root / target, here / "init.c", here / "ksu.c",
                    here / "erofs.c", here / "mmc.c", here / "mem.c"],
                   check=True)
    if policy:
        shutil.copyfile(policy, root / "policy")
    if loader:
        for name in ("dev", "proc", "sys", "x666"):
            (root / name).mkdir()
        shutil.copy(loader, root / "init")
        shutil.copyfile(kernelsu, root / "x666/kernelsu.ko")
    files = "".join(f"{x.relative_to(root)}\n" for x in sorted(root.rglob("*"))).encode()
    archive = tmp / "initrd"
    with archive.open("wb") as out:
        subprocess.run(["cpio", "-o", "-H", "newc", "--quiet"], cwd=root,
                       input=files, stdout=out, check=True)
    return archive


def make_disk(tmp, name):
    disk = tmp / name
    kind = name.split("-")[0]
    with disk.open("wb") as out:
        os.truncate(out.fileno(), 128 << 20)
    subprocess.run([f"mkfs.{kind}", disk], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return disk


def fnv(data):
    value = 0xcbf29ce484222325
    for byte in data:
        value = (value ^ byte) * 0x100000001b3 & 0xffffffffffffffff
    return value


def make_erofs_tree(root):
    """Isi yang sama untuk semua image. Benih tetap agar bisa diulang."""
    rand = random.Random(666)
    words = [bytes(rand.choices(b"abcdefghijklmnop", k=rand.randint(2, 9)))
             for _ in range(500)]

    def text(size):
        out = bytearray()
        while len(out) < size:
            out += rand.choice(words) + b" "
        return bytes(out[:size])

    def mixed(size):
        out = bytearray()
        while len(out) < size:
            part = rand.randint(1, 30000)
            out += rand.choice((text, rand.randbytes, bytes))(part)
        return bytes(out[:size])

    root.mkdir()
    sizes = [0, 1, 100, 4000, 4095, 4096, 4097, 8191, 12345, 65536, 65537,
             200001]
    data = {f"{name}.{size}": make(size)
            for name, make in (("nol", bytes), ("teks", text),
                               ("acak", rand.randbytes), ("campur", mixed))
            for size in sizes}
    data["nol.0"] = b""
    for i in range(150):
        data[f"kecil.{i}"] = mixed(rand.randint(1, 20000))
    data["besar.teks"] = text(1500007)
    data["besar.campur"] = mixed(1500007)
    lines = []
    for name, content in data.items():
        (root / name).write_bytes(content)
        lines.append(f"{name} {len(content)} {fnv(content):x}\n")
    (root / "daftar").write_text("".join(lines))

    many = root / "banyak"
    many.mkdir()
    for i in range(1500):
        (many / f"nama-berkas-ke-{i}").touch()
    (root / "taut").symlink_to("nol.0")
    long = root / "taut-panjang"
    long.symlink_to("t" * 3000)
    os.setxattr(long, "trusted.besar", b"x" * 2000, follow_symlinks=False)
    mode = root / "mode"
    mode.write_bytes(b"mode")
    os.chown(mode, 1000, 3003)
    mode.chmod(0o4751)
    os.setxattr(mode, "security.uji", b"u:object_r:system_file:s0\0")
    os.setxattr(mode, "user.panjang", b"p" * 1500)
    os.utime(mode, (1234567890, 1234567890))


# Disk pertama = vda. Urutannya dipakai erofs.c.
EROFS_IMAGES = [["-Enoinline_data"], ["-zlz4hc,9"],
                ["-zlz4hc,12", "-C65536"], ["-zlz4", "-Elegacy-compress"],
                ["-zlz4hc,9", "-C16384"],
                ["-zlz4hc,9", "-Eztailpacking,fragments"]]


def make_erofs(tmp):
    tree = tmp / "isi"
    make_erofs_tree(tree)
    disks = []
    for i, options in enumerate(EROFS_IMAGES):
        disk = tmp / f"erofs{i}"
        subprocess.run(["mkfs.erofs", "--quiet", "--preserve-mtime", *options,
                        disk, tree], check=True, stdout=subprocess.DEVNULL)
        disks.append(disk)
    return disks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="arch/arm64/boot/Image dengan config VM")
    parser.add_argument("--log", help="simpan log konsol di luar repo")
    parser.add_argument("--ksu", action="store_true",
                        help="hanya uji KernelSU, lihat ksu.config")
    parser.add_argument("--exfat", action="store_true",
                        help="hanya uji exFAT")
    parser.add_argument("--erofs", action="store_true",
                        help="hanya uji EROFS, perlu mkfs.erofs dan root")
    parser.add_argument("--mmc", action="store_true",
                        help="hanya uji kartu SD, lihat mmc.config")
    parser.add_argument("--mem", action="store_true",
                        help="hanya uji pemampatan dan pembekuan aplikasi")
    parser.add_argument("--part", type=int, nargs=2, metavar=("I", "N"),
                        default=(0, 1),
                        help="dengan --exfat atau --erofs: bagian I dari N, mulai dari 0")
    parser.add_argument("--policy",
                        help="dengan --ksu: precompiled_sepolicy dari dump")
    parser.add_argument("--loader", type=Path,
                        help="dengan --ksu dan --module: /init boot image 6.6")
    parser.add_argument("--module", type=Path, help="kernelsu.ko untuk --loader")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    if not 0 <= args.part[0] < args.part[1] <= 15:
        parser.error("bagian tidak valid")
    if bool(args.loader) != bool(args.module) or args.loader and not args.ksu:
        parser.error("--loader dan --module dipakai bersama --ksu")

    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        cmd = ["qemu-system-aarch64", "-M", "virt,gic-version=3",
               "-cpu", "cortex-a76", "-smp", "4", "-m", "512",
               "-nic", "none", "-display", "none", "-monitor", "none",
               "-serial", "stdio", "-no-reboot", "-kernel", args.image,
               "-initrd", str(make_initrd(tmp, args.policy, args.loader, args.module)), "-append",
               "console=ttyAMA0 rdinit=/init panic=-1 loglevel=7" +
               (" -- ksu" if args.ksu else " -- mmc" if args.mmc
                else " -- mem" if args.mem
                else " -- exfat:%d/%d" % tuple(args.part) if args.exfat
                else " -- erofs:%d/%d" % tuple(args.part) if args.erofs
                else "")]
        # virtio-mmio dipasang dari slot terakhir, jadi disk pertama = vda.
        disks = (make_erofs(tmp)[::-1] if args.erofs else
                 [make_disk(tmp, kind) for kind in
                  ("exfat-rusak", "exfat", "f2fs", "ext4")])
        for i, disk in enumerate(disks):
            cmd += ["-drive", f"if=none,format=raw,id=d{i},file={disk}",
                    "-device", f"virtio-blk-device,drive=d{i}"]
        if args.mmc:
            card = tmp / "sd"
            with card.open("wb") as out:
                os.truncate(out.fileno(), 128 << 20)
            cmd += ["-device", "sdhci-pci", "-drive",
                    f"if=none,format=raw,id=sd,file={card}",
                    "-device", "sd-card,drive=sd"]
        try:
            done = subprocess.run(cmd, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL,
                                  timeout=args.timeout)
            raw = done.stdout
        except subprocess.TimeoutExpired as err:
            raw = (err.stdout or b"") + b"\nVM melewati batas waktu\n"
        fsck = None
        if not args.erofs:
            fsck = subprocess.run(["fsck.exfat", "-n", tmp / "exfat"],
                                  stdout=subprocess.PIPE, text=True)
    log = raw.decode(errors="replace").replace("\r", "")
    if args.log:
        Path(args.log).write_text(log)
    for line in log.splitlines():
        if re.search(r"(INIT pid|UJI |KSU |INFO |SELESAI|batas waktu)", line):
            print(line)
    tests = (KSU_TESTS if args.ksu else MMC_TESTS if args.mmc
             else MEM_TESTS if args.mem
             else EXFAT_TESTS if args.exfat
             else EROFS_TESTS * (args.part[0] == 0) +
             EROFS_LAST_TESTS * (args.part[0] == args.part[1] - 1) +
             ["erofs rusak"] if args.erofs else TESTS)
    problems = judge(log, ["pid 1"] + tests +
                     (POLICY_TESTS if args.policy else []))
    if fsck and fsck.returncode:
        problems.append(f"fsck.exfat: {fsck.stdout.strip()}")
    for problem in problems:
        print("MASALAH", problem)
    print("GAGAL" if problems else "LULUS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
