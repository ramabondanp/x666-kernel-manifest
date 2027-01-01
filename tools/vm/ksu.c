// SPDX-License-Identifier: GPL-2.0-only
/* Uji KernelSU untuk PID 1 di VM. Dijalankan bila run.py memakai --ksu. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <sys/xattr.h>
#include <unistd.h>

#include "vm.h"

#define KSU_MAGIC1	0xDEADBEEF
#define KSU_MAGIC2	0xCAFEBABE
#define KSU_GRANT_ROOT	_IOC(_IOC_NONE, 'K', 1, 0)
#define KSU_GET_INFO	_IOR('K', 2, struct ksu_info)
#define KSU_REPORT_EVENT	_IOC(_IOC_WRITE, 'K', 3, 0)
#define KSU_SET_SEPOLICY	_IOC(_IOC_READ | _IOC_WRITE, 'K', 4, 0)
#define KSU_SET_FEATURE	_IOC(_IOC_WRITE, 'K', 14, 0)
#define KSU_GET_WRAPPER_FD	_IOC(_IOC_WRITE, 'K', 15, 0)
#define KSU_ADD_TRY_UMOUNT	_IOC(_IOC_WRITE, 'K', 18, 0)
#define KSU_MODULE_MOUNTED	3
#define KSU_SELINUX_HIDE	4
#define SU_PATH		"/system/bin/su"

struct ksu_info {
	uint32_t version, flags, features, uapi;
};

static int ksu_fd(void)
{
	int fd = -1;

	syscall(SYS_reboot, KSU_MAGIC1, KSU_MAGIC2, 0, &fd);
	return fd;
}

/* Jalankan su sebagai uid. Kode keluar KSU_SU_OK berarti menjadi root. */
static int run_su(uid_t uid, int allowed)
{
	char *argv[] = { "su", NULL }, *envp[] = { NULL };
	int status, fd;
	pid_t child = fork();

	if (!child) {
		if (setresgid(uid, uid, uid) || setresuid(uid, uid, uid))
			_exit(1);
		if (!allowed) {
			fd = ksu_fd();
			if (fd >= 0 && !ioctl(fd, KSU_GRANT_ROOT, 0))
				_exit(2);
			if (!geteuid() || !access(SU_PATH, F_OK))
				_exit(3);
		}
		execve(SU_PATH, argv, envp);
		_exit(errno == ENOENT ? 0 : 4);
	}
	if (child < 0 || waitpid(child, &status, 0) != child ||
	    !WIFEXITED(status))
		return -1;
	return WEXITSTATUS(status);
}

static int copy_self(const char *path)
{
	int in = open("/proc/self/exe", O_RDONLY), out;
	struct stat self, old;
	char buf[4096];
	ssize_t len = 0;

	/* Dengan --loader, program ini sudah berjalan dari /system/bin/init. */
	if (!fstat(in, &self) && !stat(path, &old) && self.st_ino == old.st_ino &&
	    self.st_dev == old.st_dev)
		return !close(in);
	out = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0755);
	while (in >= 0 && out >= 0 && (len = read(in, buf, sizeof(buf))) > 0)
		if (write(out, buf, len) != len)
			return 0;
	return in >= 0 && out >= 0 && !len && !close(in) && !close(out);
}

#define SELINUX		"/sys/fs/selinux/"
#define KSU_CONTEXT	"u:r:ksu:s0"
#define KSU_FILE	"u:object_r:ksu_file:s0"
#define ZYGOTE_CONTEXT	"u:r:zygote:s0"
#define NEW_CONTEXT	"u:r:x666_uji:s0"
#define TRANSITIONS	3000

/* Jalankan fn di proses anak sebagai uid. Lulus bila fn mengembalikan 1. */
static int as_uid(uid_t uid, int (*fn)(void))
{
	int status;
	pid_t child = fork();

	if (!child) {
		if (uid && (setresgid(uid, uid, uid) ||
			    setresuid(uid, uid, uid)))
			_exit(2);
		_exit(fn() != 1);
	}
	return child > 0 && waitpid(child, &status, 0) == child &&
	       WIFEXITED(status) && !WEXITSTATUS(status);
}

