// SPDX-License-Identifier: GPL-2.0-only
/*
 * IOMMU, larb dan GCE tiruan untuk uji codec di VM. Tiap domain memakai rentang
 * alamat MT6833. Pemetaan hanya dicatat karena VM tidak punya hardware yang
 * memakainya. Register GCE ada di RAM. Dari perintah yang masuk hanya penyalinan
 * register encoder ke RAM yang dijalankan, lalu semuanya dinyatakan selesai.
 * Modul ini tidak pernah dikemas.
 */
#include <linux/delay.h>
#include <linux/interrupt.h>
#include <linux/iommu.h>
#include <linux/kprobes.h>
#include <linux/kthread.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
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

	return fwspec && fwspec->iommu_fwnode == iommu.fwnode ? &iommu : ERR_PTR(-ENODEV);
}

static int vm_xlate(struct device *dev, const struct of_phandle_args *args)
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

/* Register GCE, sama dengan mtk-cmdq-mailbox-ext.c */
#define GCE_IRQ_STATUS		0x10
#define GCE_THREAD(n)		(0x100 + (n) * 0x80)
#define GCE_THREADS		24
#define THR_WARM_RESET		0x00
#define THR_ENABLE		0x04
#define THR_IRQ_STATUS		0x10
#define THR_PC			0x20
#define THR_END			0x24

static void __iomem *gce;
static int gce_irq;

#define VENC_BASE		0x1702
#define VENC_SIZE		0x98	/* panjang hasil dalam byte */

/* Salin register encoder ke alamat yang diminta. Semua terbaca 0 selain panjang. */
static void gce_copy(u64 *inst, u64 *end)
{
	u32 high = 0, source = 0, value = 0;

	for (; inst < end; inst++) {
		switch (*inst >> 48) {
		case 0xa080:
			high = *inst & 0xffff;
			break;
		case 0x8080:
			source = *inst >> 16 & 0xfffc;
			value = high == VENC_BASE && source == VENC_SIZE ? 1000 : 0;
			break;
		case 0x9040:
			*(u32 *)phys_to_virt(high << 16 | (*inst >> 32 & 0xfffc)) = value;
			break;
		}
	}
}

/* Selesaikan satu perintah tiap putaran: satu baris status untuk semua utas. */
static int gce_run(void *data)
{
	while (!kthread_should_stop()) {
		int i;

		usleep_range(2000, 3000);
		for (i = 0; i < GCE_THREADS; i++) {
			void __iomem *thread = gce + GCE_THREAD(i);
			u32 end = readl(thread + THR_END), pc = readl(thread + THR_PC);

			if (!(readl(thread + THR_ENABLE) & 1) || !end ||
			    pc == end)
				continue;
			/* Alamat program dalam kelipatan 8, satu halaman tiap potong. */
			if (pc && pc >> 9 == end >> 9)
				gce_copy(phys_to_virt((u64)pc << 3),
					 phys_to_virt((u64)end << 3));
			pr_info("codec-vm gce: utas %d selesai\n", i);
			writel(end, thread + THR_PC);
			writel(1, thread + THR_IRQ_STATUS);
			writel(~BIT(i), gce + GCE_IRQ_STATUS);
			irq_set_irqchip_state(gce_irq, IRQCHIP_STATE_PENDING, true);
			break;
		}
	}
	return 0;
}

/* RAM tidak menghapus bit reset sendiri, jadi driver mengira reset gagal. */
static int gce_reset_done(struct kretprobe_instance *ri, struct pt_regs *regs)
{
	regs_set_return_value(regs, 0);
	return 0;
}
NOKPROBE_SYMBOL(gce_reset_done);

static struct kretprobe gce_reset = {
	.handler = gce_reset_done,
	.kp.symbol_name = "cmdq_thread_reset",
	.maxactive = 16,
};

static int gce_start(void)
{
	struct device_node *node = of_find_compatible_node(NULL, NULL, "mediatek,mt6833-gce");
	struct task_struct *task;
	int ret;

	if (!node)
		return -ENODEV;
	gce = of_iomap(node, 0);
	gce_irq = of_irq_get(node, 0);
	of_node_put(node);
	if (!gce || gce_irq <= 0)
		return -ENXIO;
	ret = register_kretprobe(&gce_reset);
	if (ret) {
		iounmap(gce);
		/* driver GCE belum dimuat */
		return ret == -ENOENT ? -EPROBE_DEFER : ret;
	}
	task = kthread_run(gce_run, NULL, "gce-vm");
	return PTR_ERR_OR_ZERO(task);
}

static int codec_vm_probe(struct platform_device *pdev)
{
	if (of_property_present(pdev->dev.of_node, "gce"))
		return gce_start();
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

MODULE_DESCRIPTION("IOMMU, larb dan GCE tiruan untuk VM");
MODULE_LICENSE("GPL");
