#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun kernel untuk HP: build.sh KERNEL OUT [ksu]
# Config berasal dari x666_defconfig di source kernel.
# "ksu" memakai salinan dari tools/kernelsu/apply.sh sebagai KERNEL.
# OUT dibuat baru supaya config lama tidak ikut terpakai.
# Clang r383902 dan LD_LIBRARY_PATH-nya harus sudah ada di lingkungan.
set -euo pipefail

kernel=$(realpath "$1")
out=$(realpath -m "$2")

if [ -e "$out" ]; then
	echo "$out sudah ada" >&2
	exit 1
fi
if [ -n "$(git -C "$kernel" status --porcelain)" ]; then
	echo "Source kernel belum bersih" >&2
	exit 1
fi

export KBUILD_BUILD_USER=ramabondanp KBUILD_BUILD_HOST=build-host
KBUILD_BUILD_TIMESTAMP=$(TZ=Asia/Jakarta git -C "$kernel" log -1 --format=%cd --date=iso-local)
export KBUILD_BUILD_TIMESTAMP

# LOCALVERSION kosong mencegah tambahan "+" pada nama rilis.
run() {
	make -C "$kernel" O="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
		LLVM=1 LLVM_IAS=1 CC=clang LD=ld.lld AR=llvm-ar NM=llvm-nm \
		OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump \
		READELF=llvm-readelf OBJSIZE=llvm-size STRIP=llvm-strip \
		HOSTCC=gcc HOSTCXX=g++ PYTHON=python3 \
		LOCALVERSION= "$@"
}

mkdir -p "$out"
run -s x666_defconfig
if [ "${3:-}" = ksu ]; then
	fragment=$(dirname "$(realpath "$0")")/kernelsu/ksu.config
	cat "$fragment" >> "$out/.config"
	run -s olddefconfig
	while read -r line; do
		case "$line" in
		CONFIG_*) grep -qxF "$line" "$out/.config" ||
			{ echo "Opsi hilang: $line" >&2; exit 1; } ;;
		esac
	done < "$fragment"
fi
# KernelSU memakai flask.h yang baru dibuat saat SELinux dibangun.
[ "${3:-}" != ksu ] || run -s -j"$(nproc)" security/selinux/
run -j"$(nproc)" Image.gz modules
