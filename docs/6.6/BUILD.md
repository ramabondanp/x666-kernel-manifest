# Membangun kernel 6.6

[Status](STATUS.md) · [Rencana](PLAN.md)

> Image dari panduan ini belum pernah diuji di HP. Jangan dipasang sebelum
> [K3](PLAN.md#k3--boot-pertama) disiapkan.

Caranya mengikuti profil X6871: sumber dan toolchain terkunci, Kbuild tanpa
Bazel, dan folder kerja terpisah dari hasil build.

## Menyiapkan

Perlu Linux x86-64, RAM 15 GB dan ruang disk sekitar 40 GB.

```bash
sudo apt install ca-certificates git python3 curl xz-utils make cmake gcc g++ bc \
    bison flex openssl libssl-dev libelf-dev zlib1g-dev lz4 zstd cpio kmod \
    device-tree-compiler

profiles/6.6/sync.sh ../x666-6.6
```

Daftar paket ini belum diuji di mesin kosong.

`sync.sh` mengambil tiga repo sumber pada commit di
[`full.lock`](../../profiles/6.6/full.lock) dan toolchain di
[`toolchain.lock`](../../profiles/6.6/toolchain.lock). Repo modul perangkat dan
vendor masih privat, jadi Git perlu masuk dengan akun yang punya akses.

Kernel diambil langsung dari AOSP. Tahap `source` menerapkan
[`patches/common`](../../profiles/6.6/patches/common) di salinan kerja, sedangkan
checkout di `ws/common` tetap bersih.

## Membangun

Jalankan dari folder `ws`. `boot.img` dan `dtbo.img` berasal dari
[dump stock](../archive/4.19/SOURCES.md#firmware-stock).

```bash
cd ../x666-6.6/ws
export STOCK_BOOT=/path/ke/boot.img STOCK_DTBO=/path/ke/dtbo.img
"$MANIFEST_ROOT/profiles/6.6/build.sh"
```

`STOCK_BOOT` harus memakai versi patch yang sama dengan `boot` yang berjalan di HP.
Bila berbeda, [kunci enkripsi](STATUS.md#kunci-enkripsi) bisa berubah versi.

| Tahap | Isi |
|---|---|
| `source` | Salinan sumber bersih di `out-6.6/lab` |
| `kernel` | Kernel dan modul GKI |
| `modules` | Modul perangkat, GPU dan konektivitas |
| `image` | DTB, pemeriksaan batas pengisian, pemilihan modul, KernelSU dan `boot` |
| `audit` | Simbol, CRC dan isi image |

Satu tahap bisa dijalankan sendiri, misalnya `build.sh image`. Kernel dan modul
yang masukannya tidak berubah dipakai ulang.

Hasilnya `out-6.6/image/boot-x666-6.6-ksu.img` dengan KernelSU sebagai modul, untuk
[boot biasa](ANDROID.md#tahap-2-boot-biasa). Image lain hanya dikemas bila disebut
di `IMAGES`, misalnya `IMAGES="ksu ram recovery" build.sh image`:

| Nama | Image | Guna |
|---|---|---|
| `polos` | `boot-x666-6.6.img` | Tanpa KernelSU |
| `probe` | `boot-x666-6.6-ksu-probe.img` | [Uji boot pertama](FLASH.md) |
| `ram` | `boot-x666-6.6-ksu-ram.img` | [Boot Android](ANDROID.md) tanpa menulis ke eMMC |
| `recovery` | `boot-x666-6.6-recovery.img` | [Uji hardware](RECOVERY.md). Perlu `STOCK_TOUCH_FW` yang menunjuk ke `vendor/firmware/hdl_firmware.img` dari dump stock |

Kemas `ram` dan `recovery` lalu jalankan uji VM keduanya hanya bila TEE, eMMC, lapisan
block, program init atau alat image itu sendiri berubah. Selain itu tulis
**NOT RUN** di [status](STATUS.md#uji).

## Cara image bekerja

Di ramdisk stock, `/init` hanya tautan ke `/system/bin/init`. Penggantinya
memuat modul secara berurutan, mencatat yang gagal di log kernel, lalu
menjalankan init stock itu.
Di varian `-ksu`, KernelSU dimuat paling akhir.
Dua varian pertama menguji tulisan eMMC sebelum menjalankan Android. Lepas
pemeriksaan itu setelah driver eMMC terbukti lewat pemakaian harian.

Modul dipilih dari kebutuhan DTB. Tambahan dan pengecualiannya ada di
[`modules.add`](../../profiles/6.6/devices/modules.add) dan
[`modules.skip`](../../profiles/6.6/devices/modules.skip).
[`modules.order`](../../profiles/6.6/devices/modules.order) mengatur urutan
modul yang saling mencari lewat nama.

## Menguji di VM

Uji muat memakai kernel HP dan modul dari image:

```bash
P=$MANIFEST_ROOT/profiles/6.6 O=../out-6.6
python3 "$P/tools/vm/load.py" $O/lab/kernel/arch/arm64/boot/Image $O/image/init \
    $O/image/vm-end $O/image/modules/x666 --kernelsu $O/image/ksu/kernelsu.ko \
    --log load.log
```

Semua uji VM memakai alamat muat [bootloader X666](BOOTLOADER.md). Tambahkan `--probe`
untuk menguji image uji boot. `--probe --stall mtk-kpd.ko` membuat satu modul
macet dan memastikan boot berikutnya melewatinya.

`KASAN=y` di depan uji VM mana pun menyalakan MTE di QEMU. KASAN HW Tags yang sudah
ada di kernel HP lalu memeriksa kernel dan semua modul tanpa build lain, seperti
cara yang dipakai X6871. Uji gagal bila KASAN ternyata tidak aktif. HP tidak punya MTE, jadi
pemeriksaan ini hanya ada di VM. Jalankan juga tanpa `KASAN=y`, karena mode ini mematikan KFENCE.

Image `-recovery` dijalankan utuh dengan layar, tombol dan eMMC tiruan. Uji ini
juga memilih menu hapus data dan memastikan isi disk tidak berubah:

```bash
"$P/tools/vm/modules.sh" $O/lab $O/vm-modules
python3 "$P/tools/vm/recovery.py" $O/image/boot-x666-6.6-recovery.img $O/vm-modules \
    --log recovery.log --screen menu.ppm
```

`--normal` memastikan boot biasa dialihkan ke mode recovery. Tambahkan
`--finished` untuk memastikan uji yang sudah selesai berakhir di fastboot.

Uji kunci memakai disk buatan dan driver TEE asli. Hanya jawaban panggilan SMC yang
ditiru oleh `fake.sh`. Kasusnya `benar`, `patch`, `rusak` dan `data`. Tambahkan
`--vendor` dengan isi partisi vendor stock untuk ikut menjalankan daemon TEE bawaan:

```bash
python3 "$P/tools/vm/kunci.py" $O/image/boot-x666-6.6-recovery.img $O/vm-modules \
    $O/fake benar --log kunci.log
```

Image `-ksu-ram` dijalankan dengan program uji sebagai pengganti init Android.
Program itu menulis ke semua jalur, memasang f2fs terenkripsi dan mencoba menembus
penahan, lalu isi disk dibandingkan dari luar VM. Kasusnya `waktu`, `restart`,
`tanpa-modul` dan `tanpa-expdb`:

```bash
python3 "$P/tools/vm/ram.py" $O/image/boot-x666-6.6-ksu-ram.img $O/vm-modules \
    $O/image/vm-ram waktu --log ram.log
```

Uji tulis eMMC pada boot biasa punya kasus `baik`, `hilang` dan `tanpa-expdb`:

```bash
python3 "$P/tools/vm/tulis.py" $O/image/boot-x666-6.6-ksu.img $O/vm-modules \
    $O/image/vm-end baik --log tulis.log
```

Ulangi `ram.py` dan `tulis.py` dengan driver dari
`HSQ=y "$P/tools/vm/modules.sh" $O/lab $O/vm-hsq` supaya eMMC tiruan memakai antrean
perintah seperti di HP. Aturan penjaga RAM diuji di komputer:

```bash
gcc -Wall -o $O/guard "$P/tools/image/ram/guard_test.c" && $O/guard
```

Kabel komputer lalu charger PD dipasang dan dicabut dengan port dan charger
tiruan. Uji ini memastikan jenis charger sampai ke driver USB, catu daya yang
dibaca Android berubah, dan PD tetap pada 5 V dan batas arus papan:

```bash
"$P/tools/vm/fake.sh" $O/lab $O/fake
python3 "$P/tools/vm/typec.py" $O/lab/kernel/arch/arm64/boot/Image $O/image/init \
    $O/image/vm-end $O/image/modules/x666 $O/fake --log typec.log
```

Driver frekuensi GPU dijalankan dengan register, regulator dan firmware MCUPM
tiruan. Semua titik frekuensi dicoba untuk ketiga tabel tegangan. Mali sendiri
tidak ikut diuji:

```bash
python3 "$P/tools/vm/gpu.py" $O/lab/kernel/arch/arm64/boot/Image $O/image/init \
    $O/image/vm-end $O/image/modules/x666 $O/image/dt/x666-merged.dtb $O/fake \
    --log gpu.log
```

VM yang sama menjalankan program yang memakai driver seperti pustaka vendor 4.19:

```bash
python3 "$P/tools/vm/gpu.py" $O/lab/kernel/arch/arm64/boot/Image $O/image/init \
    $O/image/vm-hal $O/image/modules/x666 $O/image/dt/x666-merged.dtb $O/fake \
    --efuse 0 --log hal.log
grep -a uji-hal: hal.0.log
```

Driver codec diuji dengan daemon `vpud` bawaan HP. IOMMU dan larb ditiru, jadi
yang diperiksa adalah pesan antara kernel dan `vpud` serta daftar profil dan level
yang dibaca HAL codec. Uji ini juga membagikan buffer antara dua label SELinux,
mematikan `vpud` saat decoder terbuka dan merekam video dengan GCE tiruan, yang
hanya menyatakan perintah selesai. Isi hasil decode dan encode tidak diuji. Pasang paket
`checkpolicy`. Siapkan direktori berisi `linker`,
`vpud` dan pustaka 32-bit yang dibutuhkannya dari dump, di luar repo:

```bash
python3 "$P/tools/vm/codec.py" $O/lab/kernel/arch/arm64/boot/Image $O/image/init \
    $O/image/vm-codec $O/image/modules/x666 $O/image/dt/x666-merged.dtb $O/fake \
    stock --log codec.log
```

Driver kamera diuji dengan sensor, EEPROM dan lensa tiruan. Pin dan catu dayanya
dibaca dari DTB HP, jadi urutan nyala yang salah membuat sensor tidak terdeteksi:

```bash
python3 "$P/tools/vm/camera.py" $O/lab/kernel/arch/arm64/boot/Image $O/image/init \
    $O/image/vm-camera $O/image/modules/x666 $O/image/dt/x666-merged.dtb $O/fake \
    --log camera.log
```

Penghitung baterai diuji dengan `fuelgauged` bawaan HP dan PMIC tiruan yang dikosongkan,
lalu diisi. Siapkan direktori `stock` seperti untuk codec, berisi `fuelgauged`,
`libfgauge_gm30.so` dan pustaka 32-bit yang dibutuhkannya:

```bash
python3 "$P/tools/vm/baterai.py" $O/lab/kernel/arch/arm64/boot/Image $O/image/init \
    $O/image/vm-baterai $O/image/modules/x666 $O/image/dt/x666-merged.dtb $O/fake \
    stock --log baterai.log
```

Pakai `$O/image/vm-baterai-tanpa` dengan `--tanpa-daemon` untuk menguji kernel tanpa
layanan itu.

Pengiriman firmware sentuh diuji saat memori berurutan habis:

```bash
python3 "$P/tools/vm/sentuh.py" $O/lab/kernel/arch/arm64/boot/Image $O/image/init \
    $O/image/vm-end $O/fake --log sentuh.log
```

Penerjemah perintah layar diuji di komputer oleh `verify/lapisan.py`. Tahap `audit`
sudah menjalankannya.

Uji umum memakai kernel VM dan alat yang sama dengan
[4.19](../archive/4.19/TESTING.md#lapis-4-qemu):

```bash
"$P/tools/vm/build.sh" $O/lab
python3 "$MANIFEST_ROOT/tools/vm/run.py" $O/lab/vm/arch/arm64/boot/Image --erofs
```

Uji fungsi KernelSU perlu modul dengan `KSU_DEBUG`. Modul itu menganggap
program uji sebagai manager, jadi hanya untuk VM:

```bash
KSU_DEBUG=y "$P/tools/image/kernelsu.sh" $O/lab $O/ksu-vm
python3 "$MANIFEST_ROOT/tools/vm/run.py" $O/lab/kernel/arch/arm64/boot/Image --ksu \
    --loader $O/image/init --module $O/ksu-vm/kernelsu.ko --policy precompiled_sepolicy
```
