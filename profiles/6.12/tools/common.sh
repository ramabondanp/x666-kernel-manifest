# SPDX-License-Identifier: GPL-2.0-only
# Fungsi dan lingkungan untuk semua skrip 6.12. Jalankan skrip dari ws.
die() { echo "ERROR: $*" >&2; exit 1; }
TOOLS=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
PROFILE=$(dirname "$TOOLS")
WS=$(pwd -P)
pin() { sed -n "s/^$1=//p" "$PROFILE/full.lock"; }
source "$PROFILE/profile.env"
[[ -d common && -d $TREE && -d $VENDOR_TREE ]] ||
    die "Jalankan dari direktori ws yang dibuat sync.sh"
cmp -s "$PROFILE/toolchain.lock" toolchain/toolchain.lock ||
    die "Toolchain belum sesuai, jalankan sync.sh lagi"
export TMPDIR="$(dirname "$WS")/tmp"
mkdir -p "$TMPDIR"
read -r JOBS _ < <(python3 "$TOOLS/build/resources.py") || die "Tidak dapat menentukan batas build"
export JOBS
source "$TOOLS/build/env.sh"
source "$TOOLS/build/kbuild.sh"

REPOS=("common common_" "$TREE device_" "$VENDOR_TREE vendor_")
# Patch X666 untuk AOSP common, diterapkan hanya di lab.
COMMON_PATCHES=("$PROFILE"/patches/common/*.patch)
# Commit dasar sebuah repo di lab. Di common, patch berada di atasnya.
lab_base() {
    local above=0
    [[ $2 != common ]] || above=${#COMMON_PATCHES[@]}
    git -C "$1/$2" rev-parse -q --verify "HEAD~$above"
}
verify_lab() {
    local row path prefix
    cmp -s "$PROFILE/full.lock" "$1/full.lock" || die "Lab belum sesuai full.lock, jalankan tahap source"
    for row in "${REPOS[@]}"; do
        path=${row%% *} prefix=${row#* }
        [[ $(lab_base "$1" "$path") == "$(pin "${prefix}commit")" &&
           $(git -C "$1/$path" rev-parse 'HEAD^{tree}') == "$(pin "${prefix}tree")" ]] ||
            die "Commit atau tree $path berbeda dari full.lock"
        [[ -z $(git -C "$1/$path" status --porcelain) ]] || die "Sumber berubah di $1/$path"
    done
}
# Hasil tiap tahap terikat pada pin, toolchain, konfigurasi dan skripnya.
kernel_key() {
    { cat "$PROFILE"/{toolchain.lock,kernel.config} "$TOOLS"/build/{env,kbuild,kernel}.sh
      pin common_commit; cat "${COMMON_PATCHES[@]}"; echo "$KERNEL_NAME"; } | sha256sum | cut -d' ' -f1
}
modules_key() {
    { kernel_key; pin device_commit; pin vendor_commit; echo "$OVERLAYS"
      cat "$TOOLS/build/modules.sh"; } | sha256sum | cut -d' ' -f1
}
require_kernel() {
    [[ $(cat "$1/.kernel-key" 2>/dev/null) == "$(kernel_key)" ]] ||
        die "Kernel belum sesuai pin atau konfigurasi, jalankan tahap kernel"
}
require_modules() {
    [[ $(cat "$1/.modules-key" 2>/dev/null) == "$(modules_key)" ]] ||
        die "Modul belum sesuai pin atau konfigurasi, jalankan tahap modules"
}
timed_step() {
    local name=$1 start=$SECONDS
    shift
    "$@"
    printf '[time] %s %ds\n' "$name" "$((SECONDS - start))" >&2
}