/* Tulis permintaan ke berkas selinuxfs, lalu baca jawabannya. */
static ssize_t ask(const char *file, const char *text, char *buf, size_t size)
{
	char path[64];
	ssize_t len = -1;
	int fd;

	snprintf(path, sizeof(path), SELINUX "%s", file);
	fd = open(path, O_RDWR);
	if (fd < 0)
		return -1;
	if (write(fd, text, strlen(text) + 1) > 0)
		len = read(fd, buf, size - 1);
	buf[len > 0 ? len : 0] = 0;
	close(fd);
	return len;
}

static int valid(const char *context)
{
	char buf[256];

	return ask("context", context, buf, sizeof(buf)) > 0;
}

static unsigned int class_index(const char *name)
{
	char path[96], buf[16] = "";
	int fd;

	snprintf(path, sizeof(path), SELINUX "class/%s/index", name);
	fd = open(path, O_RDONLY);
	if (fd < 0 || read(fd, buf, sizeof(buf) - 1) < 1)
		return 0;
	close(fd);
	return atoi(buf);
}

/* Bit izin file yang dimiliki source atas target. */
static unsigned int allowed(const char *source, const char *target)
{
	char text[256], buf[128];
	unsigned int bits = 0;

	snprintf(text, sizeof(text), "%s %s %u", source, target,
		 class_index("file"));
	if (ask("access", text, buf, sizeof(buf)) < 1 ||
	    sscanf(buf, "%x", &bits) != 1)
		return 0;
	return bits;
}

static char *read_all(const char *path, size_t *len)
{
	char *data = NULL, *more;
	size_t size = 0;
	ssize_t got;
	int fd = open(path, O_RDONLY);

	*len = 0;
	do {
		if (*len == size) {
			size += 1 << 20;
			more = realloc(data, size);
			if (!more)
				break;
			data = more;
		}
		got = read(fd, data + *len, size - *len);
		*len += got > 0 ? got : 0;
	} while (got > 0);
	close(fd);
	return data;
}

static int load_policy(const char *path)
{
	size_t len;
	char *data = read_all(path, &len);
	int fd = open(SELINUX "load", O_WRONLY);
	int ok = data && len && fd >= 0 &&
		 write(fd, data, len) == (ssize_t)len;

	printf("KSU policy %zu byte\n", len);
	close(fd);
	free(data);
	return ok;
}

static char *add_command(char *p, uint32_t cmd, uint32_t subcmd,
			 const char *const *args, int count)
{
	uint32_t len;

	memcpy(p, &cmd, 4);
	memcpy(p + 4, &subcmd, 4);
	p += 8;
	while (count--) {
		len = strlen(*args);
		memcpy(p, &len, 4);
		memcpy(p + 4, *args++, len + 1);
		p += len + 5;
	}
	return p;
}

/*
 * Aturan dari modul KernelSU. Transisi nama yang banyak menguji perhitungan
 * ukuran policy karena policydb_write() 4.19 tidak memeriksa sisa buffer.
 */
static int add_rules(int fd)
{
	static char data[512 << 10];
	const char *type[] = { "x666_uji", "domain" };
	const char *rule[] = { "untrusted_app", "x666_uji", "file", "read" };
	const char *drop[] = { "x666_uji", "x666_uji", "file", "write" };
	const char *xperm[] = { "x666_uji", "x666_uji", "file", "ioctl",
				"1200-12ff" };
	const char *trans[] = { "init", "tmpfs", "file", "x666_uji", NULL };
	struct { uint64_t len, data; } cmd = { .data = (uintptr_t)data };
	char name[64], *p = data;
	int i;

	p = add_command(p, 4, 0, type, 2);
	p = add_command(p, 1, 1, rule, 4);
	p = add_command(p, 1, 1, drop, 4);
	p = add_command(p, 1, 2, drop, 4);
	p = add_command(p, 2, 1, xperm, 5);
	for (i = 0; i < TRANSITIONS; i++) {
		snprintf(name, sizeof(name), "berkas_uji_transisi_nama_%d", i);
		trans[4] = name;
		p = add_command(p, 7, 0, trans, 5);
	}
	cmd.len = p - data;
	return ioctl(fd, KSU_SET_SEPOLICY, &cmd) == 5 + TRANSITIONS;
}

