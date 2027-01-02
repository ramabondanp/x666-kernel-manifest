// SPDX-License-Identifier: GPL-2.0-only
/*
 * Cari sensor, baca kalibrasi dan gerakkan lensa lewat ioctl yang dipakai HAL
 * kamera vendor 4.19, lalu buka semua driver ISP. Gambar tidak diuji.
 */
#include <linux/reboot.h>

#define FEATURE_CONTROL _IOWR('i', 15, struct feature)
#define SENSOR_OPEN 3105
#define SENSOR_CLOSE 3106
#define SENSOR_SET_DRIVER 3107
#define EEPROM_SET_SENSOR _IOW('i', 10, unsigned int)
#define LENS_MOVE _IOW('A', 1, unsigned int)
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
	printf("uji-camera: selesai, %d salah\n", wrong);
	sleep(1);
	reboot(LINUX_REBOOT_CMD_RESTART);
	return 1;
}
