// SPDX-License-Identifier: GPL-2.0-only
/* Uji EROFS. Isi tiap image dan daftar hash dibuat oleh run.py. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <sys/xattr.h>
#include <unistd.h>

#include "vm.h"

#define LABEL "u:object_r:system_file:s0"
#define FILES 1024

struct item {
	char name[64];
	size_t size;
	uint64_t hash;
};

static struct item items[FILES];
static int count;

static uint64_t fnv(uint64_t hash, const unsigned char *data, size_t len)
{
	while (len--)
		hash = (hash ^ *data++) * 0x100000001b3ULL;
	return hash;
}

#define FNV_START 0xcbf29ce484222325ULL

static void drop_caches(void)
{
	write_file("/proc/sys/vm/drop_caches", "3");
}

static int load_list(void)
{
	FILE *f = fopen("/mnt/daftar", "r");

	count = 0;
	while (f && count < FILES &&
	       fscanf(f, "%63s %zu %lx", items[count].name, &items[count].size,
		      &items[count].hash) == 3)
		count++;
	if (f)
		fclose(f);
	return count > 100;
}

/* Baca berurutan. Ukuran potongan ganjil menguji batas halaman. */
static int read_stream(const char *path, const struct item *it, size_t step)
{
	unsigned char *data = malloc(step);
	uint64_t hash = FNV_START;
	size_t total = 0;
	int fd = open(path, O_RDONLY);
	ssize_t len;

	while (fd >= 0 && (len = read(fd, data, step)) > 0) {
		hash = fnv(hash, data, len);
		total += len;
	}
	close(fd);
	free(data);
	return fd >= 0 && total == it->size && hash == it->hash;
}

/*
 * Isi halaman lewat page fault dari belakang ke depan, tanpa readahead.
 * Sisa halaman terakhir setelah akhir berkas harus nol.
 */
static int read_mapped(const char *path, const struct item *it)
{
	size_t page = getpagesize(), len = (it->size + page - 1) & -page, i;
	int fd = open(path, O_RDONLY), ok;
	volatile unsigned char sink;
	unsigned char *map;

	if (fd < 0 || !it->size) {
		close(fd);
		return fd >= 0;
	}
	map = mmap(NULL, len, PROT_READ, MAP_SHARED, fd, 0);
	close(fd);
	if (map == MAP_FAILED)
		return 0;
	madvise(map, len, MADV_RANDOM);
	for (i = len; i; i -= page)
		sink = map[i - page];
	(void)sink;
	ok = fnv(FNV_START, map, it->size) == it->hash;
	for (i = it->size; i < len; i++)
		ok &= !map[i];
	munmap(map, len);
	return ok;
}

/* mode 0: berurutan, 1: potongan ganjil, 2: page fault */
static int check_files(int mode, int start)
{
	char path[96];
	int i, ok = 1;

	for (i = 0; i < count; i++) {
		const struct item *it = &items[(i + start) % count];
		int good;

		snprintf(path, sizeof(path), "/mnt/%s", it->name);
		good = mode == 2 ? read_mapped(path, it) :
		       read_stream(path, it, mode ? 5003 : 131072);
		if (!good) {
			printf("INFO erofs %s mode %d salah\n", it->name, mode);
			ok = 0;
		}
	}
	return ok;
}

static int check_meta(void)
{
	char text[4096], want[4096];
	struct stat st;
	struct dirent *entry;
	int seen = 0, ok;
	ssize_t len;
	DIR *dir;

	ok = !stat("/mnt/mode", &st) && (st.st_mode & 07777) == 04751 &&
	     st.st_uid == 1000 && st.st_gid == 3003 && st.st_mtime == 1234567890;
	/* security.selinux dijawab SELinux sendiri selama policy belum ada. */
	len = getxattr("/mnt/mode", "security.uji", text, sizeof(text));
	ok = ok && len == sizeof(LABEL) && !memcmp(text, LABEL, len);
	len = getxattr("/mnt/mode", "user.panjang", text, sizeof(text));
	memset(want, 'p', sizeof(want));
	ok = ok && len == 1500 && !memcmp(text, want, len);
	if (!ok)
		printf("INFO erofs mode %o uid %d gid %d waktu %ld xattr %zd\n",
		       st.st_mode, st.st_uid, st.st_gid, (long)st.st_mtime,
		       len);

	len = readlink("/mnt/taut", text, sizeof(text));
	ok = ok && len == 5 && !memcmp(text, "nol.0", 5);
	/* Target panjang dan xattr besar melewati jalur symlink cepat. */
	len = readlink("/mnt/taut-panjang", text, sizeof(text));
	memset(want, 't', sizeof(want));
	ok = ok && len == 3000 && !memcmp(text, want, len);

	dir = opendir("/mnt/banyak");
	while (dir && (entry = readdir(dir)))
		seen += entry->d_name[0] != '.';
	if (dir)
		closedir(dir);
	ok = ok && seen == 1500 && !access("/mnt/banyak/nama-berkas-ke-1499", F_OK) &&
	     access("/mnt/banyak/tidak-ada", F_OK) && errno == ENOENT;
	errno = 0;
	return ok;
}

