#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji batas arus pengisian di host dengan ASan dan UBSan.

Fungsi swchg_select_charging_current_limit() diambil utuh dari source
kernel, lalu dicoba dengan semua jenis charger dan sumber batas arus.
Batas arus dari suhu baterai hanya boleh menurunkan arus. Dengan --basic,
input tidak boleh melewati 3 A dan arus baterai 2 A pada keadaan apa pun.
Hanya charger USB PD yang boleh mengisi baterai dengan 3 A.
Input HVDCP 2.0 dan TC30 paling tinggi 2 A dan 2,4 A. Tanpa --basic arus
baterainya paling tinggi 3,15 A.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

PRELUDE = r"""
#include <stdbool.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#define ENOTSUPP 524
#define chr_err(...) do { } while (0)
#define pr_debug chr_err
#define __func__ "uji"
#define IS_ENABLED(x) (x)
#define CONFIG_USBIF_COMPLIANCE 0
#define min(a, b) ({ __typeof__(a) _a = (a); __typeof__(a) _b = (b); \
		     _a < _b ? _a : _b; })
#define _uA_to_mA(x) ((x) == -1 ? -1 : (x) / 1000)
#define mutex_lock(x) ((void)(x))
#define mutex_unlock(x) ((void)(x))
typedef uint32_t u32;
enum { META_BOOT = 1, ADVMETA_BOOT = 5 };
enum { USB_SUSPEND, USB_UNCONFIGURED, USB_CONFIGURED };
enum { CHARGER_UNKNOWN, STANDARD_HOST, CHARGING_HOST, NONSTANDARD_CHARGER,
	STANDARD_CHARGER, APPLE_2_1A_CHARGER, APPLE_1_0A_CHARGER, TYPES };
enum { TEMP_T0_TO_T1 = 1, TEMP_T1_TO_T2 };
enum { TYPEC_RP_LEVEL };
struct tag_bootmode { u32 size, tag, bootmode, boottype; };
struct device_node { int x; };
struct device { struct device_node *of_node; };
struct platform_device { struct device dev; };
struct charger_device { int input, charge; bool on; };
struct switch_charging_alg_data { int ichg_aicr_access_mutex; };
struct charger_data {
	int force_charging_current, thermal_input_current_limit,
	    thermal_charging_current_limit, input_current_limit,
	    charging_current_limit, input_current_limit_by_aicl;
};
struct charger_manager {
	void *algorithm_data;
	struct platform_device *pdev;
	struct charger_device *chg1_dev, *pd_adapter;
	struct charger_data chg1_data;
	struct { bool online; } pe5;
	struct { int pe4_input_current_limit, input_current_limit,
		 pe4_input_current_limit_setting; } pe4;
	struct { int sm, cc; } sw_jeita;
	bool enable_dynamic_mivr, usb_unlimited, water_detected, atm_enabled,
	     is_pdc_run, enable_sw_jeita, can_charging;
	int chr_type, usb_state, pd_type;
	/* nilai DT stock X666 */
	struct { int max_dmivr_charger_current, ac_charger_input_current,
		 ac_charger_current, usb_unlimited_current,
		 usb_charger_current, pe40_single_charger_input_current,
		 pe40_single_charger_current, pd_charger_current,
		 usb_charger_current_configured, usb_charger_current_suspend,
		 usb_charger_current_unconfigured, non_std_ac_charger_current,
		 charging_host_charger_current, apple_1_0a_charger_current,
		 apple_2_1a_charger_current; } data;
};
static bool pps, typec, pdc;
static int rp, aicl, dpdm;
static struct tag_bootmode mode;
static struct device_node *of_parse_phandle(struct device_node *n,
					    const char *s, int i)
{ return n; }
static const void *of_get_property(struct device_node *n, const char *s, int *l)
{ return &mode; }
#define mtk_pe20_get_is_connect(i) false
#define mtk_pe_get_is_connect(i) false
#define mtk_pe20_get_is_enable(i) false
#define mtk_pe_get_is_enable(i) false
#define mtk_pe40_get_is_connect(i) pps
#define mtk_pe20_set_is_enable(i, x) ((void)0)
#define mtk_pe_set_is_enable(i, x) ((void)0)
#define mtk_pe20_reset_ta_vchr(i) ((void)0)
#define mtk_pe_reset_ta_vchr(i) ((void)0)
#define mtk_pe20_set_charging_current(i, a, b) ((void)0)
#define mtk_pe_set_charging_current(i, a, b) ((void)0)
#define mtk_dpdm_ta_is_connect(i) (dpdm > 0)
#define mtk_dpdm_ta_disable(i) ((void)0)
#define mtk_dpdm_ta_set_charging_current(i, c, a) \
	do { if (dpdm) { *(a) = dpdm; *(c) = 3150000; } } while (0)
#define mtk_dpdm_ta_cap_current(i, c, a) \
	do { if (dpdm) { *(a) = min(*(a), dpdm); *(c) = min(*(c), 3150000); } } while (0)
#define mtk_is_TA_support_pd_pps(i) pps
#define mtk_pdc_check_charger(i) pdc
#define is_typec_adapter(i) typec
#define adapter_dev_get_property(a, p) rp
#define mtk_pdc_setup(i, x) ((void)(x))
static int mtk_pdc_get_setting(struct charger_manager *i, int *v, int *c, int *x)
{ *v = 5000; *c = 3000; *x = 0; return 0; }
static int charger_dev_run_aicl(struct charger_device *d, int *v)
{ *v = aicl; return 0; }
static int charger_dev_get_min_charging_current(struct charger_device *d, u32 *v)
{ *v = 300000; return 0; }
static int charger_dev_get_min_input_current(struct charger_device *d, u32 *v)
{ *v = 100000; return 0; }
static void charger_dev_set_input_current(struct charger_device *d, int v)
{ d->input = v; }
static void charger_dev_set_charging_current(struct charger_device *d, int v)
{ d->charge = v; }
static void charger_dev_enable(struct charger_device *d, bool on)
{ d->on = on; }
"""

