// SPDX-License-Identifier: GPL-2.0-only
/* Charger tiruan untuk VM. Modul ini tidak pernah dikemas. */
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/power_supply.h>

#include "charger_class.h"

static int online, plugs;

static enum power_supply_property props[] = {
	POWER_SUPPLY_PROP_ONLINE, POWER_SUPPLY_PROP_TYPE, POWER_SUPPLY_PROP_USB_TYPE,
};

static int get_prop(struct power_supply *psy, enum power_supply_property psp,
		    union power_supply_propval *val)
{
	bool computer = plugs == 1;

	switch (psp) {
	case POWER_SUPPLY_PROP_ONLINE:
		val->intval = online;
		break;
	case POWER_SUPPLY_PROP_USB_TYPE:
		val->intval = !online ? POWER_SUPPLY_USB_TYPE_UNKNOWN :
			computer ? POWER_SUPPLY_USB_TYPE_SDP : POWER_SUPPLY_USB_TYPE_DCP;
		break;
	default:
		val->intval = !online ? POWER_SUPPLY_TYPE_UNKNOWN :
			computer ? POWER_SUPPLY_TYPE_USB : POWER_SUPPLY_TYPE_USB_DCP;
	}
	return 0;
}

/* Chip asli menjalankan BC1.2 di sini, lalu melaporkan komputer, kemudian charger. */
static int set_prop(struct power_supply *psy, enum power_supply_property psp,
		    const union power_supply_propval *val)
{
	online = val->intval;
	plugs += !!online;
	pr_info("typec-vm: charger online %d\n", online);
	power_supply_changed(psy);
	return 0;
}

static const enum power_supply_usb_type usb_types[] = {
	POWER_SUPPLY_USB_TYPE_UNKNOWN, POWER_SUPPLY_USB_TYPE_SDP, POWER_SUPPLY_USB_TYPE_DCP,
};

static const struct power_supply_desc charger = {
	.name = "primary_chg",
	.usb_types = usb_types,
	.num_usb_types = ARRAY_SIZE(usb_types),
	.type = POWER_SUPPLY_TYPE_UNKNOWN,
	.properties = props,
	.num_properties = ARRAY_SIZE(props),
	.get_property = get_prop,
	.set_property = set_prop,
};

static char *supplied_to[] = { "mtk-master-charger" };

/* Layanan health membaca jenis sekali saat mulai, lalu online tiap uevent. */
static int psy_event(struct notifier_block *nb, unsigned long event, void *data)
{
	struct power_supply *psy = data;
	union power_supply_propval val = {};

	if (psy->desc->type == POWER_SUPPLY_TYPE_MAINS ||
	    psy->desc->type == POWER_SUPPLY_TYPE_USB) {
		power_supply_get_property(psy, POWER_SUPPLY_PROP_ONLINE, &val);
		pr_info("typec-vm: Android %s online %d\n", psy->desc->name, val.intval);
	}
	return NOTIFY_OK;
}

static struct notifier_block psy_nb = { .notifier_call = psy_event };

static int set_charging_current(struct charger_device *chg, u32 uA)
{
	pr_info("typec-vm: arus baterai %u mA\n", uA / 1000);
	return 0;
}

static int set_input_current(struct charger_device *chg, u32 uA)
{
	pr_info("typec-vm: arus masuk %u mA\n", uA / 1000);
	return 0;
}

static int get_ibus(struct charger_device *chg, u32 *uA)
{
	*uA = 1000000;
	return 0;
}

static int get_vbus(struct charger_device *chg, u32 *uV)
{
	*uV = online ? 5000000 : 0;
	return 0;
}

static const struct charger_ops charger_ops = {
	.set_charging_current = set_charging_current,
	.set_input_current = set_input_current,
	.get_ibus_adc = get_ibus,
	.get_vbus_adc = get_vbus,
};
static const struct charger_properties charger_props = { .alias_name = "vm" };

static int charger_vm_probe(struct platform_device *pdev)
{
	struct power_supply_config cfg = {
		.of_node = pdev->dev.of_node,
		.supplied_to = supplied_to,
		.num_supplicants = ARRAY_SIZE(supplied_to),
	};
	struct power_supply *psy;

	psy = devm_power_supply_register(&pdev->dev, &charger, &cfg);
	if (IS_ERR(psy))
		return PTR_ERR(psy);
	power_supply_reg_notifier(&psy_nb);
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
