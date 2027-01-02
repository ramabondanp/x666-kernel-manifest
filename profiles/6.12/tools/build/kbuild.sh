# SPDX-License-Identifier: GPL-2.0-only
# Fungsi Kbuild untuk semua tahap, diadaptasi dari profil 7.3 X6871.
[[ $(TZ=Asia/Jakarta date +%Z) == WIB ]] || die "Zona Asia/Jakarta tidak ada. Pasang tzdata"

# Pakai: kmake OUT [argumen make]. Waktu build berasal dari commit common.
# Git disembunyikan karena versi berasal dari berkas localversion.
kmake() {
    local out=$1 stamp
    shift
    stamp=$(TZ=Asia/Jakarta git -C "$LAB/common" log -1 --format=%cd \
        --date='format-local:%Y-%m-%d %H:%M:%S +0700' HEAD)
    KBUILD_BUILD_TIMESTAMP="$stamp" KCFLAGS="$KCFLAGS -ffile-prefix-map=$LAB/=" \
        env GIT_DIR=/nonexistent make -C "$LAB/common" O="$out" -j"$JOBS" "${TOOL_ARGS[@]}" "$@"
}

# Gabungkan fragmen dari stdin. Pertahankan waktu .config bila masukannya sama.
# Toolchain ikut dicatat karena Kconfig mematikan opsi yang alatnya tidak ada.
configure() {
    local out=$1
    shift
    { sha256sum < "$PROFILE/toolchain.lock" | sed 's/^/# toolchain /'; cat; } > "$out/.config.new"
    if ! cmp -s "$out/.config.new" "$out/.config.in" || [[ ! -f $out/.config ]]; then
        cp "$out/.config.new" "$out/.config"
        cp "$out/.config.new" "$out/.config.in"
    fi
    rm "$out/.config.new"
    kmake "$out" -s olddefconfig "$@"
}

# Tulis stdin ke berkas hanya bila isinya berubah.
update() {
    cat > "$1.new"
    if cmp -s "$1.new" "$1"; then rm "$1.new"; else mv "$1.new" "$1"; fi
}
