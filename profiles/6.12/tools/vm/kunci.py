#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Jalankan kunci.sh dari image -recovery di QEMU dengan disk buatan.

Disk berisi super dengan dua partisi logis, metadata dengan kunci terbungkus
dan userdata terenkripsi. Driver TEE dijalankan utuh, hanya jawaban panggilan SMC
yang ditiru. Dengan --vendor, daemon TEE bawaan ikut dijalankan. Uji ini memeriksa
skrip, driver, device-mapper dan jaminan disk tidak berubah. Jawaban TEE asli
hanya bisa diuji di HP.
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
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Harus sebelum load, yang membuka jalan ke recovery.py milik tahap image.
from recovery import DISK, DRIVERS, PARTITIONS, gpt, read_newc

from load import MACHINE, QEMU, RAMOOPS, TROUBLE, kasan_missing, make_dtb, place_like_lk
from pack import KERNEL, RAMDISK, load_boot, newc

SIZE = (DISK // 512 - 4096) // len(PARTITIONS) * 512
# Versi yang ditulis ke build.prop dan dipakai saat kunci dibuat.
PATCH = 202512
CASES = {
    "benar": ("KUNCI BENAR", "superblock f2fs terbaca"),
    "patch": ("KUNCI GAGAL", "gagal: begin, Keymaster menjawab -62"),
    "rusak": ("KUNCI GAGAL", "gagal: finish, Keymaster menjawab -"),
    "data": ("KUNCI GAGAL", "gagal: superblock f2fs tidak ditemukan"),
}


def ext4(path, size, files):
    """Buat ext4 berisi berkas {nama: isi}."""
    root = path.with_suffix(".d")
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
        (root / name).chmod(0o755)
    subprocess.run(["mkfs.ext4", "-q", "-d", root, path, str(size // 1024)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return path.read_bytes()


def super_image(images):
    """Metadata partisi logis versi 10 diikuti isi setiap partisi."""
    start, parts, extents, body = 2048, b"", b"", b""
    for name, data in images.items():
        # Seperti di HP, satu partisi bisa terbagi. Potongan terakhir ditaruh lebih dulu.
        half = len(data) // 8192 * 4096
        parts += struct.pack("<36s4I", name.encode(), 1, len(extents) // 24, 2, 0)
        at = start + len(body) // 512
        rest = len(data) - half
        extents += struct.pack("<QIQI", half // 512, 0, at + rest // 512, 0)
        extents += struct.pack("<QIQI", rest // 512, 0, at, 0)
        body += data[half:] + data[:half]
    tables = parts + extents
    header = struct.pack("<I2HI32sI32s", 0x414c5030, 10, 0, 128, bytes(32), len(tables),
                         hashlib.sha256(tables).digest())
    count = len(images)
    header += struct.pack("<12I", 0, count, 52, len(parts), 2 * count, 24, len(tables), 0, 48,
                          len(tables), 0, 64)
    geometry = struct.pack("<2I32s3I", 0x616c4467, 52, bytes(32), 65536, 2, 4096)
    image = bytes(4096) + geometry.ljust(4096, b"\0") * 2 + header + tables
    return image.ljust(start * 512, b"\0") + body


def trusted(uuid, kind=3):
    """Header MCLF seperlunya supaya driver TEE menerima berkasnya."""
    return struct.pack("<4s5I16s", b"MCLF", 0x20004, 0, 0, kind, 1, bytes.fromhex(uuid)).ljust(
        9000, b"\0")


def make_disk(path, tmp, case, vendor):
    key, kek, nonce, secret = (os.urandom(x) for x in (64, 32, 12, 16384))
    app_id = hashlib.sha512(b"Android secdiscardable SHA512".ljust(128, b"\0") + secret).digest()
    wrapped = nonce + AESGCM(kek).encrypt(nonce, key, None)
    if case == "rusak":
        wrapped = wrapped[:-1] + bytes([wrapped[-1] ^ 1])
    # Delapan bita awalan keystore2, lalu blob HAL 284 bita seperti di HP.
    blob = struct.pack("<8sI64s32sI180x", b"pKMblob", 1, app_id, kek, PATCH - (case == "patch"))
    place = "vold/metadata_encryption/key/"
    metadata = ext4(tmp / "metadata.img", SIZE // 4096 * 4096, {
        place + "encrypted_key": wrapped, place + "keymaster_key_blob": blob,
        place + "secdiscardable": secret,
        place + "version": b"1"})
    if vendor:
        files = {str(x.relative_to(vendor)): x.read_bytes()
                 for x in [vendor / "bin/mcDriverDaemon", *(vendor / "app/mcRegistry").iterdir()]}
    else:
        registry = "app/mcRegistry/"
        files = {"bin/mcDriverDaemon": b"#!/system/bin/sh\nexec sleep 1000\n",
                 **{f"{registry}{x}.drbin": trusted(x, 1) for x in
                    ("07170000000000000000000000000000", "05120000000000000000000000000000")},
                 registry + "0706000000000000000000000000004d.tlbin":
                     trusted("0706000000000000000000000000004d")}
    files["build.prop"] = b"ro.vendor.build.security_patch=2023-05-05\n"
    system = {"system/build.prop": b"ro.build.version.release=16\n"
              b"ro.build.version.security_patch=2025-12-05\n"}
    content = {"super": super_image({"vendor_a": ext4(tmp / "vendor.img", 20 << 20, files),
                                     "system_a": ext4(tmp / "system.img", 4 << 20, system)}),
               "metadata": metadata}
    plain = bytearray(os.urandom(SIZE // 4096 * 4096))
    struct.pack_into("<I", plain, 1024, 0 if case == "data" else 0xf2f52010)
    content["userdata"] = b"".join(
        Cipher(algorithms.AES(key), modes.XTS(struct.pack("<2Q", at // 4096, 0))).encryptor()
        .update(bytes(plain[at:at + 4096])) for at in range(0, len(plain), 4096))
    with path.open("wb") as out:
        out.write(gpt(DISK // 512))
        for index, name in enumerate(PARTITIONS):
            out.seek(2048 * 512 + index * SIZE)
            out.write(content.get(name, b""))
        out.truncate(DISK)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path, help="image -recovery")
    parser.add_argument("drivers", type=Path, help="hasil vm/modules.sh")
    parser.add_argument("fake", type=Path, help="hasil vm/fake.sh")
    parser.add_argument("case", choices=CASES)
    parser.add_argument("--vendor", type=Path,
                        help="isi partisi vendor stock, untuk memakai daemon TEE bawaan")
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()

    parts = load_boot().Boot(args.boot.read_bytes()).parts
    ramdisk = subprocess.run(["zstd", "-dqc"], input=parts[RAMDISK], check=True,
                             stdout=subprocess.PIPE).stdout
    names = [f"{x}.ko" for x in DRIVERS]
    listing = read_newc(ramdisk, "x666/modules.load").decode().rstrip("\n")
    rc = read_newc(ramdisk, "init.recovery.mt6833.rc") + b"""
service uji-kunci /system/bin/sh /x666/kunci.sh
    seclabel u:r:adbd:s0
    oneshot
    disabled

on property:init.svc.recovery=running
    start uji-kunci
"""
    extra = newc([*((f"x666/{x}", 0o100644, (args.drivers / x).read_bytes()) for x in names),
                  ("x666/mcDrvModule.ko", 0o100644,
                   (args.fake / "tee/mcDrvModule.ko").read_bytes()),
                  ("x666/modules.load", 0o100644,
                   "\n".join([*names, listing, ""]).encode()),
                  ("init.recovery.mt6833.rc", 0o100750, rc)])
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "Image").write_bytes(gzip.decompress(parts[KERNEL]))
        (tmp / "initrd").write_bytes(ramdisk.ljust(-(-len(ramdisk) // 512) * 512, b"\0") + extra)
        disk = tmp / "disk.img"
        make_disk(disk, tmp, args.case, args.vendor)
        before = hashlib.sha256(disk.read_bytes()).hexdigest()
        append = ("console=ttyAMA0 loglevel=7 panic=-1 kvm-arm.mode=none"
                  " androidboot.hardware=mt6833"
                  " androidboot.serialno=VM androidboot.verifiedbootstate=orange"
                  f" androidboot.slot_suffix=_a androidboot.boot_devices=4010000000.pcie {RAMOOPS}")
        dtb = make_dtb(tmp)
        subprocess.run(["fdtput", "-t", "x", dtb, "/mobicore", "interrupts", "0", "53", "1"],
                       check=True)
        command = [*QEMU, "-M", MACHINE, "-serial", "stdio",
                   *place_like_lk(tmp, tmp / "Image", tmp / "initrd", dtb, append),
                   "-device", "virtio-gpu-pci,xres=1080,yres=2408", "-device", "sdhci-pci",
                   "-device", "sd-card,drive=emmc",
                   "-drive", f"if=none,id=emmc,format=raw,file={disk}"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as vm:
            timer = threading.Timer(160, vm.kill)
            timer.start()
            text = b""
            for line in vm.stdout:
                text += line
                if re.search(rb"x666: KUNCI (BENAR|GAGAL)", line):
                    threading.Timer(2, vm.kill).start()
            timer.cancel()
        changed = hashlib.sha256(disk.read_bytes()).hexdigest() != before
    text = text.decode(errors="replace")
    args.log.write_text(text)
    for line in re.findall(r"x666: (.*)", text):
        print(line.strip())
    wrong = ["isi disk berubah"] if changed else []
    wrong += ["KASAN tidak aktif"] if kasan_missing(text) else []
    wrong += [f"tidak ada: {x}" for x in CASES[args.case] if f"x666: {x}" not in text]
    if args.case != "benar" and "KUNCI BENAR" in text:
        wrong.append("kunci yang salah diterima")
    if "CANNOT LINK" in text:
        wrong.append("daemon bawaan tidak bisa dimuat")
    for line in text[text.find("x666: mulai uji kunci"):].splitlines():
        if TROUBLE.search(line) and "x666-init: |" not in line:
            wrong.append(line.strip())
    for line in wrong:
        print("MASALAH", line)
    print("GAGAL" if wrong else "LULUS")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
