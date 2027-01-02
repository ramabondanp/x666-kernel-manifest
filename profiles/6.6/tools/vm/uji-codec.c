// SPDX-License-Identifier: GPL-2.0-only
/*
 * Jalankan vpud bawaan HP, lalu tanyakan kemampuan decoder dan encoder lewat
 * V4L2 seperti HAL codec vendor 4.19. Profil dan level ada di field reserved.
 */
#include <linux/dma-heap.h>
#include <linux/reboot.h>
#include <linux/videodev2.h>

static int wrong;

static void check(const char *what, int good)
{
	wrong += !good;
	printf("uji-codec: %s %s\n", good ? "LULUS" : "SALAH", what);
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

static int formats(int fd, int type, const char *name, int sizes)
{
	struct v4l2_fmtdesc fmt = { .type = type };
	int good = 0;

	for (; !ioctl(fd, VIDIOC_ENUM_FMT, &fmt); fmt.index++) {
		struct v4l2_frmsizeenum size = { .pixel_format = fmt.pixelformat };
		char code[5] = "";

		memcpy(code, &fmt.pixelformat, 4);
		if (!sizes) {
			printf("uji-codec: %s %s\n", name, code);
			good++;
			continue;
		}
		if (ioctl(fd, VIDIOC_ENUM_FRAMESIZES, &size))
			continue;
		printf("uji-codec: %s %s profil %x level %d ukuran %dx%d sampai %dx%d\n",
		       name, code, size.reserved[0], size.reserved[1],
		       size.stepwise.min_width, size.stepwise.min_height,
		       size.stepwise.max_width, size.stepwise.max_height);
		good += size.reserved[0] && size.reserved[1] && size.stepwise.max_width;
	}
	return good;
}

static void codec(const char *dev, const char *name, int compressed, int raw)
{
	struct v4l2_capability cap;
	int fd = open(dev, O_RDWR);

	check(name, fd >= 0 && !ioctl(fd, VIDIOC_QUERYCAP, &cap));
	check("format terkompresi dengan profil dan level", formats(fd, compressed, name, 1) >= 2);
	check("format gambar", formats(fd, raw, name, 0) > 0);
	close(fd);
}

static int files_in(const char *name)
{
	char list[2048];
	int fd, n, at, count = 0;

	fd = open(name, O_RDONLY | O_DIRECTORY);
	while ((n = getdents64(fd, (void *)list, sizeof(list))) > 0)
		for (at = 0; at < n; at += ((struct linux_dirent64 *)(list + at))->d_reclen)
			count++;
	close(fd);
	return count;
}

/* Jumlah file yang sedang dibuka sebuah proses. */
static int files(int pid)
{
	char name[32] = "/proc/";

	strlcat(name, itoa(pid), sizeof(name));
	strlcat(name, "/fd", sizeof(name));
	return files_in(name);
}

/*
 * Buka decoder H.264 lalu kirim header sebagai dma-buf. Kernel menitipkan buffer
 * itu ke vpud dan harus menutupnya lagi. vpud mengambil buffer kerjanya dari
 * /dev/ion. Kernel dan vpud harus tetap berjalan sesudahnya. Dengan crash,
 * vpud mati selagi decoder masih terbuka, dan kernel harus bertahan.
 */
static void header(int vpud, int crash)
{
	static const unsigned char stream[] = {
		0, 0, 0, 1, 0x67, 0x42, 0xc0, 0x0d, 0xd9, 0x01, 0x41, 0xfb, 0x01, 0x10,
		0x00, 0x00, 0x03, 0x00, 0x10, 0x00, 0x00, 0x03, 0x03, 0x20, 0xf1, 0x42,
		0x99, 0x20, 0, 0, 0, 1, 0x68, 0xcb, 0x83, 0xcb, 0x20,
	};
	struct dma_heap_allocation_data heap = { .len = 1 << 20, .fd_flags = O_RDWR | O_CLOEXEC };
	struct v4l2_format fmt = { .type = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE };
	struct v4l2_requestbuffers req = {
		.count = 2, .type = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE, .memory = V4L2_MEMORY_DMABUF,
	};
	struct v4l2_plane plane = { .bytesused = sizeof(stream), .length = 1 << 20 };
	struct v4l2_buffer buffer = {
		.type = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE, .memory = V4L2_MEMORY_DMABUF,
		.m.planes = &plane, .length = 1,
	};
	int type = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE, before = files(vpud);
	int fd = open("/dev/video0", O_RDWR), source, i;
	void *map;

	node("/sys/class/dma_heap/system/dev", "/dev/heap");
	source = open("/dev/heap", O_RDWR);
	check("dma-buf", !ioctl(source, DMA_HEAP_IOCTL_ALLOC, &heap));
	map = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_SHARED, heap.fd, 0);
	if (map != MAP_FAILED)
		memcpy(map, stream, sizeof(stream));
	plane.m.fd = heap.fd;

	fmt.fmt.pix_mp.width = 320;
	fmt.fmt.pix_mp.height = 240;
	fmt.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_H264;
	fmt.fmt.pix_mp.num_planes = 1;
	fmt.fmt.pix_mp.plane_fmt[0].sizeimage = 1 << 20;
	if (ioctl(fd, VIDIOC_S_FMT, &fmt)) {
		check("vpud membuka decoder", 0);
		goto out;
	}
	check("minta buffer", !ioctl(fd, VIDIOC_REQBUFS, &req));
	check("mulai", !ioctl(fd, VIDIOC_STREAMON, &type));
	for (i = 0; i < 2; i++) {
		buffer.index = i;
		check("kirim header", !ioctl(fd, VIDIOC_QBUF, &buffer));
	}
	sleep(1);
	if (crash) {
		kill(vpud, SIGKILL);
		waitpid(vpud, NULL, 0);
		check("kernel bertahan saat vpud mati dengan decoder terbuka", 1);
		goto out;
	}
	printf("uji-codec: file vpud %d lalu %d\n", before, files(vpud));
	ioctl(fd, VIDIOC_STREAMOFF, &type);
	close(fd);
	sleep(1);
	check("semua file yang dititipkan ditutup", files(vpud) == before);
	fd = -1;
out:
	close(fd);
	close(heap.fd);
	close(source);
}

