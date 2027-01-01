// SPDX-License-Identifier: GPL-2.0-only
/*
 * /init di ramdisk boot. Memuat modul dari /x666/modules.load, lalu
 * menjalankan init Android stock.
 *
 * init stock membatalkan boot bila satu modul saja gagal dimuat. Program ini
 * mencatat modul yang gagal di log kernel dan melanjutkan. Dibangun dengan
 * nolibc dari sumber kernel, tanpa pustaka lain.
 *
 * Varian KernelSU membawa /x666/kernelsu.ko. Modul itu memakai simbol yang
 * tidak diekspor, jadi alamatnya diisi dulu dari /proc/kallsyms seperti yang
 * dilakukan ksuinit.
 *
 * Bila /x666/probe ada, Android tidak dijalankan. Status perangkat dicatat di
 * log kernel, lalu HP masuk ke fastboot. Tidak ada partisi yang di-mount.
 */
#include <linux/elf.h>
#include <linux/reboot.h>

#define MNT_DETACH 2

#define DIR "/x666/"
#define RATELIMIT "/proc/sys/kernel/printk_devkmsg"

static int kmsg;
static char list[32768];

static void say(const char *level, const char *what, const char *name, int value)
{
	char line[256];

	strlcpy(line, level, sizeof(line));
	strlcat(line, "x666-init: ", sizeof(line));
	strlcat(line, what, sizeof(line));
	strlcat(line, name, sizeof(line));
	strlcat(line, " ", sizeof(line));
	strlcat(line, itoa(value), sizeof(line));
	strlcat(line, "\n", sizeof(line));
	write(kmsg, line, strlen(line));
}

static void put(const char *path, const char *text)
{
	int fd = open(path, O_WRONLY);

	if (fd < 0)
		return;
	write(fd, text, strlen(text));
	close(fd);
}

static int load(const char *name)
{
	char path[128] = DIR;
	int fd, ret;

	strlcat(path, name, sizeof(path));
	fd = open(path, O_RDONLY);
	if (fd < 0)
		return -errno;
	ret = my_syscall3(__NR_finit_module, fd, "", 0);
	close(fd);
	return ret;
}

static void load_all(void)
{
	char *name = list, *end;
	int fd, ret, loaded = 0, failed = 0;

	fd = open(DIR "modules.load", O_RDONLY);
	if (fd < 0) {
		say("<3>", "daftar modul tidak ada", "", -errno);
		return;
	}
	ret = read(fd, list, sizeof(list) - 1);
	close(fd);
	if (ret <= 0 || ret == sizeof(list) - 1) {
		say("<3>", "daftar modul tidak terbaca", "", ret);
		return;
	}
	for (; (end = strchr(name, '\n')); name = end + 1) {
		*end = 0;
		say("<6>", "muat ", name, loaded + failed);
		ret = load(name);
		if (!ret || ret == -EEXIST) {
			loaded++;
			continue;
		}
		failed++;
		say("<3>", "gagal ", name, ret);
	}
	say("<5>", "modul dimuat", "", loaded);
	say("<5>", "modul gagal", "", failed);
}

/* Satu simbol kosong di modul, dirangkai per hash nama. */
struct want {
	Elf64_Sym *sym;
	const char *name;
	struct want *next;
};

static struct want *table[1024];

static unsigned int hash(const char *name)
{
	unsigned int h = 5381;

	while (*name)
		h = h * 33 + (unsigned char)*name++;
	return h % 1024;
}

/* Kumpulkan simbol kosong. Modul berasal dari build sendiri. */
static int collect(char *elf, size_t size)
{
	Elf64_Ehdr *head = (Elf64_Ehdr *)elf;
	Elf64_Shdr *sect;
	Elf64_Sym *sym;
	struct want *want;
	int i, count = 0;
	size_t n;

	if (size < sizeof(*head) || memcmp(head->e_ident, ELFMAG, SELFMAG) ||
	    head->e_shoff + head->e_shnum * sizeof(*sect) > size)
		return -1;
	sect = (Elf64_Shdr *)(elf + head->e_shoff);
	for (i = 0; i < head->e_shnum && sect[i].sh_type != SHT_SYMTAB; i++)
		;
	if (i == head->e_shnum)
		return -1;
	sym = (Elf64_Sym *)(elf + sect[i].sh_offset);
	for (n = 1; n < sect[i].sh_size / sizeof(*sym); n++) {
		if (sym[n].st_shndx != SHN_UNDEF || !sym[n].st_name)
			continue;
		want = malloc(sizeof(*want));
		if (!want)
			return -1;
		want->sym = &sym[n];
		want->name = elf + sect[sect[i].sh_link].sh_offset + sym[n].st_name;
		want->next = table[hash(want->name)];
		table[hash(want->name)] = want;
		count++;
	}
	return count;
}

