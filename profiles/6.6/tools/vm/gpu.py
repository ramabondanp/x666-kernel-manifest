#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Jalankan driver frekuensi GPU dari image HP terhadap register tiruan.

RAM VM dipetakan ke berkas dan node stock digeser ke RAM itu. Proses ini
menjawab sebagai saklar daya dan firmware MCUPM, sesuai firmware di HP: hanya
nomor PLL dan DDS yang dipakai, lalu nomor transaksi dikembalikan. Semua titik
frekuensi dicoba untuk ketiga tabel tegangan. Mali dan PMIC asli tidak diuji.
"""
import argparse
import mmap
import multiprocessing
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import load

SHIFT, RAM = 0x70000000, 0x40000000
TOP = ("clocks", "syscon@10000000", "syscon@1000C000", "syscon@13fbf000", "mcupm@0c540000",
       "fhctl@1000ce00", "efuse@11c10000", "gpufreq", "gpufreq_wrapper", "ged")
TOPCK, SPM, INFRA, APMIXED = 0x10000000, 0x10006000, 0x10001000, 0x1000c000
MFG = 0x13fbf000
MBOX, SET, CLR, RECV = 0x0c55fc40, 0x0c562004, 0x0c560074, 0x0c560078
CHANNEL, MFGPLL, HOP = 1 << 2, 6, 0x1006
POINTS = 34             # segmen chip dengan efuse 0 tidak memakai 11 titik teratas
# Tegangan titik terendah dari tabel stock, dalam 10 uV.
BINS = {0: 57500, 1: 62500, 2: 60000}


def nodes(dtb, efuse):
    text = subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", dtb], check=True,
                          stdout=subprocess.PIPE, text=True).stdout
    found = []
    for name in TOP:
        node = re.search(rf"^\t{re.escape(name)} \{{\n.*?^\t\}};\n", text, re.M | re.S)[0]
        reg = re.search(r"^\t\treg = <(.*)>;", node, re.M)
        if reg:
            cells = [int(x, 16) for x in reg[1].split()]
            cells[1::4] = [x + SHIFT for x in cells[1::4]]
            node = node.replace(reg[1], " ".join(map(hex, cells)))
        # GIC stock memakai empat sel, mesin virt tiga. Nomor aslinya juga
        # bertabrakan dengan virtio dan node tiruan lain.
        node = re.sub(r"(?<=interrupts = <)[^>]*", lambda m: " ".join(
            f"0 {int(spi, 16) + 0x80} 4" for spi in m[0].split()[1::4]), node)
        found.append(node)
    supply = [re.search(rf"_{x}-supply = <(\w+)>", text)[1] for x in ("vgpu", "vsram_gpu")]
    words = [0] * 256
    words[0x344 // 4] = efuse << 9
    info = struct.pack("<257I", len(words), *words).hex()
    regulators = "".join(f"{node} {{ regulator-min-microvolt = <400000>;"
                         f" regulator-max-microvolt = <1293750>; phandle = <{phandle}>; }};"
                         for node, phandle in zip(("vgpu", "vsram"), supply))
    return f"""