/* ABI ION vendor 4.19, 64-bit. Nomor port: larb << 5 | port. */
#define ION_IOC(nr, size) _IOC(_IOC_READ | _IOC_WRITE, 'I', nr, size)

static int ion;

static int ion_alloc(unsigned long len, unsigned int mask, unsigned int flags)
{
	struct { unsigned long len, align; unsigned int mask, flags; int handle; } a = {
		len, 64, mask, flags, 0 };

	return ioctl(ion, ION_IOC(0, sizeof(a)), &a) ? -errno : a.handle;
}

static int ion_free(int handle)
{
	return ioctl(ion, ION_IOC(1, sizeof(handle)), &handle) ? -errno : 0;
}

/* 4 membuat fd dari handle, 5 membuat handle dari fd */
static int ion_fd(int nr, int handle, int fd)
{
	int data[2] = { handle, fd };

	return ioctl(ion, ION_IOC(nr, sizeof(data)), data) ? -errno : data[nr == 4];
}

static int ion_custom(unsigned int cmd, void *arg)
{
	struct { unsigned int cmd; void *arg; } c = { cmd, arg };

	return ioctl(ion, ION_IOC(6, sizeof(c)), &c) ? -errno : 0;
}

static int ion_iova(int handle, int port, unsigned long *iova, unsigned long *len)
{
	struct {
		unsigned int cmd;
		unsigned long handle;
		int port;
		unsigned int security, coherent, start, end;
		unsigned long iova, len;
	} d = { .cmd = 8, .handle = handle, .port = port };
	int ret = ion_custom(1, &d);

	*iova = d.iova;
	*len = d.len;
	return ret;
}

