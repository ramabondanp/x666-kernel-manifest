// SPDX-License-Identifier: GPL-2.0-only
/*
 * Tahan semua tulisan ke eMMC di RAM selama uji Android pertama.
 *
 * Lapis pertama mencegat bio ke setiap partisi. Tulisan disimpan per 4 KB di
 * RAM dan dibaca kembali dari sana, sehingga Android melihat partisi yang bisa
 * ditulis. Isi RAM hilang saat restart. Enkripsi dikerjakan sebelum titik ini
 * karena eMMC tidak punya mesin enkripsi, jadi yang disimpan adalah ciphertext.
 *
 * Lapis kedua membungkus operasi host eMMC dan menolak perintah tulis, hapus dan
 * kunci. Semua jalur lain ke eMMC berakhir di sana, termasuk ioctl, perangkat
 * eMMC utuh, partisi boot perangkat keras dan RPMB.
 *
 * Modul ini juga mengumpulkan pesan kernel yang penting dan mengakhiri uji lewat
 * crash, karena LK hanya menyimpan log setelah crash. Setelah Android berjalan,
 * SELinux tidak mengizinkan proses dari loader melakukannya. Modul tidak bisa
 * dilepas.
 */
#include <linux/blk-mq.h>
#include <linux/blkdev.h>
#include <linux/ctype.h>
#include <linux/delay.h>
#include <linux/kmsg_dump.h>
#include <linux/kthread.h>
#include <linux/mmc/card.h>
#include <linux/mmc/core.h>
#include <linux/mmc/host.h>
#include <linux/mmc/mmc.h>
#include <linux/module.h>
#include <linux/panic_notifier.h>
#include <linux/reboot.h>
#include <linux/scatterlist.h>
#include <linux/sizes.h>
#include <linux/vmalloc.h>
#include <linux/xarray.h>

#include "core.h"
#include "guard.h"

#undef pr_fmt
#define pr_fmt(fmt) "x666-ram: " fmt

#define CELL_SECTORS (PAGE_SIZE / SECTOR_SIZE)
/* Halaman cadangan untuk tulisan saat memori habis. */
#define RESERVE SZ_4K
#define SUMMARY (150 * SZ_1K)

static char *dev = "";
module_param(dev, charp, 0444);
MODULE_PARM_DESC(dev, "Nomor mayor:minor eMMC utuh");
static char *id = "";
module_param(id, charp, 0444);
MODULE_PARM_DESC(id, "Penanda image di log");
static unsigned int seconds;
module_param(seconds, uint, 0444);
MODULE_PARM_DESC(seconds, "Lama uji sebelum log disimpan lewat crash");
static unsigned int limit = 1024;
module_param(limit, uint, 0444);
MODULE_PARM_DESC(limit, "Batas tulisan di RAM dalam MB");

/* Halaman per 4 KB. page->private berisi bit sektor yang sudah ditulis. */
static DEFINE_XARRAY_FLAGS(cells, XA_FLAGS_LOCK_IRQ);
/* Semua di bawah ini dijaga kunci cells. */
static LIST_HEAD(reserve);
static unsigned int reserved;
static unsigned long used;
static atomic_t full, refused;

static struct bio_set clones;
static struct file *whole;
static struct block_device_operations fops;

static const struct mmc_host_ops *host_ops;
static struct mmc_host_ops guarded_ops;
static const struct mmc_cqe_ops *cqe_ops;
static struct mmc_cqe_ops guarded_cqe;

static bool reserve_page(struct page *page)
{
	if (reserved >= RESERVE)
		return false;
	list_add(&page->lru, &reserve);
	reserved++;
	return true;
}

static struct page *take_page(void)
{
	struct page *page = alloc_page(GFP_NOIO | __GFP_NORETRY | __GFP_NOWARN);

	if (page)
		return page;
	xa_lock_irq(&cells);
	page = list_first_entry_or_null(&reserve, struct page, lru);
	if (page) {
		list_del(&page->lru);
		reserved--;
	}
	xa_unlock_irq(&cells);
	return page ?: alloc_page(GFP_NOIO);
}

static int add_cell(unsigned long index)
{
	struct page *page;
	int ret;

	if (READ_ONCE(used) >= (unsigned long)limit << (20 - PAGE_SHIFT)) {
		atomic_inc(&full);
		return -ENOSPC;
	}
	page = take_page();
	if (!page)
		return -ENOMEM;
	set_page_private(page, 0);
	xa_lock_irq(&cells);
	ret = __xa_insert(&cells, index, page, GFP_NOIO);
	if (!ret)
		used++;
	xa_unlock_irq(&cells);
	if (ret)
		__free_page(page);
	return ret;
}

