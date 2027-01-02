#!/system/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Pastikan kernel ini bisa membuka kunci enkripsi data lewat TEE bawaan.
# Jalankan dari komputer: adb shell sh /x666/kunci.sh > kunci.txt
# Semua partisi dipasang baca saja dan penulisan RPMB ditolak driver. Isi kunci
# tidak pernah dicetak. Salinan hasil ada di /tmp/kunci.txt dan di log kernel.
if [ -z "$TAHAP" ]; then
    echo "Menguji kunci, biasanya kurang dari satu menit." >&2
    TAHAP=1 unshare -m sh "$0" 2>&1 | tee /tmp/kunci.txt
    grep "^KUNCI\|^gagal" /tmp/kunci.txt >&2
    echo "Salinan: adb pull /tmp/kunci.txt" >&2
    exit
fi

catat() {
    echo "$*"
    echo "<4>x666: $*" > /dev/kmsg
}

berhenti() {
    catat "KUNCI GAGAL: $*"
    exit 1
}

# Jalankan perintah dan catat setiap barisnya.
catat_hasil() {
    hasil=$("$@" 2>&1)
    kode=$?
    echo "$hasil" | while read -r baris; do catat "$baris"; done
    return $kode
}

echo on > /proc/sys/kernel/printk_devkmsg
B=/dev/block/by-name
D=/x666/kunci
K=$D/metadata/vold/metadata_encryption/key
R=/vendor/app/mcRegistry
catat "mulai uji kunci"

# Pengaman. Tanpa keduanya uji tidak dilanjutkan.
for p in userdata metadata super; do
    [ "$(blockdev --getro "$(readlink -f $B/$p)")" = 1 ] || berhenti "$p tidak terkunci"
done
echo 1 > /sys/module/rpmb_mtk/parameters/read_only
[ "$(cat /sys/module/rpmb_mtk/parameters/read_only)" = Y ] || berhenti "RPMB tidak terkunci"
[ "$(getprop ro.boot.slot_suffix)" = _a ] || berhenti "slot aktif bukan A"

mkdir -p $D/system $D/metadata $D/persist
# Pakai: pasang PARTISI TUJUAN
pasang() {
    node=$(/x666/uji-kunci super "$(readlink -f $B/super)" "$1") || berhenti "$1: $node"
    for jenis in ext4 erofs; do
        mount -t $jenis -o ro "$node" "$2" 2>/dev/null && return
    done
    berhenti "$1 tidak bisa dipasang"
}
pasang vendor_a /vendor
pasang system_a $D/system
mount -t ext4 -o ro,noload "$(readlink -f $B/metadata)" $D/metadata || berhenti "metadata tidak bisa dipasang"
[ -d $K ] || berhenti "tidak ada kunci metadata, data mungkin tidak dienkripsi"
ls -l $K

# Pakai: nilai NAMA_PROPERTI BERKAS...
nilai() {
    nama=$1
    shift
    sed -n "s/^$nama=//p" "$@" 2>/dev/null | head -1
}
S=$D/system/system
[ -e $S/build.prop ] || S=$D/system
os=$(nilai ro.build.version.release $S/build.prop)
patch=$(nilai ro.build.version.security_patch $S/build.prop)
vendor=$(nilai ro.vendor.build.security_patch /vendor/build.prop /vendor/default.prop)
[ -n "$os" ] && [ -n "$patch" ] && [ -n "$vendor" ] ||
    berhenti "versi tidak terbaca: '$os' '$patch' '$vendor'"

# Daemon bawaan melayani permintaan TEE. --sfs-reformat sengaja tidak dipakai.
set --
for id in 06090000000000000000000000000000 020f0000000000000000000000000000 \
    05120000000000000000000000000000 05120000000000000000000000000001; do
    [ -e $R/$id.drbin ] && set -- "$@" -r $R/$id.drbin
done
/vendor/bin/mcDriverDaemon --P1 $D/persist "$@" > $D/daemon.txt 2>&1 &
daemon=$!
sleep 5
if ! kill -0 $daemon 2>/dev/null; then
    cat $D/daemon.txt
    berhenti "daemon TEE berhenti"
fi

catat_hasil /x666/uji-kunci buka $K "$(readlink -f $B/userdata)" \
    $R/0706000000000000000000000000004d.tlbin $R/07170000000000000000000000000000.drbin \
    "$os" "$patch" "$vendor"
kode=$?
echo "mesin enkripsi eMMC:"
grep -r . /sys/block/mmcblk0/queue/crypto 2>&1
cat $D/daemon.txt
kill $daemon
dmesg | sed -n '/x666: mulai uji kunci/,$p' | grep -v "avc:"
[ $kode = 0 ] && catat "KUNCI BENAR" || catat "KUNCI GAGAL"
