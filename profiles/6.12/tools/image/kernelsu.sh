#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun kernelsu.ko untuk kernel di LAB, diadaptasi dari profil 7.3 X6871.
# KSU_DEBUG=y mengizinkan su untuk shell tanpa manager. Hanya untuk uji VM.
set -euo pipefail
source "$(dirname "$0")/../common.sh"
[[ $# == 2 ]] || die "Pemakaian: kernelsu.sh LAB OUTDIR"
LAB=$(realpath "$1") out=$(realpath -m "$2")
kernel=$LAB/kernel commit=$(pin ksu_commit)
repo=$(dirname "$LAB")/kernelsu.git
key=$({ kernel_key; echo "$commit ${KSU_DEBUG:-n}"; cat "$0" "$PROFILE"/patches/kernelsu/*.patch; } | sha256sum)
[[ ! -f $out/kernelsu.ko || $(cat "$out/.key" 2>/dev/null) != "$key" ]] || exit 0
mkdir -p "$out"
rm -rf "$out"/{.key,kernelsu.ko,source}

# Versi KernelSU dihitung dari riwayat git, jadi klonnya harus lengkap.
if [[ ! -d $repo ]]; then
    git clone -q --bare "$(pin ksu_url)" "$repo.new"
    mv -T "$repo.new" "$repo"
fi
git --git-dir="$repo" cat-file -e "$commit^{commit}" 2>/dev/null ||
    git --git-dir="$repo" fetch -q origin "$commit"
git clone -q --local --no-checkout "$repo" "$out/source"
git -C "$out/source" checkout -q --detach "$commit"
git -C "$out/source" apply "$PROFILE"/patches/kernelsu/*.patch
source=$out/source/kernel

# Modul ini memakai simbol yang tidak diekspor. modpost hanya memberi peringatan,
# lalu setiap simbol dicari di vmlinux. CRC simbol yang diekspor tetap dicatat.
cat > "$out/modpost" <<SH
#!/bin/sh
exec "$kernel/scripts/mod/modpost" -w "\$@"
SH
chmod +x "$out/modpost"
stamp=$(git -C "$LAB/common" log -1 --format=%cd HEAD)
KBUILD_BUILD_TIMESTAMP=$stamp KCFLAGS="$KCFLAGS -ffile-prefix-map=$out/source/=" \
    make -C "$LAB/common" O="$kernel" -j"$JOBS" "${TOOL_ARGS[@]}" \
    -s M="$source" MODPOST="$out/modpost" CONFIG_KSU=m CONFIG_KSU_DEBUG="${KSU_DEBUG:-n}" modules
llvm-strip --strip-debug -o "$out/kernelsu.ko.new" "$source/kernelsu.ko"
missing=$(comm -23 <(llvm-nm -u "$out/kernelsu.ko.new" | awk '{print $2}' | sort -u) \
    <(awk '{sub(/(\$|\.llvm\.).*/, "", $3); print $3}' "$kernel/System.map" | sort -u))
[[ -z $missing ]] || die "Simbol tidak ada di kernel: $missing"
mv "$out/kernelsu.ko.new" "$out/kernelsu.ko"
echo "$key" > "$out/.key"
