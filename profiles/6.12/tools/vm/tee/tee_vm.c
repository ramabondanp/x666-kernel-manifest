// SPDX-License-Identifier: GPL-2.0-only
/*
 * Sisi aman tiruan di balik panggilan SMC untuk VM. Berkas ini dibangun bersama
 * salinan driver TEE, jadi driver dan daemon yang diuji tetap yang asli. Tidak
 * pernah dikemas. Blob kunci tiruan berisi AppId, kunci AES dan versi patch,
 * dengan ukuran yang sama seperti di HP.
 */
#include <crypto/aead.h>
#include <linux/irq.h>
#include <linux/interrupt.h>
#include <linux/mm.h>
#include <linux/mutex.h>
#include <linux/of_irq.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <linux/unaligned.h>

#include "public/mc_user.h"
#include "mci/mcifc.h"
#include "mci/mcimcp.h"
#include "mci/mcinq.h"
#include "smc_vm.h"

#define TCI_WORDS 80
#define BASE 0x100000
#define ENTRIES (PAGE_SIZE / sizeof(u64))

struct blob {
	__le32 version;
	u8 id[64], key[32];
	__le32 patch;
	u8 rest[180];
};

/* Memori dunia normal yang dijelaskan driver lewat dua tingkat tabel. */
struct area {
	u64 table;
	u32 offset, size;
};

static const u8 keymaster[16] = { 7, 6, [15] = 0x4d };
static DEFINE_MUTEX(lock);
static struct notification_queue *tx, *rx;
static struct mcp_buffer *mcp;
static struct area tci_area, areas[32];
static u32 opened, patch, key_session;
static struct blob blob;
static u8 nonce[12];
static int verdict, irq;
static bool running;

static void *page_of(u64 entry)
{
	entry &= GENMASK_ULL(47, PAGE_SHIFT);
	if (WARN_ON_ONCE(!entry || !pfn_valid(PHYS_PFN(entry))))
		return NULL;
	return phys_to_virt(entry);
}

static int copy(const struct area *area, u32 at, void *data, u32 size, bool write)
{
	if (size > area->size || at > area->size - size)
		return -EFAULT;
	at += area->offset;
	while (size) {
		u32 page = at / PAGE_SIZE, part = min_t(u32, size, PAGE_SIZE - at % PAGE_SIZE);
		u64 *table = page_of(area->table);
		u8 *from;

		table = table ? page_of(table[page / ENTRIES]) : NULL;
		from = table ? page_of(table[page % ENTRIES]) : NULL;
		if (!from)
			return -EFAULT;
		from += at % PAGE_SIZE;
		if (write)
			memcpy(from, data, part);
		else
			memcpy(data, from, part);
		at += part;
		data += part;
		size -= part;
	}
	return 0;
}

static int user(void *data, u32 address, u32 size, bool write)
{
	u32 i = address / BASE - 1;

	return i < ARRAY_SIZE(areas) ? copy(&areas[i], address % BASE, data, size, write) :
				       -EFAULT;
}

static int take(void *data, u32 address, u32 size)
{
	return user(data, address, size, false);
}

