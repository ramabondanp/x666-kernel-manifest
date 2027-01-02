# SPDX-License-Identifier: GPL-2.0-only
"""Siapkan recovery stock di ramdisk boot untuk uji hardware.

adb dibuka sebagai root dan semua domain SELinux dibuat permisif. Perubahan ini
hanya boleh ada di image uji, yang mengunci semua partisi sebelum recovery jalan.
"""
import struct
import sys
from pathlib import Path

FILES = ("prop.default", "init.recovery.mt6833.rc", "system/etc/init/hw/init.rc", "sepolicy")
# Lama uji sebelum log disimpan lewat crash.
SECONDS = 360


def read_newc(data):
    """Baca arsip cpio newc menjadi {nama: (mode, isi)}."""
    files, at = {}, 0
    while data[at:at + 6] == b"070701":
        fields = [int(data[at + 6 + i * 8:at + 14 + i * 8], 16) for i in range(13)]
        mode, size, length = fields[1], fields[6], fields[11]
        start = -(-(at + 110 + length) // 4) * 4
        name = data[at + 110:at + 109 + length].decode()
        if name == "TRAILER!!!":
            return files
        files[name] = mode, data[start:start + size]
        at = -(-(start + size) // 4) * 4
    sys.exit("Ramdisk stock bukan arsip newc")


def swap(text, *pairs):
    for old, new in pairs:
        if text.count(old) != 1:
            sys.exit(f"Ramdisk stock berbeda, {old!r} tidak ditemukan tepat sekali")
        text = text.replace(old, new)
    return text


def permissive(policy):
    """Isi penuh peta domain permisif di policydb biner."""
    magic, length = struct.unpack_from("<2I", policy)
    at = 8 + length
    version, _, _, _ = struct.unpack_from("<4I", policy, at)
    if magic != 0xf97cff8c or policy[8:at] != b"SE Linux" or version < 23:
        sys.exit("Format sepolicy tidak dikenal")
    at += 16

    def skip(at):
        unit, _, count = struct.unpack_from("<3I", policy, at)
        if unit != 64:
            sys.exit("Format sepolicy tidak dikenal")
        return at + 12 + count * 12

    start = skip(at)
    words = 128
    full = struct.pack("<3I", 64, words * 64, words) + b"".join(
        struct.pack("<IQ", i * 64, 2 ** 64 - 1) for i in range(words))
    return policy[:start] + full + policy[skip(start):]


def entries(ramdisk, firmware, gpu, key):
    """Berkas pengganti untuk ditaruh setelah ramdisk stock."""
    files = read_newc(ramdisk)
    props, usb, rc, policy = (files[name][1] for name in FILES)
    props = swap(props.decode(), ("\nro.secure=1\n", "\nro.secure=0\n"),
                 ("\nro.adb.secure=1\n", "\nro.adb.secure=0\n"),
                 ("\nro.debuggable=0\n", "\nro.debuggable=1\n"))
    # cmode 2 memaksa USB menjadi host, sehingga adb tidak pernah terlihat.
    usb = swap(usb.decode(), ("on fs && property:ro.debuggable=0", "on fs"),
               ("    write /sys/class/udc/musb-hdrc/device/cmode 2\n", ""))
    # Domain su tidak ada di policy build user.
    rc = swap(rc.decode(), ("--root_seclabel=u:r:su:s0", "--root_seclabel=u:r:adbd:s0"))
    changed = (props.encode(), usb.encode(), rc.encode(), permissive(policy))
    return [*((name, files[name][0], data) for name, data in zip(FILES, changed)),
            ("x666/recovery", 0o100644, str(SECONDS).encode()),
            ("x666/laporan.sh", 0o100755, (Path(__file__).parent / "laporan.sh").read_bytes()),
            ("x666/uji-gpu", 0o100755, gpu),
            ("x666/kunci.sh", 0o100755, (Path(__file__).parent / "kunci.sh").read_bytes()),
            ("x666/uji-kunci", 0o100755, key),
            ("lib/firmware", 0o40755, b""),
            ("lib/firmware/hdl_firmware.img", 0o100644, firmware)]