static int rules_work(void)
{
	char text[256], buf[256];

	snprintf(text, sizeof(text), "u:r:init:s0 u:object_r:tmpfs:s0 %u %s",
		 class_index("file"), "berkas_uji_transisi_nama_7");
	return valid(NEW_CONTEXT) && valid(KSU_CONTEXT) && valid(KSU_FILE) &&
	       allowed(KSU_CONTEXT, "u:object_r:system_file:s0") == ~0U &&
	       allowed("u:r:untrusted_app:s0", NEW_CONTEXT) &&
	       ask("create", text, buf, sizeof(buf)) > 0 &&
	       strstr(buf, ":x666_uji:");
}

static int set_label(const char *path, const char *label)
{
	return !setxattr(path, "security.selinux", label, strlen(label) + 1, 0);
}

static int set_current(const char *context)
{
	return write_file("/proc/self/attr/current", context);
}

/* Aplikasi biasa harus melihat policy stock. */
static int hidden(void)
{
	return !valid(KSU_CONTEXT) && errno == EINVAL &&
	       valid("u:r:init:s0") &&
	       !allowed(KSU_CONTEXT, "u:object_r:system_file:s0") &&
	       allowed("u:r:init:s0", "u:object_r:system_file:s0") &&
	       !set_label("/mnt/app", KSU_FILE) && errno == EINVAL &&
	       set_label("/mnt/app", "u:object_r:app_data_file:s0") &&
	       !set_current(KSU_CONTEXT) && errno == EINVAL &&
	       set_current("u:r:untrusted_app:s0:c512,c768");
}

static int visible_to_app(void)
{
	return valid(KSU_CONTEXT);
}

static int visible(void)
{
	return valid(KSU_CONTEXT) && set_label("/mnt/sistem", KSU_FILE) &&
	       set_current(KSU_CONTEXT);
}

/* enforcing pada halaman status, -1 bila tidak terbaca */
static int status_enforcing(void)
{
	uint32_t status[5];
	int fd = open(SELINUX "status", O_RDONLY);
	int ok = fd >= 0 && read(fd, status, sizeof(status)) == sizeof(status);

	close(fd);
	return ok ? (int)status[2] : -1;
}

static int capture_status(void)
{
	return set_current(KSU_CONTEXT) && write_file(SELINUX "enforce", "1") &&
	       status_enforcing() == 1 && write_file(SELINUX "enforce", "0") &&
	       status_enforcing() == 0;
}

static int status_is_stock(void)
{
	return status_enforcing() == 1;
}

static int mount_gone(void)
{
	return access("/modul/isi", F_OK) && errno == ENOENT;
}

/* Meniru zygote: mount modul dilepas saat proses menjadi aplikasi. */
static int test_umount(int fd)
{
	struct { uint64_t path; uint32_t flags; uint8_t mode; } add = {
		.path = (uintptr_t)"/modul", .flags = MNT_DETACH, .mode = 1,
	};
	uint32_t event = KSU_MODULE_MOUNTED;
	int status;
	pid_t child;

	mkdir("/modul", 0755);
	if (mount("modul", "/modul", "tmpfs", 0, NULL) ||
	    mknod("/modul/isi", S_IFREG | 0644, 0) ||
	    ioctl(fd, KSU_ADD_TRY_UMOUNT, &add) ||
	    ioctl(fd, KSU_REPORT_EVENT, &event))
		return 0;
	child = fork();
	if (!child)
		_exit(unshare(CLONE_NEWNS) || !set_current(ZYGOTE_CONTEXT) ||
		      !as_uid(10123, mount_gone));
	return waitpid(child, &status, 0) == child && !status &&
	       !access("/modul/isi", F_OK);
}

static int test_wrapper(int fd)
{
	struct { uint32_t fd, flags; } cmd = { .fd = -1 };
	char buf[8] = "";
	struct stat st;
	int file = open("/mnt/sistem", O_RDWR), wrapper;

	cmd.fd = file;
	wrapper = ioctl(fd, KSU_GET_WRAPPER_FD, &cmd);
	if (wrapper < 0 || write(wrapper, "x666", 4) != 4 || close(wrapper))
		return 0;
	/* Wrapper tidak mendukung pread(), jadi baca lewat fd baru dari awal. */
	wrapper = ioctl(fd, KSU_GET_WRAPPER_FD, &cmd);
	return wrapper >= 0 && read(wrapper, buf, 4) == 4 &&
	       !strcmp(buf, "x666") && !fstat(wrapper, &st) &&
	       S_ISREG(st.st_mode) && !close(wrapper) && !close(file);
}

