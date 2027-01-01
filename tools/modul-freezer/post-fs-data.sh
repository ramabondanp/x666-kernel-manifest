#!/system/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# task_profiles.json vendor X666 menimpa profil beku milik sistem dengan
# berkas cgroup v1 yang tidak ada. Ganti namanya supaya profil sistem dipakai.
# Berkas vendor asli tidak diubah.
MODDIR=${0%/*}
src=/vendor/etc/task_profiles.json
new=$MODDIR/task_profiles.json

grep -q frozen/freezer.state "$src" || exit 0
[ -e /sys/fs/cgroup/cgroup.controllers ] || exit 0
sed -e 's/"FreezerState"/"FreezerStateV1"/' -e 's/"Frozen"/"FrozenV1"/' \
	-e 's/"Unfrozen"/"UnfrozenV1"/' "$src" > "$new" || exit 1
chmod 644 "$new"
# Pakai toybox, bukan busybox KernelSU, supaya label SELinux pasti terbaca.
label=$(/system/bin/stat -c %C "$src") || exit 1
/system/bin/chcon "$label" "$new" || exit 1
mount -o bind "$new" "$src"
