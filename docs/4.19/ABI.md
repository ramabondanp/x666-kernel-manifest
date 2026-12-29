# CRC dan struct stock

[Rencana M1](PLAN.md#m1--build-dasar) · [Status](STATUS.md) · [Pin](SOURCES.md)

**Modul stock belum bisa dipakai.** Beberapa struct inti stock berbeda dari
basis OPPO, sehingga CRC simbol yang mengacu kepadanya ikut berubah.

## Hasil build dasar

Diukur dari `Module.symvers` build commit `abafe1bc1`.

| Pemeriksaan | Hasil |
|---|---|
| Ekspor kernel stock | 12.434 |
| Validasi CRC stock terhadap kebutuhan 20 modul | 1.528 dari 1.528 cocok |
| Ekspor stock yang ada di build | 12.157 |
| CRC cocok / berbeda | 4.474 / 7.683 |

| Modul stock | Simbol kernel | CRC berbeda | Belum ada |
|---|---|---|---|
| `wlan_drv_gen4m.ko` | 295 | 122 | 0 |
| `wmt_drv.ko` | 255 | 90 | 0 |
| `fmradio_drv_mt6631.ko` | 88 | 33 | 0 |
| `bt_drv_connac1x.ko` | 86 | 25 | 0 |
| `gps_drv.ko` | 60 | 24 | 0 |
| `connfem.ko` | 51 | 24 | 0 |
| `wmt_chrdev_wifi.ko` | 38 | 12 | 0 |

Semua simbol kernel yang dibutuhkan modul konektivitas tersedia. Penghalang
yang diketahui tinggal CRC. Sembilan modul fitur Transsion masih kekurangan
simbol.

Dalam sampel 22 objek, semua 606 simbol yang berbeda mengacu ke
`task_struct`. Tidak ada simbol berbeda yang bebas dari struct itu. CRC
mencakup isi struct secara berantai, jadi satu field baru mengubah ribuan
simbol, termasuk fungsi yang tidak memakai field tersebut.

## Struct yang berbeda

Offset stock dibaca dari instruksi mesin.

| Struct | Basis OPPO | Stock | Bukti |
|---|---|---|---|
| `task_struct` | Berakhir di `inherit_types` (2724), lalu `thread` | Field milik FRE di 2728 sampai 2763, lalu `thread` | `copy_process`, `cpu_switch_to` dan `tran_fre.ko` |

FRE adalah fitur Transsion (`CONFIG_TRAN_FRE`). Field lain yang diperiksa
berada pada offset yang sama. `contig_page_data` belum disimpulkan.

**Koreksi:** `mm_struct` sebelumnya ditulis memiliki field tambahan di 904.
Nilai itu adalah `cpu_bitmap[]` dari kernel asli, jadi bukan perbedaan.

## Panjang teks yang hilang

CRC dihitung dari teks definisi dan bersifat linear. Dua simbol dengan
akhir teks yang sama mengungkap berapa byte teks yang ditambahkan stock.
Model ini menghitung ulang 129 dari 129 CRC basis dengan benar.

| Simbol yang memakai | Tambahan teks |
|---|---|
| `rw_semaphore` | 269 byte |
| `mutex`, `irqaction` | 338 byte |
| `cred` | 389 byte |
| `device`, `gendisk` | 412 byte |
| `sk_buff`, `net_device` | 509 byte |
| `regulator`, `wakeup_source` | 719 byte |
| `inode`, `page` | 742 byte |
| `task_struct`, `mm_struct` di `kernel/fork.c` | 785 byte |
| `kobject`, `kset` | 0 byte |

Hasilnya sama untuk setiap pasangan dalam satu kelompok. Selisih antar
kelompok menunjukkan ada definisi lain yang berbeda selain field FRE.
Letaknya belum diketahui.

## Pencarian nama field

| Sumber | Hasil |
|---|---|
| Rilis TECNO 6.1 dan 6.6, serta modul Transsion 6.1 | Tidak ada field FRE di `sched.h` atau driver FRE |
| `infinix_x666_kernel` di GitHub | Port dari source OPPO, bukan source Infinix. Tidak ada FRE |
| `tran_fre.ko` TECNO LH8n dan CK8n (5.10) | Keluarga driver yang sama, versi lebih baru, tanpa BTF atau info debug |

## Langkah berikutnya

1. Temukan definisi lain yang berbeda dan pastikan layoutnya dari biner.
2. Putuskan cara menyamakan CRC bila nama asli tetap tidak ditemukan.
   Jangan mematikan `MODVERSIONS`.

## Mengulang pemeriksaan

`Image` dan ELF bersimbol dibuat dari [dump stock](SOURCES.md#firmware-stock)
di luar repo.

```bash
nm stock.elf > stock.nm
python3 tools/stock-crc.py Image stock.nm > stock.symvers
python3 tools/compare-crc.py stock.symvers out/Module.symvers modul-stock/
```

Argumen kedua `compare-crc.py` juga menerima direktori build LTO yang belum
selesai.
