# Sumber dan hash acuan

[Analisis](ANALYSIS.md) · [Isi yang dilarang masuk repo](../../../AGENTS.md#isi-yang-dilarang-masuk-repo)

## Source kernel

| Peran | Repo | Commit |
|---|---|---|
| Basis | [OPPO MT6833](https://github.com/oppo-source/android_kernel_oppo_mt6833/tree/62a8ebaf87342fd602eba2c0a8442544284e32d3) | `62a8ebaf87342fd602eba2c0a8442544284e32d3` |
| X666 | [x666-kernel](https://github.com/ramabondanp/x666-kernel) | `54f6699cd6251849e27aaa1bc5d7681c06fdc7d9` |
| AOSP | [kernel/common](https://android.googlesource.com/kernel/common/+/refs/tags/ASB-2025-01-05_4.19-stable) `ASB-2025-01-05_4.19-stable` | `a8bf86a0e0fa05070897a210d706d5c4d83c26ac` |
| CIP | [linux-cip](https://gitlab.com/cip-project/cip-kernel/linux-cip/-/tags/v4.19.325-cip138) `v4.19.325-cip138` | `7795bc673e5d802f4eb57a38ec07fdd9f2833fa1` |

Riwayat `main` memuat seluruh 811.775 commit basis OPPO sampai `62a8ebaf8734`.
Commit X666 berdiri langsung di atasnya, lalu tag AOSP dan CIP digabung.
Titik temu dengan `android-4.19-stable` adalah merge 4.19.188.

Sebelum 30 Desember 2026, `main` hanya berisi hasil impor tanpa riwayat. Versi
itu ada di cabang `backup/main-20261230`. Isi setiap commit sama, tetapi
hashnya berbeda. Semua hash di dokumen ini memakai riwayat baru.

Riwayat lengkap berukuran sekitar 1,7 GB. GitHub membatasi satu push sampai
2 GB, jadi cabang basis dikirim bertahap per rilis Linux.

## Pemeriksaan sebelum publik

Riwayat kedua repo diperiksa pada 31 Desember 2026. Pencarian di seluruh
riwayat manifest dan di commit X666 tidak menemukan kunci, IMEI, path mesin,
modul stock atau hasil dekompilasi. Empat berkas vendor di `x666-kernel`
memuat pemberitahuan yang membatasi penyebaran:

| Berkas | Pemberitahuan | Sumber publik |
|---|---|---|
| `mgmt/tkip_mic.c` di driver Wi-Fi | Inprocomm, di bawah lisensi ganda GPL dan BSD dari MediaTek | Motorola, juga di rilis BSD terbarunya |
| Dua `build.bp` di `mali-r25p0` | ARM | Basis OPPO |
| `future_version.mk` di `gpu_rgx` | Imagination | Basis OPPO |

Isi berkas itu tidak diubah.

## KernelSU

Port 4.19 ada di cabang [`x666-4.19`](https://github.com/ramabondanp/kernelsu/tree/x666-4.19)
pada fork KernelSU, commit `761cd89fab859e503d9241a834a859a11e661840`. Basisnya
`803701f` dari cabang `v3.3.2-7.3`, yang tidak diubah. Kode untuk 4.19 dibatasi dengan pemeriksaan versi kernel. Untuk
7.3, selisih yang tersisa hanya pemindahan kode, belum dibuktikan lewat
kompilasi 7.3.

Versi KernelSU dihitung dari jumlah commit. Manager harus memakai nama paket
`me.weishu.kernelsu` dan tanda tangan yang dikenal fork.

## Toolchain

`clang-r383902` dari [prebuilt AOSP](https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/),
commit `252aba16f513a857bc923172f67b0e55e23de35f`. Commit LLVM dan LLD-nya
`b397f81060ce6d701042b782172ed13bee898b79`, sama dengan kernel stock.

## exFAT

Driver diambil dari cabang `for-kernel-version-from-4.1.0` pada
[linux-exfat-oot](https://github.com/namjaejeon/linux-exfat-oot/tree/68072a2dc3bf9d73e8bda9b82fa3f93a7e9ff0a5),
commit `68072a2dc3bf9d73e8bda9b82fa3f93a7e9ff0a5` (GPL-2.0-or-later). Sembilan
commit menambahkan perbaikan yang lebih baru, delapan di antaranya dari cabang
utama repo yang sama. `09a7285` tidak dipakai karena driver ini sudah
membebaskan tabel upcase sendiri dan menjadi dua kali bila ditambah.

Stock memakai driver Samsung 1.2.9 yang sudah tidak dirawat. Driver ini tidak
diambil.

## EROFS

Kernel 4.19 hanya punya driver staging lama yang menolak image dari
`erofs-utils` sekarang. Penggantinya adalah backport driver 5.10 dari source
[OPPO K10 5G](https://github.com/oppo-source/android_kernel_oppo_mt6833/tree/oppo/mt6833_u_14.0.0_k10_5g)
Android 14, commit `1ae55703454a5bfe4385b29fb07c18989ad467ac`, dengan SoC dan
versi kernel yang sama. Cabang Android 15 dari repo itu memakai kernel 6.6.

Di atasnya ada perbaikan dari Linux dan dua koreksi berdasarkan GKI
`android12-5.10`: dekompresi sinkron untuk bacaan kecil dan pemeriksaan nama
direktori terakhir. Pustaka LZ4 juga disamakan dengan GKI itu, karena
dekompresi di tempat membutuhkannya.

| Fitur image | Didukung |
|---|:---:|
| Tanpa kompresi, LZ4 dan LZ4HC | ✅ |
| Blok kompresi besar (`-C65536`) | ✅ |
| xattr, ACL dan label SELinux | ✅ |
| `ztailpacking`, `fragments`, `dedupe`, berkas per potongan, LZMA, DEFLATE | ❌ Mount ditolak |

## MMC

Diambil dari Linux, dipilih dari 656 commit MMC antara Agustus 2018 dan
Desember 2026 yang jalurnya aktif di X666.

| Commit Linux | Manfaat |
|---|---|
| `f2764e1f795c` | Jeda cek kesiapan eMMC pada antrean perintah turun dari sekitar 150 µs ke 2,35 µs. Diduga penyebab utama [baca acak 4K lebih cepat 22%](STATUS.md#kecepatan-baca-emmc) |
| `43e5fee317f4`, `89bcd9a64b84` | Menunggu DMA berhenti sebelum reset, dengan batas waktu |
| `cc5d16926006` | Interrupt sisa dibersihkan saat antrean dimatikan |
| `ec54c0a20709` | Request lama tidak tertinggal bila persiapan DMA gagal |
| `dac0fab3a9dd` | Transfer tidak lagi terpecah per 512 byte sampai reboot setelah satu error |
| `901084c51a0a` | Flag host tidak lagi saling menimpa |
| `85908c371a5a` | Perpindahan partisi menunggu pemulihan error selesai |
| Nilai dari `88bd652b3c74` | Batas waktu baca antrean 1 detik, sebelumnya 100 ms seperti stock |

Host Software Queue tidak dipakai karena eMMC sudah memakai CQE. Tuning HS400
daring dan *enhanced strobe* tidak diaktifkan di DT stock.

## Memori

Diambil dari Linux dan disesuaikan untuk 4.19, 22 commit di cabang
`memory-backport`. Android 16 memakai keduanya untuk aplikasi latar.

| Bagian | Manfaat |
|---|---|
| `MADV_COLD`, `MADV_PAGEOUT` dan `process_madvise` | Android bisa memindahkan memori aplikasi latar ke zram |
| `BINDER_FREEZE`, `BINDER_GET_FROZEN_INFO` | Android bisa membekukan aplikasi latar tanpa merusak panggilan Binder |
| zram, halaman berisi nilai sama | Halaman yang tidak seragam lebih cepat dikenali |

`process_mrelease` tidak diambil karena jalur `exit_mmap` di 4.19 berbeda.

### Modul KernelSU untuk pembekuan

`task_profiles.json` vendor mengarahkan status beku ke `frozen/freezer.state`
dari cgroup v1, padahal Android di HP memasang cgroup v2. Dari analisis dump,
Android akan menganggap pembekuan tidak didukung. Dengan modul ini pembekuan
[aktif di HP](STATUS.md#memori-aplikasi-latar). Keadaan tanpa modul belum dicek.

[Modul x666-freezer](../../../tools/modul-freezer/post-fs-data.sh) menempelkan
salinan berkas itu dengan nama profil lama diganti, sehingga profil bawaan
Android dipakai. Partisi vendor tidak diubah. Bungkus `module.prop` dan
`post-fs-data.sh` di akar zip, lalu pasang lewat KernelSU Manager.

## Donor driver

Donor pada tabel berasal dari [Xiaomi_Kernel_OpenSource](https://github.com/MiCode/Xiaomi_Kernel_OpenSource).
SHA adalah ujung cabang saat diperiksa pada 29 Desember 2026.

| Cabang | Kernel | Commit | Dipakai untuk |
|---|---|---|---|
| `light-u-oss` | 4.19.191 | `a40ceab8943703f33e935cb0b86d0f69aa2044dd` | S5KJN1 |
| `evergo-r-oss` | 4.14.186 | `e5c8a6a68fa0a90a7f4b748c7e6e6d2abf5ce47e` | Pembanding S5KJN1 |
| `camellian-t-oss` | 4.14.186 | `f4e416aea06c81f1e661d0524c0554f0538d11cb` | GC08A3 |
| `gold-s-oss` | 5.10.168 | `a926c5e6edf6e51333ee060415f2428a5f92c4d5` | Referensi AW36514 |

Donor touch Omnivision TCM (GPL-2.0-or-later) berasal dari source kernel
Transsion untuk UMS9230, [kernel_transsion_ums9230](https://github.com/Bocchi-The-Dev/kernel_transsion_ums9230/tree/2b98f10754b25788fc241d266cd5c9e416d7a05c/drivers/input/touchscreen/omnivision_tcm),
commit `2b98f10754b25788fc241d266cd5c9e416d7a05c`.

Antarmuka HAL sidik jari dicocokkan dengan `ff_ctl.h` FocalTech (GPL-2.0-or-later)
di [kernel Volla MT6789](https://github.com/HelloVolla/android_kernel_volla_mt6789/tree/0b0e1435e568a4d2b5e9dceef0772bb1bc4786c5/drivers/input/fingerprint/focaltech_tee),
commit `0b0e1435e568a4d2b5e9dceef0772bb1bc4786c5`. Urutan hardware berasal dari
kernel stock.

[Kernel komunitas Infinix X663](https://github.com/Transsion-MT6768-Community-Development/android_kernel_infinix_x663/tree/72b9b7c4bb3fd6d69fc82a49cf7e6695a97d7369),
4.19 untuk MT6768, commit `72b9b7c4bb3fd6d69fc82a49cf7e6695a97d7369`, juga memuat
kode Transsion. Driver sidik jarinya hanya mendukung Chipone dan Silead, jadi
tidak dipakai. Kode charger di `drivers/power/supply/mediatek/charger` menjadi
referensi untuk [M5](PLAN.md#m5--pengisian-daya), tetapi sebagian kodenya hasil
rekonstruksi komunitas sehingga tetap perlu dibandingkan dengan stock.

## Konektivitas

Enam driver selain Wi-Fi diimpor dari [modul OPPO MT6833](https://github.com/oppo-source/android_kernel_modules_oppo_mt6833),
cabang `oppo/mt6833_s_12.1_oppo_k10_5g` pada
`5e269ef92d9c0d56f3c7331bcf9933a0ad8667a4`. Driver Wi-Fi diimpor dari
[gen4m Motorola](https://github.com/MotorolaMobilityLLC/vendor-mediatek-kernel_modules-connectivity-wlan-core-gen4m)
pada `aadf50d216ced619456f3058726005cc3216a8fe`. Alasan pemilihannya ada di
[progres konektivitas](CONNECTIVITY.md#donor).

## Firmware stock

[Dump X666](https://gitlab.com/rama-firmware-dumps/infinix/Infinix-X666_dump/-/tree/0e8fc4f564ee999a83330a8231d6adae35455c65),
commit `0e8fc4f564ee999a83330a8231d6adae35455c65`:

- Build `X666-P740AEBC-S-GL-240611V1837`, Android 12
- Patch keamanan 5 Juni 2024
- Kernel dibuat 11 Juni 2024

| Berkas | SHA-256 |
|---|---|
| `boot.img`, 40 MiB | `bc82706fcf48e5f4f0587b69cecf2111bf7d67e4a435d1dcbf5e837c11b479c7` |
| Kernel terkompresi | `4290c1e3f8fb0583f7a56727ddd49193d28eb4e6e15aff09056ea6e8af7dbf57` |
| `Image` setelah dekompresi | `ef4973950add18f862c334bee144cc29414e32b1218a6dd2e3f95e03dc8ed4a4` |
| `dtb.img` | `caa0915a16df6f8dbaeb9ca52a2c870796455e8a1b78d87f6e50f1eb6106959e` |
| `dtbo.img` | `a3b32359d4103c4c7db0a652b8380daa19f665e343553d19b2fed6c9eaefb2c6` |
| `ikconfig` | `b4170a9fde1d8b25d519d8f64bec84314a5be4de0c1b9325f8aee89f1f2383f7` |

### Boot dari HP

Berkas ini diberikan pengguna. Kernelnya sudah dipatch APatch, jadi bukan
bukti kode stock. Ramdisk dan DTB-nya dipakai sebagai basis image uji.

| Isi | Nilai |
|---|---|
| Build | `X666B-OP 230421V964`, patch keamanan 2023-04 |
| Kernel dibuat | 21 April 2023 |
| `boot.img`, 40 MiB | `f92ae0e4c55406dc0ddbeef1ece7ffcea5a16f3e57f51c37668eef33ada6add9` |

DTB dan fstab identik dengan dump. Config X666B menambah NFC NXP, yang tidak
ada di X666 dan tidak diport. System dan vendor di HP adalah
`X666-GL 230508V1046`, belum ada di daftar sumber.
