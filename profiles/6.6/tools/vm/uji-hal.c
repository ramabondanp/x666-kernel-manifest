// SPDX-License-Identifier: GPL-2.0-only
/*
 * Pakai GED, sensor dan /proc/cpuinfo seperti pustaka vendor 4.19, lalu mati.
 * Ukuran region disalin dari gralloc_extra bawaan HP.
 */
#include <linux/ioctl.h>
#include <linux/reboot.h>
#include <linux/types.h>

enum { GE_ALLOC = 100, GE_GET, GE_SET };

struct package {
	__u32 id;
	__s32 size;
	void *in;
	__s32 in_size;
	void *out;
	__s32 out_size;
};

static const __u32 sizes[18] = {
	4, 272, 64, 24, 60, 224, 8, 16, 64, 16, 2572, 4, 60, 4, 96, 1024, 120, 64
};
static int ged, wrong;

static int call(int nr, void *in, int in_size, void *out, int out_size)
{
	struct package p = {
		.id = _IOWR('g', nr, struct package), .size = sizeof(p),
		.in = in, .in_size = in_size, .out = out, .out_size = out_size,
	};

	return ioctl(ged, p.id, &p);
}

/* Hasil: fd buffer, atau negatif bila ditolak. */
static int alloc(int count, int passed, __u32 first)
{
	__u32 in[1 + 32] = { count };
	__s32 out[2] = { -1, -1 };
	int i;

	for (i = 0; i < 32; i++)
		in[1 + i] = i < 18 ? sizes[i] : 32;
	in[1] = first;
	if (call(GE_ALLOC, in, 4 + 4 * passed, out, sizeof(out)))
		return -1;
	return out[0];
}

static int set(int fd, int region, int offset, __u32 value)
{
	__u32 in[5] = { fd, region, offset, 1, value };
	__s32 out = -1;

	return call(GE_SET, in, sizeof(in), &out, sizeof(out)) ?: out;
}

static int get(int fd, int region, int offset, __u32 *value)
{
	__u32 in[4] = { fd, region, offset, 1 };
	__s32 out[2] = { -1, 0 };
	int ret = call(GE_GET, in, sizeof(in), out, sizeof(out)) ?: out[0];

	*value = out[1];
	return ret;
}

static void check(const char *what, int good)
{
	wrong += !good;
	printf("uji-hal: %s %s\n", good ? "LULUS" : "SALAH", what);
}

static int load(const char *path, char *text, int size)
{
	int fd = open(path, O_RDONLY), length = 0, n;

	while ((n = read(fd, text + length, size - 1 - length)) > 0)
		length += n;
	close(fd);
	text[length] = 0;
	return length;
}

/* Baris terakhir harus nama SoC dari DT, misalnya MT6833 di HP. */
static void hardware(void)
{
	static char text[16384];
	char want[128], name[64];
	int length;

	load("/proc/device-tree/compatible", name, sizeof(name));
	strlcpy(want, "Hardware\t: ", sizeof(want));
	strlcat(want, strchr(name, ',') ? strchr(name, ',') + 1 : name, sizeof(want));
	strlcat(want, "\n", sizeof(want));
	length = load("/proc/cpuinfo", text, sizeof(text)) - strlen(want);
	check("baris Hardware di akhir cpuinfo", length > 0 && !strcmp(text + length, want));
}

/* Pengganti ueventd. */
static int device(const char *path)
{
	char number[16];
	int major;

	load("/sys/class/hf_manager/hf_manager/dev", number, sizeof(number));
	major = atoi(number);
	mknod(path, S_IFCHR | 0600, makedev(major, 0));
	return open(path, O_RDWR);
}

/* Paket HAL sensor 4.19 selalu 68 byte. */
static void sensor(void)
{
	struct { __u8 type, pad[3], data[64]; } p = { .data[0] = 7, .data[40] = 9 };
	int fd = device("/hf_manager");

	check("perangkat hf_manager", fd >= 0);
	check("status siap sensor", !ioctl(fd, _IOWR('a', 8, p), &p) && p.data[0] <= 1);
	p.type = 1;
	check("status terdaftar sensor", !ioctl(fd, _IOWR('a', 1, p), &p) && p.data[0] <= 1);
	check("sisa paket utuh", p.data[40] == 9);
	p.type = 255;
	check("sensor 255 ditolak", ioctl(fd, _IOWR('a', 1, p), &p) < 0);
	p.type = 1;
	check("perintah 9 ditolak", ioctl(fd, _IOWR('a', 9, p), &p) < 0);
	check("ukuran lain ditolak", ioctl(fd, _IOWR('a', 1, __u32[16]), &p) < 0);
	close(fd);
}

int main(void)
{
	__u32 value;
	int fd, other, i, good = 1;

	mkdir("/proc", 0755);
	mkdir("/sys", 0755);
	mount("proc", "/proc", "proc", 0, NULL);
	mount("sys", "/sys", "sysfs", 0, NULL);
	hardware();
	sensor();
	ged = open("/proc/ged", O_RDWR);
	check("/proc/ged", ged >= 0);
	fd = alloc(18, 18, sizes[0]);
	check("18 region", fd > 0);
	for (i = 0; i < 18; i++) {
		int last = sizes[i] / 4 - 1;

		good &= !set(fd, i, last, 0x5a0000 + i);
		good &= !get(fd, i, last, &value) && value == 0x5a0000u + i;
		good &= !!set(fd, i, last + 1, 1) && !!get(fd, i, last + 1, &value);
	}
	check("tulis dan baca sampai batas tiap region", good);
	check("region ke-19 ditolak", set(fd, 18, 0, 1) && get(fd, 18, 0, &value));
	check("region negatif ditolak", set(fd, -1, 0, 1) != 0);
	other = alloc(22, 22, sizes[0]);
	check("22 region", other > 0 && !set(other, 21, 7, 1));
	check("17 region ditolak", alloc(17, 17, sizes[0]) < 0);
	check("23 region ditolak", alloc(23, 23, sizes[0]) < 0);
	check("jumlah negatif ditolak", alloc(-1, 18, sizes[0]) < 0);
	check("jumlah melebihi data ditolak", alloc(22, 18, sizes[0]) < 0);
	check("ukuran 0 ditolak", alloc(18, 18, 0) < 0);
	check("ukuran 8193 ditolak", alloc(18, 18, 8193) < 0);
	check("tutup", !close(fd) && !close(other) && set(fd, 0, 0, 1));
	printf("uji-hal: selesai, %d salah\n", wrong);
	sleep(8);
	reboot(LINUX_REBOOT_CMD_RESTART);
	return 1;
}
