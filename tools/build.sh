#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun kernel untuk HP: build.sh KERNEL IKCONFIG_STOCK OUT
# OUT dibuat baru supaya config lama tidak ikut terpakai.
# Clang r383902 dan LD_LIBRARY_PATH-nya harus sudah ada di lingkungan.
set -euo pipefail

kernel=$(realpath "$1")
stock=$(realpath "$2")
out=$(realpath -m "$3")

want=b4170a9fde1d8b25d519d8f64bec84314a5be4de0c1b9325f8aee89f1f2383f7
if [ "$(sha256sum "$stock" | cut -d' ' -f1)" != "$want" ]; then
	echo "ikconfig bukan versi acuan" >&2
	exit 1
fi
if [ -e "$out" ]; then
	echo "$out sudah ada" >&2
	exit 1
fi
if [ -n "$(git -C "$kernel" status --porcelain)" ]; then
	echo "Source kernel belum bersih" >&2
	exit 1
fi

export KBUILD_BUILD_USER=x666 KBUILD_BUILD_HOST=x666
KBUILD_BUILD_TIMESTAMP=$(git -C "$kernel" log -1 --format=%cd --date=iso-local)
export KBUILD_BUILD_TIMESTAMP

run() {
	make -C "$kernel" O="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
		LLVM=1 LLVM_IAS=1 CC=clang LD=ld.lld AR=llvm-ar NM=llvm-nm \
		OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump \
		READELF=llvm-readelf OBJSIZE=llvm-size STRIP=llvm-strip \
		HOSTCC=gcc HOSTCXX=g++ PYTHON=python3 \
		LOCALVERSION=-x666-rama982 "$@"
}

mkdir -p "$out"
# Sensor kamera belum diport. Panel memakai driver DRM, bukan daftar LCM.
sed -E 's/^(CONFIG_CUSTOM_KERNEL_(IMGSENSOR|LCM))=.*/\1=""/' \
	"$stock" > "$out/.config"
run -s olddefconfig
run -s low_current_charging.config
run -j"$(nproc)" Image.gz modules
