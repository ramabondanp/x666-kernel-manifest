// SPDX-License-Identifier: GPL-2.0-only
/*
 * Kirim firmware sentuh lewat kode SPI driver yang asli saat tidak ada lagi
 * memori berurutan. Pengendali SPI tiruan meminta buffer terima seperti MT6833.
 */
#include <linux/dma-mapping.h>
#include <linux/module.h>
#include <linux/spi/spi.h>

#include "omnivision_tcm_spi.c"

#define FIRMWARE	(157 * 1024)
#define ORDER		6

static LIST_HEAD(hog);
static u32 sent;

static bool touch_vm_can_dma(struct spi_controller *ctlr, struct spi_device *spi,
			     struct spi_transfer *xfer)
{
	return xfer->len > 32;
}

static int touch_vm_transfer(struct spi_controller *ctlr, struct spi_device *spi,
			     struct spi_transfer *xfer)
{
	const u8 *tx = xfer->tx_buf;

	if (!tx || !xfer->rx_buf || tx[0] != 0x45 || tx[xfer->len - 1] != 0xa5)
		return -EIO;
	memset(xfer->rx_buf, 0xff, xfer->len);
	sent = xfer->len;
	return 0;
}

static int touch_vm_probe(struct platform_device *pdev)
{
	struct spi_board_info info = { .modalias = "touch-vm", .max_speed_hz = 1000000 };
	static struct ovt_tcm_board_data bdata;
	static struct ovt_tcm_hw_interface hw = { .bdata = &bdata };
	static struct platform_device child;
	struct spi_controller *ctlr;
	struct spi_device *spi;
	struct ovt_tcm_hcd *hcd;
	struct page *page, *next;
	int ret, first, second, count = 0;
	u8 *data;

	hcd = devm_kzalloc(&pdev->dev, sizeof(*hcd), GFP_KERNEL);
	data = devm_kzalloc(&pdev->dev, FIRMWARE, GFP_KERNEL);
	ctlr = devm_spi_alloc_master(&pdev->dev, 0);
	if (!hcd || !data || !ctlr)
		return -ENOMEM;
	ret = dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(36));
	if (ret)
		return ret;
	ctlr->bus_num = -1;
	ctlr->num_chipselect = 1;
	ctlr->flags = SPI_CONTROLLER_MUST_RX | SPI_CONTROLLER_MUST_TX;
	ctlr->can_dma = touch_vm_can_dma;
	ctlr->transfer_one = touch_vm_transfer;
	ret = devm_spi_register_controller(&pdev->dev, ctlr);
	if (ret)
		return ret;
	spi = spi_new_device(ctlr, &info);
	if (!spi)
		return -ENODEV;
	child.dev.parent = &spi->dev;
	hcd->pdev = &child;
	hcd->hw_if = &hw;
	mutex_init(&hcd->io_ctrl_mutex);
	data[0] = 0x45;
	data[FIRMWARE - 1] = 0xa5;

	first = ovt_tcm_spi_write(hcd, data, FIRMWARE);
	/* Inti SPI membuang buffernya sesudah antrean kosong. */
	msleep(100);
	while ((page = alloc_pages(GFP_KERNEL | __GFP_NOWARN | __GFP_NORETRY, ORDER))) {
		list_add(&page->lru, &hog);
		count++;
	}
	sent = 0;
	second = ovt_tcm_spi_write(hcd, data, FIRMWARE);
	list_for_each_entry_safe(page, next, &hog, lru) {
		list_del(&page->lru);
		__free_pages(page, ORDER);
	}
	pr_info("touch-vm: %s pertama %d, memori terpecah %d (%d blok ditahan), terkirim %u\n",
		first == FIRMWARE && second == FIRMWARE && sent == FIRMWARE && count > 100 ?
		"LULUS" : "SALAH", first, second, count, sent);
	spi_unregister_device(spi);
	return 0;
}

static const struct of_device_id touch_vm_match[] = {
	{ .compatible = "x666,touch-vm" },
	{ }
};
MODULE_DEVICE_TABLE(of, touch_vm_match);

static struct platform_driver touch_vm_driver = {
	.probe = touch_vm_probe,
	.driver = { .name = "touch-vm", .of_match_table = touch_vm_match,
		    .suppress_bind_attrs = true },
};
module_platform_driver(touch_vm_driver);

MODULE_DESCRIPTION("Uji pengiriman firmware sentuh di VM");
MODULE_LICENSE("GPL");
