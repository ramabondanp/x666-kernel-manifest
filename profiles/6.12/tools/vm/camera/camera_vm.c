// SPDX-License-Identifier: GPL-2.0-only
/*
 * Bus I2C, sensor, EEPROM, lensa dan regulator kamera tiruan untuk VM.
 * Sensor hanya menjawab saat semua pin dan catunya benar. Keadaan pin disadap
 * dari driver pinctrl HP. Modul ini tidak pernah dikemas.
 */
#include <linux/i2c.h>
#include <linux/kprobes.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/regulator/consumer.h>
#include <linux/regulator/driver.h>

#include "pinctrl-mtk-common-v2.h"

struct chip {
	const char *name;
	u8 bus, addr, addr_len;
	u16 id_reg, id;
	u8 id_len;
	s16 high[4], low[2];	/* pin, 0 menutup daftar */
	bool io;
};

static const struct chip chips[] = {
	{ "S5KJN1", 0, 0x10, 2, 0x0000, 0x38e1, 2, { 57, 60, 93, 94 }, .io = true },
	{ "GC08A3", 1, 0x12, 2, 0x03f0, 0x08a3, 2, { 54, 88, 132 }, .io = true },
	/* Urutan daya stock untuk GC6133 tidak menyalakan vcamio. */
	{ "GC6133", 2, 0x40, 1, 0xf0, 0x00ba, 1, { 94 }, { 57 } },
	{ "EEPROM", 0, 0x50, 2 },
	{ "AW8601W", 0, 0x0c, 1, 0, 0, 0, { 22 } },
};

struct bus {
	struct i2c_adapter adapter;
	struct regulator *io;
	u32 number;
};

static DECLARE_BITMAP(pin_output, 256);
static DECLARE_BITMAP(pin_level, 256);
static u16 pointer[ARRAY_SIZE(chips)];
static bool io_on, answered[ARRAY_SIZE(chips)];

/* mtk_hw_set_value(hw, desc, field, value) */
static int pin_set(struct kprobe *probe, struct pt_regs *regs)
{
	const struct mtk_pin_desc *desc = (void *)regs->regs[1];

	if (regs->regs[2] == PINCTRL_PIN_REG_DIR)
		assign_bit(desc->number, pin_output, regs->regs[3]);
	else if (regs->regs[2] == PINCTRL_PIN_REG_DO)
		assign_bit(desc->number, pin_level, regs->regs[3]);
	return 0;
}

static struct kprobe pin_probe = {
	.symbol_name = "mtk_hw_set_value",
	.pre_handler = pin_set,
};

static bool pin_high(int pin)
{
	return test_bit(pin, pin_output) && test_bit(pin, pin_level);
}

static bool powered(const struct chip *chip, struct bus *bus)
{
	int i, wrong = 0;

	for (i = 0; i < ARRAY_SIZE(chip->high) && chip->high[i]; i++)
		if (!pin_high(chip->high[i]))
			wrong = chip->high[i];
	for (i = 0; i < ARRAY_SIZE(chip->low) && chip->low[i]; i++)
		if (pin_high(chip->low[i]))
			wrong = chip->low[i];
	if (wrong)
		pr_info_ratelimited("camera-vm: %s mati, pin %d salah\n", chip->name, wrong);
	else if (chip->io && regulator_is_enabled(bus->io) <= 0)
		pr_info_ratelimited("camera-vm: %s mati, vcamio mati\n", chip->name);
	else
		return true;
	return false;
}

static u8 content(const struct chip *chip, u16 reg)
{
	int shift;

	if (!chip->id_len)
		return reg ^ reg >> 8 ^ 0xa5;
	shift = chip->id_len - 1 - (reg - chip->id_reg);
	return shift >= 0 && shift < chip->id_len ? chip->id >> 8 * shift : 0;
}

