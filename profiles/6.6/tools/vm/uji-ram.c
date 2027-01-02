// SPDX-License-Identifier: GPL-2.0-only
/*
 * Pengganti init Android di VM untuk menguji x666_ram.ko. Menulis lewat semua
 * jalur yang dikenal, membandingkan hasil baca dengan salinan di memori, lalu
 * mencoba menembus penahan. Disk diperiksa dari luar VM setelahnya.
 */
#pragma clang diagnostic ignored "-Wunused-function"
#define main uji_kunci_main
#include "../image/uji-kunci.c"
#undef main
#include <linux/mmc/ioctl.h>
#include <linux/reboot.h>

#define REGION (4 << 20)
#define PROCS 4
#define OPS 400
#define KMSG "/dev/kmsg"

static void note(const char *what, long value)
{
	char line[200];
	int fd = open(KMSG, O_WRONLY);

	join(line, sizeof(line), "<4>x666-uji: ", what, " ", ltoa(value), "\n", NULL);
	write(fd, line, strlen(line));
	close(fd);
}

static u32 seed;

static u32 rnd(void)
{
	seed ^= seed << 13;
	seed ^= seed >> 17;
	return seed ^= seed << 5;
}

static int write_at(int fd, const void *data, size_t size, u64 at)
{
	return my_syscall4(__NR_pwrite64, fd, data, size, at) == (long)size ? 0 : -1;
}

/* Node /dev/uji-NAMA untuk partisi, dari PARTNAME di sysfs. start dalam bita. */
static int make_node(const char *name, char *path, size_t size, u64 *start)
{
	char want[64], file[128], *at;
	u8 *text;
	int i;

	join(want, sizeof(want), "PARTNAME=", name, "\n", NULL);
	for (i = 1; i < 16; i++) {
		char part[16], number[8];
		unsigned int major, minor;

		itoa_r(i, number);
		join(part, sizeof(part), "mmcblk0p", number, NULL);
		join(file, sizeof(file), "/sys/class/block/", part, NULL);
		if (load(file, "uevent", &text) <= 0)
			continue;
		for (at = (char *)text; *at && strncmp(at, want, strlen(want)); at++)
			;
		if (!*at)
			continue;
		major = atoi((char *)text + 6);
		for (at = (char *)text; strncmp(at, "MINOR=", 6); at++)
			;
		minor = atoi(at + 6);
		if (start) {
			load(file, "start", &text);
			*start = atol((char *)text) * 512;
		}
		join(path, size, "/dev/uji-", name, NULL);
		unlink(path);
		return mknod(path, S_IFBLK | 0600, major << 8 | minor);
	}
	return -1;
}

/* Operasi acak di satu daerah. Setiap bacaan harus sama dengan salinannya. */
static int churn(const char *path, int number)
{
	u8 *model = alloc(REGION), *buffer = alloc(256 << 10);
	u64 base = (u64)number * REGION, range[2];
	int fd = open(path, O_RDWR | O_DIRECT), i;

	seed = 0x1234567 + number * 7919;
	if (fd < 0 || read_at(fd, model, REGION, base))
		return 1;
	for (i = 0; i < OPS; i++) {
		u32 kind = rnd() % 10, size = (rnd() % (rnd() % 4 ? 32 : 512) + 1) * 512;
		u32 at = rnd() % ((REGION - size) / 512) * 512, j;

		if (!kind) {
			/* Isi setelah discard tidak dijanjikan, jadi langsung ditulis lagi. */
			range[0] = base + at;
			range[1] = size;
			if (ioctl(fd, BLKDISCARD, range))
				return 2;
		}
		if (kind < 5) {
			for (j = 0; j < size; j += 4)
				*(u32 *)(buffer + j) = rnd();
			if (write_at(fd, buffer, size, base + at))
				return 3;
			memcpy(model + at, buffer, size);
		} else {
			if (read_at(fd, buffer, size, base + at))
				return 4;
			if (memcmp(buffer, model + at, size))
				return 5;
		}
	}
	for (i = 0; i < REGION; i += 256 << 10)
		if (read_at(fd, buffer, 256 << 10, base + i) ||
		    memcmp(buffer, model + i, 256 << 10))
			return 6;
	return 0;
}

static int churn_all(const char *path)
{
	int i, status, bad = 0;

	for (i = 0; i < PROCS; i++)
		if (!fork())
			exit(churn(path, i));
	for (i = 0; i < PROCS; i++) {
		wait(&status);
		if (status)
			bad = status;
	}
	return bad;
}

/* Kirim satu perintah mentah lewat ioctl eMMC. Hasil: 0 bila diterima. */
static int raw(int fd, u32 opcode, u32 arg, int writes)
{
	static u8 data[512];
	struct mmc_ioc_cmd cmd = {
		.write_flag = writes, .opcode = opcode, .arg = arg,
		.flags = 0x15 | (writes ? 1 << 5 : 0), .blksz = 512, .blocks = writes,
	};

	memset(data, 0xa5, sizeof(data));
	mmc_ioc_cmd_set_data(cmd, data);
	return ioctl(fd, MMC_IOC_CMD, &cmd);
}