static void test_policy(int fd)
{
	char *argv[] = { "init", "second_stage", NULL }, *envp[] = { NULL };
	struct { uint32_t id; uint64_t value; } hide = { KSU_SELINUX_HIDE, 1 };
	int status;
	pid_t child;

	mount("selinuxfs", "/sys/fs/selinux", "selinuxfs", 0, NULL);
	mkdir("/mnt", 0755);
	mount("tmpfs", "/mnt", "tmpfs", 0, NULL);
	mknod("/mnt/app", S_IFREG | 0644, 0);
	mknod("/mnt/sistem", S_IFREG | 0644, 0);
	if (chown("/mnt/app", 10123, 10123) || chown("/mnt/sistem", 1000, 1000))
		errno = 0;
	result("selinux muat", load_policy("/policy") && valid("u:r:init:s0") &&
	       !valid(KSU_CONTEXT));

	child = copy_self("/system/bin/init") ? fork() : -1;
	if (!child) {
		execve("/system/bin/init", argv, envp);
		_exit(1);
	}
	result("ksu policy", waitpid(child, &status, 0) == child &&
	       WIFEXITED(status) && WEXITSTATUS(status) == KSU_SU_OK &&
	       valid(KSU_CONTEXT) && valid(KSU_FILE));
	result("ksu aturan modul", add_rules(fd) && rules_work());
	/* Policy yang dibaca kembali harus utuh dan bisa dimuat lagi. */
	result("ksu policy utuh", load_policy(SELINUX "policy") &&
	       rules_work());
	result("ksu aturan ulang", add_rules(fd) && rules_work());
	result("ksu wrapper fd", test_wrapper(fd));
	result("ksu su setelah policy", run_su(2000, 1) == KSU_SU_OK &&
	       run_su(10123, 0) == 0);
	result("ksu umount", test_umount(fd));
	result("ksu selinux asli", as_uid(0, capture_status));
	result("ksu selinux hide", !ioctl(fd, KSU_SET_FEATURE, &hide) &&
	       as_uid(10123, hidden) && as_uid(10123, status_is_stock) &&
	       as_uid(1000, visible));
	hide.value = 0;
	result("ksu selinux hide mati", !ioctl(fd, KSU_SET_FEATURE, &hide) &&
	       as_uid(10123, visible_to_app));
}

static int has_ksu_fd(void)
{
	return ksu_fd() >= 0;
}

/* Filter aplikasi Android menolak reboot, jalan masuk supercall KernelSU. */
static int with_seccomp(uid_t uid)
{
	struct sock_filter code[] = {
		BPF_STMT(BPF_LD | BPF_W | BPF_ABS, 0),
		BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_reboot, 0, 1),
		BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL),
		BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
	};
	struct sock_fprog prog = { sizeof(code) / sizeof(*code), code };
	int status;
	pid_t child = fork();

	if (!child)
		_exit(prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &prog) ||
		      !as_uid(uid, has_ksu_fd));
	return waitpid(child, &status, 0) == child && !status;
}

/* Hanya untuk kernel VM dengan KernelSU yang mengizinkan shell. */
void test_ksu(void)
{
	struct ksu_info info = { 0 };
	int fd = ksu_fd(), code;

	result("ksu driver", fd >= 0 && !ioctl(fd, KSU_GET_INFO, &info) &&
	       info.version && info.uapi);
	printf("KSU versi %u uapi %u\n", info.version, info.uapi);
	mkdir("/system", 0755);
	mkdir("/system/bin", 0755);
	mkdir("/data", 0755);
	mkdir("/data/adb", 0755);
	if (!copy_self("/data/adb/ksud")) {
		result("ksu tolak", 0);
		return;
	}
	code = run_su(10123, 0);
	printf("KSU uid 10123 kode %d\n", code);
	result("ksu tolak", code == 0);
	code = run_su(1000, 0);
	printf("KSU uid 1000 kode %d\n", code);
	result("ksu tolak sistem", code == 0);
	code = run_su(2000, 1);
	printf("KSU uid 2000 kode %d\n", code);
	result("ksu izinkan", code == KSU_SU_OK);
	result("ksu seccomp", with_seccomp(2000) && !with_seccomp(10123));
	if (!access("/policy", F_OK))
		test_policy(fd);
}
