// SPDX-License-Identifier: GPL-2.0-only
/*
 * Uji antarmuka memori yang dipakai ActivityManager: process_madvise() untuk
 * memampatkan aplikasi latar, lalu cgroup.freeze dan BINDER_FREEZE untuk
 * membekukannya. Swap zram harus bisa dibuat.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/android/binder.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/swap.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "vm.h"

#define MB (1024UL * 1024UL)
#define PAGE 4096UL
#define NR_PIDFD_OPEN 434
#define NR_PROCESS_MADVISE 440
#ifndef MADV_COLD
#define MADV_COLD 20
#define MADV_PAGEOUT 21
#endif

/* Header Linux di host bisa lebih lama dari ioctl ini. */
struct freeze_info { uint32_t pid, enable, timeout_ms; };
struct frozen_info { uint32_t pid, sync_recv, async_recv; };
#define UJI_BINDER_FREEZE _IOW('b', 14, struct freeze_info)
#define UJI_BINDER_GET_FROZEN_INFO _IOWR('b', 15, struct frozen_info)
#define UJI_BR_FROZEN_REPLY _IO('r', 18)
/* Kernel 6.6: panggilan satu arah diterima, tetapi tujuannya sedang beku. */
#define UJI_BR_TRANSACTION_PENDING_FROZEN _IO('r', 20)

static long advise(int pidfd, const struct iovec *vec, size_t count,
		   int advice, unsigned int flags)
{
	return syscall(NR_PROCESS_MADVISE, pidfd, vec, count, advice, flags);
}

static uint64_t pattern(size_t page, unsigned int seed)
{
	return (page + 1) * 0x9e3779b97f4a7c15ULL ^ seed;
}

static void fill(uint64_t *map, size_t len, unsigned int seed)
{
	size_t i, j;

	for (i = 0; i < len / PAGE; i++)
		for (j = 0; j < 64; j++)
			map[i * 512 + j * 8] = pattern(i, seed) + j;
}

static int same(uint64_t *map, size_t len, unsigned int seed)
{
	size_t i, j;

	for (i = 0; i < len / PAGE; i++)
		for (j = 0; j < 64; j++)
			if (map[i * 512 + j * 8] != pattern(i, seed) + j)
				return 0;
	return 1;
}

static long status_kb(pid_t pid, const char *key)
{
	char path[64], line[256];
	long value = -1;
	FILE *f;

	snprintf(path, sizeof(path), "/proc/%d/status", pid);
	f = fopen(path, "r");
	while (f && fgets(line, sizeof(line), f))
		if (!strncmp(line, key, strlen(key)))
			value = atol(line + strlen(key) + 1);
	if (f)
		fclose(f);
	return value;
}

static int swap_on(void)
{
	char head[PAGE] = "";
	int fd;

	if (!write_file("/sys/block/zram0/comp_algorithm", "lz4") ||
	    !write_file("/sys/block/zram0/disksize", "512M"))
		return 0;
	*(uint32_t *)(head + 1024) = 1;
	*(uint32_t *)(head + 1028) = 512 * MB / PAGE - 1;
	memcpy(head + PAGE - 10, "SWAPSPACE2", 10);
	fd = open("/dev/zram0", O_RDWR);
	if (fd < 0 || write(fd, head, PAGE) != (ssize_t)PAGE)
		return 0;
	close(fd);
	return !swapon("/dev/zram0", 0);
}

static void *anon(size_t len)
{
	void *map = mmap(NULL, len, PROT_READ | PROT_WRITE,
			 MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);

	return map == MAP_FAILED ? NULL : map;
}

