# Kernel X666

Upaya membangun kembali kernel 4.19.191 untuk **Infinix HOT 20 5G (X666)**,
MT6833. Vendor belum terlihat merilis source kernel perangkat ini.

> **Masih tahap uji, belum untuk pemakaian harian.** Android sudah boot, tetapi
> beberapa fungsi penting belum bekerja.

## Fungsi

✅ bekerja di HP · 🧪 menunggu dites · ❌ belum bekerja

| Fungsi | Status | Catatan |
|---|:---:|---|
| Boot Android dan `/data` | ✅ | Tanpa format data |
| Recovery | ✅ | Tampil, fungsi lain belum diperiksa |
| Layar | ✅ | Mati dan menyala normal |
| Sentuh | ✅ | |
| Penyimpanan eMMC | ✅ | Diuji 8 menit, beban berat belum |
| ADB lewat USB | ✅ | |
| Wi-Fi | 🧪 | Perbaikan pemuatan modul sudah dibuat |
| Bluetooth | 🧪 | Sama dengan Wi-Fi |
| GPS dan radio FM | 🧪 | Sama dengan Wi-Fi |
| Telepon, SMS dan data seluler | 🧪 | |
| Audio | 🧪 | Amplifier speaker belum diport |
| Gestur saat layar mati | 🧪 | |
| Lampu flash | 🧪 | Driver sudah lulus uji banding |
| Sensor | 🧪 | |
| Suspend penuh dan daya baterai | 🧪 | |
| Pengisian 5 V 1 A | 🧪 | Arus dan suhu belum diukur lengkap |
| Pengisian cepat | ❌ | Sengaja dimatikan demi keamanan |
| Kamera | ❌ | Driver sensor belum diport |
| Fingerprint | ❌ | Driver belum diport |
| Fitur tambahan Transsion | ❌ | GC, memfusion dan sejenisnya |

Image dan bukti uji ada di [status](docs/4.19/STATUS.md). NFC hanya ada di
seri X666B dan tidak dikerjakan.

## Tentang proyek

Basisnya source kernel OPPO MT6833 dengan versi yang sama. Driver khusus X666
diambil dari donor lain atau ditulis ulang berdasarkan perilaku kernel stock.

- [Rencana dan keputusan terbuka](docs/4.19/PLAN.md)
- [Status saat ini](docs/4.19/STATUS.md)
- [Semua dokumen](docs/README.md)
- [Aturan kerja](AGENTS.md)

Lisensi: [GPL-2.0-only](LICENSE).
