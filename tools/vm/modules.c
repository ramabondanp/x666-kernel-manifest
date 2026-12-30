// SPDX-License-Identifier: GPL-2.0-only
/* PID 1 untuk modules.py. Hasil ditulis ke log kernel dengan awalan VMU. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define CHIP 0x6833

static int kmsg;

/* Urutan muat. wmt_drv dipakai hampir semua modul lain. */
static const char *const modules[] = {
	"wmt_drv", "connfem", "fmradio_drv_mt6631", "gps_drv",
	"wmt_chrdev_wifi", "wlan_drv_gen4m", "bt_drv_connac1x",
};

/* ioctl /dev/wmtdetect yang dipakai wmt_loader, nomor dari wmt_detect.h */
static const struct {
	const char *name;
	unsigned long cmd;
	long arg;
} steps[] = {
	{ "chip soc", _IOR('w', 3, int), 0 },
	{ "atur chip", _IOW('w', 1, int), CHIP },
	{ "init hw", _IOR('w', 10, int), CHIP },
	{ "chip a-die", _IOR('w', 9, int), 0 },
	{ "init modul", _IOR('w', 4, int), CHIP },
	{ "bersihkan", _IOR('w', 5, int), 0 },
};

/* Satu write() ke /dev/kmsg harus berisi satu baris utuh. */
static void say(const char *format, ...)
{
	char line[400];
	va_list args;
	int len = sprintf(line, "<2>VMU ");

	va_start(args, format);
	vsnprintf(line + len, sizeof(line) - len, format, args);
	va_end(args);
	if (write(kmsg, line, strlen(line)) < 0)
		_exit(1);
}

static void load(const char *what, const char *name)
{
	char path[64];
	int fd, ret;

	snprintf(path, sizeof(path), "/m/%s.ko", name);
	fd = open(path, O_RDONLY);
	errno = 0;
	ret = syscall(SYS_finit_module, fd, "", 0);
	say("HASIL %s %s = %d errno %d", what, name, ret, errno);
	close(fd);
}

/* Kernel HP tidak punya devtmpfs. */
static void make_nodes(void)
{
	char path[300], target[300];
	struct dirent *entry;
	unsigned int major, minor;
	DIR *dir = opendir("/sys/dev/char");
	ssize_t len;

	while (dir && (entry = readdir(dir))) {
		if (sscanf(entry->d_name, "%u:%u", &major, &minor) != 2)
			continue;
		snprintf(path, sizeof(path), "/sys/dev/char/%s", entry->d_name);
		len = readlink(path, target, sizeof(target) - 1);
		if (len < 0)
			continue;
		target[len] = 0;
		snprintf(path, sizeof(path), "/dev/%s",
			 strrchr(target, '/') + 1);
		mknod(path, S_IFCHR | 0600, makedev(major, minor));
	}
	if (dir)
		closedir(dir);
}

static void init_like_android(void)
{
	int fd = open("/dev/wmtdetect", O_RDWR), ret;
	size_t i;

	for (i = 0; i < ARRAY_SIZE(steps); i++) {
		errno = 0;
		ret = ioctl(fd, steps[i].cmd, steps[i].arg);
		say("HASIL ioctl %s = %d errno %d", steps[i].name, ret, errno);
	}
	close(fd);
}

static void open_devices(void)
{
	static const char *const names[] = {
		"stpwmt", "wmtdetect", "wmtWifi", "stpbt", "stpgps", "stpgps2",
		"gps_emi", "fm", "connfem", "fw_log_wmt", "fw_log_wifi",
		"fw_log_bt", "fw_log_gps",
	};
	char path[64], data[64];
	int fd, ret, opened;
	size_t i;

	for (i = 0; i < ARRAY_SIZE(names); i++) {
		snprintf(path, sizeof(path), "/dev/%s", names[i]);
		errno = 0;
		fd = open(path, O_RDWR | O_NONBLOCK);
		opened = errno;
		errno = 0;
		ret = fd < 0 ? 0 : read(fd, data, sizeof(data));
		say("HASIL buka %s errno %d, baca %d errno %d", names[i],
		    opened, ret, errno);
		if (fd >= 0)
			close(fd);
	}
}

