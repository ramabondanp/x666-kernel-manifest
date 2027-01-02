# Rencana kernel 6.12 X666

[Peta dokumentasi](../README.md) · [Status 6.12](STATUS.md) · [Cara build](BUILD.md) · [Status 6.6](../6.6/STATUS.md) · [Rencana 6.6](../6.6/PLAN.md)

**L1 sampai L3 selesai tanpa HP.** Hasil uji ada di [status](STATUS.md). Kernel 6.6
tetap menjadi versi utama sampai 6.12 terbukti setara di HP.

**Kesimpulan:** layak. Ini port ulang dari 6.6, bukan rebase, tetapi
jauh lebih ringan daripada 4.19 ke 6.6 karena susunan drivernya masih sama.

**Yang didapat:** kernel dan perbaikan MediaTek yang lebih baru. Belum ada bukti HP
akan lebih cepat atau lebih hemat daya.

## Sumber

| Peran | Repo dan commit | Isi |
|---|---|---|
| Kernel | AOSP `kernel/common`, cabang `android16-6.12-2026-03`, `b6afec5f7f98` | 6.12.69, bulan terdekat sebelum modul Motorola |
| Modul perangkat | `MotorolaMobilityLLC/kernel-kernel_device_modules-6.12`, `30a0466a2be7` | Commit MediaTek terakhir sebelum perubahan Motorola. Ada `mt6833_overlay.config` |
| GPU | `MotorolaMobilityLLC/vendor-mediatek-kernel_modules-gpu`, `d06b096c53be` | Masih memuat Mali r32p1, sama dengan pustaka vendor X666 |
| Wi-Fi | `…-connectivity-wlan-core-gen4m`, `1478b2b3e847` | Pembanding API untuk driver 6.6 kita |
| Conninfra | `…-connectivity-conninfra`, `afeaea3a420c` | Pembanding API |
| Bluetooth | `…-connectivity-bt-mt66xx`, `6d59ccd8b27c` | Pembanding API |
| KernelSU | Fork, cabang `v3.3.2-7.3` | Sudah punya jalur kode untuk 6.12 |

Keempat repo Motorola memakai cabang `android-16-release-w1vo36.88-36-7`. GPU,
Wi-Fi, conninfra dan Bluetooth akhirnya memakai sumber 6.6 kita yang disesuaikan. Repo
GPS, FM dan bagian bersama konektivitas tidak punya cabang itu, jadi ketiganya
di-port dari sumber 6.6 kita.

## Hasil analisa

Angka di bagian ini berasal dari membandingkan sumber sebelum port dimulai.

| Hal | Hasil |
|---|---|
| Berkas yang kita kompilasi dari repo modul perangkat 6.6 | 1.522 |
| Masih ada di tempat yang sama di 6.12 | 1.415, **614 di antaranya sama persis** dengan basis Motorola 6.6 |
| Berkas MediaTek yang kita ubah | 115. Tiga tidak ada di 6.12 |
| Perubahan itu saat digabung otomatis | 82 menempel, 30 konflik. Hampir semuanya satu bagian per berkas |
| Berkas baru buatan kita | 82, harus disesuaikan dengan API 6.12 |

Gabung otomatis hanya membuktikan teksnya cocok, bukan perilakunya.

### Perubahan terbesar

Jumlah baris berubah pada berkas yang kita kompilasi, dari total sekitar 158.000:

| Bagian | Baris | Catatan |
|---|---:|---|
| Layar (`drivers/gpu/drm`) | 72.000 | Banyak untuk SoC baru. Jalur MT6833 masih ada |
| Scheduler MediaTek | 7.000 | Bergantung pada hook vendor GKI 6.12 |
| APU | 6.900 | Ikut terbangun di 6.6, tetapi tidak dimuat di image X666 |
| Codec video bawaan | 6.900 | Kita memakai driver sendiri, `mtk-vcodec-k419` |
| Baterai dan charger | 6.000 | Penerjemah `fuelgauged` harus ikut dipindah |
| Modem (ECCCI) | 4.800 | |
| GPU | 4.800 | |
| CMDQ | 3.700 | Dipakai layar, MDP dan kamera |

### Yang hilang atau berpindah