/* Anak memegang isi, induk mengeluarkannya ke zram, anak memeriksa isinya. */
static int test_pageout(void)
{
	size_t len = 32 * MB;
	uint64_t *map = anon(len);
	struct iovec vec[2] = {
		{ map, 8 * MB }, { (char *)map + 8 * MB, 24 * MB },
	};
	struct iovec hole = { (void *)PAGE, PAGE };
	int down[2], up[2], pidfd, status, ok = 1;
	long rss, swap;
	char c = 0;
	pid_t child;

	if (!map || pipe(down) || pipe(up))
		return 0;
	child = fork();
	if (!child) {
		fill(map, len, 1);
		if (write(up[1], &c, 1) != 1 || read(down[0], &c, 1) != 1)
			_exit(1);
		_exit(!same(map, len, 1));
	}
	if (read(up[0], &c, 1) != 1)
		return 0;
	pidfd = syscall(NR_PIDFD_OPEN, child, 0);
	rss = status_kb(child, "RssAnon:");

#define CHECK(x) do { errno = 0; if (!(x)) { ok = 0; \
	printf("INFO gagal baris %d: %s errno %d\n", __LINE__, #x, errno); } \
	} while (0)
	CHECK(pidfd >= 0);
	CHECK(advise(pidfd, vec, 2, MADV_COLD, 0) == (long)len);
	CHECK(advise(pidfd, vec, 2, MADV_PAGEOUT, 0) == (long)len);
	swap = status_kb(child, "VmSwap:");
	printf("INFO pageout rss %ld -> %ld kB, swap %ld kB\n", rss,
	       status_kb(child, "RssAnon:"), swap);
	CHECK(swap > 30 * 1024);
	CHECK(status_kb(child, "RssAnon:") < 2 * 1024);
	CHECK(advise(pidfd, vec, 1, MADV_WILLNEED, 0) == 8 * MB);

	/* Saran yang merusak isi, flag dan argumen salah harus ditolak. */
	CHECK(advise(pidfd, vec, 1, MADV_DONTNEED, 0) < 0 &&
	      errno == EINVAL);
	CHECK(advise(pidfd, vec, 1, MADV_FREE, 0) < 0 &&
	      errno == EINVAL);
	CHECK(advise(pidfd, vec, 1, MADV_COLD, 1) < 0 &&
	      errno == EINVAL);
	CHECK(advise(up[0], vec, 1, MADV_COLD, 0) < 0 &&
	      errno == EBADF);
	CHECK(advise(-1, vec, 1, MADV_COLD, 0) < 0 && errno == EBADF);
	CHECK(advise(pidfd, &hole, 1, MADV_COLD, 0) < 0 &&
	      errno == ENOMEM);

	/* Tanpa CAP_SYS_NICE atau hak baca proses lain harus ditolak. */
	if (!fork()) {
		if (setgid(2000) || setuid(2000))
			_exit(1);
		_exit(!(advise(pidfd, vec, 1, MADV_COLD, 0) < 0 &&
			(errno == EPERM || errno == EACCES)));
	}
	CHECK(wait(&status) > 0 && !status);

	CHECK(write(down[1], &c, 1) == 1);
	CHECK(waitpid(child, &status, 0) == child && !status);
	CHECK(advise(pidfd, vec, 1, MADV_COLD, 0) < 0 &&
	      errno == ESRCH);
	close(pidfd);
	munmap(map, len);
	return ok;
}

