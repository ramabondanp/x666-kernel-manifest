#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji batas suhu pengisian di host dengan ambang DT stock X666.

do_sw_jeita_state_machine() diambil utuh dari source kernel. Setiap
perubahan suhu dari -20 sampai 70 derajat dicoba dari semua keadaan awal.

Dengan --stock dan --symbols, setiap langkah juga dibandingkan dengan
fungsi yang sama di kernel stock lewat Unicorn.
"""
import argparse
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

PRELUDE = r"""
#include <stdbool.h>
#include <stdio.h>
#define chr_err(...) do { } while (0)
enum { TEMP_BELOW_T0, TEMP_T0_TO_T1, TEMP_T1_TO_T2, TEMP_T2_TO_T3,
	TEMP_T3_TO_T4, TEMP_ABOVE_T4 };
struct sw_jeita_data { int sm, pre_sm, cv, cc; bool charging; };
struct charger_manager {
	int battery_temp;
	struct sw_jeita_data sw_jeita;
	struct {
		int battery_cv, jeita_temp_above_t4_cv, jeita_temp_t3_to_t4_cv,
		    jeita_temp_t2_to_t3_cv, jeita_temp_t1_to_t2_cv,
		    jeita_temp_t0_to_t1_cv, jeita_temp_below_t0_cv,
		    temp_t4_thres, temp_t4_thres_minus_x_degree,
		    temp_t3_thres, temp_t3_thres_minus_x_degree,
		    temp_t2_thres, temp_t2_thres_plus_x_degree,
		    temp_t1_thres, temp_t1_thres_plus_x_degree,
		    temp_t0_thres, temp_t0_thres_plus_x_degree,
		    jeita_temp_above_t4_cc, jeita_temp_t3_to_t4_cc,
		    jeita_temp_t1_to_t2_cc, jeita_temp_below_t1_cc;
	} data;
};
"""

MAIN = r"""
/* DTBO stock, t0 dari DTB dasar */
#define DATA { 4400000, 4100000, 4100000, 4400000, 4400000, 4400000, \
	       4400000, 55, 50, 45, 43, 15, 17, 0, 1, 0, 0, \
	       2500000, 2500000, 1000000, 1000000 }

int main(int argc, char **argv)
{
	int bad = 0, n = 0;

	if (argc > 1) {
		for (int sm = TEMP_BELOW_T0; sm <= TEMP_ABOVE_T4; sm++)
		for (int t = -20; t <= 70; t++) {
			struct charger_manager m = {
				.battery_temp = t, .sw_jeita = { .sm = sm },
				.data = DATA,
			};

			do_sw_jeita_state_machine(&m);
			printf("%d %d %d %d %d %d\n", sm, t, m.sw_jeita.sm,
			       m.sw_jeita.charging, m.sw_jeita.cv,
			       m.sw_jeita.cc);
		}
		return 0;
	}

	for (int sm = TEMP_BELOW_T0; sm <= TEMP_ABOVE_T4; sm++)
	for (int from = -20; from <= 70; from++)
	for (int to = -20; to <= 70; to++) {
		struct charger_manager m = {
			.sw_jeita = { .sm = sm },
			.data = DATA,
		};
		const struct sw_jeita_data *j = &m.sw_jeita;

		m.battery_temp = from;
		do_sw_jeita_state_machine(&m);
		m.battery_temp = to;
		do_sw_jeita_state_machine(&m);
		n++;
		/* berhenti di luar batas, mengisi lagi di suhu normal */
		if ((to >= 55 || to <= 0) && j->charging)
			bad++;
		if (to >= 17 && to <= 43 && !j->charging)
			bad++;
		if (to > 45 && j->charging && j->cv != 4100000)
			bad++;
		if (from >= 55 && to >= 50 && j->charging)
			bad++;
		if (j->cv > 4400000)
			bad++;
		if (to < 15 && j->charging && j->cc != 1000000)
			bad++;
	}
	printf("%d perubahan suhu, %d salah\n", n, bad);
	return bad != 0;
}
"""


def compare_stock(image, symbols, rows):
    """Bandingkan setiap langkah dengan kernel stock."""
    sys.path.insert(0, str(Path(__file__).parents[1] / "stock-diff"))
    import emu

    stock = emu.Stock(image, symbols, r"^do_sw_jeita_state_machine$")
    kernel = emu.Kernel(stock)
    info = kernel.alloc(4096)
    # offset struct charger_manager stock dan nilai DTBO
    data = {0x52c: 4100000, 0x530: 4100000, 0x534: 4400000, 0x538: 4400000,
            0x540: 4400000, 0x544: 2500000, 0x548: 2500000, 0x54c: 3150000,
            0x550: 1000000, 0x558: 1000000, 0x55c: 55, 0x560: 50, 0x564: 45,
            0x568: 43, 0x56c: 15, 0x570: 17, 0x574: 0, 0x578: 1}
    bad = count = 0
    for state, temp, *port in rows:
        # T0 sampai T1 tidak ada di stock. Setelah panas berlebih, stock
        # mengisi lagi tepat di 50 derajat, port baru di bawahnya.
        if state == 1 or (state, temp) == (5, 50):
            continue
        count += 1
        for offset, value in {**data, 0x460: temp, 0x468: state}.items():
            kernel.uc.mem_write(info + offset, struct.pack("<i", value))
        kernel.call(stock.addr["do_sw_jeita_state_machine"], info)
        want = [kernel.i32(info + 0x468), kernel.uc.mem_read(info + 0x478, 1)[0],
                kernel.i32(info + 0x470), kernel.i32(info + 0x474)]
        if want != port:
            bad += 1
            print(f"beda: keadaan {state} suhu {temp} stock {want} port {port}")
    print(f"{count} langkah dibandingkan dengan stock, {bad} beda")
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="mtk_charger.c")
    parser.add_argument("--stock", help="Image stock")
    parser.add_argument("--symbols", help="daftar simbol stock")
    parser.add_argument("--cc", default="gcc")
    args = parser.parse_args()
    text = Path(args.source).read_text()
    start = text.index("void do_sw_jeita_state_machine(")
    with tempfile.TemporaryDirectory() as tmp:
        path, exe = Path(tmp) / "uji.c", Path(tmp) / "uji"
        path.write_text(PRELUDE + text[start:text.index("\n}", start) + 2]
                        + MAIN)
        subprocess.run([args.cc, "-O1", "-w", "-fsanitize=address,undefined",
                        "-fno-sanitize-recover=all", "-o", exe, path],
                       check=True)
        bad = subprocess.run([exe]).returncode
        if args.stock:
            table = subprocess.run([exe, "tabel"], check=True, text=True,
                                   capture_output=True).stdout
            rows = [[int(x) for x in line.split()]
                    for line in table.splitlines()]
            bad += compare_stock(args.stock, args.symbols, rows)
    print("GAGAL" if bad else "OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
