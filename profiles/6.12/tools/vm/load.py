#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Muat semua modul X666 dengan kernel HP di QEMU.

Image GKI bisa berjalan di mesin virt tanpa diubah. Hardware X666 tidak ada,
jadi uji ini hanya memeriksa simbol, CRC, urutan muat dan fungsi init modul.
Sebagian besar driver belum menjalankan probe.
Kernel, DTB dan ramdisk selalu ditaruh di alamat yang dipakai LK X666. Tata
letak bawaan QEMU menaruh ramdisk di atas area ramoops.
EL2 dinyalakan supaya panggilan SMC dijawab "tidak didukung" oleh QEMU.
"""
import argparse
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "image"))
from pack import newc  # noqa: E402

MACHINE = "virt,gic-version=3,virtualization=on"
QEMU = ["qemu-system-aarch64", "-cpu", "cortex-a76", "-smp", "8", "-m", "3072",
        "-nic", "none", "-display", "none", "-monitor", "none", "-no-reboot"]
# Node yang dicari fungsi init modul. Alamat SoC X666 jatuh di jendela PCIe
# mesin virt, yang selalu terbaca nol. Driver TEE tetap terdaftar meskipun
# probe gagal, seperti di HP. atag,boot menyatakan eMMC.
CONSYS = Path(__file__).resolve().parents[4] / "tools/vm/consys.dtsi"
# Alamat log di RAM yang diberikan LK.
RAMOOPS = ("ramoops.mem_address=0x48090000 ramoops.mem_size=0xe0000"
           " ramoops.pmsg_size=0x10000 ramoops.console_size=0x40000")
# KASAN=y menyalakan MTE di QEMU, sehingga KASAN HW Tags yang sudah ada di kernel
# HP ikut memeriksa kernel dan semua modul. HP sendiri tidak punya MTE.
KASAN = os.environ.get("KASAN") == "y"
if KASAN:
    MACHINE += ",mte=on"
    QEMU[QEMU.index("cortex-a76")] = "max,pauth-impdef=on"
    RAMOOPS += " arm64.nomops kasan=on kasan.mode=sync kasan.stacktrace=on"
    RAMOOPS += " kasan_multi_shot"
NODES = """
/ {
	reserved-memory {
		#address-cells = <2>;
		#size-cells = <2>;
		ranges;

		log@48090000 {
			reg = <0 0x48090000 0 0xe0000>;
			no-map;
		};
	};
	mobicore {
		compatible = "trustonic,mobicore";
	};
	mddriver {
		compatible = "mediatek,mddriver";
		mediatek,mdhif-type = <6>;
	};
	dpmaif {
		compatible = "mediatek,dpmaif";
		mediatek,dpmaif-cap = <0x4a>;
	};
	charger {
		compatible = "mediatek,charger";
	};
	btif@1100c000 {
		compatible = "mediatek,btif";
		reg = <0 0x1100c000 0 0x1000 0 0x10217d80 0 0x80 0 0x10217e00 0 0x80>;
		interrupts = <0 0x68 4 0 0x69 4 0 0x6a 4>;
		clocks = <0x8000 0x8000>;
		clock-names = "btifc", "apdmac";
	};
	watchdog@10007000 {
		compatible = "mediatek,mt6589-wdt";
		reg = <0 0x10007000 0 0x1000>;
	};
	timer@10017000 {
		compatible = "mediatek,mt6765-timer";
		reg = <0 0x10017000 0 0x1000>;
		interrupts = <0 0x6b 4>;
	};
	chosen {
		atag,boot = <4 0x41000802 0 1>;
	};
};
"""
# Fungsi init modul ini langsung membaca hardware atau menunggu probe.
HARDWARE = {"scp.ko", "ccci_fsm_scp.ko", "nanohub.ko", "mtk-vow.ko", "mtk-scp-vow.ko",
            "mt6833_dcm.ko", "mtk_perf_common.ko", "cam_qos.ko", "camera_isp.ko"}

RAM = 0x40000000
LK_KERNEL, LK_DTB, LK_RAMDISK, LK_STUB = 0x40080000, 0x47c80000, 0x51100000, 0x60000000

TROUBLE = re.compile(r"WARNING: CPU|BUG:|Oops|Kernel panic|Unable to handle|disagrees about"
                     r"|CFI failure|list_(add|del) corruption|refcount_t:"
                     r"|version magic|sysfs: cannot create duplicate")


def kasan_missing(text):
    """Dengan KASAN=y, hasil bersih hanya berarti bila KASAN benar-benar aktif."""
    return KASAN and "KernelAddressSanitizer initialized (hw-tags, mode=sync" not in text


def make_dtb(tmp):
    base, dtb = tmp / "virt.dtb", tmp / "x666-vm.dtb"
    subprocess.run([*QEMU, "-M", f"{MACHINE},dumpdtb={base}"], check=True,
                   stderr=subprocess.DEVNULL)
    dts = subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", base],
                         stdout=subprocess.PIPE, text=True, check=True).stdout
    subprocess.run(["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", dtb],
                   input=f"{dts}/ {{\n{CONSYS.read_text()}}};\n{NODES}", text=True, check=True)
    return dtb


# Di HP berasal dari bootargs mt6833.dts. Harus diikuti spasi.
TASK_SIZE = "android_arch_task_struct_size=512"


def place_like_lk(tmp, image, initrd, dtb, append):
    """Argumen QEMU dengan alamat muat LK. Stub mengisi x0 lalu lompat ke kernel."""
    size = initrd.stat().st_size
    subprocess.run(["fdtput", "-t", "s", dtb, "/chosen", "bootargs",
                    f"{TASK_SIZE} {append}"], check=True)
    for name, value in (("start", LK_RAMDISK), ("end", LK_RAMDISK + size)):
        subprocess.run(["fdtput", "-t", "x", dtb, "/chosen", f"linux,initrd-{name}",
                        "0", f"{value:x}"], check=True)
    # Header Image membuat QEMU menaruh stub, lalu DTB-nya sendiri, jauh dari kernel.
    stub = tmp / "stub.bin"
    head = struct.pack("<2I3Q", 0x14000010, 0, LK_STUB - RAM, 0x1000, 0).ljust(56, b"\0")
    # ldr x0, =dtb; ldr x4, =kernel; mov x1..x3, xzr; br x4
    stub.write_bytes(head + b"ARM\x64" + bytes(4) + struct.pack(
        "<6I2Q", 0x580000c0, 0x580000e4, 0xaa1f03e1, 0xaa1f03e2, 0xaa1f03e3, 0xd61f0080,
        LK_DTB, LK_KERNEL))
    result = ["-kernel", stub]
    for path, address in ((image, LK_KERNEL), (dtb, LK_DTB), (initrd, LK_RAMDISK)):
        result += ["-device", f"loader,file={path},addr={address:#x},force-raw=on"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Image kernel HP")
    parser.add_argument("init", type=Path)
    parser.add_argument("end", type=Path, help="program uji pengganti init stock")
    parser.add_argument("modules", type=Path)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--kernelsu", type=Path)
    parser.add_argument("--append", default="")
    parser.add_argument("--probe", action="store_true", help="uji mode probe di /init")
    parser.add_argument("--stall", metavar="MODUL", help="dengan --probe: buat satu modul"
                        " macet, lalu pastikan boot berikutnya melewatinya")
    args = parser.parse_args()

    entries = [(name, 0o40755, b"") for name in ("dev", "proc", "sys", "system",
                                                 "system/bin", "x666")]
    entries += [("init", 0o100755, args.init.read_bytes()),
                ("system/bin/init", 0o100755, args.end.read_bytes())]
    entries += [(f"x666/{x.name}", 0o100644, x.read_bytes())
                for x in [*sorted(args.modules.iterdir()), args.kernelsu] if x]
    if args.probe:
        entries.append(("x666/probe", 0o100644, b"uji-vm"))
    if args.stall:
        # Membuka FIFO tanpa penulis tidak pernah selesai.
        name = f"x666/{args.stall}"
        entries = [e for e in entries if e[0] != name] + [(name, 0o10644, b"")]
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        initrd = tmp / "initrd.cpio"
        initrd.write_bytes(newc(entries))
        append = f"console=ttyAMA0 loglevel=7 panic=-1 kvm-arm.mode=none {RAMOOPS} {args.append}"
        dtb = make_dtb(tmp)
        boot = place_like_lk(tmp, args.image, initrd, dtb, append)
        # RAM bertahan saat VM restart. Di HP, LK yang memulihkan log setelah crash.
        qemu = [x for x in QEMU if not args.probe or x != "-no-reboot"]
        with subprocess.Popen([*qemu, "-M", MACHINE, "-serial", "stdio", *boot],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as vm:
            timer = threading.Timer(args.timeout, vm.kill)
            timer.start()
            text, asked = b"", False
            for line in vm.stdout:
                text += line
                if args.probe and b"with command 'bootloader'" in line:
                    asked = True
                    timer.cancel()
                    vm.kill()
            late = not asked if args.probe else not timer.is_alive()
            timer.cancel()
    text = text.decode(errors="replace")
    args.log.write_text(text)
    trouble = kasan_missing(text)
    if trouble:
        print("MASALAH KASAN tidak aktif")
    # Crash yang disengaja di akhir uji bukan masalah.
    text, crash, after = text.partition("sysrq: Trigger a crash")
    after = after.partition("Booting Linux on physical CPU")[2]
    # Ringkasan dan riwayat mengulang baris lama.
    text, after = (re.sub(r".*x666-init: \| .*\n", "", x) for x in (text, after))
    for line in (text + after).splitlines():
        failed = re.search(r"x666-init: gagal (\S+)", line)
        if failed and failed[1] in HARDWARE:
            print("butuh hardware:", failed[1])
        elif failed or TROUBLE.search(line):
            print("MASALAH", line.strip())
            trouble = True
    done = re.findall(r"x666-init: (modul (?:dimuat|gagal) \d+)", text)
    done += re.findall(r"x666-init: (kernelsu -?\d+)", text)
    print(", ".join(done) or "init tidak selesai", "(waktu habis)" if late else "")
    complete = len(done) == 2 + bool(args.kernelsu) and (not args.kernelsu or done[-1] == "kernelsu 0")
    if args.probe and not (crash and re.search(
            r"x666-init: ringkasan.*akhir ringkasan.*uji selesai", text, re.S) and re.search(
            r"x666-init: riwayat.*percobaan berakhir.*with command 'bootloader'", after, re.S)):
        print("MASALAH mode uji tidak meminta fastboot")
        trouble = True
    if args.stall and not re.search(rf"muat {re.escape(args.stall)} .*percobaan 1\b.*"
                                    rf"lewati {re.escape(args.stall)} ", text, re.S):
        print("MASALAH modul yang macet tidak dilewati")
        trouble = True
    if "x666-init: idle dalam ditahan 0" not in text:
        print("MASALAH idle dalam tidak ditahan")
        trouble = True
    passed = complete and not late and not trouble
    print("LULUS" if passed else "GAGAL")
    return not passed


if __name__ == "__main__":
    sys.exit(main())
