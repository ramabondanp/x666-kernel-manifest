// SPDX-License-Identifier: GPL-2.0-only
/*
 * Mailbox aman tiruan yang baru siap setelah semua driver codec dimuat. Device
 * yang membutuhkannya ikut terlambat, seperti di HP.
 */
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/platform_device.h>

static int late_vm_probe(struct platform_device *pdev)
{
	dev_info(&pdev->dev, "siap\n");
	return 0;
}

static const struct of_device_id late_vm_match[] = {
	{ .compatible = "x666,late-vm" },
	{ }
};
MODULE_DEVICE_TABLE(of, late_vm_match);

static struct platform_driver late_vm_driver = {
	.probe = late_vm_probe,
	.driver = { .name = "late-vm", .of_match_table = late_vm_match },
};
module_platform_driver(late_vm_driver);

MODULE_DESCRIPTION("Mailbox tiruan yang terlambat untuk VM");
MODULE_LICENSE("GPL");
