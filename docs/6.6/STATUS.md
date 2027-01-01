# Status kernel 6.6 X666

[Rencana](PLAN.md) · [Cara build](BUILD.md) · [Status 4.19](../4.19/STATUS.md)

**K1 dan K2 selesai tanpa HP. Belum ada image 6.6 yang pernah dipasang di HP,
jadi boot, layar, sentuh, pengisian dan fungsi lain belum terbukti.**
Diperbarui 1 Januari 2027.

## Ringkasan

| Bagian | Hasil |
|---|---|
| Kernel | 6.6.118, terbangun dengan CFI dan tanpa LTO, sama seperti config GKI |
| Modul | 485 terbangun, 270 dikemas |
| Ukuran `boot` | Tersisa 6,2 MB dari 41,9 MB. Varian KernelSU tersisa 6,1 MB |
| Audit | Semua simbol dan CRC modul cocok dengan kernel dan modul build yang sama |
| DTB | Overlay stock dapat digabung |
| Batas pengisian dan data baterai | Sama dengan stock, diperiksa pada setiap build |
| Driver yang sudah diport | Panel, sentuh, sidik jari, flash, amplifier speaker, batas pengisian |
| Driver yang belum diport | Kamera dan lensa, HVDCP, TC30 |

## Pin

| Sumber | Commit |
|---|---|
| Kernel | AOSP `2a6719a1c8d1` ditambah satu [patch F2FS](../../profiles/6.6/patches/common/0001-f2fs-accept-the-tran_gc-mount-option.patch) |
| `x666-kernel_device_modules-6.6` | `1ef32cabb3a1`, dari Motorola `1561b421959f` |
| `x666-vendor_modules-6.6` | `6a6b909151f5` |
| KernelSU | `803701fe8f6f` ditambah satu [patch](../../profiles/6.6/patches/kernelsu/selinux-policy-size.patch) |

Dua repo `x666-` itu masih privat. Repo modul perangkat dimulai dari satu
commit impor. Riwayat Motorola tidak ikut karena terlalu besar. 45 berkas uji
Mali r47p0 dibuang karena bertanda rahasia milik ARM dan tidak dipakai X666.

| Image | SHA-256 |
|---|---|
| `boot-x666-6.6.img` | `1a4d12619e4e68bcadfc73d05daa189a5a26d1908a57f9f8e666cf410c6fd456` |
| `boot-x666-6.6-ksu.img` | `f0bf98e1aea364680451cf6b7e7c1970523f774006c5d56dc766f8b4f38cb085` |
| `boot-x666-6.6-ksu-probe.img` | `87a565739ea19941a1a197c35f28bbee84364773e798808dfa8105057d647750` |

## Uji

| Uji | Kernel yang dipakai | Hasil |
|---|---|---|
| Memuat 270 modul | Kernel HP | 263 termuat tanpa peringatan. Tujuh [butuh hardware](#modul-yang-gagal-di-vm) |
| Boot dengan alamat muat bootloader X666 | Kernel HP | Lulus |
| Image uji boot: menunggu, mencatat status, meminta fastboot | Kernel HP | Lulus |
| Memuat KernelSU | Kernel HP dan modul dari image `-ksu` | Lulus, semua simbol ditemukan |
| Fungsi KernelSU dengan SELinux stock | Kernel HP dan modul debug | Lulus, 17 pemeriksaan |
| Regresi kernel dan opsi mount F2FS | Kernel VM | Lulus |
| EROFS | Kernel VM | Lulus |
| eMMC simulasi | Kernel VM | Lulus |
| zram, kompresi dan Binder | Kernel VM | Lulus |
| exFAT | Kernel VM | Lulus |
| Build dari nol | — | Lulus dalam 23 menit dengan 4 core yang dipakai bersama uji VM. DTB dan CRC identik dengan build bertahap |
| Alat VM bersama dengan kernel 4.19 | Kernel 4.19 | Lulus: dasar, EROFS, memori dan KernelSU |

Kernel HP diuji tanpa diubah. Kernel VM memakai sumber yang sama dengan
tambahan driver disk QEMU.

Hash image berubah di setiap build dari nol. Kunci tanda tangan modul dibuat
baru dan driver Wi-Fi menyimpan waktu build.

**NOT RUN:** boot di HP, semua fungsi hardware, KASAN untuk 6.6, pengisian,
suhu dan pemakaian daya.

### Modul yang gagal di VM

`scp`, `ccci_fsm_scp`, `nanohub`, `mtk-vow`, `mtk-scp-vow`, `mt6833_dcm` dan
`mtk_perf_common` memerlukan register atau firmware yang tidak ada di QEMU.

## Bug yang ditemukan tanpa HP

| Bug | Akibat bila lolos |
|---|---|
| Driver log bootloader membaca alamat kosong karena format header berbeda | Kernel panic saat boot |
| Penanda Trustonic tidak ada di DTB | Penyimpanan aman tidak jalan, `userdata` bisa gagal dibuka |
| DTB memakai tabel baterai papan acuan MediaTek | Persentase baterai salah dan HP mati di tegangan yang keliru |
| Bootloader tidak menemukan `scp_sramSize` di DTB baru | SCP tidak dimuat, sensor mati |
| Driver BTIF menunggu tanpa batas | Boot tertahan bila perangkatnya tidak muncul |
| KernelSU tidak menghitung ukuran policy baru | Modul dengan banyak aturan merusak pemuatan policy berikutnya |
| KernelSU tidak menandai tipe tujuan transisi nama | Aturan `type_transition` dengan nama file diabaikan kernel |

Dua bug KernelSU itu sudah diperbaiki di port 4.19. Fork utamanya belum diubah.

## Yang masih berisiko di HP

- **Bootloader.** Batas ukuran dan cara memakai DTB [sudah dibaca](BOOTLOADER.md)
  dari firmware yang lebih baru daripada yang ada di HP.
- **Firmware lama.** SSPM, MCUPM, SPM dan SCP dibuat untuk kernel 4.19.
- **SCP.** Ukuran pesan deteksi kata kunci suara 9 kata di stock dan 11 di 6.6.
  Fitur ini perlu disesuaikan sebelum dipakai.
- **Layar.** 21 perintah DRM untuk PQ dan AAL tidak ada, jadi HAL warna
  mungkin gagal.
- **Baterai.** Tiga opsi perkiraan penuaan baterai aktif di stock tetapi mati di
  driver 6.6. Struktur data untuk layanan `fuelgauged` belum dibandingkan.
- **RAM.** Buffer `trace_printk` memakai sekitar 11 MB.
