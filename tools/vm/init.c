// SPDX-License-Identifier: GPL-2.0-only
/*
 * PID 1 untuk VM uji. Setiap uji mencetak satu baris LULUS atau GAGAL.
 * run.py menganggap uji gagal bila baris akhir tidak muncul.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/android/binder.h>
#include <linux/bpf.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/swap.h>
#include <sys/syscall.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>

#include "vm.h"

#define MB (1024UL * 1024UL)
/* Opsi yang dipakai vold untuk kartu SD */
#define EXFAT_OPTIONS "uid=1023,gid=1023,fmask=7,dmask=7"

static int failed;

void result(const char *name, int ok)
{
	printf("UJI %s: %s (errno %d)\n", name, ok ? "LULUS" : "GAGAL", errno);
	failed += !ok;
	errno = 0;
}

int write_file(const char *path, const char *text)
{
	int fd = open(path, O_WRONLY);
	int ok = fd >= 0 && write(fd, text, strlen(text)) == (ssize_t)strlen(text);

	if (fd >= 0)
		close(fd);
	return ok;
}

static long vmstat(const char *key)
{
	FILE *f = fopen("/proc/vmstat", "r");
	char name[64];
	long value;

	while (f && fscanf(f, "%63s %ld", name, &value) == 2)
		if (!strcmp(name, key)) {
			fclose(f);
			return value;
		}
	if (f)
		fclose(f);
	return -1;
}

