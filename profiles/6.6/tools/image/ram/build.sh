#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun x666_ram.ko, penahan tulisan eMMC untuk image uji Android.
set -euo pipefail
source "$(dirname "$0")/../../common.sh"
[[ $# == 2 ]] || die "Pemakaian: ram/build.sh LAB OUTDIR"
LAB=$(realpath "$1") out=$(realpath -m "$2")
mkdir -p "$out"
cp "$(dirname "$0")"/{x666_ram.c,guard.h} "$out"
cat > "$out/Makefile" <<'EOF'
obj-m := x666_ram.o
ccflags-y += -I$(srctree)/drivers/mmc/core
EOF
kmake "$LAB/kernel" -s M="$out" modules
