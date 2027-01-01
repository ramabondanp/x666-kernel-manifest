#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Siapkan salinan sumber sesuai full.lock. Checkout di ws tidak disentuh.
set -euo pipefail
source "$(dirname "$0")/../common.sh"
[[ $# == 1 ]] || die "Pemakaian: source.sh LAB"
LAB=$(realpath -m -- "$1")
[[ $LAB != "$WS" && $LAB != "$WS/"* && ! -L $1 ]] || die "Gunakan direktori di luar workspace"
mkdir -p "$LAB"
exec 8>>"$LAB/.full.lock"
flock 8
for row in "${REPOS[@]}"; do
    path=${row%% *} commit=$(pin "${row#* }commit")
    git -C "$WS/$path" cat-file -e "$commit^{commit}" || die "Commit $commit belum ada di ws/$path"
    # Objek Git dipakai bersama ws agar lab tidak menyalin riwayat.
    if [[ ! -d $LAB/$path/.git ]]; then
        git init -q "$LAB/$path"
        echo "$(realpath "$WS/$path")/.git/objects" > "$LAB/$path/.git/objects/info/alternates"
    fi
    if git -C "$LAB/$path" rev-parse -q --verify HEAD >/dev/null; then
        [[ -z $(git -C "$LAB/$path" status --porcelain) ]] || die "Sumber berubah di $LAB/$path"
    fi
    # Batas riwayat dangkal harus sama karena commit induknya tidak ada.
    [[ ! -f $WS/$path/.git/shallow ]] || cp "$WS/$path/.git/shallow" "$LAB/$path/.git/shallow"
    if [[ $(lab_base "$LAB" "$path") == "$commit" &&
          $(git -C "$LAB/$path" rev-parse 'HEAD^{tree}') == "$(pin "${row#* }tree")" ]]; then
        continue
    fi
    git -C "$LAB/$path" checkout -q --detach "$commit"
    [[ $path == common ]] || continue
    # Identitas dan tanggal tetap supaya hash commit dan waktu build sama.
    GIT_COMMITTER_NAME=x666 GIT_COMMITTER_EMAIL=x666@localhost \
        git -C "$LAB/$path" am -q --no-gpg-sign --committer-date-is-author-date \
        "${COMMON_PATCHES[@]}" || { git -C "$LAB/$path" am --abort; die "Patch common gagal diterapkan"; }
done
cp "$PROFILE/full.lock" "$LAB/"
verify_lab "$LAB"
echo "Sumber sesuai full.lock di $LAB"
