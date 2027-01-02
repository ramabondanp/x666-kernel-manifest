// SPDX-License-Identifier: GPL-2.0-only
/*
 * Buka kunci enkripsi metadata lewat Keymaster 4.1 Trustonic, lalu baca
 * userdata dengan kunci itu. Semua perangkat dibuka baca saja dan isi kunci
 * tidak pernah dicetak.
 *
 * uji-kunci super PARTISI_SUPER NAMA	petakan partisi logis, cetak node-nya
 * uji-kunci buka DIR_KUNCI USERDATA TA DRIVER VERSI_OS PATCH_OS PATCH_VENDOR
 * uji-kunci hitung			hitung sandi dari stdin untuk uji di host
 *
 * Susunan pesan Keymaster mengikuti service bawaan X666.
 */
#include <linux/dm-ioctl.h>
#include <linux/fs.h>
#include <linux/ioctl.h>
#include <linux/types.h>

typedef __u8 u8;
typedef __u32 u32;
typedef __u64 u64;
typedef __s32 s32;

#define PAGE 4096
#define LIMIT (1 << 20)
#define WAIT_MS 20000

static int fail(const char *what, long code)
{
	printf("gagal: %s (%ld)\n", what, code);
	return 1;
}

static void *alloc(size_t size)
{
	void *p = mmap(NULL, (size + PAGE - 1) & -PAGE, PROT_READ | PROT_WRITE,
		       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);

	if (p == MAP_FAILED) {
		fail("memori habis", errno);
		exit(1);
	}
	return p;
}

/* Sambung teks sampai NULL. */
static void join(char *to, size_t size, ...)
{
	const char *part;
	va_list list;

	va_start(list, size);
	*to = 0;
	while ((part = va_arg(list, const char *)))
		strlcat(to, part, size);
	va_end(list);
}

static void device(char *to, size_t size, dev_t dev)
{
	char minor_text[24];

	/* minor() di nolibc kurang satu tanda kurung. */
	utoa_r((dev & 0xff) | (dev >> 12 & ~0xffUL), minor_text);
	utoa_r(dev >> 8 & 0xfff, to);
	strlcat(to, ":", size);
	strlcat(to, minor_text, size);
}

/* Hasil: panjang isi, atau -1. */
static long load(const char *dir, const char *name, u8 **data)
{
	char path[256];
	long size = 0, got;
	int fd;

	join(path, sizeof(path), dir, *dir ? "/" : "", name, NULL);
	fd = open(path, O_RDONLY);
	if (fd < 0)
		return -1;
	*data = alloc(LIMIT);
	while (size < LIMIT && (got = read(fd, *data + size, LIMIT - size)) > 0)
		size += got;
	close(fd);
	return size;
}

static int read_at(int fd, void *data, size_t size, u64 at)
{
	return my_syscall4(__NR_pread64, fd, data, size, at) == (long)size ? 0 : -1;
}

/* ---- SHA-512 ---- */

static u64 sha_k[80], sha_h[8];

/* 64 bit pecahan dari akar pangkat dua atau tiga, cara baku membuat tabel SHA-512. */
static u64 root(unsigned int n, int cube)
{
	unsigned __int128 r = 0, t;
	u64 whole = 0;
	int bit;

	while (cube ? (whole + 1) * (whole + 1) * (whole + 1) <= n : (whole + 1) * (whole + 1) <= n)
		whole++;
	r = whole;
	for (bit = 0; bit < 64; bit++) {
		/* Bandingkan (2r + 1)^k dengan n * 2^(k * (bit + 1)) memakai bilangan 256 bit. */
		u64 a[5] = { 1 }, b[5] = { n };
		unsigned int i, j, shift = (cube ? 3 : 2) * (bit + 1);

		t = 2 * r + 1;
		for (i = 0; i < (cube ? 3u : 2u); i++) {
			u64 lo[5] = { 0 }, x[2] = { (u64)t, (u64)(t >> 64) };

			for (j = 0; j < 2; j++) {
				unsigned __int128 c = 0;
				unsigned int k;

				for (k = 0; k + j < 5; k++) {
					c += (unsigned __int128)a[k] * x[j] + lo[k + j];
					lo[k + j] = (u64)c;
					c >>= 64;
				}
			}
			memcpy(a, lo, sizeof(a));
		}
		for (i = 0; i < shift; i++)
			for (j = 5; j-- > 0;)
				b[j] = b[j] << 1 | (j ? b[j - 1] >> 63 : 0);
		for (j = 4; j > 0 && a[j] == b[j]; j--)
			;
		r = a[j] <= b[j] ? t : t - 1;
	}
	return (u64)r;
}