/* Salin satu potongan yang tidak melewati batas 4 KB. */
static void copy_cell(struct page *cell, char *data, unsigned int first,
		      unsigned int count, bool write)
{
	char *store = page_address(cell);
	unsigned long valid = page_private(cell);
	unsigned int i;

	if (write) {
		memcpy(store + first * SECTOR_SIZE, data, count * SECTOR_SIZE);
		set_page_private(cell, valid | GENMASK(first + count - 1, first));
		return;
	}
	for (i = 0; i < count; i++)
		if (valid & BIT(first + i))
			memcpy(data + i * SECTOR_SIZE,
			       store + (first + i) * SECTOR_SIZE, SECTOR_SIZE);
}

/* Tulis bio ke RAM, atau timpa hasil baca dengan isi RAM. */
static blk_status_t copy_bio(struct bio *bio, bool write)
{
	struct bvec_iter iter;
	struct bio_vec bv;

	bio_for_each_segment(bv, bio, iter) {
		sector_t sector = iter.bi_sector;
		unsigned int left = bv.bv_len / SECTOR_SIZE;
		char *data = bvec_kmap_local(&bv), *at = data;
		int ret = 0;

		while (left && !ret) {
			unsigned int first = sector % CELL_SECTORS;
			unsigned int count = min_t(unsigned int, left,
						   CELL_SECTORS - first);
			unsigned long flags;
			struct page *cell;

			xa_lock_irqsave(&cells, flags);
			cell = xa_load(&cells, sector / CELL_SECTORS);
			if (cell)
				copy_cell(cell, at, first, count, write);
			xa_unlock_irqrestore(&cells, flags);
			if (write && !cell) {
				ret = add_cell(sector / CELL_SECTORS);
				/* Penulis lain lebih dulu membuatnya. */
				if (ret == -EBUSY)
					ret = 0;
				continue;
			}
			sector += count;
			at += count * SECTOR_SIZE;
			left -= count;
		}
		kunmap_local(data);
		if (ret)
			return errno_to_blk_status(ret);
	}
	return BLK_STS_OK;
}

/* Isi yang dibuang tidak perlu disimpan lagi. */
static void discard(struct bio *bio)
{
	unsigned long first = DIV_ROUND_UP_SECTOR_T(bio->bi_iter.bi_sector, CELL_SECTORS);
	unsigned long end = bio_end_sector(bio) / CELL_SECTORS, index = first;
	struct page *cell;

	if (first >= end)
		return;
	for (;;) {
		bool keep;

		if (!xa_find(&cells, &index, end - 1, XA_PRESENT))
			break;
		xa_lock_irq(&cells);
		cell = __xa_erase(&cells, index);
		keep = cell && reserve_page(cell);
		if (cell)
			used--;
		xa_unlock_irq(&cells);
		if (cell && !keep)
			__free_page(cell);
		cond_resched();
	}
}

static void read_done(struct bio *clone)
{
	struct bio *bio = clone->bi_private;

	bio->bi_status = clone->bi_status;
	bio_put(clone);
	if (!bio->bi_status)
		copy_bio(bio, false);
	bio_endio(bio);
}

/*
 * Baca dari eMMC utuh, yang tidak dicegat. Bio baru berjalan setelah fungsi
 * pencegat selesai, jadi antrean yang sedang dibekukan tidak saling menunggu.
 */
static void read(struct bio *bio)
{
	struct bio *clone = bio_alloc_clone(file_bdev(whole), bio, GFP_NOIO, &clones);

	clone->bi_private = bio;
	clone->bi_end_io = read_done;
	submit_bio_noacct(clone);
}

static void ram_submit_bio(struct bio *bio)
{
	switch (bio_op(bio)) {
	case REQ_OP_READ:
		read(bio);
		return;
	case REQ_OP_WRITE:
		bio->bi_status = copy_bio(bio, true);
		break;
	case REQ_OP_FLUSH:
		break;
	case REQ_OP_DISCARD:
	case REQ_OP_SECURE_ERASE:
		discard(bio);
		break;
	default:
		/* Kernel mengganti WRITE_ZEROES dengan tulisan biasa. */
		bio->bi_status = BLK_STS_NOTSUPP;
	}
	bio_endio(bio);
}