/* Halaman berkas dan halaman yang dipakai bersama tidak boleh rusak. */
static int test_shared(void)
{
	size_t len = 8 * MB;
	uint64_t *file, *cow = anon(len);
	int fd, status, ok = 1;

	mkdir("/mnt", 0755);
	if (!cow || mount("/dev/vda", "/mnt", "ext4", 0, NULL))
		return 0;
	fd = open("/mnt/mem", O_RDWR | O_CREAT | O_TRUNC, 0600);
	if (fd < 0 || ftruncate(fd, len))
		return 0;
	file = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
	if (file == MAP_FAILED)
		return 0;
	fill(file, len, 2);
	fill(cow, len, 3);
	if (!fork()) {
		/* cow masih dipetakan dua proses, jadi harus dilewati */
		long before = status_kb(getpid(), "VmSwap:");

		if (madvise(cow, len, MADV_PAGEOUT) ||
		    status_kb(getpid(), "VmSwap:") - before > 256)
			_exit(1);
		_exit(!same(cow, len, 3));
	}
	CHECK(wait(&status) > 0 && !status);
	CHECK(!madvise(file, len, MADV_PAGEOUT));
	CHECK(!msync(file, len, MS_SYNC));
	CHECK(!madvise(file, len, MADV_PAGEOUT));
	CHECK(same(file, len, 2));
	CHECK(!madvise(cow, len, MADV_COLD) && same(cow, len, 3));
	CHECK(!mlock(cow, len));
	CHECK(madvise(cow, len, MADV_PAGEOUT) < 0 && errno == EINVAL);
	munmap(cow, len);
	munmap(file, len);
	close(fd);
	CHECK(!umount("/mnt"));
	return ok;
}

/* Target terus menulis, fork dan keluar saat induk memampatkannya. */
static int test_race(void)
{
	enum { COUNT = 6 };
	size_t len = 12 * MB;
	struct iovec vec[COUNT];
	pid_t child[COUNT] = { 0 };
	int pidfd[COUNT], status, i, ok = 1, calls = 0, done = 0;
	time_t start = time(NULL);
	uint64_t *map = anon(len);

	if (!map)
		return 0;
	/* Kernel KASAN lambat: lanjut sampai cukup proses selesai. */
	while (time(NULL) < start + 25 ||
	       (done < COUNT && time(NULL) < start + 300)) {
		for (i = 0; i < COUNT; i++) {
			if (child[i])
				continue;
			child[i] = fork();
			if (!child[i]) {
				unsigned int seed = getpid(), round;

				for (round = 0; round < 4 + seed % 5; round++) {
					fill(map, len, seed + round);
					if (!fork())
						_exit(!same(map, len,
							    seed + round));
					if (!same(map, len, seed + round) ||
					    wait(&status) < 0 || status)
						_exit(1);
				}
				if (seed % 3 == 0)
					munmap(map, len / 2);
				_exit(0);
			}
			pidfd[i] = syscall(NR_PIDFD_OPEN, child[i], 0);
			vec[i] = (struct iovec){ map, len };
		}
		for (i = 0; i < COUNT; i++) {
			advise(pidfd[i], &vec[i], 1,
					calls++ % 4 ? MADV_PAGEOUT : MADV_COLD,
					0);
			if (waitpid(child[i], &status, WNOHANG) != child[i])
				continue;
			if (status) {
				printf("INFO anak rusak, status %x\n", status);
				ok = 0;
			}
			close(pidfd[i]);
			child[i] = 0;
			done++;
		}
	}
	for (i = 0; i < COUNT; i++)
		if (child[i]) {
			kill(child[i], SIGKILL);
			advise(pidfd[i], &vec[i], 1, MADV_PAGEOUT, 0);
			waitpid(child[i], &status, 0);
			close(pidfd[i]);
		}
	munmap(map, len);
	printf("INFO process_madvise %d kali, %d proses selesai\n", calls, done);
	return ok && done >= COUNT;
}

static int binder_open(void)
{
	int fd = open("/dev/binderfs/mem", O_RDWR | O_CLOEXEC);

	if (fd >= 0 && mmap(NULL, 128 * 1024, PROT_READ, MAP_PRIVATE, fd, 0) ==
		       MAP_FAILED)
		return -1;
	return fd;
}

static int binder_io(int fd, void *out, size_t out_len, char *in, size_t in_len,
		     size_t *got)
{
	struct binder_write_read bwr = {
		.write_size = out_len, .write_buffer = (uintptr_t)out,
		.read_size = in_len, .read_buffer = (uintptr_t)in,
	};
	int ret;

	/* Pembekuan bisa memotong ioctl. libbinder juga mengulanginya. */
	do {
		ret = ioctl(fd, BINDER_WRITE_READ, &bwr);
	} while (ret < 0 && errno == EINTR);
	*got = bwr.read_consumed;
	return ret;
}

