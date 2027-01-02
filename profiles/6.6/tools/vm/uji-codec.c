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
	return mknod(dev, S_IFCHR | 0666, makedev(major, minor));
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

/* Jumlah file yang sedang dibuka sebuah proses. */
static int files(int pid)
{
	char name[32] = "/proc/", list[2048];
	int fd, n, at, count = 0;

	strlcat(name, itoa(pid), sizeof(name));
	strlcat(name, "/fd", sizeof(name));
	fd = open(name, O_RDONLY | O_DIRECTORY);
	while ((n = getdents64(fd, (void *)list, sizeof(list))) > 0)
		for (at = 0; at < n; at += ((struct linux_dirent64 *)(list + at))->d_reclen)
			count++;
	close(fd);
	return count;
}

/*
 * Buka decoder H.264 lalu kirim header sebagai dma-buf. Kernel menitipkan buffer
 * itu ke vpud dan harus menutupnya lagi. Selama /dev/ion belum ada, vpud menolak
 * membuka decoder. Kernel dan vpud harus tetap berjalan sesudahnya.
 */
static void header(int vpud)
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
		printf("uji-codec: TIDAK DIUJI %s\n", "decode, vpud menolak membuka decoder");
		goto out;
	}
	check("minta buffer", !ioctl(fd, VIDIOC_REQBUFS, &req));
	check("mulai", !ioctl(fd, VIDIOC_STREAMON, &type));
	for (i = 0; i < 2; i++) {
		buffer.index = i;
		check("kirim header", !ioctl(fd, VIDIOC_QBUF, &buffer));
	}
	sleep(1);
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
	check("encoder terdaftar", !node("/sys/class/video4linux/video1/dev", "/dev/video1"));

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

	header(pid);

	check("vpud masih berjalan sesudahnya", waitpid(pid, &status, WNOHANG) == 0);
	kill(pid, SIGKILL);
	waitpid(pid, &status, 0);
	sleep(1);
	printf("uji-codec: selesai, %d salah\n", wrong);
	sleep(1);
	reboot(LINUX_REBOOT_CMD_RESTART);
	return 1;
}
