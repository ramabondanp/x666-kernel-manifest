// SPDX-License-Identifier: GPL-2.0-only
/*
 * PMIC tiruan untuk driver baterai MT6359P di VM. Baterai dikosongkan jauh
 * lebih cepat daripada di HP supaya persennya turun selama uji.
 */
#include <linux/iio/iio.h>
#include <linux/irq.h>
#include <linux/irqdomain.h>
#include <linux/mfd/mt6359p/registers.h>
#include <linux/mfd/mt6397/core.h>
#include <linux/module.h>
#include <linux/nvmem-provider.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>

#define RAW_PER_MAH	11765
#define BOOT_MV		3950

static int rate = 20;
module_param(rate, int, 0644);
MODULE_PARM_DESC(rate, "mAh yang dikeluarkan per detik, negatif berarti diisi");

static const char * const irq_names[] = {
	"COULOMB_H", "COULOMB_L", "VBAT_H", "VBAT_L", "NAFG", "BAT_OUT", "ZCV",
	"FG_N_CHARGE_L", "FG_IAVG_H", "FG_IAVG_L", "BAT_TMP_H", "BAT_TMP_L",
};

struct battery_vm {
	struct mt6397_chip chip;
	struct irq_domain *domain;
	struct delayed_work work;
	u16 regs[0x4000];
	u8 nvmem[4];
	int car;	/* seperti register: 1 mAh = RAW_PER_MAH */
	int used;	/* mAh sejak boot */
};

static int battery_vm_read(void *context, unsigned int reg, unsigned int *val)
{
	struct battery_vm *vm = context;
	unsigned int mv = (BOOT_MV - vm->used / 4) * 32768 / 9000;

	*val = vm->regs[reg / 2];
	if (reg == PMIC_FG_LATCHDATA_ST_ADDR) {
		*val &= ~(PMIC_FG_LATCHDATA_ST_MASK << PMIC_FG_LATCHDATA_ST_SHIFT);
		if (vm->regs[PMIC_FG_SW_READ_PRE_ADDR / 2] &
		    PMIC_FG_SW_READ_PRE_MASK << PMIC_FG_SW_READ_PRE_SHIFT)
			*val |= 1 << PMIC_FG_LATCHDATA_ST_SHIFT;
	} else if (reg == PMIC_FG_CAR_15_00_ADDR) {
		*val = (u32)vm->car & 0xffff;
	} else if (reg == PMIC_FG_CAR_31_16_ADDR) {
		*val = (u32)vm->car >> 16;
	} else if (reg == PMIC_FG_CURRENT_OUT_ADDR) {
		*val = rate > 0 ? 65535 - 819 : rate ? 819 : 0;	/* 500 mA */
	} else if (reg == PMIC_AUXADC_ADC_OUT_PWRON_PCHR_ADDR) {
		*val = 0x8000 | mv;
	}
	return 0;
}

static int battery_vm_write(void *context, unsigned int reg, unsigned int val)
{
	struct battery_vm *vm = context;

	vm->regs[reg / 2] = val;
	return 0;
}

static const struct regmap_config battery_vm_regmap = {
	.reg_bits = 16,
	.val_bits = 16,
	.reg_stride = 2,
	.max_register = 0x7ffe,
	.reg_read = battery_vm_read,
	.reg_write = battery_vm_write,
};

static int battery_vm_adc(struct iio_dev *iio, struct iio_chan_spec const *chan,
			  int *val, int *val2, long mask)
{
	struct battery_vm *vm = *(struct battery_vm **)iio_priv(iio);

	/* Kanal 3 adalah NTC pada pembagi 1,8 V, 900 mV berarti 25 derajat. */
	*val = chan->channel == 3 ? 900 : chan->channel == 16 ? 100 : BOOT_MV - vm->used / 4;
	return IIO_VAL_INT;
}

static const struct iio_info battery_vm_iio = { .read_raw = battery_vm_adc };

static int battery_vm_nvmem(void *priv, unsigned int at, void *val, size_t bytes)
{
	memcpy(val, ((struct battery_vm *)priv)->nvmem + at, bytes);
	return 0;
}

static int battery_vm_nvmem_write(void *priv, unsigned int at, void *val, size_t bytes)
{
	memcpy(((struct battery_vm *)priv)->nvmem + at, val, bytes);
	return 0;
}

