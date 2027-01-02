#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun driver layar, sentuh dan eMMC tiruan QEMU untuk kernel HP yang sama.
# Modul ini hanya untuk VM dan tidak pernah dikemas ke image HP.
# HSQ=y menyalakan antrean perintah perangkat lunak. Jalurnya di kernel sama
# dengan CQE di HP sampai operasi cqe_request.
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
if [[ ${HSQ:-n} == y ]]; then
    cp "$src"/mmc/host/mmc_hsq.[ch] "$out"
    sed -i '/^EXPORT_SYMBOL/d; /^MODULE_/d' "$out/mmc_hsq.c"
    python3 - "$out/sdhci-pci-core.c" <<'EOF'
import sys
path = sys.argv[1]
text = open(path).read()
for old, new in (
        ("static const struct sdhci_ops sdhci_pci_ops = {", """#include "mmc_hsq.h"
static void hsq_done(struct sdhci_host *host, struct mmc_request *mrq)
{
	if (!mmc_hsq_finalize_request(host->mmc, mrq))
		mmc_request_done(host->mmc, mrq);
}

static const struct sdhci_ops sdhci_pci_ops = {
	.request_done = hsq_done,"""),
        ("		ret = sdhci_add_host(host);\n", """{
		struct mmc_hsq *hsq = devm_kzalloc(&pdev->dev, sizeof(*hsq), GFP_KERNEL);

		ret = hsq ? mmc_hsq_init(hsq, host->mmc) : -ENOMEM;
		if (!ret)
			ret = sdhci_add_host(host);
		}
""")):
    if text.count(old) != 1:
        sys.exit("sdhci-pci-core.c berubah")
    text = text.replace(old, new)
open(path, "w").write(text)
EOF
fi
cat > "$out/Makefile" <<'EOF'
obj-m := gpu/ virtio_input.o virtio_dma_buf.o sdhci-pci.o
sdhci-pci-y := sdhci-pci-core.o sdhci-pci-o2micro.o sdhci-pci-arasan.o \
	sdhci-pci-dwc-mshc.o sdhci-pci-gli.o cqhci-core.o cqhci-crypto.o
EOF
[[ ${HSQ:-n} != y ]] || echo 'sdhci-pci-y += mmc_hsq.o' >> "$out/Makefile"
echo "ccflags-y += -DCONFIG_DRM_VIRTIO_GPU_KMS" >> "$out/gpu/Makefile"
kmake "$LAB/kernel" -s M="$out" CONFIG_DRM_VIRTIO_GPU=m modules
cp "$LAB"/kernel/drivers/virtio/virtio_pci{,_legacy_dev,_modern_dev}.ko "$out/gpu/virtio-gpu.ko" "$out"
