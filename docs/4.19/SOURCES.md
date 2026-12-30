# Sumber dan hash acuan

[Analisis](ANALYSIS.md) · [Isi yang dilarang masuk repo](../../AGENTS.md#isi-yang-dilarang-masuk-repo)

## Source kernel

| Peran | Repo | Commit |
|---|---|---|
| Basis | [OPPO MT6833](https://github.com/oppo-source/android_kernel_oppo_mt6833/tree/62a8ebaf87342fd602eba2c0a8442544284e32d3) | `62a8ebaf87342fd602eba2c0a8442544284e32d3` |
| X666 | [x666-kernel](https://github.com/ramabondanp/x666-kernel) (privat) | `b1a8adc4c03c4d607d4e81cd10ed29ab756ccf6c` |

Commit `8856c1688eb6` mengimpor tree OPPO `9636eadc626b636e6102173c8084e75716285838`
tanpa perubahan, ditambah `README.md`. Riwayat OPPO tidak disertakan karena
berisi lebih dari 800.000 commit.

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

Calon source untuk [M8](PLAN.md#m8--konektivitas-built-in-dan-419325), dari
[modul OPPO MT6833](https://github.com/oppo-source/android_kernel_modules_oppo_mt6833).

| Cabang | Commit | Baris cocok dengan `wlan_drv_gen4m.ko` |
|---|---|---|
| `oppo/mt6833_s_12.1_oppo_k10_5g` | `5e269ef92d9c0d56f3c7331bcf9933a0ad8667a4` | 52 dari 136 |
| `oppo/mt6833_s_12.1_a56` | `35425552014cd5e07e1b567f2b5d41965a3cc9bc` | 51 dari 136 |

Enam pohon source lain yang dibandingkan mencapai paling tinggi 34. Nama fungsi
modul stock yang tidak ada di source K10:

| Modul | Fungsi stock | Tidak ada di K10 |
|---|---|---|
| `wlan_drv_gen4m` | 3.722 | 25 |
| `wmt_drv` | 1.265 | 14, sebagian besar GPIO FM |
| `fmradio_drv_mt6631`, `gps_drv`, `wmt_chrdev_wifi`, `connfem`, `bt_drv_connac1x` | 509 | Tidak ada selain fungsi buatan kernel |

Angka ini hanya membandingkan nama. Isi fungsi belum dibandingkan.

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