static void battery_vm_work(struct work_struct *work)
{
	struct battery_vm *vm = container_of(work, struct battery_vm, work.work);

	vm->used += rate;
	vm->car -= rate * RAW_PER_MAH;
	/* Layanan coulomb membandingkan sendiri nilainya dengan semua batas. */
	generic_handle_irq_safe(irq_find_mapping(vm->domain, rate > 0));
	schedule_delayed_work(&vm->work, HZ);
}

static int battery_vm_irq_map(struct irq_domain *domain, unsigned int irq, irq_hw_number_t hw)
{
	irq_set_chip_and_handler(irq, &dummy_irq_chip, handle_simple_irq);
	return 0;
}

static const struct irq_domain_ops battery_vm_irqs = { .map = battery_vm_irq_map };

static int battery_vm_probe(struct platform_device *pdev)
{
	static struct iio_chan_spec channels[17];
	struct resource res[ARRAY_SIZE(irq_names)] = {};
	struct device *dev = &pdev->dev;
	struct device_node *gauge = of_get_child_by_name(dev->of_node, "mtk-gauge");
	struct nvmem_config nvmem = {
		.dev = dev, .name = "battery-vm", .size = 4, .word_size = 1, .stride = 1,
		.add_legacy_fixed_of_cells = true, .reg_read = battery_vm_nvmem, .reg_write = battery_vm_nvmem_write,
	};
	struct platform_device_info info = {
		.parent = dev, .name = "mt6359p-gauge", .fwnode = of_fwnode_handle(gauge),
		.res = res, .num_res = ARRAY_SIZE(res),
	};
	struct battery_vm *vm;
	struct iio_dev *iio;
	int i, ret;

	vm = devm_kzalloc(dev, sizeof(*vm), GFP_KERNEL);
	iio = devm_iio_device_alloc(dev, sizeof(vm));
	if (!vm || !iio)
		return -ENOMEM;
	platform_set_drvdata(pdev, vm);
	vm->chip.dev = dev;
	vm->chip.regmap = devm_regmap_init(dev, NULL, vm, &battery_vm_regmap);
	if (IS_ERR(vm->chip.regmap))
		return PTR_ERR(vm->chip.regmap);
	nvmem.priv = vm;
	if (IS_ERR(devm_nvmem_register(dev, &nvmem)))
		return -ENODEV;

	*(struct battery_vm **)iio_priv(iio) = vm;
	for (i = 0; i < ARRAY_SIZE(channels); i++) {
		channels[i].type = IIO_VOLTAGE;
		channels[i].indexed = 1;
		channels[i].channel = i;
		channels[i].info_mask_separate = BIT(IIO_CHAN_INFO_PROCESSED);
	}
	iio->name = "battery-vm";
	iio->info = &battery_vm_iio;
	iio->channels = channels;
	iio->num_channels = ARRAY_SIZE(channels);
	ret = devm_iio_device_register(dev, iio);
	if (ret)
		return ret;

	vm->domain = irq_domain_add_linear(NULL, ARRAY_SIZE(res), &battery_vm_irqs, vm);
	if (!vm->domain)
		return -ENOMEM;
	for (i = 0; i < ARRAY_SIZE(res); i++)
		res[i] = (struct resource)DEFINE_RES_IRQ_NAMED(
			irq_create_mapping(vm->domain, i), irq_names[i]);
	if (!gauge || IS_ERR(platform_device_register_full(&info)))
		return -ENODEV;
	INIT_DELAYED_WORK(&vm->work, battery_vm_work);
	schedule_delayed_work(&vm->work, HZ);
	dev_info(dev, "PMIC tiruan siap\n");
	return 0;
}

static const struct of_device_id battery_vm_match[] = {
	{ .compatible = "x666,battery-vm" },
	{ }
};
MODULE_DEVICE_TABLE(of, battery_vm_match);

static struct platform_driver battery_vm_driver = {
	.probe = battery_vm_probe,
	.driver = { .name = "battery-vm", .of_match_table = battery_vm_match,
		    .suppress_bind_attrs = true },
};
module_platform_driver(battery_vm_driver);

MODULE_DESCRIPTION("PMIC dan baterai tiruan untuk VM");
MODULE_LICENSE("GPL");
