// SPDX-License-Identifier: GPL-2.0-only
/*
 * Cari sensor, baca kalibrasi dan gerakkan lensa lewat ioctl yang dipakai HAL
 * kamera vendor 4.19, lalu buka semua driver ISP. Gambar tidak diuji.
 */
#include <linux/dma-heap.h>
#include <linux/reboot.h>

#define FEATURE_CONTROL _IOWR('i', 15, struct feature)
#define SENSOR_OPEN 3105
#define SENSOR_CLOSE 3106
#define SENSOR_SET_DRIVER 3107
#define EEPROM_SET_SENSOR _IOW('i', 10, unsigned int)
#define LENS_MOVE _IOW('A', 1, unsigned int)
#define CCU_ALLOC _IOW('c', 33, int)
#define CCU_FREE _IOW('c', 34, int)
#define ISP_IMPORT _IOW('k', 27, struct isp_buffer)
#define ISP_FREE _IOW('k', 28, struct isp_buffer)
#define ISP_FREE_MODULE _IOW('k', 30, unsigned int)
#define LENS_SET_NAME _IOW('A', 10, struct lens_name)

struct feature {
	unsigned int sensor;
	unsigned int id;
	void *data;
	unsigned int *length;
};

struct sensor {
	unsigned int id;
	char name[32];
	void *init;
};

struct lens_name {
	char name[32];
};

static int wrong;

static void check(const char *what, int good)
{
	wrong += !good;
	printf("uji-camera: %s %s\n", good ? "LULUS" : "SALAH", what);
}

/* Buat node di /dev dari nomor perangkat di sysfs. */
static int node(const char *sysfs, const char *dev)
{
	unsigned int major = 0, minor = 0, *part = &major;
	char text[32] = "";
	int i, fd;

	for (i = 0; i < 50; i++) {
		fd = open(sysfs, O_RDONLY);
		if (fd >= 0)
			break;
		usleep(100000);
	}
	if (fd < 0 || read(fd, text, sizeof(text) - 1) <= 0)
		return -1;
	close(fd);
	for (i = 0; text[i] && text[i] != '\n'; i++) {
		if (text[i] == ':')
			part = &minor;
		else
			*part = *part * 10 + text[i] - '0';
	}
	/* makedev() dari nolibc memotong minor di atas 255 */
	return mknod(dev, S_IFCHR | 0666,
		     major << 8 | (minor & 0xff) | (minor & ~0xff) << 12);
}

static int control(int fd, int sensor, int id, void *data, unsigned int size)
{
	struct feature feature = { .sensor = sensor, .id = id, .data = data, .length = &size };

	return ioctl(fd, FEATURE_CONTROL, &feature);
}

static void sensors(void)
{
	static const struct sensor want[] = {
		{ 0x38e1, "s5kjn1p740_mipi_raw", NULL },
		{ 0x08a3, "gc08a3p740_mipi_raw", NULL },
		{ 0x00ba, "gc6133p740_mipi_raw", NULL },
	};
	unsigned int i;
	int fd;

	node("/sys/class/sensordrv/kd_camera_hw/dev", "/dev/kd_camera_hw");
	fd = open("/dev/kd_camera_hw", O_RDWR);
	check("kd_camera_hw dibuka", fd >= 0);
	for (i = 0; i < 3; i++) {
		struct sensor found = { };

		control(fd, i, SENSOR_SET_DRIVER, &found, sizeof(found));
		printf("uji-camera: kamera %u id %x %s\n", i, found.id, found.name);
		check(want[i].name, found.id == want[i].id && !strcmp(found.name, want[i].name));
	}
	for (i = 0; i < 3; i++) {
		unsigned int none[2] = { };

		check("sensor dinyalakan", control(fd, i, SENSOR_OPEN, none, sizeof(none)) >= 0);
		check("sensor dimatikan", control(fd, i, SENSOR_CLOSE, none, sizeof(none)) >= 0);
	}
	close(fd);
}

