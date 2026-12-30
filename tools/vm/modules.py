#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Muat modul konektivitas pada salinan kernel HP di QEMU.

Kernel HP tidak bisa berjalan utuh di mesin virt. Skrip ini membuat salinan
Image yang melewati initcall driver MediaTek, lalu memuat modul, menjalankan
ioctl inisialisasi Android dan membuka semua perangkatnya. Setelah itu batas
uclamp diubah selagi tugas berjalan. Chip tidak ada,
jadi hasilnya hanya membuktikan pemuatan dan jalur gagal.

Bila driver ditanam di kernel (CONFIG_MTK_COMBO_DRV=y), modul stock harus
ditolak dan perangkatnya tetap harus sama dengan log pembanding.

Salinan Image hanya untuk VM. Jangan dipasang di HP.
"""
import argparse
import gzip
import json
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
# Alamat link kernel dan tempat QEMU menaruhnya di RAM
LINK, LOAD = 0xffffff8008080000, 0x40080000
RET0 = bytes.fromhex("00008052c0035fd6")  # mov w0, #0; ret
SKIP = re.compile(r"mediatek/|drivers/(misc|gpu|input|mmc/host|usb|media)/"
                  r"|sound/")
KEEP = re.compile(r"mediatek/(btif|connectivity|conn_md|pm_qos|aee|qos)")
# Berhenti atau jatuh tanpa hardware walau masuk KEEP atau di luar SKIP
SKIP_NAMES = {"BTIF_init", "dvfsrc_opp_init"}
TROUBLE = re.compile(r"\b(WARNING: CPU|BUG:|kernel BUG|Oops|Kernel panic"
                     r"|Unable to handle|list_(add|del) corruption"
                     r"|CFI failure|refcount_t:).*")
# Driver yang gagal probe tidak mencetak WARNING
PROBE = re.compile(r"probe of \S+ failed with error .*")
MODULES = 7
EPERM, EEXIST = 1, 17


def base_name(symbol):
    return re.split(r"[$.]", symbol)[0]


class Kernel:
    def __init__(self, out):
        self.vmlinux = out / "vmlinux"
        self.crc = {}
        for line in (out / "Module.symvers").read_text().splitlines():
            crc, name = line.split()[:2]
            self.crc[name] = int(crc, 16)
        self.symbols, self.initcalls = {}, []
        for line in (out / "System.map").read_text().splitlines():
            address, kind, name = line.split()
            address = int(address, 16)
            if name.startswith("__initcall_") and not re.fullmatch(
                    r"__initcall_(start|end)", name):
                name = re.sub(r"\$[0-9a-f]+", "", name)
                name = re.sub(r"^__initcall_(\d+_\d+_)?", "", name)
                self.initcalls.append(re.sub(
                    r"(early|rootfs|con|sec|[0-7]s?)$", "", name))
            elif not name.endswith(".cfi_jt"):
                self.symbols.setdefault(base_name(name), []).append(
                    (address, kind))

    def functions(self, name):
        return [a for a, kind in self.symbols.get(name, []) if kind in "tT"]

    def sources(self, addresses):
        text = subprocess.run(
            ["llvm-symbolizer", f"--obj={self.vmlinux}", "--functions=none",
             "--inlining=false"], input="\n".join(map(hex, addresses)),
            capture_output=True, text=True, check=True).stdout
        found = text.strip().split("\n\n")
        if len(found) != len(addresses):
            sys.exit("llvm-symbolizer tidak menjawab semua alamat")
        return dict(zip(addresses, found))

    def image(self, path):
        """Tulis Image tanpa initcall driver MediaTek."""
        subprocess.run(["llvm-objcopy", "-O", "binary", "-R", ".note", "-R",
                        ".note.gnu.build-id", "-R", ".comment", "-S",
                        self.vmlinux, path], check=True)
        image = bytearray(path.read_bytes())
        calls = {a: n for n in self.initcalls for a in self.functions(n)}
        sources, skipped = self.sources(sorted(calls)), 0
        for address, name in calls.items():
            source = sources[address]
            if name in SKIP_NAMES or (SKIP.search(source) and
                                      not KEEP.search(source)):
                offset = address - LINK
                image[offset:offset + 8] = RET0
                skipped += 1
        path.write_bytes(image)
        print(f"INFO {skipped} dari {len(calls)} initcall dilewati")


def match_crc(module, kernel):
    """Samakan CRC salinan modul stock. Kembalikan nama yang diubah."""
    with tempfile.TemporaryDirectory() as tmp:
        dump = Path(tmp) / "versions"
        subprocess.run(["llvm-objcopy", "--dump-section",
                        f"__versions={dump}", module, "/dev/null"], check=True)
        versions = dump.read_bytes()
    data, fixed = bytearray(module.read_bytes()), versions
    changed = []
    for at in range(0, len(versions), 64):
        name = versions[at + 8:at + 64].split(b"\0")[0].decode()
        crc = struct.unpack_from("<Q", versions, at)[0]
        if name in kernel.crc and kernel.crc[name] != crc:
            fixed = (fixed[:at] + struct.pack("<Q", kernel.crc[name]) +
                     fixed[at + 8:])
            changed.append(name)
    if data.count(versions) != 1:
        sys.exit(f"{module.name}: __versions tidak unik")
    module.write_bytes(data.replace(versions, fixed))
    return changed


def make_initrd(tmp, name, modules, firmware, kernel, stock):
    root = tmp / name
    (root / "m").mkdir(parents=True)
    subprocess.run(["aarch64-linux-gnu-gcc", "-static", "-O2", "-Wall", "-o",
                    root / "init", HERE / "modules.c"], check=True)
    wanted = ("wmt_drv", "connfem", "fmradio_drv_mt6631", "gps_drv",
              "wmt_chrdev_wifi", "wlan_drv_gen4m", "bt_drv_connac1x")
    for module in wanted:
        found = list(modules.rglob(f"{module}.ko"))
        if len(found) != 1:
            sys.exit(f"{module}.ko harus ada satu di {name}")
        copy = root / "m" / f"{module}.ko"
        subprocess.run(["llvm-strip", "--strip-debug", "-o", copy, found[0]],
                       check=True)
        changed = match_crc(copy, kernel) if stock else []
        if changed:
            print(f"INFO CRC salinan stock {module} disamakan: {changed}")
    if firmware:
        shutil.copytree(firmware, root / "vendor/firmware")
    files = "\n".join(str(p.relative_to(root)) for p in root.rglob("*"))
    archive = subprocess.run(["cpio", "-o", "-H", "newc", "--quiet"], cwd=root,
                             input=files.encode(), stdout=subprocess.PIPE,
                             check=True).stdout
    path = tmp / f"{name}.gz"
    path.write_bytes(gzip.compress(archive, 1))
    return path


QEMU = ["qemu-system-aarch64", "-cpu", "cortex-a76", "-smp", "4", "-m", "2048",
        "-nic", "none", "-display", "none", "-serial", "null",
        "-monitor", "none"]


def make_dtb(tmp):
    """DTB mesin virt ditambah node konektivitas stock."""
    base, dtb = tmp / "virt.dtb", tmp / "consys.dtb"
    subprocess.run(QEMU + ["-M", f"virt,gic-version=3,dumpdtb={base}"],
                   check=True, stderr=subprocess.DEVNULL)
    dts = subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", base],
                         stdout=subprocess.PIPE, text=True, check=True).stdout
    end = dts.rindex("};")
    dts = dts[:end] + (HERE / "consys.dtsi").read_text() + dts[end:]
    subprocess.run(["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", dtb],
                   input=dts, text=True, check=True)
    return dtb


def parse_log(data):
    at, lines = 0, []
    while at + 16 <= len(data):
        stamp, size, text = struct.unpack_from("<QHH", data, at)
        if not 16 <= size <= 4096:
            break
        lines.append(f"[{stamp / 1e9:.6f}] " +
                     data[at + 16:at + 16 + text].decode(errors="replace"))
        at += size
    return "\n".join(lines)


def boot(tmp, name, image, initrd, dtb, log_buf, timeout):
    """Kernel HP tidak punya konsol untuk virt, jadi baca __log_buf di RAM."""
    control, ram = tmp / f"{name}.qmp", tmp / f"{name}.ram"
    process = subprocess.Popen(QEMU + [
        "-M", "virt,gic-version=3", "-no-reboot", "-action", "shutdown=pause",
        "-kernel", image, "-initrd", initrd, "-dtb", dtb, "-append",
        "nokaslr rdinit=/init loglevel=8 printk.devkmsg=on cpuidle.off=1 "
        "nohz=off firmware_class.path=/vendor/firmware",
        "-qmp", f"unix:{control},server=on,wait=off"])
    try:
        link = socket.socket(socket.AF_UNIX)
        for _ in range(100):
            try:
                link.connect(str(control))
                break
            except OSError:
                time.sleep(0.1)
        stream = link.makefile("rw")

        def ask(command, **arguments):
            stream.write(json.dumps({"execute": command,
                                     "arguments": arguments}) + "\n")
            stream.flush()
            while True:
                answer = json.loads(stream.readline())
                if "event" not in answer:
                    return answer.get("return")

        stream.readline()
        ask("qmp_capabilities")
        end = time.time() + timeout
        log = ""
        while time.time() < end:
            state = ask("query-status")["status"]
            ask("pmemsave", val=log_buf - LINK + LOAD, size=2 << 20,
                filename=str(ram))
            log = parse_log(ram.read_bytes())
            if state != "running" or re.search("VMU SELESAI|Rebooting in",
                                               log):
                break
            time.sleep(0.5)
        return log
    finally:
        process.kill()
        process.wait()


def results(log):
    """Hasil selain pemuatan modul, yang dinilai sendiri oleh judge()."""
    return [m[1] for m in re.finditer(r"VMU HASIL (.*)", log)
            if not re.match("muat |ulang ", m[1])]


def judge(log, builtin):
    problems = [m[0] for m in TROUBLE.finditer(log)]
    problems += [m[0] for m in PROBE.finditer(log)]
    if "VMU UCLAMP selesai" not in log:
        problems.append("uji uclamp tidak selesai")
    refused = f"-1 errno {EPERM}"
    first = refused if builtin else "0 errno 0"
    again = refused if builtin else f"-1 errno {EEXIST}"
    for what, want in ("muat", first), ("ulang", again):
        got = re.findall(rf"VMU HASIL {what} \S+ = (.*)", log)
        if got != [want] * MODULES:
            problems.append(f"{what} modul: {got}")
    if "VMU SELESAI" not in log:
        problems.append("VM tidak selesai")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="direktori build kernel HP")
    parser.add_argument("--firmware", type=Path, required=True,
                        help="vendor/firmware dari dump")
    parser.add_argument("--stock", type=Path,
                        help="modul stock dari dump sebagai pembanding")
    parser.add_argument("--reference", type=Path,
                        help="log putaran stock pada kernel tanpa driver")
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--log", type=Path, help="simpan log di luar repo")
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    config = (args.out / ".config").read_text()
    builtin = "\nCONFIG_MTK_COMBO_DRV=y\n" in config
    if builtin and not (args.stock and args.reference):
        parser.error("driver ditanam: butuh --stock dan --reference")

    kernel = Kernel(args.out)
    log_buf = kernel.symbols["__log_buf"][0][0]
    failed = False
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        image, dtb = tmp / "Image", make_dtb(tmp)
        kernel.image(image)
        # Driver yang ditanam diuji dengan modul stock di sampingnya
        sets = {"port": make_initrd(tmp, "port",
                                    args.stock if builtin else args.out,
                                    args.firmware, kernel, builtin)}
        if args.stock and not builtin:
            sets["stock"] = make_initrd(tmp, "stock", args.stock,
                                        args.firmware, kernel, True)
        # Paling banyak dua VM sekaligus
        with ThreadPoolExecutor(2) as pool:
            jobs = [(f"{kind}-{i}", pool.submit(
                boot, tmp, f"{kind}-{i}", image, initrd, dtb, log_buf,
                args.timeout)) for i in range(args.runs)
                for kind, initrd in sets.items()]
            logs = {job: future.result() for job, future in jobs}

    want = results(args.reference.read_text() if args.reference else
                   logs.get("stock-0", logs["port-0"]))
    for line in results(logs["port-0"]):
        print("HASIL", line)
    for job, log in logs.items():
        problems = judge(log, builtin)
        if results(log) != want:
            problems.append("hasil berbeda dari " +
                            ("stock" if args.stock else "putaran pertama"))
        if not want:
            problems.append("tidak ada hasil pembanding")
        for problem in problems:
            print(f"MASALAH {job}: {problem[:160]}")
        print(f"{job}: {'GAGAL' if problems else 'LULUS'}")
        failed |= bool(problems) and job.startswith("port")
        if args.log:
            (args.log / f"{job}.log").write_text(log)
    print("GAGAL" if failed else "LULUS")
    return failed


if __name__ == "__main__":
    sys.exit(main())
