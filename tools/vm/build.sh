#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun Image untuk VM: build.sh KERNEL OUT [debug|ksu|lto|mmc]...
# Clang r383902 dan LD_LIBRARY_PATH-nya harus sudah ada di lingkungan.
set -euo pipefail

kernel=$(realpath "$1")
out=$(realpath -m "$2")
here=$(dirname "$(realpath "$0")")
fragments=("$here/vm.config")
for name in "${@:3}"; do
	fragments+=("$here/$name.config")
done

run() {
	make -C "$kernel" O="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
		LLVM=1 LLVM_IAS=1 CC=clang LD=ld.lld AR=llvm-ar NM=llvm-nm \
		OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump \
		READELF=llvm-readelf STRIP=llvm-strip \
		HOSTCC=gcc HOSTCXX=g++ PYTHON=python3 "$@"
}

mkdir -p "$out"
run -s defconfig
cat "${fragments[@]}" >> "$out/.config"
run -s olddefconfig

missing=0
while read -r line; do
	case "$line" in
	CONFIG_*) grep -qxF "$line" "$out/.config" ||
		{ echo "Opsi hilang: $line" >&2; missing=1; } ;;
	esac
done < <(cat "${fragments[@]}")
[ "$missing" = 0 ]

# KernelSU memakai flask.h yang baru dibuat saat SELinux dibangun.
[[ " ${*:3} " != *" ksu "* ]] || run -s -j"$(nproc)" security/selinux/
run -j"$(nproc)" Image