static void sha_init(void)
{
	unsigned int n = 2, count = 0, i;

	for (; count < 80; n++) {
		for (i = 2; i * i <= n && n % i; i++)
			;
		if (i * i <= n)
			continue;
		if (count < 8)
			sha_h[count] = root(n, 0);
		sha_k[count++] = root(n, 1);
	}
}

#define ROR(x, n) ((x) >> (n) | (x) << (64 - (n)))

static void sha_block(u64 *h, const u8 *data)
{
	u64 w[80], s[8], a, b;
	int i, j;

	for (i = 0; i < 16; i++)
		for (w[i] = 0, j = 0; j < 8; j++)
			w[i] = w[i] << 8 | data[i * 8 + j];
	for (; i < 80; i++)
		w[i] = w[i - 16] + w[i - 7] +
		       (ROR(w[i - 15], 1) ^ ROR(w[i - 15], 8) ^ w[i - 15] >> 7) +
		       (ROR(w[i - 2], 19) ^ ROR(w[i - 2], 61) ^ w[i - 2] >> 6);
	memcpy(s, h, sizeof(s));
	for (i = 0; i < 80; i++) {
		a = s[7] + (ROR(s[4], 14) ^ ROR(s[4], 18) ^ ROR(s[4], 41)) +
		    ((s[4] & s[5]) ^ (~s[4] & s[6])) + sha_k[i] + w[i];
		b = (ROR(s[0], 28) ^ ROR(s[0], 34) ^ ROR(s[0], 39)) +
		    ((s[0] & s[1]) ^ (s[0] & s[2]) ^ (s[1] & s[2]));
		memmove(s + 1, s, 7 * sizeof(*s));
		s[4] += a;
		s[0] = a + b;
	}
	for (i = 0; i < 8; i++)
		h[i] += s[i];
}

static void sha512(const u8 *data, size_t size, u8 *out)
{
	size_t total = (size + 17 + 127) & -128, i;
	u8 *padded = alloc(total);
	u64 h[8];

	if (!sha_k[0])
		sha_init();
	memcpy(h, sha_h, sizeof(h));
	memcpy(padded, data, size);
	padded[size] = 0x80;
	for (i = 0; i < 8; i++)
		padded[total - 1 - i] = (u64)size * 8 >> 8 * i;
	for (i = 0; i < total; i += 128)
		sha_block(h, padded + i);
	for (i = 0; i < 64; i++)
		out[i] = h[i / 8] >> (56 - i % 8 * 8);
	munmap(padded, (total + PAGE - 1) & -PAGE);
}

/* ---- AES-256-XTS ---- */

static u8 sbox[256], inverse[256];

struct aes {
	u8 round[15][16];
};

static u8 xtime(u8 x)
{
	return x << 1 ^ (x & 0x80 ? 0x1b : 0);
}

static u8 mul(u8 x, u8 y)
{
	u8 r = 0;

	for (; y; y >>= 1, x = xtime(x))
		if (y & 1)
			r ^= x;
	return r;
}

static void aes_key(struct aes *aes, const u8 *key)
{
	u8 *w = aes->round[0], rcon = 1;
	int i, j;

	if (!sbox[0])
		for (i = 0; i < 256; i++) {
			u8 v = 0, s;

			for (j = 1; i && j < 256; j++)
				if (mul(i, j) == 1)
					v = j;
			for (s = v, j = 1; j < 5; j++)
				s ^= v << j | v >> (8 - j);
			sbox[i] = s ^ 0x63;
			inverse[s ^ 0x63] = i;
		}
	memcpy(w, key, 32);
	for (i = 32; i < 240; i += 4) {
		u8 t[4];

		memcpy(t, w + i - 4, 4);
		if (i % 32 == 0) {
			u8 first = t[0];

			t[0] = sbox[t[1]] ^ rcon;
			t[1] = sbox[t[2]];
			t[2] = sbox[t[3]];
			t[3] = sbox[first];
			rcon = xtime(rcon);
		} else if (i % 32 == 16) {
			for (j = 0; j < 4; j++)
				t[j] = sbox[t[j]];
		}
		for (j = 0; j < 4; j++)
			w[i + j] = w[i - 32 + j] ^ t[j];
	}
}

