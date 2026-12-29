# Uji image di HP

[Status](STATUS.md) · [Cara uji](TESTING.md) · [Rencana M3](PLAN.md#m3--boot-layar-dan-sentuh)

**Hanya untuk Infinix X666 dengan bootloader terbuka dan firmware yang sama
dengan [dump acuan](SOURCES.md#firmware-stock).** Image hanya mengganti
kernel. Ramdisk, DTB dan cmdline tetap stock.

## Sebelum memasang

1. Baterai minimal 50%. Pakai kabel USB yang stabil.
2. Cocokkan versi kernel. Hasilnya harus `4.19.191+` bertanggal
   `Tue Jun 11 12:31:56 CST 2024`.

   ```bash
   adb shell cat /proc/version
   adb shell getprop ro.boot.slot_suffix
   ```

3. Siapkan `boot.img` stock di komputer. SHA-256-nya harus
   `bc82706fcf48e5f4f0587b69cecf2111bf7d67e4a435d1dcbf5e837c11b479c7`.
4. Cadangkan semua partisi kecuali `userdata`. Simpan di luar repo karena
   berisi IMEI dan kalibrasi HP.
5. Coba pemulihan lebih dulu: flash `boot.img` stock, lalu pastikan HP boot
   normal. **Jangan lanjut bila langkah ini gagal.**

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

## Yang diperiksa

1. Boot sampai Android, lalu layar dan sentuh.
2. Matikan dan nyalakan layar 10 kali.
3. Suhu baterai masuk akal dan pengisian tidak melewati 1 A.
4. Ambil log sebelum HP dimatikan. Jangan commit log ini.

   ```bash
   adb shell su -c dmesg > dmesg.txt
   adb shell su -c 'cat /sys/fs/pstore/*' > pstore.txt
   ```

**Hentikan uji dan cabut charger** bila HP terasa panas, suhu baterai tidak
masuk akal atau tetap mengisi di atas 50 °C.

## Batas image pertama

- Pengisian paling tinggi 5 V 1 A. Pengisian cepat nonaktif sampai
  [M5](PLAN.md#m5--pengisian-daya).
- Kamera, fingerprint dan amplifier speaker belum diport.
- Wi-Fi, Bluetooth, GPS dan modem memakai modul stock yang belum pernah
  dimuat di kernel ini.

## Membuat image

```bash
tools/build.sh KERNEL ikconfig out
python3 tools/repack-boot.py boot.img out/arch/arm64/boot/Image.gz boot-x666.img
```

`ikconfig` dan `boot.img` berasal dari [dump acuan](SOURCES.md#firmware-stock).
Alat pengemas menolak kernel dengan LTO, CFI, sentuh atau panel mati, serta
kernel dengan pengisian cepat aktif.