static void eeprom(void)
{
	unsigned int i, id = 0x38e1, good = 1;
	unsigned char data[256];
	int fd;

	node("/sys/class/camera_eepromdrv0/camera_eeprom0/dev", "/dev/camera_eeprom0");
	fd = open("/dev/camera_eeprom0", O_RDWR);
	check("camera_eeprom0 dibuka", fd >= 0);
	check("sensor EEPROM dipilih", !ioctl(fd, EEPROM_SET_SENSOR, &id));
	lseek(fd, 0x1a41, SEEK_SET);
	check("EEPROM dibaca", read(fd, data, sizeof(data)) == sizeof(data));
	for (i = 0; i < sizeof(data); i++) {
		unsigned int reg = 0x1a41 + i;

		good &= data[i] == ((reg ^ reg >> 8 ^ 0xa5) & 0xff);
	}
	check("isi EEPROM benar", good);
	close(fd);
}

static void lens(void)
{
	struct lens_name name = { "AW8601WAF" };
	int fd;

	node("/sys/class/actuatordrv_main_af/MAINAF/dev", "/dev/MAINAF");
	fd = open("/dev/MAINAF", O_RDWR);
	check("MAINAF dibuka", fd >= 0);
	check("driver lensa dipilih", ioctl(fd, LENS_SET_NAME, &name) == 1);
	check("lensa bergerak", !ioctl(fd, LENS_MOVE, (void *)512L));
	check("posisi di luar batas ditolak", ioctl(fd, LENS_MOVE, (void *)2000L) < 0);
	close(fd);
}

/* Struktur pustaka vendor 4.19 untuk memori program CCU. */
struct ccu_memory {
	int fd;
	unsigned int aligned, mva, size, occupied, cached;
	_Bool log;
	char *va;
};

static void ccu(void)
{
	struct ccu_memory memory = { .size = 4 << 20, .cached = 0 };
	int fd = open("/dev/ccu", O_RDWR);

	check("CCU memberi memori program", !ioctl(fd, CCU_ALLOC, &memory));
	check("CCU melepas memori program", !ioctl(fd, CCU_FREE, &memory) && memory.size == 4 << 20);
	close(fd);
}

struct isp_buffer {
	unsigned int module;
	int port, fd;
	unsigned long long pa, va;
	unsigned int size;
	char name[64];
};

static int buffer(void)
{
	struct dma_heap_allocation_data data = { .len = 1 << 20, .fd_flags = O_RDWR | O_CLOEXEC };
	int heap = open("/dev/dma_heap/system", O_RDWR);
	int ret = ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &data);

	close(heap);
	return ret ? -1 : (int)data.fd;
}

static int buffers(void)
{
	char entry[512];
	int fd = open("/sys/kernel/dmabuf/buffers", O_RDONLY | O_DIRECTORY);
	int size, at, count = 0;

	while ((size = getdents64(fd, (void *)entry, sizeof(entry))) > 0)
		for (at = 0; at < size; at += ((struct linux_dirent64 *)(entry + at))->d_reclen)
			count += ((struct linux_dirent64 *)(entry + at))->d_name[0] != '.';
	close(fd);
	return count;
}

/* Kernel mencatat buffer baru di sysfs lewat workqueue, jadi tunggu sebentar. */
static int listed(int expected)
{
	int i;

	for (i = 0; i < 40 && buffers() != expected; i++)
		usleep(50000);
	return buffers() == expected;
}

