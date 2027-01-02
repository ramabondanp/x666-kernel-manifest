# Membangun kernel 6.12

[Status](STATUS.md) · [Rencana](PLAN.md) · [Build 6.6](../6.6/BUILD.md)

> Image 6.12 belum pernah diuji di HP. Jangan dipasang sebelum tahap
> [L4](PLAN.md#tahap) disiapkan.

Caranya sama dengan 6.6 dan profil X6871: sumber dan toolchain terkunci, Kbuild
tanpa Bazel, dan folder kerja terpisah dari hasil build. Ganti `6.6` dengan `6.12`
pada perintah di [panduan 6.6](../6.6/BUILD.md). Halaman ini hanya memuat bedanya.

## Menyiapkan

```bash
profiles/6.12/sync.sh ../x666-6.12
cd ../x666-6.12/ws
export STOCK_BOOT=/path/ke/boot.img STOCK_DTBO=/path/ke/dtbo.img
"$MANIFEST_ROOT/profiles/6.12/build.sh"
```

Paket yang dibutuhkan sama dengan 6.6. Repo modul perangkat dan vendor masih privat.
Keduanya dibaca dari cabang `6.12`.

## Rust

`/dev/ashmem` di GKI 6.12 ditulis dengan Rust, dan pustaka vendor Android 12 di X666
membutuhkannya. Karena itu [`toolchain.lock`](../../profiles/6.12/toolchain.lock) juga
memuat Rust 1.82.0 dan `bindgen`.

- Rust 1.82.0 adalah versi yang dipakai GKI 6.12. Versi LLVM di dalamnya 19, sama
  dengan Clang 19.1.7. Keduanya harus sama supaya aturan CFI antara C dan Rust cocok.
- Kconfig mematikan Rust tanpa pesan bila alatnya tidak ada.
  [`opsi.py`](../../profiles/6.12/tools/verify/opsi.py) menghentikan build bila ada opsi
  GKI yang hilang dengan cara itu.
- Binder tetap memakai versi C bawaan GKI, karena modul MediaTek memakai hook dari
  versi itu. `rust_binder.ko` ikut terbangun tetapi tidak dikemas.

## Argumen boot

DTB kita menambahkan `android_arch_task_struct_size=512`. Scheduler MediaTek menyimpan
data di setiap task dan menolak dimuat tanpa argumen itu. Tahap `audit` memeriksanya.

## Menguji di VM

Semua uji 6.6 tersedia dengan nama dan argumen yang sama. Uji HAL kini juga memakai
`/dev/ashmem` dengan urutan yang dipakai `libcutils` vendor.
