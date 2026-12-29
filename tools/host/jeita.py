#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji batas suhu pengisian di host dengan ambang DT stock X666.

do_sw_jeita_state_machine() diambil utuh dari source kernel. Setiap
perubahan suhu dari -20 sampai 70 derajat dicoba dari semua keadaan awal.
"""
import argparse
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
struct sw_jeita_data { int sm, pre_sm, cv; bool charging; };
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
		    temp_t0_thres, temp_t0_thres_plus_x_degree;
	} data;
};
"""

MAIN = r"""
int main(void)
{
	int bad = 0, n = 0;

	for (int sm = TEMP_BELOW_T0; sm <= TEMP_ABOVE_T4; sm++)
	for (int from = -20; from <= 70; from++)
	for (int to = -20; to <= 70; to++) {
		struct charger_manager m = {
			.sw_jeita = { .sm = sm },
			/* DTBO stock, t0 dari DTB dasar */
			.data = { 4400000, 4100000, 4100000, 4400000, 4400000,
				  4400000, 4400000, 55, 50, 45, 43, 15, 17,
				  0, 1, 0, 0 },
		};
		const struct sw_jeita_data *j = &m.sw_jeita;

		m.battery_temp = from;
		do_sw_jeita_state_machine(&m);
		m.battery_temp = to;
		do_sw_jeita_state_machine(&m);
		n++;
		/* berhenti di luar batas, mengisi lagi di suhu normal */
		if ((to >= 55 || to < 0) == j->charging && (to >= 55 || to < 0))
			bad++;
		if (to >= 17 && to <= 43 && !j->charging)
			bad++;
		if (to > 45 && j->charging && j->cv != 4100000)
			bad++;
		if (from >= 55 && to >= 50 && j->charging)
			bad++;
		if (j->cv > 4400000)
			bad++;
	}
	printf("%d perubahan suhu, %d salah\n", n, bad);
	return bad != 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="mtk_charger.c")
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
    print("GAGAL" if bad else "OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
