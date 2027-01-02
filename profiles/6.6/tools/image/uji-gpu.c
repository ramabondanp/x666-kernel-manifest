// SPDX-License-Identifier: GPL-2.0-only
/*
 * Kirim job "write value" ke Mali r32p1 dan periksa hasilnya di memori.
 * Job ini melewati MMU, job slot dan interrupt GPU tanpa memerlukan shader.
 * Pakai: uji-gpu [JUMLAH]
 */
#include <linux/ioctl.h>
#include <linux/types.h>

#define DEVICE "/dev/mali0"
#define PAGE 4096
#define MAP_TRACKING (3 << 12)
/* CPU dan GPU boleh baca tulis, alamat GPU sama dengan alamat CPU. */
#define MEM_FLAGS (0xf | 1 << 13)
#define REQ_CS (1 << 1)
#define EVENT_DONE 1
#define WAIT_MS 5000

struct version {
	__u16 major, minor;
};

struct submit {
	__u64 addr;
	__u32 atoms, stride;
};

union mem_alloc {
	struct {
		__u64 va_pages, commit_pages, extension, flags;
	} in;
	struct {
		__u64 flags, gpu_va;
	} out;
};

/* base_jd_atom_v2 */
struct atom {
	__u64 jc, udata[2], extres;
	__u16 nr_extres;
	__u8 jit_id[2], dep[4], number, prio, device, slot;
	__u32 core_req;
	__u8 renderpass, padding[7];
	__u32 frame;
};

struct event {
	__u32 code;
	__u8 number, padding[3];
	__u64 udata[2];
};

enum { JOB_NULL = 1, JOB_WRITE_VALUE = 2 };

struct job {
	__u32 status, first_incomplete;
	__u64 fault;
	__u8 type;		/* bit 0 berarti alamat 64 bit */
	__u8 flags;
	__u16 index, dep1, dep2;
	__u64 next;
	__u64 address;
	__u32 kind, padding;
	__u64 value;
};

#define VERSION_CHECK _IOWR(0x80, 0, struct version)
#define SET_FLAGS _IOW(0x80, 1, __u32)
#define JOB_SUBMIT _IOW(0x80, 2, struct submit)
#define MEM_ALLOC _IOWR(0x80, 5, union mem_alloc)
#define VALUE_32 6

static int fail(const char *what)
{
	printf("GPU gagal: %s, errno %d\n", what, errno);
	return 1;
}

static int run(int fd, volatile struct job *job, int type, __u32 value)
{
	volatile __u32 *result = (volatile __u32 *)((char *)job + 2048);
	struct atom atom = { .jc = (unsigned long)job, .number = 1, .core_req = REQ_CS };
	struct submit submit = { (unsigned long)&atom, 1, sizeof(atom) };
	struct pollfd wait = { .fd = fd, .events = POLLIN };
	struct event event;

	*result = 0;
	job->status = 0;
	job->first_incomplete = 0;
	job->fault = 0;
	job->type = type << 1 | 1;
	job->index = 1;
	job->address = (unsigned long)result;
	job->kind = VALUE_32;
	job->value = value;
	__asm__ volatile("dsb sy" ::: "memory");
	if (ioctl(fd, JOB_SUBMIT, &submit))
		return fail("kirim job");
	if (poll(&wait, 1, WAIT_MS) != 1)
		return fail("menunggu job");
	if (read(fd, &event, sizeof(event)) != sizeof(event))
		return fail("membaca hasil");
	__asm__ volatile("dsb sy" ::: "memory");
	if (event.code != EVENT_DONE || (type == JOB_WRITE_VALUE && *result != value)) {
		printf("GPU gagal: job %d, kode %x, status %x, fault %llx, nilai %x harusnya %x\n",
		       type, event.code, job->status, (unsigned long long)job->fault,
		       *result, value);
		return 1;
	}
	return 0;
}

int main(int argc, char **argv)
{
	int i, count = argc > 1 ? atoi(argv[1]) : 1, fd = open(DEVICE, O_RDWR);
	struct version version = { 11, 0 };
	union mem_alloc mem = { .in = { 1, 1, 0, MEM_FLAGS } };
	__u32 flags = 0;
	void *memory;

	if (fd < 0)
		return fail(DEVICE);
	if (ioctl(fd, VERSION_CHECK, &version))
		return fail("versi");
	if (ioctl(fd, SET_FLAGS, &flags))
		return fail("konteks");
	if (mmap(0, PAGE, PROT_NONE, MAP_SHARED, fd, MAP_TRACKING) == MAP_FAILED)
		return fail("halaman pelacak");
	if (ioctl(fd, MEM_ALLOC, &mem))
		return fail("alokasi");
	memory = mmap(0, PAGE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, mem.out.gpu_va);
	if (memory == MAP_FAILED)
		return fail("pemetaan");
	if (run(fd, memory, JOB_NULL, 0))
		return 1;
	for (i = 0; i < count; i++)
		if (run(fd, memory, JOB_WRITE_VALUE, 0x66600000 + i))
			return 1;
	printf("GPU benar: %d job, antarmuka %d.%d\n", count, version.major, version.minor);
	return 0;
}
