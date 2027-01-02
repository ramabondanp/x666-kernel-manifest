// SPDX-License-Identifier: GPL-2.0-only
/* Jalankan fuelgauged bawaan HP dan catat persen baterai yang dilaporkan. */
#include <linux/reboot.h>

static char *envp[] = { "LD_LIBRARY_PATH=/vendor/lib:/system/lib", "PATH=/system/bin",
			"LD_PRELOAD=/system/lib/libproperti-vm.so", NULL };

static int number(const char *path)
{
	char text[32] = "";
	int fd = open(path, O_RDONLY);

	if (fd < 0 || read(fd, text, sizeof(text) - 1) <= 0)
		strlcpy(text, "-1000", sizeof(text));
	close(fd);
	return atoi(text);
}

static void set(const char *path, const char *text)
{
	int fd = open(path, O_WRONLY);

	if (fd < 0 || write(fd, text, strlen(text)) < 0)
		printf("uji-baterai: SALAH %s %d\n", path, errno);
	close(fd);
}

static int start(void)
{
	char *argv[] = { "/vendor/bin/fuelgauged", NULL };
	int pid = fork();

	if (!pid) {
		execve(argv[0], argv, envp);
		printf("uji-baterai: SALAH fuelgauged tidak bisa dijalankan %d\n", errno);
		exit(1);
	}
	return pid;
}

static void watch(const char *name, int seconds)
{
	for (; seconds > 0; seconds -= 2) {
		sleep(2);
		printf("uji-baterai: %s persen %d\n", name,
		       number("/sys/class/power_supply/battery/capacity"));
	}
}

static void files(void)
{
	char buffer[2048];
	int fd = open("/mnt/vendor/nvcfg/fg", O_RDONLY | O_DIRECTORY), size, at;

	while ((size = getdents64(fd, (void *)buffer, sizeof(buffer))) > 0)
		for (at = 0; at < size; at += ((struct linux_dirent64 *)(buffer + at))->d_reclen)
			printf("uji-baterai: berkas %s\n",
			       ((struct linux_dirent64 *)(buffer + at))->d_name);
	close(fd);
}

int main(void)
{
	int pid, status;

	mkdir("/dev", 0755);
	mount("dev", "/dev", "tmpfs", 0, 0);
	mount("proc", "/proc", "proc", 0, 0);
	mount("sys", "/sys", "sysfs", 0, 0);
	mkdir("/dev/socket", 0755);
	mkdir("/mnt", 0755);
	mkdir("/mnt/vendor", 0755);
	mkdir("/mnt/vendor/nvcfg", 0755);
	mkdir("/mnt/vendor/nvcfg/fg", 0755);
	mknod("/dev/null", S_IFCHR | 0666, makedev(1, 3));
	mknod("/dev/kmsg", S_IFCHR | 0666, makedev(1, 11));
	mknod("/dev/console", S_IFCHR | 0600, makedev(5, 1));
	close(0);
	close(1);
	close(2);
	open("/dev/console", O_RDWR);
	dup(0);
	dup(0);

#ifdef TANPA_DAEMON
	/* Seperti recovery: kernel harus mengambil alih setelah batas waktu. */
	watch("sendiri", 76);
	printf("uji-baterai: %s\n", "selesai");
	sleep(1);
	reboot(LINUX_REBOOT_CMD_RESTART);
#endif
	pid = start();
	watch("kosong", 20);
	printf("uji-baterai: daemon %s\n", waitpid(pid, &status, WNOHANG) ? "MATI" : "hidup");
	files();

	/* init Android menjalankan ulang daemon yang mati */
	kill(pid, SIGKILL);
	waitpid(pid, &status, 0);
	pid = start();
	watch("ulang", 10);

	set("/sys/module/battery_vm/parameters/rate", "-40");
	watch("isi", 20);
	printf("uji-baterai: daemon %s\n", waitpid(pid, &status, WNOHANG) ? "MATI" : "hidup");
	printf("uji-baterai: %s\n", "selesai");
	sleep(1);
	reboot(LINUX_REBOOT_CMD_RESTART);
	return 1;
}