static bool allowed(struct mmc_host *host, struct mmc_request *mrq)
{
	struct mmc_command *cmd = mrq->cmd;
	struct mmc_data *data = mrq->data ?: cmd ? cmd->data : NULL;
	bool writes = data && data->flags & MMC_DATA_WRITE;
	struct mmc_card *card = host->card;
	bool emmc = card && mmc_card_mmc(card);
	u8 config = emmc ? card->ext_csd.part_config : 0;
	__be16 frame = 0;

	if (writes && cmd && data->blksz == 512 && data->sg)
		sg_pcopy_to_buffer(data->sg, data->sg_len, &frame, sizeof(frame), 510);
	if (!cmd)
		return !writes;
	return command_allowed(cmd->opcode, cmd->arg, emmc, writes, config,
			       be16_to_cpu(frame));
}

static void refuse(struct mmc_request *mrq)
{
	atomic_inc(&refused);
	pr_err_ratelimited("tulisan ke eMMC ditolak, CMD%d arg %#x\n",
			   mrq->cmd ? (int)mrq->cmd->opcode : -1,
			   mrq->cmd ? mrq->cmd->arg : 0);
}

static void guarded_request(struct mmc_host *host, struct mmc_request *mrq)
{
	if (allowed(host, mrq)) {
		host_ops->request(host, mrq);
		return;
	}
	refuse(mrq);
	mrq->cmd->error = -EROFS;
	mmc_request_done(host, mrq);
}

static int guarded_cqe_request(struct mmc_host *host, struct mmc_request *mrq)
{
	if (allowed(host, mrq))
		return cqe_ops->cqe_request(host, mrq);
	refuse(mrq);
	return -EROFS;
}

/* Pesan penting dari log kernel, dicetak ulang saat crash. */
static char *summary;
static size_t length;

static bool wanted(const char *line)
{
	static const char * const keys[] = {
		"init: Service ", "exited", "signal", "fail", "Fail", "error",
		"Error", "Reboot", "reboot", "boot_completed", "userdata",
		"vold", "zygote", "surfaceflinger", "second stage", "x666",
	};
	static unsigned char seen[SZ_16K];
	unsigned int hash = 5381, i;
	const char *at;

	/* "<prioritas>[waktu][pemanggil] isi". Semua peringatan dicatat. */
	if (line[0] != '<' || strstr(line, "x666-init: | ") || strstr(line, "avc: "))
		return false;
	if ((simple_strtoul(line + 1, NULL, 10) & 7) > LOGLEVEL_WARNING) {
		if (!strstr(line, "init: ") && !strstr(line, "x666"))
			return false;
		for (i = 0; i < ARRAY_SIZE(keys) && !strstr(line, keys[i]); i++)
			;
		if (i == ARRAY_SIZE(keys))
			return false;
	}
	/* Baris yang hanya berbeda angka cukup dicatat empat kali. */
	for (at = strchrnul(line, ']'); *at; at++)
		if (!isxdigit(*at))
			hash = hash * 33 + *at;
	hash %= sizeof(seen);
	if (seen[hash] >= 4)
		return false;
	seen[hash]++;
	return true;
}

static void collect(struct kmsg_dump_iter *iter)
{
	static char line[1200];
	size_t len;

	while (kmsg_dump_get_line(iter, true, line, sizeof(line) - 1, &len)) {
		line[len] = 0;
		if (!wanted(line))
			continue;
		len = min_t(size_t, len, 220);
		if (length + len + 1 > SUMMARY)
			return;
		memcpy(summary + length, line, len);
		/* Satu catatan satu baris, walau terpotong. */
		summary[length + len - 1] = '\n';
		smp_store_release(&length, length + len);
	}
}

static int dump(struct notifier_block *nb, unsigned long event, void *data)
{
	size_t left = smp_load_acquire(&length);
	const char *line = summary, *end;

	pr_notice("ringkasan\n");
	for (; left && (end = memchr(line, '\n', left)); line = end + 1) {
		pr_notice("| %.*s\n", (int)(end - line), line);
		left -= end + 1 - line;
	}
	/* Loader mencari tanda ini supaya Android tidak dijalankan lagi. */
	pr_notice("%s akhir, RAM %lu MB, penuh %d, ditolak %d\n", id,
		  used >> (20 - PAGE_SHIFT), atomic_read(&full),
		  atomic_read(&refused));
	return NOTIFY_DONE;
}

static struct notifier_block panic_block = {
	.notifier_call = dump,
	.priority = INT_MAX,
};

/* Restart biasa tidak menyimpan log. */
static int on_reboot(struct notifier_block *nb, unsigned long event, void *data)
{
	pr_notice("restart diminta, tujuan '%s'\n", data ? (char *)data : "");
	msleep(200);
	panic("x666-ram: simpan log sebelum restart");
}

static struct notifier_block reboot_block = {
	.notifier_call = on_reboot,
	.priority = INT_MAX,
};

