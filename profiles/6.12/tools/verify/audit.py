#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Audit boot image 6.12 X666 terhadap kernel dari build yang sama.

Modul dibaca kembali dari ramdisk di dalam image, bukan dari direktori build.
Pemeriksaan: rilis dan vermagic, simbol dan CRC, urutan muat, config kernel,
bagian stock yang harus tetap, serta DTB.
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
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "image"))
import recovery  # noqa: E402
from pack import DTB, KERNEL, RAMDISK, load_boot  # noqa: E402

NEEDED = ("MODVERSIONS", "CFI_CLANG", "SHADOW_CALL_STACK", "PSTORE_CONSOLE",
          "ANDROID_BINDER_IPC", "F2FS_FS", "EROFS_FS", "EXFAT_FS", "DM_VERITY", "RD_ZSTD")
FORBIDDEN = ("KASAN_GENERIC", "PROVE_LOCKING", "MODULE_FORCE_LOAD", "MODULE_SIG_FORCE")


def cpio(data):
    """Isi semua arsip newc yang berurutan. Berkas terakhir menang."""
    files, at = {}, 0
    while at + 110 <= len(data):
        if data[at:at + 6] != b"070701":
            at += 4
            continue
        fields = [int(data[at + i:at + i + 8], 16) for i in range(6, 110, 8)]
        name = data[at + 110:at + 110 + fields[11] - 1].decode()
        start = (at + 110 + fields[11] + 3) & ~3
        if name != "TRAILER!!!":
            files[name] = (fields[1], data[start:start + fields[6]])
        at = (start + fields[6] + 3) & ~3
    return files


def symvers(path):
    """Baris (simbol, CRC, modul). Dua modul bisa mengekspor nama yang sama."""
    for line in path.read_text().splitlines():
        crc, name, owner = line.split("\t")[:3]
        yield name, int(crc, 16), Path(owner).name.replace("-", "_") + ".ko"


def run(*command):
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout


def inspect(path):
    """Kebutuhan simbol, ekspor, CRC dan info satu modul."""
    needs, gives = set(), set()
    for row in run("llvm-nm", "-f", "posix", path).splitlines():
        name, kind = row.split()[:2]
        if kind in "Uw":
            needs.add(name)
        elif name.startswith("__ksymtab_"):
            gives.add(name.removeprefix("__ksymtab_"))
    with tempfile.NamedTemporaryFile() as dump:
        run("llvm-objcopy", "--dump-section", f"__versions={dump.name}", path, "/dev/null")
        data = Path(dump.name).read_bytes()
    crcs = {data[i + 8:i + 64].split(b"\0")[0].decode(): struct.unpack_from("<Q", data, i)[0]
            for i in range(0, len(data), 64)}
    info = {}
    for row in run("modinfo", "-0", path).split("\0"):
        key, _, value = row.partition("=")
        info.setdefault(key, []).append(value.strip())
    return needs, gives, crcs, info


class Report:
    def __init__(self):
        self.bad = 0

    def check(self, what, problems):
        problems = list(problems)
        print(f"{'GAGAL' if problems else 'LULUS'} {what}")
        for row in problems[:20]:
            print("   ", row)
        self.bad += bool(problems)


def check_extra(path, packed, release, have, strict=False):
    """Modul di luar daftar muat. kernelsu.ko memakai simbol yang tidak diekspor,
    jadi tanpa strict hanya CRC yang ada diperiksa."""
    if not packed or packed[1] != path.read_bytes():
        return ["berbeda dari hasil build"]
    needs, _, crcs, info = inspect(path)
    wrong = [f"CRC {n}" for n, c in crcs.items() if n in have and have[n][1] != c]
    if strict:
        wrong += [f"tidak diekspor {n}" for n in sorted(needs) if n not in crcs or n not in have]
    if info.get("vermagic", [""])[0].split()[0] != release:
        wrong.append(f"vermagic {info.get('vermagic')}")
    return wrong


