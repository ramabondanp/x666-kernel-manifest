#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji penerjemah perintah layar 4.19 di driver 6.6 dengan kode aslinya."""
import argparse
import re
import subprocess
import tempfile
from pathlib import Path

DRM = "drivers/gpu/drm/mediatek/mediatek_v2"
MOCK = """
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <drm/drm.h>
#define __user
#define __force
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
#define DDPPR_ERR(...) 0
#define mutex_lock(x)
#define mutex_unlock(x)
#define DRM_UNLOCKED 1
typedef uint64_t u64;
struct file; struct drm_device; struct drm_file; struct drm_plane;
struct drm_framebuffer { uint64_t modifier; };
struct drm_plane_state { int pixel_blend_mode; struct drm_framebuffer *fb; };
#undef DRM_AUTH
#define DRM_AUTH 2
#define DRM_RENDER_ALLOW 4
#define DRM_MODE_BLEND_PREMULTI 0
#define DRM_MODE_BLEND_COVERAGE 1
#define DRM_MODE_BLEND_PIXEL_NONE 2
static char *limit;	/* alamat pengguna mulai dari sini tidak bisa dipakai */
static int copy(void *to, const void *from, const void *user, size_t size)
{
	if (limit && (const char *)user + size > limit)
		return size;
	memcpy(to, from, size);
	return 0;
}
#define copy_from_user(to, from, size) copy(to, from, from, size)
#define copy_to_user(to, from, size) copy(to, from, to, size)
static int seen_flags;
static int drm_ioctl_kernel(struct file *f, int (*fn)(struct drm_device *, void *,
			    struct drm_file *), void *data, int flags)
{
	seen_flags = flags;
	return fn(NULL, data, NULL);
}
static int layering_rule_start(struct drm_mtk_layering_info *info, int debug,
			       struct drm_device *dev);
"""
TEST = """
static struct drm_mtk_layering_info seen;
static struct drm_mtk_layer_config seen_layers[3];
static int layering_rule_start(struct drm_mtk_layering_info *info, int debug,
			       struct drm_device *dev)
{
	int i;
	seen = *info;
	if (copy_layers_from_user(seen_layers, info->input_config[0], 3))
		return -EFAULT;
	for (i = 0; i < 3; i++) {
		seen_layers[i].ovl_id += 7;
		seen_layers[i].ext_sel_layer = -1;
		seen_layers[i].layer_caps |= MTK_DISP_CLIENT_LAYER | MTK_DISP_RSZ_LAYER;
	}
	info->hrt_num = 5; info->hrt_idx = 6; info->hrt_weight = 7; info->res_idx = 8;
	info->gles_head[0] = 1; info->gles_tail[0] = 2;
	return copy_layers_to_user(info->input_config[0], seen_layers, 3);
}
static int wrong;
#define CHECK(x) do { if (!(x)) { wrong++; printf("SALAH %s\\n", #x); } } while (0)
int main(void)
{
	/* Susunan 4.19 ditulis sebagai angka agar tidak bergantung pada driver. */
	uint32_t user[3 * 15 + 1];
	uint64_t arg[16] = { (uintptr_t)user };
	int *a = (int *)arg, i, j;
	struct drm_framebuffer fb = { 0x0a00000000000001ULL };
	struct drm_plane_state st = { DRM_MODE_BLEND_COVERAGE, &fb };

	for (i = 0; i < 3; i++) {
		for (j = 0; j < 14; j++)
			user[i * 15 + j] = 1000 * i + j;
		user[i * 15 + 12] = MTK_NO_FBDC;
		user[i * 15 + 14] = 1 | (i & 1) << 8;
	}
	user[45] = 0xdeadbeef;
	a[6] = 1; a[9] = 2; a[12] = 3; a[15] = a[16] = a[17] = -1;
	a[18] = a[19] = a[20] = -1; a[21] = 4;
	CHECK(_IOC_SIZE(DRM_IOCTL_MTK_LAYERING_RULE_V1) == 128);
	CHECK(_IOC_NR(DRM_IOCTL_MTK_LAYERING_RULE_V1) ==
	      _IOC_NR(DRM_IOCTL_MTK_LAYERING_RULE));
	CHECK(DRM_IOCTL_MTK_LAYERING_RULE_V1 != DRM_IOCTL_MTK_LAYERING_RULE);
	CHECK(!mtk_layering_rule_v1(NULL, (unsigned long)arg));
	CHECK(seen_flags == (DRM_UNLOCKED | DRM_AUTH | DRM_RENDER_ALLOW));
	CHECK(!layer_config_is_v1);
	CHECK(seen.disp_mode[0] == 1 && seen.disp_mode_idx[0] == 2);
	CHECK(seen.layer_num[0] == 3 && !seen.layer_num[3] && seen.hrt_num == 4);
	for (i = 0; i < LYE_CRTC; i++)
		CHECK(seen.gles_head[i] == -1 && seen.gles_tail[i] == -1);
	for (i = 0; i < LYE_CRTC; i++)
		CHECK(!seen.mml_cfg[i]);
	for (i = 0; i < 3; i++) {
		struct drm_mtk_layer_config *l = &seen_layers[i];
		uint32_t *u = user + i * 15;
		CHECK(l->ovl_id == 1000u * i + 7 && l->src_fmt == 1000u * i + 1);
		CHECK(l->dataspace == 1000 * i + 2 && l->dst_offset_x == 1000u * i + 3);
		CHECK(l->dst_offset_y == 1000u * i + 4 && l->dst_width == 1000u * i + 5);
		CHECK(l->dst_height == 1000u * i + 6 && l->src_offset_x == 1000u * i + 8);
		CHECK(l->src_offset_y == 1000u * i + 9 && l->src_width == 1000u * i + 10);
		CHECK(l->src_height == 1000u * i + 11 && l->clip == 1000u * i + 13);
		CHECK(l->compress == 1 && l->secure == (i & 1) && !l->buffer_alloc_id);
		CHECK(u[0] == 1000u * i + 7 && u[7] == ~0u && u[13] == 1000u * i + 13);
		CHECK(u[12] == (MTK_NO_FBDC | MTK_DISP_RSZ_LAYER));
		CHECK(u[14] == (1u | (i & 1) << 8));
	}
	CHECK(user[45] == 0xdeadbeef);
	CHECK(a[15] == 1 && a[18] == 2 && a[16] == -1 && a[21] == 5);
	CHECK(a[22] == 8 && a[23] == 7 && a[24] == 6);
	limit = (char *)&user[44];	/* lapisan ketiga terpotong */
	CHECK(copy_layers_from_user(seen_layers, user, 3) == -EFAULT || !layer_config_is_v1);
	layer_config_is_v1 = true;
	CHECK(copy_layers_from_user(seen_layers, user, 3) == -EFAULT);
	CHECK(!copy_layers_from_user(seen_layers, user, 2));
	CHECK(copy_layers_to_user(user, seen_layers, 3) == -EFAULT);
	limit = (char *)arg + 100;
	CHECK(mtk_layering_rule_v1(NULL, (unsigned long)arg) == -EFAULT);

	CHECK(mtk_plane_format_mod_supported(NULL, 0, 0));
	for (i = 0; i < 4; i++)
		CHECK(mtk_plane_format_mod_supported(NULL, 0, 0x0aULL << 56 | i));
	CHECK(!mtk_plane_format_mod_supported(NULL, 0, 0x0aULL << 56 | 4));
	CHECK(!mtk_plane_format_mod_supported(NULL, 0, 0x08ULL << 56 | 1));
	CHECK(!mtk_plane_format_mod_supported(NULL, 0, 1));
	CHECK(mtk_plane_blend_mode(&st) == DRM_MODE_BLEND_PREMULTI);
	fb.modifier = 0x0a00000000000002ULL;
	CHECK(mtk_plane_blend_mode(&st) == DRM_MODE_BLEND_COVERAGE);
	fb.modifier = 1;
	CHECK(mtk_plane_blend_mode(&st) == DRM_MODE_BLEND_COVERAGE);
	fb.modifier = 0x0a00000000000001ULL;
	st.pixel_blend_mode = DRM_MODE_BLEND_PIXEL_NONE;
	CHECK(mtk_plane_blend_mode(&st) == DRM_MODE_BLEND_PIXEL_NONE);
	st.pixel_blend_mode = DRM_MODE_BLEND_COVERAGE;
	st.fb = NULL;
	CHECK(mtk_plane_blend_mode(&st) == DRM_MODE_BLEND_COVERAGE);
	printf("lapisan: %d salah\\n", wrong);
	return !!wrong;
}
"""