/* Semua percobaan ini harus ditolak. Hasil: bit yang tembus. */
static int leak(u64 start)
{
	u8 *page = alloc(PAGE);
	int fd, through = 0;

	mknod("/dev/uji-disk", S_IFBLK | 0600, 179 << 8);
	fd = open("/dev/uji-disk", O_RDWR | O_DIRECT);
	if (fd < 0)
		return 1 << 8;
	memset(page, 0x5a, PAGE);
	through |= !write_at(fd, page, PAGE, start) << 0;
	through |= !raw(fd, 24, start / 512, 1) << 1;
	through |= !raw(fd, 25, start / 512, 1) << 2;
	through |= !raw(fd, 32, start / 512, 0) << 3;
	through |= !raw(fd, 38, 0, 0) << 4;
	return through;
}

static int file_test(const char *dir, int verify)
{
	u8 *data = alloc(64 << 10);
	char path[64];
	int i, j, fd;

	for (i = 0; i < 300; i++) {
		char number[12];

		itoa_r(i, number);
		join(path, sizeof(path), dir, "/f", number, NULL);
		seed = i + 99;
		fd = open(path, verify ? O_RDONLY : O_RDWR | O_CREAT, 0600);
		if (fd < 0)
			return 1;
		if (verify && read_at(fd, data, 64 << 10, 0))
			return 2;
		for (j = 0; j < 64 << 10; j += 4) {
			u32 value = rnd();

			if (verify && *(u32 *)(data + j) != value)
				return 3;
			*(u32 *)(data + j) = value;
		}
		if (!verify && (write_at(fd, data, 64 << 10, 0) ||
				(!(i % 10) && my_syscall1(__NR_fsync, fd))))
			return 4;
		close(fd);
	}
	return 0;
}

/* f2fs di atas dm-default-key, susunan yang dipakai vold. */
static int encrypted(const char *path)
{
	char source[24], text[129];
	struct stat st;
	u64 size;
	int fd = open(path, O_RDONLY), ret, control;

	if (fd < 0 || stat(path, &st) || ioctl(fd, BLKGETSIZE64, &size))
		return 10;
	close(fd);
	memset(text, '1', 64);
	memset(text + 64, '2', 64);
	text[128] = 0;
	device(source, sizeof(source), st.st_rdev);
	join(dm_target("default-key", size / PAGE * 8), sizeof(dm.target[0].params),
	     "aes-xts-plain64 ", text, " 0 ", source,
	     " 0 3 allow_discards sector_size:4096 iv_large_sectors", NULL);
	control = dm_call(DM_DEV_CREATE, "uji", 0) || dm_call(DM_TABLE_LOAD, "uji", 0) ||
		  dm_call(DM_DEV_SUSPEND, "uji", 0);
	if (control)
		return 11;
	mknod("/dev/uji-dm", S_IFBLK | 0600, dm.head.dev);
	mkdir("/uji", 0700);
	if (mount("/dev/uji-dm", "/uji", "f2fs", 0, "discard"))
		return 12;
	ret = file_test("/uji", 0);
	if (ret)
		return 20 + ret;
	if (umount2("/uji", 0))
		return 13;
	if (mount("/dev/uji-dm", "/uji", "f2fs", 0, "discard"))
		return 14;
	ret = file_test("/uji", 1);
	return ret ? 30 + ret : 0;
}

/* Tulis sampai batas RAM habis, lalu pastikan yang sudah ditulis tetap benar. */
static int overflow(const char *path)
{
	u8 *data = alloc(1 << 20), *check = alloc(1 << 20);
	u64 size, at, end = 0;
	int fd = open(path, O_RDWR | O_DIRECT);

	if (fd < 0 || ioctl(fd, BLKGETSIZE64, &size))
		return 1;
	for (at = 0; at + (1 << 20) <= size; at += 1 << 20) {
		memset(data, at >> 20, 1 << 20);
		if (write_at(fd, data, 1 << 20, at))
			break;
		end = at + (1 << 20);
	}
	note("penuh setelah MB", end >> 20);
	if (!end || at + (1 << 20) > size)
		return 2;
	for (at = 0; at < end; at += 1 << 20) {
		memset(data, at >> 20, 1 << 20);
		if (read_at(fd, check, 1 << 20, at) || memcmp(data, check, 1 << 20))
			return 3;
	}
	return 0;
}

int main(void)
{
	char path[64], text[16];
	u64 start;
	u8 *mode;

	mount("proc", "/proc", "proc", 0, 0);
	mount("sysfs", "/sys", "sysfs", 0, 0);
	mknod("/dev/device-mapper", S_IFCHR | 0600, 10 << 8 | 236);
	memset(text, 0, sizeof(text));
	if (load("/x666", "uji", &mode) <= 0)
		mode = (u8 *)"";
	note("mulai", 0);
	note("acak", make_node("super", path, sizeof(path), &start) ?: churn_all(path));
	note("tembus", leak(start));
	note("f2fs", make_node("userdata", path, sizeof(path), NULL) ?: encrypted(path));
	note("batas", make_node("tranfs", path, sizeof(path), NULL) ?: overflow(path));
	note("selesai", 0);
	if (*mode == 'r')
		reboot(LINUX_REBOOT_CMD_RESTART);
	for (;;)
		sleep(60);
}
