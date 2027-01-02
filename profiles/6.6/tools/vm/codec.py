#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji driver codec dan VCU dari image HP dengan daemon vpud bawaan HP.

Node VCU, decoder dan encoder diambil dari DT gabungan. Larb dan IOMMU ditiru
dengan jendela alamat MT6833, register terbaca nol. Yang diuji adalah pesan
antara kernel dan vpud serta daftar kemampuan yang dibaca HAL codec. Decode dan
encode tidak diuji.
Direktori root berisi berkas stock: system/bin/linker, system/lib, vendor/lib
dan vendor/bin/vpud. Berkas itu tidak boleh masuk repo.
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import load

IOMMU, GCE, LARB4, LARB7, VCORE = "0x2d", "0x37", "0x50", "0x51", "0x32"


def nodes(dtb):
    text = subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", dtb], check=True,
                          stdout=subprocess.PIPE, text=True).stdout
    soc, root = [], []
    for name in ("mtk_iommu_debug", "vcu@16000000", "vcu_iommu_venc", "vdec@16000000",
                 "venc@17000000", "opp-table-vdec", "opp-table-venc", "jpgenc@17030000", "ion"):
        node = re.search(rf"^(\t+){re.escape(name)} \{{\n.*?^\1\}};\n", text, re.M | re.S)[0]
        node = re.sub(r"(clocks = )<[^>]*>", r"\1<0x7f01>", node)
        node = re.sub(r"interrupts = <\w+ (\w+) \w+ \w+>", r"interrupts = <0 \1 4>", node)
        # Mailbox GCE dan interconnect asli memerlukan hardware.
        node = re.sub(r"^\t+(mboxes|interconnects).*\n", "", node, flags=re.M)
        (soc if node.startswith("\t\t") else root).append(node)
    # Jendela DMA sebuah device ditentukan induknya.
    bus = re.search(r"^\tsoc \{\n.*?^\t\t(dma-ranges = .*?;)", text, re.M | re.S)[1]
    return f"""
/ {{
	clock-vm {{ compatible = "fixed-clock"; #clock-cells = <0>;
		clock-frequency = <26000000>; phandle = <0x7f01>; }};
	iommu-vm {{ compatible = "x666,codec-vm"; #iommu-cells = <1>; phandle = <{IOMMU}>; }};
	larb4-vm {{ compatible = "x666,codec-vm"; phandle = <{LARB4}>; }};
	larb7-vm {{ compatible = "x666,codec-vm"; phandle = <{LARB7}>; }};
	gce-vm {{ #gce-event-cells = <1>; phandle = <{GCE}>; }};
	regulator-vm {{
		compatible = "x666,regulator-vm";
		vgpu {{ regulator-min-microvolt = <400000>; regulator-max-microvolt = <1293750>;
			phandle = <{VCORE}>; }};
	}};
	soc-vm {{
		compatible = "simple-bus";
		#address-cells = <2>;
		#size-cells = <2>;
		ranges;
		{bus}
{''.join(soc)}	}};
{''.join(root)}}};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Image kernel HP")
    parser.add_argument("init", type=Path)
    parser.add_argument("end", type=Path, help="uji-codec.c yang sudah dikompilasi")
    parser.add_argument("modules", type=Path, help="direktori x666 dari image")
    parser.add_argument("dtb", type=Path, help="DTB gabungan dari direktori image")
    parser.add_argument("fake", type=Path, help="keluaran vm/fake.sh")
    parser.add_argument("root", type=Path, help="berkas stock untuk menjalankan vpud")
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--append", default="")
    args = parser.parse_args()
    files = [x for x in sorted(args.root.rglob("*"))]
    load.NODES += nodes(args.dtb)
    pack = load.newc

    def with_root(entries):
        known = {name for name, *_ in entries}
        extra = [(str(x.relative_to(args.root)), 0o40755 if x.is_dir() else 0o100755,
                  b"" if x.is_dir() else x.read_bytes()) for x in files]
        return pack([*entries, ("policy", 0o100644, policy),
                     *(x for x in extra if x[0] not in known)])

    with tempfile.NamedTemporaryFile() as file:
        subprocess.run(["checkpolicy", "-U", "allow", "-o", file.name,
                        Path(__file__).parent / "codec/policy.conf"], check=True)
        policy = Path(file.name).read_bytes()
    load.newc = with_root
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name) / "modules"
        shutil.copytree(args.modules, tmp)
        for module in ("regulator_vm.ko", "codec_vm.ko"):
            shutil.copy(args.fake / module, tmp)
        rows = (args.modules / "modules.load").read_text().split()
        (tmp / "modules.load").write_text("\n".join(
            ["regulator_vm.ko", "codec_vm.ko", *rows, ""]))
        sys.argv = ["load.py", *map(str, (args.image, args.init, args.end, tmp)),
                    "--log", str(args.log), f"--append={args.append}"]
        failed = load.main()
    text = args.log.read_text()
    print("\n".join(re.findall(r"uji-codec: .*", text)))
    if "uji-codec: selesai, 0 salah" not in text:
        failed = True
    print("LULUS" if not failed else "GAGAL")
    return failed


if __name__ == "__main__":
    sys.exit(main())