static void add(u8 *x, const u8 *y)
{
	int i;

	for (i = 0; i < 16; i++)
		x[i] ^= y[i];
}

static void aes_encrypt(const struct aes *aes, u8 *x)
{
	u8 t[16];
	int r, i;

	add(x, aes->round[0]);
	for (r = 1; r < 15; r++) {
		for (i = 0; i < 16; i++)
			t[i] = sbox[x[(i + i % 4 * 4) % 16]];
		for (i = 0; i < 16; i++) {
			const u8 *c = t + i / 4 * 4;

			x[i] = r == 14 ? t[i] : xtime(c[i % 4]) ^ xtime(c[(i + 1) % 4]) ^
			       c[(i + 1) % 4] ^ c[(i + 2) % 4] ^ c[(i + 3) % 4];
		}
		add(x, aes->round[r]);
	}
}

static u8 by9[256], by11[256], by13[256], by14[256];

static void aes_decrypt(const struct aes *aes, u8 *x)
{
	u8 t[16];
	int r, i;

	if (!by9[1])
		for (i = 0; i < 256; i++) {
			by9[i] = mul(i, 9);
			by11[i] = mul(i, 11);
			by13[i] = mul(i, 13);
			by14[i] = mul(i, 14);
		}
	add(x, aes->round[14]);
	for (r = 13; r >= 0; r--) {
		for (i = 0; i < 16; i++)
			t[(i + i % 4 * 4) % 16] = inverse[x[i]];
		add(t, aes->round[r]);
		for (i = 0; i < 16; i++) {
			const u8 *c = t + i / 4 * 4;

			x[i] = !r ? t[i] : by14[c[i % 4]] ^ by11[c[(i + 1) % 4]] ^
			       by13[c[(i + 2) % 4]] ^ by9[c[(i + 3) % 4]];
		}
	}
}

/* Satu unit data, dengan nomor unit sebagai IV. */
static void xts_decrypt(const u8 *key, u8 *data, size_t size, u64 unit)
{
	static struct aes one, two;
	static u8 last[64];
	u8 tweak[16] = { 0 };
	size_t at;
	int i;

	if (memcmp(last, key, 64)) {
		aes_key(&one, key);
		aes_key(&two, key + 32);
		memcpy(last, key, 64);
	}
	memcpy(tweak, &unit, sizeof(unit));
	aes_encrypt(&two, tweak);
	for (at = 0; at < size; at += 16) {
		u8 carry = tweak[15] >> 7;

		add(data + at, tweak);
		aes_decrypt(&one, data + at);
		add(data + at, tweak);
		for (i = 15; i; i--)
			tweak[i] = tweak[i] << 1 | tweak[i - 1] >> 7;
		tweak[0] = tweak[0] << 1 ^ (carry ? 0x87 : 0);
	}
}

/* ---- device-mapper ---- */

#define TARGETS 32

static struct {
	struct dm_ioctl head;
	struct {
		struct dm_target_spec spec;
		char params[472];
	} target[TARGETS];
} dm;
static u32 targets;

/* Tambah satu bagian di akhir tabel. Hasil: tempat parameternya. */
static char *dm_target(const char *type, u64 sectors)
{
	struct dm_target_spec *spec = &dm.target[targets].spec;

	if (!targets)
		memset(&dm, 0, sizeof(dm));
	spec->sector_start = targets ? dm.target[targets - 1].spec.sector_start +
				       dm.target[targets - 1].spec.length : 0;
	spec->length = sectors;
	spec->next = sizeof(dm.target[0]);
	strlcpy(spec->target_type, type, sizeof(spec->target_type));
	return dm.target[targets++].params;
}

