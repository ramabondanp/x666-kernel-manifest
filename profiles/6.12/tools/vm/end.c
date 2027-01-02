// SPDX-License-Identifier: GPL-2.0-only
/* Pengganti init stock pada uji muat modul. Beri waktu kerja tunda lalu mati. */
#include <linux/reboot.h>

int main(void)
{
	sleep(8);
	reboot(LINUX_REBOOT_CMD_RESTART);
	return 1;
}
