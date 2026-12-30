# Status X666

[Rencana](PLAN.md) · [Analisis](ANALYSIS.md)

**M3 berjalan. Android sudah boot di HP, tetapi [antrean eMMC macet](#antrean-emmc-macet).
Jangan pasang image kandidat sampai masalah ini selesai.**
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
| Boot di HP | Android boot dan `/data` terpasang pada `99fbf8008`, lalu I/O macet |
| Fungsi di HP | **NOT RUN** |
| Status bootloader | Terbuka, dilaporkan pengguna |
| Kecocokan firmware HP dengan dump | Tidak sama. System dan vendor HP X666-GL 230508V1046, basis `boot` X666B-OP 230421V964, dump X666-GL 240611V1062 |
| Uji pemulihan HP | Flash `boot` stock mengembalikan HP normal, data utuh, dilaporkan pengguna |

## Image kandidat

**Jangan dipakai.** Semua image di bawah ini memakai kode eMMC yang sama.

| Image | Commit kernel | Basis | SHA-256 |
|---|---|---|---|
| `boot-x666-4.19.191-20261230-0314.img` | `165e14299` | GL 240611 | `66e846abaca13a0491e73600e4a77775de55addea4f2f778a147f5a02d3fde89` |
| `boot-x666-4.19.191-20261230-0736-basisB.img` | `165e14299` | B-OP 230421 | `417094ba3fc24fe02f3e9de86a3e19e73f2155f78d3d3fc4b9a16969f3bdbeb0` |
| `boot-x666-4.19.191-20261230-0746-basisB.img` | `99fbf8008` | B-OP 230421 | `ea5c5e1f92b254a4a8875b011c44771903a89914e9e31d709761a059b2034fa9` |

## Uji di HP

| Commit | Hasil |
|---|---|
| `165e14299` | Recovery tampil. Android meminta format data karena f2fs menolak opsi `tran_gc` |
| `99fbf8008` | Boot selesai, `/data` terpasang, tidak ada permintaan format. Sentuh terdaftar dan satu siklus layar berhasil. Kemudian I/O macet |

### Antrean eMMC macet

Dalam lima menit terjadi lima timeout, masing-masing diikuti pemulihan:

```
cqhci: timeout for tag 7
Doorbell 0x0000ffff | TCN 0 | Dev queue 0 | Dev Pend 0
running CQE recovery
```

- 16 perintah sudah masuk ke controller, tetapi tidak satu pun sampai ke
  antrean eMMC. Tidak ada galat CRC. Setiap timeout menahan I/O sekitar
  60 detik, cocok dengan Android yang berhenti merespons.
- Timeout pertama terjadi saat layar menyala. Layar mati bukan pemicunya.
- Bit `HALT` pada dump belum bisa dijadikan petunjuk karena pemulihan bisa
  berjalan bersamaan dengan pencetakan register.
- **Penyebab belum diketahui.** Fungsi CQHCI, suspend MSDC, tabel clock dan
  tabel quirk eMMC sama dengan stock.
- Perbedaan nyata di sekitarnya: stock turun dari HS400 bila tuning ulang
  gagal, memberi batas waktu pada `msdc_reset_hw()` dan mencetak register
  MSDC. Ketiganya belum ada di source dan belum terbukti terkait.

### Masalah lain

- `bt_drv_connac1x` gagal karena simbol `wmt_drv` tidak ada, jadi `wmt_drv`
  tidak termuat. Modul dari dump tidak kekurangan simbol dan CRC-nya cocok,
  tetapi modul di HP berasal dari firmware lain dan belum diperiksa.
- Swap tidak aktif walaupun `zram0` ada.
- HAL fingerprint crash berulang karena driver belum diport.

### Koreksi format f2fs

Catatan sebelumnya dan pesan commit `99fbf8008` menyebut format disk sama
dengan stock. **Itu salah.** Alat banding memotong fungsi kernel kita.
Setelah diperbaiki, stock ternyata menyimpan flag inode `0x80` dan satu nilai
16 bit yang tidak dikenal kernel kita. Keduanya tampak terkait file
terkompresi. Port bagian ini sebelum uji berikutnya agar data tidak rusak.