/ {{
	reserved-memory {{
		mcupm-vm@7c500000 {{ reg = <0 0x7c500000 0 0x200000>; no-map; }};
		soc-vm@80000000 {{ reg = <0 0x80000000 0 0x4000000>; no-map; }};
		share@7d000000 {{
			compatible = "mediatek,reserve-memory-mcupm_share";
			reg = <0 0x7d000000 0 0x610000>;
			no-map;
		}};
	}};
	chosen {{ atag,devinfo = [{info}]; }};
	regulator-vm {{ compatible = "x666,regulator-vm"; {regulators} }};
{''.join(found)}}};
"""


def hardware(path, hops):
    while True:
        try:
            with open(path, "r+b") as file:
                memory = mmap.mmap(file.fileno(), 3072 << 20)
            break
        except (OSError, ValueError):
            time.sleep(0.01)
    place = {}

    def at(address):
        return place.setdefault(address, address + SHIFT - RAM)

    def read(address):
        return struct.unpack_from("<I", memory, at(address))[0]

    def write(address, value):
        struct.pack_into("<I", memory, at(address), value)

    for offset in (0x228, 0x258, 0x724):        # bus selalu melapor sudah dikunci
        write(INFRA + offset, 0xffffffff)
    write(TOPCK + 0x50, 1 << 18)                # GPU sudah memakai MFGPLL
    write(MFG + 0x178, 4)                       # bus GPU kosong
    write(APMIXED + 0x26c, 0x82110000)          # 442 MHz
    while True:
        status = 0
        for i in range(4):
            control = at(SPM + 0x308 + 4 * i) + 1
            want = 0x10 if memory[control] & 1 else 0
            if memory[control] & 0x10 != want:  # hanya saat driver menunggu
                memory[control] = memory[control] & ~0x10 | want
            status |= (memory[control - 1] >> 2 & 1) << (2 + i)
        if read(SPM + 0x16c) != status:
            write(SPM + 0x16c, status)
            write(SPM + 0x170, status)
        if read(CLR):                           # CLR nol berarti RECV sudah bersih
            write(RECV, 0)
            write(CLR, 0)
        ask = read(SET)
        if ask:
            write(SET, 0)
            if ask & CHANNEL:
                data = struct.unpack_from("<9I", memory, at(MBOX))
                if data[:2] == (HOP, MFGPLL):
                    write(APMIXED + 0x26c, read(APMIXED + 0x26c) & ~0x3fffff | data[2])
                    hops.value += 1
                write(MBOX + 80, data[8])
            write(RECV, ask)


def run(args, efuse):
    log = args.log.with_suffix(f".{efuse}.log")
    with tempfile.TemporaryDirectory() as name, tempfile.NamedTemporaryFile(dir="/dev/shm") as ram:
        tmp = Path(name) / "modules"
        shutil.copytree(args.modules, tmp)
        for module in ("regulator_vm.ko", "gpu_vm.ko"):
            shutil.copy(args.fake / module, tmp)
        rows = (args.modules / "modules.load").read_text().split()
        rows.insert(rows.index("mt6359p-regulator.ko"), "regulator_vm.ko")
        (tmp / "modules.load").write_text("\n".join([*rows, "gpu_vm.ko", ""]))
        load.QEMU = [*QEMU, "-object", "memory-backend-file,id=ram,size=3072M,share=on,"
                     f"mem-path={ram.name}"]
        load.NODES = NODES + nodes(args.dtb, efuse)
        hops = multiprocessing.Value("i", 0, lock=False)
        machine = multiprocessing.Process(target=hardware, args=(ram.name, hops), daemon=True)
        machine.start()
        sys.argv = ["load.py", *map(str, (args.image, args.init, args.end, tmp)),
                    "--log", str(log), "--timeout", str(args.timeout)]
        failed = load.main()
        machine.terminate()
    text = log.read_text()
    done = re.search(r"gpu-vm: selesai, (\d+) titik, (\d+) salah", text)
    lowest = re.search(rf"gpu-vm: opp {POINTS - 1} freq \d+ volt (\d+)", text)
    if not done or done.groups() != (str(POINTS), "0") or not hops.value:
        print("MASALAH", done[0] if done else "uji GPU tidak selesai")
        failed = True
    if not lowest or int(lowest[1]) != BINS[efuse]:
        print("MASALAH tegangan titik terendah", lowest and lowest[1], "bukan", BINS[efuse])
        failed = True
    print(f"efuse {efuse}, {hops.value} pindah frekuensi", "GAGAL" if failed else "LULUS")
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Image kernel HP")
    parser.add_argument("init", type=Path)
    parser.add_argument("end", type=Path)
    parser.add_argument("modules", type=Path, help="direktori x666 dari image")
    parser.add_argument("dtb", type=Path, help="DTB gabungan dari direktori image")
    parser.add_argument("fake", type=Path, help="keluaran vm/fake.sh")
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--efuse", type=int, choices=BINS, action="append",
                        help="hanya tabel tegangan ini")
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()
    return any([run(args, efuse) for efuse in args.efuse or BINS])


QEMU, NODES = load.QEMU, load.NODES
load.MACHINE += ",memory-backend=ram"

if __name__ == "__main__":
    sys.exit(main())
