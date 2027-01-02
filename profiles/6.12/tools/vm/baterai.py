#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji penghitung baterai dari image HP dengan fuelgauged bawaan HP.

PMIC dan baterai ditiru. Node gauge, termasuk tabel baterai, diambil dari DT
gabungan. Direktori root berisi berkas stock dan tidak boleh masuk repo.
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import load

MODULES = ["aee_aed", "pmic_lbat_service", "mt6359p_battery", "mtk_battery_manager"]


def nodes(dtb):
    text = subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", dtb], check=True,
                          stdout=subprocess.PIPE, text=True).stdout
    gauge, manager = (re.search(rf"^(\t+){x} \{{\n.*?^\1\}};\n", text, re.M | re.S)[0]
                      for x in ("mtk-gauge", "battery-manager"))
    adc = re.search(r"io-channels = <(\w+)", gauge)[1]
    cells = re.search(r"nvmem-cells = <(\w+) (\w+)>", gauge)
    boot = re.search(r"bootmode = <(\w+)>", gauge)[1]
    gauge = re.sub(r"^\t+charger = .*\n", "", gauge, flags=re.M)
    manager = re.sub(r"^\t+charger = .*\n", "", manager, flags=re.M)
    return f"""
/ {{
	chosen {{ phandle = <{boot}>; }};
	pmic-vm {{
		compatible = "x666,battery-vm";
		#io-channel-cells = <1>;
		#address-cells = <1>;
		#size-cells = <1>;
		phandle = <{adc}>;
		fg-init@0 {{ reg = <0 1>; phandle = <{cells[1]}>; }};
		fg-soc@1 {{ reg = <1 1>; phandle = <{cells[2]}>; }};
{gauge}	}};
{manager}}};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Image kernel HP")
    parser.add_argument("init", type=Path)
    parser.add_argument("end", type=Path, help="uji-baterai.c yang sudah dikompilasi")
    parser.add_argument("modules", type=Path, help="direktori x666 dari image")
    parser.add_argument("dtb", type=Path, help="DTB gabungan dari direktori image")
    parser.add_argument("fake", type=Path, help="keluaran vm/fake.sh")
    parser.add_argument("root", type=Path, help="berkas stock untuk menjalankan fuelgauged")
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--tanpa-daemon", action="store_true",
                        help="end dikompilasi dengan -DTANPA_DAEMON")
    args = parser.parse_args()
    load.NODES += nodes(args.dtb)
    pack = load.newc
    with tempfile.TemporaryDirectory() as name:
        library = Path(name) / "properti.so"
        subprocess.run(["clang", "--target=armv7a-linux-gnueabi", "-shared", "-nostdlib", "-fPIC",
                        "-ffreestanding", "-Os", "-fuse-ld=lld", "-o", library,
                        Path(__file__).parent / "battery/properti.c"], check=True)
        root = [(str(x.relative_to(args.root)), 0o40755 if x.is_dir() else 0o100755,
                 b"" if x.is_dir() else x.read_bytes()) for x in sorted(args.root.rglob("*"))]
        root.append(("system/lib/libproperti-vm.so", 0o100755, library.read_bytes()))

        def with_root(entries):
            known = {name for name, *_ in entries}
            return pack([*entries, *(x for x in root if x[0] not in known)])

        load.newc = with_root
        tmp = Path(name) / "modules"
        tmp.mkdir()
        rows = [x for x in (args.modules / "modules.load").read_text().split()
                if x.removesuffix(".ko") in MODULES]
        for row in rows:
            shutil.copyfile(args.modules / row, tmp / row)
        shutil.copyfile(args.fake / "battery_vm.ko", tmp / "battery_vm.ko")
        (tmp / "modules.load").write_text("\n".join(["battery_vm.ko", *rows, ""]))
        sys.argv = ["load.py", *map(str, (args.image, args.init, args.end, tmp)),
                    "--log", str(args.log), "--timeout", "100"]
        failed = load.main()
    text = args.log.read_text()
    level = {x: [int(y) for y in re.findall(rf"uji-baterai: {x} persen (-?\d+)", text)]
             for x in ("kosong", "ulang", "isi")}
    for name, values in level.items():
        if values:
            print(name, *values)
    if args.tanpa_daemon:
        alone = [int(x) for x in re.findall(r"uji-baterai: sendiri persen (-?\d+)", text)] or [-1]
        print("sendiri", *alone)
        if not 0 < alone[-1] <= 100 or "uji-baterai: selesai" not in text:
            print("MASALAH kernel tidak mengambil alih tanpa daemon")
            failed = True
        print("GAGAL" if failed else "LULUS")
        return failed
    first, again, charge = (level[x] or [-1] for x in ("kosong", "ulang", "isi"))
    wants = {
        "versi pesan diterima": "GM3 Version Check OK" in text or "is_version_valid:1" in text,
        "persen turun": 0 < first[-1] < max(first) <= 100,
        "persen tetap setelah daemon dijalankan ulang": abs(again[-1] - first[-1]) <= 15 and again[-1] > 0,
        "persen naik saat diisi": charge[-1] > min(charge) > 0,
        "data tersimpan": "uji-baterai: berkas old_fg_data" in text,
        # Baris kernel bisa menyela kalimat di konsol yang sama.
        "daemon tetap hidup": "MATI" not in text and text.count("hidup") == 2,
        "uji selesai": "uji-baterai: selesai" in text and "uji-baterai: SALAH" not in text,
    }
    for name, good in wants.items():
        if not good:
            print("MASALAH", name)
            failed = True
    print("GAGAL" if failed else "LULUS")
    return failed


if __name__ == "__main__":
    sys.exit(main())