/* Ukuran muatan tiap perintah tersimpan di nomornya. */
static char *find(char *buf, size_t len, uint32_t want)
{
	size_t at = 0;
	uint32_t cmd;

	while (at + 4 <= len) {
		memcpy(&cmd, buf + at, 4);
		at += 4;
		if (cmd == want)
			return buf + at;
		at += _IOC_SIZE(cmd);
	}
	return NULL;
}

struct __attribute__((packed)) txn {
	uint32_t cmd;
	struct binder_transaction_data tr;
};

/* Kirim satu panggilan. Kembalikan 1 balasan, 2 beku, 0 lainnya. */
static int call(int fd, int oneway)
{
	struct txn t = { .cmd = BC_TRANSACTION };
	char buf[1024];
	size_t got;

	t.tr.code = oneway ? 9 : 8;
	t.tr.flags = oneway ? TF_ONE_WAY : 0;
	if (binder_io(fd, &t, sizeof(t), buf, sizeof(buf), &got))
		return 0;
	for (;;) {
		if (find(buf, got, UJI_BR_FROZEN_REPLY))
			return 2;
		if (find(buf, got, BR_DEAD_REPLY) ||
		    find(buf, got, BR_FAILED_REPLY))
			return 0;
		if (find(buf, got, oneway ? BR_TRANSACTION_COMPLETE : BR_REPLY))
			return 1;
		if (oneway && find(buf, got, UJI_BR_TRANSACTION_PENDING_FROZEN))
			return 1;
		if (binder_io(fd, NULL, 0, buf, sizeof(buf), &got))
			return 0;
	}
}

/* Layanan: balas panggilan biasa, hitung yang satu arah di memori bersama. */
static void serve(int fd, volatile int *oneway)
{
	uint32_t looper = BC_ENTER_LOOPER;
	struct binder_transaction_data tr;
	char buf[1024], *at;
	size_t got;

	binder_io(fd, &looper, sizeof(looper), NULL, 0, &got);
	for (;;) {
		struct __attribute__((packed)) {
			uint32_t free;
			binder_uintptr_t buffer;
			struct txn reply;
		} out = { .free = BC_FREE_BUFFER };

		if (binder_io(fd, NULL, 0, buf, sizeof(buf), &got))
			_exit(1);
		at = find(buf, got, BR_TRANSACTION);
		if (!at)
			continue;
		memcpy(&tr, at, sizeof(tr));
		out.buffer = tr.data.ptr.buffer;
		out.reply.cmd = BC_REPLY;
		if (tr.code == 9) {
			++*oneway;
			binder_io(fd, &out, 12, NULL, 0, &got);
		} else {
			usleep(20000);
			binder_io(fd, &out, sizeof(out), NULL, 0, &got);
		}
	}
}

static int freeze(int fd, pid_t pid, int enable)
{
	struct freeze_info info = { pid, enable, 1000 };

	return ioctl(fd, UJI_BINDER_FREEZE, &info);
}

static int cgroup_events(const char *want)
{
	char buf[128] = "";
	int fd, tries;

	for (tries = 0; tries < 200; tries++) {
		fd = open("/cg2/app/cgroup.events", O_RDONLY);
		if (fd < 0 || read(fd, buf, sizeof(buf) - 1) < 0)
			return 0;
		close(fd);
		if (strstr(buf, want))
			return 1;
		usleep(10000);
	}
	return 0;
}