static int dm_call(unsigned int command, const char *name, u32 flags)
{
	static int fd = -1;

	if (fd < 0)
		fd = open("/dev/device-mapper", O_RDWR);
	if (fd < 0)
		fd = open("/dev/mapper/control", O_RDWR);
	memset(&dm.head, 0, sizeof(dm.head));
	dm.head.version[0] = DM_VERSION_MAJOR;
	dm.head.data_size = sizeof(dm);
	dm.head.data_start = sizeof(dm.head);
	dm.head.target_count = targets;
	dm.head.flags = flags;
	strlcpy(dm.head.name, name, sizeof(dm.head.name));
	return ioctl(fd, command, &dm);
}

/* Buat perangkat baca saja dari bagian yang sudah ditambahkan, lalu node-nya. */
static int dm_create(const char *name, char *node, size_t size)
{
	if (dm_call(DM_DEV_CREATE, name, 0))
		return fail("membuat perangkat dm", errno);
	if (dm_call(DM_TABLE_LOAD, name, DM_READONLY_FLAG)) {
		int code = errno;

		dm_call(DM_DEV_REMOVE, name, 0);
		return fail("memuat tabel dm", code);
	}
	if (dm_call(DM_DEV_SUSPEND, name, DM_READONLY_FLAG)) {
		int code = errno;

		dm_call(DM_DEV_REMOVE, name, 0);
		return fail("mengaktifkan perangkat dm", code);
	}
	join(node, size, "/dev/", name, NULL);
	unlink(node);
	return mknod(node, S_IFBLK | 0600, dm.head.dev) ? fail("membuat node", errno) : 0;
}

/* ---- partisi logis ---- */

static u32 get32(const u8 *p)
{
	u32 v;

	memcpy(&v, p, 4);
	return v;
}

static int map_super(const char *path, const char *name)
{
	u8 *meta = alloc(LIMIT);
	char node[64], dev[64], source[24], offset[24];
	struct stat st;
	u64 sectors, start;
	const u8 *entry, *extent;
	char *params;
	u32 head, count, i;
	int fd = open(path, O_RDONLY);

	if (fd < 0 || stat(path, &st))
		return fail("membuka super", errno);
	/* Slot A. Geometri utama dan cadangan mendahului metadata. */
	if (read_at(fd, meta, LIMIT, 4096) || get32(meta) != 0x616c4467)
		return fail("geometri super tidak dikenal", get32(meta));
	if (read_at(fd, meta, LIMIT, 12288) || get32(meta) != 0x414c5030)
		return fail("metadata super tidak dikenal", get32(meta));
	close(fd);
	head = get32(meta + 8);
	count = get32(meta + 84);
	if (head > PAGE || get32(meta + 44) > LIMIT - PAGE || count > 256 ||
	    get32(meta + 88) != 52 || get32(meta + 100) != 24)
		return fail("susunan metadata super", head);
	for (i = 0; i < count; i++) {
		entry = meta + head + get32(meta + 80) + i * 52;
		if (!strncmp((const char *)entry, name, 36))
			break;
	}
	if (i == count)
		return fail("partisi logis tidak ada", 0);
	count = get32(entry + 44);
	if (!count || count > TARGETS)
		return fail("jumlah extent tidak didukung", count);
	extent = meta + head + get32(meta + 92) + get32(entry + 40) * 24;
	device(source, sizeof(source), st.st_rdev);
	for (i = 0; i < count; i++, extent += 24) {
		if (extent + 24 > meta + LIMIT || get32(extent + 8) || get32(extent + 20))
			return fail("extent tidak didukung", i);
		memcpy(&sectors, extent, 8);
		memcpy(&start, extent + 12, 8);
		u64toa_r(start, offset);
		params = dm_target("linear", sectors);
		join(params, sizeof(dm.target[0].params), source, " ", offset, NULL);
	}
	join(dev, sizeof(dev), "x666-", name, NULL);
	if (dm_create(dev, node, sizeof(node)))
		return 1;
	printf("%s\n", node);
	return 0;
}

/* ---- Keymaster ---- */

/* Dari mc_user.h driver Trustonic 500. */
struct open_trustlet {
	u32 sid;
	u64 buffer;
	u32 tlen;
	u64 tci;
	u32 tcilen;
};

struct wait {
	u32 sid;
	s32 timeout;
};

struct map {
	u32 sid;
	u64 va;
	u32 len;
	u64 sva;
	u32 flags;
};

