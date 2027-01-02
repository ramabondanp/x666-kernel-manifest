#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun kernel, modul dan boot image 6.12 untuk X666, lalu audit. Jalankan dari ws.
set -euo pipefail
usage() {
    cat <<'EOF'
Pemakaian: build.sh [tahap] [OUT]
Tanpa tahap, semuanya dijalankan berurutan. OUT bawaan ../out-6.12.
  source    siapkan salinan sumber sesuai full.lock
  kernel    bangun kernel dan modul GKI
  modules   bangun modul device dan vendor
  image     pilih modul dan kemas boot image
  audit     periksa simbol, CRC dan isi boot image
Tahap image memerlukan STOCK_BOOT dan STOCK_DTBO dari dump firmware X666.
Hanya image -ksu yang dikemas. IMAGES="ksu polos probe ram recovery" menambah
image tanpa KernelSU dan image uji.
EOF
}
start=$SECONDS
stage=all
case "${1:-}" in
    -h|--help) usage; exit 0 ;;
    source|kernel|modules|image|audit) stage=$1; shift ;;
esac
[[ $# -le 1 && ${1:-} != -* ]] || { usage >&2; exit 2; }
source "$(dirname "$0")/tools/common.sh"
if [[ $stage == all || $stage == image ]]; then
    [[ -f ${STOCK_BOOT:-} && -f ${STOCK_DTBO:-} ]] ||
        die "Isi STOCK_BOOT dan STOCK_DTBO dengan boot.img dan dtbo.img stock X666"
fi
out=$(realpath -m -- "${1:-../out-$KVER}")
[[ $out != / && $out != "$WS" && $out != "$WS/"* && $WS != "$out/"* ]] ||
    die "Pisahkan output dari workspace"
mkdir -p "$out"
exec 5<"$out"
flock -n 5 || die "Output sedang digunakan"
run() {
    [[ $stage != all && $stage != "$1" ]] || timed_step "$@"
}
run source "$TOOLS/build/source.sh" "$out/lab"
run kernel "$TOOLS/build/kernel.sh" "$out/lab"
run modules "$TOOLS/build/modules.sh" "$out/lab"
run image "$TOOLS/image/image.sh" "$out/lab" "$out/image"
run audit python3 -B "$TOOLS/verify/audit.py" "$out/lab" "$out/image"
run audit python3 -B "$TOOLS/verify/lapisan.py" "$out/lab/kernel_device_modules-6.12" "$out/image/uapi"
run audit python3 -B "$TOOLS/verify/pemasok.py" "$out/image/dt/x666-merged.dtb" \
    "$out/lab/kernel/arch/arm64/boot/Image" "$out/image/modules/x666"
echo "[time] total $((SECONDS - start))s" >&2
