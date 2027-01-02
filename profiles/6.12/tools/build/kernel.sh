#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun kernel dan modul GKI dari common.
set -euo pipefail
source "$(dirname "$0")/../common.sh"
[[ $# == 1 ]] || die "Pemakaian: kernel.sh LAB"
LAB=$(realpath "$1")
exec 8>>"$LAB/.full.lock"
flock 8
verify_lab "$LAB"
key=$(kernel_key)
if [[ $(cat "$LAB/.kernel-key" 2>/dev/null) == "$key" ]]; then
    echo "Kernel sudah sesuai pin dan toolchain"
    exit 0
fi
rm -f "$LAB/.kernel-key" "$LAB/.modules-key"
out=$LAB/kernel
mkdir -p "$out"
echo "$KERNEL_NAME" | update "$out/localversion"
cat "$LAB/common/arch/arm64/configs/gki_defconfig" "$PROFILE/kernel.config" | configure "$out"
python3 -B "$TOOLS/verify/opsi.py" "$out/.config" "$out/.config.in"
kmake "$out" Image Image.gz modules
awk -F '\t' '$3 == "vmlinux"' "$out/Module.symvers" | update "$out/vmlinux.symvers"
echo "$key" > "$LAB/.kernel-key"