def audit(args, path, report):
    image_name = path.name
    kernel_out = args.lab / "kernel"
    release = (kernel_out / "include/config/kernel.release").read_text().strip()
    repack = load_boot()
    data = path.read_bytes()
    boot = repack.Boot(data)
    image = gzip.decompress(boot.parts[KERNEL])
    report.check("kernel di image sama dengan hasil build",
                 [] if image == (kernel_out / "arch/arm64/boot/Image").read_bytes()
                 else ["Image berbeda"])
    report.check(f"rilis {release}", [] if f"Linux version {release} ".encode() in image
                 else ["rilis berbeda"])
    at = image.find(b"IKCFG_ST")
    config = zlib.decompressobj(31).decompress(image[at + 8:]).decode() if at >= 0 else ""
    enabled = set(re.findall(r"^CONFIG_(\w+)=y$", config, re.M))
    report.check("config kernel", [f"{x} mati" for x in NEEDED if x not in enabled] +
                 [f"{x} aktif" for x in FORBIDDEN if x in enabled])

    stock_path = os.environ.get("STOCK_BOOT")
    if stock_path:
        stock = repack.Boot(Path(stock_path).read_bytes())
        sizes = {*range(8, 12), *range(16, 20), *range(1648, 1652),
                 *range(repack.ID, repack.ID + 20)}
        wrong = [f"header bita {i}" for i, (a, b) in enumerate(zip(stock.header, boot.header))
                 if a != b and i not in sizes]
        stock_files = cpio(gzip.decompress(stock.parts[RAMDISK]))
    else:
        wrong, stock_files = ["STOCK_BOOT belum diisi"], {}
    raw = subprocess.run(["zstd", "-dc"], input=boot.parts[RAMDISK], check=True,
                         stdout=subprocess.PIPE).stdout
    files = cpio(raw)
    if "x666/recovery" in files and stock_path:
        # Hanya perubahan untuk uji recovery yang boleh ada, dengan isi yang sama.
        firmware = Path(os.environ["STOCK_TOUCH_FW"]).read_bytes()
        tests = [(args.image / x).read_bytes() for x in ("uji-gpu", "uji-kunci")]
        changed = recovery.entries(gzip.decompress(stock.parts[RAMDISK]), firmware, *tests)
        stock_files.update((name, (mode, data)) for name, mode, data in changed)
    wrong += [f"berkas stock berubah: {n}" for n, v in stock_files.items()
              if n != "init" and files.get(n) != v]
    wrong += [f"berkas tambahan: {n}" for n in files
              if n not in stock_files and not n.startswith("x666")]
    report.check("bagian stock di header dan ramdisk tetap", wrong)
    report.check("ID header", [] if boot.header[repack.ID:repack.ID + 20] == boot.digest()
                 else ["ID tidak cocok"])
    dtb = boot.parts[DTB][64:]
    report.check("DTB", [] if dtb.rstrip(b"\0") ==
                 (args.image / "dt/x666.dtb").read_bytes().rstrip(b"\0") else ["DTB berbeda"])
    # Tanpa ini data scheduler MediaTek tidak punya tempat dan modulnya menolak dimuat.
    report.check("ruang data scheduler", [] if b"android_arch_task_struct_size=512 " in dtb
                 else ["bootargs tidak meminta ruang task_struct"])
    # Label SELinux vendor ditentukan oleh jalur sysfs, jadi oleh nama node ini.
    report.check("nama node getar", [] if b"\0\0\0\x01regulator_vibrator\0" in dtb
                 else ["regulator_vibrator tidak ada"])

    load = files["x666/modules.load"][1].decode().split()
    packed = {n.removeprefix("x666/") for n in files if n.endswith(".ko")}
    kernelsu = files.get("x666/kernelsu.ko")
    packed.discard("kernelsu.ko")
    ram = files.get("x666/x666_ram.ko")
    packed.discard("x666_ram.ko")
    report.check("daftar muat", [f"{n} tidak ada" for n in load if n not in packed] +
                 [f"{n} tidak dimuat" for n in packed if n not in load] +
                 ([] if len(set(load)) == len(load) else ["ada modul ganda"]))
    with tempfile.TemporaryDirectory(dir=args.image) as tmp:
        for name in packed:
            (Path(tmp) / name).write_bytes(files[f"x666/{name}"][1])
        with ThreadPoolExecutor() as pool:
            found = dict(zip(load, pool.map(inspect, [Path(tmp) / n for n in load])))

    built = {}
    for path in (*(args.lab / "obj").rglob("Module.symvers"), kernel_out / "Module.symvers"):
        for name, crc, owner in symvers(path):
            built.setdefault((name, owner), crc)
    magic, missing, crc_bad, signed = [], [], [], []
    have = {n: ("vmlinux", c) for n, c, _ in symvers(kernel_out / "vmlinux.symvers")}
    have_kernel = dict(have)
    imports = 0
    for name in load:
        needs, gives, crcs, info = found[name]
        if info.get("vermagic", [""])[0].split()[0] != release:
            magic.append(f"{name}: {info.get('vermagic')}")
        for symbol in sorted(needs):
            imports += 1
            if symbol not in have:
                missing.append(f"{name}: {symbol}")
            elif crcs.get(symbol) != have[symbol][1]:
                crc_bad.append(f"{name}: {symbol} dari {have[symbol][0]}")
        for symbol in gives:
            if symbol in have:
                signed.append(f"{name}: {symbol} juga ada di {have[symbol][0]}")
            have[symbol] = (name, built.get((symbol, name.replace("-", "_"))))
    if kernelsu or "-ksu" in path.name:
        report.check("KernelSU", check_extra(
            args.image / "ksu/kernelsu.ko", kernelsu, release, have_kernel))
    if ram:
        report.check("penahan tulisan eMMC", check_extra(
            args.image / "ram/x666_ram.ko", ram, release, have_kernel, True))
    report.check("mode uji sesuai nama image", []
                 if ("x666/probe" in files) == image_name.endswith(("-probe.img", "-recovery.img", "-ram.img"))
                 and ("x666/recovery" in files) == image_name.endswith("-recovery.img")
                 and ("x666/ram" in files) == bool(ram) == image_name.endswith("-ram.img")
                 else ["penanda uji salah"])
    report.check("vermagic modul", magic)
    report.check(f"simbol tersedia saat modul dimuat ({imports} impor)", missing)
    report.check("CRC simbol sama", crc_bad)
    report.check("tidak ada ekspor ganda", signed)
    # modpost memilih salah satu bila driver asli dan tiruannya sama-sama dibangun.
    owners = {}
    for symbol, owner in built:
        owners.setdefault(symbol, set()).add(owner)
    report.check("tidak ada driver tiruan yang menggantikan driver asli", sorted(
        f"{name}: {symbol} juga ada di {' '.join(sorted(owners[symbol] - {own}))}"
        for name in load if re.search("dummy|stub", name)
        for own in [name.replace("-", "_")]
        for symbol in found[name][1] if len(owners.get(symbol, ())) > 1))
    report.check("lisensi modul", [f"{n}: {found[n][3].get('license')}" for n in load
                                   if "GPL" not in " ".join(found[n][3].get("license", []))])
    print(f"{len(load)} modul, {image_name} {hashlib.sha256(data).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("image", type=Path, help="direktori hasil tahap image")
    args = parser.parse_args()
    images = sorted(args.image.glob("boot-*.img"))
    if not images:
        sys.exit("Jalankan tahap image dahulu")
    report = Report()
    for path in images:
        print(f"== {path.name}")
        audit(args, path, report)
    sys.exit(bool(report.bad))


if __name__ == "__main__":
    main()
