/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SMC_VM_H
#define SMC_VM_H

#include <linux/types.h>

/* Driver memakai fungsi ini sebagai pengganti instruksi SMC. */
#define MC_SMC_FASTCALL
int smc_fastcall(void *data, size_t size);

#endif
