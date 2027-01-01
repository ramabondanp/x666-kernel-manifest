#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Muat semua modul X666 dengan kernel HP di QEMU.

Image GKI bisa berjalan di mesin virt tanpa diubah. Hardware X666 tidak ada,
jadi uji ini hanya memeriksa simbol, CRC, urutan muat dan fungsi init modul.
Sebagian besar driver belum menjalankan probe.
EL2 dinyalakan supaya panggilan SMC dijawab "tidak didukung" oleh QEMU.
"""
import argparse
import re
import subprocess
import sys
import tempfile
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
NODES = """
/ {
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
            "mt6833_dcm.ko", "mtk_perf_common.ko"}

TROUBLE = re.compile(r"WARNING: CPU|BUG:|Oops|Kernel panic|Unable to handle|disagrees about"
                     r"|CFI failure|list_(add|del) corruption|refcount_t:"
                     r"|version magic|sysfs: cannot create duplicate")


def make_dtb(tmp):
    base, dtb = tmp / "virt.dtb", tmp / "x666-vm.dtb"
    subprocess.run([*QEMU, "-M", f"{MACHINE},dumpdtb={base}"], check=True,
                   stderr=subprocess.DEVNULL)
    dts = subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", base],
                         stdout=subprocess.PIPE, text=True, check=True).stdout
    subprocess.run(["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", dtb],
                   input=f"{dts}/ {{\n{CONSYS.read_text()}}};\n{NODES}", text=True, check=True)
    return dtb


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
    args = parser.parse_args()

    entries = [(name, 0o40755, b"") for name in ("dev", "proc", "sys", "system",
                                                 "system/bin", "x666")]
    entries += [("init", 0o100755, args.init.read_bytes()),
                ("system/bin/init", 0o100755, args.end.read_bytes())]
    entries += [(f"x666/{x.name}", 0o100644, x.read_bytes())
                for x in [*sorted(args.modules.iterdir()), args.kernelsu] if x]
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        initrd = tmp / "initrd.cpio"
        initrd.write_bytes(newc(entries))
        try:
            text = subprocess.run(
                [*QEMU, "-M", MACHINE, "-serial", "stdio", "-dtb", make_dtb(tmp),
                 "-kernel", args.image, "-initrd", initrd, "-append",
                 f"console=ttyAMA0 loglevel=7 panic=-1 kvm-arm.mode=none {args.append}"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=args.timeout).stdout
            late = False
        except subprocess.TimeoutExpired as error:
            text, late = error.stdout or b"", True
    text = text.decode(errors="replace")
    args.log.write_text(text)
    trouble = False
    for line in text.splitlines():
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
    passed = complete and not late and not trouble
    print("LULUS" if passed else "GAGAL")
    return not passed


if __name__ == "__main__":
    sys.exit(main())
