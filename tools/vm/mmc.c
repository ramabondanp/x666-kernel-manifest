// SPDX-License-Identifier: GPL-2.0-only
/*
 * Uji inti MMC dan driver blok pada kartu SD QEMU, termasuk pemulihan
 * setelah error data. Driver MSDC dan CQE tidak ikut teruji.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/wait.h>
#include <unistd.h>

#include "vm.h"

#define DISK "/dev/mmcblk0"
#define FAIL "/sys/kernel/debug/mmc0/fail_mmc_request/"
#define CHUNK (256 * 1024)
#define AREA (8UL << 20)
#define WORKERS 4

static char *buf;

static int inject(const char *probability, const char *times)
{
	return write_file(FAIL "verbose", "0") &&
	       write_file(FAIL "times", times) &&
	       write_file(FAIL "probability", probability);
}

static void fill(uint64_t seed, size_t len)
{
	uint64_t *word = (uint64_t *)buf;
	size_t i;

	for (i = 0; i < len / 8; i++)
		word[i] = (seed + i) * 0x9e3779b97f4a7c15ULL;
}

static int check(uint64_t seed, size_t len)
{
	uint64_t *word = (uint64_t *)buf;
	size_t i;

	for (i = 0; i < len / 8; i++)
		if (word[i] != (seed + i) * 0x9e3779b97f4a7c15ULL)
			return 0;
	return 1;
}

static int write_area(int fd, off_t base, uint64_t seed)
{
	off_t at;

	for (at = 0; at < (off_t)AREA; at += CHUNK) {
		fill(seed + at, CHUNK);
		if (pwrite(fd, buf, CHUNK, base + at) != CHUNK)
			return 0;
	}
	return 1;
}

static int read_area(int fd, off_t base, uint64_t seed)
{
	off_t at;

	for (at = 0; at < (off_t)AREA; at += CHUNK) {
		memset(buf, 0, CHUNK);
		if (pread(fd, buf, CHUNK, base + at) != CHUNK ||
		    !check(seed + at, CHUNK))
			return 0;
	}
	return 1;
}

/* Jumlah interrupt host. Transfer 512 byte membuatnya melonjak. */
static long interrupts(void)
{
	FILE *f = fopen("/proc/interrupts", "r");
	char line[512], *at, *end;
	long total = 0, value;

	while (f && fgets(line, sizeof(line), f)) {
		if (!strstr(line, "mmc0"))
			continue;
		for (at = strchr(line, ':') + 1;; at = end) {
			value = strtol(at, &end, 10);
			if (end == at || (*end != ' ' && *end != '\n'))
				break;
			total += value;
		}
	}
	if (f)
		fclose(f);
	return total;
}

static long read_cost(int fd, uint64_t seed)
{
	long before = interrupts();

	return read_area(fd, 0, seed) ? interrupts() - before : -1;
}

/* Setelah error tulis pulih, transfer besar tidak boleh tetap dipecah. */
static int test_recovery(int fd)
{
	long before = read_cost(fd, 1), after;
	int i, ok = 1;

	ok &= inject("100", "1");
	for (i = 0; i < 128; i++) {
		fill(i, 512);
		ok &= pwrite(fd, buf, 512, AREA + i * 512) == 512;
		ok &= write_file(FAIL "times", "1");
	}
	ok &= inject("0", "0");
	for (i = 0; i < 128; i++)
		ok &= pread(fd, buf, 512, AREA + i * 512) == 512 &&
		      check(i, 512);
	after = read_cost(fd, 1);
	printf("INFO interrupt per 8 MB: %ld, setelah error %ld\n", before,
	       after);
	return ok && before > 0 && after > 0 && after < 2 * before;
}

static int worker(int id)
{
	off_t base = (2 + id) * AREA;
	uint64_t range[2] = { base, AREA };
	int fd = open(DISK, O_RDWR | O_DIRECT), round;

	if (fd < 0)
		return 1;
	for (round = 0; round < 3; round++) {
		if (!write_area(fd, base, id * 100 + round) ||
		    !read_area(fd, base, id * 100 + round) ||
		    fsync(fd))
			return 1;
		if (ioctl(fd, BLKDISCARD, range) && errno != EOPNOTSUPP)
			return 1;
	}
	return 0;
}

/* Baca, tulis, flush dan discard paralel sambil 5% transfer gagal. */
static int test_stress(void)
{
	int i, status, ok = inject("5", "-1");

	for (i = 0; i < WORKERS; i++)
		if (!fork())
			_exit(worker(i));
	for (i = 0; i < WORKERS; i++)
		ok &= wait(&status) > 0 && !status;
	return inject("0", "0") && ok;
}

void test_mmc(void)
{
	cpu_set_t one, all;
	int fd = -1, i;

	mount("debug", "/sys/kernel/debug", "debugfs", 0, NULL);
	for (i = 0; i < 100 && fd < 0; i++) {
		fd = open(DISK, O_RDWR | O_DIRECT);
		if (fd < 0)
			usleep(100000);
	}
	if (fd < 0 || posix_memalign((void **)&buf, 4096, CHUNK)) {
		result("mmc kartu", 0);
		return;
	}
	errno = 0;
	result("mmc kartu", write_area(fd, 0, 1) && read_area(fd, 0, 1));

	/* Satu CPU agar tag yang pernah gagal dipakai lagi. */
	sched_getaffinity(0, sizeof(all), &all);
	CPU_ZERO(&one);
	CPU_SET(0, &one);
	sched_setaffinity(0, sizeof(one), &one);
	result("mmc pulih", test_recovery(fd));
	sched_setaffinity(0, sizeof(all), &all);

	result("mmc beban error", test_stress());
	close(fd);
}
