# Membangun kernel dan image

[Sumber dan pin](SOURCES.md) · [Status](STATUS.md) · [Memasang image](FLASH.md)

Langkah ini diuji dari nol di Ubuntu 24.04 kosong pada 31 Desember 2026.
Build penuh perlu 10 menit dengan 4 core dan RAM 15 GB. Siapkan ruang disk
sekitar 12 GB.

## Menyiapkan mesin

```bash
sudo apt install --no-install-recommends ca-certificates curl git make gcc g++ \
    libc6-dev bc bison flex python3 libssl-dev xz-utils binutils-aarch64-linux-gnu

git clone --depth 1 https://github.com/ramabondanp/x666-kernel kernel
git clone https://github.com/ramabondanp/x666-kernel-manifest manifest

mkdir clang
curl -fL https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+archive/252aba16f513a857bc923172f67b0e55e23de35f/clang-r383902.tar.gz |
    tar -xz -C clang
export PATH=$PWD/clang/bin:$PATH LD_LIBRARY_PATH=$PWD/clang/lib64
```

Pakai Clang itu, bukan Clang dari distro. `--depth 1` cukup untuk build.

## Membangun

```bash
manifest/tools/build.sh kernel out
python3 manifest/tools/repack-boot.py boot.img out/arch/arm64/boot/Image.gz boot-x666.img
```

`boot.img` berasal dari [dump acuan](SOURCES.md#firmware-stock). Folder `out`
harus belum ada, supaya sisa build lama tidak ikut terpakai.

## Varian KernelSU

```bash
git clone -b x666-4.19 https://github.com/ramabondanp/kernelsu ksu
manifest/tools/kernelsu/apply.sh kernel ksu salinan
manifest/tools/build.sh salinan out-ksu ksu
python3 manifest/tools/repack-boot.py boot.img out-ksu/arch/arm64/boot/Image.gz boot-x666-ksu.img
```

Jangan pakai `--depth` untuk KernelSU, karena nomor versinya dihitung dari
jumlah commit. Varian inilah yang diuji dari nol. Varian tanpa KernelSU
memakai skrip yang sama, tetapi belum diulang di mesin kosong.

## Membandingkan hasil

Config, `Module.symvers`, serta nama dan ukuran semua simbol sama dengan
kernel image `2202`. Hash image tetap berbeda karena waktu build, nomor build
dan urutan fungsi hasil ThinLTO tidak sama.

## Config dan batasan

Config ada di `arch/arm64/configs/x666_defconfig` pada repo kernel. Isinya
config stock dengan panel DRM, batas pengisian daya dan konektivitas bawaan.
KernelSU tidak termasuk dan ditambahkan oleh `ksu`.

Untuk mengubah config, jalankan `make ARCH=arm64 x666_defconfig`, `menuconfig`
dan `savedefconfig`, lalu salin `defconfig` hasilnya ke berkas itu.

Alat pengemas menolak kernel dengan LTO, CFI, sentuh atau panel mati, serta
kernel dengan pengisian cepat aktif.

Nama rilis kernel adalah `4.19.325-cip138-st22-x666-rama982`. Modul stock
ditolak karena CRC-nya berubah. Driver konektivitas sudah ditanam di kernel.

LTO wajib aktif untuk image HP karena CFI membutuhkannya, sama seperti stock.
Build VM tidak memakai LTO.

Untuk kernel sebelum merge CIP, tambahkan nama rilisnya pada `repack-boot.py`,
misalnya `--release 4.19.191-x666-rama982`.
