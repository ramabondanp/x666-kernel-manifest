// SPDX-License-Identifier: GPL-2.0-only
/* Coba semua titik frekuensi GPU di VM. Modul ini tidak pernah dikemas. */
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>

#include "gpufreq_v2_legacy.h"

/* Register CLR milik MCUPM setelah digeser ke RAM oleh gpu.py. */
#define MCUPM_CLR	0x7c560074

static void __iomem *clr;

static int check(int index)
{
	const struct gpufreq_opp_info *opp = gpufreq_get_working_table(TARGET_DEFAULT) + index;
	unsigned int freq, volt, vsram;
	u32 value;
	int ret;

	/* Hardware membersihkan tanda balasan seketika, proses tiruan tidak. */
	ret = readl_poll_timeout(clr, value, !value, 10, 5000000);
	ret = ret || gpufreq_commit(TARGET_DEFAULT, index);
	freq = gpufreq_get_cur_freq(TARGET_DEFAULT);
	volt = gpufreq_get_cur_volt(TARGET_DEFAULT);
	vsram = gpufreq_get_cur_vsram(TARGET_DEFAULT);

	ret = ret || freq != opp->freq || volt != opp->volt || vsram != opp->vsram;
	pr_info("gpu-vm: opp %d freq %u volt %u vsram %u %s\n", index, freq, volt, vsram,
		ret ? "salah" : "benar");
	return ret;
}

static int __init gpu_vm_init(void)
{
	int i, wrong = 0, count = gpufreq_get_opp_num(TARGET_DEFAULT);

	clr = ioremap(MCUPM_CLR, 4);
	if (!clr)
		return -ENOMEM;

	/* Mati dan hidup berulang, karena GPU melakukannya setiap kali idle. */
	for (i = 0; i < count; i++) {
		if (gpufreq_power_control(GPU_PWR_ON) < 0)
			break;
		wrong += check(i);
		wrong += check(count - 1 - i);
		gpufreq_power_control(GPU_PWR_OFF);
	}
	iounmap(clr);
	if (i < count)
		return -EIO;
	pr_info("gpu-vm: selesai, %d titik, %d salah\n", count, wrong);
	return 0;
}
module_init(gpu_vm_init);

MODULE_DESCRIPTION("X666 VM GPU frequency test");
MODULE_LICENSE("GPL");
