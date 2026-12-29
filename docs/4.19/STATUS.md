# Status X666

[Rencana](PLAN.md) · [Analisis](ANALYSIS.md)

**M3 berjalan. Driver panel dan sentuh selesai di source, berikutnya uji boot di HP.** Diperbarui 29 Desember 2026.

| Pemeriksaan | Status |
|---|---|
| Kecocokan versi, config dan DT dasar | Selesai secara statis |
| Simbol kernel stock dipulihkan | Selesai, alamat diperiksa |
| `Image` stock di QEMU | Boot sebagian, tidak mencapai PID 1 |
| Config stock dengan Clang r383902 | Hanya 86 opsi yang tidak dikenal hilang. LTO dan CFI aktif |
| Build dari source | Lulus dengan LTO dan CFI pada commit `165e14299`, termasuk flash, panel dan sentuh. Sensor kamera X666 belum disertakan |
| Dua build dari nol (`abafe1bc1`) | Config dan semua CRC identik. Isi `Image` berbeda pada nama internal ThinLTO, penyebabnya belum dipastikan |
| CRC terhadap modul stock | Semua modul konektivitas cocok. [405 simbol driver](ABI.md#hasil) masih berbeda |
| Memuat modul stock | **NOT RUN** |
| Uji banding fungsi dengan stock | Lulus untuk [flash, panel dan sentuh](TESTING.md#lapis-2-banding-dengan-stock). Driver lain **NOT RUN** |
| VM dengan config khusus | Semua [uji VM](TESTING.md#lapis-4-qemu) lulus pada `165e14299`. Varian KASAN dan lockdep terakhir lulus pada `b1a8adc4c` |
| Swap zram di VM saat RAM penuh | Gagal menulis. Terjadi juga pada `abafe1bc1`, jadi bukan akibat perubahan struct. Belum ditangani |
| Uji host parser firmware, batas arus dan suhu | Lulus, lihat [lapis 3](TESTING.md#lapis-3-uji-host) |
| Kernel HP kandidat di QEMU | Berhenti di titik yang sama dengan stock karena hardware MediaTek tidak ada. Tidak ada galat sebelum itu |
| Pengisian daya | Dibatasi 5 V 1 A, Pump Express dan arus PD nonaktif |
| Boot dan fungsi di HP | **NOT RUN** |
| Status bootloader | Terbuka, dilaporkan pengguna |
| Kecocokan firmware HP dengan dump | **NOT RUN** |
| Cadangan dan uji pemulihan HP | **NOT RUN** |

## Image kandidat

Belum pernah dipasang. Ikuti [panduan uji](FLASH.md) sebelum memakainya.

| Image | Commit kernel | SHA-256 |
|---|---|---|
| `boot-x666-4.19.191-20261230-0314.img` | `165e14299` | `66e846abaca13a0491e73600e4a77775de55addea4f2f778a147f5a02d3fde89` |
