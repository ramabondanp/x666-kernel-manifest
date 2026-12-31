#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Siapkan salinan kernel dengan KernelSU: apply.sh KERNEL KERNELSU SALINAN
# KERNELSU adalah checkout fork dengan port 4.19. Kedua checkout asal tidak
# diubah.
set -euo pipefail

kernel=$(realpath "$1")
ksu=$(realpath "$2")
copy=$(realpath -m "$3")
dir=$copy/drivers/kernelsu

for repo in "$kernel" "$ksu"; do
	[ -z "$(git -C "$repo" status --porcelain)" ] ||
		{ echo "$repo belum bersih" >&2; exit 1; }
done
# Nomor versi KernelSU dihitung dari jumlah commit.
[ "$(git -C "$ksu" rev-parse --is-shallow-repository)" = false ] ||
	{ echo "Riwayat KernelSU tidak lengkap" >&2; exit 1; }
[ -e "$ksu/kernel/include/legacy.h" ] ||
	{ echo "KernelSU belum memuat port 4.19" >&2; exit 1; }
[ ! -e "$copy" ] || { echo "$copy sudah ada" >&2; exit 1; }

count=$(git -C "$ksu" rev-list --count HEAD)
commit=$(git -C "$ksu" rev-parse HEAD)

git clone -q --shared "$kernel" "$copy"
# include/uapi di fork adalah symlink ke luar direktori kernel.
git -C "$ksu" archive HEAD:kernel |
	tar -x --exclude=include/uapi --one-top-level="$dir"
git -C "$ksu" archive HEAD:uapi | tar -x --one-top-level="$dir/include/uapi"
sed -i "1i KSU_GIT_VERSION := $count\n" "$dir/Kbuild"

cd "$copy"
printf 'obj-$(CONFIG_KSU)\t\t+= kernelsu/\n' >> drivers/Makefile
sed -i '$i source "drivers/kernelsu/Kconfig"\n' drivers/Kconfig
grep -q kernelsu/Kconfig drivers/Kconfig
git add -A
# Identitas tetap supaya jalan tanpa config git. Tanggal mengikuti kernel
# karena build.sh memakainya sebagai waktu build.
date=$(git log -1 --format=%cI)
GIT_AUTHOR_DATE=$date GIT_COMMITTER_DATE=$date \
	git -c user.name=build -c user.email=build@localhost \
	commit -q -m "drivers: add KernelSU $commit"