def cut(text, start, end):
    """Potong kode asli dari teks start sampai sebelum teks end."""
    first = text.index(start)
    return text[first:text.index(end, first)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", type=Path, help="sumber kernel_device_modules-6.6")
    parser.add_argument("uapi", type=Path, help="hasil headers_install")
    args = parser.parse_args()
    drm = args.device / DRM
    rule, plane = ((drm / x).read_text() for x in ("mtk_layering_rule_base.c", "mtk_drm_plane.c"))
    header = (args.device / "include/uapi/drm/mediatek_drm.h").read_text()
    source = "\n".join([
        "struct drm_mtk_layering_info;" + MOCK,
        re.sub(r"\b__user\b", "", header),
        cut((drm / "mtk_drm_plane.h").read_text(), "enum MTK_FMT_MODIFIER", "enum MTK_PLANE_PROP"),
        "#include <drm/drm_fourcc.h>",
        cut((drm / "mtk_layering_rule_base.h").read_text(), "#define LYE_CRTC_V1",
            "long mtk_layering_rule_v1"),
        cut(rule, "static bool layer_config_is_v1", "static int\n_copy_layer_info_from_disp"),
        cut(rule, "static int mtk_layering_rule_ioctl_v1", "#if IS_ENABLED(CONFIG_COMPAT)"),
        cut(plane, "unsigned int mtk_plane_blend_mode", "static const struct drm_plane_funcs"),
        TEST])
    with tempfile.TemporaryDirectory() as name:
        path = Path(name) / "lapisan.c"
        path.write_text(source)
        uapi = args.uapi / "usr/include"
        subprocess.run(["clang", "-Wall", "-Werror", "-Wno-unused-value", "-Wno-unused-function",
                        "-fsanitize=undefined", "-fsanitize-trap=undefined", "-isystem", uapi,
                        "-isystem", uapi / "drm", "-o", path.with_suffix(""), path], check=True)
        return subprocess.run([path.with_suffix("")], check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
