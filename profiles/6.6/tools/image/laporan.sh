#!/system/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Laporan hardware dari image -recovery. Jalankan lewat adb:
#   adb shell sh /x666/laporan.sh > laporan.txt
# Hanya membaca status. Nomor seri tidak ikut dicatat.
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
echo "Selesai." >&2
