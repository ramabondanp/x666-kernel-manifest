// SPDX-License-Identifier: GPL-2.0-only
/*
 * Ukur latensi baca acak 4K dan kecepatan baca berurutan eMMC. Hanya membaca.
 * Kompilasi: aarch64-linux-gnu-gcc -static -O2 -o baca-emmc baca-emmc.c
 * Jalankan di HP sebagai root: ./baca-emmc [/dev/block/mmcblk0]
 */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

#define SMALL 4096
#define LARGE (512 * 1024)
#define SAMPLES 20000
#define STREAM (512LL << 20)

static double now(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec * 1e6 + t.tv_nsec / 1e3;
}

static int order(const void *a, const void *b)
{
	double x = *(const double *)a, y = *(const double *)b;

	return (x > y) - (x < y);
}

int main(int argc, char **argv)
{
	const char *path = argc > 1 ? argv[1] : "/dev/block/mmcblk0";
	static double took[SAMPLES];
	int fd = open(path, O_RDONLY | O_DIRECT);
	off_t size = fd < 0 ? -1 : lseek(fd, 0, SEEK_END), at;
	uint64_t seed = 666;
	double start, total = 0;
	void *buf;
	int i;

	if (size < STREAM || posix_memalign(&buf, 4096, LARGE)) {
		perror(path);
		return 1;
	}
	/* Benih tetap, jadi kedua kernel membaca lokasi yang sama. */
	for (i = 0; i < SAMPLES; i++) {
		seed = seed * 6364136223846793005ULL + 1442695040888963407ULL;
		at = (off_t)((seed >> 20) % (size / SMALL)) * SMALL;
		start = now();
		if (pread(fd, buf, SMALL, at) != SMALL) {
			perror("baca acak");
			return 1;
		}
		took[i] = now() - start;
		total += took[i];
	}
	qsort(took, SAMPLES, sizeof(took[0]), order);
	printf("acak 4K: rata-rata %.0f us, median %.0f us, p99 %.0f us, %.0f IOPS\n",
	       total / SAMPLES, took[SAMPLES / 2], took[SAMPLES * 99 / 100],
	       SAMPLES * 1e6 / total);
	start = now();
	for (at = 0; at < STREAM; at += LARGE)
		if (pread(fd, buf, LARGE, at) != LARGE) {
			perror("baca berurutan");
			return 1;
		}
	printf("berurutan: %.0f MB/s\n", STREAM / (now() - start));
	return 0;
}
