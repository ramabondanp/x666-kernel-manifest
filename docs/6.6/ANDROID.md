# Uji Android dengan kernel 6.6

[Rencana](PLAN.md) · [Status](STATUS.md) · [Uji recovery](RECOVERY.md)

Jalankan dua image ini berurutan. Yang kedua hanya setelah yang pertama berhasil.

| Image | Tulisan ke eMMC | Untuk |
|---|---|---|
| [`-ksu-ram`](#tahap-1-tanpa-menulis) | Ditahan di RAM | Memastikan Android berjalan tanpa risiko pada data |
| [`-ksu`](#tahap-2-boot-biasa) | Langsung, seperti kernel biasa | Uji pemakaian |

## Tahap 1: tanpa menulis

Image berakhiran `-ksu-ram` menjalankan Android dengan kernel 6.6 dan KernelSU.
**Semua tulisan ke eMMC ditahan di RAM dan hilang saat restart.** Isi partisi tidak
berubah, jadi foto, chat dan pengaturan yang dibuat selama uji tidak tersimpan.

### Perlindungan data

| Lapis | Cara kerja |
|---|---|
| Penahan di RAM | Tulisan ke setiap partisi disimpan di RAM dan dibaca kembali dari sana |
| Penjaga eMMC | Perintah tulis, hapus dan kunci yang lolos dari lapis pertama ditolak sebelum sampai ke eMMC |
| RPMB | Driver dan penjaga eMMC menolak tulisan. Membaca tetap boleh |
| Uji sebelum boot | Loader menulis satu blok di `expdb`, partisi log, dan memastikan eMMC tidak berubah. Bila gagal, Android tidak dijalankan |

Batasnya:

- RAM untuk tulisan paling banyak 1 GB. Setelah penuh, aplikasi gagal menyimpan
  dan Android bisa berhenti. Data asli tetap aman.
- Kartu SD hanya dilindungi dari tulisan biasa saat sudah terpasang sebelum boot.
  **Cabut kartu SD sebelum uji.**
- PIN atau pola bisa ditolak, karena TEE mungkin perlu menulis ke RPMB. Jangan
  mencoba berulang kali.
- Video dari kamera dan aplikasi belum bisa diputar lewat codec hardware.
  [Uraian](STATUS.md#boot-android-kedua).

### Siapkan

- **Cadangkan data penting dari Android 4.19.**
- Siapkan `boot` 4.19 yang sekarang bekerja di komputer.
- Cabut kartu SD. Isi baterai sedikitnya 50 persen. Jangan pasang charger selama uji.

### Jalankan

```bash
adb reboot bootloader
fastboot flash boot_a boot-x666-ksu-ram.img
fastboot reboot
```

Jangan mem-flash `vbmeta`, `dtbo` atau partisi lain. Biarkan kabel USB ke
komputer terpasang. Bila adb sudah terbaca, catat log Android sejak awal:

```bash
adb logcat -b all > logcat.txt
```

Bila layar utama muncul, coba sentuh, Wi-Fi, suara dan jaringan seluler.
**Uji berakhir sendiri sepuluh menit sejak modul selesai dimuat.** HP restart
sekali lagi, lalu masuk fastboot. Restart yang diminta lewat menu juga menyimpan
log dan berakhir di fastboot. Jangan menahan tombol daya untuk restart, karena log
akan hilang.

| Yang terlihat | Artinya |
|---|---|
| Layar utama atau layar kunci muncul | Android berjalan |
| Animasi boot terus sampai waktu habis | Ada layanan yang gagal. Log menunjukkan yang mana |
| Masuk fastboot sebelum animasi boot muncul | Kernel crash, init gagal atau pengaman tidak aktif |
| Restart terus tanpa henti | Masuk fastboot dengan tombol, lalu pasang `boot` 4.19 |

Ambil log seperti di [uji boot pertama](FLASH.md#ambil-log). Hentikan bila HP panas.
`logcat.txt` dan `pstore.txt` memuat data pribadi, jadi jangan dimasukkan ke repo.

Untuk mengulang, pasang `boot` 4.19 dulu, lalu flash image ini lagi.

## Tahap 2: boot biasa

**Image `-ksu` menulis langsung ke eMMC dan RPMB, tanpa penahan.** Driver eMMC 6.6
bisa merusak data bila ada bug yang belum ditemukan. **Cadangkan dulu semua data
penting ke luar HP.**

Di setiap boot, sebelum Android jalan, loader menguji driver eMMC:

1. Empat proses menulis, menghapus dan membaca acak 16 MB di `expdb`, partisi log.
   Bagian itu kosong karena bootloader hanya memakai 2 MB terakhir.
2. Hasilnya dibaca ulang lewat disk utuh, beserta 1 MB di kedua sisinya.
3. Isi lama dikembalikan dan diperiksa lagi.

Bila ada yang salah, Android tidak dijalankan. Log disimpan lewat crash, HP restart
dua kali lalu masuk fastboot. Lulus uji ini tidak menjamin semua keadaan aman.

```bash
adb reboot bootloader
fastboot flash boot_a boot-x666-ksu.img
fastboot reboot
```

Cara memakainya selama uji:

- Jangan format data dan jangan mem-flash `vbmeta` atau `dtbo`.
- Untuk pengisian pertama, mulai dari port USB komputer dan pantau suhunya.
- HP mungkin macet saat tidur, karena suspend belum pernah diuji di 6.6. Tahan
  tombol daya sampai restart, lalu catat jam kejadiannya.
- Untuk kembali, flash `boot` 4.19. Data yang ditulis 6.6 tetap ada.

Uji berurutan: rotasi layar dan kecerahan otomatis, telepon dengan sensor dekat,
Bluetooth, GPS, layar mati sepuluh menit, lalu pengisian.
