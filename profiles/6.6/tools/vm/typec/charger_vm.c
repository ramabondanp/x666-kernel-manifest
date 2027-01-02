// SPDX-License-Identifier: GPL-2.0-only
/* Charger tiruan untuk VM. Modul ini tidak pernah dikemas. */
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/power_supply.h>

#include "charger_class.h"

static int online;

static enum power_supply_property props[] = {
	POWER_SUPPLY_PROP_ONLINE, POWER_SUPPLY_PROP_TYPE,
};

static int get_prop(struct power_supply *psy, enum power_supply_property psp,
		    union power_supply_propval *val)
{
	if (psp == POWER_SUPPLY_PROP_ONLINE)
		val->intval = online;
	else
		val->intval = online ? POWER_SUPPLY_TYPE_USB : POWER_SUPPLY_TYPE_UNKNOWN;
	return 0;
}

/* Chip asli menjalankan BC1.2 di sini, lalu melaporkan komputer. */
static int set_prop(struct power_supply *psy, enum power_supply_property psp,
		    const union power_supply_propval *val)
{
	online = val->intval;
	pr_info("typec-vm: charger online %d\n", online);
	power_supply_changed(psy);
	return 0;
}

static const struct power_supply_desc charger = {
	.name = "primary_chg",
	.type = POWER_SUPPLY_TYPE_USB,
	.properties = props,
	.num_properties = ARRAY_SIZE(props),
	.get_property = get_prop,
	.set_property = set_prop,
};

static const struct charger_ops charger_ops;
static const struct charger_properties charger_props = { .alias_name = "vm" };

static int charger_vm_probe(struct platform_device *pdev)
{
	struct power_supply_config cfg = { .of_node = pdev->dev.of_node };
	struct power_supply *psy;

	psy = devm_power_supply_register(&pdev->dev, &charger, &cfg);
	if (IS_ERR(psy))
		return PTR_ERR(psy);
	return PTR_ERR_OR_ZERO(charger_device_register("primary_chg", &pdev->dev, NULL,
						       &charger_ops, &charger_props));
}

static const struct of_device_id ids[] = { { .compatible = "x666,charger-vm" }, {} };

static struct platform_driver charger_vm = {
	.probe = charger_vm_probe,
	.driver = { .name = "charger-vm", .of_match_table = ids, .suppress_bind_attrs = true },
};
module_driver(charger_vm, platform_driver_register, platform_driver_unregister);

MODULE_DESCRIPTION("X666 VM charger");
MODULE_LICENSE("GPL");
