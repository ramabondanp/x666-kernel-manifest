#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji parser firmware sentuh asli di host dengan ASan dan UBSan.

Fungsi zeroflash_parse_fw_image() diambil utuh dari source kernel. Setiap
image ditaruh di alokasi yang pas ukurannya, jadi bacaan di luar berkas
langsung menggagalkan uji.
"""
import argparse
import binascii
import random
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

PRELUDE = r"""
#include <stdbool.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define LOGE(dev, ...) do { (void)(dev); } while (0)
#define LOGN LOGE
#define LOGD LOGE
enum { TYPE_F35 = 2, TYPE_ROMBOOT = 3 };
struct device { struct device *parent; };
struct platform_device { struct device dev; };
struct ovt_tcm_hcd {
	struct platform_device *pdev;
	int sensor_type;
	unsigned char fw_version;
};
struct firmware { size_t size; const unsigned char *data; };
static unsigned int le4_to_uint(const unsigned char *s)
{
	return s[0] | s[1] << 8 | s[2] << 16 | (unsigned int)s[3] << 24;
}
static uint32_t crc32(uint32_t crc, const void *data, size_t n)
{
	const unsigned char *p = data;

	while (n--) {
		crc ^= *p++;
		for (int i = 0; i < 8; i++)
			crc = crc >> 1 ^ (crc & 1 ? 0xedb88320 : 0);
	}
	return crc;
}
"""

MAIN = r"""
static struct platform_device pdev;
static struct ovt_tcm_hcd hcd = { .pdev = &pdev };
static struct zeroflash_hcd zf = { .tcm_hcd = &hcd };

int main(void)
{
	unsigned int size, type, ok = 0, bad = 0;

	zeroflash_hcd = &zf;
	while (fread(&size, 4, 1, stdin) == 1 && fread(&type, 4, 1, stdin) == 1) {
		unsigned char *data = malloc(size);
		struct firmware fw = { size, data };
		const struct block_data *b = &zf.image_info.boot_config;
		volatile unsigned char sum = 0;

		if (size && fread(data, size, 1, stdin) != 1)
			return 2;
		hcd.sensor_type = type;
		zf.fw_entry = &fw;
		zf.image = data;
		if (zeroflash_parse_fw_image() < 0) {
			putchar('0');
			bad++;
		} else {
			/* the driver sends every area that was accepted */
			for (int i = 0; i < 5; i++)
				for (unsigned int j = 0; j < b[i].size; j++)
					sum += b[i].data[j];
			putchar('1');
			ok++;
		}
		free(data);
	}
	fprintf(stderr, "%u diterima, %u ditolak\n", ok, bad);
	return 0;
}
"""


def grab(text, start, end="\n}"):
    begin = text.index(start)
    return text[begin:text.index(end, begin) + len(end)] + "\n"


def build(source, out, cc):
    text = Path(source).read_text()
    defines = "\n".join(re.findall(
        r'^#define (?:\w+_ID "|IMAGE_FILE_MAGIC|FLASH_AREA_MAGIC).*$',
        text, re.M))
    parts = [grab(text, f"struct {name} {{", "\n};") for name in (
        "area_descriptor", "block_data", "image_info", "image_header")]
    code = "\n".join([PRELUDE, defines, *parts, """
struct zeroflash_hcd {
	bool has_open_short_config;
	const unsigned char *image;
	const struct firmware *fw_entry;
	struct image_info image_info;
	struct ovt_tcm_hcd *tcm_hcd;
};
static struct zeroflash_hcd *zeroflash_hcd;
""", grab(text, "static int zeroflash_parse_fw_image(void)\n{"), MAIN])
    path = Path(out) / "uji.c"
    path.write_text(code)
    exe = Path(out) / "uji"
    subprocess.run([cc, "-O1", "-g", "-w", "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all", "-o", exe, path], check=True)
    return exe


def sample(rng):
    out, body, areas = b"", b"", [
        (b"BOOT_CONFIG", 64), (b"ROMBOOT_APP_CODE", 512),
        (b"APP_CONFIG", 80), (b"DISPLAY", 48), (b"OPENSHORT", 32)]
    offset = 8 + 4 * len(areas)
    for name, size in areas:
        data = rng.randbytes(size)
        out += struct.pack("<I", offset + len(body))
        body += struct.pack("<I16s4xIII", 0x7c05e516, name, 0, size,
                            binascii.crc32(data)) + data
    return struct.pack("<II", 0x4818472b, len(areas)) + out + body


def broken(rng, good, count):
    count_areas = struct.unpack_from("<I", good, 4)[0]
    starts = struct.unpack_from(f"<{count_areas}I", good, 8)
    fields = [4] + [8 + 4 * i for i in range(count_areas)] + [
        start + 28 for start in starts if start + 36 < len(good)]
    edge = [0, 1, len(good) - 1, len(good), len(good) - 36, 0x7fffffff,
            0x80000000, 0xffffffff, 0xffffffdc]
    for _ in range(count):
        data = bytearray(good)
        kind = rng.randrange(3)
        if kind == 0:
            data = data[:rng.randrange(len(data))]
        elif kind == 1:
            struct.pack_into("<I", data, rng.choice(fields),
                             rng.choice(edge + [rng.getrandbits(32)]))
        else:
            # Panjang diubah tetapi checksum dibetulkan.
            start = rng.choice([s for s in starts if s + 36 < len(good)])
            size = rng.randrange(40)
            struct.pack_into("<I", data, start + 28, size)
            struct.pack_into("<I", data, start + 32, binascii.crc32(
                bytes(data[start + 36:start + 36 + size])))
        yield bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="omnivision_tcm_zeroflash.c")
    parser.add_argument("--firmware", help="hdl_firmware.img asli")
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--cc", default="gcc")
    args = parser.parse_args()

    rng = random.Random(666)
    small = sample(rng)
    good = [small]
    if args.firmware:
        good.append(Path(args.firmware).read_bytes())
    cases = good + list(broken(rng, small, args.count))
    if args.firmware:
        cases += list(broken(rng, good[1], args.count // 50))
    stream = b"".join(struct.pack("<II", len(c), 3) + c for c in cases)
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run([build(args.source, tmp, args.cc)],
                                input=stream, capture_output=True)
    if result.returncode:
        lines = result.stderr.decode(errors="replace").splitlines()
        print("GAGAL:", next((x for x in lines if "rror" in x), lines[:1]))
        return 1
    if result.stdout[:len(good)] != b"1" * len(good):
        print("GAGAL: firmware yang benar ditolak")
        return 1
    print(f"OK: {len(cases)} image, {result.stderr.decode().strip()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