| Bagian | Keadaan di 6.12 | Tindakan |
|---|---|---|
| Driver EMI dan IOMMU | Hanya berganti nama berkas | Sesuaikan daftar modul |
| Tabel clock buffer MT6359P | `dcxo-6359p-tb.c` tidak ada, datanya ada di `dcxo-6359p.c` | Cocokkan nilainya dengan 6.6 |
| MDPM MT6833 | `mtk_mdpm_platform_6833.c` tidak ada dan config dihapus | Bawa dari 6.6, atau buktikan tidak dibutuhkan |
| Pelindung arus lebih PMIC | `mt63xx-oc-debug.c` tidak ada dan config dihapus | Sama seperti MDPM |
| Penyerahan idle ke MCUPM | `lpm_plat_apmcu_mcupm.c` buatan kita. `lpm_plat_apmcu.c` konflik di lima tempat | Port ulang dan uji dengan firmware tiruan. Salah di sini membuat HP macet |
| Setelan DVFSRC, sensor hub dan MTEE | Dihapus dari overlay MT6833 | Cocokkan satu per satu dengan config 6.6 kita |
| ION, `tran_fp`, sentuh, panel, tiga sensor kamera, flash | Buatan kita | Bawa dari 6.6 |
| Patch F2FS `tran_gc` | Dua dari tiga bagian tidak menempel | Tulis ulang untuk opsi mount 6.12 |

Berkas penanda `mt6833/mgk.enabled` ada tetapi kosong, sama seperti di 6.6. Jadi
dukungan MT6833 masih ikut dikirim, tetapi belum terbukti masih dibangun atau diuji
Motorola.

## Tahap

Setiap tahap yang butuh HP baru dimulai setelah tahap sebelumnya lulus.

| Tahap | Hasil | Butuh HP | Berhenti bila |
|---|---|---|---|
| L1 | Kernel dan modul dasar MT6833 terbangun | Tidak | Ada bagian dasar SoC yang hilang tanpa pengganti |
| L2 | Semua driver X666 dari 6.6 terbangun. Audit simbol, CRC, DTB, batas pengisian dan ukuran `boot` lulus | Tidak | `boot` melebihi 40 MB |
| L3 | Semua uji VM 6.6 lulus, termasuk KASAN | Tidak | Penyerahan idle atau enkripsi gagal |
| L4 | Boot, layar, sentuh, USB dan kunci enkripsi lewat recovery dengan partisi terkunci | Ya | Kunci enkripsi tidak bisa dibuka |
| L5 | Android dengan tulisan ditahan di RAM, lalu boot biasa | Ya | Ada tulisan yang lolos atau salah |
| L6 | Setara 6.6 menurut [tabel fungsi](../../README.md#fungsi) | Ya | — |

### L1: urutan kerja

1. Buat `profiles/6.12` dengan pola 6.6: sumber terkunci, toolchain terpisah dan
   Kbuild tanpa Bazel. Pakai LLVM 19.1.7, paling dekat dengan `r536225` milik GKI 6.12.
2. Bangun GKI 6.12.69 tanpa perubahan, lalu jalankan uji umum di VM.
3. Impor modul Motorola sebagai satu commit. Buang dulu berkas bertanda rahasia,
   seperti 45 berkas uji Mali r47p0 di 6.6.
4. Gabungkan perubahan kita dari 6.6 per topik, bukan satu commit besar.
5. Catat modul yang gagal dibangun dan penyebabnya sebelum masuk L2.

### L2: pemeriksaan wajib

- Batas arus, tegangan dan suhu harus sama dengan stock. Jangan memakai nilai Motorola.
- Bandingkan semua config MT6833 dengan config modul di image 6.6.
- Penerjemah perintah layar 4.19 diuji ulang dengan kode driver 6.12.
- Pustaka vendor Android 12 memakai antarmuka yang sama seperti di 6.6: ION, codec,
  sensor, GED, `fuelgauged` dan TEE. Semua ujinya dijalankan lagi.

## Risiko

| Risiko | Kapan terjawab |
|---|---|
| Kernel dan modul lebih besar. Di 6.6 `boot` hanya tersisa sekitar 6 MB | L2 |
| Driver layar banyak berubah, padahal HWC vendor bergantung pada lapisan penerjemah | L3 dan L4 |
| MT6833 tidak lagi diuji MediaTek di 6.12, jadi bisa ada bug yang tidak terlihat saat compile | L4 sampai L6 |
| Firmware SSPM, MCUPM, SPM dan SCP lama tidak cocok dengan driver baru | L4 dan L5 |
| Driver yang baru siap belakangan, penyebab beberapa bug di 6.6, muncul lagi dengan urutan berbeda | L3 |
| Bug 6.6 yang belum selesai ikut terbawa | L6 |

## Keputusan

Modul 6.12 disimpan di cabang `6.12` pada dua repo privat yang sama dengan 6.6.
Cabang `main` di sana tetap untuk 6.6.

Masih terbuka:

| Keputusan | Usulan | Diperlukan sebelum |
|---|---|---|
| Kapan 6.12 menggantikan 6.6 | Setelah L6 dan dipakai harian tanpa masalah | L6 |
| Membuka repo modul | Periksa lisensi semua berkas dulu, bersamaan dengan repo 6.6 | Rilis umum |
