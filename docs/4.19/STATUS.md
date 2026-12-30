# Status X666

[Rencana](PLAN.md) · [Analisis](ANALYSIS.md)

**M3 berjalan. Di HP, kernel sudah boot sampai recovery. Android belum masuk
karena `/data` ditolak, dan [perbaikannya](#uji-di-hp) menunggu dites.**
Diperbarui 30 Desember 2026.

| Pemeriksaan | Status |
|---|---|
| Kecocokan versi, config dan DT dasar | Selesai secara statis |
| Simbol kernel stock dipulihkan | Selesai, alamat diperiksa |
| `Image` stock di QEMU | Boot sebagian, tidak mencapai PID 1 |
| Config stock dengan Clang r383902 | Hanya 86 opsi yang tidak dikenal hilang. LTO dan CFI aktif |
| Build dari source | Lulus dengan LTO dan CFI pada commit `99fbf8008`, termasuk flash, panel dan sentuh. Sensor kamera X666 belum disertakan |
| Dua build dari nol (`abafe1bc1`) | Config dan semua CRC identik. Isi `Image` berbeda pada nama internal ThinLTO, penyebabnya belum dipastikan |
| CRC terhadap modul stock | Semua modul konektivitas cocok. [405 simbol driver](ABI.md#hasil) masih berbeda |
| Memuat modul stock | **NOT RUN** |
| Uji banding fungsi dengan stock | Lulus untuk [flash, panel dan sentuh](TESTING.md#lapis-2-banding-dengan-stock). Driver lain **NOT RUN** |
| VM dengan config khusus | Semua [uji VM](TESTING.md#lapis-4-qemu) lulus pada `99fbf8008`. Varian KASAN dan lockdep terakhir lulus pada `b1a8adc4c` |
| Swap zram di VM saat RAM penuh | Gagal menulis. Terjadi juga pada `abafe1bc1`, jadi bukan akibat perubahan struct. Belum ditangani |
| Uji host parser firmware, batas arus dan suhu | Lulus, lihat [lapis 3](TESTING.md#lapis-3-uji-host) |
| Kernel HP kandidat di QEMU | Berhenti di titik yang sama dengan stock karena hardware MediaTek tidak ada. Tidak ada galat sebelum itu |
| Pengisian daya | Dibatasi 5 V 1 A, Pump Express dan arus PD nonaktif |
| Boot di HP | Recovery tampil pada `165e14299`. Android meminta format data |
| Fungsi di HP | **NOT RUN** |
| Status bootloader | Terbuka, dilaporkan pengguna |
| Kecocokan firmware HP dengan dump | `boot` HP berasal dari X666B-OP 230421V964, dump dari X666-GL 240611V1062. DTB dan fstab identik |
| Uji pemulihan HP | Flash `boot` stock mengembalikan HP normal, data utuh, dilaporkan pengguna |

## Image kandidat

Ikuti [panduan uji](FLASH.md) sebelum memakainya.

| Image | Commit kernel | Basis | SHA-256 |
|---|---|---|---|
| `boot-x666-4.19.191-20261230-0314.img` | `165e14299` | GL 240611 | `66e846abaca13a0491e73600e4a77775de55addea4f2f778a147f5a02d3fde89` |
| `boot-x666-4.19.191-20261230-0736-basisB.img` | `165e14299` | B-OP 230421 | `417094ba3fc24fe02f3e9de86a3e19e73f2155f78d3d3fc4b9a16969f3bdbeb0` |
| `boot-x666-4.19.191-20261230-0746-basisB.img` | `99fbf8008` | B-OP 230421 | `ea5c5e1f92b254a4a8875b011c44771903a89914e9e31d709761a059b2034fa9` |

## Uji di HP

Dua image `165e14299` memberi hasil yang sama: menu recovery tampil, tetapi
Android berhenti dan recovery meminta format data. Mengganti basis `boot`
tidak mengubah hasil, jadi penyebabnya ada di kernel.

- **Penyebab yang ditemukan:** fstab stock memasang `/data` dengan opsi
  `tran_gc` buatan Transsion. f2fs kita menolak opsi itu dengan `EINVAL`.
  Uji VM mereproduksinya:

  ```
  F2FS-fs (vdb): Unrecognized mount option "tran_gc" or missing value
  ```

- **Perbaikan:** `99fbf8008` menerima opsi tersebut dan memakai thread GC
  bawaan. Stock juga memakai thread bawaan bila modul `tran_gc_ko` tidak
  dimuat.
- **Format disk:** banding fungsi f2fs dan fscrypt dengan stock tidak
  menemukan perbedaan format. Selisihnya ada pada pemeriksaan `WARN`, ioctl
  dan jadwal GC.
- **Belum terbukti di HP.** Log dari HP belum ada, jadi bisa saja masih ada
  penyebab lain sesudahnya.
