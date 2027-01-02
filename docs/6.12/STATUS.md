# Status kernel 6.12 X666

[Rencana](PLAN.md) · [Cara build](BUILD.md) · [Status 6.6](../6.6/STATUS.md)

**L1 sampai L3 selesai. Belum pernah dipasang di HP.** Kernel, modul, image dan
semua uji VM lulus. Langkah berikutnya adalah L4, yang butuh HP.
Diperbarui 2 Januari 2027.

## Ringkasan

| Bagian | Hasil |
|---|---|
| Kernel | 6.12.69 dengan CFI, tanpa LTO, dengan [Rust](BUILD.md#rust) |
| Modul | 278 dikemas |
| Ukuran `boot` | Varian KernelSU tersisa 4,0 MB dari 41,9 MB |
| Audit | Semua simbol dan CRC modul cocok dengan kernel dan modul build yang sama |
| DTB | Overlay stock dapat digabung. Bedanya dari 6.6 hanya argumen scheduler, node GCE dan satu node log yang nonaktif |
| Batas pengisian dan data baterai | Sama dengan stock, diperiksa pada setiap build |
| Driver yang belum diport | HVDCP dan TC30, sama seperti di 6.6 |

## Pin

| Sumber | Commit |
|---|---|
| Kernel | AOSP `b6afec5f7f98` ditambah satu [patch F2FS](../../profiles/6.12/patches/common) |
| `x666-kernel_device_modules-6.6`, cabang `6.12` | `00ba66a18ccf`, dari commit MediaTek `30a0466a2be7` |
| `x666-vendor_modules-6.6`, cabang `6.12` | `bc2c770493e0` |
| KernelSU | `803701fe8f6f` ditambah dua [patch](../../profiles/6.12/patches/kernelsu) |

| Image | SHA-256 |
|---|---|
| `boot-x666-6.12-ksu.img` | `8b60aad99a6883e976208b9472c23647efcebc86d7fdf4f1727dc8235d8ce585` |

## Uji

Semua uji memakai QEMU dan driver tiruan. Hasilnya tidak membuktikan image bisa
boot atau hardware bekerja di HP. Penjelasan tiap uji ada di
[status 6.6](../6.6/STATUS.md#uji).

| Uji | Hasil |
|---|---|
| Memuat modul dengan alamat bootloader X666 | 269 termuat. Sembilan butuh hardware, sama seperti di 6.6 |
| Image uji boot, biasa dan dengan modul macet | Lulus |
| Penyerahan idle ke MCUPM | Lulus, dengan satu peringatan dari node tiruan seperti di 6.6 |
| Kunci enkripsi: benar, patch lama, rusak, data salah dan daemon TEE | Lulus |
| Recovery, penahan tulisan RAM dan uji tulis eMMC | Lulus. Uji tulis juga lulus dengan antrean perintah |
| Kabel komputer dan charger PD | Lulus |
| Codec dengan `vpud` bawaan, termasuk merekam 60 gambar | Lulus |
| `/dev/ion`, GED, sensor dan `/dev/ashmem` | Lulus |
| Frekuensi GPU, kamera, sentuh dan penghitung baterai | Lulus |
| Fungsi KernelSU dengan SELinux stock | Lulus, 17 pemeriksaan |
| KASAN: muat modul, Type-C, codec, GPU, GED, kamera dan tulis eMMC | Tidak ada laporan. Modul yang sengaja salah tertangkap |
| Regresi umum kernel, EROFS dan eMMC simulasi di kernel VM | Lulus |
| HP | **NOT RUN** |

KASAN dijalankan sebelum patch KernelSU terakhir. Patch itu hanya mengubah
`kernelsu.ko`.

## Yang ditemukan selama port

| Masalah | Akibat bila dibiarkan | Perbaikan |
|---|---|---|
| CMDQ 6.12 membaca node DT yang tidak ada di MT6833 | Kernel crash saat boot | Node `cmdq-config` dan data platform dari 6.6 |
| Scheduler MediaTek butuh ruang data di setiap task | `scheduler.ko` tidak dimuat | Argumen `android_arch_task_struct_size=512` |
| Cara mengenali IOMMU berubah | `/dev/ion` hilang, jadi video dan kamera mati | Memakai pemeriksaan 6.12 |
| Ashmem ditulis dengan Rust dan mati tanpa pesan | `/dev/ashmem` hilang | Rust di toolchain dan pemeriksaan opsi GKI |
| Tabel sysctl dengan penutup lama ditolak | Dua setelan jaringan modem hilang | Penutup dihapus |
| Hash aturan SELinux berubah | Sebagian aturan modul KernelSU diabaikan | [Patch KernelSU](../../profiles/6.12/patches/kernelsu/selinux-trans-hash.patch) |

## Belum terbukti

- Firmware SSPM, MCUPM, SPM dan SCP lama dengan driver 6.12.
- Layar sungguhan, Wi-Fi, modem, suara, pengisian dan tidur.
- Bug 6.6 yang belum selesai ikut terbawa, misalnya PQ dan AAL.