struct geterr {
	u32 sid;
	s32 value;
};

#define MC_OPEN_TRUSTLET _IOWR('M', 1, struct open_trustlet)
#define MC_NOTIFY _IO('M', 3)
#define MC_WAIT _IOW('M', 4, struct wait)
#define MC_MAP _IOWR('M', 5, struct map)
#define MC_UNMAP _IOW('M', 6, struct map)
#define MC_ERR _IOWR('M', 7, struct geterr)

enum { KM_BEGIN = 0x40006, KM_UPDATE, KM_FINISH, KM_CONFIGURE = 0x4000a };

#define TCI_SIZE 0x140

static int tee;
static u32 session;
static u32 *tci;

static int open_ta(const char *path, u32 *sid, u32 **buffer)
{
	struct open_trustlet arg = { 0 };
	u8 *code;
	long size = load("", path, &code);

	if (size <= 0)
		return -ENOENT;
	*buffer = alloc(TCI_SIZE);
	arg.buffer = (u64)code;
	arg.tlen = size;
	arg.tci = (u64)*buffer;
	arg.tcilen = TCI_SIZE;
	if (ioctl(tee, MC_OPEN_TRUSTLET, &arg))
		return -errno;
	*sid = arg.sid;
	return 0;
}

/* Driver menerima empat buffer sekaligus untuk satu sesi, TCI termasuk. */
#define SHARED 3
static struct map shared[SHARED];
static u32 shares;

/* Bagikan buffer sampai perintah berikutnya selesai. Hasil: alamatnya di dunia aman. */
static u32 share(void *data, size_t size)
{
	struct map map = { .sid = session, .va = (u64)data, .len = size, .flags = 3 };

	if (shares == SHARED) {
		fail("terlalu banyak buffer bersama", shares);
		exit(1);
	}
	if (ioctl(tee, MC_MAP, &map)) {
		fail("berbagi memori dengan TEE", errno);
		exit(1);
	}
	shared[shares++] = map;
	return map.sva;
}

static void unshare_all(void)
{
	while (shares)
		if (ioctl(tee, MC_UNMAP, &shared[--shares]))
			fail("melepas memori bersama", errno);
}

static int command(const char *what, u32 id)
{
	struct wait wait = { session, WAIT_MS };
	struct geterr err = { .sid = session };

	tci[0] = id;
	if (ioctl(tee, MC_NOTIFY, (void *)(u64)session))
		return fail(what, errno);
	if (ioctl(tee, MC_WAIT, &wait)) {
		int code = errno;

		ioctl(tee, MC_ERR, &err);
		printf("TA berhenti, kode %d\n", err.value);
		return fail(what, code);
	}
	if (tci[1]) {
		printf("gagal: %s, Keymaster menjawab %d\n", what, (s32)tci[1]);
		return 1;
	}
	return 0;
}

static int transact(const char *what, u32 id)
{
	int ret = command(what, id);

	unshare_all();
	return ret;
}

struct params {
	u8 data[PAGE];
	u32 size;
};

static void put(struct params *p, const void *data, u32 size)
{
	memcpy(p->data + p->size, data, size);
	p->size += size;
}

static void put32(struct params *p, u32 value)
{
	put(p, &value, 4);
}

static void put_tag(struct params *p, u32 tag, u32 value)
{
	put32(p, tag);
	put32(p, value);
}

static void put_blob(struct params *p, u32 tag, const void *data, u32 size)
{
	put_tag(p, tag, size);
	put(p, data, size);
}

static struct params *new_params(u32 count)
{
	struct params *p = alloc(sizeof(*p));

	put32(p, count);
	return p;
}

static u32 number(const char *text, char separator)
{
	u32 value = 0;

	for (; *text; text++)
		if (*text >= '0' && *text <= '9')
			value = value * 10 + *text - '0';
		else if (*text != separator)
			break;
	return value;
}

/* AppId vold: SHA-512 dari awalan sepanjang satu blok diikuti isi secdiscardable. */
static u32 app_id(const char *dir, u8 *id)
{
	static const char prefix[] = "Android secdiscardable SHA512";
	u8 *secret, *buffer = alloc(LIMIT + PAGE);
	long size = load(dir, "secdiscardable", &secret);

	if (size < 0)
		return 0;
	memcpy(buffer, prefix, sizeof(prefix) - 1);
	memcpy(buffer + 128, secret, size);
	sha512(buffer, 128 + size, id);
	return 64;
}

