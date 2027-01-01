#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Bangun DTB X666. DTBO stock diberikan hanya untuk memeriksa penggabungan.
set -euo pipefail
[[ $# == 3 || $# == 4 ]] || { echo "Pemakaian: dt.sh COMMON DEVICE OUTDIR [DTBO_STOCK]" >&2; exit 1; }
common=$1 device=$2 out=$3 dtbo=${4:-}
dts=arch/arm64/boot/dts
mkdir -p "$out"
cpp -nostdinc -undef -D__DTS__ -x assembler-with-cpp -I"$device/include" -I"$common/include" \
    -I"$device/$dts" -I"$common/$dts" "$device/$dts/mediatek/x666.dts" > "$out/x666.dts.pp"
"${DTC:-dtc}" -q -@ -I dts -O dtb -o "$out/x666.dtb.new" "$out/x666.dts.pp"
# Arahkan fragmen stock yang memakai binding 4.19 ke node penampung. Setiap
# tujuan overlay memerlukan phandle sendiri.
next=$((0x7000))
for node in $(fdtget -l "$out/x666.dtb.new" /stock-overlay); do
    fdtput -t s "$out/x666.dtb.new" /__symbols__ "$node" "/stock-overlay/$node"
    fdtget "$out/x666.dtb.new" "/stock-overlay/$node" phandle >/dev/null 2>&1 ||
        fdtput -t x "$out/x666.dtb.new" "/stock-overlay/$node" phandle "$(printf %x "$next")"
    next=$((next + 1))
done
mv "$out/x666.dtb.new" "$out/x666.dtb"
if [[ -n $dtbo ]]; then
    fdtoverlay -i "$out/x666.dtb" -o "$out/x666-merged.dtb" "$dtbo"
    echo "DTBO stock dapat digabung"
fi
stat -c '%n %s bita' "$out/x666.dtb"
