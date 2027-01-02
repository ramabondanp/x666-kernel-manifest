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
 * Idle dalam CPU ditahan sampai mtk-lpm-plat dimuat. Modul itu meneruskan
 * penahanan sampai firmware MCUPM siap. Tanpa itu HP beku saat semua CPU
 * menganggur.
 *
 * Bila /x666/probe ada, Android tidak dijalankan. Status perangkat dicatat di
 * log kernel, lalu kernel dibuat crash. LK hanya menyimpan log ke expdb dan
 * memulihkannya setelah crash, bukan setelah restart biasa. Boot berikutnya
 * melihat bahwa uji sudah selesai dan langsung ke fastboot. Tidak ada partisi
 * yang di-mount.
 *
 * Bila mode uji crash atau macet, boot berikutnya membaca log dari RAM dan
 * melewati modul yang sedang dimuat saat itu. Potongan log tiap percobaan
 * dikumpulkan di pmsg dan dicetak ulang ke log, karena kernel 4.19 menaruh
 * pmsg di alamat lain dan tidak bisa membacanya. Setelah MAX_TRY percobaan, HP
 * langsung ke fastboot.
 *
 * Bila /x666/recovery juga ada, recovery dari ramdisk dijalankan setelah modul
 * dimuat. Semua partisi eMMC dikunci baca-saja dulu. LK meminta boot Android
 * lewat cmdline, jadi pada boot biasa HP di-restart ke mode recovery. Satu
 * proses tetap tinggal untuk mencatat status dan mengakhiri uji. Lamanya dalam
 * detik ditulis di /x666/recovery.
 *
 * Bila /x666/ram ada, Android dijalankan dengan semua tulisan ke eMMC ditahan di
 * RAM oleh x666_ram.ko. Pengalihan itu diuji dulu dengan satu blok. Bila salah
 * satu pengaman gagal, Android tidak dijalankan. Modul itu yang menyimpan log
 * dan mengakhiri uji setelah waktu di /x666/ram habis.
 *
 * Bila /x666/tulis ada, Android dijalankan dengan tulisan langsung ke eMMC.
 * Sebelumnya driver eMMC diuji di daerah kosong expdb. Bila ada bacaan yang
 * salah, Android tidak dijalankan dan HP berakhir di fastboot.
 */
#include <linux/elf.h>
#include <linux/fs.h>
#include <linux/reboot.h>

#include "acak.h"

#define MNT_DETACH 2

#define MAX_TRY 6
/* Sisa log yang disimpan tiap percobaan. Total harus muat di pmsg 64 KB. */
#define TAIL 10000
#define MARK "x666-probe"
/* Awal baris dari x666_ram.ko. Android menimpa pmsg, jadi tandanya ada di konsol. */
#define RAM_MARK "x666-ram: "
/* Ringkasan log ditaruh di konsol 256 KB bersama jejak crash. */
#define SUMMARY 160000
/* Detik laporan pertama sejak recovery berjalan. */
#define REPORT_AT 30
#define PSTORE "/sys/fs/pstore/"
#define FINISHED " selesai\n"

#define DIR "/x666/"
#define LPM_PLAT "mtk-lpm-plat-v1-legacy.ko"
#define LATENCY "/sys/class/misc/cpu_dma_latency/dev"
#define RATELIMIT "/proc/sys/kernel/printk_devkmsg"

static int kmsg;
static char list[32768];
static char probe_id[32];
static char *summary;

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

/* nolibc tidak punya strstr. */
static char *find(char *text, const char *key)
{
	size_t len = strlen(key);

	for (; (text = strchr(text, *key)); text++)
		if (!strncmp(text, key, len))
			return text;
	return NULL;
}

static int probing, tries;
/* Cukup muat modul yang diperlukan untuk restart. */
static int to_reboot;
/* Partisi sudah dikunci dan recovery boleh berjalan. */
static int ready;
/* Android dijalankan dengan tulisan eMMC ditahan di RAM. */
static int ram;
/* Selama berkas ini terbuka, CPU hanya memakai WFI. */
static int idle_hold = -1;
/* Catatan semua percobaan sebelumnya. */
static char history[80000];
/* Modul yang dilewati, dipisah dan diapit koma. */
static char skipped[1024] = ",";
/* Urutan modul yang sedang dimuat. Dibaca proses pengawas. */
static volatile int *progress;

