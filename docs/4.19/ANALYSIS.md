# Analisis awal

[Rencana](PLAN.md) · [Sumber dan hash](SOURCES.md)

**Kesimpulan: layak dikerjakan tanpa RE dari nol.** Hasil di halaman ini
berasal dari analisis statis, kecuali [percobaan QEMU](#percobaan-qemu).

## Kecocokan basis OPPO

| Aspek | Stock X666 | Hasil terhadap basis |
|---|---|---|
| Versi | 4.19.191, MT6833 | Sama |
| Config | 1.828 opsi terisi | 86 opsi tidak dikenal. Sisanya tidak berubah |
| DTB dasar | 799 node | Basis 794 node. Selisih terutama baterai, charger, flash, backlight dan tuning USB |
| Compiler | Clang 11.0.1 (r383902), LTO dan CFI | Toolchain yang sama tersedia |

Config diuji dengan `olddefconfig` dan Clang r383902. Versi 4.19.191 yang
sama tidak berarti struct internalnya sama. Lihat [CRC dan struct](ABI.md).

## Perangkat keras dan sumber driver

Nama donor merujuk ke [daftar sumber](SOURCES.md#donor-driver).

| Bagian | Titik awal | Bukti | Kesulitan |
|---|---|---|---|
| Panel TD4375 120 Hz, 1080x2408, lewat jembatan MT6382 | Sudah diport | [Uji banding](TESTING.md#lapis-2-banding-dengan-stock) sama dengan stock | — |
| Touch Omnivision TCM | Sudah diport | [Uji banding](TESTING.md#lapis-2-banding-dengan-stock) sama dengan stock. Uji pabrik dan [beberapa bagian lain](TESTING.md#sentuh) tidak diport | — |
| GC08A3 (depan) | `camellian` | 253 dari 254 pasangan register init sama | Rendah |
| S5KJN1 (utama) | `light`, `evergo` | Tabel register belum dibandingkan | Sedang |
| GC6133 (kedua) | Tidak ditemukan pada cabang yang diperiksa | Perlu RE | Sedang |
| OIS/AF DW9781 | Tidak ditemukan pada cabang yang diperiksa | Simbol ada di stock, pemakaian belum dipastikan | Belum dinilai |
| Flash AW36514 | `gold`, hanya referensi | 8 dari 31 nama fungsi cocok | Rendah |
| Fingerprint `tran_fp` | [FocalTech dari Volla](SOURCES.md#donor-driver), sebagai acuan antarmuka | HP memakai FocalTech FT93xx. Driver ditulis ulang dari kernel stock | Sedang |
| Charger MT6360 | OPPO | HVDCP 2.0, TC30 dan JEITA Transsion tidak ada. RFC TA ada di kernel stock, tetapi chipnya tidak ada di DT | Sedang, berisiko |
| Audio | OPPO | Kontrol `tran_audio` sudah diport | Rendah-sedang |
| exFAT | [Driver mainline](SOURCES.md#exfat) | Sudah ditambahkan. Bukan driver Samsung seperti stock | — |

Kecocokan nama fungsi hanya menunjukkan kemiripan, bukan isi yang sama.

## Modul stock

Vendor memuat 20 modul. Source modul Wi-Fi, Bluetooth, GPS dan FM tidak ada
di OPPO atau cabang Xiaomi yang diperiksa. Modul stock memakai
`4.19.191+ SMP preempt mod_unload modversions aarch64`, jadi pemakaian ulang
bergantung pada CRC. `fpsgo.ko` dan `tran_fre.ko` berlisensi `Proprietary`.

## Simbol kernel

ELF yang disertakan dalam dump memakai base `0x914d000`, sehingga nama
fungsinya menunjuk ke kode yang salah. Buat ulang dengan `vmlinux-to-elf`
dari kernel stock. Base yang benar `0xffffff8008080000`. Offset
`linux_banner` harus sama dengan offset string di `Image`, yaitu `0x178e644`.

Dengan LTO, akhiran `$<hash>` pada fungsi statis dapat dipakai untuk
mengelompokkan fungsi per berkas sumber.

## Percobaan QEMU

`Image` stock dijalankan di QEMU 8.2.2, mesin `virt`, CPU `cortex-a76`.
Tidak ada driver konsol yang cocok, jadi log dibaca dari `__log_buf` di RAM.

- Tanpa perubahan, kernel panic di `ccci_util_init` sekitar 0,4 detik.
- Setelah 14 initcall dilewati pada salinan khusus VM, sekitar 560 initcall
  mulai dijalankan. Kernel lalu jatuh lagi di sekitar driver thermal.
- PID 1 tidak tercapai.
- `initcall_blacklist` tidak bekerja karena CFI membuat alamat initcall
  menunjuk ke jump table.

Image HP tidak praktis diuji langsung di QEMU. Gunakan
[config VM terpisah](TESTING.md#lapis-4-qemu).
