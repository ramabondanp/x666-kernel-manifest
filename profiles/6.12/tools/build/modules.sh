#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun modul MTK dari common serta modul device dan vendor X666.
# Nama tahap berikutnya dapat diberikan untuk mengulang sebagian: config, in-tree, device, vendor.
set -euo pipefail
source "$(dirname "$0")/../common.sh"
[[ $# -ge 1 ]] || die "Pemakaian: modules.sh LAB [BAGIAN...]"
LAB=$(realpath "$1")
shift
parts=("$@")
(( ${#parts[@]} )) || parts=(config in-tree device vendor)
exec 8>>"$LAB/.full.lock"
flock 8
verify_lab "$LAB"
require_kernel "$LAB"
rm -f "$LAB/.modules-key"
# Kbuild menulis objek M=../DIR ke OUT/../DIR, jadi OUT berada satu tingkat di
# bawah obj agar objek tidak masuk ke salinan sumber.
obj=$LAB/obj
mgk=$obj/mgk
device=$LAB/$TREE
release=$(cat "$LAB/kernel/include/config/kernel.release")
mkdir -p "$mgk"

# Nilai yang dibaca Makefile MediaTek. X666 memakai combo MT6631.
export KCONFIG_EXT_PREFIX=$device/ OUT_DIR=$mgk
export DEVICE_MODULES_REL_DIR=../$TREE
export DEVICE_MODULES_PATH='$(srctree)/$(DEVICE_MODULES_REL_DIR)'
export DEVCIE_MODULES_INCLUDE='-I$(DEVICE_MODULES_PATH)/include'
export MTK_PLATFORM=mt6833 TARGET_BUILD_VARIANT=user MTK_CONSYS_ADIE=MT6631

mgk_make() { kmake "$mgk" KERNELRELEASE="$release" "$@"; }
# Sejak 6.12 modul luar tree dengan O= hanya menemukan skrip common lewat VPATH
out_make() { mgk_make VPATH="$LAB/common" "$@"; }
ext_make() {
    local path=$1
    shift
    mkdir -p "$obj/mgk/../$path"
    out_make M="../$path" KBUILD_EXTRA_SYMBOLS="$(printf "$obj/%s/Module.symvers " "${symbols[@]}")" "$@" modules
    cat "$obj/$path/modules.order" >> "$obj/vendor.order.new" 2>/dev/null || true
}
config() {
    local name
    cp -u "$device/certs/mtk_signing_key.pem" "$mgk/"
    update "$mgk/localversion" < "$LAB/kernel/localversion"
    {
        cat "$LAB/common/arch/arm64/configs/gki_defconfig" \
            "$device/arch/arm64/configs/mgk_64_k612_defconfig"
        for name in $OVERLAYS; do cat "$device/kernel/configs/$name"; done
        cat "$PROFILE/kernel.config"
        echo 'CONFIG_MODULE_SIG_KEY="mtk_signing_key.pem"'
        # Nama simbol Rust ikut konfigurasi. Modul Rust hanya dibangun di tahap kernel.
        echo CONFIG_ANDROID_BINDER_IPC_RUST=n
    } | configure "$mgk"
    grep -qx CONFIG_PINCTRL_MT6833=m "$mgk/.config" || die "Overlay MT6833 tidak terpasang"
    # Build modul luar tree tidak memperbarui auto.conf sendiri
    mgk_make modules_prepare
}
in_tree() {
    mgk_make modules_prepare
    ln -sfn "$LAB/kernel/vmlinux" "$mgk/vmlinux"
    mgk_make KBUILD_MIXED_TREE="$LAB/kernel" modules
    cat "$LAB/kernel/vmlinux.symvers" "$mgk/modules-only.symvers" | update "$mgk/Module.symvers"
}
device_modules() {
    out_make M="../$TREE" modules
}
vendor_modules() {
    local con=$VENDOR_TREE/connectivity
    : > "$obj/vendor.order.new"
    symbols=("$TREE")
    ext_make "$VENDOR_TREE/gpu" BUILD_RULE=OOT CONFIG_MALI_MEMORY_GROUP_MANAGER=y \
        CONFIG_MALI_PROTECTED_MEMORY_ALLOCATOR=y CONFIG_DMA_SHARED_BUFFER_TEST_EXPORTER=n
    ext_make "$con/common"
    symbols+=("$con/common")
    ext_make "$con/bt/mt66xx/wmt" BT_PLATFORM=connac1x
    ext_make "$con/gps/gps_stp"
    ext_make "$con/fmradio/Build/mt6631"
    ext_make "$con/wlan/adaptor/build/connac1x"
    symbols+=("$con/wlan/adaptor/build/connac1x")
    ext_make "$con/wlan/core/gen4m" MODULE_NAME=wlan_drv_gen4m_6833 SEGMENT=SP
    mv "$obj/vendor.order.new" "$obj/vendor.order"
}
for part in "${parts[@]}"; do
    case $part in
        config) timed_step modules.config config ;;
        in-tree) timed_step modules.in-tree in_tree ;;
        device) timed_step modules.device device_modules ;;
        vendor) timed_step modules.vendor vendor_modules ;;
        *) die "Bagian tidak dikenal: $part" ;;
    esac
done
[[ " ${parts[*]} " != *" vendor "* ]] || modules_key > "$LAB/.modules-key"