static int unwrap(const char *dir, char **arg, u8 *key)
{
	static const char magic[] = "pKMblob";
	u8 *blob, *wrapped, *code, *in, *out, id[64];
	struct params *p;
	u32 used = 0, driver, done = 0, *unused;
	u64 handle;
	long size, length;
	int ret;

	length = load(dir, "encrypted_key", &wrapped);
	size = load(dir, "keymaster_key_blob", &blob);
	if (length < 0 || size < 0)
		return fail("berkas kunci tidak ada", errno);
	if (load(dir, "stretching", &code) > 0)
		printf("stretching: %s\n", (char *)code);
	printf("kunci terbungkus %ld bita, blob %ld bita\n", length, size);
	if (length != 12 + 64 + 16)
		return fail("panjang kunci terbungkus", length);
	/* keystore2 menambah tujuh bita tanda dan satu bita jenis di depan blob HAL. */
	if (size > 8 && !memcmp(blob, magic, 7)) {
		if (blob[7])
			return fail("kunci dibuat perangkat lunak, bukan TEE", blob[7]);
		blob += 8;
		size -= 8;
	}

	tee = open("/dev/mobicore-user", O_RDWR);
	if (tee < 0)
		return fail("membuka driver TEE", errno);
	ret = open_ta(arg[0], &session, &tci);
	if (ret)
		return fail("memuat TA Keymaster", ret);
	puts("TA Keymaster terbuka");
	ret = open_ta(arg[1], &driver, &unused);
	printf("driver aman: %d\n", ret);

	p = new_params(3);
	put_tag(p, 0x300002c1, number(arg[2], 0) * 10000);
	put_tag(p, 0x300002c2, number(arg[3], '-') / 100);
	put_tag(p, 0x300002ce, number(arg[4], '-'));
	printf("versi: OS %u, patch OS %u, patch vendor %u\n", number(arg[2], 0) * 10000,
	       number(arg[3], '-') / 100, number(arg[4], '-'));
	tci[3] = share(p->data, p->size);
	tci[4] = p->size;
	if (transact("configure", KM_CONFIGURE))
		return 1;

	ret = app_id(dir, id);
	p = new_params(ret ? 5 : 4);
	put_tag(p, 0x20000004, 32);	/* BLOCK_MODE GCM */
	put_tag(p, 0x20000006, 1);	/* PADDING NONE */
	put_tag(p, 0x300003eb, 128);	/* MAC_LENGTH */
	put_blob(p, 0x900003e9, wrapped, 12);
	if (ret)
		put_blob(p, 0x90000259, id, 64);
	in = alloc(PAGE);
	out = alloc(PAGE);
	memset(tci, 0, TCI_SIZE);
	tci[5] = 1;			/* DECRYPT */
	tci[6] = share(p->data, p->size);
	tci[7] = p->size;
	tci[8] = share(blob, size);
	tci[9] = size;
	tci[10] = share(out, 28);
	tci[11] = 28;
	if (transact("begin", KM_BEGIN))
		return 1;
	memcpy(&handle, tci + 3, 8);

	p = new_params(0);
	memcpy(in, wrapped + 12, 80);
	out = alloc(PAGE);
	while (done < 80) {
		u32 at = used;

		memset(tci, 0, TCI_SIZE);
		memcpy(tci + 3, &handle, 8);
		tci[5] = share(p->data, p->size);
		tci[6] = p->size;
		tci[7] = share(in, 80) + done;
		tci[8] = 80 - done;
		tci[10] = share(out, PAGE) + at;
		tci[11] = PAGE - at;
		if (transact("update", KM_UPDATE))
			return 1;
		if (!tci[9] || tci[9] > 80 - done || tci[11] > PAGE - at)
			return fail("jawaban update tidak masuk akal", tci[9]);
		done += tci[9];
		used += tci[11];
	}
	memset(tci, 0, TCI_SIZE);
	memcpy(tci + 3, &handle, 8);
	tci[5] = share(p->data, p->size);
	tci[6] = p->size;
	tci[9] = share(out, PAGE) + used;
	tci[10] = PAGE - used;
	/* Tag GCM diperiksa di sini, jadi kunci yang salah pasti ditolak. */
	if (transact("finish", KM_FINISH))
		return 1;
	if (tci[10] > PAGE - used || used + tci[10] != 64)
		return fail("panjang kunci", used + tci[10]);
	memcpy(key, out, 64);
	memset(out, 0, PAGE);
	return 0;
}

