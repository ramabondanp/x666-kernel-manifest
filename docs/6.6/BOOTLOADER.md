# Bootloader X666 dan kernel 6.6

[Rencana](PLAN.md) · [Status](STATUS.md) · [Uji boot](FLASH.md)

**Bootloader X666 dapat memuat kernel dan DTB 6.6 tanpa diubah.** Kesimpulan ini
berasal dari pembacaan kode `lk.img` dan boot di QEMU, belum dari HP.

Sumbernya firmware X666-GL 241011V1854, SHA-256 `lk.img`
`aa84cf119b68edcbe6cba0105d38f5d7f1a9a8b4350c8308e6de2b5eaaa928d4`. HP uji
memakai vendor 230508V1046, jadi versi bootloadernya bisa berbeda.

## Batas dan perilaku

| Hal | Perilaku LK | Kernel 6.6 |
|---|---|---|
| Alamat kernel | `0x40080000` | Boot di QEMU dari alamat ini lulus |
| Ukuran kernel setelah dibuka | Paling besar 124 MB | 36,7 MB |
| DTB ditambah DTBO | Paling besar 512 KB | 291 KB |
| Ramdisk | `0x51100000`, paling besar 64 MB | 20,7 MB |
| DTB | Diambil dari `boot`, lalu digabung dengan `dtbo` | DTB kita yang dipakai |
| Driver milik LK | Memakai salinan DTB stock di dalam `lk.img` | Tidak terpengaruh |
| `scp_sramSize` | Dibaca dari DTB kernel sebelum memuat SCP | Ditambahkan di `x666.dts` |
| Log boot | Alamat ramoops dikirim lewat cmdline | Kernel membacanya tanpa node DTB |
| Kernel crash atau watchdog | Log disalin ke partisi `expdb`, lalu dipulihkan ke RAM di boot berikutnya | pstore terbaca dari 4.19 |
| Restart biasa | Log tidak disalin | Uji diakhiri dengan crash yang disengaja |

Kecocokan dengan SSPM, MCUPM, SPM, SCP dan TEE lama belum terjawab. Itu hanya
bisa dilihat di HP.
