#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Siapkan tiga repo sumber terkunci dan toolchain. Aman dijalankan ulang.
set -euo pipefail
profile=$(cd "$(dirname "$0")" && pwd -P)
[[ $# == 1 && $1 != -* ]] || { echo "Pemakaian: sync.sh DIREKTORI" >&2; exit 2; }
for tool in git python3 curl xz make cmake cc bc bison flex openssl lz4 zstd cpio depmod \
        dtc fdtget fdtput fdtoverlay cpp; do
    command -v "$tool" >/dev/null || { echo "$tool belum terpasang" >&2; exit 1; }
done
pin() { sed -n "s/^$1=//p" "$profile/full.lock"; }
mkdir -p "$1/ws" "$1/tmp"
cd "$1/ws"
export TMPDIR="$(dirname "$PWD")/tmp"

# Checkout yang kotor atau berada di cabang dibiarkan. Builder mengambil pin
# dari objek Git di sini, bukan dari berkas checkout.
checkout() {
    local path=$1 url commit
    url=$(pin "$2_url") commit=$(pin "$2_commit")
    [[ -e $path/.git ]] || git init -q "$path"
    if ! git -C "$path" cat-file -e "$commit^{commit}" 2>/dev/null; then
        [[ -n $url ]] || { echo "Commit ${commit:0:12} untuk $path belum dipublikasikan" >&2; exit 1; }
        echo "Mengambil $path ${commit:0:12}"
        git -C "$path" fetch -q --no-tags --depth=1 "$url" "$commit"
    fi
    if git -C "$path" rev-parse -q --verify HEAD >/dev/null &&
       { git -C "$path" symbolic-ref -q HEAD >/dev/null ||
         [[ -n $(git -C "$path" status --porcelain) ]]; }; then
        echo "$path memakai cabang atau perubahan lokal, checkout dibiarkan"
        return
    fi
    git -C "$path" checkout -q --detach "$commit"
}
checkout common common
checkout kernel_device_modules-6.12 device
checkout vendor/mediatek/kernel_modules vendor
"$profile/tools/build/toolchain.sh" "$PWD/toolchain"
echo "Workspace siap. Jalankan dari $PWD:"
echo "  $profile/build.sh"