/* fork bertingkat dan vma yang dipecah melewati anon_vma_clone(). */
static int test_anon_vma(void)
{
	size_t len = 8 * MB, page = getpagesize(), i;
	char *map = mmap(NULL, len, PROT_READ | PROT_WRITE,
			 MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	int depth, round, status;
	pid_t child;

	if (map == MAP_FAILED)
		return 0;
	memset(map, 1, len);
	for (round = 0; round < 40; round++) {
		child = fork();
		if (child < 0)
			return 0;
		if (!child) {
			for (depth = 0; depth < 6; depth++) {
				pid_t next;

				for (i = depth; i < len / page; i += 7)
					map[i * page] = depth + 2;
				mprotect(map + 16 * page * (depth + 1), page,
					 PROT_READ);
				mprotect(map + 16 * page * (depth + 1), page,
					 PROT_READ | PROT_WRITE);
				next = fork();
				if (next < 0)
					_exit(1);
				if (next) {
					waitpid(next, &status, 0);
					_exit(status ? 1 : 0);
				}
			}
			munmap(map + 2 * MB, MB);
			_exit(0);
		}
		if (waitpid(child, &status, 0) < 0 || status)
			return 0;
	}
	for (i = 0; i < len; i += page)
		if (map[i] != 1)
			return 0;
	munmap(map, len);
	return 1;
}

/* Isi melebihi batas cgroup agar halaman keluar ke zram dan dibaca lagi. */
static int test_swap(void)
{
	long page = getpagesize(), i, before;
	size_t len = 192 * MB;
	uint64_t *map;

	if (!write_file("/sys/block/zram0/disksize", "1G"))
		return 0;
	{
		/* Header swap versi 1 */
		int fd = open("/dev/zram0", O_RDWR);
		char *head = calloc(1, page);

		if (fd < 0 || !head)
			return 0;
		*(uint32_t *)(head + 1024) = 1;
		*(uint32_t *)(head + 1028) = 1024 * MB / page - 1;
		memcpy(head + page - 10, "SWAPSPACE2", 10);
		if (write(fd, head, page) != page)
			return 0;
		close(fd);
		free(head);
	}
	if (swapon("/dev/zram0", 0))
		return 0;
	mkdir("/cg", 0755);
	if (mount("cg", "/cg", "cgroup", 0, "memory") ||
	    mkdir("/cg/uji", 0755) ||
	    !write_file("/cg/uji/memory.limit_in_bytes", "67108864") ||
	    !write_file("/cg/uji/cgroup.procs", "1"))
		return 0;
	before = vmstat("pswpin");
	map = mmap(NULL, len, PROT_READ | PROT_WRITE,
		   MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
	if (map == MAP_FAILED)
		return 0;
	for (i = 0; i < (long)(len / page); i++)
		map[i * page / 8] = i * 0x9e3779b97f4a7c15ULL;
	for (i = 0; i < (long)(len / page); i++)
		if (map[i * page / 8] != i * 0x9e3779b97f4a7c15ULL)
			return 0;
	munmap(map, len);
	printf("INFO pswpin %ld\n", vmstat("pswpin") - before);
	return vmstat("pswpin") > before &&
	       write_file("/cg/cgroup.procs", "1") && !swapoff("/dev/zram0");
}

/* LZ4 dipakai EROFS dan bisa dipilih untuk zram. Isinya campuran mudah dan sulit. */
static int test_zram_lz4(void)
{
	unsigned int *data = malloc(MB), *back = malloc(MB);
	size_t words = MB / sizeof(*data), i;
	int fd, round, ok = 1;

	if (!data || !back || !write_file("/sys/block/zram0/reset", "1") ||
	    !write_file("/sys/block/zram0/comp_algorithm", "lz4") ||
	    !write_file("/sys/block/zram0/disksize", "64M"))
		return 0;
	fd = open("/dev/zram0", O_RDWR);
	for (round = 0; round < 128 && ok; round++) {
		srand(round % 64);
		for (i = 0; i < words; i++)
			data[i] = i % (round % 64 + 2) ? i / 7 * round : rand();
		if (round < 64)
			ok = pwrite(fd, data, MB, round * MB) == (ssize_t)MB;
		else
			ok = pread(fd, back, MB, (round - 64) * MB) ==
			     (ssize_t)MB;
		if (round == 63) {
			fsync(fd);
			write_file("/proc/sys/vm/drop_caches", "3");
		}
		if (round < 64)
			continue;
		for (i = 0; i < words && ok; i++)
			ok = back[i] == (i % (round % 64 + 2) ?
					 i / 7 * (round - 64) : data[i]);
	}
	close(fd);
	free(data);
	free(back);
	return ok && write_file("/sys/block/zram0/reset", "1");
}

/* Satu transaksi Binder dari anak ke context manager. */
static int binder_open(void)
{
	int fd = open("/dev/binderfs/uji", O_RDWR | O_CLOEXEC);

	if (fd >= 0 && mmap(NULL, 128 * 1024, PROT_READ, MAP_PRIVATE, fd, 0) ==
		       MAP_FAILED)
		return -1;
	return fd;
}

static int binder_io(int fd, void *out, size_t out_len, void *in, size_t in_len,
		     size_t *got)
{
	struct binder_write_read bwr = {
		.write_size = out_len, .write_buffer = (uintptr_t)out,
		.read_size = in_len, .read_buffer = (uintptr_t)in,
	};
	int ret = ioctl(fd, BINDER_WRITE_READ, &bwr);

	*got = bwr.read_consumed;
	return ret;
}

/* Cari perintah pembawa transaksi di buffer baca. */
static struct binder_transaction_data *find(char *buf, size_t len, uint32_t want)
{
	size_t at = 0;

	while (at + 4 <= len) {
		uint32_t cmd = *(uint32_t *)(buf + at);

		if (cmd == want)
			return (void *)(buf + at + 4);
		at += 4 + _IOC_SIZE(cmd);
	}
	return NULL;
}

struct __attribute__((packed)) binder_cmd {
	uint32_t cmd;
	struct binder_transaction_data tr;
};

static int test_binder(void)
{
	uint32_t looper = BC_ENTER_LOOPER, value = 0x666;
	/* Nomor perangkat 32 bit di 4.19.325, 8 bit di 4.19.191 dan stock. */
	struct { char name[256]; uint32_t major, minor; } dev = { .name = "uji" };
	struct { char name[256]; uint8_t major, minor; } old = { .name = "uji" };
	struct binder_transaction_data *tr = NULL;
	int fd, control, status, zero = 0, tries;
	char buf[1024];
	size_t got;
	pid_t child;

	mkdir("/dev/binderfs", 0755);
	if (mount("binder", "/dev/binderfs", "binder", 0, NULL))
		return 0;
	control = open("/dev/binderfs/binder-control", O_RDONLY);
	if (control < 0 || (ioctl(control, _IOWR('b', 1, dev), &dev) &&
			    ioctl(control, _IOWR('b', 1, old), &old)))
		return 0;
	fd = binder_open();
	if (fd < 0 || ioctl(fd, BINDER_SET_CONTEXT_MGR, &zero))
		return 0;

	child = fork();
	if (!child) {
		struct binder_cmd c = { .cmd = BC_TRANSACTION };
		int cfd = binder_open();

		c.tr.code = 7;
		c.tr.data_size = sizeof(value);
		c.tr.data.ptr.buffer = (uintptr_t)&value;
		if (cfd < 0 || binder_io(cfd, &c, sizeof(c), buf, sizeof(buf), &got))
			_exit(1);
		while (!(tr = find(buf, got, BR_REPLY)))
			if (binder_io(cfd, NULL, 0, buf, sizeof(buf), &got))
				_exit(2);
		_exit(*(uint32_t *)(uintptr_t)tr->data.ptr.buffer != value + 1);
	}

	binder_io(fd, &looper, sizeof(looper), NULL, 0, &got);
	for (tries = 0; !tr && tries < 10; tries++) {
		if (binder_io(fd, NULL, 0, buf, sizeof(buf), &got))
			return 0;
		tr = find(buf, got, BR_TRANSACTION);
	}
	if (tr && tr->code == 7) {
		struct binder_cmd c = { .cmd = BC_REPLY };

		value = *(uint32_t *)(uintptr_t)tr->data.ptr.buffer + 1;
		c.tr.data_size = sizeof(value);
		c.tr.data.ptr.buffer = (uintptr_t)&value;
		if (binder_io(fd, &c, sizeof(c), NULL, 0, &got))
			return 0;
	}
	return waitpid(child, &status, 0) == child && !status;
}

/* Tulis, lepas, pasang lagi, lalu baca. */
static int test_fs(const char *type, const char *dev, unsigned long flags,
		   const char *options)
{
	char path[64], data[4096], back[4096];
	int fd, i, ok = 1;

	mkdir("/mnt", 0755);
	if (mount(dev, "/mnt", type, flags, options))
		return 0;
	for (i = 0; i < 200 && ok; i++) {
		snprintf(path, sizeof(path), "/mnt/f%d", i);
		memset(data, i, sizeof(data));
		fd = open(path, O_CREAT | O_WRONLY, 0600);
		ok = fd >= 0 && write(fd, data, sizeof(data)) == sizeof(data);
		close(fd);
	}
	sync();
	if (umount("/mnt") || mount(dev, "/mnt", type, flags, options))
		return 0;
	for (i = 0; i < 200 && ok; i++) {
		snprintf(path, sizeof(path), "/mnt/f%d", i);
		memset(data, i, sizeof(data));
		fd = open(path, O_RDONLY);
		ok = fd >= 0 && read(fd, back, sizeof(back)) == sizeof(back) &&
		     !memcmp(data, back, sizeof(back));
		close(fd);
	}
	return !umount("/mnt") && ok;
}

/* Nama panjang, ganti nama, direktori, berkas besar dan hapus. */
static int test_exfat_files(const char *dev)
{
	static char block[MB];
	char path[300];
	struct stat st;
	DIR *dir;
	int fd, i, count = 0, ok = 1;

	if (mount(dev, "/mnt", "exfat", 0, EXFAT_OPTIONS))
		return 0;
	mkdir("/mnt/direktori", 0755);
	for (i = 0; i < 300 && ok; i++) {
		snprintf(path, sizeof(path),
			 "/mnt/direktori/Berkas dengan nama panjang é日本 %d", i);
		fd = open(path, O_CREAT | O_WRONLY, 0600);
		ok = fd >= 0 && write(fd, path, 10) == 10;
		close(fd);
	}
	ok = ok && !rename(path, "/mnt/pindah") &&
	     !stat("/mnt/PINDAH", &st) && st.st_size == 10 &&
	     st.st_uid == 1023 && (st.st_mode & 0777) == 0770;
	fd = open("/mnt/besar", O_CREAT | O_RDWR, 0600);
	for (i = 0; i < 16 && ok; i++) {
		memset(block, i + 1, sizeof(block));
		ok = write(fd, block, sizeof(block)) == sizeof(block);
	}
	ok = ok && !fsync(fd) && !ftruncate(fd, 5 * MB + 3) &&
	     pread(fd, block, 1, 4 * MB) == 1 && block[0] == 5;
	close(fd);
	dir = opendir("/mnt/direktori");
	while (dir && readdir(dir))
		count++;
	if (dir)
		closedir(dir);
	/* 299 berkas, "." dan ".." */
	ok = ok && count == 301 && !unlink("/mnt/pindah");
	return !umount("/mnt") && ok;
}

static uint32_t get32(const unsigned char *at)
{
	return at[0] | at[1] << 8 | at[2] << 16 | (uint32_t)at[3] << 24;
}

/* Rantai cluster direktori akar menunjuk dirinya sendiri, tanpa tabel upcase */
static void make_exfat_loop(unsigned char *disk)
{
	unsigned int sector = 1U << disk[108], cluster = sector << disk[109];
	uint32_t root = get32(disk + 96), i;
	unsigned char *fat = disk + get32(disk + 80) * sector + root * 4;
	unsigned char *dir = disk + get32(disk + 88) * sector +
			     (root - 2) * cluster;

	for (i = 0; i < 4; i++)
		fat[i] = root >> (8 * i);
	for (i = 0; i < cluster; i += 32)
		if (dir[i] == 0x82)
			dir[i] = 0x02;
}

/*
 * Kartu SD bisa rusak atau dibuat dengan sengaja. Kernel boleh menolak isinya,
 * tetapi tidak boleh macet atau salah memori. Uji ini merusak /dev/vdd.
 */
/* Tiap putaran punya benih sendiri, jadi bisa dibagi ke beberapa VM. */
static int exfat_part, exfat_parts = 1;

static int test_exfat_damaged(void)
{
	size_t size = 4 * MB;
	unsigned char *good = malloc(size), *bad = malloc(size);
	int fd = open("/dev/vdd", O_RDWR), round, i, mounted = 0;
	struct dirent *entry;
	char path[300];
	DIR *dir;

	if (fd < 0 || !good || !bad || pread(fd, good, size, 0) != (ssize_t)size)
		return 0;
	memcpy(bad, good, size);
	make_exfat_loop(bad);
	if (pwrite(fd, bad, size, 0) != (ssize_t)size || fsync(fd) ||
	    !mount("/dev/vdd", "/mnt", "exfat", 0, EXFAT_OPTIONS)) {
		printf("INFO exfat melingkar tidak ditolak\n");
		return 0;
	}
	for (round = exfat_part; round < 150; round += exfat_parts) {
		srand(666 + round);
		memcpy(bad, good, size);
		for (i = 0; i < 1 + round % 24; i++) {
			size_t at = rand() % (size / 512) * 512;

			/* Sektor kosong tidak menguji apa pun. */
			while (at < size - 512 && !bad[at] && !bad[at + 32])
				at += 512;
			/* Boot sector dijaga checksum, jadi jarang diubah. */
			if (at < 24 * 512 && round % 10)
				continue;
			bad[at + rand() % 512] = rand();
		}
		if (pwrite(fd, bad, size, 0) != (ssize_t)size)
			return 0;
		fsync(fd);
		if (mount("/dev/vdd", "/mnt", "exfat", 0, EXFAT_OPTIONS))
			continue;
		mounted++;
		dir = opendir(round & 1 ? "/mnt" : "/mnt/direktori");
		for (i = 0; dir && i < 1000 && (entry = readdir(dir)); i++) {
			snprintf(path, sizeof(path), "/mnt/%s%s",
				 round & 1 ? "" : "direktori/", entry->d_name);
			if (i % 5 == 4)
				unlink(path);
			else
				access(path, F_OK);
		}
		if (dir)
			closedir(dir);
		close(open("/mnt/direktori/baru", O_CREAT | O_WRONLY, 0600));
		if (truncate("/mnt/besar", 7 * MB) || unlink("/mnt/besar"))
			errno = 0;
		if (umount("/mnt"))
			return 0;
	}
	close(fd);
	free(good);
	free(bad);
	printf("INFO exfat rusak terpasang %d\n", mounted);
	return mounted > 20 / exfat_parts;
}

/* netd menulis elemen 1 dari peta array. Kernel MediaTek pernah menolaknya. */
static int test_bpf_array(void)
{
	union bpf_attr attr = {
		.map_type = BPF_MAP_TYPE_ARRAY,
		.key_size = sizeof(uint32_t),
		.value_size = sizeof(uint32_t),
		.max_entries = 8,
	};
	int fd = syscall(__NR_bpf, BPF_MAP_CREATE, &attr, sizeof(attr));
	uint32_t key, value;
	int ok = fd >= 0;

	memset(&attr, 0, sizeof(attr));
	attr.map_fd = fd;
	attr.key = (uintptr_t)&key;
	attr.value = (uintptr_t)&value;
	for (key = 0; ok && key < 8; key++) {
		value = 0x666 + key;
		ok = !syscall(__NR_bpf, BPF_MAP_UPDATE_ELEM, &attr, sizeof(attr));
	}
	for (key = 0; ok && key < 8; key++)
		ok = !syscall(__NR_bpf, BPF_MAP_LOOKUP_ELEM, &attr, sizeof(attr)) &&
		     value == 0x666 + key;
	/* batas peta tetap harus dijaga */
	key = 8;
	if (ok)
		ok = syscall(__NR_bpf, BPF_MAP_UPDATE_ELEM, &attr,
			     sizeof(attr)) < 0 && errno == E2BIG;
	if (fd >= 0)
		close(fd);
	return ok;
}

static void test_kernel(void)
{
	result("anon_vma", test_anon_vma());
	result("binder", test_binder());
	result("bpf array", test_bpf_array());
	result("swap zram", test_swap());
	result("zram lz4", test_zram_lz4());
	result("ext4", test_fs("ext4", "/dev/vda", 0, NULL));
	result("f2fs", test_fs("f2fs", "/dev/vdb", 0, NULL));
	/* opsi /data di fstab stock X666 */
	result("f2fs opsi data", test_fs("f2fs", "/dev/vdb",
		MS_NOATIME | MS_NOSUID | MS_NODEV,
		"discard,noflush_merge,fsync_mode=nobarrier,reserve_root=134217,"
		"resgid=1065,tran_gc,inlinecrypt"));
}

static void test_exfat(void)
{
	mkdir("/mnt", 0755);
	result("exfat", test_fs("exfat", "/dev/vdc", 0, EXFAT_OPTIONS));
	result("exfat berkas", test_exfat_files("/dev/vdc"));
	result("exfat rusak", test_exfat_files("/dev/vdd") &&
	       test_exfat_damaged());
}

int main(int argc, char **argv)
{
	struct utsname name;

	if (getpid() != 1)
		return getuid() || geteuid() ? 5 : KSU_SU_OK;

	mkdir("/dev", 0755);
	mkdir("/proc", 0755);
	mkdir("/sys", 0755);
	mount("dev", "/dev", "devtmpfs", 0, NULL);
	mount("proc", "/proc", "proc", 0, NULL);
	mount("sys", "/sys", "sysfs", 0, NULL);
	dup2(open("/dev/console", O_RDWR), 0);
	dup2(0, 1);
	dup2(0, 2);
	setvbuf(stdout, NULL, _IOLBF, 0);
	uname(&name);
	errno = 0;
	printf("INIT pid %d %s %s\n", getpid(), name.release, name.machine);

	result("pid 1", getpid() == 1);
	if (argc > 1 && !strcmp(argv[argc - 1], "ksu"))
		test_ksu();
	else if (argc > 1 && !strcmp(argv[argc - 1], "mmc"))
		test_mmc();
	else if (argc > 1 && !strcmp(argv[argc - 1], "mem"))
		test_mem();
	else if (argc > 1 && !strncmp(argv[argc - 1], "exfat", 5)) {
		sscanf(argv[argc - 1], "exfat:%d/%d", &exfat_part,
		       &exfat_parts);
		test_exfat();
	} else if (argc > 1 && !strncmp(argv[argc - 1], "erofs", 5)) {
		int part = 0, parts = 1;

		sscanf(argv[argc - 1], "erofs:%d/%d", &part, &parts);
		test_erofs(part, parts);
	} else
		test_kernel();
	printf("SELESAI gagal=%d\n", failed);
	sync();
	reboot(RB_POWER_OFF);
	return 0;
}
