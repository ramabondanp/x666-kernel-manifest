#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Kemas boot image dari kernel, modul dan DTB build ini.
set -euo pipefail
source "$(dirname "$0")/../common.sh"
[[ $# == 2 ]] || die "Pemakaian: image.sh LAB OUTDIR"
LAB=$(realpath "$1") out=$(realpath -m "$2")
here=$TOOLS/image
exec 8>>"$LAB/.full.lock"
flock 8
verify_lab "$LAB"
require_kernel "$LAB"
require_modules "$LAB"
mkdir -p "$out"
rm -f "$out"/boot-*.img
release=$(cat "$LAB/kernel/include/config/kernel.release")

python3 -B "$here/dtbo.py" "$STOCK_DTBO" "$out/stock.dtbo"
DTC=$LAB/kernel/scripts/dtc/dtc "$TOOLS/build/dt.sh" "$LAB/common" "$LAB/$TREE" \
    "$out/dt" "$out/stock.dtbo"
python3 -B "$TOOLS/verify/charger.py" "$STOCK_BOOT" "$out/stock.dtbo" "$out/dt/x666-merged.dtb"

kmake "$out/uapi" -s INSTALL_HDR_PATH="$out/uapi/usr" headers_install
# Pakai: nolibc SUMBER HASIL [OPSI]
nolibc() {
    clang --target=aarch64-linux-gnu -nostdlib -nostdinc -static -fuse-ld=lld -Wl,-s \
        -Os -Wall -Wextra -Werror -Wno-unknown-attributes -fomit-frame-pointer \
        -fno-stack-protector -fno-asynchronous-unwind-tables \
        -isystem "$(clang -print-resource-dir)/include" -isystem "$out/uapi/usr/include" \
        -include "$LAB/common/tools/include/nolibc/nolibc.h" -o "$2" "$1" "${@:3}"
}
nolibc "$here/modinit.c" "$out/init"
nolibc "$TOOLS/vm/end.c" "$out/vm-end"
nolibc "$TOOLS/vm/uji-ram.c" "$out/vm-ram"
nolibc "$TOOLS/vm/uji-hal.c" "$out/vm-hal"
nolibc "$TOOLS/vm/uji-codec.c" "$out/vm-codec" -isystem "$TOOLS/vm/codec"
nolibc "$TOOLS/vm/uji-camera.c" "$out/vm-camera"
nolibc "$TOOLS/vm/uji-baterai.c" "$out/vm-baterai"
nolibc "$TOOLS/vm/uji-baterai.c" "$out/vm-baterai-tanpa" -DTANPA_DAEMON
nolibc "$here/uji-gpu.c" "$out/uji-gpu"
nolibc "$here/uji-kunci.c" "$out/uji-kunci"

python3 -B "$here/select.py" "$LAB" "$out/dt/x666-merged.dtb" "$PROFILE/devices" "$out/modules"
"$here/kernelsu.sh" "$LAB" "$out/ksu"
pack() {
    python3 -B "$here/pack.py" "$STOCK_BOOT" "$LAB/kernel/arch/arm64/boot/Image.gz" \
        "$out/dt/x666.dtb" "$out/init" "$out/modules/x666" "$out/boot-x666-$KVER$1.img" \
        --release "$release" "${@:2}"
}
ksu=(--kernelsu "$out/ksu/kernelsu.ko")
jobs=()
for image in ${IMAGES:-ksu}; do
    case $image in
        ksu) args=(-ksu "${ksu[@]}") ;;
        polos) args=("") ;;
        probe) args=(-ksu-probe "${ksu[@]}" --probe) ;;
        ram)
            "$here/ram/build.sh" "$LAB" "$out/ram"
            args=(-ksu-ram "${ksu[@]}" --ram "$out/ram/x666_ram.ko")
            ;;
        recovery) # Firmware sentuh diambil dari vendor stock.
            [[ -f ${STOCK_TOUCH_FW:-} ]] || die "Image recovery memerlukan STOCK_TOUCH_FW"
            args=(-recovery --recovery "$STOCK_TOUCH_FW" "$out/uji-gpu" "$out/uji-kunci")
            ;;
        *) die "Image tidak dikenal: $image" ;;
    esac
    pack "${args[@]}" & jobs+=($!)
done
for job in "${jobs[@]}"; do wait "$job"; done