/* Wi-Fi harus gagal menyala tanpa chip, lalu mati dengan bersih. */
static void toggle_wifi(void)
{
	int fd = open("/dev/wmtWifi", O_WRONLY), ret;

	errno = 0;
	ret = write(fd, "1", 1);
	say("HASIL wifi nyala = %d errno %d", ret, errno);
	errno = 0;
	ret = write(fd, "0", 1);
	say("HASIL wifi mati = %d errno %d", ret, errno);
	close(fd);
}

/* Tulis nilai ke berkas cgroup. */
static int put(const char *dir, const char *file, const char *value)
{
	char path[96];
	int fd, ret;

	snprintf(path, sizeof(path), "%s/%s", dir, file);
	fd = open(path, O_WRONLY);
	if (fd < 0)
		return -1;
	ret = write(fd, value, strlen(value));
	close(fd);
	return ret < 0 ? -1 : 0;
}

static long long now_ms(void)
{
	struct timespec ts;

	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec * 1000LL + ts.tv_nsec / 1000000;
}

/* Tugas di CPU 1 yang bergantian sibuk dan tidur. */
static pid_t worker(const char *group, int busy_ms, int sleep_us)
{
	pid_t pid = fork();
	cpu_set_t cpus;

	if (pid)
		return pid;
	CPU_ZERO(&cpus);
	CPU_SET(1, &cpus);
	if (sched_setaffinity(0, sizeof(cpus), &cpus) ||
	    put(group, "tasks", "0"))
		_exit(1);
	for (;;) {
		long long end = now_ms() + busy_ms;

		while (now_ms() < end)
			;
		usleep(sleep_us);
	}
}

/*
 * Ubah batas clock grup selagi tugasnya berjalan, seperti pengatur daya
 * Android. Hitungan uclamp yang rusak memicu WARNING dari scheduler.
 */
static void change_uclamp(void)
{
	static const char *const high = "/stune/high", *const low = "/stune/low";
	long long end;
	pid_t pids[2];
	int i, writes = 0, failed = 0, status;

	mkdir("/stune", 0755);
	failed |= mount("stune", "/stune", "cgroup", 0, "schedtune");
	failed |= mkdir(high, 0755);
	failed |= mkdir(low, 0755);
	failed |= put(low, "schedtune.uclamp.max", "20");
	failed |= put(high, "schedtune.uclamp.max", "60");
	if (failed) {
		say("UCLAMP gagal disiapkan errno %d", errno);
		return;
	}
	pids[0] = worker(high, 5, 1000);
	pids[1] = worker(low, 1, 2000);
	for (end = now_ms() + 5000; now_ms() < end; writes++) {
		failed |= put(high, "schedtune.uclamp.max",
			      writes % 2 ? "60" : "65");
		usleep(500);
	}
	for (i = 0; i < 2; i++) {
		failed |= waitpid(pids[i], &status, WNOHANG) != 0;
		kill(pids[i], SIGKILL);
		waitpid(pids[i], &status, 0);
	}
	say("UCLAMP %s, %d kali", failed ? "gagal" : "selesai", writes);
}

int main(void)
{
	size_t i;

	mkdir("/dev", 0755);
	mkdir("/proc", 0755);
	mkdir("/sys", 0755);
	mknod("/dev/kmsg", S_IFCHR | 0600, makedev(1, 11));
	kmsg = open("/dev/kmsg", O_WRONLY);
	mount("proc", "/proc", "proc", 0, NULL);
	mount("sys", "/sys", "sysfs", 0, NULL);

	for (i = 0; i < ARRAY_SIZE(modules); i++)
		load("muat", modules[i]);
	make_nodes();
	init_like_android();
	/* init Android memuat sebagian modul setelah wmt_loader selesai. */
	for (i = 0; i < ARRAY_SIZE(modules); i++)
		load("ulang", modules[i]);
	make_nodes();
	open_devices();
	toggle_wifi();
	change_uclamp();
	sleep(3);
	say("SELESAI");
	for (;;)
		pause();
}