/* Buffer yang dipakai ISP harus bertahan walau HAL menutup fd-nya. */
static void isp(void)
{
	struct isp_buffer data = { .module = 7, .port = 3 };
	int fd = open("/dev/camera-isp", O_RDWR), before, first;

	mkdir("/dev/dma_heap", 0755);
	node("/sys/class/dma_heap/system/dev", "/dev/dma_heap/system");
	usleep(200000);		/* buffer lama dilepas di belakang */
	before = buffers();
	first = data.fd = buffer();
	check("buffer ISP dipesan", data.fd > 0 && listed(before + 1));
	check("ISP memegang buffer", !ioctl(fd, ISP_IMPORT, &data) && !ioctl(fd, ISP_IMPORT, &data));
	close(data.fd);
	usleep(100000);
	check("buffer bertahan setelah ditutup", buffers() == before + 1);
	data.fd = buffer();
	check("fd yang sama untuk buffer baru", data.fd == first && !ioctl(fd, ISP_IMPORT, &data));
	close(data.fd);
	check("ISP melepas buffer pertama", !ioctl(fd, ISP_FREE, &data) &&
	      !ioctl(fd, ISP_FREE, &data));
	usleep(100000);
	check("buffer pertama hilang", buffers() == before + 1);
	check("ISP melepas semua buffer modul", !ioctl(fd, ISP_FREE_MODULE, &data.module));
	usleep(100000);
	check("buffer kedua hilang", buffers() == before);
	check("lepas berlebih ditolak", ioctl(fd, ISP_FREE, &data) < 0);
	data.port = 1000;
	data.fd = buffer();
	check("port yang tidak ada ditolak", ioctl(fd, ISP_IMPORT, &data) < 0);
	data.port = 3;
	check("ISP memegang lagi", !ioctl(fd, ISP_IMPORT, &data));
	close(data.fd);
	close(fd);
	usleep(200000);
	check("buffer dilepas bersama file", buffers() == before);
}

/*
 * Semua node yang dibuka HAL. Membuka driver juga menyalakan clock dan larb.
 * Mesin yang memerlukan mailbox GCE tidak dibuka karena VM tidak memilikinya.
 */
static void engines(void)
{
	static const char * const gce[][2] = {
		{ "/sys/class/MFBdrv/camera-mfb/dev", "/dev/camera-mfb" },
		{ "/sys/class/RSCdrv/camera-rsc/dev", "/dev/camera-rsc" },
		{ "/sys/class/DPEdrv/camera-dpe/dev", "/dev/camera-dpe" },
		{ "/sys/class/FDVTdrv/camera-fdvt/dev", "/dev/camera-fdvt" },
	};
	static const char * const names[][2] = {
		{ "/sys/class/ispdrv/camera-isp/dev", "/dev/camera-isp" },
		{ "/sys/class/dipdrv/camera-dip/dev", "/dev/camera-dip" },
		{ "/sys/class/CamMemDrv/camera-mem/dev", "/dev/camera-mem" },
		{ "/sys/class/ccudrv/ccu/dev", "/dev/ccu" },
		{ "/sys/class/seninf/seninf/dev", "/dev/seninf" },
	};
	unsigned int i;
	int fd;

	for (i = 0; i < sizeof(gce) / sizeof(*gce); i++)
		check(gce[i][1], !node(gce[i][0], gce[i][1]));
	for (i = 0; i < sizeof(names) / sizeof(*names); i++) {
		node(names[i][0], names[i][1]);
		fd = open(names[i][1], O_RDWR);
		check(names[i][1], fd >= 0);
		close(fd);
	}
}

int main(void)
{
	mkdir("/dev", 0755);
	mkdir("/proc", 0755);
	mkdir("/sys", 0755);
	mount("dev", "/dev", "tmpfs", 0, 0);
	mount("proc", "/proc", "proc", 0, 0);
	mount("sys", "/sys", "sysfs", 0, 0);
	mknod("/dev/null", S_IFCHR | 0666, makedev(1, 3));
	mknod("/dev/console", S_IFCHR | 0600, makedev(5, 1));
	close(0);
	close(1);
	close(2);
	open("/dev/console", O_RDWR);
	dup(0);
	dup(0);

	sensors();
	eeprom();
	lens();
	engines();
	ccu();
	isp();
	printf("uji-camera: selesai, %d salah\n", wrong);
	sleep(1);
	reboot(LINUX_REBOOT_CMD_RESTART);
	return 1;
}