static int give(void *data, u32 address, u32 size)
{
	return user(data, address, size, true);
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
	if (le32_to_cpu(blob.version) != 1)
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
	return give(data, tci[10], 64);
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

static void notify(u32 session)
{
	struct notification *slot = &rx->notification[rx->hdr.write_cnt % rx->hdr.queue_size];

	slot->session_id = session;
	slot->payload = 0;
	smp_wmb(); /* Isi dulu, baru penghitung yang dibaca driver. */
	rx->hdr.write_cnt++;
	WARN_ON_ONCE(irq_set_irqchip_state(irq, IRQCHIP_STATE_PENDING, true));
}

/* TA Keymaster dibangunkan. */
static void work(void)
{
	u32 tci[TCI_WORDS];
	u8 *data = kzalloc(PAGE_SIZE, GFP_KERNEL);

	if (data && !copy(&tci_area, 0, tci, sizeof(tci), false)) {
		tci[1] = answer(tci, data);
		copy(&tci_area, 0, tci, sizeof(tci), true);
	}
	kfree(data);
	notify(key_session);
}

static void open_session(union mcp_message *m)
{
	struct area load = { m->cmd_open.adr_load_data, m->cmd_open.ofs_load_data,
			     m->cmd_open.len_load_data };
	u8 first[4] = { 0 }, last;
	int bad = 0;

	/* Seluruh berkas harus bisa dibaca lewat tabel dari driver. */
	if (load.size)
		bad = copy(&load, 0, first, min(load.size, 4u), false) ?:
		      copy(&load, load.size - 1, &last, 1, false);
	opened++;
	pr_info("tee_vm: sesi %u, uuid %*phN, %u bita, awal %*phN%s\n", opened, 16,
		m->cmd_open.uuid.value, load.size, 4, first, bad ? ", tidak terbaca" : "");
	if (!memcmp(m->cmd_open.uuid.value, keymaster, 16)) {
		key_session = opened;
		tci_area = (struct area){ m->cmd_open.adr_tci_buffer, m->cmd_open.ofs_tci_buffer,
					  m->cmd_open.len_tci_buffer };
	}
	m->rsp_open.session_id = opened;
	m->rsp_header.result = bad ? MC_MCP_RET_ERR_INVALID_WSM : MC_MCP_RET_OK;
}

static void command(void)
{
	union mcp_message *m = &mcp->message;
	u32 id = m->cmd_header.cmd_id, i;

	switch (id) {
	case MC_MCP_CMD_OPEN_SESSION:
		open_session(m);
		break;
	case MC_MCP_CMD_MAP:
		for (i = 0; i < ARRAY_SIZE(areas) && areas[i].size; i++)
			;
		m->rsp_header.result = MC_MCP_RET_ERR_OUT_OF_RESOURCES;
		if (i == ARRAY_SIZE(areas) || m->cmd_map.len_buffer > BASE)
			break;
		areas[i] = (struct area){ m->cmd_map.adr_buffer, m->cmd_map.ofs_buffer,
					  m->cmd_map.len_buffer };
		m->rsp_map.secure_va = (i + 1) * BASE;
		m->rsp_header.result = MC_MCP_RET_OK;
		break;
	case MC_MCP_CMD_UNMAP:
		i = m->cmd_unmap.secure_va / BASE - 1;
		if (i < ARRAY_SIZE(areas))
			areas[i].size = 0;
		m->rsp_header.result = MC_MCP_RET_OK;
		break;
	case MC_MCP_CMD_GET_MOBICORE_VERSION:
		memset(&m->rsp_get_version.version_info, 0,
		       sizeof(m->rsp_get_version.version_info));
		strscpy(m->rsp_get_version.version_info.product_id, "t-base-VM", 64);
		m->rsp_get_version.version_info.version_mci = 1 << 16 | 8;
		m->rsp_header.result = MC_MCP_RET_OK;
		break;
	default:
		pr_info("tee_vm: perintah %u\n", id);
		m->rsp_header.result = MC_MCP_RET_OK;
	}
	m->rsp_header.rsp_id = id | FLAG_RESPONSE;
	notify(SID_MCP);
}

static void run(void)
{
	while (running && tx->hdr.write_cnt != tx->hdr.read_cnt) {
		u32 session = tx->notification[tx->hdr.read_cnt % tx->hdr.queue_size].session_id;

		tx->hdr.read_cnt++;
		if (session == SID_MCP)
			command();
		else if (session == key_session)
			work();
	}
	if (running)
		mcp->flags.required_workers = 0;
}

int smc_fastcall(void *data, size_t size)
{
	u32 *reg = data, word = reg[0], base = reg[1], info = reg[2], off = reg[3] >> 16;
	struct device_node *node;
	void *mci;

	mutex_lock(&lock);
	reg[1] = MC_FC_RET_OK;
	reg[2] = 0;
	reg[3] = 0;
	switch (word) {
	case MC_FC_INIT:
		mci = phys_to_virt((u64)(info >> 16) << 32 | base);
		tx = mci;
		rx = mci + (info & 0xffff) / 2;
		mcp = mci + off;
		break;
	case MC_FC_INFO:
		reg[2] = running ? MC_STATUS_INITIALIZED : MC_STATUS_NOT_INITIALIZED;
		break;
	case MC_SMC_N_SIQ:
		if (!running) {
			node = of_find_compatible_node(NULL, NULL, "trustonic,mobicore");
			irq = irq_of_parse_and_map(node, 0);
			of_node_put(node);
			running = true;
		}
		mcp->flags.required_workers = 1;
		break;
	case MC_SMC_N_YIELD:
		run();
		reg[0] = MC_SMC_S_YIELD;
		reg[2] = -1;
		break;
	}
	mutex_unlock(&lock);
	return 0;
}
