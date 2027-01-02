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

**Metode utama untuk hasil RE, terbukti pada flash dan panel.** Kode stock dan hasil
port dijalankan di Unicorn dengan kernel tiruan yang sama. Urutan I2C, pin,
jeda, timer dan nilai balik harus sama.

- Driver dipanggil lewat callback yang ia daftarkan sendiri, jadi nama
  fungsi internal boleh berbeda.
- Panggilan kernel tanpa pengganti menghentikan uji.
- Uji nilai normal, batas dan kegagalan bus.
- Mutasi yang sengaja salah wajib terdeteksi. Mutasi hanya dinilai bila
  driver aslinya sudah sama dengan stock.
- Perbedaan yang disengaja wajib dicatat beserta alasannya di skrip.
- Dump tetap di luar repo. Repo hanya menyimpan skrip.

```bash
python3 tools/stock-diff/aw36514.py Image stock.nm \
  KERNEL/drivers/misc/mediatek/flashlight/flashlights-aw36514.c out/
```

Panel memakai `tools/stock-diff/td4375.py` dengan argumen yang sama dan
source `panel-tianma-td4375-vdo-120hz.c`. Sentuh memakai
`tools/stock-diff/ovt_tcm.py` dengan direktori `omnivision_tcm`. Tambahkan
`--firmware hdl_firmware.img` untuk memakai firmware asli dari dump.

Skrip kamera, lensa dan sidik jari memakai argumen berbeda, dengan `KERNEL` sebagai akar
source:

```bash
python3 tools/stock-diff/imgsensor.py Image stock.nm KERNEL out/
```

`out/` adalah direktori build yang sudah mengompilasi driver tersebut. Skrip
membutuhkan paket Python `unicorn` serta Clang r383902 di `PATH`.

