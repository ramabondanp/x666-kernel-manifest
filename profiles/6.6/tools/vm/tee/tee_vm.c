// SPDX-License-Identifier: GPL-2.0-only
/*
 * TEE tiruan untuk uji-kunci di VM. Modul ini tidak pernah dikemas.
 * Blob kuncinya berisi AppId 64 bita, kunci AES 32 bita dan versi patch.
 */
#include <crypto/aead.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <asm/unaligned.h>

#include "mc_user.h"

#define TCI_WORDS 80
#define BASE 0x100000

struct blob {
	u8 id[64], key[32];
	__le32 patch;
};

static u64 tci_at, areas[32];
static u32 opened, mapped, patch;
static struct blob blob;
static u8 nonce[12];
static int verdict;

static u64 user_at(u32 address)
{
	u32 i = address / BASE - 1;

	return i < mapped ? areas[i] + address % BASE : 0;
}

static int take(void *data, u32 address, u32 size)
{
	return copy_from_user(data, (void __user *)user_at(address), size) ? -EFAULT : 0;
}

/* Cari satu parameter. Hasil: ukurannya, 0 bila tidak ada. */
static u32 find(const u8 *data, u32 size, u32 tag, void *value, u32 limit)
{
	u32 at = 4;

	while (at + 8 <= size) {
		u32 word = get_unaligned_le32(data + at + 4);
		bool is_blob = get_unaligned_le32(data + at) >> 28 == 9;
		u32 length = is_blob ? word : 4;
		const u8 *from = data + at + (is_blob ? 8 : 4);

		if (get_unaligned_le32(data + at) == tag) {
			if (length > limit || from + length > data + size)
				return 0;
			memcpy(value, from, length);
			return length;
		}
		at += is_blob ? 8 + length : 8;
	}
	return 0;
}

static int decrypt(u8 *data, u32 size)
{
	struct crypto_aead *tfm = crypto_alloc_aead("gcm(aes)", 0, CRYPTO_ALG_ASYNC);
	struct aead_request *req;
	struct scatterlist sg;
	int ret;

	if (IS_ERR(tfm))
		return PTR_ERR(tfm);
	req = aead_request_alloc(tfm, GFP_KERNEL);
	ret = req ? crypto_aead_setkey(tfm, blob.key, sizeof(blob.key)) : -ENOMEM;
	if (!ret) {
		sg_init_one(&sg, data, size);
		aead_request_set_callback(req, 0, NULL, NULL);
		aead_request_set_crypt(req, &sg, &sg, size, nonce);
		ret = crypto_aead_decrypt(req);
	}
	aead_request_free(req);
	crypto_free_aead(tfm);
	return ret;
}

static int begin(u32 *tci, u8 *data)
{
	u32 mode = 0, mac = 0;
	u8 id[64];

	if (tci[7] > PAGE_SIZE || take(data, tci[6], tci[7]))
		return -EFAULT;
	if (tci[9] != sizeof(blob) || take(&blob, tci[8], sizeof(blob)))
		return -33;
	if (le32_to_cpu(blob.patch) != patch)
		return -62;
	find(data, tci[7], 0x20000004, &mode, 4);
	find(data, tci[7], 0x300003eb, &mac, 4);
	if (tci[5] != 1 || mode != 32 || mac != 128 || tci[11] < 28 ||
	    find(data, tci[7], 0x900003e9, nonce, 12) != 12)
		return -38;
	if (find(data, tci[7], 0x90000259, id, 64) != 64 || memcmp(id, blob.id, 64))
		return -33;
	tci[3] = 0x1234;
	tci[4] = 0x5678;
	return 0;
}

/* Jawaban baru dikirim separuh dulu, seperti TA yang menahan tag GCM. */
static int update(u32 *tci, u8 *data)
{
	static u8 input[80];
	static u32 have;
	u32 size = min(tci[8], 48u);

	if (tci[3] != 0x1234 || tci[4] != 0x5678 || have + size > 80 ||
	    take(input + have, tci[7], size))
		return -28;
	have += size;
	tci[9] = size;
	tci[11] = 0;
	if (have < 80)
		return 0;
	memcpy(data, input, 80);
	have = 0;
	verdict = decrypt(data, 80);
	tci[11] = 64;
	return copy_to_user((void __user *)user_at(tci[10]), data, 64) ? -EFAULT : 0;
}

static int answer(u32 *tci, u8 *data)
{
	switch (tci[0]) {
	case 0x4000a:
		if (tci[4] > PAGE_SIZE || take(data, tci[3], tci[4]))
			return -EFAULT;
		return find(data, tci[4], 0x300002c2, &patch, 4) ? 0 : -38;
	case 0x40006:
		return begin(tci, data);
	case 0x40007:
		return update(tci, data);
	case 0x40008:
		tci[10] = 0;
		return tci[3] == 0x1234 ? verdict : -28;
	}
	return -100;
}

static int notify(void)
{
	void __user *at = (void __user *)tci_at;
	u32 tci[TCI_WORDS];
	u8 *data;
	int ret = 0;

	if (copy_from_user(tci, at, sizeof(tci)))
		return -EFAULT;
	data = kzalloc(PAGE_SIZE, GFP_KERNEL);
	if (!data)
		return -ENOMEM;
	tci[1] = answer(tci, data);
	if (copy_to_user(at, tci, sizeof(tci)))
		ret = -EFAULT;
	kfree(data);
	return ret;
}

static long tee_ioctl(struct file *file, unsigned int command, unsigned long arg)
{
	void __user *user = (void __user *)arg;
	struct mc_ioctl_open_trustlet trustlet;
	struct mc_ioctl_map map;

	switch (command) {
	case MC_IO_OPEN_TRUSTLET:
		if (copy_from_user(&trustlet, user, sizeof(trustlet)))
			return -EFAULT;
		if (!opened)
			tci_at = trustlet.tci;
		trustlet.sid = ++opened;
		return copy_to_user(user, &trustlet, sizeof(trustlet)) ? -EFAULT : 0;
	case MC_IO_MAP:
		if (copy_from_user(&map, user, sizeof(map)))
			return -EFAULT;
		if (mapped == ARRAY_SIZE(areas) || map.sid != 1 || map.buf.len > BASE)
			return -EINVAL;
		areas[mapped++] = map.buf.va;
		map.buf.sva = mapped * BASE;
		return copy_to_user(user, &map, sizeof(map)) ? -EFAULT : 0;
	case MC_IO_NOTIFY:
		return arg == 1 ? notify() : -ENXIO;
	case MC_IO_WAIT:
		return 0;
	}
	return -ENOTTY;
}

static const struct file_operations tee_fops = {
	.owner = THIS_MODULE,
	.unlocked_ioctl = tee_ioctl,
};

static struct miscdevice tee_device = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "mobicore-user",
	.fops = &tee_fops,
};
module_misc_device(tee_device);

MODULE_DESCRIPTION("X666 VM Trustonic Keymaster");
MODULE_LICENSE("GPL");
