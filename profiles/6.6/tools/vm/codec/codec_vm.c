// SPDX-License-Identifier: GPL-2.0-only
/*
 * IOMMU dan larb tiruan untuk uji codec di VM. Alamat tidak diterjemahkan.
 * Modul ini tidak pernah dikemas.
 */
#include <linux/iommu.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_runtime.h>
#include <linux/slab.h>

static struct iommu_device iommu;
static const struct iommu_ops ops;

static int vm_attach(struct iommu_domain *domain, struct device *dev)
{
	return 0;
}

static void vm_free(struct iommu_domain *domain)
{
	kfree(domain);
}

static struct iommu_domain *vm_alloc(unsigned int type)
{
	if (type != IOMMU_DOMAIN_IDENTITY)
		return NULL;
	return kzalloc(sizeof(struct iommu_domain), GFP_KERNEL);
}

static int vm_type(struct device *dev)
{
	return IOMMU_DOMAIN_IDENTITY;
}

static struct iommu_device *vm_probe_device(struct device *dev)
{
	struct iommu_fwspec *fwspec = dev_iommu_fwspec_get(dev);

	return fwspec && fwspec->ops == &ops ? &iommu : ERR_PTR(-ENODEV);
}

static int vm_xlate(struct device *dev, struct of_phandle_args *args)
{
	return iommu_fwspec_add_ids(dev, args->args, 1);
}

static const struct iommu_ops ops = {
	.domain_alloc = vm_alloc,
	.def_domain_type = vm_type,
	.probe_device = vm_probe_device,
	.device_group = generic_device_group,
	.of_xlate = vm_xlate,
	.owner = THIS_MODULE,
	.pgsize_bitmap = PAGE_SIZE,
	.default_domain_ops = &(const struct iommu_domain_ops) {
		.attach_dev = vm_attach,
		.free = vm_free,
	},
};

static int codec_vm_probe(struct platform_device *pdev)
{
	if (of_property_present(pdev->dev.of_node, "#iommu-cells")) {
		iommu_device_sysfs_add(&iommu, &pdev->dev, NULL, "iommu-vm");
		return iommu_device_register(&iommu, &ops, &pdev->dev);
	}
	platform_set_drvdata(pdev, pdev);
	return devm_pm_runtime_enable(&pdev->dev);
}

static int vm_resume(struct device *dev)
{
	dev_info(dev, "larb nyala\n");
	return 0;
}

static int vm_suspend(struct device *dev)
{
	dev_info(dev, "larb mati\n");
	return 0;
}

static const struct dev_pm_ops pm = { RUNTIME_PM_OPS(vm_suspend, vm_resume, NULL) };
static const struct of_device_id ids[] = { { .compatible = "x666,codec-vm" }, {} };

static struct platform_driver codec_vm = {
	.probe = codec_vm_probe,
	.driver = {
		.name = "codec-vm",
		.of_match_table = ids,
		.pm = pm_ptr(&pm),
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(codec_vm);

MODULE_DESCRIPTION("IOMMU dan larb tiruan untuk VM");
MODULE_LICENSE("GPL");