/* Buat simpul perangkat dari nomor "mayor:minor" di sysfs. */
static int node(const char *dev, const char *path, mode_t type)
{
	char id[32];
	int fd = open(dev, O_RDONLY), len;
	unsigned int major, minor;

	if (fd < 0)
		return -errno;
	len = read(fd, id, sizeof(id) - 1);
	close(fd);
	if (len <= 0)
		return -EIO;
	id[len] = 0;
	if (!strchr(id, ':'))
		return -EINVAL;
	major = atoi(id);
	minor = atoi(strchr(id, ':') + 1);
	/* makedev dari nolibc memotong minor di atas 255. */
	if (mknod(path, type | 0600,
		  (minor & 0xff) | major << 8 | (minor & ~0xffU) << 12))
		return -errno;
	return 0;
}

static void hold_idle(void)
{
	static const char path[] = "/dev/x666-latency";
	int limit = 2, ret;

	mount("sysfs", "/sys", "sysfs", 0, 0);
	ret = node(LATENCY, path, S_IFCHR);
	umount2("/sys", MNT_DETACH);
	if (!ret) {
		idle_hold = open(path, O_RDWR);
		if (idle_hold < 0 ||
		    write(idle_hold, &limit, sizeof(limit)) != sizeof(limit))
			ret = -errno;
		unlink(path);
	}
	say(ret ? "<3>" : "<5>", "idle dalam ditahan", "", ret);
}

static int load_with(const char *name, const char *options)
{
	char path[128] = DIR;
	int fd, ret;

	strlcat(path, name, sizeof(path));
	fd = open(path, O_RDONLY);
	if (fd < 0)
		return -errno;
	ret = my_syscall3(__NR_finit_module, fd, options, 0);
	close(fd);
	return ret;
}

