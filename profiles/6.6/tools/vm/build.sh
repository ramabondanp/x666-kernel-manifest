#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun kernel uji untuk QEMU dari sumber yang sama dengan kernel HP.
set -euo pipefail
source "$(dirname "$0")/../common.sh"
[[ $# -ge 1 ]] || die "Pemakaian: vm/build.sh LAB [fragmen.config ...]"
LAB=$(realpath "$1")
shift
verify_lab "$LAB"
out=$LAB/vm
mkdir -p "$out"
echo "$KERNEL_NAME-vm" | update "$out/localversion"
cat "$LAB/common/arch/arm64/configs/gki_defconfig" "$PROFILE/kernel.config" \
    "$(dirname "$0")/vm.config" "$@" | configure "$out"
kmake "$out" Image
echo "$out/arch/arm64/boot/Image"
