# CRC dan struct stock

[Rencana M1](PLAN.md#m1--build-dasar) · [Status](STATUS.md) · [Pin](SOURCES.md)

**Modul stock belum bisa dipakai.** Beberapa struct inti stock berbeda dari
basis OPPO, sehingga CRC simbol yang mengacu kepadanya ikut berubah.

## Hasil sementara

Diukur saat build pertama belum selesai. **Ulangi dengan `Module.symvers`.**

| Pemeriksaan | Hasil |
|---|---|
| Ekspor kernel stock | 12.434 |
| Validasi CRC stock terhadap kebutuhan 20 modul | 1.528 dari 1.528 cocok |
| Ekspor yang sudah dibangun | 9.599 |
| CRC cocok / berbeda | 3.435 / 6.164 |

Dalam sampel 22 objek, semua 606 simbol yang berbeda mengacu ke
`task_struct`. Tidak ada simbol berbeda yang bebas dari struct itu. CRC
mencakup isi struct secara berantai, jadi satu field baru mengubah ribuan
simbol, termasuk fungsi yang tidak memakai field tersebut.

## Struct yang berbeda

Offset stock dibaca dari instruksi mesin. Nama field belum diketahui.

| Struct | Basis OPPO | Stock | Bukti |
|---|---|---|---|
| `task_struct` | `thread.cpu_context` di 2736 | 2768 | `cpu_switch_to` |
| `task_struct` | `inherit_types` di 2724, lalu `thread` | Tiga nilai 64 bit di 2728, 2736 dan 2744, lalu satu 32 bit di 2752 | `copy_process` mengosongkannya |
| `mm_struct` | Ukuran 904 | Nilai 64 bit di 904 | `mm_init` mengosongkannya |

Field `task_struct` lain yang diperiksa sampai `inherit_types` berada pada
offset yang sama. `contig_page_data` belum disimpulkan. Jarak ke simbol
berikutnya di stock 9.024 byte, sedangkan struct basis 5.760 byte.

## Langkah berikutnya

1. Cari fungsi stock yang memakai field baru untuk mengetahui kegunaannya.
2. Periksa `pglist_data`, `zone` dan struct jaringan yang dipakai Wi-Fi.
3. Coba nama dan tipe field sampai CRC sama. CRC stock menjadi pemeriksa
   jawabannya karena nama field ikut dihitung.
4. Bila nama asli tidak ditemukan, laporkan pilihan yang tersisa kepada
   pengguna. Jangan mematikan `MODVERSIONS`.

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