static int ion_sync(int handle, void *va, unsigned int size, unsigned int type)
{
	struct {
		unsigned int cmd;
		unsigned long handle;
		void *va;
		unsigned int size, type;
		unsigned long iova;
	} d = { .cmd = 0, .handle = handle, .va = va, .size = size, .type = type };

	return ion_custom(0, &d);
}

static int buffers(void)
{
	return files_in("/sys/kernel/dmabuf/buffers");
}

/* Driver lain bisa melepas buffer sementaranya saat daftar sedang dibaca. */
static int settled(int expected)
{
	int i, count = 0;

	for (i = 0; i < 20; i++) {
		count = buffers();
		if (count == expected)
			return 1;
		usleep(50000);
	}
	printf("uji-codec: %d buffer, seharusnya %d\n", count, expected);
	return 0;
}

static void ion_abi(void)
{
	static const int ports[] = { 0, 1 << 5, 4 << 5, 7 << 5, 2 << 5, 2 << 5 | 3, 9 << 5,
				     22 << 5, 23 << 5 };
	/* awal jendela dalam kelipatan 64 MB, CCU hanya punya satu kelipatan */
	static const int window[] = { 0, 0, 64, 64, 128, 128, 128, 144, 145 };
	unsigned long iova, len;
	int before = buffers(), handle, again, fd, i, good;
	char *map;

	ion = open("/dev/ion", O_RDWR);
	check("ION dikenali sebagai versi lama", ion >= 0 && ion_free(0) == -EINVAL);
	check("heap aman ditolak", ion_alloc(4096, 1 << 13, 0) == -ENODEV);
	check("ukuran nol ditolak", ion_alloc(0, 1 << 10, 0) == -EINVAL);
	check("ukuran meluap ditolak", ion_alloc(-1UL, 1 << 10, 0) == -EINVAL);

	for (i = 0; i < 2; i++) {
		handle = ion_alloc(3 << 20, 1 << 10, i ? 3 : 0);
		fd = ion_fd(4, handle, 0);
		map = mmap(NULL, 3 << 20, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
		check(i ? "buffer dengan cache" : "buffer tanpa cache",
		      handle > 0 && fd >= 0 && map != MAP_FAILED);
		if (map == MAP_FAILED)
			return;
		memset(map, 0x5a, 3 << 20);

		again = ion_fd(5, 0, fd);
		check("impor fd yang sama memberi handle yang sama", again == handle);
		check("lepas satu acuan", !ion_free(again));

		for (good = 0, again = 0; again < (int)(sizeof(ports) / sizeof(*ports)); again++)
			good += !ion_iova(handle, ports[again], &iova, &len) && iova &&
				iova >> 26 >= (unsigned long)window[again] &&
				(iova + len - 1) >> 26 < (unsigned long)window[again] +
				(window[again] > 128 ? 1 : 64) && len == 3 << 20;
		check("alamat untuk semua larb", good == again);
		check("port GPU memberi alamat 0", !ion_iova(handle, 31 << 5 | 31, &iova, &len) &&
		      !iova && len == 3 << 20);
		check("port yang tidak ada ditolak",
		      ion_iova(handle, 30 << 5, &iova, &len) == -EINVAL &&
		      ion_iova(handle, -1, &iova, &len) == -EINVAL);

		check("sinkron sebagian", !ion_sync(handle, map + 4096, 8192, 0) &&
		      !ion_sync(handle, map + 4096, 8192, 1) &&
		      !ion_sync(handle, map + 100, 777, 2));
		check("sinkron seluruh buffer", !ion_sync(handle, NULL, 0, 2));
		check("sinkron di luar buffer ditolak",
		      ion_sync(handle, map + (3 << 20) - 4096, 8192, 0) == -EFAULT &&
		      ion_sync(handle, &handle, 4, 0) == -EFAULT);
		check("sinkron semua cache ditolak", ion_sync(handle, NULL, 0, 8) == -EINVAL);
		for (good = 1, again = 0; again < 3 << 20; again += 509)
			good &= map[again] == 0x5a;
		check("isi buffer tetap", good);

		check("lepas handle", !ion_free(handle) && ion_free(handle) == -EINVAL);
		map[1] = 1;
		check("buffer tetap hidup selama dipetakan", settled(before + 1));
		munmap(map, 3 << 20);
		close(fd);
	}

	/* Handle yang tidak dilepas harus hilang bersama file. */
	for (i = 0; i < 20; i++)
		ion_iova(ion_alloc(1 << 20, 1 << 10, i & 1), 2 << 5, &iova, &len);
	check("20 buffer", settled(before + 20));
	close(ion);
	usleep(200000);
	check("semua buffer dilepas", settled(before));
}

/*
 * Encode 60 gambar H.264 lewat vpud. GCE tiruan menyatakan setiap perintah
 * selesai tanpa menjalankannya, jadi isi hasilnya tidak berarti. codec.py
 * memeriksa di log bahwa daya encoder menyala selama perintah itu berjalan.
 */
static void encode(void)
{
	struct dma_heap_allocation_data heap = { .len = 1 << 20, .fd_flags = O_RDWR | O_CLOEXEC };
	struct v4l2_format out = { .type = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE };
	struct v4l2_format cap = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE };
	struct v4l2_streamparm rate = { .type = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE };
	struct v4l2_requestbuffers req = { .count = 2, .memory = V4L2_MEMORY_DMABUF };
	struct v4l2_control control = { V4L2_CID_MPEG_VIDEO_BITRATE, 1000000 };
	struct v4l2_plane planes[VIDEO_MAX_PLANES];
	struct v4l2_buffer buffer;
	int fd = open("/dev/video1", O_RDWR | O_NONBLOCK), source = open("/dev/heap", O_RDWR);
	int i, n, type, count, good = 1, memory[4];

	for (i = 0; i < 4; i++) {
		heap.fd = 0;
		good &= !ioctl(source, DMA_HEAP_IOCTL_ALLOC, &heap);
		memory[i] = heap.fd;
	}
	check("buffer encoder", good);

	cap.fmt.pix_mp.width = out.fmt.pix_mp.width = 640;
	cap.fmt.pix_mp.height = out.fmt.pix_mp.height = 480;
	cap.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_H264;
	cap.fmt.pix_mp.num_planes = 1;
	cap.fmt.pix_mp.plane_fmt[0].sizeimage = 1 << 20;
	out.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12;
	out.fmt.pix_mp.num_planes = 1;
	check("format encoder", !ioctl(fd, VIDIOC_S_FMT, &cap) &&
	      !ioctl(fd, VIDIOC_S_FMT, &out));
	rate.parm.output.timeperframe.numerator = 1;
	rate.parm.output.timeperframe.denominator = 30;
	check("laju gambar dan bit", !ioctl(fd, VIDIOC_S_PARM, &rate) &&
	      !ioctl(fd, VIDIOC_S_CTRL, &control));
	req.type = out.type;
	good = !ioctl(fd, VIDIOC_REQBUFS, &req);
	req.count = 2;
	req.type = cap.type;
	check("minta buffer encoder", !ioctl(fd, VIDIOC_REQBUFS, &req) && good);

	type = out.type;
	good = !ioctl(fd, VIDIOC_STREAMON, &type);
	type = cap.type;
	check("encoder mulai", !ioctl(fd, VIDIOC_STREAMON, &type) && good);
	for (i = 0; i < 4; i++) {
		struct v4l2_pix_format_mplane *pix = i < 2 ? &cap.fmt.pix_mp : &out.fmt.pix_mp;

		memset(&buffer, 0, sizeof(buffer));
		memset(planes, 0, sizeof(planes));
		buffer.type = i < 2 ? cap.type : out.type;
		buffer.memory = V4L2_MEMORY_DMABUF;
		buffer.index = i & 1;
		buffer.m.planes = planes;
		buffer.length = pix->num_planes;
		for (n = 0; n < pix->num_planes; n++) {
			planes[n].m.fd = memory[i];
			planes[n].length = 1 << 20;
			planes[n].bytesused = i < 2 ? 0 : pix->plane_fmt[n].sizeimage;
		}
		check("kirim buffer encoder", !ioctl(fd, VIDIOC_QBUF, &buffer));
	}
	/* Antrekan lagi setiap buffer yang kembali, seperti saat merekam. */
	for (i = count = 0; i < 4000 && count < 60; i++) {
		int source_side = i & 1;

		memset(&buffer, 0, sizeof(buffer));
		memset(planes, 0, sizeof(planes));
		buffer.type = source_side ? out.type : cap.type;
		buffer.memory = V4L2_MEMORY_DMABUF;
		buffer.m.planes = planes;
		buffer.length = 1;
		if (ioctl(fd, VIDIOC_DQBUF, &buffer)) {
			usleep(2000);
			continue;
		}
		count += !source_side && planes[0].bytesused;
		planes[0].m.fd = memory[source_side * 2 + buffer.index];
		planes[0].length = 1 << 20;
		planes[0].bytesused = source_side ? out.fmt.pix_mp.plane_fmt[0].sizeimage : 0;
		good &= !ioctl(fd, VIDIOC_QBUF, &buffer);
	}
	check("60 gambar direkam", count == 60 && good);
	type = cap.type;
	ioctl(fd, VIDIOC_STREAMOFF, &type);
	type = out.type;
	ioctl(fd, VIDIOC_STREAMOFF, &type);
	close(fd);
	for (i = 0; i < 4; i++)
		close(memory[i]);
	close(source);
	check("encoder ditutup", 1);
}

