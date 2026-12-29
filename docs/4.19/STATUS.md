# Status X666

[Rencana](PLAN.md) · [Analisis](ANALYSIS.md)

**Tahap M1, build dasar berjalan.** Diperbarui 29 Desember 2026.

| Pemeriksaan | Status |
|---|---|
| Kecocokan versi, config dan DT dasar | Selesai secara statis |
| Simbol kernel stock dipulihkan | Selesai, alamat diperiksa |
| `Image` stock di QEMU | Boot sebagian, tidak mencapai PID 1 |
| Config stock dengan Clang r383902 | Hanya 86 opsi yang tidak dikenal hilang. LTO dan CFI aktif |
| Build dari source | Lulus dengan LTO dan CFI pada commit `abafe1bc1`. Sensor kamera dan panel X666 belum disertakan |
| CRC terhadap modul stock | 4.474 cocok, 7.683 [berbeda](ABI.md#hasil-build-dasar) |
| Uji banding fungsi dengan stock | **NOT RUN** |
| VM dengan config khusus | **NOT RUN** |
| Boot dan fungsi di HP | **NOT RUN** |
| Status bootloader | Terbuka, dilaporkan pengguna |
| Kecocokan firmware HP dengan dump | **NOT RUN** |
| Cadangan dan uji pemulihan HP | **NOT RUN** |