#define CHUNK (256 << 10)

static int compare(const char *path, const u8 *key)
{
	static const char hex[] = "0123456789abcdef";
	u8 *soft = alloc(CHUNK), *hard = alloc(CHUNK);
	char node[64], source[24], text[129];
	struct stat st;
	u64 size, at;
	u32 i, part;
	int fd = open(path, O_RDONLY), mapped;

	if (fd < 0 || stat(path, &st) || ioctl(fd, BLKGETSIZE64, &size))
		return fail("membuka userdata", errno);
	if (read_at(fd, soft, PAGE, 0))
		return fail("membaca userdata", errno);
	xts_decrypt(key, soft, PAGE, 0);
	if (get32(soft + 1024) != 0xf2f52010)
		return fail("superblock f2fs tidak ditemukan dengan kunci ini", 0);
	puts("superblock f2fs terbaca dengan kunci dari TEE");

	for (i = 0; i < 128; i++)
		text[i] = hex[key[i / 2] >> (i % 2 ? 0 : 4) & 15];
	text[i] = 0;
	device(source, sizeof(source), st.st_rdev);
	join(dm_target("default-key", size / PAGE * 8), sizeof(dm.target[0].params),
	     "aes-xts-plain64 ", text, " 0 ", source,
	     " 0 2 sector_size:4096 iv_large_sectors", NULL);
	memset(text, 0, sizeof(text));
	if (dm_create("x666-userdata", node, sizeof(node)))
		return 1;
	memset(&dm, 0, sizeof(dm));
	targets = 0;
	mapped = open(node, O_RDONLY);
	if (mapped < 0)
		return fail("membuka userdata terpetakan", errno);
	/* Awal, tengah dan akhir, agar nomor unit yang besar ikut teruji. */
	for (part = 0; part < 4; part++) {
		at = (size - CHUNK) / 3 * part / PAGE * PAGE;
		if (read_at(fd, soft, CHUNK, at) || read_at(mapped, hard, CHUNK, at))
			return fail("membaca userdata terpetakan", errno);
		for (i = 0; i < CHUNK; i += PAGE)
			xts_decrypt(key, soft + i, PAGE, (at + i) / PAGE);
		if (memcmp(soft, hard, CHUNK))
			return fail("isi dari kernel berbeda dengan hitungan, bagian", part);
	}
	close(mapped);
	unlink(node);
	if (dm_call(DM_DEV_REMOVE, "x666-userdata", 0))
		return fail("melepas perangkat dm", errno);
	return 0;
}

static int calculate(void)
{
	u8 *data = alloc(LIMIT), digest[64];
	long size = 0, got;
	u64 unit;

	while (size < LIMIT && (got = read(0, data + size, LIMIT - size)) > 0)
		size += got;
	sha512(data, size, digest);
	write(1, digest, 64);
	/* 64 bita kunci, 8 bita nomor unit, lalu data. */
	if (size < 72 || size % 16 != 8)
		return 0;
	memcpy(&unit, data + 64, 8);
	xts_decrypt(data, data + 72, size - 72, unit);
	write(1, data + 72, size - 72);
	return 0;
}

int main(int argc, char **argv)
{
	u8 key[64];
	int ret;

	if (argc == 2 && !strcmp(argv[1], "hitung"))
		return calculate();
	if (argc == 4 && !strcmp(argv[1], "super"))
		return map_super(argv[2], argv[3]);
	if (argc != 9 || strcmp(argv[1], "buka"))
		return fail("argumen", argc);
	ret = unwrap(argv[2], argv + 4, key) || compare(argv[3], key);
	memset(key, 0, sizeof(key));
	if (!ret)
		puts("Kunci benar: TEE membuka kunci, kernel membaca userdata dengan benar");
	return ret;
}