/* Urutan yang sama dengan CachedAppOptimizer di Android. */
static int test_freeze(void)
{
	struct { char name[256]; uint32_t major, minor; } dev = { .name = "mem" };
	struct frozen_info info = { 0 };
	int control, server, fd, zero = 0, status, i, ok = 1, refused = 0;
	volatile int *shared = mmap(NULL, PAGE, PROT_READ | PROT_WRITE,
				    MAP_SHARED | MAP_ANONYMOUS, -1, 0);
	char pid[16];
	pid_t child;
	int ready[2];
	char c = 0;

	mkdir("/cg2", 0755);
	mkdir("/dev/binderfs", 0755);
	if (mount("cg2", "/cg2", "cgroup2", 0, NULL) ||
	    mkdir("/cg2/app", 0755) || pipe(ready) ||
	    mount("binder", "/dev/binderfs", "binder", 0, NULL))
		return 0;
	control = open("/dev/binderfs/binder-control", O_RDONLY);
	if (ioctl(control, _IOWR('b', 1, dev), &dev))
		return 0;
	child = fork();
	if (!child) {
		server = binder_open();
		if (server < 0 || ioctl(server, BINDER_SET_CONTEXT_MGR, &zero) ||
		    write(ready[1], &c, 1) != 1)
			_exit(1);
		serve(server, shared);
	}
	if (read(ready[0], &c, 1) != 1)
		return 0;
	fd = binder_open();
	CHECK(call(fd, 0) == 1);
	snprintf(pid, sizeof(pid), "%d", child);
	CHECK(write_file("/cg2/app/cgroup.procs", pid));

	info.pid = getpid();
	CHECK(!ioctl(fd, UJI_BINDER_GET_FROZEN_INFO, &info));
	CHECK(freeze(fd, 999999, 1) < 0 && errno == EINVAL);

	for (i = 0; i < 20; i++) {
		int count = *shared;

		CHECK(!freeze(fd, child, 1));
		CHECK(write_file("/cg2/app/cgroup.freeze", "1"));
		CHECK(cgroup_events("frozen 1"));
		CHECK(call(fd, 0) == 2);
		CHECK(call(fd, 1) == 1);
		usleep(50000);
		CHECK(*shared == count);
		info.pid = child;
		CHECK(!ioctl(fd, UJI_BINDER_GET_FROZEN_INFO, &info));
		CHECK((info.sync_recv & 1) && info.async_recv);
		CHECK(!freeze(fd, child, 0));
		CHECK(write_file("/cg2/app/cgroup.freeze", "0"));
		CHECK(cgroup_events("frozen 0"));
		CHECK(call(fd, 0) == 1);
		CHECK(*shared == count + 1);
		if (!ok)
			break;
	}

	/* Membekukan di tengah panggilan: tunggu selesai atau tolak. */
	if (!fork()) {
		int client = binder_open();

		for (i = 0; i < 200; i++)
			if (!call(client, i % 3 == 0))
				_exit(1);
		_exit(0);
	}
	for (i = 0; i < 100; i++) {
		if (freeze(fd, child, 1)) {
			int err = errno;

			/* CHECK mengosongkan errno. */
			CHECK(err == EAGAIN);
			refused++;
		}
		usleep(5000);
		CHECK(!freeze(fd, child, 0));
		usleep(5000);
	}
	printf("INFO pembekuan ditolak %d dari 100 kali\n", refused);
	CHECK(wait(&status) > 0 && !status);
	CHECK(call(fd, 0) == 1);

	/* Proses beku yang dimatikan harus benar-benar hilang. */
	CHECK(!freeze(fd, child, 1));
	CHECK(write_file("/cg2/app/cgroup.freeze", "1"));
	kill(child, SIGKILL);
	CHECK(waitpid(child, &status, 0) == child);
	CHECK(call(fd, 0) == 0);
	close(fd);
	return ok;
}

void test_mem(void)
{
	result("mem swap", swap_on());
	result("mem pageout", test_pageout());
	result("mem bersama", test_shared());
	result("mem balapan", test_race());
	result("mem beku", test_freeze());
	result("mem swapoff", !swapoff("/dev/zram0"));
}
