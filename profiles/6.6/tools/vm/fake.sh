#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun modul tiruan untuk uji VM dengan header dan konfigurasi modul HP.
set -euo pipefail
source "$(dirname "$0")/../common.sh"
[[ $# == 2 ]] || die "Pemakaian: vm/fake.sh LAB OUTDIR"
LAB=$(realpath "$1") out=$(realpath -m "$2")
verify_lab "$LAB"
require_kernel "$LAB"
device=$LAB/$TREE
export KCONFIG_EXT_PREFIX=$device/ OUT_DIR=$LAB/obj/mgk MTK_PLATFORM=mt6833
export DEVICE_MODULES_REL_DIR=../$TREE
export DEVICE_MODULES_PATH='$(srctree)/$(DEVICE_MODULES_REL_DIR)'
rm -rf "$out"
mkdir -p "$out"
cp "$(dirname "$0")"/{typec,gpu,codec,camera,battery,touch}/*_vm.c "$out"
# Salinan driver TEE yang memanggil TEE tiruan, bukan instruksi SMC.
cp -r "$device/drivers/tee/gud/500/MobiCoreDriver" "$out/tee"
cp "$(dirname "$0")"/tee/* "$out/tee"
cat >> "$out/tee/Makefile" <<'EOF'
mcDrvModule-y += tee_vm.o
ccflags-y += -include $(src)/smc_vm.h
EOF
cat > "$out/Makefile" <<EOF
obj-m := charger_vm.o typec_vm.o regulator_vm.o gpu_vm.o codec_vm.o late_vm.o camera_vm.o battery_vm.o touch_vm.o tee/
ccflags-y += -I$device/include -I$device/include/uapi -I$device/drivers/power/supply
ccflags-y += -I$device/drivers/misc/mediatek/typec/tcpc -Wno-unused-function
# Header PMIC di common lebih tua dan akan terpilih lebih dulu.
CFLAGS_battery_vm.o := -include $device/include/linux/mfd/mt6359p/registers.h
CFLAGS_touch_vm.o := -I${TOUCH_SRC:-$device/drivers/input/touchscreen/omnivision_tcm} -I$device/drivers/gpu/drm/panel/include
ccflags-y += -I$device/drivers/pinctrl/mediatek
ccflags-y += -I$device/drivers/gpu/mediatek/gpufreq/v2_legacy/include
EOF
kmake "$LAB/obj/mgk" -s M="$out" KERNELRELEASE="$(cat "$LAB/kernel/include/config/kernel.release")" \
    KBUILD_EXTRA_SYMBOLS="$LAB/obj/$TREE/Module.symvers" modules