/* Beberapa pembaca bersaing sementara halaman terus dibuang. */
static int check_parallel(void)
{
	int i, status, ok = 1;

	for (i = 0; i < 6; i++) {
		if (fork())
			continue;
		if (i == 5) {
			for (i = 0; i < 40; i++) {
				drop_caches();
				usleep(50000);
			}
			_exit(0);
		}
		_exit(!check_files(i % 3, i * count / 5));
	}
	while (wait(&status) > 0)
		ok &= status == 0;
	return ok;
}

static int check_image(const char *dev, const char *options)
{
	int ok, mode;

	if (mount(dev, "/mnt", "erofs", MS_RDONLY, options))
		return 0;
	ok = load_list();
	for (mode = 0; mode < 3; mode++) {
		drop_caches();
		ok &= check_files(mode, 0);
	}
	drop_caches();
	ok &= check_meta();
	ok &= check_parallel();
	return !umount("/mnt") && ok;
}

/*
 * Image dengan fitur baru harus ditolak dengan rapi. Kernel yang mendukungnya
 * harus membaca isinya dengan benar.
 */
static int check_rejected(const char *dev)
{
	if (!mount(dev, "/mnt", "erofs", MS_RDONLY, NULL)) {
		umount("/mnt");
		return check_image(dev, NULL);
	}
	return errno == EINVAL;
}

static void walk(const char *path, int depth)
{
	DIR *dir = opendir(path);
	static char data[65536];
	struct dirent *entry;
	int n = 0;

	while (dir && n++ < (depth ? 40 : 400) && (entry = readdir(dir))) {
		char next[600];
		struct stat st;
		int fd, i;

		if (entry->d_name[0] == '.')
			continue;
		snprintf(next, sizeof(next), "%s/%s", path, entry->d_name);
		if (lstat(next, &st))
			continue;
		listxattr(next, data, sizeof(data));
		getxattr(next, "user.panjang", data, sizeof(data));
		if (S_ISLNK(st.st_mode) &&
		    readlink(next, data, sizeof(data)) < 0)
			continue;
		if (S_ISDIR(st.st_mode) && depth < 3)
			walk(next, depth + 1);
		if (!S_ISREG(st.st_mode))
			continue;
		fd = open(next, O_RDONLY | O_NONBLOCK);
		for (i = 0; i < 16 && read(fd, data, sizeof(data)) > 0; i++)
			;
		if (pread(fd, data, sizeof(data), st.st_size / 2) < 0)
			errno = 0;
		close(fd);
	}
	if (dir)
		closedir(dir);
}

/* Kernel boleh menolak isi rusak, tetapi tidak boleh salah memori. */
static int check_damaged(const char *dev, int part, int parts)
{
	size_t size = 2 << 20, i;
	unsigned char *good = malloc(size), *bad = malloc(size);
	int fd = open(dev, O_RDWR), round, mounted = 0;

	if (fd < 0 || !good || !bad || pread(fd, good, size, 0) <= 0)
		return 0;
	for (round = part; round < 200; round += parts) {
		srand(6833 + round);
		memcpy(bad, good, size);
		for (i = 0; i < 4 + (size_t)round; i++) {
			/* Separuh kerusakan di 64 KB pertama, tempat metadata. */
			size_t at = rand() % (i & 1 ? size : 65536);

			/* Blok pertama dijaga checksum, jadi jarang diubah. */
			if (at < 4096 && round % 8)
				continue;
			bad[at] = i & 2 ? rand() : bad[at] ^ 1 << rand() % 8;
		}
		if (pwrite(fd, bad, size, 0) != (ssize_t)size)
			return 0;
		fsync(fd);
		drop_caches();
		if (mount(dev, "/mnt", "erofs", MS_RDONLY, NULL))
			continue;
		mounted++;
		walk("/mnt", 0);
		if (umount("/mnt"))
			return 0;
	}
	errno = 0;
	close(fd);
	free(good);
	free(bad);
	printf("INFO erofs rusak terpasang %d\n", mounted);
	return mounted > 80 / parts;
}

void test_erofs(int part, int parts)
{
	mkdir("/mnt", 0755);
	if (!part) {
		result("erofs polos", check_image("/dev/vda", NULL));
		result("erofs lz4", check_image("/dev/vdb", NULL));
		result("erofs lz4 64K", check_image("/dev/vdc", NULL));
		result("erofs tolak", check_rejected("/dev/vdf"));
	}
	if (part == parts - 1) {
		result("erofs lz4 lama", check_image("/dev/vdd", NULL));
		result("erofs tanpa cache", check_image("/dev/vdc",
			"cache_strategy=disabled"));
		result("erofs readahead", check_image("/dev/vdb",
			"cache_strategy=readahead"));
	}
	result("erofs rusak", check_damaged("/dev/vde", part, parts));
}
