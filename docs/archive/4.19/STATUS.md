# Status kernel 4.19 X666

[Rencana](PLAN.md) · [Analisis](ANALYSIS.md) · [Status 6.6](../../6.6/STATUS.md)

**Diarsipkan 2 Januari 2027.** Pengembangan pindah ke 6.6. Dokumen di folder ini
tidak diperbarui lagi, dan kernel 4.19 tidak lagi mendapat patch atau build rutin.

- Kernel terakhir: [`x666-kernel`](https://github.com/ramabondanp/x666-kernel) di
  `main`, commit `54f6699cd625`, 4.19.325 dengan perbaikan Linux CIP.
- Cabang `memory-backport` di `12fea212d873` berisi perbaikan memori yang lulus di
  VM dan belum digabung.
- Masih berguna sebagai kernel cadangan dan acuan perilaku driver X666.

**M3 berjalan. Android, layar, sentuh dan eMMC bekerja di HP pada `c222f3894`.
Wi-Fi, telepon, data seluler dan GPS bekerja pada `d3f7808e1`, speaker pada
`898115d2d`, kamera, flash dan video pada `12eeb36af`, sidik jari pada
`3c8eb54a2`. HP memakai GSI Android 16 dengan vendor Infinix.**
Diperbarui 1 Januari 2027.

| Pemeriksaan | Status |
|---|---|
| Kecocokan versi, config dan DT dasar | Selesai secara statis |
| Simbol kernel stock dipulihkan | Selesai, alamat diperiksa |
| `Image` stock di QEMU | Boot sebagian, tidak mencapai PID 1 |
| Config stock dengan Clang r383902 | Hanya 86 opsi yang tidak dikenal hilang. LTO dan CFI aktif |
| Build dari source | Lulus dengan LTO dan CFI pada commit `8f5643e47`, termasuk flash, panel, sentuh, tiga sensor kamera, lensa AW8601W, sidik jari dan exFAT |
| Dua build dari nol (`5966f69dd`) | Config dan semua CRC identik. Isi `Image` berbeda pada nama internal ThinLTO, penyebabnya belum dipastikan |
| CRC terhadap modul stock | Semua modul konektivitas cocok dengan kernel HP. [405 simbol driver](ABI.md#hasil) masih berbeda |
| Memuat modul stock | **NOT RUN** |
| Uji banding fungsi dengan stock | Lulus untuk [flash, panel, sentuh, amplifier speaker, kamera dan sidik jari](TESTING.md#lapis-2-banding-dengan-stock). Driver lain **NOT RUN** |
| VM dengan config khusus | Semua [uji VM](TESTING.md#lapis-4-qemu) lulus pada `8f7658506`, juga dengan KASAN dan lockdep. Config VM tidak memuat driver kamera dan sidik jari |
| Merge 4.19.325 | Lulus [uji VM](CONNECTIVITY.md#hasil-uji-merge). Sudah di `main` bersama merge CIP |
| Merge Linux CIP | `v4.19.325-cip138` di `main`, lulus [uji VM](CONNECTIVITY.md#hasil-uji-cip). Boot dan Wi-Fi [bekerja di HP](#uji-di-hp) |
| KernelSU di VM | Semua [uji KernelSU](TESTING.md#kernelsu-di-vm) lulus dengan LTO dan CFI, juga dengan KASAN dan lockdep, pada `b6998c7b0` ditambah port `761cd89fa`. Uji kernel biasa pada build yang sama lulus. CRC image `-ksu` identik dengan image tanpa akhiran |
| KernelSU di HP | Bekerja menurut pengguna pada image 1304. Log menunjukkan manager dikenali dan satu aplikasi yang diizinkan mendapat shell root dengan konteks `u:r:ksu:s0`. Penolakan aplikasi, pencabutan izin, modul, umount per aplikasi dan penyembunyian SELinux **NOT RUN** di HP |
| exFAT | Lulus di VM, termasuk 150 disk yang dirusak acak. Uji menemukan loop tanpa akhir pada direktori yang melingkar, diperbaiki di `8f7658506`. Kartu SD di HP **NOT RUN** |
| EROFS | Lulus di VM: LZ4, blok 64K, xattr, pembacaan bersamaan dan 200 image rusak, dengan LTO dan dengan KASAN. Partisi EROFS di HP **NOT RUN** |
| Swap zram di VM saat RAM penuh | Gagal menulis. Terjadi juga pada `5966f69dd`, jadi bukan akibat perubahan struct. Belum ditangani |
| Uji host parser firmware, batas arus dan suhu | Lulus, lihat [lapis 3](TESTING.md#lapis-3-uji-host) |
| Kernel HP kandidat di QEMU | Berhenti di titik yang sama dengan stock karena hardware MediaTek tidak ada. Tidak ada galat sebelum itu |
| Pengisian daya | `60f526589` membatasi 5 V 1 A. `b6998c7b0` memakai batas stock 5 V, 2 A ke baterai, lulus 15 menit di HP dengan puncak 38,4 °C. `9c4541f52` menaikkan arus baterai ke 3 A seperti stock, hanya untuk USB PD dan tetap 5 V. Lulus [uji banding](TESTING.md#pengisian-cepat) dan uji host, di HP **NOT RUN**. TC30 dan HVDCP aktif sejak `8f5643e47` dengan baterai paling tinggi 2 A, di HP **NOT RUN** karena belum ada charger yang sesuai. Pump Express nonaktif. Batas 1 A berlaku pada charger dinding USB PD selama 10 menit di `3c8eb54a2`: input maksimum 0,89 A, baterai 0,985 A, 33,5 sampai 33,9 °C. Batas arus per suhu lulus di host. Di HP baru rentang 15 sampai 45 °C yang teruji |
| Boot di HP | Lulus pada `c222f3894`, satu boot selama 8 menit dengan USB terpasang |
| Fungsi di HP | Lihat [tabel fungsi](#fungsi) |
| Status bootloader | Terbuka, dilaporkan pengguna |
| Kecocokan firmware HP dengan dump | Tidak sama. System HP adalah GSI Android 16, vendor X666-GL 230508V1046, basis `boot` X666B-OP 230421V964, dump X666-GL 240611V1062 |
| Uji pemulihan HP | Flash `boot` stock mengembalikan HP normal, data utuh, dilaporkan pengguna |

## Image kandidat

**Mulai `9c4541f52` hanya varian [KernelSU](#dengan-kernelsu) yang dibuat.**
Tabel ini berisi image tanpa root. Image `1351` belum diuji di HP dan tidak
perlu diuji. Tiga image terakhir punya bug antrean eMMC, jangan dipakai.

| Image | Commit kernel | Basis | SHA-256 |
|---|---|---|---|
| `boot-x666-4.19.191-20261230-1351-basisB.img` | `8f7658506` | B-OP 230421 | `97c98e736457aec6d7ad89c77a93fd5fdfb83d2c0755afd96cae783900bfa992` |
| `boot-x666-4.19.191-20261230-1115-basisB.img` | `b6998c7b0` | B-OP 230421 | `ebc6a242754c742142219acb2891e0bdda18a55a75cf604345f4055cee00f64e` |
| `boot-x666-4.19.191-20261230-1049-basisB.img` | `60f526589` | B-OP 230421 | `bcd2cf953ed50eca13653b6cec3bbed1fdfd42a5e613edf6fa3c17a53aa6c723` |
| `boot-x666-4.19.191-20261230-1011-basisB.img` | `3c8eb54a2` | B-OP 230421 | `4c8416ffc4b16b28e917f398bcb86b26d7fde650c07cc60e36de6e2b9c72c517` |
| `boot-x666-4.19.191-20261230-0947-basisB.img` | `12eeb36af` | B-OP 230421 | `4e21b6beda6cb05fa99dd27b4df92851f370b1069480626b8f41038794a64039` |
| `boot-x666-4.19.191-20261230-0909-basisB.img` | `898115d2d` | B-OP 230421 | `9ad476643915f701992df86886b2288f6eb54e86b28cf49ad8e934693bc54c28` |
| `boot-x666-4.19.191-20261230-0849-basisB.img` | `d3f7808e1` | B-OP 230421 | `f5fd378caf15b97b04a225dc960db3b28c483b4acacc53701c47006bfe2612e1` |
| `boot-x666-4.19.191-20261230-0821-basisB.img` | `c222f3894` | B-OP 230421 | `41bc745cc318350656674a3406db5c32583da24bcb7f66c0e28198052f2bd7d3` |
| `boot-x666-4.19.191-20261230-0314.img` | `c1f3d6697` | GL 240611 | `66e846abaca13a0491e73600e4a77775de55addea4f2f778a147f5a02d3fde89` |
| `boot-x666-4.19.191-20261230-0736-basisB.img` | `c1f3d6697` | B-OP 230421 | `417094ba3fc24fe02f3e9de86a3e19e73f2155f78d3d3fc4b9a16969f3bdbeb0` |
| `boot-x666-4.19.191-20261230-0746-basisB.img` | `ab55ccbba` | B-OP 230421 | `ea5c5e1f92b254a4a8875b011c44771903a89914e9e31d709761a059b2034fa9` |

### Dengan KernelSU

**Uji image pertama.** Isinya exFAT, pengisian USB PD 5 V 3 A, serta TC30 dan
HVDCP 2.0 dengan baterai paling tinggi 2 A. Semuanya **NOT RUN** di HP. MD5
`e9828db313a49ce6028854f1eb0430d7`. Image `1411` sama tetapi tanpa TC30 dan
HVDCP, juga belum diuji. Image `1304` adalah
cadangan yang sudah [diuji di HP](#uji-di-hp), dengan batas baterai 2 A.

| Image | Commit kernel | Port KernelSU | SHA-256 |
|---|---|---|---|
| `boot-x666-4.19.325-cip138-20270101-1824-basisB-ksu.img` | `12fea212d` | `761cd89fa` | `598b9c3dbbe710d7e3f43dea23718e0421fe65ec1866d31828d9bac642c2ff6c` |
| `boot-x666-4.19.325-cip138-20270101-1504-basisB-ksu.img` | `54f6699cd` | `761cd89fa` | `eaa88115c490486479df2510ccb7828454ef45d1477398cbdb48b5e3eae32ed1` |
| `boot-x666-4.19.325-cip138-20261230-2202-basisB-ksu.img` | `d85960881` | `761cd89fa` | `1eea3a2fdbc58c13890635ac98f385d62f6c4ec1fde263ab924ce872afd87c3f` |
| `boot-x666-4.19.325-cip138-20261230-2028-basisB-ksu.img` | `3fca1cb20` | `761cd89fa` | `0850cb47fef326cf5638641020c0731a7e8a7b01328bd5b633b4ec62ba7de274` |
| `boot-x666-4.19.325-cip138-20261230-1958-basisB-ksu.img` | `b6d1fa451` | `761cd89fa` | `23897f91e59d717589d24712fad0266654cae835c99c58df62ffcdec100be2b0` |
| `boot-x666-4.19.191-20261230-1705-basisB-ksu.img` | `d93524707` | `761cd89fa` | `6ebacd19a2717b17687d4b1781b892d3f6fede3eb3b9d4a22078608eb9c7eb62` |
| `boot-x666-4.19.191-20261230-1449-basisB-ksu.img` | `8f5643e47` | `761cd89fa` | `4ab786afb9a6859bb0131a5a997e241d22d577c387ec2843a2a485c7a68c114e` |
| `boot-x666-4.19.191-20261230-1411-basisB-ksu.img` | `9c4541f52` | `761cd89fa` | `9925dec0dc098ea888089142d5868b05346dbdd6a7d9f6a615c03cb75cf7eea9` |
| `boot-x666-4.19.191-20261230-1304-basisB-ksu.img` | `b6998c7b0` | `761cd89fa` | `cdb3dedf9a4792a7fcec1ae9e09c092e3355fe1a4c09e9b98fa2b5558083f7a0` |

Image `1824` menambah [pemampatan dan pembekuan aplikasi latar](SOURCES.md#memori)
dari cabang `memory-backport`. Semua uji VM lulus dengan LTO dan KASAN,
termasuk [uji memori](TESTING.md#lapis-4-qemu), exFAT dan EROFS. Uji MMC
**NOT RUN** karena driver MMC tidak berubah. Di HP [boot, pemampatan dan
pembekuan bekerja](#memori-aplikasi-latar) dengan modul `x666-freezer`, baru
diuji singkat. MD5 `bcadb4fbe5c0840dec14ffdff752829f`.

Image `1504` menambah [sembilan perubahan MMC](SOURCES.md#mmc) yang
sudah digabungkan ke `main`. Semua uji VM lulus dengan LTO dan
KASAN, termasuk exFAT dan [uji MMC](TESTING.md#lapis-4-qemu). Controller MSDC
tidak ada di VM. Di HP [boot dan eMMC bekerja](#uji-di-hp), dan
[baca acak 4K lebih cepat 22%](#kecepatan-baca-emmc). Suspend **NOT RUN**. MD5 `9b417836d8d60bcb90b31944dfb152bc`.

Image `2202` menambah [EROFS](SOURCES.md#erofs) dan lima opsi config yang
diminta Android 16 dan 17. Kernelnya sudah digabungkan ke
`main`. Semua uji VM lulus, tetapi exFAT dengan KASAN **NOT RUN** karena
driver dan VFS tidak berubah. Di HP menyala lebih dari satu hari tanpa crash,
lihat [Uji di HP](#uji-di-hp). Label SELinux asli dari EROFS
dan EROFS di atas dm-verity juga belum diuji. MD5
`81158c9e7a487f016b98bc41b9a39b34`.

Image `2028` memperbaiki Wi-Fi dan uclamp dari image `1958`, serta mematikan
[ESS](#kecerahan-mengikuti-isi-layar) sejak boot. Wi-Fi [bekerja di HP](#uji-di-hp).
MD5 `1e83fe71d3b06fef90add2f2af0abb4d`.

Image `1958` berasal dari [merge Linux CIP](CONNECTIVITY.md#merge-linux-cip).
**Wi-Fi tidak bisa dinyalakan**, fungsi lain yang dicoba
[bekerja di HP](#uji-di-hp). MD5 `61d7e6711a55006b987fce23d8f5b140`.

Image `1705` menanam [tujuh driver konektivitas](CONNECTIVITY.md#driver-bawaan-di-kernel)
dan menolak modul stock. Semua uji VM lulus, juga dengan KASAN dan lockdep.
Isinya 1 MB lebih besar daripada image stock, sehingga metadata AVB digeser.
Boot dan Wi-Fi di HP bekerja menurut pengguna, tanpa log. Fungsi lain,
termasuk [radio selain Wi-Fi](CONNECTIVITY.md#uji-di-hp), belum dilaporkan. MD5
`4501817022dd96883dd76a005797c754`. Cadangan yang fungsinya sudah diuji di HP
tetap `1304`.

### Kecerahan mengikuti isi layar

Layanan AAL vendor menjalankan dua fungsi. ESS mengubah lampu latar mengikuti
isi layar, DRE mengubah kontras. Kernel mematikan ESS sejak
boot atas permintaan pengguna. DRE tetap seperti stock. Untuk menyalakan ESS
sampai restart, jalankan `echo aal:set_ess_en:1 > /proc/mtkfb` sebagai root.

### Aplikasi tertutup karena umount modul

Chrome dan MyTelkomsel gagal dibuka bila modul KernelSU menambah APK overlay dan
umount modul aktif untuk aplikasi itu:

```text
JNI FatalError called: (zygote) Failed open(/system/product/overlay/treble-overlay-infinix-hot205g-systemui.apk, 0)
```

KernelSU sengaja melepas mount modul dari app zygote, jadi kernel tidak diubah.
Matikan umount modul untuk aplikasi itu di manager.

## Uji di HP

| Commit | Hasil |
|---|---|
| `c1f3d6697` | Recovery tampil. Android meminta format data karena f2fs menolak opsi `tran_gc` |
| `ab55ccbba` | Boot selesai, `/data` terpasang, tidak ada permintaan format. Sentuh terdaftar dan satu siklus layar berhasil. Kemudian I/O macet |
| `c222f3894` | 0 timeout eMMC dan 0 galat I/O selama 8 menit, layar mati 6 menit lalu menyala. Sentuh aman menurut pengguna. 3 dari 19 modul termuat. Suspend tanpa USB sekitar 288 dan 45 detik, bangun normal |
| `d3f7808e1` | 9 modul termuat. Wi-Fi 5 GHz tersambung, telepon, data seluler dan GPS bekerja, Bluetooth menyala. 0 timeout eMMC selama 6 menit. Speaker bisu dan flash tidak menyala |
| `898115d2d` | Speaker bersuara, panggilan dan internet normal pada GSI Android 16. 9 modul termuat. 0 timeout eMMC dan 0 galat I/O selama 5 menit, tidak ada Oops atau CFI. Mikrofon, headset dan pasangan Bluetooth belum diuji |
| `12eeb36af` | Dua kamera terdeteksi. Foto depan dan belakang, flash, senter serta video 1080p 29,9 fps dengan suara bekerja di aplikasi Aperture. 0 timeout eMMC, tidak ada WARNING atau Oops selama 3 menit. Autofokus belum pasti |
| `3c8eb54a2` | Sidik jari membuka HP, juga dari layar mati. 3 diterima dan 2 ditolak dalam sampel kecil, 0 crash HAL. 9 modul termuat. 0 timeout eMMC, tidak ada WARNING atau Oops selama 1 menit. Pendaftaran baru dan suspend lama belum diuji |
| `60f526589` | Boot normal, 9 modul termuat, Wi-Fi tersambung. Charger dinding USB PD 5,5 menit: tetap 5 V, `setting:1000 1000`, baterai maksimum 0,967 A, 33,4 sampai 34,1 °C. Batas suhu terbaca `newState:3` dan `cc:0`. 0 timeout eMMC, tidak ada WARNING atau Oops setelah boot. Zona dingin dan panas serta buka kunci sidik jari tidak diuji |
| `b6998c7b0` | Pengisian 5 V 2 A lolos 15 menit lewat charger USB PD dengan layar mati: `setting:3000 2000`, baterai maksimum 1,905 A, input 2,625 A, suhu 34,5 naik ke puncak 38,4 °C, kapasitas 62 sampai 71%. Batas arus dari `mtk-cooler-bcct` sampai ke charger, tetapi nilainya 2 A sehingga penurunan arus karena panas belum terbukti. Tidak restart, 0 timeout eMMC, tidak ada WARNING atau Oops. Arus turun bertahap ke 1,3 A, penyebabnya belum dipastikan. Layar menyala, pengisian sampai penuh dan charger bawaan belum diuji |
| `b6998c7b0` dengan KernelSU | Boot selesai, manager v3.3.2 (32767) dikenali dan diberi root: `KernelSU: allow root for: 10204`. Aplikasi yang diizinkan mendapat shell `uid 0` dengan konteks `u:r:ksu:s0`, sedangkan proses utamanya tetap `untrusted_app`. SELinux tetap enforcing. 9 modul termuat, Wi-Fi tersambung, dua kamera terdeteksi, sidik jari 2 diterima dan 0 ditolak. 0 timeout eMMC, tidak ada WARNING, Oops atau CFI. Uptime baru sekitar 3 menit dan awal boot tidak terekam. Suspend lama, pengisian 2 A dan foto belum diuji pada varian ini |
| `b6d1fa451` dengan KernelSU | Boot selesai dan `/data` terpasang. Wi-Fi gagal: `wlan: probe of 18000000.wifi failed with error -16`. Kedua SIM aktif di LTE. Kamera dan suara aman menurut pengguna. Sidik jari 4 diterima dan 0 ditolak. Layar mati 3 menit tanpa USB dengan suspend 30,8 detik, bangun normal. 0 timeout eMMC dan 0 galat I/O, satu `WARNING` dari uclamp. ESS dimatikan lewat `/proc/mtkfb`, kecerahan tidak lagi mengikuti isi layar menurut pengguna. Panggilan, data seluler, pengisian, Bluetooth, GPS dan suspend lama **NOT RUN** |
| `3fca1cb20` dengan KernelSU | Wi-Fi menyala dan tersambung di 5200 MHz, 390 sampai 433 Mbps, RSSI -34. Galat probe dan `WARNING` uclamp tidak muncul selama 2 menit. Ping ke router kehilangan 6 sampai 8% dari 80 dan 120 paket dengan Bluetooth menyala, sedangkan PC pada jaringan yang sama 0% ke internet. `TxFail` dan `TxTimeOut` 0. Pada uji ulang pengguna, 0% hilang dengan Bluetooth menyala maupun mati. Penyebab hasil pertama tidak diketahui. 0 timeout eMMC. ESS sejak boot dan fungsi lain **NOT RUN** |
| `d85960881` dengan KernelSU | Image `2202` di Android 16: menyala 1 hari 2 jam 48 menit tanpa crash, boot ulang normal. `erofs` dan `exfat` terdaftar. Root KernelSU, Wi-Fi 433 Mbps dan dua SIM LTE bekerja. Baterai 32 sampai 33 °C saat mengisi lewat USB, 0 galat eMMC di log yang diperiksa. Suspend 4693 kali berhasil dan 2978 kali gagal karena [lalu lintas jaringan](#suspend-sering-batal). Ada [11 WARNING saat boot](#warning-saat-boot). Suara panggilan, kamera, GPS, Bluetooth, SD exFAT dan PD 3 A **NOT RUN** |
| `54f6699cd` dengan KernelSU | Image `1504` di Android 16: boot normal, eMMC Samsung DV6DBB berjalan di HS400 dengan CQE. Selama sekitar 9 menit tidak ada timeout CQE, pemulihan atau galat I/O. Delapan berkas 128 MB yang ditulis paralel cocok SHA-256-nya. Wi-Fi 433 Mbps, dua SIM LTE dan root KernelSU bekerja, dua kamera terdeteksi. 11 WARNING saat boot, jumlahnya sama seperti `2202`. Baca acak kecil [lebih cepat daripada `2202`](#kecepatan-baca-emmc). Suspend, kartu SD, discard, foto, panggilan, Bluetooth, GPS dan PD 3 A **NOT RUN** |
| `12fea212d` dengan KernelSU | Image `1824` di Android 16: boot normal, [pemampatan dan pembekuan aplikasi latar](#memori-aplikasi-latar) bekerja. Diperiksa sekitar 4 menit setelah boot, lalu empat putaran buka 10 aplikasi. Tidak ada `oom_kill`, ANR atau `FATAL EXCEPTION` di log yang tersisa. Ada `Call trace` pada detik 1,2 sampai 1,8 yang kemungkinan [WARNING lama](#warning-saat-boot), tetapi isinya belum dibandingkan |

### Modul Wi-Fi dan Bluetooth ditolak

```
wmt_drv: disagrees about version of symbol remap_pfn_range
```

Modul di HP dibuat untuk kernel April 2023, sedangkan CRC kernel ini dicocokkan
dengan kernel Juni 2024. [Penyebab dan perbaikannya](ABI.md#dua-versi-kernel-stock)
ada di `d3f7808e1`. Di HP semua modul konektivitas termuat.

### Speaker bisu

Codec bekerja, tetapi amplifier luar tidak pernah dinyalakan. Log stock mencetak
`tran_ext_amp_switch+++ ON`, kernel ini tidak. Sakelarnya diport di `898115d2d`:

| Mode | Pulsa GPIO |
|---|---|
| Speaker dan panggilan lewat speaker | 2 |
| Speaker sebagai earpiece | 6 |

[Uji banding](TESTING.md#lapis-2-banding-dengan-stock) dengan kernel HP lulus.
Di HP amplifier menyala dan
mati enam kali sesuai pemakaian.

### Kamera

Tiga sensor diport sejak `f9ddfff50`: S5KJN1 sebagai kamera utama, GC08A3
sebagai kamera depan dan GC6133 sebagai sensor cahaya. Kernel OPPO tidak
memiliki ketiganya. Flash AW36514 sudah ada, tetapi Android baru menampilkan
senter bila HAL menemukan kamera.

Pustaka kamera vendor memasangkan S5KJN1 dengan lensa **AW8601WAF**. Driver ini
juga tidak ada di kernel OPPO dan ditambahkan di `12eeb36af`.

[Uji banding](TESTING.md#kamera) dengan kernel HP lulus, dan kedua kamera
bekerja di HP. Yang masih terbuka:

- **Autofokus:** lensa bergerak, tetapi ketuk-fokus pada objek dekat di tempat
  redup (ISO 14245) memberi gambar lebih buram. Belum dibandingkan dengan stock.
- **Satu galat I2C lensa** di alamat `0xc` saat kamera dibuka kedua kali. Driver
  mengulang perintahnya, jadi kamera tetap jalan.
- `ISP_WaitIrq Timeout(400)` dan `polling halt, 1ms timeout` saat buka dan tutup
  kamera. Belum ada log pembanding dari stock.
- **Belum diuji:** GC6133, fokus jauh, flash depan, aplikasi kamera bawaan dan
  rekaman lama.

`fail to request ccu irq!` muncul sekali karena kode MediaTek meminta IRQ CCU di
`ccu_init_hw()` lalu lagi di `ccu_run()`. Permintaan pertama tetap berlaku.

### Internet mati di GSI

MediaTek menambah pemeriksaan di `array_map_update_elem()` yang menolak semua
elemen peta BPF selain elemen 0. `netd` menulis elemen 1 dari
`configuration_map`, jadi aplikasi kehilangan internet di GSI. Bug yang sama ada
di kernel stock. Proyek [mtk-bpf-patcher](https://github.com/R0rt1z2/mtk-bpf-patcher)
menghapus pemeriksaan itu dari biner.

`4d7c9b904` mengembalikan kode Linux 4.19.191. Uji `bpf array` gagal dengan
`EINVAL` pada kode lama dan lulus pada kode baru.

**Hasil di HP belum membuktikan perbaikan ini.** Internet di GSI Android 16
bekerja pada `898115d2d` dan `12eeb36af`, tetapi juga pada `d3f7808e1` yang masih
memakai kode lama. Batas data per aplikasi dan statistik pemakaian belum dicek.

**Android 17 mungkin butuh lebih dari ini.** `NetBpfLoad` resmi di cabang
`android17-release` meminta kernel 5.4 sejak 25Q2 dan 5.10 sejak 25Q4. Program
statistik jaringan untuk kernel 4.19 juga dibatasi sampai sebelum 25Q2. GSI
yang bisa boot di sini pasti sudah diubah, dan perubahannya belum diperiksa.
Jangan memalsukan versi kernel karena program untuk 5.10 memakai fungsi yang
tidak ada di 4.19.

### Antrean eMMC macet

Dalam lima menit terjadi lima timeout, masing-masing diikuti pemulihan:

```
cqhci: timeout for tag 7
Doorbell 0x0000ffff | TCN 0 | Dev queue 0 | Dev Pend 0
running CQE recovery
```

- 16 perintah sudah masuk ke controller, tetapi tidak satu pun sampai ke
  antrean eMMC. Tidak ada galat CRC. Setiap timeout menahan I/O sekitar
  60 detik, cocok dengan Android yang berhenti merespons.
- `boot` stock di HP yang sama tidak mengalami timeout selama 7 menit dan
  4 kali layar mati.

**Akar masalah:** kernel ini tidak punya patch upstream `92b18252b91d`
("mmc: cqhci: clear HALT state after CQE enable"), sedangkan stock punya.

1. Perintah biasa menghentikan antrean dengan bit `HALT`.
2. eMMC idle, lalu runtime suspend mematikan CQE. Controller MediaTek tetap
   menyimpan `HALT`.
3. Permintaan berikutnya menyalakan CQE dan menandainya aktif tanpa menghapus
   `HALT`. Antrean diam sampai timeout.

Contoh dump di patch upstream juga berasal dari controller MediaTek dengan
`Caps`, `Version` dan `Config` yang sama. Tiga dari lima dump HP menunjukkan
`HALT` aktif. Dua lainnya muncul sekitar 61 detik setelah pemulihan dengan
`HALT` nol. Keduanya diduga akibat lanjutan, tetapi belum terbukti.

**Perbaikan:** `a78604187`. `__cqhci_enable()` sekarang identik dengan stock
per instruksi, dan [uji HALT](TESTING.md#antrean-emmc) mengulang bug pada kode
lama. Di HP tidak ada timeout selama 8 menit. Suspend penuh tanpa USB dan
beban I/O berat belum diuji.

Stock juga menurunkan kecepatan eMMC bila tuning ulang gagal dan memberi batas
waktu pada `msdc_reset_hw()`. Keduanya belum diport.

### WARNING saat boot

Image `2202` mencatat 11 WARNING pada dua detik pertama. **Kode pada jalur ini
sama dengan stock**, jadi kemungkinan besar stock juga mencatatnya. Log boot
stock belum ada untuk membuktikannya.

| Asal | Jumlah | Penyebab |
|---|---|---|
| `trusty_irq_init_one` | 6 | IRQ dipetakan tanpa tipe |
| `lvts_config_all_tc_hw_protect` | 2 | `get_wd_api` tidak tersedia |
| `eas_ctrl_init`, `musb_init_debugfs` | 2 | Nama yang sama didaftarkan dua kali di `/proc` |
| `nfc_request_eint_irq` | 1 | IRQ diaktifkan lagi setelah didaftarkan |

Di kernel stock, `get_wd_api` juga hanya fungsi weak yang mengembalikan `-1`,
dan `lvts_config_all_tc_hw_protect` memanggilnya dengan cara yang sama.
Akibatnya kernel tidak mengatur reset perangkat keras saat terlalu panas:

```text
[Thermal/TZ/LVTS]1865 FAILED TO GET WD API
```

Apakah bootloader sudah mengaktifkan reset itu belum diketahui, baik pada stock
maupun kernel ini. Batas perangkat lunak 117 °C tetap terpasang. Driver tidak
diubah karena perilakunya sama dengan stock.

Probe `lens_actuator_main_af` (`-16`) dan `pca_dv2_algo` (`-22`) juga gagal.
Penyebabnya belum dipastikan.

### Kecepatan baca eMMC

Diukur dengan [`baca-emmc`](TESTING.md#kecepatan-baca-emmc) mulai uptime 4
menit, USB terpasang, sekitar 35 °C. Angkanya median dari enam pengukuran,
tiga saat Dozing dan tiga saat layar menyala.

| | `2202` | `1504` | Selisih |
|---|---|---|---|
| Median baca acak 4K | 238 µs | 185 µs | -22% |
| p99 baca acak 4K | 530 µs | 481 µs | -9% |
| IOPS baca acak 4K | 3749 | 4861 | +30% |
| Baca berurutan | 75 sampai 197 MB/s | 82 sampai 204 MB/s | Tidak bisa disimpulkan |

Rentang median tidak tumpang tindih: 235 sampai 255 µs lawan 184 sampai
187 µs. Penyebab yang paling mungkin adalah
[jeda polling CQE](SOURCES.md#mmc), tetapi yang dibandingkan seluruh image,
jadi pengaruhnya sendiri belum dipisahkan. Baca berurutan naik turun di kedua
image, penyebabnya belum diketahui.

### Memori aplikasi latar

Diukur pada image `1824` dengan modul `x666-freezer` dan modul ZRAM pihak lain
(2,59 GB, lz4), swappiness 100. Hasil awal, belum pemakaian seharian.

```
ActivityManager: Freezer enabled
```

| Pemeriksaan | Hasil |
|---|---|
| Pembekuan | 13 `am_freeze` dan 6 `am_unfreeze` dalam 3 menit. Lima aplikasi berstatus `frozen 1` |
| Pemampatan | 12 `am_compact`. Contohnya RSS `android.process.acore` turun 7872 kB |
| zram | 348 MB data disimpan dalam 106 MB RAM |

`watermark_scale_factor` 10 dan 100 dibandingkan dua kali dengan 10 aplikasi
yang sama. Semua aplikasi tetap hidup di setiap putaran:

| Nilai | `pgsteal_direct` | Dimatikan lmkd | Total waktu buka |
|---|---|---|---|
| 10 | 329 dan 128 | 0 dan 1 | 5695 dan 5547 ms |
| 100 | 0 dan 0 | 0 dan 0 | 5528 dan 5317 ms |

Nilai 100 menghilangkan *direct reclaim*, tetapi manfaat lainnya belum
terbukti. HP kembali memakai 10.

Yang belum jelas:

- `Too many transaction errors, throttling freezer binder callback` muncul tiga
  kali sebelum pembekuan pertama. Penyebabnya belum diketahui.
- Saat boot masih sibuk, lmkd mematikan 8 aplikasi walau sisa swap 2,1 GB.
- Slab memakai 533 MB, 366 MB di antaranya tidak bisa dilepas. Rinciannya belum
  diketahui.

`ioctl 40046210 returned -22` berasal dari `BINDER_ENABLE_ONEWAY_SPAM_DETECTION`
yang tidak ada di kernel ini.

**NOT RUN:** pemakaian seharian, banding dengan image `1504`, notifikasi
terlambat, musik latar dan suspend dengan USB dilepas.

### Suspend sering batal

**Pemicunya lalu lintas jaringan. Driver Wi-Fi tidak berbeda dari stock pada
jalur ini.** Dari 73 siklus di log HP, 62 berhasil tidur dan 11 batal, 6 di
antaranya karena `WLAN timeout`. Paket Wi-Fi mengakhiri 58 dari 62 tidur.
Dengan layar mati 6 jam 40 menit, HP terjaga 36,5% dan memakai 678 mAh.

| Yang dibandingkan dengan `wlan_drv_gen4m.ko` stock | Hasil |
|---|---|
| Wakelock setelah menerima paket dan setelah thread bangun | Sama, 300 ms dan 50 ms |
| Nilai bawaan `wifi.cfg` | 250 kunci sama. Dua kunci hanya ada di stock: `CpuBoostMinFreq` dan `TxHangFullDumpMode` |
| Filter paket, alamat ARP dan NS untuk firmware, suspend dan resume | Urutan panggilan sama |

Perbandingan ini dari biner, bukan pengukuran daya. Konsumsi baterai dengan
kernel stock belum diukur. Jaringan seluler yang tetap aktif bersama Wi-Fi
(`mobile_data_always_on`) ikut membangunkan HP. Efek mematikannya belum diukur.

Log juga memuat dua rentetan bangun dari modem (`CCIF0`), 320 dan 26 kali.
Penyebabnya belum ditelusuri.

### Masalah lain

- Sembilan modul fitur Transsion masih [kekurangan simbol](ABI.md#hasil) dan
  tidak akan termuat. Modul ini tidak dibutuhkan Wi-Fi atau Bluetooth.
- Stock memakai GC f2fs dari `tran_gc_ko`. Kernel ini memakai thread bawaan.
- HAL fingerprint crash berulang pada `12eeb36af` karena drivernya belum ada.
  Driver FocalTech ditambahkan di `3c8eb54a2` dan
  crash tidak muncul lagi.
- Swap nol, banjir log `mtk_dbgtop_dfd_timeout` dan `mtk_eara_thermal` juga
  terjadi pada stock di HP ini, jadi bukan regresi.

### Koreksi format f2fs

Catatan sebelumnya dan pesan commit `ab55ccbba` menyebut format disk sama
dengan stock. **Itu salah.** Alat banding memotong fungsi kernel kita.
Setelah diperbaiki, stock ternyata menyimpan flag inode `0x80` dan satu nilai
16 bit yang tidak dikenal kernel kita. Keduanya terkait file terkompresi.

- Flag `0x80` sekarang dipertahankan sejak `c222f3894`.
- Nilai 16 bit tidak ditulis ulang oleh kernel ini, jadi isinya tetap.
- Algoritma kompresi keempat milik stock masih ditolak. File seperti itu akan
  dianggap rusak saat dibuka. Opsi mount X666 tidak mengaktifkan kompresi.

## Fungsi

Keadaan terakhir saat diarsipkan.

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
| Suspend tanpa USB | ✅ | Bekerja dalam pemakaian satu hari. Sering batal karena lalu lintas jaringan |
| Pengisian 5 V 1 A | ✅ | Lewat charger dinding, sekitar 34 °C |
| Pengisian 5 V 2 A | ✅ | 15 menit dengan layar mati, puncak 38,4 °C |
| Pengisian USB PD 5 V 3 A | 🧪 | Seperti stock. Lulus uji host |
| Pengisian TC30 dan HVDCP 2.0 | 🧪 | Aktif, arus baterai paling tinggi 2 A. Lulus uji host, belum dicoba dengan charger nyata |
| Kamera depan dan belakang | ✅ | Foto dan video 1080p 30 fps |
| Autofokus | 🧪 | Lensa bergerak, fokus di tempat redup masih buram |
| Fingerprint | ✅ | Bisa membuka HP saat layar mati |
| Root dengan KernelSU | ✅ | Hanya pada image `-ksu`. Manager, aplikasi yang diizinkan dan modul bekerja |
| Fitur tambahan Transsion | ❌ | GC, memfusion dan sejenisnya |
