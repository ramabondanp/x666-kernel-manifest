# Uji image di HP

**Pakai hanya image teratas di [daftar kandidat](STATUS.md#image-kandidat) dan
cadangkan data penting lebih dulu.** Image lama membuat
[eMMC macet](STATUS.md#antrean-emmc-macet).

[Status](STATUS.md) · [Cara uji](TESTING.md) · [Rencana M3](PLAN.md#m3--boot-layar-dan-sentuh)

**Hanya untuk Infinix X666 dengan bootloader terbuka. Basis image harus sama
dengan [`boot` stock](SOURCES.md#firmware-stock) di HP.** Image hanya mengganti
kernel. Ramdisk, DTB dan cmdline tetap stock. Root dari APatch hilang karena
APatch tersimpan di kernel yang diganti.

## Sebelum memasang

1. Baterai minimal 50%. Pakai kabel USB yang stabil.
2. Cocokkan tanggal kernel stock dengan basis image, lalu catat slot aktif.

   | Basis | Tanggal kernel `4.19.191+` |
   |---|---|
   | X666-GL 240611V1062 | `Tue Jun 11 12:31:56 CST 2024` |
   | X666B-OP 230421V964 | `Fri Apr 21 04:58:36 CST 2023` |

   ```bash
   adb shell cat /proc/version
   adb shell getprop ro.boot.slot_suffix
   ```

3. Siapkan `boot.img` stock yang sama di komputer untuk pemulihan.
   SHA-256-nya ada di [daftar sumber](SOURCES.md#firmware-stock).
4. Cadangkan semua partisi kecuali `userdata`. Simpan di luar repo karena
   berisi IMEI dan kalibrasi HP.
5. Coba pemulihan lebih dulu: flash `boot.img` stock, lalu pastikan HP boot
   normal. **Jangan lanjut bila langkah ini gagal.**

## Varian KernelSU

Image berakhiran `-ksu` memakai sumber kernel yang sama ditambah KernelSU.
Image baru hanya dibuat dalam varian ini.

- Pakai manager yang [dibangun dari fork yang sama](SOURCES.md#kernelsu).
- Pasang dengan `fastboot`, jangan lewat menu pasang di manager. Menu itu
  memakai modul GKI yang tidak cocok untuk kernel ini.
- Filter seccomp dilepas untuk manager dan aplikasi yang diberi root, karena
  4.19 belum punya cara mengizinkan satu syscall saja.
- Aksi `preinit` milik modul tidak dijalankan.
- Modul lama di `/data/adb/modules`, misalnya sisa APatch, ikut diproses saat
  boot: skrip, `sepolicy.rule` dan `system.prop`. Berkas di `system` atau
  `vendor` milik modul baru terpasang bila ada metamodule. Skrip di
  `/data/adb/post-fs-data.d` dan `/data/adb/service.d` juga dijalankan. Matikan
  modul yang tidak dikenal di manager sebelum HP dinyalakan ulang.

Untuk melepas root, flash kembali image tanpa akhiran.

## Memasang

Ganti `a` dengan slot aktif dari langkah 2.

```bash
adb reboot bootloader
fastboot flash boot_a boot-x666.img
fastboot reboot
```

Jangan mem-flash `vbmeta`, `dtbo` atau partisi lain, dan jangan mengunci
bootloader. Mengunci dengan image ini bisa membuat HP tidak bisa boot.

## Memulihkan

Bila HP berhenti di logo lebih dari 3 menit atau terus restart, masuk ke
fastboot dengan tombol, lalu:

```bash
fastboot flash boot_a boot.img
fastboot reboot
```

Recovery berada di dalam `boot`, jadi ikut memakai kernel baru. Andalkan
fastboot, bukan recovery.

**Jangan format data** bila recovery memintanya. Kembalikan `boot` stock,
data akan terbaca lagi. Ambil log dari recovery lebih dulu bila ADB aktif:

```bash
adb shell cat /sys/fs/pstore/console-ramoops-0 > pstore.txt
adb pull /cache/recovery
```

## Yang diperiksa

1. Boot sampai Android, lalu layar dan sentuh.
2. Matikan dan nyalakan layar 10 kali.
3. Suhu baterai masuk akal dan arus baterai tidak melewati batasnya. Ikuti
   [uji pengisian](TESTING.md#pengisian-pd-hvdcp-dan-tc30-di-hp).
4. Tidak ada `cqhci: timeout` selama 15 menit pemakaian. Bila muncul, kembalikan
   `boot` stock.
5. Ambil log pada menit pertama setelah boot untuk melihat modul yang gagal,
   lalu sekali lagi sebelum HP dimatikan. Perintah ini butuh root. Jangan
   commit log ini.

   ```bash
   adb shell su -c dmesg > dmesg.txt
   adb shell su -c 'cat /sys/fs/pstore/*' > pstore.txt
   ```

**Hentikan uji dan cabut charger** bila HP terasa panas, suhu baterai tidak
masuk akal atau tetap mengisi di atas 50 °C.

## Batas image pertama

- Arus baterai sampai 3 A dengan charger USB PD, tetap 5 V, dan 2 A dengan
  charger lain.
- **Charger Quick Charge menaikkan tegangan ke 9 V dan charger TC30 ke 7,5 V.**
  Keduanya belum pernah diuji di HP. Pantau suhu saat pertama kali memakainya,
  lihat [M5](PLAN.md#m5--pengisian-daya).
- Uji suara dengan volume kecil lebih dulu.

## Membuat image

```bash
tools/build.sh KERNEL out
python3 tools/repack-boot.py boot.img out/arch/arm64/boot/Image.gz boot-x666.img
```

Untuk cabang merge, tambahkan nama rilisnya, misalnya
`--release 4.19.325-cip138-st22-x666-rama982`.

Untuk varian KernelSU, jalankan `tools/kernelsu/apply.sh KERNEL KERNELSU salinan`,
lalu `tools/build.sh salinan out ksu`.

Config ada di `arch/arm64/configs/x666_defconfig` pada repo kernel. Isinya
config stock dengan panel DRM, batas pengisian daya dan konektivitas bawaan.
KernelSU tidak termasuk dan ditambahkan oleh `ksu`.

Untuk mengubah config, jalankan `make ARCH=arm64 x666_defconfig`, `menuconfig`
dan `savedefconfig`, lalu salin `defconfig` hasilnya ke berkas itu.

`boot.img` berasal dari [dump acuan](SOURCES.md#firmware-stock).
Alat pengemas menolak kernel dengan LTO, CFI, sentuh atau panel mati, serta
kernel dengan pengisian cepat aktif.

Nama rilis kernel adalah `4.19.191-x666-rama982`. Modul stock dengan vermagic
`4.19.191+` tetap diterima karena kernel mengabaikan nama rilis pada modul
yang punya CRC.

LTO wajib aktif untuk image HP. Modul stock memakai CFI, dan CFI membutuhkan LTO.
Build VM tidak memakai LTO.