MAIN = r"""
static struct device_node node;
static struct platform_device pdev = { { &node } };
static struct charger_device chg;
static struct switch_charging_alg_data alg;

int main(void)
{
	static const int rps[] = { 0, 500, 1500, 3000 };
	static const int limits[] = { -1, 0, 400000, 700000, 5000000 };
	static const int forces[] = { 0, 400000, 9000000 };
	static const int ccs[] = { 0, 1000000, 2500000 };
	int pd_max = 0, max_in = 0, max_chg = 0, over = 0, fast = 0, lost = 0, wrong = 0, base = 0;
	unsigned long n = 0;

	for (int type = 0; type < TYPES; type++)
	for (int pd = 0; pd < (type == STANDARD_CHARGER ? 6 : 4); pd++)
	for (int r = 0; r < 4; r++)
	for (int a = 0; a < 5; a++)
	for (int ti = 0; ti < 5; ti++)
	for (int tc = 0; tc < 5; tc++)
	for (int f = 0; f < 3; f++)
	for (int sm = 1; sm < 5; sm++)
	for (int flags = 0; flags < 32; flags++)
	for (int c = 0; c < 3; c++) {
		struct charger_manager m = {
			.algorithm_data = &alg, .pdev = &pdev,
			.chg1_dev = &chg, .pd_adapter = &chg,
			.chg1_data = { forces[f], limits[ti], limits[tc],
				       0, 0, -1 },
			.pe4 = { -1, 0, -1 }, .sw_jeita = { sm, ccs[c] },
			.chr_type = type, .usb_unlimited = flags & 1,
			.water_detected = flags & 2, .atm_enabled = flags & 4,
			.enable_dynamic_mivr = flags & 8,
			.enable_sw_jeita = true, .can_charging = true,
			.data = { 1400000, 3000000, 2000000, 2000000, 500000,
				  3000000, 3000000, 3000000, 500000, 0, 70000,
				  1200000, 1500000, 650000, 800000 },
		};

		pps = pd == 1;
		typec = pd == 2;
		pdc = pd == 3;
		dpdm = pd == 4 ? 2000000 : pd == 5 ? 2400000 : 0;
		rp = rps[r];
		aicl = limits[a];
		mode.bootmode = flags & 16 ? META_BOOT : 0;
		chg = (struct charger_device) { 0 };
		swchg_select_charging_current_limit(&m);
		if (!c)
			base = chg.charge;
		wrong += chg.charge != (c ? min(base, ccs[c]) : base);
		if (chg.input > max_in)
			max_in = chg.input;
		if (chg.charge > max_chg)
			max_chg = chg.charge;
		fast += dpdm && (chg.input > dpdm || chg.charge > 3150000);
		over += chg.input > 3000000 ||
			chg.charge > (pdc ? 3000000 : 2000000);
		pd_max += pdc && chg.input == 3000000 &&
			chg.charge == 3000000;
		lost += type == STANDARD_CHARGER && !pd && !a && !ti && !tc &&
			!f && !flags && sm > 1 && !dpdm &&
			!c && !(chg.on && chg.input == 3000000 &&
				chg.charge == 2000000);
		n++;
	}
	printf("%lu keadaan, masukan maksimum %d mA, pengisian maksimum %d mA\n",
	       n, max_in / 1000, max_chg / 1000);
	printf("Batas suhu salah diterapkan: %d\n", wrong);
	if (BASIC && lost)
		printf("Charger biasa tidak mencapai batas stock: %d\n", lost);
	printf("Batas HVDCP atau TC30 terlewati: %d\n", fast);
	if (BASIC)
		printf("Batas dilewati: %d, PD mencapai 3 A: %s\n", over,
		       pd_max ? "ya" : "tidak");
	return wrong || fast || (BASIC && !pd_max) || (BASIC && (over || lost));
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="mtk_switch_charging.c")
    parser.add_argument("--basic", action="store_true",
                        help="CONFIG_MTK_CHARGER_BASIC_CURRENT aktif")
    parser.add_argument("--cc", default="gcc")
    args = parser.parse_args()
    text = Path(args.source).read_text()
    start = text.index(
        "static void swchg_select_charging_current_limit(")
    code = "\n".join([
        PRELUDE, f"#define BASIC {int(args.basic)}",
        "#define CONFIG_MTK_CHARGER_BASIC_CURRENT BASIC",
        text[start:text.index("\n}", start) + 2], MAIN])
    with tempfile.TemporaryDirectory() as tmp:
        path, exe = Path(tmp) / "uji.c", Path(tmp) / "uji"
        path.write_text(code)
        subprocess.run([args.cc, "-O2", "-w", "-fsanitize=address,undefined",
                        "-fno-sanitize-recover=all", "-o", exe, path],
                       check=True)
        bad = subprocess.run([exe]).returncode
    print("GAGAL" if bad else "OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
