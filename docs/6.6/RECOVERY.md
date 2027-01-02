# Uji hardware lewat recovery

[Rencana](PLAN.md) · [Status](STATUS.md) · [Uji boot pertama](FLASH.md)

Image berakhiran `-recovery` menjalankan recovery bawaan dengan kernel 6.6.
Recovery memakai layar, sentuh, tombol dan USB tanpa membuka `userdata`, jadi
cocok untuk menguji hardware satu per satu. **Android tidak dijalankan.**

## Perlindungan data

- Sebelum recovery berjalan, loader mengunci eMMC dan semua partisinya menjadi
  baca-saja. Bila ada yang gagal dikunci, recovery tidak dijalankan.
- Di VM, menu hapus data dipilih dengan sengaja. Kernel menolaknya dan isi disk
  tidak berubah. **Tetap jangan memilihnya di HP.**
- Uji kunci juga membuat driver menolak tulisan ke RPMB, penyimpanan aman yang
  tidak tercakup kunci partisi. Uji berhenti bila pengaman itu tidak aktif.
- Jangan menjalankan `blockdev --setrw` atau menulis partisi lewat adb. Akses
  root bisa membuka kunci itu.

Image ini memberi adb akses root dan membuat SELinux permisif. Pakai hanya
untuk uji, lalu pasang kembali `boot` 4.19.

## Jalankan

Siapkan seperti di [uji boot pertama](FLASH.md#siapkan), lalu:

```bash
adb reboot bootloader
fastboot flash boot_a boot-x666-recovery.img
fastboot reboot
```

HP restart sekali lagi dengan sendirinya untuk masuk ke mode recovery. Setelah
menu tampil, biarkan kabel USB terpasang dan jalankan:

```bash
adb devices
adb shell sh /x666/laporan.sh > laporan.txt
```

Salinannya tersimpan di HP sampai restart. Bila berkas di komputer kosong, ambil
dengan `adb pull /tmp/laporan.txt`. Hasil uji GPU juga tercatat di log kernel.

Skrip itu meminta layar disentuh dan tombol volume ditekan selama 15 detik.
Geser naik turun saja. Geseran ke samping dan tombol daya berarti memilih menu.
Jangan pilih apa pun.

Bagian terakhir menguji GPU, biasanya kurang dari satu menit. Skrip mengirim job
kecil ke GPU pada setiap titik frekuensi, lalu memeriksa hasilnya di memori. Hasil yang baik
berbunyi `GPU benar`. Bila GPU gagal, HP bisa restart di tengah uji. Kirim
laporan yang sudah terkumpul beserta log dari fastboot. Hentikan bila HP panas.

### Uji kunci enkripsi

```bash
adb shell sh /x666/kunci.sh > kunci.txt
```

Skrip ini meminta TEE membuka kunci enkripsi yang sudah ada, lalu membaca
`userdata` dengan kunci itu. PIN tidak diperlukan dan isi kunci tidak dicetak.
`KUNCI BENAR` berarti kernel ini bisa membuka data. Salinannya ada di
`/tmp/kunci.txt`.

Log tersimpan lewat crash yang disengaja, lalu HP masuk fastboot sendiri:

- otomatis enam menit sejak recovery dimulai, atau
- saat restart diminta lewat menu atau `adb reboot`. Tunggu minimal satu menit
  setelah menu tampil, supaya laporan keadaan sudah tercatat.

Jangan menahan tombol daya untuk restart, karena log akan hilang. Ambil log
seperti di [uji boot pertama](FLASH.md#ambil-log).

| Yang terlihat | Artinya |
|---|---|
| Menu tampil dan adb terbaca | Layar dan USB bekerja |
| Menu tampil, adb tidak terbaca | Masalah di USB. Log dari fastboot tetap berguna |
| Logo atau layar gelap, adb terbaca | Masalah di layar. Tetap ambil laporan |
| Langsung ke fastboot setelah sekitar 3 menit | Partisi tidak bisa dikunci atau kernel crash |
| Restart terus tanpa henti | Masuk fastboot dengan tombol, lalu pasang `boot` 4.19 |

`laporan.txt`, `kunci.txt` dan log bisa memuat nomor perangkat, jadi jangan dimasukkan ke
repo.