static int load(const char *name)
{
	return load_with(name, "");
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
		if (probing) {
			char key[128] = ",";

			/* Awal log bisa tertimpa, jadi ulangi sesekali. */
			if (!((loaded + failed) % 50))
				say("<5>", "dilewati ", skipped, tries);

			strlcat(key, name, sizeof(key));
			strlcat(key, ",", sizeof(key));
			if (find(skipped, key)) {
				say("<5>", "lewati ", name, loaded + failed);
				continue;
			}
			++*progress;
		}
		say("<6>", "muat ", name, loaded + failed);
		ret = load(name);
		if (!ret || ret == -EEXIST) {
			loaded++;
			if (!strcmp(name, LPM_PLAT) && idle_hold >= 0) {
				close(idle_hold);
				idle_hold = -1;
			}
			/* Modul berikutnya tidak perlu untuk restart ke fastboot. */
			if ((to_reboot || tries >= MAX_TRY) &&
			    !strcmp(name, "syscon-reboot-mode.ko"))
				return;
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
	static char buf[65536];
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

static void restart(const char *target)
{
	my_syscall4(__NR_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
		    target ? LINUX_REBOOT_CMD_RESTART2 : LINUX_REBOOT_CMD_RESTART,
		    target);
}

/* Baca berkas ke buf, selalu diakhiri nol. Kembalikan jumlah bita. */
static int slurp(const char *path, char *buf, int size)
{
	int fd = open(path, O_RDONLY), len = 0, got, i;

	while (fd >= 0 && len < size - 1 &&
	       (got = read(fd, buf + len, size - 1 - len)) > 0)
		len += got;
	if (fd >= 0)
		close(fd);
	for (i = 0; i < len; i++)
		if (!buf[i])
			buf[i] = ' ';
	buf[len] = 0;
	return len;
}

/* Kemunculan terakhir key di text. */
static char *last(char *text, const char *key)
{
	char *found = NULL;

	while ((text = find(text, key))) {
		found = text;
		text += strlen(key);
	}
	return found;
}

/*
 * Lanjutkan percobaan sebelumnya. Catatan di pmsg berbentuk
 * "x666-probe ID coba N lewati ,a.ko,b.ko," lalu potongan log. ID dibuat saat
 * image dikemas, jadi log dari kernel atau image lain tidak dipakai.
 */
static void resume(const char *id)
{
	static char log[300000];
	char *old = history;
	char mark[64] = MARK " ", *at, *end;
	char done[64] = MARK " ", ended[64];
	int fd, len, again;

	strlcat(mark, id, sizeof(mark));
	strlcat(mark, " coba ", sizeof(mark));
	strlcat(done, id, sizeof(done));
	strlcat(done, FINISHED, sizeof(done));
	mount("pstore", PSTORE, "pstore", 0, 0);
	slurp(PSTORE "pmsg-ramoops-0", history, sizeof(history));
	len = slurp(PSTORE "console-ramoops-0", log, sizeof(log));
	at = last(old, mark);
	again = !!at;
	strlcpy(ended, RAM_MARK, sizeof(ended));
	strlcat(ended, id, sizeof(ended));
	strlcat(ended, " ", sizeof(ended));
	again = again && !find(log, ended);
	if (!again && (last(old, done) || find(log, ended))) {
		/* Log recovery atau Android bisa menimpa catatan percobaan di pmsg. */
		tries = MAX_TRY;
	} else if (again) {
		at += strlen(mark);
		tries = atoi(at);
		at = strchr(at, ',');
		end = at ? strchr(at, '\n') : NULL;
		if (end && end - at < (int)sizeof(skipped)) {
			*end = 0;
			strlcpy(skipped, at, sizeof(skipped));
			*end = '\n';
		}
		tries++;
		at = last(log, "x666-init: ");
		if (last(old, done))
			tries = MAX_TRY;
		else if (at && !strncmp(at, "x666-init: muat ", 16)) {
			at += 16;
			end = strchr(at, ' ');
			if (end && end - at < 64) {
				*end = 0;
				strlcat(skipped, at, sizeof(skipped));
				strlcat(skipped, ",", sizeof(skipped));
				*end = ' ';
			}
		} else if (at) {
			/* Semua modul sudah dimuat, jadi tidak ada yang bisa dilewati. */
			tries = MAX_TRY;
		}
	} else {
		char path[] = PSTORE "dmesg-ramoops-0";

		history[0] = 0;

		/* Crash dari kernel lain hanya membingungkan. */
		for (; path[sizeof(path) - 2] <= '9'; path[sizeof(path) - 2]++)
			unlink(path);
	}
	fd = open("/dev/pmsg0", O_WRONLY);
	if (fd >= 0) {
		if (again) {
			strlcat(old, "\n--- akhir log percobaan itu ---\n",
				sizeof(history));
			strlcat(old, len > TAIL ? log + len - TAIL : log,
				sizeof(history));
			strlcat(old, "\n", sizeof(history));
			at = find(old, MARK);
			write(fd, at, strlen(at));
		}
		strlcpy(log, "\n", sizeof(log));
		strlcat(log, mark, sizeof(log));
		strlcat(log, itoa(tries), sizeof(log));
		strlcat(log, " lewati ", sizeof(log));
		strlcat(log, skipped, sizeof(log));
		strlcat(log, "\n", sizeof(log));
		write(fd, log, strlen(log));
		close(fd);
	}
	say("<5>", "percobaan", "", tries);
	say("<5>", "dilewati ", skipped, 0);
}

/* Pesan yang layak dibawa pulang: error, baris /init dan hasil probe. */
static int is_usb(char *text)
{
	static const char *const keys[] = {
		"tcpc", "typec", "TYPEC", "rt-pd-manager", "extcon", "pd_adapter",
		"mtk_ctd", "mt6360_pmu_chg", "musb", "role_sx", "sys.usb", "adbd",
	};
	unsigned int i;

	/* Waktu initcall dan daftar modul memuat nama yang sama. */
	if (find(text, "initcall") || find(text, "calling ") || find(text, "Modules linked"))
		return 0;
	for (i = 0; i < sizeof(keys) / sizeof(keys[0]); i++)
		if (find(text, keys[i]))
			return 1;
	return 0;
}

static int wanted(int level, char *text)
{
	static unsigned char seen[16384];
	unsigned int hash = 5381;
	char *at;

	if (find(text, "x666-init: "))
		return !find(text, "x666-init: | ");
	/* Urutan saat driver layar mengambil alih dari bootloader. */
	if (level <= 6 && (find(text, "SMI]") || find(text, "smi init") ||
			   find(text, "_first_enable")))
		return 1;
	/* Jalur kabel USB memakai pesan biasa, jadi ikut dicatat. */
	if (level > 4 && !is_usb(text) && !(find(text, "returned -") && !find(text, "returned -517")))
		return 0;
	/* Baris yang hanya berbeda angka atau heksanya cukup dicatat empat kali. */
	for (at = text; *at; at++)
		if (!(*at >= '0' && *at <= '9') && !(*at >= 'a' && *at <= 'f'))
			hash = hash * 33 + *at;
	hash %= sizeof(seen);
	if (seen[hash] >= 4)
		return 0;
	seen[hash]++;
	return 1;
}

/*
 * Buffer log kernel hanya 128 KB, jadi proses terpisah membacanya sejak awal
 * dan menyimpan pesan penting di memori bersama.
 */
static void record_log(void)
{
	static char record[9000];
	char *text, *end;
	int fd, got, len = 0;

	summary = mmap(NULL, SUMMARY, PROT_READ | PROT_WRITE,
		       MAP_SHARED | MAP_ANONYMOUS, -1, 0);
	if (summary == MAP_FAILED) {
		summary = NULL;
		return;
	}
	if (fork())
		return;
	close(idle_hold);
	fd = open("/dev/kmsg", O_RDONLY);
	while (fd >= 0) {
		got = read(fd, record, sizeof(record) - 1);
		/* EPIPE berarti ada pesan yang sudah tertimpa. */
		if (got < 0 && errno == EPIPE)
			continue;
		if (got <= 0)
			break;
		record[got] = 0;
		text = strchr(record, ';');
		/*
		 * Restart dari menu atau adb tidak menyimpan log, jadi crash dulu.
		 * init memanggil reboot dalam puluhan milidetik.
		 */
		if (text && !find(text, "x666-init: ") &&
		    find(text, "init: Received sys.powerctl="))
			put("/proc/sysrq-trigger", "c");
		/* Setelah ini x666_ram.ko yang mengumpulkan log. */
		if (text && find(text, "x666-init: jalankan Android"))
			break;
		end = text ? strchr(text, '\n') : NULL;
		if (!end || end - record + 2 > SUMMARY - len)
			continue;
		*end = 0;
		if (!wanted(atoi(record) & 7, text))
			continue;
		/* Simpan waktu dan isi: "prioritas,nomor,waktu,tanda;isi". */
		end = strchr(record, ',');
		end = end ? strchr(end + 1, ',') : NULL;
		if (!end)
			continue;
		strlcpy(summary + len, end + 1, SUMMARY - len);
		len += strlen(summary + len);
		summary[len++] = '\n';
	}
	exit(0);
}

static void summarize(void)
{
	char *line = summary, *end;

	if (!line)
		return;
	say("<5>", "ringkasan", "", strlen(line));
	for (; (end = strchr(line, '\n')); line = end + 1) {
		int size = end - line < 200 ? end - line : 200;
		char keep = line[size];

		line[size] = 0;
		say("<5>", "| ", line, 0);
		line[size] = keep;
	}
	say("<5>", "akhir ringkasan", "", 0);
}

/* Catat di pmsg juga, karena log konsol bisa penuh oleh pesan driver. */
static void finish(void)
{
	char line[64] = "\n" MARK " ";
	int fd = open("/dev/pmsg0", O_WRONLY);

	strlcat(line, probe_id, sizeof(line));
	strlcat(line, FINISHED, sizeof(line));
	if (fd < 0)
		return;
	write(fd, line, strlen(line));
	close(fd);
}

/* Restart bila satu modul tidak selesai dimuat dalam 40 detik. */
static void watch(void)
{
	int before, same = 0;

	progress = mmap(NULL, 4096, PROT_READ | PROT_WRITE,
			MAP_SHARED | MAP_ANONYMOUS, -1, 0);
	if (progress == MAP_FAILED) {
		static int alone;

		progress = &alone;
		return;
	}
	if (fork())
		return;
	close(idle_hold);
	for (before = 0; *progress >= 0; before = *progress) {
		sleep(5);
		same = *progress == before ? same + 1 : 0;
		if (same < 8)
			continue;
		put("/proc/sysrq-trigger", "w");
		put("/proc/sysrq-trigger", "l");
		sleep(1);
		restart(NULL);
	}
	exit(0);
}

static void probe_start(void)
{
	mount("sysfs", "/sys", "sysfs", 0, 0);
	mount("debugfs", "/sys/kernel/debug", "debugfs", 0, 0);
	/* Catat juga setiap probe, supaya driver yang macet diketahui. */
	put("/proc/sys/kernel/printk", "8 4 1 8\n");
	node("/sys/class/pmsg/pmsg0/dev", "/dev/pmsg0", S_IFCHR);
	slurp(DIR "probe", probe_id, sizeof(probe_id));
	probing = 1;
	record_log();
	resume(probe_id);
	watch();
}

/* Cetak potongan log percobaan sebelumnya. */
static void recall(void)
{
	char *line = find(history, MARK), *end;
	int i;

	if (!line)
		return;
	say("<5>", "riwayat percobaan", "", tries);
	for (; (end = strchr(line, '\n')); line = end + 1) {
		*end = 0;
		if (strlen(line) > 200)
			line[200] = 0;
		/* Catatan logd di pmsg berbentuk biner. */
		for (i = 0; line[i]; i++)
			if (line[i] < ' ' || line[i] > '~')
				line[i] = '.';
		if (*line)
			say("<5>", "| ", line, 0);
	}
	say("<5>", "akhir riwayat", "", tries);
}

/* Kembali hanya bila restart ditolak kernel. */
static void probe(void)
{
	int i;

	*progress = -1;
	put("/proc/sys/kernel/printk", "7 4 1 7\n");
	say("<5>", "dilewati ", skipped, tries);
	recall();
	if (tries >= MAX_TRY) {
		say("<5>", "percobaan berakhir, ke fastboot", "", tries);
		sleep(1);
		restart("bootloader");
	}
	for (i = 0; i < 9; i++) {
		say("<5>", "uji berjalan", "", i * 10);
		sleep(10);
	}
	show("/proc/partitions");
	show("/sys/class/power_supply/battery/capacity");
	show("/sys/class/power_supply/battery/temp");
	show("/sys/class/graphics/fb0/name");
	show("/proc/bus/input/devices");
	show("/sys/kernel/debug/devices_deferred");
	summarize();
	finish();
	say("<5>", "uji selesai, simpan log lewat crash", "", 0);
	sleep(2);
	put("/proc/sysrq-trigger", "c");
	sleep(5);
	restart("bootloader");
}

/* Setelah crash, LK meminta boot Android lagi. Uji yang selesai tidak diulang. */
static int finished(const char *id)
{
	char done[64] = MARK " ";

	mount("sysfs", "/sys", "sysfs", 0, 0);
	mount("pstore", PSTORE, "pstore", 0, 0);
	slurp(id, probe_id, sizeof(probe_id));
	strlcat(done, probe_id, sizeof(done));
	strlcat(done, FINISHED, sizeof(done));
	slurp(PSTORE "pmsg-ramoops-0", history, sizeof(history));
	return !!last(history, done);
}

/* LK menambah tanda ini ke cmdline hanya saat meminta boot Android. */
static int normal_boot(void)
{
	static char cmdline[8192];

	slurp("/proc/cmdline", cmdline, sizeof(cmdline));
	return !!find(cmdline, "androidboot.force_normal_boot=1");
}

/* Nama partisi userdata dan expdb di sysfs, misalnya mmcblk1p45. */
static char data_name[32], spare_name[32];

/*
 * Cari partisi eMMC. Bila lock, kunci juga semuanya, supaya menu hapus data di
 * recovery ditolak kernel. Kembalikan jumlahnya bila userdata termasuk.
 */
static int find_storage(int lock)
{
	static const char path[] = "/dev/x666-block";
	static char entries[8192], event[1024];
	int wait, fd, got, at, locked, userdata;
	struct linux_dirent64 *entry;
	char name[128];

	/* eMMC dikenali di latar belakang. */
	for (wait = 0; wait < 20; wait++, sleep(1)) {
		locked = userdata = 0;
		fd = open("/sys/class/block", O_RDONLY | O_DIRECTORY);
		while (fd >= 0 && (got = getdents64(fd, (void *)entries, sizeof(entries))) > 0) {
			for (at = 0; at < got; at += entry->d_reclen) {
				int dev;

				entry = (void *)(entries + at);
				if (strncmp(entry->d_name, "mmcblk", 6))
					continue;
				strlcpy(name, "/sys/class/block/", sizeof(name));
				strlcat(name, entry->d_name, sizeof(name));
				strlcat(name, "/uevent", sizeof(name));
				slurp(name, event, sizeof(event));
				name[strlen(name) - 6] = 0;
				strlcat(name, "dev", sizeof(name));
				unlink(path);
				if (node(name, path, S_IFBLK))
					return -1;
				dev = open(path, O_RDONLY);
				if (dev < 0 || (lock && ioctl(dev, BLKROSET, &lock))) {
					say("<3>", "partisi tidak terbuka ", entry->d_name, -errno);
					return -1;
				}
				close(dev);
				locked++;
				if (find(event, "PARTNAME=userdata\n")) {
					strlcpy(data_name, entry->d_name, sizeof(data_name));
					userdata = 1;
				}
				if (find(event, "PARTNAME=expdb\n"))
					strlcpy(spare_name, entry->d_name, sizeof(spare_name));
			}
		}
		if (fd >= 0)
			close(fd);
		unlink(path);
		if (userdata)
			return locked;
	}
	return -1;
}

/* Catat keadaan perangkat ke log. */
static void report(void)
{
	mount("proc", "/proc", "proc", 0, 0);
	mount("sysfs", "/sys", "sysfs", 0, 0);
	mount("debugfs", "/sys/kernel/debug", "debugfs", 0, 0);
	/* init Android membatasi lagi laju pesan dari userspace. */
	put(RATELIMIT, "on\n");
	show("/proc/partitions");
	show("/sys/class/power_supply/battery/capacity");
	show("/sys/class/power_supply/battery/temp");
	show("/proc/bus/input/devices");
	show("/sys/class/udc/musb-hdrc/state");
	show("/sys/class/udc/musb-hdrc/device/cmode");
	show("/sys/class/typec/port0/data_role");
	show("/sys/class/typec/port0/power_role");
	show("/sys/class/power_supply/primary_chg/uevent");
	show("/sys/kernel/debug/dri/0/state");
	show("/sys/kernel/debug/devices_deferred");
	show("/sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq");
	show("/sys/devices/system/cpu/cpufreq/policy6/scaling_cur_freq");
	show("/tmp/recovery.log");
	summarize();
}

/* Simpan log lewat crash. */
static void end_test(void)
{
	finish();
	say("<5>", "uji selesai, simpan log lewat crash", "", 0);
	sleep(2);
	put("/proc/sysrq-trigger", "c");
	sleep(5);
	restart("bootloader");
}

/* Isi berkas sysfs milik satu perangkat blok. */
static long block_info(const char *name, const char *file, char *text, int size)
{
	char path[128] = "/sys/class/block/";

	strlcat(path, name, sizeof(path));
	strlcat(path, "/", sizeof(path));
	strlcat(path, file, sizeof(path));
	return slurp(path, text, size) > 0 ? atol(text) : -1;
}

static int open_block(const char *name, int flags)
{
	static const char node_path[] = "/dev/x666-block";
	char path[128] = "/sys/class/block/";
	int fd;

	strlcat(path, name, sizeof(path));
	strlcat(path, "/dev", sizeof(path));
	unlink(node_path);
	if (node(path, node_path, S_IFBLK))
		return -1;
	fd = open(node_path, flags | O_DIRECT);
	unlink(node_path);
	return fd;
}

#define BLOCK 4096

static int block_io(int fd, void *data, long at, int write_it)
{
	if (lseek(fd, at, SEEK_SET) != at)
		return -1;
	return (write_it ? write(fd, data, BLOCK) : read(fd, data, BLOCK)) == BLOCK ? 0 : -1;
}

/*
 * Tulis blok terakhir expdb, lalu pastikan isinya hanya berubah di RAM. Partisi
 * itu hanya menyimpan log, sehingga aman bila pengalihan ternyata salah.
 */
static int check_ram(const char *disk)
{
	static char page[BLOCK * 4] __attribute__((aligned(BLOCK)));
	char *before = page, *wanted = page + BLOCK, *now = page + BLOCK * 2;
	long start, size, at;
	char text[32];
	int part, whole, i, ret = -1;

	start = block_info(spare_name, "start", text, sizeof(text));
	size = block_info(spare_name, "size", text, sizeof(text));
	part = open_block(spare_name, O_RDWR);
	whole = open_block(disk, O_RDONLY);
	if (start <= 0 || size < 16 || part < 0 || whole < 0)
		goto out;
	at = (size / 8 - 1) * BLOCK;
	if (block_io(part, before, at, 0))
		goto out;
	for (i = 0; i < BLOCK; i++)
		wanted[i] = before[i] ^ (i * 7 + 1);
	if (block_io(part, wanted, at, 1) || block_io(part, now, at, 0) ||
	    memcmp(now, wanted, BLOCK))
		goto out;
	if (block_io(whole, now, start * 512 + at, 0) || memcmp(now, before, BLOCK))
		goto out;
	if (block_io(part, before, at, 1))
		goto out;
	ret = 0;
out:
	if (part >= 0)
		close(part);
	if (whole >= 0)
		close(whole);
	return ret;
}

/* Daerah uji di expdb. LK hanya memakai 2 MB terakhir dari 40 MB. */
#define SAFE_START (16L << 20)
#define SAFE_SIZE (CHURN_PROCS * CHURN_REGION)
#define GUARD (1L << 20)

/* Isi whole mulai dari at harus sama dengan data. */
static int same(int whole, const unsigned char *data, long size, long at, unsigned char *buffer)
{
	long done;

	for (done = 0; done < size; done += CHURN_MAX)
		if (churn_io(whole, buffer, CHURN_MAX, at + done, 0) ||
		    memcmp(buffer, data + done, CHURN_MAX))
			return 0;
	return 1;
}

/*
 * Uji tulis sungguhan ke eMMC. Partisi dibaca ulang lewat disk utuh, supaya
 * tulisan yang salah alamat juga ketahuan. Isi lama dikembalikan.
 */
static int check_write(const char *disk)
{
	long total = SAFE_SIZE + 2 * GUARD, first = SAFE_START - GUARD, start, size, at;
	unsigned char *before = churn_alloc(total), *now = churn_alloc(total);
	unsigned char *buffer = churn_alloc(CHURN_MAX);
	int part, whole, ret;
	char text[32];

	start = block_info(spare_name, "start", text, sizeof(text)) * 512;
	size = block_info(spare_name, "size", text, sizeof(text)) * 512;
	part = open_block(spare_name, O_RDWR);
	whole = open_block(disk, O_RDONLY);
	if (!before || !now || !buffer || start <= 0 || size < first + total ||
	    part < 0 || whole < 0)
		return 10;
	for (at = 0; at < total; at += CHURN_MAX)
		if (churn_io(part, before + at, CHURN_MAX, first + at, 0))
			return 11;
	ret = churn_all(part, SAFE_START, 150);
	if (ret)
		return ret >> 8 ? ret >> 8 : 12;
	if (fsync(part))
		return 13;
	for (at = 0; at < total; at += CHURN_MAX)
		if (churn_io(part, now + at, CHURN_MAX, first + at, 0))
			return 14;
	if (memcmp(now, before, GUARD) ||
	    memcmp(now + GUARD + SAFE_SIZE, before + GUARD + SAFE_SIZE, GUARD))
		return 15;
	if (!memcmp(now + GUARD, before + GUARD, SAFE_SIZE) ||
	    !same(whole, now, total, start + first, buffer))
		return 16;
	for (at = GUARD; at < GUARD + SAFE_SIZE; at += CHURN_MAX)
		if (churn_io(part, before + at, CHURN_MAX, first + at, 1))
			return 17;
	if (fsync(part) || !same(whole, before, total, start + first, buffer))
		return 18;
	return 0;
}

/* Kembali hanya bila eMMC terbukti bisa ditulis dengan benar. */
static void check_storage(void)
{
	int status = -1, second, pid, count;
	char disk[32], *end;

	if (finished(DIR "tulis")) {
		say("<3>", "uji tulis sudah gagal, ke fastboot", "", 0);
		sleep(1);
		restart("bootloader");
	}
	node("/sys/class/pmsg/pmsg0/dev", "/dev/pmsg0", S_IFCHR);
	count = find_storage(0);
	strlcpy(disk, data_name, sizeof(disk));
	/* mmcblk1p45 berada di mmcblk1. */
	end = strrchr(disk, 'p');
	if (count > 0 && end && spare_name[0]) {
		*end = 0;
		pid = fork();
		if (!pid)
			exit(check_write(disk));
		/* Permintaan eMMC yang macet tidak bisa dihentikan, jadi jangan ditunggu. */
		for (second = 0; pid > 0 && second < 120; second++) {
			if (waitpid(pid, &status, WNOHANG) == pid)
				break;
			sleep(1);
		}
	}
	say(status ? "<3>" : "<5>", "uji tulis eMMC", "", status);
	if (status)
		end_test();
	umount2(PSTORE, MNT_DETACH);
	umount2("/sys", MNT_DETACH);
}

/* Siapkan semua pengaman untuk boot Android. Kembali tanpa ready bila gagal. */
static void start_android(void)
{
	static const char rpmb[] = "/sys/module/rpmb_mtk/parameters/read_only";
	char options[128] = "dev=", disk[32], text[32], *end;
	int ret, locked;

	*progress = -1;
	put("/proc/sys/kernel/printk", "7 4 1 7\n");
	if (tries >= MAX_TRY)
		return;
	recall();
	put(rpmb, "1");
	if (slurp(rpmb, text, sizeof(text)) < 1 || text[0] != 'Y') {
		say("<3>", "RPMB tidak terkunci", "", 0);
		return;
	}
	locked = find_storage(1);
	say(locked < 0 ? "<3>" : "<5>", "partisi dikunci", "", locked);
	if (locked < 0)
		return;
	/* mmcblk1p45 berada di mmcblk1. */
	strlcpy(disk, data_name, sizeof(disk));
	end = strrchr(disk, 'p');
	if (!end || !spare_name[0])
		return;
	*end = 0;
	if (block_info(disk, "dev", text, sizeof(text)) < 0)
		return;
	end = strchr(text, '\n');
	if (end)
		*end = 0;
	strlcat(options, text, sizeof(options));
	strlcat(options, " id=", sizeof(options));
	strlcat(options, probe_id, sizeof(options));
	strlcat(options, " seconds=", sizeof(options));
	slurp(DIR "ram", text, sizeof(text));
	strlcat(options, text, sizeof(options));
	ret = load_with("x666_ram.ko", options);
	say(ret ? "<3>" : "<5>", "penahan tulisan ", options, ret);
	if (ret)
		return;
	ret = check_ram(disk);
	say(ret ? "<3>" : "<5>", "uji penahan tulisan", "", ret);
	if (ret)
		return;
	say("<5>", "jalankan Android", "", 0);
	umount2("/sys/kernel/debug", MNT_DETACH);
	umount2(PSTORE, MNT_DETACH);
	umount2("/sys", MNT_DETACH);
	ready = 1;
}

/* Jalankan recovery di proses pemanggil. Kembali bila tidak aman. */
static void start_recovery(void)
{
	char text[16];
	int locked, limit, i, second;

	*progress = -1;
	put("/proc/sys/kernel/printk", "7 4 1 7\n");
	if (tries >= MAX_TRY)
		return;
	recall();
	slurp(DIR "recovery", text, sizeof(text));
	limit = atoi(text);
	locked = find_storage(1);
	say(locked < 0 ? "<3>" : "<5>", "partisi dikunci", "", locked);
	if (locked < 0)
		return;
	if (!fork()) {
		for (i = 0; i < limit; i += 30) {
			say("<5>", "recovery berjalan", "", i);
			/* Satu underflow menyalakan log rinci layar tanpa batas. */
			put("/proc/mtkfb", "mobile:off");
			/*
			 * adbd juga menulis ke pmsg dan bisa menimpa penanda.
			 * Crash sejak titik ini langsung berakhir di fastboot.
			 */
			finish();
			/* Menu bisa dipakai keluar lebih awal, jadi catat juga di awal. */
			if (i == REPORT_AT)
				report();
			for (second = 0; second < 30; second += 5) {
				sleep(5);
				put("/proc/mtkfb", "mobile:off");
			}
		}
		report();
		end_test();
	}
	umount2("/sys/kernel/debug", MNT_DETACH);
	umount2(PSTORE, MNT_DETACH);
	umount2("/sys", MNT_DETACH);
	ready = 1;
}

int main(int argc __attribute__((unused)), char **argv, char **envp)
{
	static const char *const init = "/system/bin/init";
	struct stat st;
	int recovery, android;

	mknod("/dev/kmsg", S_IFCHR | 0600, makedev(1, 11));
	kmsg = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
	/* Tanpa ini kernel membuang sebagian besar baris di bawah. */
	mount("proc", "/proc", "proc", 0, 0);
	put(RATELIMIT, "on\n");
	hold_idle();
	recovery = !stat(DIR "recovery", &st);
	ram = !stat(DIR "ram", &st);
	android = recovery && normal_boot();
	if (android) {
		to_reboot = 1;
		say("<5>", "boot biasa, pindah ke recovery", "", 0);
	} else if (!stat(DIR "probe", &st)) {
		probe_start();
	}
	load_all();
	if (android) {
		sleep(1);
		restart(finished(DIR "probe") ? "bootloader" : "recovery");
	}
	if (recovery)
		start_recovery();
	else if (tries < MAX_TRY)
		load_kernelsu();
	if (ram)
		start_android();
	else if (!stat(DIR "tulis", &st))
		check_storage();
	if (probing && (!(recovery || ram) || tries >= MAX_TRY || !ready)) {
		probe();
		say("<0>", "restart ditolak", "", -errno);
		for (;;)
			sleep(60);
	}
	put(RATELIMIT, ram ? "on\n" : "ratelimit\n");
	umount2("/proc", MNT_DETACH);
	argv[0] = (char *)init;
	execve(init, argv, envp);
	say("<0>", "init stock tidak berjalan", "", -errno);
	return 1;
}
