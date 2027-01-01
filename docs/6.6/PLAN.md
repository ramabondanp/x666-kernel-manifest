# Rencana kernel 6.6 X666

[Peta dokumentasi](../README.md) · [Rencana 4.19](../4.19/PLAN.md)

**Status: rencana saja, belum ada yang dibangun.** Kernel harian tetap 4.19.
Pekerjaan ini dimulai setelah perbaikan memori di 4.19 selesai.

**Tujuan:** kernel 6.6 yang boot di X666 dengan vendor Android 12 stock.

## Sumber

| Peran | Repo dan commit | Isi |
|---|---|---|
| Basis modul | `MotorolaMobilityLLC/kernel-kernel_device_modules-6.6`, `1561b421959f` | Modul MediaTek 6.6 dengan riwayat commit `ALPS`, tanpa kode OPPO |
| Pembanding dan pelengkap | `oppo-source/android_kernel_modules_oppo_mt6833`, `fd665efc2233` | Modul 6.6 yang dipakai HP MT6833, ditambah GPU dan konektivitas |
| Kernel | `oppo-source/android_kernel_oppo_mt6833`, `90ec041f3559` | Kernel 6.6.30 |

Kedua repo OPPO memakai cabang `oppo/mt6833_v_15.0.0` untuk CPH2483 dan
CPH2495.

**Mengapa basisnya Motorola:** riwayatnya bisa ditelusuri per perbaikan dan
lebih baru, sampai Januari 2026. Di luar kamera, daftar berkas driver MT6833-nya
sama dengan OPPO. Yang tidak ada di sana:

- `seninf_mt6833` dan `camera_hw_mt6833` untuk kamera ISP6S. Ambil dari OPPO.
- DTS dan config papan OPPO. X666 tidak memerlukannya.
- Source GPU Mali dan konektivitas karena berada di repo lain.

## Temuan awal

Semua temuan berasal dari membaca source dan dump stock.

| Bagian | Temuan | Akibat |
|---|---|---|
| SoC | DTS, clock, pinctrl, cpufreq, LPM, interconnect dan overlay config MT6833 ada | Basis SoC tidak perlu ditulis dari nol |
| GPU | Mali r32p1 ada, sama dengan library vendor X666 | Pilih r32p1, bukan versi yang lebih baru |
| Memori grafis | Driver ION tidak ada. Allocator vendor memuat jalur DMA-BUF dan nama heap `mtk_mm` serta `mtk_mm-uncached` yang ada di 6.6 | Jalur ini perlu dibuktikan saat berjalan |
| Layar | Dari 46 perintah DRM MediaTek di 4.19, 25 ada di 6.6 dengan nomor sama dan 21 perintah PQ/AAL hilang | HWC dan HAL PQ perlu lapisan kompatibilitas |
| Kamera | Driver ISP6S MT6833 hanya lengkap di source OPPO. S5KJN1 dan GC08A3 hanya ada untuk ISP4 | Driver sensor dari 4.19 diport lagi |
| eMMC | `mtk-mmc.c` mendukung `mt6833-mmc` | Bandingkan setelan HS400 dan CQE dengan stock |
| DTB | 200 dari 441 jenis `compatible` stock ada di `mt6833.dts` 6.6 | DTB stock tidak bisa dipakai langsung |
| Modul | `mgk_64_k66_defconfig` memilih sekitar 800 modul | Hanya modul yang dipakai X666 yang dikemas |
| Image | `boot` header v2, 40 MB. Ramdisk stock 15 MB, tanpa `vendor_boot` | Ukuran harus diukur sejak awal |

## Tahap

| Tahap | Hasil | Butuh HP | Berhenti bila |
|---|---|---|---|
| K1 | Kernel dan modul MT6833 terbangun, boot di VM | Tidak | Source tidak lengkap dan tidak ada penggantinya |
| K2 | DTB X666 dan `boot` yang muat | Tidak | Kernel, modul dan ramdisk tetap melebihi 40 MB |
| K3 | Boot pertama sampai log terbaca | Ya | Firmware lama menolak kernel dan penyebabnya tidak bisa diatasi |
| K4 | eMMC, USB, layar dan sentuh | Ya | Data pengguna tidak bisa dibuka dengan aman |
| K5 | GPU, daya CPU dan suspend | Ya | Suhu atau daya tidak terkendali |
| K6 | Pengisian, Wi-Fi, Bluetooth, GPS, modem dan audio | Ya | — |
| K7 | Kamera, flash dan fingerprint | Ya | — |

K4 wajib selesai sebelum K5. Pengisian cepat nonaktif sampai batas arus,
tegangan dan suhu stock diport dan diuji seperti di 4.19.

### K1 — build dan VM

- Bangun dengan `mt6833_overlay.config` dari basis Motorola.
- Periksa kecocokan revisi modul dengan kernel 6.6.30, karena modulnya lebih
  baru daripada kernel OPPO.
- Jalankan uji regresi, EROFS, exFAT dan KernelSU di VM. VM hanya menguji
  kernel umum, bukan hardware MT6833.
- Catat modul yang benar-benar dibutuhkan MT6833.

### K2 — DTB dan ukuran

- Mulai dari `mt6833.dts` 6.6. Ambil data papan X666 dari DTB/DTBO stock:
  GPIO, regulator, panel, sentuh, baterai dan batas pengisian.
- Cari tahu cara bootloader memakai DTB dari `boot` dan menempelkan DTBO.
  DTBO stock harus bisa ditempel pada DTB baru atau tidak dipakai sama sekali.
- Tanam driver yang selalu dipakai ke kernel. Modul hanya untuk yang lain.

### K3 — boot pertama

- Cadangkan data dan siapkan `boot` 4.19 yang bekerja sebelum mencoba.
- Boot tanpa memasang `userdata`. Kecocokan enkripsi diperiksa di K4
  supaya kunci dan data lama tidak tersentuh.
- Periksa kecocokan dengan ATF, TEE, SSPM, MCUPM, SPM dan SCP lama.

## Driver X666 yang diport ulang

| Driver | Basis |
|---|---|
| Panel TD4375, sentuh Omnivision TCM dan gesture | Commit di kernel 4.19 |
| S5KJN1, GC08A3, GC6133 dan lensa AW8601W | Commit di kernel 4.19 |
| Flash AW36514/OCP81373 | Commit di kernel 4.19 |
| Fingerprint FocalTech FT93xx | Commit di kernel 4.19 |
| Amplifier speaker | Commit di kernel 4.19 |
| Batas pengisian, PD 3 A, HVDCP dan TC30 | Commit di kernel 4.19 dan DTB stock |

## Risiko

| Risiko | Kapan terjawab |
|---|---|
| Firmware lama tidak cocok dengan driver 6.6 | K3 dan K5 |
| Kunci enkripsi `userdata` tidak bisa dibuka | K4 |
| HAL layar dan warna gagal tanpa 21 perintah lama | K4 |
| HAL audio, kamera dan modem memakai antarmuka lama | K6 dan K7 |
| Program BPF, SELinux dan init vendor bergantung pada 4.19 | K4 |

## Keputusan terbuka

| Keputusan | Usulan | Diperlukan sebelum |
|---|---|---|
| Aturan DTB stock | Beri pengecualian khusus 6.6, DTB baru hanya di `boot` dan `dtbo` stock tidak ditimpa | K2 |
| Lokasi source | Repo kernel terpisah, bukan cabang 4.19 | K1 |
| Versi 6.6 | Mulai dari 6.6.30, naik versi setelah K5 | K1 |
| Penempatan modul | Ramdisk `boot`, tanpa mengubah partisi `vendor` | K2 |
