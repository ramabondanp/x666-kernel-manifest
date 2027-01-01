# Uji boot 6.6 pertama (K3)

[Rencana](PLAN.md) · [Status](STATUS.md) · [Bootloader](BOOTLOADER.md)

**Pakai hanya image berakhiran `-probe`.** Image ini tidak menjalankan Android
dan tidak me-mount partisi apa pun, jadi `userdata` tidak disentuh. Image 6.6
lainnya belum boleh dipasang.

## Siapkan

- Cadangkan data penting.
- Siapkan `boot` 4.19 yang sekarang bekerja di komputer.
- Baterai sedikitnya 50 persen. Jangan pasang charger selama uji, kabel USB
  hanya ke komputer.

## Jalankan

```bash
adb reboot bootloader
fastboot getvar current-slot
fastboot flash boot_a boot-x666-probe.img
fastboot reboot
```

Ganti `boot_a` bila slot aktif adalah `b`. Jangan mem-flash `vbmeta`, `dtbo`
atau partisi lain.

Image menunggu 90 detik, lalu meminta HP masuk ke fastboot sendiri.

| Yang terlihat | Artinya |
|---|---|
| Masuk fastboot sendiri setelah sekitar 2 menit | Kernel berjalan dan modul selesai dimuat |
| Restart beberapa kali, lalu masuk fastboot | Ada modul yang crash dan dilewati. Semuanya tercatat di log |
| Belum masuk fastboot setelah 10 menit | Masuk fastboot dengan tombol |

Layar boleh tetap di logo atau gelap.

### Bila kernel crash

Biarkan HP restart sendiri. Boot berikutnya membaca log dari RAM, melewati modul
yang sedang dimuat saat crash, lalu mencoba sisanya. Modul yang macet 40 detik
juga dihentikan dengan restart. Setelah enam percobaan HP langsung ke fastboot.

Sekitar 10 KB log terakhir dari tiap percobaan disimpan di pmsg. Kernel 4.19
tidak bisa membaca pmsg dari 6.6 karena letaknya berbeda 4 KB, jadi isinya
dicetak ulang ke log konsol setelah semua modul dimuat. Modul yang
dilewati belum tentu penyebabnya, karena driver lain bisa berjalan bersamaan.

## Ambil log

Pasang kembali `boot` 4.19 **tanpa mematikan HP dulu**, karena log disimpan di
RAM:

```bash
fastboot flash boot_a boot-4.19.img
fastboot reboot
adb shell su -c 'cat /sys/fs/pstore/*' > pstore.txt
```

Ambil log di menit pertama setelah Android menyala. Log bisa memuat nomor
perangkat, jadi jangan dimasukkan ke repo.

**Hentikan uji bila HP terasa panas.** Tahan tombol daya sampai mati, lalu
pasang `boot` 4.19 dari fastboot.