static int vm_xfer(struct i2c_adapter *adapter, struct i2c_msg *msgs, int count)
{
	struct bus *bus = container_of(adapter, struct bus, adapter);
	int i, j, n;

	for (i = 0; i < count; i++) {
		for (n = 0; n < ARRAY_SIZE(chips); n++)
			if (chips[n].bus == bus->number && chips[n].addr == msgs[i].addr)
				break;
		if (n == ARRAY_SIZE(chips) || !powered(&chips[n], bus))
			return -ENXIO;
		if (!answered[n]) {
			answered[n] = true;
			pr_info("camera-vm: %s menjawab di bus %u\n", chips[n].name, bus->number);
		}
		if (msgs[i].flags & I2C_M_RD) {
			for (j = 0; j < msgs[i].len; j++)
				msgs[i].buf[j] = content(&chips[n], pointer[n]++);
		} else if (msgs[i].len >= chips[n].addr_len) {
			pointer[n] = chips[n].addr_len == 2 ?
				msgs[i].buf[0] << 8 | msgs[i].buf[1] : msgs[i].buf[0];
			if (chips[n].addr == 0x0c && msgs[i].len == 3)
				pr_info("camera-vm: lensa ke %u\n",
					msgs[i].buf[1] << 8 | msgs[i].buf[2]);
		}
	}
	return count;
}

static u32 vm_func(struct i2c_adapter *adapter)
{
	return I2C_FUNC_I2C;
}

static const struct i2c_algorithm algorithm = {
	.master_xfer = vm_xfer, .functionality = vm_func,
};

static int io_enable(struct regulator_dev *rdev)
{
	io_on = true;
	return 0;
}

static int io_disable(struct regulator_dev *rdev)
{
	io_on = false;
	return 0;
}

static int io_is_enabled(struct regulator_dev *rdev)
{
	return io_on;
}

static const struct regulator_ops io_ops = {
	.enable = io_enable, .disable = io_disable, .is_enabled = io_is_enabled,
	.list_voltage = regulator_list_voltage_linear,
	.map_voltage = regulator_map_voltage_linear,
	.set_voltage_sel = NULL,
};

static const struct regulator_desc io_desc = {
	.name = "vcamio", .of_match = "vcamio", .ops = &io_ops, .owner = THIS_MODULE,
	.type = REGULATOR_VOLTAGE, .fixed_uV = 1800000, .n_voltages = 1, .min_uV = 1800000,
};

static int vm_probe(struct platform_device *pdev)
{
	struct regulator_config config = { .dev = &pdev->dev };
	struct bus *bus;

	if (of_get_child_by_name(pdev->dev.of_node, "vcamio"))
		return PTR_ERR_OR_ZERO(devm_regulator_register(&pdev->dev, &io_desc, &config));

	bus = devm_kzalloc(&pdev->dev, sizeof(*bus), GFP_KERNEL);
	if (!bus)
		return -ENOMEM;
	bus->io = devm_regulator_get(&pdev->dev, "io");
	if (IS_ERR(bus->io))
		return PTR_ERR(bus->io);
	of_property_read_u32(pdev->dev.of_node, "x666,bus", &bus->number);
	bus->adapter.owner = THIS_MODULE;
	bus->adapter.algo = &algorithm;
	bus->adapter.dev.parent = &pdev->dev;
	bus->adapter.dev.of_node = pdev->dev.of_node;
	strscpy(bus->adapter.name, "camera-vm", sizeof(bus->adapter.name));
	return devm_i2c_add_adapter(&pdev->dev, &bus->adapter);
}

static const struct of_device_id ids[] = { { .compatible = "x666,camera-vm" }, { } };

static struct platform_driver driver = {
	.probe = vm_probe,
	.driver = { .name = "camera-vm", .of_match_table = ids },
};

static int __init vm_init(void)
{
	int ret = register_kprobe(&pin_probe);

	return ret ? ret : platform_driver_register(&driver);
}
module_init(vm_init);

MODULE_DESCRIPTION("X666 camera VM test hardware");
MODULE_LICENSE("GPL");