/* Satu baris kallsyms: "alamat jenis nama". Kecocokan pertama dipakai. */
static int resolve(char *line)
{
	char *name, *end;
	struct want *want;
	unsigned long addr = 0;

	for (; *line && *line != ' '; line++)
		addr = addr * 16 + (*line <= '9' ? *line - '0' : *line - 'a' + 10);
	if (!addr || strlen(line) < 4)
		return 0;
	name = line + 3;
	/* Buang akhiran LTO dari nama. */
	for (end = name; *end; end++) {
		if (*end == '$' || !strncmp(end, ".llvm.", 6)) {
			*end = 0;
			break;
		}
	}
	for (want = table[hash(name)]; want; want = want->next) {
		if (want->sym->st_shndx != SHN_UNDEF || strcmp(want->name, name))
			continue;
		want->sym->st_shndx = SHN_ABS;
		want->sym->st_value = addr;
		return 1;
	}
	return 0;
}

static int resolve_all(void)
{
	static char buf[65536];
	int fd = open("/proc/kallsyms", O_RDONLY), len = 0, got, found = 0;
	char *line, *end;

	if (fd < 0)
		return -1;
	while ((got = read(fd, buf + len, sizeof(buf) - 1 - len)) > 0) {
		len += got;
		buf[len] = 0;
		for (line = buf; (end = strchr(line, '\n')); line = end + 1) {
			*end = 0;
			/* Simbol modul ada di akhir dan memakai tab. */
			if (strchr(line, '\t'))
				goto out;
			found += resolve(line);
		}
		len -= line - buf;
		memmove(buf, line, len);
	}
out:
	close(fd);
	return found;
}

static void load_kernelsu(void)
{
	static const char path[] = DIR "kernelsu.ko";
	struct stat st;
	size_t len = 0;
	ssize_t got;
	char *elf;
	int fd, count;

	fd = open(path, O_RDONLY);
	if (fd < 0)
		return;
	elf = stat(path, &st) ? NULL : malloc(st.st_size);
	while (elf && len < (size_t)st.st_size &&
	       (got = read(fd, elf + len, st.st_size - len)) > 0)
		len += got;
	close(fd);
	count = elf ? collect(elf, len) : -1;
	if (count < 0) {
		say("<3>", "kernelsu.ko tidak terbaca", "", count);
		return;
	}
	put("/proc/sys/kernel/kptr_restrict", "1\n");
	count -= resolve_all();
	put("/proc/sys/kernel/kptr_restrict", "0\n");
	say("<5>", "simbol kernelsu tanpa alamat", "", count);
	say("<5>", "kernelsu", "", my_syscall3(__NR_init_module, elf, len, ""));
}

/* Salin berkas kecil ke log, satu catatan per baris. */
static void show(const char *path)
{
	static char buf[4096];
	char *line = buf, *end;
	int fd = open(path, O_RDONLY), got;

	got = fd < 0 ? -errno : read(fd, buf, sizeof(buf) - 1);
	if (fd >= 0)
		close(fd);
	say("<5>", "isi ", path, got);
	if (got <= 0)
		return;
	buf[got] = 0;
	for (; (end = strchr(line, '\n')); line = end + 1) {
		*end = 0;
		if (*line)
			say("<5>", "  ", line, 0);
	}
}

/* Kembali hanya bila restart ditolak kernel. */
static void probe(void)
{
	int i;

	mount("sysfs", "/sys", "sysfs", 0, 0);
	mount("debugfs", "/sys/kernel/debug", "debugfs", 0, 0);
	put("/proc/sys/kernel/printk", "7 4 1 7\n");
	for (i = 0; i < 9; i++) {
		say("<5>", "uji berjalan", "", i * 10);
		sleep(10);
	}
	show("/proc/partitions");
	show("/sys/class/power_supply/battery/capacity");
	show("/sys/class/power_supply/battery/temp");
	show("/sys/class/graphics/fb0/name");
	show("/sys/kernel/debug/devices_deferred");
	say("<5>", "uji selesai, ke fastboot", "", 0);
	sleep(2);
	my_syscall4(__NR_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
		    LINUX_REBOOT_CMD_RESTART2, "bootloader");
}

int main(int argc __attribute__((unused)), char **argv, char **envp)
{
	static const char *const init = "/system/bin/init";
	struct stat st;

	mknod("/dev/kmsg", S_IFCHR | 0600, makedev(1, 11));
	kmsg = open("/dev/kmsg", O_WRONLY);
	/* Tanpa ini kernel membuang sebagian besar baris di bawah. */
	mount("proc", "/proc", "proc", 0, 0);
	put(RATELIMIT, "on\n");
	load_all();
	load_kernelsu();
	if (!stat(DIR "probe", &st)) {
		probe();
		say("<0>", "restart ditolak", "", -errno);
		for (;;)
			sleep(60);
	}
	put(RATELIMIT, "ratelimit\n");
	umount2("/proc", MNT_DETACH);
	argv[0] = (char *)init;
	execve(init, argv, envp);
	say("<0>", "init stock tidak berjalan", "", -errno);
	return 1;
}