static int watch(void *unused)
{
	unsigned long start = jiffies, next = 0;
	struct kmsg_dump_iter iter;

	kmsg_dump_rewind(&iter);
	for (;;) {
		unsigned long passed = (jiffies - start) / HZ;

		collect(&iter);
		/* init Android menurunkan batas ini, sehingga log hilang dari pstore. */
		console_loglevel = LOGLEVEL_DEBUG;
		while (READ_ONCE(reserved) < RESERVE) {
			struct page *page = alloc_page(GFP_KERNEL | __GFP_NORETRY |
						       __GFP_NOWARN);
			bool kept;

			if (!page)
				break;
			xa_lock_irq(&cells);
			kept = reserve_page(page);
			xa_unlock_irq(&cells);
			if (!kept)
				__free_page(page);
		}
		if (passed >= next) {
			pr_notice("%s detik %lu, RAM %lu MB, penuh %d, ditolak %d\n",
				  id, passed, READ_ONCE(used) >> (20 - PAGE_SHIFT),
				  atomic_read(&full), atomic_read(&refused));
			next = passed + 10;
		}
		if (passed >= seconds)
			panic("x666-ram: uji selesai, simpan log");
		msleep(100);
	}
	return 0;
}

static int __init ram_init(void)
{
	struct task_struct *task;
	struct block_device *part, *bdev;
	struct request_queue *q;
	struct gendisk *disk;
	struct mmc_host *host;
	struct mmc_card *card;
	unsigned int major, minor, count = 0;
	unsigned long index;
	int ret;

	if (sscanf(dev, "%u:%u", &major, &minor) != 2 || !seconds || !*id)
		return -EINVAL;
	/* Dibiarkan terbuka supaya disk dan partisinya tidak berganti. */
	whole = bdev_file_open_by_dev(MKDEV(major, minor), BLK_OPEN_READ, NULL, NULL);
	if (IS_ERR(whole))
		return PTR_ERR(whole);
	bdev = file_bdev(whole);
	disk = bdev->bd_disk;
	q = disk->queue;
	ret = -ENODEV;
	if (bdev_is_partition(bdev) || !disk_to_dev(disk)->parent ||
	    strcmp(dev_bus_name(disk_to_dev(disk)->parent), "mmc"))
		goto put;
	card = container_of(disk_to_dev(disk)->parent, struct mmc_card, dev);
	host = card->host;
	/* Dengan mesin enkripsi, bio di titik ini masih berisi plaintext. */
	if (disk->fops->submit_bio || host->ops->request_atomic ||
	    q->crypto_profile) {
		pr_err("jalur eMMC tidak dikenal\n");
		ret = -EOPNOTSUPP;
		goto put;
	}
	ret = bioset_init(&clones, BIO_POOL_SIZE, 0, 0);
	if (ret)
		goto put;
	summary = vmalloc(SUMMARY);
	ret = -ENOMEM;
	if (!summary)
		goto bios;
	task = kthread_create(watch, NULL, "x666-ram");
	if (IS_ERR(task)) {
		ret = PTR_ERR(task);
		goto text;
	}

	/* Mulai dari sini tidak ada langkah yang bisa gagal. */
	fops = *disk->fops;
	fops.submit_bio = ram_submit_bio;
	blk_mq_freeze_queue(q);
	mmc_claim_host(host);
	host_ops = host->ops;
	guarded_ops = *host_ops;
	guarded_ops.request = guarded_request;
	host->ops = &guarded_ops;
	cqe_ops = host->cqe_ops;
	if (cqe_ops) {
		guarded_cqe = *cqe_ops;
		guarded_cqe.cqe_request = guarded_cqe_request;
		host->cqe_ops = &guarded_cqe;
	}
	mmc_release_host(host);
	disk->fops = &fops;
	xa_for_each(&disk->part_tbl, index, part) {
		atomic_andnot(BD_READ_ONLY, &part->__bd_flags);
		/* eMMC utuh tetap menuju perangkat, tempat penjaga menolak tulisan. */
		if (!bdev_is_partition(part))
			continue;
		atomic_or(BD_HAS_SUBMIT_BIO, &part->__bd_flags);
		count++;
	}
	blk_mq_unfreeze_queue(q);

	atomic_notifier_chain_register(&panic_notifier_list, &panic_block);
	register_reboot_notifier(&reboot_block);
	pr_notice("%s aktif di %s, %u partisi, batas %u MB\n", id,
		  disk->disk_name, count, limit);
	wake_up_process(task);
	return 0;
text:
	vfree(summary);
bios:
	bioset_exit(&clones);
put:
	fput(whole);
	return ret;
}
module_init(ram_init);

MODULE_DESCRIPTION("Penahan tulisan eMMC di RAM untuk uji X666");
MODULE_LICENSE("GPL");