| Driver | Skenario | Akses hardware dibandingkan | Mutasi terdeteksi | Beda disengaja |
|---|---|---|---|---|
| AW36514 / OCP81373 | 68 | 2.568 | 9 dari 9 | 5 |
| Panel TD4375 dan bias OCP2130 | 57 | 7.910 | 15 dari 15 | 4 |
| Sentuh Omnivision TCM, firmware buatan | 45 | 8.811 | 23 dari 23 | 2 |
| Sentuh Omnivision TCM, firmware asli | 22 | 3.552 | 23 dari 23 | 2 |
| Amplifier speaker, `tran_audio.py` | 162 | 8.408 kejadian | 8 dari 8 | 0 |
| Sensor S5KJN1, `imgsensor.py` | 52 | 7.010 kejadian | 10 dari 10 | 4 |
| Sensor GC08A3, `imgsensor.py` | 52 | 4.661 kejadian | 7 dari 7 | 3 |
| Sensor GC6133, `imgsensor.py` | 9 | 1.722 kejadian | 3 dari 3 | 0 |
| Urutan daya kamera, `imgsensor_power.py` | 105 | 4.476 kejadian | 6 dari 6 | 2 |
| Lensa AW8601W, `aw8601w.py` | 203 | 4.820 kejadian | 10 dari 10 | 3 |
| Sidik jari FocalTech, `tran_fp.py` | 210 | 11.218 kejadian | 17 dari 17 | 4 |
| Pengisian TC30 dan HVDCP 2.0 | 426 | 13.469 kejadian | 22 dari 22 | [Ada](#pengisian-cepat) |
| Pengisian USB PD, `pdc.py` | 428 | 14.191 kejadian | 10 dari 10 | [Ada](#pengisian-cepat) |

Uji amplifier, kamera dan sidik jari memakai kernel April 2023 dari HP, bukan dari dump.

### Antrean eMMC

`tools/stock-diff/cqhci.py KERNEL out/ Image stock.nm` menyalakan CQE saat
bit `HALT` masih aktif. Stock dan kernel ini harus menghapus `HALT`. Kode tanpa
perbaikan wajib gagal. Register ditiru dengan memori biasa.

### Kecepatan baca eMMC

`tools/baca-emmc.c` mengukur latensi baca acak 4K dan kecepatan baca
berurutan. Alat ini hanya membaca dan perlu root. Ukur kedua kernel tiga kali
dengan layar menyala, tanpa aplikasi berat, lalu bandingkan mediannya:

```bash
adb push baca-emmc /data/local/tmp/
adb shell su -c "chmod 755 /data/local/tmp/baca-emmc"
adb shell su -c /data/local/tmp/baca-emmc
```

### Perbedaan yang disengaja

Pada driver flash, perbedaan yang disengaja memperbaiki kesalahan stock:

- Bila ID chip gagal dibaca atau tidak dikenal, stock menulis nilai acak ke
  register arus. Port tidak menulis apa pun.
- Stock menambah hitungan pemakaian saat driver dimatikan, sehingga chip
  tetap menyala setelah proteksi baterai aktif atau setelah uji strobe.
- Bila register boost gagal dibaca saat probe, port tidak menulisnya.

Stock menulis register sebelum pin aktif dinaikkan. Urutan ini dipertahankan
dan perlu dicek di HP.

Pada panel, uji mencakup perintah DSI, level pin, tegangan, jeda, tiga mode
refresh dan semua parameter pengendali layar. Yang sengaja berbeda:

- pin langsung diturunkan tanpa pulsa tinggi sesaat;
- panel tidak dianggap siap bila perintah init gagal, jadi bisa dicoba lagi;
- jeda sleep dilewati bila perintah mati tidak terkirim;
- regulator dimatikan lagi bila panel gagal menyala.

### Sentuh

Kernel tiruan menjalankan driver sentuh dengan thread, IRQ, workqueue, mutex
dan waktu tiruan. Chip tiruan menerima unduhan firmware dan mengirim laporan
sentuhan sesuai format yang diminta driver.

- **Diuji:** boot, sampai 10 jari, suspend, resume, gesture, sysfs, firmware
  rusak atau tidak ada, dan chip yang diam. Pelepasan driver diuji pada port saja.
- Firmware asli X666 memakai **bootloader ROM**. Jalur bootloader F35 juga
  sama dengan stock.
- Isi model chip berasal dari kode driver, bukan dari pengukuran chip nyata.

Yang sengaja berbeda dari stock:

| Bagian | Port |
|---|---|
| `/proc/gesture_function` | Kode yang tidak dikirim chip ditolak dengan `-EINVAL`. Isi yang dibaca hanya gesture nyata, bukan yang baru diatur |
| `/proc/gesture_state` | Hanya baca |
| Berkas versi firmware dan vendor | Hanya baca. Panel selain TD4375 terbaca `unknow` |
| Perangkat input | Hanya mendaftarkan `KEY_F13`. Stock juga mendaftarkan tombol dan perangkat input yang tidak dipakai |
| Pelepasan driver dan jalur gagal | Pekerjaan tertunda dihentikan dulu dan sumber daya dilepas |
| Debounce GPIO | Hanya diatur bila ada di DT |

Tidak diport: uji pabrik, dukungan NT36xxx, `lcm_hbm_state` dan log tiap
sentuhan. Dampaknya hanya diperkirakan dari kode dan perlu dicek di HP.

### Kamera

Semua perintah yang dikirim HAL ke driver sensor dijalankan pada kode stock dan
port. Yang dibandingkan adalah register, jeda, struktur keluaran dan data
kalibrasi. Yang sengaja berbeda:

| Bagian | Port |
|---|---|
| Pengiriman register gagal | Diulang tiga kali. Stock mengulang tanpa batas |
| Panjang frame pada fps sangat rendah | Dibatasi. Stock memotong nilainya ke 16 bit |
| Data lens shading | Ukuran baca dibatasi sesuai buffer |
| Orientasi S5KJN1 | Tetap. Stock memakai sisa nilai mode sebelumnya |
| OTP GC08A3 | Dinyalakan sekali untuk semua grup |
| Daya AVDD | Kamera depan tidak ikut dihitung. Di stock, AVDD kamera belakang bisa tertinggal menyala. Jeda dapat 2 ms lebih lama |
| Init lensa | Langsung ke alamat chip. Stock memakai alamat dari DT saat pertama dibuka |
| Gerak lensa gagal | Dilaporkan gagal. Stock melapor berhasil |

Uji ini tidak membuktikan gambar, jalur MIPI, autofokus atau warna.

### Pengisian cepat

`dpdm_ta.py` memakai argumen kamera dan butuh `out/` dengan
`MTK_DPDM_TA_SUPPORT`. Charger tiruan menaikkan VBUS bila diminta dengan benar,
kadang gagal, turun sendiri, atau dicabut di tengah deteksi. Tegangan, arus,
MIVR, jeda dan status dibandingkan pada setiap putaran. Yang sengaja berbeda:

| Bagian | Port |
|---|---|
| Pengisian tegangan tinggi dilarang | Tegangan tidak dinaikkan sama sekali |
| Charger USB PD | Tidak pernah diminta menaikkan tegangan lewat D+/D- setelah kontrak PD ada |
| VBUS belum turun | Ditunggu 250 ms sebelum dibaca ulang. Stock langsung membaca lagi |
| Kabel dicabut | Status TC30 dan HVDCP direset sebelum mencari charger. Stock membiarkan status lama HVDCP bila TC30 ditemukan |
| Batas akhir | Arus diperiksa lagi setelah semua jalan pintas |

`pdc.py` membandingkan tegangan dan arus yang diminta ke charger USB PD, MIVR
dan status. Tambahkan `--basic` untuk `out/` dengan `MTK_CHARGER_BASIC_CURRENT`
seperti di HP. Port kembali ke 5 V dalam dua keadaan yang di stock bisa
melewati batas DT: kontrak awal di atas 5 V, dan charger yang mengubah daftar
dayanya tanpa dicabut.

Uji ini tidak membuktikan reaksi charger dan MT6360 nyata. Batas akhir diuji di
[host](#lapis-3-uji-host), bukan oleh skrip ini.

### Banding instruksi

Untuk kode yang juga ada di donor, instruksi tiap fungsi dibandingkan dengan
stock karena compiler dan flag-nya sama. Offset struct dan nomor baris
diabaikan. Hasil pada jalur layar:

| Bagian | Hasil terhadap stock |
|---|---|
| Jembatan MT6382, PLL MIPI dan DSC | Setelah dua perbaikan, `bdg_common_init` identik |
| DSI | Stock punya satu callback panel tambahan yang tidak dipakai TD4375, jadi tidak diport |
| Backlight PWM | Sama, ditambah batas 95% dan level awal 808 |

Uji ini tidak membuktikan reaksi chip, isi log atau penguncian. Batas suhu
pengisian dibandingkan lewat [uji host](#lapis-3-uji-host).

## Lapis 3: uji host

Fungsi C diambil utuh dari source kernel, lalu dijalankan dengan ASan dan
UBSan. Source ini tidak memiliki KUnit.

```bash
python3 tools/host/ovt_firmware.py KERNEL/drivers/input/touchscreen/omnivision_tcm/omnivision_tcm_zeroflash.c
python3 tools/host/charge_limit.py KERNEL/drivers/power/supply/mediatek/charger/mtk_switch_charging.c --basic
python3 tools/host/charge_limit.py KERNEL/drivers/power/supply/mediatek/charger/mtk_switch_charging.c
python3 tools/host/jeita.py KERNEL/drivers/power/supply/mediatek/charger/mtk_charger.c \
    --stock STOCK_IMAGE --symbols STOCK_SYMBOLS
```

| Uji | Hasil |
|---|---|
| Parser firmware sentuh | 5.102 image lulus, termasuk firmware asli. Versi sebelum perbaikan crash pada image rusak |
| Batas HVDCP 2.0 dan TC30 | Input paling tinggi 2 A dan 2,4 A, baterai 3,15 A pada 1.152.000 keadaan. Dengan `MTK_CHARGER_BASIC_CURRENT` baterai tetap paling tinggi 2 A. Uji ini menemukan bahwa arus paksa dari debug dan `usb_unlimited` melewati batas itu. Batasnya kini diperiksa lagi di akhir |
| Batas arus | Baterai paling tinggi 2 A, atau 3 A dari USB PD, dan input 3 A pada 17.280.000 keadaan. Tanpa `MTK_CHARGER_BASIC_CURRENT` arus baterai bisa mencapai 3 A. Batas suhu selalu menurunkan arus, tidak pernah menaikkan |
| Batas suhu | 49.686 perubahan suhu benar. Pengisian berhenti di 0 °C ke bawah dan mulai 55 °C, seperti kernel stock |
| Batas suhu dibanding stock | 454 langkah sama: keadaan, izin mengisi, tegangan dan arus. Empat dari empat kesalahan buatan tertangkap. Setelah panas berlebih, stock mengisi lagi tepat di 50 °C, port baru di bawahnya |

Belum diuji di sini: pembacaan suhu dari NTC, reaksi chip charger dan
pelepasan sumber daya saat probe gagal.

## Lapis 4: QEMU

Kernel kedua dibangun dari commit yang sama dengan [config VM](../../../tools/vm/vm.config),
tanpa driver MediaTek. **Image ini tidak boleh dipasang di HP.**

```bash
tools/vm/build.sh KERNEL out-vm
python3 tools/vm/run.py out-vm/arch/arm64/boot/Image
```

Tambahkan `debug` di akhir perintah build untuk KASAN dan lockdep. Mesin
membutuhkan `qemu-system-aarch64`, `f2fs-tools`, `cpio` dan
`aarch64-linux-gnu-gcc`. Varian debug berjalan sekitar 5 menit.

| Uji di PID 1 | Yang diperiksa |
|---|---|
| `anon_vma` | `fork` bertingkat, pemecahan vma dan isi memori setelahnya |
| `binder` | Satu transaksi dan balasan lewat binderfs |
| `bpf array` | Semua elemen peta BPF bisa ditulis dan batasnya dijaga |
| `swap zram` | 192 MB di cgroup 64 MB, isi dibaca kembali |
| `zram lz4` | 64 MB ditulis dan dibaca kembali dengan kompresor LZ4 |
| `ext4`, `f2fs` | Tulis, lepas, pasang lagi dan baca |
| `f2fs opsi data` | Uji yang sama dengan opsi mount `/data` dari fstab stock |

Tambahkan `--exfat` untuk menguji exFAT saja. Uji ini memakai opsi mount vold
dan boleh berjalan bersamaan dengan uji lain. Mesin membutuhkan `exfatprogs`.
Dengan kernel KASAN, bagi menjadi beberapa VM agar lebih cepat, misalnya
`--part 0 3`, `--part 1 3` dan `--part 2 3`. Ketiganya harus lulus.

Uji exFAT dengan LTO wajib di setiap build untuk HP. Dengan KASAN, uji exFAT
hanya wajib bila perubahan menyentuh salah satu dari ini:

- driver exFAT
- VFS, manajemen memori, block layer atau eMMC
- merge versi kernel

Uji regresi dan KernelSU dengan KASAN tetap wajib di setiap build. Bila uji
exFAT dengan KASAN dilewati, catat **NOT RUN** di status.

| Uji exFAT | Yang diperiksa |
|---|---|
| `exfat` | Tulis, lepas, pasang lagi dan baca. `fsck.exfat` di host tidak menemukan kesalahan |
| `exfat berkas` | 300 nama panjang dengan huruf non-Latin, ganti nama, potong berkas, izin dan pemilik |
| `exfat rusak` | Rantai cluster melingkar ditolak. 150 disk yang dirusak acak tidak membuat kernel macet |

Tambahkan `--erofs` untuk menguji EROFS saja. Uji ini membutuhkan
`erofs-utils` dan dijalankan sebagai root agar xattr bisa dibuat. `--part` juga
berlaku. Uji dengan LTO wajib di setiap build untuk HP. Uji dengan KASAN wajib
bila driver EROFS, pustaka LZ4, VFS, manajemen memori atau block layer berubah.

| Uji EROFS | Yang diperiksa |
|---|---|
| `erofs polos`, `erofs lz4`, `erofs lz4 64K`, `erofs lz4 lama` | Hash 200 berkas dari kompresor resmi, dibaca berurutan, dengan potongan ganjil dan lewat page fault. Sisa halaman terakhir harus nol. Izin, xattr `security.` dan `user.`, symlink panjang dan direktori berisi 1500 nama |
| `erofs tanpa cache`, `erofs readahead` | Uji yang sama dengan opsi cache lain |
| `erofs tolak` | Image dengan fitur yang belum didukung ditolak dengan `EINVAL` |
| `erofs rusak` | 200 image yang dirusak acak tidak membuat kernel macet atau salah memori |

Setiap image juga dibaca lima proses sekaligus sementara cache terus dibuang.

Tambahkan `--mmc` untuk menguji inti MMC pada kartu SD QEMU. Kernelnya
memerlukan `mmc.config`, misalnya `build.sh KERNEL out debug mmc`. Uji ini wajib
bila `drivers/mmc/core` berubah. Driver MSDC dan antrean CQE **tidak ikut
teruji** karena QEMU tidak meniru controller MediaTek.

| Uji MMC | Yang diperiksa |
|---|---|
| `mmc kartu` | Tulis dan baca kembali 8 MB dengan `O_DIRECT` |
| `mmc pulih` | 128 error tulis disuntikkan dan pulih. Setelah itu transfer besar tidak boleh tetap dipecah per 512 byte |
| `mmc beban error` | Baca, tulis, flush dan discard dari empat proses sementara 5% transfer gagal. Isi harus tetap benar |

Tanpa [perbaikan pemulihan](SOURCES.md#mmc), membaca 8 MB setelah error
membutuhkan 16384 interrupt. Dengan perbaikan tetap 32.

Tambahkan `--mem` untuk menguji pemampatan dan pembekuan aplikasi. Uji ini
wajib bila manajemen memori, zram atau Binder berubah.

| Uji memori | Yang diperiksa |
|---|---|
| `mem swap`, `mem swapoff` | Swap ke zram dinyalakan dan dimatikan |
| `mem pageout` | 32 MB memori proses lain dipindah ke zram lewat `process_madvise` lalu dibaca kembali |
| `mem bersama` | Halaman yang dipakai bersama setelah `fork` tidak ikut dikeluarkan |
| `mem balapan` | Enam proses terus dimampatkan sambil menulis, `fork`, `munmap` dan keluar. Isi harus tetap benar |
| `mem beku` | Urutan beku Android: Binder, lalu cgroup v2. Panggilan ke proses beku ditolak, pesan satu arah ditahan sampai dicairkan, dan pembekuan di tengah panggilan tidak merusak transaksi |

Peringatan kernel di log konsol juga dianggap gagal. Uji Rust Binder, GKI
dan pemuat Single Boot dari proyek X6871 tidak berlaku.

### KernelSU di VM

KernelSU diuji dari salinan yang dibuat `tools/kernelsu/apply.sh`, pertama
dengan LTO dan CFI seperti kernel HP, lalu dengan KASAN dan lockdep:

```bash
tools/kernelsu/apply.sh KERNEL KERNELSU salinan
tools/vm/build.sh salinan out-ksu ksu lto
tools/vm/build.sh salinan out-ksu-debug ksu debug
python3 tools/vm/run.py out-ksu/arch/arm64/boot/Image --ksu --policy precompiled_sepolicy
```

`precompiled_sepolicy` berasal dari `vendor/etc/selinux` pada dump. Berkas ini
tidak boleh di-commit. `--ksu` hanya menjalankan uji KernelSU, sekitar 2 menit
pada varian debug. Jalankan juga `run.py` tanpa `--ksu` untuk uji kernel biasa.
Keduanya boleh berjalan bersamaan.

| Uji | Yang diperiksa |
|---|---|
| `ksu tolak`, `ksu izinkan` | Aplikasi dan sistem ditolak, uid yang diizinkan mendapat root |
| `ksu seccomp` | Filter seccomp dilepas hanya untuk uid yang diizinkan |
| `ksu policy` | Policy stock diganti saat init memasuki tahap kedua |
| `ksu aturan modul`, `ksu aturan ulang` | Tipe baru, izin, `ioctl` dan 3000 transisi nama ditambahkan dua kali |
| `ksu policy utuh` | Policy dibaca dari kernel, dimuat lagi dan aturannya tetap berlaku |
| `ksu wrapper fd` | Tulis dan baca lewat fd pembungkus |
| `ksu umount` | Mount modul hilang bagi aplikasi, tetap ada bagi sistem |
| `ksu selinux hide` | Aplikasi melihat policy stock dan status enforcing, sistem tidak |

VM mengizinkan shell tanpa manager. Pengenalan manager, `ksud` dan modul
KernelSU hanya bisa diuji di HP.

### Modul konektivitas di VM

`modules.py` menjalankan salinan kernel HP, bukan config VM. Initcall driver
MediaTek dilewati supaya kernel sampai ke PID 1. Modul lalu dimuat dan
diinisialisasi dengan `ioctl` seperti `wmt_loader` di Android.

```bash
python3 tools/vm/modules.py out/ --firmware DUMP/vendor/firmware \
  --stock DUMP/vendor/lib/modules
```

`out/` adalah build HP dengan `CONFIG_MTK_COMBO_DRV=m`. Dengan nilai `y`, modul
stock harus ditolak dan hasilnya dibandingkan dengan log putaran stock dari
build modul lewat `--reference`. Dibutuhkan juga `dtc`,
`cpio` dan Clang r383902 di `PATH`. Dua putaran dengan pembanding selesai di
bawah satu menit.

- **Diperiksa:** nilai balik tiap langkah sama dengan modul stock, dan log
  bebas dari peringatan, Oops dan CFI.
- **Probe:** driver yang gagal probe membuat uji gagal, karena galat ini tidak
  mencetak `WARNING`.
- **Scheduler:** batas uclamp grup `schedtune` diubah sekitar 4.000 kali selagi
  dua tugas berjalan di CPU yang sama.
- **Tidak dibuktikan:** radio, firmware dan register, karena chip tidak ada.
- CRC pada salinan modul stock disamakan bila versi dump berbeda dari kernel.

## Lapis 5: HP

1. Pastikan cadangan dan cara pemulihan sudah dicoba.
2. Uji boot, layar, sentuh dan suspend.
3. Ambil log. Pstore aktif di config stock, tetapi belum terbukti di HP.
4. Uji fungsi sesuai tahap di [rencana](PLAN.md#papan-tahap).

Pantau suhu dan arus sejak boot pertama. Hentikan uji bila melewati batas
stock.

### Pengisian PD, HVDCP dan TC30 di HP

**Belum dijalankan.** Pakai image pertama di [tabel KernelSU](STATUS.md#dengan-kernelsu).

| Charger | Tegangan | Input paling tinggi | Baterai paling tinggi |
|---|---|---|---|
| USB PD | 5 V | 3 A | 3 A |
| HVDCP 2.0 atau Quick Charge 2.0, 3.0 | 9 V | 2 A | 2 A |
| TC30 | 7,5 V | 2,4 A | 2 A |

1. Mulai pada kapasitas 20 sampai 60%, suhu baterai di bawah 35 °C. HVDCP dan
   TC30 tidak dicoba mulai 90%.
2. Untuk PD pakai kabel C ke C. Untuk HVDCP dan TC30 pakai kabel A ke C yang
   mendukung data, karena kedua cara itu meminta tegangan lewat D+/D-.
3. Jalankan ini di Termux atau adb lewat Wi-Fi, lalu segera colok charger.
   Deteksi terjadi dalam beberapa detik pertama. Pencatatan berlangsung 15
   menit:

   ```bash
   su -c 'dmesg -w > /sdcard/dmesg-charge.txt & p=$!; cd /sys/class/power_supply/battery; for i in $(seq 90); do echo "$(date +%T) $(cat capacity temp current_now voltage_now | tr "\n" " ")"; sleep 10; done | tee /sdcard/charge.txt; kill $p'
   ```

4. Matikan layar dan pantau suhu. `temp` 450 berarti 45 °C.
5. Cabut, tunggu satu menit, lalu ulangi langkah 3 selama satu menit.
6. Uji satu jenis charger dalam satu sesi. Jangan commit lognya.

**Cabut charger** bila `temp` mencapai 450, HP atau kabel sangat panas, atau
tegangan di log melewati tabel di atas lebih dari 1 V.

Baris log yang diperiksa:

| Baris | Arti |
|---|---|
| `VChr=` | Tegangan charger dalam mV |
| `setting:A B` | Batas input dan baterai dalam mA |
| `[...]vbus:5000 input_cur:3000` | Kontrak PD yang dipakai |
| `hvdcp20 is_connect = 1`, `tc30 is_connect = 1` | Charger dikenali |
| `high voltage is not allowed` | Kontrak PD datang, permintaan HVDCP atau TC30 dilepas |

Lulus bila:

- `VChr` sesuai tabel dan `setting` tidak melewatinya;
- suhu puncak di bawah 45 °C;
- setelah dicabut dan dicolok lagi, charger dikenali seperti semula;
- dengan charger PD, `VChr` tetap sekitar 5000 setelah kontrak PD ada.

Arus nyata boleh lebih rendah, misalnya bila charger hanya menawarkan 2 A pada
5 V atau baterai hampir penuh. Catat hasilnya di [status](STATUS.md#uji-di-hp).
