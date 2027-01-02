#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji driver kamera dari image HP dengan sensor, EEPROM dan lensa tiruan.

Node kamera, pin dan catu diambil dari DT gabungan. Register digeser ke RAM
VM, dan sensor tiruan hanya menjawab bila pin dan catunya benar. Driver ISP
menjalankan probe dan membuat node untuk HAL. Pemrosesan gambar tidak diuji.
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import load

SHIFT = 0x70000000
IOMMU, VCORE = "0x2d", "0x32"
ENGINES = re.compile(r"mediatek,(ccu1?|cam_mem|cam\w*_legacy|imgsys2?|dip1|mssdl|msfdl|msf|mss"
                     r"|imgsys_mfb|aie-hw2\.0|rsc|dvs|dvp)\\?[\"\\]")
TOP = ("seninf_top@1a004000", "kd_camera_hw1@1a004000", "camera_af_hw_node",
       *(f"seninf{i}@1a00{i + 3}000" for i in range(1, 7)))
BUSES = (("camera_main@1a", "camera_main_af@72", "camera_eeprom0@50"),
         ("camera_sub@1a",), ("camera_main_two@10",))


def nodes(dtb):
    text = subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", dtb], check=True,
                          stdout=subprocess.PIPE, text=True).stdout

    def find(name):
        return re.search(rf"^(\t+){re.escape(name)} \{{\n.*?^\1\}};\n", text, re.M | re.S)[0]

    def shift(node):
        def move(match):
            cells = [int(x, 16) for x in match[1].split()]
            cells[1::4] = [x + SHIFT for x in cells[1::4]]
            return f"reg = <{' '.join(map(hex, cells))}>"
        return re.sub(r"(?<=\t)reg = <([^>]*)>", move, node, count=1)

    found = []
    for name in TOP:
        node = find(name)
        if "reg = <" in node:
            node = shift(node)
        clocks = re.search(r"clock-names = \"(.*?)\"", node)
        if clocks:
            count = clocks[1].count("\\0") + 1
            node = re.sub(r"(\tclocks = )<[^>]*>", rf"\1<{'0x7f01 ' * count}>", node)
        found.append(re.sub(r"^\t+power-domains.*\n",
                            "", node, flags=re.M))
    pins = shift(find("pinctrl"))
    found.append(re.sub(r"^\t\t(mediatek,eint|interrupt).*\n", "", pins, flags=re.M))
    # Mesin ISP: register terbaca nol, clock, larb dan IOMMU ditiru.
    engines, larbs = [], set()
    for node in re.findall(r"^\t\t\S+ \{\n.*?^\t\t\};\n", text, re.M | re.S):
        compatible = re.search(r"^\t\t\tcompatible = .*", node, re.M)
        if not compatible or not ENGINES.search(compatible[0]):
            continue
        for row in re.findall(r"mediatek,larbs? = <(.*?)>", node):
            larbs.update(row.split())
        clocks = re.search(r"clock-names = \"(.*?)\"", node)
        if clocks:
            count = clocks[1].count("\\0") + 1
            node = re.sub(r"(\tclocks = )<[^>]*>", rf"\1<{'0x7f01 ' * count}>", node)
        node = re.sub(r"interrupts = <[^>]*>", f"interrupts = <0 {100 + len(engines)} 4>", node)
        engines.append(shift(re.sub(r"^\t+(power-domains|mboxes|interconnect|mmqos).*\n", "",
                                    node, flags=re.M)))
    tables = set(re.findall(r"operating-points-v2 = <(\w+)>", "".join(found + engines)))
    found += [node[0] for node in re.finditer(r"^\topp-table-\S+ \{\n.*?^\t\};\n", text,
                                              re.M | re.S)
              if re.search(r"^\t\tphandle = <(\w+)>", node[0], re.M)[1] in tables]
    bus = re.search(r"^\tsoc \{\n.*?^\t\t(dma-ranges = .*?;)", text, re.M | re.S)[1]
    fakes = "".join(f"\tlarb-vm-{x} {{ compatible = \"x666,codec-vm\"; phandle = <{x}>; }};\n"
                    for x in sorted(larbs))
    supply = re.search(r"cam0_vcamio-supply = <(\w+)>", text)[1]
    owner = re.search(rf"(\S+) \{{[^{{}}]*phandle = <{supply}>", text)[1]
    if owner != "ldo-vcamio":
        sys.exit(f"cam0_vcamio-supply menunjuk {owner}, bukan regulator PMIC")
    buses = "".join(f"""
	i2c-camera-{i} {{
		compatible = "x666,camera-vm";
		x666,bus = <{i}>;
		io-supply = <{supply}>;
		#address-cells = <1>;
		#size-cells = <0>;
{''.join(map(find, names))}	}};""" for i, names in enumerate(BUSES))
    return f"""
/ {{
	reserved-memory {{
		soc-vm@80000000 {{ reg = <0 0x80000000 0 0xc000000>; no-map; }};
	}};
	clock-vm {{ compatible = "fixed-clock"; #clock-cells = <0>;
		clock-frequency = <26000000>; phandle = <0x7f01>; }};
	supply-vm {{
		compatible = "x666,camera-vm";
		vcamio {{ regulator-min-microvolt = <1800000>;
			regulator-max-microvolt = <1800000>; phandle = <{supply}>; }};
	}};{buses}
	iommu-vm {{ compatible = "x666,codec-vm"; #iommu-cells = <1>; phandle = <{IOMMU}>; }};
	regulator-vm {{
		compatible = "x666,regulator-vm";
		vgpu {{ regulator-min-microvolt = <400000>; regulator-max-microvolt = <1293750>;
			phandle = <{VCORE}>; }};
	}};
{fakes}	soc-vm {{
		compatible = "simple-bus";
		#address-cells = <2>;
		#size-cells = <2>;
		ranges;
		{bus}
{''.join(engines)}	}};
{''.join(found)}}};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Image kernel HP")
    parser.add_argument("init", type=Path)
    parser.add_argument("end", type=Path, help="uji-camera.c yang sudah dikompilasi")
    parser.add_argument("modules", type=Path, help="direktori x666 dari image")
    parser.add_argument("dtb", type=Path, help="DTB gabungan dari direktori image")
    parser.add_argument("fake", type=Path, help="keluaran vm/fake.sh")
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    load.NODES += nodes(args.dtb)
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name) / "modules"
        shutil.copytree(args.modules, tmp)
        for fake in ("codec_vm.ko", "regulator_vm.ko", "camera_vm.ko"):
            shutil.copy(args.fake / fake, tmp)
        rows = (args.modules / "modules.load").read_text().split()
        rows.insert(rows.index("pinctrl-mt6833.ko"), "camera_vm.ko")
        (tmp / "modules.load").write_text(
            "\n".join(["codec_vm.ko", "regulator_vm.ko", *rows, ""]))
        sys.argv = ["load.py", *map(str, (args.image, args.init, args.end, tmp)),
                    "--log", str(args.log)]
        failed = load.main()
    text = args.log.read_text()
    print("\n".join(re.findall(r"(?:uji-camera|camera-vm): .*", text)))
    if "uji-camera: selesai, 0 salah" not in text:
        failed = True
    print("LULUS" if not failed else "GAGAL")
    return failed


if __name__ == "__main__":
    sys.exit(main())
