#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Jalankan image -recovery di QEMU dengan layar, sentuh dan eMMC tiruan.

Kernel dan ramdisk diambil utuh dari image. Yang ditambahkan hanya driver QEMU
di awal daftar modul. Uji ini membuktikan bahwa loader mengunci partisi, recovery
stock tampil dengan kernel ini, dan menu hapus data tidak mengubah isi disk. Driver layar dan
sentuh X666 tidak ikut diuji.
"""
import argparse
import gzip
import hashlib
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

from load import HARDWARE, MACHINE, QEMU, RAMOOPS, TROUBLE, kasan_missing, make_dtb, place_like_lk

from pack import KERNEL, RAMDISK, load_boot, newc

DRIVERS = ("virtio_pci_legacy_dev", "virtio_pci_modern_dev", "virtio_pci", "virtio_dma_buf",
           "virtio-gpu", "virtio_input", "sdhci-pci")
DISK = 1 << 28
# Partisi yang dicari init dan recovery bawaan ditambah yang berisi data pengguna.
PARTITIONS = ("misc", "metadata", "userdata", "super", "tranfs", "boot_a", "vbmeta_a",
              "vbmeta_system_a", "vbmeta_vendor_a", "proinfo")


def read_newc(archive, name):
    """Isi berkas terakhir bernama itu di arsip cpio."""
    at = archive.rindex(name.encode() + b"\0")
    start = -(-(at + len(name) + 1) // 4) * 4
    return archive[start:start + int(archive[at - 56:at - 48], 16)]


def gpt(sectors, names=PARTITIONS):
    """MBR pelindung dan GPT utama dengan partisi berukuran sama."""
    size = (sectors - 4096) // len(names)
    table = b"".join(struct.pack("<16s16sQQQ72s", bytes([1]) * 16, bytes([i + 2]) * 16,
                                 2048 + i * size, 2047 + (i + 1) * size, 0,
                                 name.encode("utf-16-le")) for i, name in enumerate(names))
    table = table.ljust(128 * 128, b"\0")

    def header(crc):
        return struct.pack("<8s4I4Q16sQ3I", b"EFI PART", 0x10000, 92, crc, 0, 1, sectors - 1,
                           34, sectors - 34, bytes([9]) * 16, 2, 128, 128, zlib.crc32(table))

    mbr = bytes(446) + struct.pack("<4B4B2I", 0, 0, 2, 0, 0xee, 255, 255, 255, 1, sectors - 1)
    return (mbr.ljust(510, b"\0") + b"\x55\xaa" +
            header(zlib.crc32(header(0))).ljust(512, b"\0") + table)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path, help="image -recovery")
    parser.add_argument("drivers", type=Path, help="hasil vm/modules.sh")
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--screen", type=Path, required=True, help="tangkapan layar PPM")
    parser.add_argument("--normal", action="store_true",
                        help="boot biasa, pastikan HP diminta pindah ke recovery")
    parser.add_argument("--finished", action="store_true",
                        help="dengan --normal: uji sudah selesai, pastikan HP ke fastboot")
    parser.add_argument("--leave", action="store_true",
                        help="keluar lewat menu restart, pastikan log tetap disimpan")
    parser.add_argument("--replace", action="append", default=[], metavar="NAMA=BERKAS",
                        help="ganti berkas ramdisk untuk mencoba perubahan tanpa mengemas ulang")
    parser.add_argument("--seconds", type=int, default=60, help="lama uji di loader")
    parser.add_argument("--keep", type=int, default=160, help="batas waktu dalam detik")
    args = parser.parse_args()

    parts = load_boot().Boot(args.boot.read_bytes()).parts
    ramdisk = subprocess.run(["zstd", "-dqc"], input=parts[RAMDISK], check=True,
                             stdout=subprocess.PIPE).stdout
    names = [f"{x}.ko" for x in DRIVERS]
    listing = read_newc(ramdisk, "x666/modules.load").decode()
    extra = newc([*((f"x666/{x}", 0o100644, (args.drivers / x).read_bytes()) for x in names),
                  ("x666/modules.load", 0o100644,
                   ("\n".join(names) + "\n" + listing).encode()),
                  ("x666/recovery", 0o100644, str(args.seconds).encode()),
                  *((x.split("=")[0], 0o100755, Path(x.split("=")[1]).read_bytes())
                    for x in args.replace)])
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "Image").write_bytes(gzip.decompress(parts[KERNEL]))
        (tmp / "initrd").write_bytes(ramdisk.ljust(-(-len(ramdisk) // 512) * 512, b"\0") + extra)
        disk = tmp / "disk.img"
        with disk.open("wb") as out:
            out.write(gpt(DISK // 512))
            out.truncate(DISK)
        before = hashlib.sha256(disk.read_bytes()).hexdigest()
        append = ("console=ttyAMA0 loglevel=7 panic=-1 kvm-arm.mode=none androidboot.hardware=mt6833"
                  f" androidboot.serialno=VM androidboot.verifiedbootstate=orange"
                  f" androidboot.slot_suffix=_a androidboot.boot_devices=4010000000.pcie {RAMOOPS}")
        if args.normal:
            append += " androidboot.force_normal_boot=1"
        monitor = tmp / "monitor"
        asked = False
        command = [x for x in QEMU if x != "-no-reboot"]
        command[command.index("-monitor") + 1] = f"unix:{monitor},server,nowait"
        command += ["-M", MACHINE, "-serial", "stdio",
                    *place_like_lk(tmp, tmp / "Image", tmp / "initrd", make_dtb(tmp), append),
                    "-device", "virtio-gpu-pci,xres=1080,yres=2408", "-device",
                    "virtio-keyboard-pci", "-device", "sdhci-pci",
                    "-device", "sd-card,drive=emmc",
                    "-drive", f"if=none,id=emmc,format=raw,file={disk}"]
        if args.finished:
            mark = b"x666-probe " + read_newc(ramdisk, "x666/probe") + b" selesai\n"
            # Area pmsg diikuti 4 KB ftrace. Kepalanya: tanda, awal dan ukuran isi.
            (tmp / "pmsg").write_bytes(struct.pack("<3I", 0x43474244, len(mark), len(mark)) + mark)
            command += ["-device", f"loader,file={tmp / 'pmsg'},addr=0x4815f000,force-raw=on"]
        # Laporan pertama harus sudah tercatat sebelum keluar lewat menu.
        ready = (b"x666-init: akhir ringkasan" if args.leave else
                 b"x666-init: recovery berjalan 30")
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as vm:
            def capture():
                """Foto menu, pilih hapus data dan setujui, lalu foto hasilnya."""
                with socket.socket(socket.AF_UNIX) as link:
                    link.connect(str(monitor))
                    wipe = (*["sendkey down"] * 4, "sendkey ret", "", "",
                            "sendkey down", "sendkey ret", "", "", "",
                            f"screendump {args.screen.with_suffix('.wipe.ppm')}", "")
                    # Pilihan pertama di menu adalah restart.
                    for step in (f"screendump {args.screen}",
                                 *(("sendkey ret",) if args.leave else wipe)):
                        link.sendall(f"{step}\n".encode())
                        time.sleep(1)

            timer = threading.Timer(args.keep, vm.kill)
            timer.start()
            text = b""
            for line in vm.stdout:
                text += line
                if ready in line and b"| " not in line:
                    threading.Timer(3 if args.leave else 10, capture).start()
                if b"with command 'recovery'" in line or b"with command 'bootloader'" in line:
                    asked = True
                    timer.cancel()
                    vm.kill()
        changed = hashlib.sha256(disk.read_bytes()).hexdigest() != before
    text = text.decode(errors="replace")
    args.log.write_text(text)
    wrong = [] if asked else ["restart yang diharapkan tidak diminta"]
    wrong += ["KASAN tidak aktif"] if kasan_missing(text) else []
    asked = re.findall("with command '(.*?)'", text)
    saved = "sysrq: Trigger a crash" in text
    # Crash yang disengaja di akhir uji bukan masalah. Ringkasan mengulang baris lama.
    text = re.sub(r"sysrq: Trigger a crash.*?Booting Linux on physical CPU", "", text, flags=re.S)
    text = re.sub(r".*x666-init: \| .*\n", "", text)
    if changed:
        wrong.append("isi disk berubah")
    if args.normal:
        if asked != ["bootloader" if args.finished else "recovery"]:
            wrong.append(f"boot biasa salah tujuan: {asked}")
    else:
        if asked != ["bootloader"]:
            wrong.append("uji tidak berakhir di fastboot")
        if not re.search(r"x666-init: partisi dikunci 11", text):
            wrong.append("partisi tidak dikunci")
        if "sys.usb.config=adb)" not in text:
            wrong.append("recovery tidak sampai menyalakan adb")
        if not saved:
            wrong.append("log tidak disimpan di akhir uji")
        if "x666-init: akhir ringkasan" not in text:
            wrong.append("laporan keadaan tidak dicatat")
        if args.leave:
            if "Received sys.powerctl=" not in text:
                wrong.append("menu restart tidak sempat dicoba")
        elif "-- Wiping data..." not in text:
            wrong.append("menu hapus data tidak sempat dicoba")
        if re.search(r"Service 'recovery'.*(exited|received signal)", text):
            wrong.append("recovery berhenti")
    for line in text.splitlines():
        failed = re.search(r"x666-init: gagal (\S+)", line)
        if failed and failed[1] not in HARDWARE or TROUBLE.search(line):
            wrong.append(line.strip())
    for line in wrong:
        print("MASALAH", line)
    print("GAGAL" if wrong else "LULUS")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
