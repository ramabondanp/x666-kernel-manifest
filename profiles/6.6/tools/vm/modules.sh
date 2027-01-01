#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun driver layar, sentuh dan eMMC tiruan QEMU untuk kernel HP yang sama.
# Modul ini hanya untuk VM dan tidak pernah dikemas ke image HP.
set -euo pipefail
source "$(dirname "$0")/../common.sh"
[[ $# == 2 ]] || die "Pemakaian: vm/modules.sh LAB OUTDIR"
LAB=$(realpath "$1") out=$(realpath -m "$2")
verify_lab "$LAB"
require_kernel "$LAB"
src=$LAB/common/drivers
rm -rf "$out"
mkdir -p "$out/gpu"
cp "$src"/gpu/drm/virtio/* "$out/gpu"
cp "$src"/virtio/virtio_{input,dma_buf}.c "$src"/mmc/host/{sdhci-pci*,sdhci.h,sdhci-cqhci.h,cqhci*} "$out"
# cqhci ditanam supaya tidak berbenturan dengan modul MediaTek bernama sama.
sed -i '/^EXPORT_SYMBOL/d' "$out"/{cqhci,sdhci}-*.c
cat > "$out/Makefile" <<'EOF'
obj-m := gpu/ virtio_input.o virtio_dma_buf.o sdhci-pci.o
sdhci-pci-y := sdhci-pci-core.o sdhci-pci-o2micro.o sdhci-pci-arasan.o \
	sdhci-pci-dwc-mshc.o sdhci-pci-gli.o cqhci-core.o cqhci-crypto.o
EOF
echo "ccflags-y += -DCONFIG_DRM_VIRTIO_GPU_KMS" >> "$out/gpu/Makefile"
kmake "$LAB/kernel" -s M="$out" CONFIG_DRM_VIRTIO_GPU=m modules
cp "$LAB"/kernel/drivers/virtio/virtio_pci{,_legacy_dev,_modern_dev}.ko "$out/gpu/virtio-gpu.ko" "$out"
