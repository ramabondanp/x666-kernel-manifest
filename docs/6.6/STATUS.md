# Status kernel 6.6 X666

[Rencana](PLAN.md) · [Cara build](BUILD.md) · [Status 4.19](../4.19/STATUS.md)

**K1 dan K2 selesai tanpa HP. K3 berjalan: kernel sudah hidup di HP, tetapi
boot pertama crash sebelum semua modul dimuat.** Layar, sentuh, pengisian dan
fungsi lain belum terbukti.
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
| `boot-x666-6.6.img` | `2c281042c5670b0332b5d590e5416362022e0124f5c23484e42f724b7060734e` |
| `boot-x666-6.6-ksu.img` | `f9cf352886e46bc239cc8cc94231c417c462cd4f288d9cf2fdd043fb38270964` |
| `boot-x666-6.6-ksu-probe.img` | `eb88f45798e17b0df351bd17e045ec62f19134b1528f114aef40fa3549f8a629` |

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

**NOT RUN:** image terbaru di HP, semua fungsi hardware, KASAN untuk 6.6, pengisian,
suhu dan pemakaian daya.

## Uji di HP

| Image `-probe` | Hasil | Penyebab |
|---|---|---|
| `87a565739ea1` | Kernel berjalan 3,2 detik, 48 modul dimuat, lalu restart berulang | `clk-disable-unused` dimuat terlalu awal dan membaca register I2C yang clock-nya mati |
| `eb88f45798e1` | NOT RUN | — |

Bukti dari uji pertama:

```text
Machine model: MT6833V/PNZA
x666-init: muat clk-mt6833-bus.ko 47
Kernel panic - not syncing: Asynchronous SError Interrupt
 mtk_cg_bit_is_cleared+0x68/0xb8 [clk_common]
 disable_unused_probe+0xe8/0x224 [clk_disable_unused]
```

Uji itu membuktikan bootloader menerima kernel, DTB, DTBO dan ramdisk kita, dan
log bisa dibaca dari 4.19 sesudahnya. Urutan muat kini diatur di
[`modules.first`](../../profiles/6.6/devices/modules.first) dan
[`modules.last`](../../profiles/6.6/devices/modules.last). VM tidak bisa
menangkap bug seperti ini karena register MT6833 tidak ada di sana.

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
- **Lompatan frekuensi.** `fhctl` gagal karena jalur MCUPM mati di config.
  Protokolnya perlu dibandingkan dengan firmware stock sebelum dinyalakan.
- **RAM.** Buffer `trace_printk` memakai sekitar 11 MB.
