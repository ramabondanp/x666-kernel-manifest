/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Tulis, baca dan discard acak dari beberapa proses di satu daerah partisi.
 * Setiap bacaan dibandingkan dengan salinan di memori. Isi lama tidak dijaga.
 */
#ifndef X666_ACAK_H
#define X666_ACAK_H

#include <linux/fs.h>

#define CHURN_REGION (4L << 20)
#define CHURN_PROCS 4
#define CHURN_MAX (256 << 10)

static unsigned int churn_seed;

static unsigned int churn_random(void)
{
	churn_seed ^= churn_seed << 13;
	churn_seed ^= churn_seed >> 17;
	return churn_seed ^= churn_seed << 5;
}

/* Memori sejajar halaman, dibutuhkan O_DIRECT. */
static unsigned char *churn_alloc(size_t size)
{
	void *data = mmap(NULL, size, PROT_READ | PROT_WRITE,
			  MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);

	return data == MAP_FAILED ? NULL : data;
}

static int churn_io(int fd, void *data, size_t size, long at, int write_it)
{
	return my_syscall4(write_it ? __NR_pwrite64 : __NR_pread64, fd, data, size, at) ==
	       (long)size ? 0 : -1;
}

static int churn(int fd, long start, int number, int ops)
{
	unsigned char *model = churn_alloc(CHURN_REGION), *buffer = churn_alloc(CHURN_MAX);
	long base = start + number * CHURN_REGION;
	unsigned long long range[2];
	int i;

	churn_seed = 0x1234567 + number * 7919;
	if (fd < 0 || !model || !buffer || churn_io(fd, model, CHURN_REGION, base, 0))
		return 1;
	for (i = 0; i < ops; i++) {
		unsigned int kind = churn_random() % 10;
		unsigned int size = (churn_random() % (churn_random() % 4 ? 32 : 512) + 1) * 512;
		unsigned int at = churn_random() % ((CHURN_REGION - size) / 512) * 512, j;

		if (!kind) {
			/* Isi setelah discard tidak dijanjikan, jadi langsung ditulis lagi. */
			range[0] = base + at;
			range[1] = size;
			if (ioctl(fd, BLKDISCARD, range))
				return 2;
		}
		if (kind < 5) {
			for (j = 0; j < size; j += 4)
				*(unsigned int *)(buffer + j) = churn_random();
			if (churn_io(fd, buffer, size, base + at, 1))
				return 3;
			memcpy(model + at, buffer, size);
		} else {
			if (churn_io(fd, buffer, size, base + at, 0))
				return 4;
			if (memcmp(buffer, model + at, size))
				return 5;
		}
	}
	for (i = 0; i < CHURN_REGION; i += CHURN_MAX)
		if (churn_io(fd, buffer, CHURN_MAX, base + i, 0) ||
		    memcmp(buffer, model + i, CHURN_MAX))
			return 6;
	return 0;
}

static int churn_all(int fd, long start, int ops)
{
	int i, status, bad = 0;

	for (i = 0; i < CHURN_PROCS; i++)
		if (!fork())
			exit(churn(fd, start, i, ops));
	for (i = 0; i < CHURN_PROCS; i++) {
		wait(&status);
		if (status)
			bad = status;
	}
	return bad;
}

#endif
