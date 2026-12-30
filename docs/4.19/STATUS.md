# Status X666

[Rencana](PLAN.md) · [Analisis](ANALYSIS.md)

**M3 berjalan. Android, layar, sentuh dan eMMC bekerja di HP pada `5c9a430d7`.
Perbaikan pemuatan modul Wi-Fi dan Bluetooth menunggu dites.**
Diperbarui 30 Desember 2026.

| Pemeriksaan | Status |
|---|---|
| Kecocokan versi, config dan DT dasar | Selesai secara statis |
| Simbol kernel stock dipulihkan | Selesai, alamat diperiksa |
| `Image` stock di QEMU | Boot sebagian, tidak mencapai PID 1 |
| Config stock dengan Clang r383902 | Hanya 86 opsi yang tidak dikenal hilang. LTO dan CFI aktif |
| Build dari source | Lulus dengan LTO dan CFI pada commit `a9f03577d`, termasuk flash, panel dan sentuh. Sensor kamera X666 belum disertakan |
| Dua build dari nol (`abafe1bc1`) | Config dan semua CRC identik. Isi `Image` berbeda pada nama internal ThinLTO, penyebabnya belum dipastikan |
| CRC terhadap modul stock | Semua modul konektivitas cocok dengan kernel HP. [405 simbol driver](ABI.md#hasil) masih berbeda |
| Memuat modul stock | **NOT RUN** |
| Uji banding fungsi dengan stock | Lulus untuk [flash, panel dan sentuh](TESTING.md#lapis-2-banding-dengan-stock). Driver lain **NOT RUN** |
| VM dengan config khusus | Semua [uji VM](TESTING.md#lapis-4-qemu) lulus pada `a9f03577d`. Varian KASAN dan lockdep terakhir lulus pada `b1a8adc4c` |
| Swap zram di VM saat RAM penuh | Gagal menulis. Terjadi juga pada `abafe1bc1`, jadi bukan akibat perubahan struct. Belum ditangani |
| Uji host parser firmware, batas arus dan suhu | Lulus, lihat [lapis 3](TESTING.md#lapis-3-uji-host) |
| Kernel HP kandidat di QEMU | Berhenti di titik yang sama dengan stock karena hardware MediaTek tidak ada. Tidak ada galat sebelum itu |
| Pengisian daya | Dibatasi 5 V 1 A, Pump Express dan arus PD nonaktif |
| Boot di HP | Lulus pada `5c9a430d7`, satu boot selama 8 menit dengan USB terpasang |
| Fungsi di HP | Layar dan sentuh bekerja. Wi-Fi, Bluetooth, kamera dan fingerprint belum |
| Status bootloader | Terbuka, dilaporkan pengguna |
| Kecocokan firmware HP dengan dump | Tidak sama. System dan vendor HP X666-GL 230508V1046, basis `boot` X666B-OP 230421V964, dump X666-GL 240611V1062 |
| Uji pemulihan HP | Flash `boot` stock mengembalikan HP normal, data utuh, dilaporkan pengguna |

## Image kandidat

**Hanya image pertama yang perlu dites.** Tiga image terakhir punya bug antrean
eMMC, jangan dipakai. MD5 image pertama `144d1f636bd36210f4dd683558906df0`.

| Image | Commit kernel | Basis | SHA-256 |
|---|---|---|---|
| `boot-x666-4.19.191-20261230-0849-basisB.img` | `a9f03577d` | B-OP 230421 | `f5fd378caf15b97b04a225dc960db3b28c483b4acacc53701c47006bfe2612e1` |
| `boot-x666-4.19.191-20261230-0821-basisB.img` | `5c9a430d7` | B-OP 230421 | `41bc745cc318350656674a3406db5c32583da24bcb7f66c0e28198052f2bd7d3` |
| `boot-x666-4.19.191-20261230-0314.img` | `165e14299` | GL 240611 | `66e846abaca13a0491e73600e4a77775de55addea4f2f778a147f5a02d3fde89` |
| `boot-x666-4.19.191-20261230-0736-basisB.img` | `165e14299` | B-OP 230421 | `417094ba3fc24fe02f3e9de86a3e19e73f2155f78d3d3fc4b9a16969f3bdbeb0` |
| `boot-x666-4.19.191-20261230-0746-basisB.img` | `99fbf8008` | B-OP 230421 | `ea5c5e1f92b254a4a8875b011c44771903a89914e9e31d709761a059b2034fa9` |

## Uji di HP

| Commit | Hasil |
|---|---|
| `165e14299` | Recovery tampil. Android meminta format data karena f2fs menolak opsi `tran_gc` |
| `99fbf8008` | Boot selesai, `/data` terpasang, tidak ada permintaan format. Sentuh terdaftar dan satu siklus layar berhasil. Kemudian I/O macet |
| `5c9a430d7` | 0 timeout eMMC dan 0 galat I/O selama 8 menit, layar mati 6 menit lalu menyala. Sentuh aman menurut pengguna. 3 dari 19 modul termuat |

### Modul Wi-Fi dan Bluetooth ditolak

```
wmt_drv: disagrees about version of symbol remap_pfn_range
```

Modul di HP dibuat untuk kernel April 2023, sedangkan CRC kernel ini dicocokkan
dengan kernel Juni 2024. [Penyebab dan perbaikannya](ABI.md#dua-versi-kernel-stock)
ada di `a9f03577d`. **Hasil di HP: NOT RUN.**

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
- `boot` stock di HP yang sama tidak mengalami timeout selama 7 menit dan
  4 kali layar mati.

**Akar masalah:** kernel ini tidak punya patch upstream `92b18252b91d`
("mmc: cqhci: clear HALT state after CQE enable"), sedangkan stock punya.

1. Perintah biasa menghentikan antrean dengan bit `HALT`.
2. eMMC idle, lalu runtime suspend mematikan CQE. Controller MediaTek tetap
   menyimpan `HALT`.
3. Permintaan berikutnya menyalakan CQE dan menandainya aktif tanpa menghapus
   `HALT`. Antrean diam sampai timeout.

Contoh dump di patch upstream juga berasal dari controller MediaTek dengan
`Caps`, `Version` dan `Config` yang sama. Tiga dari lima dump HP menunjukkan
`HALT` aktif. Dua lainnya muncul sekitar 61 detik setelah pemulihan dengan
`HALT` nol. Keduanya diduga akibat lanjutan, tetapi belum terbukti.

**Perbaikan:** `c65a8d4d3`. `__cqhci_enable()` sekarang identik dengan stock
per instruksi, dan [uji HALT](TESTING.md#antrean-emmc) mengulang bug pada kode
lama. Di HP tidak ada timeout selama 8 menit. Suspend penuh tanpa USB dan
beban I/O berat belum diuji.

Stock juga menurunkan kecepatan eMMC bila tuning ulang gagal dan memberi batas
waktu pada `msdc_reset_hw()`. Keduanya belum diport.

### Masalah lain

- Sembilan modul fitur Transsion masih [kekurangan simbol](ABI.md#hasil) dan
  tidak akan termuat. Modul ini tidak dibutuhkan Wi-Fi atau Bluetooth.
- Stock memakai GC f2fs dari `tran_gc_ko`. Kernel ini memakai thread bawaan.
- HAL fingerprint crash berulang dan kamera tidak terdeteksi karena drivernya
  belum diport.
- Swap nol, banjir log `mtk_dbgtop_dfd_timeout` dan `mtk_eara_thermal` juga
  terjadi pada stock di HP ini, jadi bukan regresi.

### Koreksi format f2fs

Catatan sebelumnya dan pesan commit `99fbf8008` menyebut format disk sama
dengan stock. **Itu salah.** Alat banding memotong fungsi kernel kita.
Setelah diperbaiki, stock ternyata menyimpan flag inode `0x80` dan satu nilai
16 bit yang tidak dikenal kernel kita. Keduanya terkait file terkompresi.

- Flag `0x80` sekarang dipertahankan sejak `5c9a430d7`.
- Nilai 16 bit tidak ditulis ulang oleh kernel ini, jadi isinya tetap.
- Algoritma kompresi keempat milik stock masih ditolak. File seperti itu akan
  dianggap rusak saat dibuka. Opsi mount X666 tidak mengaktifkan kompresi.