static int text(const char *file, const char *value)
{
	int fd = open(file, O_WRONLY), ret;

	ret = write(fd, value, strlen(value));
	close(fd);
	return ret < 0 ? -errno : 0;
}

/*
 * Buffer dialokasikan HAL dan dipakai vpud yang berlabel lain. vpud tidak boleh
 * memetakan file milik HAL, tetapi harus bisa memetakan hasil share-nya sendiri.
 */
static void owner(void)
{
	static char policy[16384];
	int before = buffers(), fd, handle, hal, mine, again, pid, size, good, i;
	int *own, *other;
	unsigned long iova[2], len;

	mount("selinuxfs", "/sys/fs/selinux", "selinuxfs", 0, 0);
	fd = open("/policy", O_RDONLY);
	size = read(fd, policy, sizeof(policy));
	close(fd);
	fd = open("/sys/fs/selinux/load", O_WRONLY);
	check("aturan SELinux dimuat", size > 0 && write(fd, policy, size) == size);
	close(fd);
	check("SELinux aktif", !text("/sys/fs/selinux/enforce", "1"));

	pid = fork();
	if (!pid) {
		wrong = 0;
		ion = open("/dev/ion", O_RDWR);
		check("label HAL", !text("/proc/self/attr/current", "u:r:hal_t"));
		handle = ion_alloc(1 << 20, 1 << 10, 3);
		hal = ion_fd(4, handle, 0);
		own = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_SHARED, hal, 0);
		check("HAL memetakan buffer", own != MAP_FAILED);
		own[5000] = 0x1234;
		munmap(own, 1 << 20);
		ion_iova(handle, 7 << 5, &iova[0], &len);
		ion_free(handle);

		check("label vpud", !text("/proc/self/attr/current", "u:r:daemon_t"));
		/* /dev/ion milik HAL, vpud membuka sendiri */
		close(ion);
		ion = open("/dev/ion", O_RDWR);
		other = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_SHARED, hal, 0);
		check("file HAL ditolak untuk vpud", other == MAP_FAILED);
		handle = ion_fd(5, 0, hal);
		mine = ion_fd(4, handle, 0);
		own = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_SHARED, mine, 0);
		check("vpud memetakan hasil share", handle > 0 && mine >= 0 &&
		      own != MAP_FAILED);
		check("isi buffer sama", own != MAP_FAILED && own[5000] == 0x1234);
		again = ion_fd(5, 0, mine);
		check("impor hasil share memberi handle yang sama", again == handle);
		good = !ion_iova(handle, 7 << 5, &iova[1], &len);
		check("alamat buffer", good && iova[1] && len == 1 << 20);
		check("sinkron lewat hasil share", !ion_sync(handle, own, 1 << 20, 2));
		for (i = 0; i < 2; i++)
			ion_free(handle);
		close(hal);
		close(mine);
		if (own != MAP_FAILED)
			own[5000]++;
		exit(wrong);
	}
	waitpid(pid, &i, 0);
	check("pembagian buffer antarproses", !i);
	text("/sys/fs/selinux/enforce", "0");
	usleep(200000);
	check("semua buffer bersama dilepas", settled(before));
}

