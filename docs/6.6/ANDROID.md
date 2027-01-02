# Uji boot Android pertama

[Rencana](PLAN.md) · [Status](STATUS.md) · [Uji recovery](RECOVERY.md)

Image berakhiran `-ksu-ram` menjalankan Android dengan kernel 6.6 dan KernelSU.
**Semua tulisan ke eMMC ditahan di RAM dan hilang saat restart.** Isi partisi tidak
berubah, jadi foto, chat dan pengaturan yang dibuat selama uji tidak tersimpan.

## Perlindungan data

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

## Siapkan

- **Cadangkan data penting dari Android 4.19.**
- Siapkan `boot` 4.19 yang sekarang bekerja di komputer.
- Cabut kartu SD. Isi baterai sedikitnya 50 persen. Jangan pasang charger selama uji.

## Jalankan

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
