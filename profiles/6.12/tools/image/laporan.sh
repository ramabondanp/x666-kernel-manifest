#!/system/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Laporan hardware dari image -recovery. Jalankan lewat adb:
#   adb shell sh /x666/laporan.sh > laporan.txt
# Hanya membaca status. Nomor seri tidak ikut dicatat. Salinannya disimpan di
# /tmp/laporan.txt, dan hasil uji GPU juga ditulis ke log kernel.
if [ -z "$LAPORAN" ]; then
    LAPORAN=1 sh "$0" | tee /tmp/laporan.txt
    echo "Selesai. Salinan: adb pull /tmp/laporan.txt" >&2
    exit
fi
mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null
bagian() { echo; echo "=== $1"; }
isi() {
    for f in "$@"; do
        [ -f "$f" ] && echo "--- $f" && cat "$f" 2>&1
    done
}
echo "Selama 15 detik: ketuk layar, geser naik turun (jangan ke samping), lalu tekan volume." >&2
bagian input
isi /proc/bus/input/devices
timeout 15 getevent -lt 2>&1 | head -n 400
echo "Mengambil laporan, tunggu sebentar." >&2
bagian kernel
uname -a
cat /proc/uptime
isi /proc/partitions /proc/interrupts /proc/meminfo /sys/kernel/debug/devices_deferred
bagian layar
isi /sys/kernel/debug/dri/0/state /sys/class/leds/lcd-backlight/brightness
for f in /sys/class/drm/*/status; do isi "$f"; done
bagian usb
for f in /sys/class/udc/*/state /sys/class/udc/*/current_speed /sys/class/usb_role/*/role; do isi "$f"; done
bagian daya
for d in /sys/class/power_supply/*; do isi "$d/uevent"; done
bagian suhu
for d in /sys/class/thermal/thermal_zone*; do
    echo "$(cat "$d/type") $(cat "$d/temp" 2>&1)"
done
bagian cpu
for d in /sys/devices/system/cpu/cpufreq/policy*; do
    echo "${d##*/} $(cat "$d/scaling_governor" "$d/scaling_cur_freq" "$d/scaling_max_freq" 2>&1 | tr '\n' ' ')"
done
bagian recovery
isi /tmp/recovery.log
bagian dmesg
dmesg | sed 's/serialno=[^ ]*/serialno=(dihapus)/g'
# Jalankan job GPU. Pakai: gpu JUMLAH [KETERANGAN]
gpu() {
    hasil=$(/x666/uji-gpu "$1" 2>&1)
    gagal=$?
    hasil="${2:+$2 }$hasil $(grep REALOPP $G/gpufreq_status 2>&1)"
    echo "$hasil"
    echo "$hasil" >&2
    echo "<4>x666: $hasil" > /dev/kmsg
    return $gagal
}
# GPU diuji terakhir supaya laporan di atas tetap tersimpan kalau HP restart.
bagian gpu
echo "Menguji GPU, biasanya kurang dari satu menit." >&2
echo on > /proc/sys/kernel/printk_devkmsg
echo "<4>x666: mulai uji GPU" > /dev/kmsg
G=/proc/gpufreqv2
M=/sys/class/misc/mali0/device
isi $M/gpuinfo $M/power_policy $G/gpufreq_status $G/gpu_working_opp_table
echo always_on > $M/power_policy
if gpu 100; then
    i=0
    while grep -q "^\[$(printf %02d $i)" $G/gpu_working_opp_table; do
        echo $i > $G/fix_target_opp_index
        gpu 100 "$i"
        i=$((i + 1))
    done
    echo -1 > $G/fix_target_opp_index
fi
echo coarse_demand > $M/power_policy
gpu 1000
isi $G/gpufreq_status
dmesg | sed -n '/x666: mulai uji GPU/,$p'
