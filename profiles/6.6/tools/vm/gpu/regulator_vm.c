// SPDX-License-Identifier: GPL-2.0-only
/* Regulator GPU tiruan untuk VM. Modul ini tidak pernah dikemas. */
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/regulator/driver.h>
#include <linux/regulator/of_regulator.h>

#define MIN_UV 400000
#define STEP_UV 6250

static int selector[2] = { 56, 56 };	/* 750 mV */
static bool enabled[2];

static int vm_enable(struct regulator_dev *rdev)
{
	enabled[rdev_get_id(rdev)] = true;
	return 0;
}

static int vm_disable(struct regulator_dev *rdev)
{
	enabled[rdev_get_id(rdev)] = false;
	return 0;
}

static int vm_is_enabled(struct regulator_dev *rdev)
{
	return enabled[rdev_get_id(rdev)];
}

static int vm_set(struct regulator_dev *rdev, unsigned int value)
{
	selector[rdev_get_id(rdev)] = value;
	return 0;
}

static int vm_get(struct regulator_dev *rdev)
{
	return selector[rdev_get_id(rdev)];
}

static const struct regulator_ops ops = {
	.enable = vm_enable,
	.disable = vm_disable,
	.is_enabled = vm_is_enabled,
	.list_voltage = regulator_list_voltage_linear,
	.map_voltage = regulator_map_voltage_linear,
	.set_voltage_sel = vm_set,
	.get_voltage_sel = vm_get,
};

#define DESC(index, node) { \
	.name = node, .of_match = node, .id = index, .ops = &ops, \
	.type = REGULATOR_VOLTAGE, .owner = THIS_MODULE, \
	.min_uV = MIN_UV, .uV_step = STEP_UV, .n_voltages = 144, \
}

static const struct regulator_desc descs[] = { DESC(0, "vgpu"), DESC(1, "vsram") };

static int regulator_vm_probe(struct platform_device *pdev)
{
	struct regulator_config cfg = { .dev = &pdev->dev };
	struct regulator_dev *rdev;
	int i;

	for (i = 0; i < ARRAY_SIZE(descs); i++) {
		rdev = devm_regulator_register(&pdev->dev, &descs[i], &cfg);
		if (IS_ERR(rdev))
			return PTR_ERR(rdev);
	}
	return 0;
}

static const struct of_device_id ids[] = { { .compatible = "x666,regulator-vm" }, {} };

static struct platform_driver regulator_vm = {
	.probe = regulator_vm_probe,
	.driver = { .name = "regulator-vm", .of_match_table = ids, .suppress_bind_attrs = true },
};
module_driver(regulator_vm, platform_driver_register, platform_driver_unregister);

MODULE_DESCRIPTION("X666 VM GPU regulators");
MODULE_LICENSE("GPL");
