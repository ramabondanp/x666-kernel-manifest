# CRC dan struct stock

[Rencana M1](PLAN.md#m1--build-dasar) · [Status](STATUS.md) · [Pin](SOURCES.md)

**CRC semua modul konektivitas stock cocok dengan kernel April 2023 di HP**
sejak commit `a9f03577d`. Memuat modulnya di kernel ini belum diuji.

## Dua versi kernel stock

| Kernel stock | Dipakai | Beda dari `5c9a430d7` | Beda dari `a9f03577d` |
|---|---|---|---|
| 21 April 2023 | HP, dengan vendor 230508V1046 | 538 | **405** |
| 11 Juni 2024 | Dump 240611V1062 | **405** | 538 |

Kernel 2024 memuat perbaikan keamanan `2555283eb40d` yang mengubah
`anon_vma`. Kernel 2023 belum. Perbaikan itu tetap dipertahankan, tetapi field
barunya diletakkan di posisi `degree` dan akhir struct, lalu disembunyikan dari
perhitungan CRC. Offset field lama tidak berubah.

**Akibatnya modul dari firmware 240611 ditolak kernel ini.** Bila firmware HP
diperbarui, kembalikan tata letak `anon_vma` dari upstream.

Daftar simbol yang dibutuhkan diambil dari modul 240611. Modul 230508 sendiri
belum diperiksa langsung.

## Hasil

Tabel ini membandingkan dengan kernel 11 Juni 2024.

| Pemeriksaan | Build dasar `abafe1bc1` | Setelah penyesuaian `dff40a917` |
|---|---|---|
| Ekspor stock yang ada di build | 12.157 dari 12.434 | 12.157 dari 12.434 |
| CRC cocok | 4.474 | **11.753** |
| CRC berbeda | 7.683 | 404 |

| Modul stock | Simbol kernel | Beda sebelumnya | Beda sekarang |
|---|---|---|---|
| `wlan_drv_gen4m.ko` | 295 | 122 | 0 |
| `wmt_drv.ko` | 255 | 90 | 0 |
| `fmradio_drv_mt6631.ko` | 88 | 33 | 0 |
| `bt_drv_connac1x.ko` | 86 | 25 | 0 |
| `gps_drv.ko` | 60 | 24 | 0 |
| `connfem.ko` | 51 | 24 | 0 |
| `wmt_chrdev_wifi.ko` | 38 | 12 | 0 |

Pada `3259e2a37` dua simbol lagi cocok dan satu lagi berbeda, yaitu
`ovt_tcm_add_module`. Tidak ada modul stock yang memakainya.

Sisa simbol yang berbeda berada di driver, terutama Mali, charger, MMC, UFS, LED dan
ION. Hanya dua modul stock yang terkena: `dev_gc.ko` (UFS) dan
`tran_rhi_ko.ko` (MMC). Sembilan modul fitur Transsion masih kekurangan
simbol.

## Definisi yang berbeda

| Struct | Tambahan di stock | Sumber nama |
|---|---|---|
| `anon_vma` | `num_children` dan `num_active_vmas` menggantikan `degree` | Asli, dari upstream `2555283eb40d` |
| `task_struct` | 36 byte milik FRE di 0xaa8 | Pengganti |
| `vm_area_struct` | Dua nilai 64 bit di 0xe0 | Pengganti |
| `hd_struct` | 8 byte setelah `partno` | Pengganti |
| `swap_info_struct` | Tujuh penghitung 32 bit di 0x70 | Pengganti |
| `lruvec` | Nilai 64 bit sebelum `pgdat` | Pengganti |
| `zone` | Set kedua `free_area` (1.144 byte) | Pengganti |
| `super_block` | Satu field di padding setelah `s_pins` | Pengganti |

Offset dibandingkan dengan instruksi stock pada fungsi yang memakai struct
tersebut. Setelah penyesuaian, tidak ada selisih offset pada 28 fungsi
yang diperiksa.

## Modul stock yang tidak terkait konektivitas

CRC hanya diperiksa saat memuat `.ko`. Driver built-in tidak terpengaruh.
`fpsgo.ko`, `met.ko` dan `trace_mmstat.ko` juga cocok. Sepuluh modul fitur
Transsion tidak bisa dimuat, terutama karena fungsi khusus Transsion tidak ada.

## Merge ke 4.19.325

Diukur antara merge 4.19.191 di `android-4.19-stable` (`011b73c995f3`) dan tag
`ASB-2025-01-05_4.19-stable` (`a8bf86a0e0fa`), dengan config HP.

**Merge apa adanya mengubah CRC, sehingga modul konektivitas stock ditolak.**
Dari 315 simbol konektivitas yang tipenya terukur, seluruh perubahan berasal
dari definisi berikut:

| Definisi | Perubahan di 4.19.325 |
|---|---|
| `module` | `using_gplonly_symbols` dihapus |
| `packet_type` | `af_packet_net` disisipkan |
| `pernet_operations` | `pre_exit` disisipkan |
| `block_device_operations` | `media_changed` dihapus, `set_read_only` ditambah |
| `hrtimer_cpu_base` | Bit `online` ditambah |
| `dst_ops`, `bpf_map_ops` | Tanda tangan callback berubah |
| `pneigh_entry` | `flags` melebar dari `u8` ke `u32` |
| `psched_ratecfg` | `mpu` ditambah |
| `pcpu_lstats` | Definisinya kini terlihat |
| `get_random_bytes` | Hanya kata `extern` yang dihapus |

Untuk mempertahankan modul stock, kembalikan susunan lama atau letakkan field
baru di akhir dan sembunyikan dari genksyms setelah offsetnya diperiksa.
`anon_vma` di AOSP sudah memakai cara yang sama dengan kernel ini.

Merge percobaan ke commit `57970586a` konflik di 41 berkas. Hasilnya belum
dikompilasi. **Belum terukur:** 150 simbol lain, terutama milik MediaTek,
assembly dan makro.

## Batas pembuktian

- **CRC yang cocok untuk struct di atas tidak membuktikan isinya sama.**
  Nama pengganti sengaja dipilih agar CRC sama dengan stock. Buktinya adalah
  offset dari biner. Jangan mengganti nama atau tipe field tersebut.
- Field pengganti hanya menyediakan tempat. Fitur Transsion yang memakainya
  belum ada.
- Susunan `free_area` stock berselang-seling per order. Pengganti memakai
  set kedua di belakang set pertama, dengan ukuran total yang sama.
- Tipe pasti di `hd_struct` dan offset pasti di `super_block` belum
  diketahui. Offset field asli keduanya tetap sama dengan stock.

## Cara lokasi ditemukan

CRC dihitung dari teks definisi dan bersifat linear. Panjang tambahan teks
dari 269 pasangan simbol hanya cocok dengan tujuh kelompok definisi. Titik
sisipnya diuji dengan sistem persamaan pada 394 simbol. Semuanya terpenuhi.

| Definisi | Teks tambahan | Sidik jari CRC |
|---|---|---|
| `task_struct` | 269 byte | `0x18e3e680` |
| `vm_area_struct` | 69 byte | `0x14523d79` |
| `super_block` setelah `s_stack_depth` | 51 byte | `0xb95c3528` |
| `lruvec` | 33 byte | `0xa0c45274` |
| `zone` | 87 byte | `0x1f951eb7` |
| `hd_struct` | 23 byte | `0xee3a237d` |
| `swap_info_struct` | 210 byte | `0x036e8d5c` |

Nama asli harus menghasilkan panjang dan sidik jari yang sama. Gunakan tabel
ini untuk menguji nama bila source Transsion ditemukan. Rilis TECNO 6.1 dan
6.6, repo `infinix_x666_kernel` dan `tran_fre.ko` dari LH8n serta CK8n sudah
diperiksa dan tidak memuat nama tersebut.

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
