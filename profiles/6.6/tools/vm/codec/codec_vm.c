// SPDX-License-Identifier: GPL-2.0-only
/*
 * IOMMU dan larb tiruan untuk uji codec di VM. Tiap domain memakai rentang
 * alamat MT6833. Pemetaan hanya dicatat karena VM tidak punya hardware yang
 * memakainya.
 * Modul ini tidak pernah dikemas.
 */
#include <linux/iommu.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_runtime.h>
#include <linux/slab.h>
#include <linux/xarray.h>

#define ID_TO_DOMAIN(id) ((id) >> 16 & 0xf)

/* layar, codec, MDP dan kamera, CCU0, CCU1 */
static const struct { u64 base, size; } regions[] = {
	{ 0, SZ_4G }, { SZ_4G, SZ_4G }, { SZ_4G * 2, SZ_4G },
	{ 0x240000000, SZ_64M }, { 0x244000000, SZ_64M },
};

static DEFINE_XARRAY(pages);
static struct iommu_device iommu;
static struct iommu_group *groups[ARRAY_SIZE(regions)];
static const struct iommu_ops ops;

static int vm_attach(struct iommu_domain *domain, struct device *dev)
{
	unsigned int id = ID_TO_DOMAIN(dev_iommu_fwspec_get(dev)->ids[0]);

	domain->geometry.aperture_start = regions[id].base;
	domain->geometry.aperture_end = regions[id].base + regions[id].size - 1;
	domain->geometry.force_aperture = true;
	return 0;
}

static void vm_free(struct iommu_domain *domain)
{
	kfree(domain);
}

static struct iommu_domain *vm_alloc(unsigned int type)
{
	if (type != IOMMU_DOMAIN_DMA)
		return NULL;
	return kzalloc(sizeof(struct iommu_domain), GFP_KERNEL);
}

static int vm_map(struct iommu_domain *domain, unsigned long iova, phys_addr_t pa,
		  size_t size, size_t count, int prot, gfp_t gfp, size_t *mapped)
{
	size_t done;

	for (done = 0; done < size * count; done += PAGE_SIZE)
		if (xa_err(xa_store(&pages, (iova + done) >> PAGE_SHIFT,
				    xa_mk_value((pa + done) >> PAGE_SHIFT), gfp)))
			break;
	*mapped = done;
	return done ? 0 : -ENOMEM;
}

static size_t vm_unmap(struct iommu_domain *domain, unsigned long iova, size_t size,
		       size_t count, struct iommu_iotlb_gather *gather)
{
	size_t done;

	for (done = 0; done < size * count; done += PAGE_SIZE)
		xa_erase(&pages, (iova + done) >> PAGE_SHIFT);
	return size * count;
}

static phys_addr_t vm_phys(struct iommu_domain *domain, dma_addr_t iova)
{
	void *page = xa_load(&pages, iova >> PAGE_SHIFT);

	return page ? PFN_PHYS(xa_to_value(page)) + offset_in_page(iova) : 0;
}

static struct iommu_group *vm_group(struct device *dev)
{
	unsigned int id = ID_TO_DOMAIN(dev_iommu_fwspec_get(dev)->ids[0]);

	if (id >= ARRAY_SIZE(regions))
		return ERR_PTR(-EINVAL);
	if (!groups[id]) {
		groups[id] = iommu_group_alloc();
		if (IS_ERR(groups[id]))
			return xchg(&groups[id], NULL);
	}
	/* Acuan pertama tetap dipegang, perangkat bisa gagal dan dilepas. */
	iommu_group_ref_get(groups[id]);
	return groups[id];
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
	.probe_device = vm_probe_device,
	.device_group = vm_group,
	.of_xlate = vm_xlate,
	.owner = THIS_MODULE,
	.pgsize_bitmap = PAGE_SIZE,
	.default_domain_ops = &(const struct iommu_domain_ops) {
		.attach_dev = vm_attach,
		.map_pages = vm_map,
		.unmap_pages = vm_unmap,
		.iova_to_phys = vm_phys,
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
