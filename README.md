# Kernel X666

Upaya membangun kembali kernel 4.19 untuk **Infinix HOT 20 5G (X666)**,
MT6833. Versi sekarang 4.19.325 dengan perbaikan dari Linux CIP. Vendor belum terlihat merilis source kernel perangkat ini.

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
| Kartu SD exFAT | 🧪 | Lulus di VM |
| Partisi EROFS | 🧪 | Lulus di VM. Driver aktif di HP, belum ada partisi yang dipasang |
| ADB lewat USB | ✅ | |
| Wi-Fi | ✅ | 5 GHz 802.11ac |
| Telepon dan data seluler | ✅ | Suara panggilan normal, SMS belum dicek |
| GPS | ✅ | Menyala, ketepatan posisi belum dicek |
| Bluetooth | 🧪 | Menyala, belum dipasangkan |
| Radio FM | 🧪 | Modul termuat |
| Speaker | ✅ | |
| Mikrofon | ✅ | Merekam saat video, kualitas belum didengar |
| Earpiece dan headset | 🧪 | Belum dicek satu per satu |
| Internet di GSI Android 16 | ✅ | GSI Android 17 belum diuji |
| Gestur saat layar mati | 🧪 | |
| Lampu flash dan senter | ✅ | Flash untuk kamera depan belum diuji |
| Sensor | 🧪 | |
| Suspend tanpa USB | ✅ | Bekerja dalam pemakaian satu hari, tetapi sering gagal lalu dicoba lagi. Belum dibandingkan dengan stock |
| Pengisian 5 V 1 A | ✅ | Lewat charger dinding, sekitar 34 °C |
| Pengisian 5 V 2 A | ✅ | 15 menit dengan layar mati, puncak 38,4 °C |
| Pengisian USB PD 5 V 3 A | 🧪 | Seperti stock. Lulus uji host |
| Pengisian TC30 dan HVDCP 2.0 | 🧪 | Aktif, arus baterai paling tinggi 2 A. Lulus uji host, belum dicoba dengan charger nyata |
| Kamera depan dan belakang | ✅ | Foto dan video 1080p 30 fps |
| Autofokus | 🧪 | Lensa bergerak, fokus di tempat redup masih buram |
| Fingerprint | ✅ | Bisa membuka HP saat layar mati |
| Root dengan KernelSU | ✅ | Hanya pada image `-ksu`. Manager dan aplikasi yang diizinkan bekerja, modul belum dicek |
| Fitur tambahan Transsion | ❌ | GC, memfusion dan sejenisnya |

Image dan bukti uji ada di [status](docs/4.19/STATUS.md). NFC hanya ada di
seri X666B dan tidak dikerjakan.

## Tentang proyek

Basisnya source kernel OPPO MT6833 dengan versi yang sama. Driver khusus X666
diambil dari donor lain atau ditulis ulang berdasarkan perilaku kernel stock.

- [Rencana dan keputusan terbuka](docs/4.19/PLAN.md)
- [Status saat ini](docs/4.19/STATUS.md)
- [Cara build](docs/4.19/BUILD.md)
- [Semua dokumen](docs/README.md)
- [Aturan kerja](AGENTS.md)

Lisensi: [GPL-2.0-only](LICENSE).
