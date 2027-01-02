#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Pasang dan cabut kabel Type-C tiruan dengan driver dari image HP.

Kasus "image" memakai urutan modules.load yang dikemas. Kasus "terlambat"
memuat port Type-C setelah semua pemakainya. Pada keduanya jenis charger harus
sampai ke driver peran USB, catu daya "ac" dan "usb" yang dibaca Android
harus berubah, dan charger PD harus dipakai pada 5 V dengan arus PD. Di HP
port selalu siap setelah mtk_charger, jadi kasus "terlambat" yang mewakilinya.
Chip, BC1.2, pertukaran pesan PD dan pengendali USB asli tidak diuji.
"""
import argparse
import contextlib
import io
import multiprocessing
import re
import shutil
import sys
import tempfile
from pathlib import Path

import load

USERS = ["mtk_pd_adapter", "mtk_chg_type_det"]
MODULES = ["mtk_charger_algorithm_class", "charger_class", "adapter_class", "pd_dbg_info",
           "tcpc_class", "mt6360_pmu_chg", "tcpc_mt6360", "mtk_charger_framework", "mtk_pd_charging", "extcon-mtk-usb", *USERS]
NODES = """
/ {
	charger_vm: charger-vm { compatible = "x666,charger-vm"; };
	charger {
		enable_sw_jeita;
		jeita_temp_t2_to_t3_cc = <3150000>;
		jeita_temp_t2_to_t3_cv = <4400000>;
		usb_charger_current = <500000>;
		ac_charger_current = <2000000>;
		ac_charger_input_current = <3000000>;
		min_charger_voltage_1 = <4400000>;
		min_charger_voltage_2 = <4200000>;
	};
	pdc {
		compatible = "mediatek,charger,pd";
		pd_vbus_low_bound = <5000000>;
		pd_vbus_upper_bound = <5000000>;
		vsys_watt = <5000000>;
		ibus_err = <14>;
		pd_stop_battery_soc = <80>;
		sc_input_current = <3200000>;
		sc_charger_current = <3000000>;
	};
	port-vm { compatible = "x666,typec-vm"; };
	pd_adapter { compatible = "mediatek,pd_adapter"; adapter_name = "pd_adapter"; };
	mtk_ctd {
		compatible = "mediatek,mtk_ctd";
		nr-port = <1>;
		chg-name-port0 = "primary_chg";
		bc12-sel-port0 = <0>;
		bc12-psy-port0 = <&charger_vm>;
	};
	extcon_usb {
		compatible = "mediatek,extcon-usb";
		charger = <&charger_vm>;
		tcpc = "type_c_port0";
		mediatek,bypss-typec-sink = <1>;
	};
};
"""
FAKE = {"mt6360_pmu_chg.ko": "charger_vm.ko", "tcpc_mt6360.ko": "typec_vm.ko"}
# Driver peran USB dan charger bereaksi bersamaan saat kabel dicabut.
CHAIN = {
    "dipasang": r"kabel dipasang.*charger online [1-9].*extcon_usb: cur_dr\(0\) new_dr\(2\).*kabel",
    "dicabut, charger": r"kabel dicabut.*charger online 0",
    "dicabut, peran USB": r"kabel dicabut.*extcon_usb: cur_dr\(2\) new_dr\(0\)",
    "catu daya Android dari komputer": r"dipasang.*Android usb online 1.*dicabut.*Android usb online 0.*dipasang",
    "catu daya Android dari charger": r"dicabut.*dipasang.*Android ac online 1.*dicabut.*Android ac online 0",
    "arus PD": r"dicabut.*dipasang.*arus baterai 3000 mA.*dicabut",
    "tegangan PD": r"pd_set_cap type:2 5000mV 3000mA",
}
# Papan hanya boleh memakai 5 V dan batas suhu baterai.
FORBIDDEN = {
    "tegangan di atas 5 V": r"pd_set_cap type:\d+ (?!5000mV)",
    "arus di atas batas": r"arus (baterai|masuk) (3[2-9]|[4-9]\d|\d{3})\d\d mA",
    "salah catu daya": r"dicabut.*dipasang.*Android usb online 1",
}


def run(args, case):
    rows = (args.modules / "modules.load").read_text().split()
    rows = [x for x in rows if x.removesuffix(".ko") in MODULES]
    if case == "terlambat":
        late = ["tcpc_mt6360.ko", "extcon-mtk-usb.ko"]
        rows = [x for x in rows if x not in late] + late
    log = args.log.with_suffix(f".{case}.log")
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        for row in rows:
            name = FAKE.get(row, row)
            shutil.copyfile((args.fake if row in FAKE else args.modules) / name, tmp / name)
        (tmp / "modules.load").write_text("".join(FAKE.get(x, x) + "\n" for x in rows))
        sys.argv = ["load.py", *map(str, (args.image, args.init, args.end, tmp)),
                    "--log", str(log), "--timeout", str(args.timeout)]
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            failed = load.main()
    text = log.read_text()
    if failed:
        print(said.getvalue(), end="")
    for name, want in CHAIN.items():
        if not re.search(want, text, re.S):
            print("MASALAH tidak ada reaksi kabel", name)
            failed = True
    for name, bad in FORBIDDEN.items():
        if re.search(bad, text, re.S):
            print("MASALAH", name)
            failed = True
    print(case, "GAGAL" if failed else "LULUS")
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Image kernel HP")
    parser.add_argument("init", type=Path)
    parser.add_argument("end", type=Path)
    parser.add_argument("modules", type=Path, help="direktori x666 dari image")
    parser.add_argument("fake", type=Path, help="keluaran vm/fake.sh")
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    load.NODES += NODES
    with multiprocessing.get_context("fork").Pool(2) as pool:
        return any(pool.starmap(run, [(args, "image"), (args, "terlambat")]))


if __name__ == "__main__":
    sys.exit(main())
