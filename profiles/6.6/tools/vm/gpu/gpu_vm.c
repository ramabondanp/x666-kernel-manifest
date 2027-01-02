// SPDX-License-Identifier: GPL-2.0-only
/* Coba semua titik frekuensi GPU di VM. Modul ini tidak pernah dikemas. */
#include <linux/module.h>

#include "gpufreq_v2_legacy.h"

static int check(int index)
{
	const struct gpufreq_opp_info *opp = gpufreq_get_working_table(TARGET_DEFAULT) + index;
	int ret = gpufreq_commit(TARGET_DEFAULT, index);
	unsigned int freq = gpufreq_get_cur_freq(TARGET_DEFAULT);
	unsigned int volt = gpufreq_get_cur_volt(TARGET_DEFAULT);
	unsigned int vsram = gpufreq_get_cur_vsram(TARGET_DEFAULT);

	ret = ret || freq != opp->freq || volt != opp->volt || vsram != opp->vsram;
	pr_info("gpu-vm: opp %d freq %u volt %u vsram %u %s\n", index, freq, volt, vsram,
		ret ? "salah" : "benar");
	return ret;
}

static int __init gpu_vm_init(void)
{
	int i, wrong = 0, count = gpufreq_get_opp_num(TARGET_DEFAULT);

	/* Mati dan hidup berulang, karena GPU melakukannya setiap kali idle. */
	for (i = 0; i < count; i++) {
		if (gpufreq_power_control(GPU_PWR_ON) < 0)
			return -EIO;
		wrong += check(i);
		wrong += check(count - 1 - i);
		gpufreq_power_control(GPU_PWR_OFF);
	}
	pr_info("gpu-vm: selesai, %d titik, %d salah\n", count, wrong);
	return 0;
}
module_init(gpu_vm_init);

MODULE_DESCRIPTION("X666 VM GPU frequency test");
MODULE_LICENSE("GPL");
