# Kernel X666

Upaya membangun kernel baru untuk **Infinix HOT 20 5G (X666)**, MT6833. Versi
sekarang **6.6.118** dari Android Common Kernel dengan modul MediaTek. Vendor belum
terlihat merilis source kernel perangkat ini.

> **Masih tahap uji.** Android berjalan dan fungsi utama bekerja, tetapi tidur
> semalaman, baterai satu siklus dan beberapa fungsi lain belum diuji. Belum ada
> rilis untuk umum karena dua repo modulnya masih privat.

## Fungsi

✅ bekerja di HP · 🧪 menunggu dites · ❌ belum bekerja

| Fungsi | Status | Catatan |
|---|:---:|---|
| Boot Android dan `/data` | ✅ | Tanpa format data |
| Recovery | ✅ | |
| Layar | ✅ | |
| Sentuh dan ketuk dua kali | ✅ | |
| Penyimpanan eMMC | ✅ | Beban berat belum diuji |
| Kartu SD exFAT | 🧪 | Lulus di VM |
| ADB lewat USB | ✅ | OTG belum diuji |
| Wi-Fi | ✅ | |
| Sinyal seluler | ✅ | Panggilan belum dicek |
| GPS | ✅ | |
| Bluetooth | 🧪 | |
| Radio FM | 🧪 | |
| Speaker | ✅ | |
| Earpiece dan headset | 🧪 | |
| Getar | ✅ | |
| Sensor cahaya | ✅ | |
| Rotasi dan sensor dekat | 🧪 | |
| Kamera, foto dan video | ✅ | Rekaman panjang belum diuji |
| Lampu flash dan senter | ✅ | |
| Fingerprint | 🧪 | |
| Memutar video | ✅ | |
| Persen baterai | ✅ | Satu siklus penuh belum diuji |
| Pengisian USB PD | ✅ | Arus di bawah 80 persen belum diukur |
| Pengisian TC30 dan HVDCP 2.0 | ❌ | Belum diport |
| Warna layar otomatis (PQ dan AAL) | ❌ | 21 perintah vendor belum ada |
| Tidur semalaman | 🧪 | |
| Root dengan KernelSU | ✅ | Hanya pada image `-ksu` |

Image dan bukti uji ada di [status](docs/6.6/STATUS.md). NFC hanya ada di
seri X666B dan tidak dikerjakan.

## Versi

| Kernel | Keadaan |
|---|---|
| 6.12 | [Lulus uji tanpa HP](docs/6.12/STATUS.md), belum pernah dipasang di HP |
| 6.6 | Dikembangkan |
| 4.19 | [Diarsipkan](docs/archive/4.19/STATUS.md), masih bisa dipakai sebagai cadangan |

## Tentang proyek

Kernelnya mengikuti AOSP. Modul MediaTek berasal dari Motorola dan OPPO. Driver
khusus X666 diambil dari donor lain atau ditulis ulang berdasarkan perilaku kernel
stock.

- [Status saat ini](docs/6.6/STATUS.md)
- [Cara build](docs/6.6/BUILD.md)
- [Semua dokumen](docs/README.md)
- [Aturan kerja](AGENTS.md)

Lisensi: [GPL-2.0-only](LICENSE).
