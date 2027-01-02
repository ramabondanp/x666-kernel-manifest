# Rencana kernel 6.6 X666

[Peta dokumentasi](../README.md) · [Status](STATUS.md) · [Cara build](BUILD.md) · [Rencana 4.19](../archive/4.19/PLAN.md)

**Status: K1 sampai K4 selesai, K5 sampai K7 berjalan di HP.** Android, GPU, Wi-Fi,
kamera dan pengisian PD bekerja. Hasil build dan uji ada di [status](STATUS.md).

**Tujuan:** kernel 6.6 yang boot di X666 dengan vendor Android 12 stock.

## Sumber

| Peran | Repo dan commit | Isi |
|---|---|---|
| Kernel | AOSP `kernel/common`, cabang `android15-6.6-2026-01`, `2a6719a1c8d1` | Kernel 6.6.118 |
| Modul perangkat | `MotorolaMobilityLLC/kernel-kernel_device_modules-6.6`, `1561b421959f` | Modul MediaTek 6.6 dengan riwayat commit `ALPS`, tanpa kode OPPO |
| GPU | `MotorolaMobilityLLC/vendor-mediatek-kernel_modules-gpu`, `c5a2c57e6dcd` | Mali r32p1 |
| Konektivitas | `oppo-source/android_kernel_modules_oppo_mt6833`, `fd665efc2233` | Wi-Fi, Bluetooth, GPS dan FM. Pengaturan khusus OPPO dibuang |

Repo OPPO memakai cabang `oppo/mt6833_v_15.0.0` untuk CPH2483 dan CPH2495.

**Mengapa kernelnya AOSP:** revisi modul Motorola sudah disesuaikan dengan
6.6.118. Kernel OPPO masih 6.6.30.

**Mengapa basisnya Motorola:** riwayatnya bisa ditelusuri per perbaikan dan
lebih baru, sampai Januari 2026. Di luar kamera, daftar berkas driver MT6833-nya
sama dengan OPPO. Yang tidak ada di sana:

- `seninf_mt6833` dan `camera_hw_mt6833` untuk kamera ISP6S. Ambil dari OPPO.
- DTS dan config papan OPPO. X666 tidak memerlukannya.
- Source GPU Mali dan konektivitas karena berada di repo lain. Repo Motorola
  untuk 6.6 hanya menyediakan GPU.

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

Kernel tetap mengikuti AOSP. Perubahan X666 disimpan sebagai patch di profil.
Modul perangkat dan vendor memakai repo sendiri.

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

GPU diuji lewat recovery setelah layar, sentuh dan USB terbukti di K4, selagi
semua partisi masih terkunci. Android juga membutuhkan GPU. K4 selesai setelah
kunci enkripsi terbukti terbuka. Pengisian cepat nonaktif sampai batas arus, tegangan dan suhu stock diport dan diuji seperti di 4.19.

### K1 — build dan VM

- Bangun dengan cara profil X6871: sumber terkunci, salinan sumber terpisah,
  LLVM dari kernel.org dan Kbuild tanpa Bazel.
- Config: `gki_defconfig`, `mgk_64_k66_defconfig`, `mt6833_overlay.config`,
  lalu `x666.config`.
- Jalankan uji regresi, EROFS, exFAT dan KernelSU di VM. VM hanya menguji
  kernel umum, bukan hardware MT6833.
- Catat modul yang benar-benar dibutuhkan MT6833.

### K2 — DTB dan ukuran

- Mulai dari `mt6833.dts` 6.6. Ambil data papan X666 dari DTB/DTBO stock:
  GPIO, regulator, panel, sentuh, baterai dan batas pengisian.
- DTBO stock tetap dipakai. Bagian yang memakai binding 4.19 diarahkan ke node
  penampung supaya penggabungan tidak gagal.
- Modul disimpan di ramdisk `boot`. `/init` kecil memuatnya, mencatat modul yang
  gagal, lalu menjalankan init stock. Init stock sendiri membatalkan boot bila
  ada satu modul yang gagal.
- Bootloader memakai DTB dari `boot`, lihat [hasil pembacaannya](BOOTLOADER.md).

### K3 — boot pertama

- Cadangkan data dan siapkan `boot` 4.19 yang bekerja sebelum mencoba.
- Ikuti [prosedur uji](FLASH.md) dengan image `-probe`, yang tidak memasang
  `userdata`. Kecocokan enkripsi diperiksa di K4
  supaya kunci dan data lama tidak tersentuh.
- Periksa kecocokan dengan ATF, TEE, SSPM, MCUPM, SPM dan SCP lama.

### K4 — layar, sentuh, USB dan data

- Uji dulu lewat [recovery bawaan](RECOVERY.md) dengan semua partisi terkunci.
- Jalankan Android hanya setelah layar, sentuh, tombol dan USB terbukti, dan
  setelah ada cara memeriksa kunci enkripsi tanpa menulis ke `userdata`.
- [Boot Android pertama](ANDROID.md) menahan semua tulisan eMMC di RAM. Setelah itu
  berhasil dan disetujui, [boot biasa](ANDROID.md#tahap-2-boot-biasa) dicoba dengan
  uji tulis eMMC di depannya.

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
| Kunci enkripsi `userdata` tidak bisa dibuka | Terjawab di K4, kunci terbuka |
| HAL layar dan warna gagal tanpa 21 perintah lama | K4 |
| HAL audio, kamera dan modem memakai antarmuka lama | K6 dan K7 |
| Program BPF, SELinux dan init vendor bergantung pada 4.19 | K4 |

## Keputusan terbuka

| Keputusan | Usulan | Diperlukan sebelum |
|---|---|---|
| Aturan DTB stock | Beri pengecualian khusus 6.6, DTB baru hanya di `boot` dan `dtbo` stock tidak ditimpa | K3 |
