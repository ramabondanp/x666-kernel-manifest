# Strategi uji

[Rencana](PLAN.md) · [Percobaan awal](ANALYSIS.md#percobaan-qemu)

Lapis 1–4 berjalan tanpa HP dan wajib lulus sebelum image dipasang.

| Lapis | Yang dibuktikan | Yang tidak dibuktikan |
|---|---|---|
| 1. Statis | Config, simbol, CRC, DTB dan ukuran image | Perilaku saat berjalan |
| 2. Banding dengan stock | Hasil port menulis register yang sama | Reaksi hardware |
| 3. Uji host | Logika dan jalur error | Interaksi dengan kernel penuh |
| 4. QEMU | Kernel inti dan patch keamanan | Image HP bisa boot, driver MTK |
| 5. HP | Boot dan fungsi hardware | — |

## Lapis 1: statis

Dijalankan pada setiap build:

- selisih config terhadap stock hanya yang tercatat;
- CRC simbol cocok untuk modul stock yang dipakai;
- DTB identik per byte dengan stock;
- image muat di partisi dan format `boot` sama dengan stock.

## Lapis 2: banding dengan stock

**Metode utama untuk hasil RE, belum dicoba.** Fungsi stock dan hasil port
dijalankan di emulator CPU, misalnya Unicorn, dengan input yang sama.
Panggilan I2C, SPI, DCS, GPIO dan delay diganti pencatat, lalu urutannya
dibandingkan.

- Uji nilai normal, batas dan kegagalan bus.
- Masukkan satu kesalahan sengaja untuk membuktikan uji dapat gagal.
- Perbedaan yang disengaja wajib dicatat beserta alasannya.
- Dump tetap di luar repo. Repo hanya menyimpan skrip.

Sasaran pertama AW36514, lalu panel, charger dan touch.

## Lapis 3: uji host

Kompilasi kode C asli dengan bus tiruan, ASan dan UBSan. Prioritasnya JEITA,
batas arus, parser firmware touch dan pelepasan sumber daya saat gagal.
Source ini tidak memiliki KUnit.

## Lapis 4: QEMU

Bangun kernel kedua dari commit yang sama dengan config khusus VM:

- PL011, virtio dan devtmpfs aktif;
- driver MTK yang wajib hardware nonaktif;
- KASAN dan lockdep aktif pada varian debug.

Uji PID 1, tekanan memori, Binder C, filesystem dan patch keamanan. Pengelola
VM dan pembaca log dari proyek X6871 dapat diadaptasi. Uji Rust Binder, GKI
dan pemuat Single Boot tidak berlaku.

## Lapis 5: HP

1. Pastikan cadangan dan cara pemulihan sudah dicoba.
2. Uji boot, layar, sentuh dan suspend.
3. Ambil log. Pstore aktif di config stock, tetapi belum terbukti di HP.
4. Uji fungsi sesuai tahap di [rencana](PLAN.md#papan-tahap).

Pantau suhu dan arus sejak boot pertama. Hentikan uji bila melewati batas
stock.