/* Kontrol yang dikirim pustaka kamera sebelum encode JPEG. */
static void jpeg(void)
{
	struct v4l2_control control = { V4L2_CID_JPEG_COMPRESSION_QUALITY, 95 };
	int fd = open("/dev/video2", O_RDWR), i, good = 0;

	for (i = 0; i < 4; i++) {
		static const int value[4][2] = { { 2, 0 }, { 3, 95 }, { 5, 1 }, { 6, 4096 } };

		control.id = V4L2_CID_JPEG_CLASS_BASE + value[i][0];
		control.value = value[i][1];
		good += !ioctl(fd, VIDIOC_S_CTRL, &control);
		control.value = -1;
		good += !ioctl(fd, VIDIOC_G_CTRL, &control) && control.value == value[i][1];
	}
	check("kontrol encoder JPEG", good == 8);
	close(fd);
}

int main(void)
{
	char *argv[] = { "/vendor/bin/vpud", "-f", NULL };
	char *envp[] = { "LD_LIBRARY_PATH=/vendor/lib:/system/lib", "PATH=/system/bin", NULL };
	int pid, status;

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

	check("/dev/vcu", !node("/sys/class/vcu/vcu/dev", "/dev/vcu"));
	check("decoder terdaftar", !node("/sys/class/video4linux/video0/dev", "/dev/video0"));
	check("/dev/ion", !node("/sys/class/misc/ion/dev", "/dev/ion"));
	check("encoder terdaftar", !node("/sys/class/video4linux/video1/dev", "/dev/video1"));
	check("JPEG terdaftar", !node("/sys/class/video4linux/video2/dev", "/dev/video2"));

	ion_abi();
	owner();
	jpeg();

	pid = fork();
	if (!pid) {
		execve(argv[0], argv, envp);
		printf("uji-codec: vpud tidak bisa dijalankan %d\n", errno);
		exit(1);
	}
	sleep(5);
	check("vpud tetap berjalan", waitpid(pid, &status, WNOHANG) == 0);

	codec("/dev/video0", "decoder", V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE,
	      V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE);
	codec("/dev/video1", "encoder", V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE,
	      V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE);

	header(pid, 0);
	encode();

	check("vpud masih berjalan sesudahnya", waitpid(pid, &status, WNOHANG) == 0);
	header(pid, 1);
	sleep(1);
	printf("uji-codec: selesai, %d salah\n", wrong);
	sleep(1);
	reboot(LINUX_REBOOT_CMD_RESTART);
	return 1;
}
