# Status kernel 6.6 X666

[Rencana](PLAN.md) · [Cara build](BUILD.md) · [Status 4.19](../archive/4.19/STATUS.md)

**K1 sampai K4 selesai.** Lewat [uji recovery](RECOVERY.md), layar, sentuh,
tombol, USB, adb, [GPU](#gpu) dan [kunci enkripsi](#kunci-enkripsi) terbukti
bekerja di HP. **[Android berjalan penuh](#boot-android-keempat)** dengan tulisan
langsung ke eMMC: layar, sentuh, Wi-Fi, suara, sinyal, GPS, sensor cahaya, persen baterai
dan pola kunci bekerja, begitu juga getar, ketuk dua kali, kamera, foto, senter,
video TikTok dan [merekam video](#boot-android-kesepuluh).
Diperbarui 2 Januari 2027.

## Ringkasan

| Bagian | Hasil |
|---|---|
| Kernel | 6.6.118, terbangun dengan CFI dan tanpa LTO, sama seperti config GKI |
| Modul | 484 terbangun, 282 dikemas |
| Ukuran `boot` | Tersisa 6,0 MB dari 41,9 MB. Varian KernelSU tersisa 5,9 MB |
| Audit | Semua simbol dan CRC modul cocok dengan kernel dan modul build yang sama |
| DTB | Overlay stock dapat digabung |
| Batas pengisian dan data baterai | Sama dengan stock, diperiksa pada setiap build |
| Driver yang sudah diport | Panel, sentuh, sidik jari, flash, amplifier speaker, batas pengisian, codec video (pemutaran dan perekaman bekerja di HP), `/dev/ion` untuk pustaka vendor, tiga sensor kamera, lensa dan driver ISP (foto bekerja di HP) |
| Driver yang belum diport | HVDCP, TC30 |

## Pin

| Sumber | Commit |
|---|---|
| Kernel | AOSP `2a6719a1c8d1` ditambah satu [patch F2FS](../../profiles/6.6/patches/common/0001-f2fs-accept-the-tran_gc-mount-option.patch) |
| `x666-kernel_device_modules-6.6` | `9499bdd297f0`, dari Motorola `1561b421959f` |
| `x666-vendor_modules-6.6` | `1ec85a16fdaa` |
| KernelSU | `803701fe8f6f` ditambah satu [patch](../../profiles/6.6/patches/kernelsu/selinux-policy-size.patch) |

Dua repo `x666-` itu masih privat. Repo modul perangkat dimulai dari satu
commit impor. Riwayat Motorola tidak ikut karena terlalu besar. 45 berkas uji
Mali r47p0 dibuang karena bertanda rahasia milik ARM dan tidak dipakai X666.

| Image | SHA-256 |
|---|---|
| `boot-x666-6.6-ksu.img` (20270102-1701) | `fea6c507d4ecd5a5a07b75e8c8ceb87750a1da5fcbcb211d225bc14bf122c792` |

## Uji

Hasil image `-ksu-ram` dan `-recovery` berasal dari build 20270102-1518. Untuk pin
sekarang **NOT RUN**, karena yang berubah sejak itu hanya driver codec, charger,
penghitung baterai, pengiriman firmware sentuh dan satu node layar di DTB. Untuk pin
sekarang KASAN hanya dijalankan pada penghitung baterai dan pengiriman itu.

| Uji | Kernel yang dipakai | Hasil |
|---|---|---|
| [KASAN](BUILD.md) pada kernel dan modul image 1606: muat modul, Type-C, codec, GPU, GED, kamera dan tulis eMMC | Kernel HP dengan MTE QEMU | Semua lulus tanpa laporan KASAN. Modul kontrol yang sengaja salah tertangkap |
| Memuat 282 modul | Kernel HP | 273 termuat tanpa peringatan. Sembilan [butuh hardware](#modul-yang-gagal-di-vm) |
| Boot dengan alamat muat bootloader X666 | Kernel HP | Lulus |
| Image uji boot: menunggu, mencatat status, crash, lalu meminta fastboot di boot berikutnya | Kernel HP | Lulus |
| Image uji boot dengan satu modul yang sengaja macet | Kernel HP | Lulus, dilewati pada boot berikutnya |
| Enam modul sengaja macet berturut-turut, batas waktu dipendekkan | Kernel HP | Lulus, langsung ke fastboot dan potongan log tersimpan |
| Image `-recovery`: partisi dikunci, menu recovery stock tampil, hapus data ditolak, lalu fastboot | Kernel HP dengan layar, tombol dan eMMC tiruan | Lulus, isi disk tidak berubah |
| Image `-recovery`: restart lewat menu | Kernel HP dengan layar, tombol dan eMMC tiruan | Lulus, log tersimpan lalu ke fastboot |
| Image `-recovery` pada boot biasa, sebelum dan sesudah uji selesai | Kernel HP | Lulus, ke recovery lalu ke fastboot |
| Kabel komputer lalu charger PD dipasang dan dicabut, dengan port dan charger tiruan | Kernel HP dan modul dari image | Lulus dengan urutan muat image dan dengan port yang terlambat. Catu daya yang dibaca Android berubah, dan PD dipakai pada 5 V 3 A. Pertukaran pesan PD tidak diuji |
| Semua titik frekuensi GPU untuk tiga tabel tegangan, dengan register dan MCUPM tiruan | Kernel HP dan modul dari image | Lulus |
| Membuka kunci enkripsi lewat recovery, dengan driver dan daemon TEE asli. Jawaban SMC dan disk tiruan | Kernel HP | Lulus. Kunci rusak, patch berbeda dan data yang salah ditolak. Isi disk tidak berubah |
| Image `-ksu-ram`: tulisan acak, f2fs terenkripsi, batas RAM dan percobaan menembus penahan, dengan program uji sebagai pengganti init Android | Kernel HP dengan eMMC tiruan, tanpa dan dengan antrean perintah | Lulus, isi disk tidak berubah dan log tersimpan |
| Image `-ksu-ram` dengan modul penahan rusak atau tanpa partisi uji | Kernel HP dengan eMMC tiruan | Lulus, Android tidak dijalankan |
| Uji tulis eMMC sebelum boot biasa: disk baik, tulisan yang hilang, `expdb` tidak ada dan tulisan salah tempat | Kernel HP dengan eMMC tiruan, tanpa dan dengan antrean perintah | Lulus. Android hanya jalan pada disk baik, dan isi disk kembali seperti semula |
| Alokasi buffer grafis, paket sensor dan `/proc/cpuinfo` seperti pustaka vendor 4.19 | Kernel HP dan modul dari image | Lulus. Ukuran dan nomor di luar batas ditolak |
| Daftar profil, level dan ukuran codec video, dengan daemon `vpud` bawaan HP. IOMMU dan larb tiruan | Kernel HP dan modul dari image | Lulus. `vpud` membuka decoder H.264 dan menerima header. Kernel bertahan bila `vpud` mati dengan decoder terbuka. Decode tidak diuji |
| Merekam 60 gambar H.264 lewat `vpud` bawaan HP, dengan GCE tiruan | Kernel HP dan modul dari image | Lulus. Daya encoder selalu menyala selama perintah berjalan. Isi hasilnya tidak diuji |
| `/dev/ion`: alokasi, berbagi fd, alamat untuk semua larb dan kedua inti CCU, sinkronisasi cache, permintaan yang salah dan kebocoran buffer. IOMMU tiruan dengan jendela alamat MT6833 | Kernel HP dan modul dari image | Lulus. Pemanggil 32-bit diuji lewat `vpud` bawaan HP |
| Berbagi buffer `/dev/ion` antara dua label SELinux dengan aturan tiruan, dan empat kontrol encoder JPEG | Kernel HP dan modul dari image | Lulus. Encode tidak diuji |
| Kamera: pencarian S5KJN1, GC08A3 dan GC6133 serta nyala dan mati, kalibrasi EEPROM, gerak lensa, semua node ISP yang dibuka HAL, memori program CCU, serta buffer yang dititipkan ke ISP. Sensor, EEPROM dan lensa tiruan hanya menjawab bila pin dan catunya benar | Kernel HP, modul dari image dan pin dari DTB HP | Lulus. Pengambilan gambar tidak diuji. Mesin MFB, RSC, DPE dan FDVT hanya sampai probe |
| Perintah lapisan, modifier dan blending composer 4.19 | Kode driver dijalankan di komputer | Lulus. Layar sendiri tidak ikut diuji |
| Aturan perintah eMMC dan RPMB | Dijalankan di komputer | Satu-satunya perintah tulis yang lolos adalah permintaan baca RPMB |
| Penyerahan idle ke MCUPM, dengan firmware tiruan di RAM | Kernel HP | Lulus. Satu peringatan `spm_cond_init` muncul karena node tiruan tidak punya `constraints`, yang ada di DTB HP |
| Memuat KernelSU | Kernel HP dan modul dari image `-ksu` | Lulus, semua simbol ditemukan |
| Fungsi KernelSU dengan SELinux stock | Kernel HP dan modul debug | Lulus, 17 pemeriksaan |
| Regresi kernel dan opsi mount F2FS | Kernel VM | Lulus |
| EROFS | Kernel VM | Lulus |
| eMMC simulasi | Kernel VM | Lulus |
| zram, kompresi dan Binder | Kernel VM | Lulus |
| exFAT | Kernel VM | Lulus |
| Build dari nol | — | Lulus dalam 23 menit dengan 4 core yang dipakai bersama uji VM. DTB dan CRC identik dengan build bertahap |
| Alat VM bersama dengan kernel 4.19 | Kernel 4.19 | Lulus: dasar, EROFS, memori dan KernelSU |

Kernel HP diuji tanpa diubah. Kernel VM memakai sumber yang sama dengan
tambahan driver disk QEMU.

Hash image berubah di setiap build dari nol. Kunci tanda tangan modul dibuat
baru dan driver Wi-Fi menyimpan waktu build.

**NOT RUN:** penahan tulisan dengan driver eMMC MediaTek, KASAN
untuk image `-ksu-ram` dan `-recovery`, decode dan encode video, penskalaan gambar MDP, rotasi dan sensor dekat, arus PD di bawah 80 persen, pengisian sampai penuh, OTG, suspend dan pemakaian daya.

## Uji di HP

| Image `-ksu-ram` | Hasil | Penyebab |
|---|---|---|
| `2224d8497782` | Android mulai berjalan: 270 modul termuat, `userdata` terbuka, Keymaster, HWC dan GPU siap. **Animasi boot tidak muncul.** Tidak ada tulisan yang lolos ke eMMC, 30 MB tertahan di RAM | [Antarmuka vendor berubah](#boot-android-pertama) |
| `63f19838e3ac` | **Animasi boot tampil**, lalu layar kosong dan animasi berulang. Semua pesan galat antarmuka dari uji sebelumnya hilang. Tidak ada tulisan yang lolos ke eMMC, 93 MB tertahan di RAM | [`system_server` crash karena codec video](#boot-android-kedua) |
| `9ac4421b7243` | **Android berjalan penuh.** Layar, sentuh, Wi-Fi, suara, sinyal, pola kunci dan baterai 93 persen bekerja. Tidak ada tulisan yang lolos ke eMMC, 271 MB tertahan di RAM | [Sensor mati dan HP tidak bisa tidur](#boot-android-ketiga) |

| Image `-ksu` | Hasil | Penyebab |
|---|---|---|
| `9816606f5be4` | **Android berjalan dengan tulisan langsung ke eMMC.** Sensor cahaya bekerja. Getar, ketuk dua kali dan kamera mati. Memutar video me-restart tampilan Android | [Uraian](#boot-android-keempat) |

| Image `-recovery` | Hasil | Penyebab |
|---|---|---|
| `4ffc9fdd5877` | Menu tampil, tombol daya bekerja. Volume terbalik dan terasa lambat. adb tidak terbaca dan log tidak tersimpan | [Uraian](#uji-recovery-pertama) |
| `6dfaac39e996` | Log tersimpan lewat menu dan volume mengirim kode yang benar. adb tetap tidak terbaca | [Uraian](#uji-recovery-kedua) |
| `89107f7cbe6e` | Kabel Type-C terdeteksi, batas waktu layar 1 detik hilang. adb tetap tidak terbaca | [Uraian](#uji-recovery-ketiga) |
| `78d54d25112a` | **adb terbaca.** Layar, sentuh, tombol, USB dan pembacaan baterai bekerja | [Uraian](#uji-recovery-keempat) |
| `06adbe75fcb6` | Driver GPU tidak lagi tertahan dan kernel tidak crash selama 131 detik. Hasil job GPU belum diketahui | Berkas laporan kosong di komputer. Skrip kini juga menyimpan hasil di HP dan di log kernel |
| `6ccd94eca379` | **GPU bekerja** pada semua 45 titik frekuensi | [Uraian](#gpu) |
| `c2b213842447` | Uji kunci berhenti sebelum TEE dipanggil | `system_a` terbagi dua bagian, sedangkan program uji baru mendukung satu. Sudah diperbaiki |
| `0b96293827c5` | Kernel crash saat daemon TEE tersambung | Antrean notifikasi TEE dideklarasikan berisi satu elemen, sehingga pemeriksa batas array menghentikan kernel. Crash terulang di VM pada alamat yang sama dan sudah diperbaiki |
| `8b3fd3208b3d` | **TEE bekerja.** Daemon tersambung dan driver TEE menjawab tanpa crash. Kunci belum diuji | Program uji salah membaca panjang awalan blob sehingga kunci TEE dikira buatan perangkat lunak. Sudah diperbaiki. TEE tidak mencoba menulis RPMB |
| `80bddcc0e7c5` | **Kunci enkripsi terbuka.** | TEE membuka kunci metadata dan kernel membaca `userdata` dengan benar. Log berakhir pada restart yang diminta pengguna |

| Image `-probe` | Hasil | Penyebab |
|---|---|---|
| `87a565739ea1` | Kernel berjalan 3,2 detik, 48 modul dimuat, lalu restart berulang | `clk-disable-unused` dimuat terlalu awal dan membaca register I2C yang clock-nya mati |
| `eb88f45798e1` | Berhenti pada 1,2 detik, 80 modul dimuat | Driver daya tiruan `scpsys-dummy` terpasang menggantikan `mtk-scpsys` |
| `bfc32e9813dc` | Membeku pada 1,7 detik tanpa pesan, 130 modul dimuat | Belum terbukti, mungkin juga idle dalam. Saat itu regulator MT6360, yang memasok RAM, sedang didaftarkan |
| `62e201d66279` | 269 dari 270 modul dan KernelSU dimuat, lalu membeku pada 2,7 detik | Idle dalam CPU dipakai sebelum firmware MCUPM diberi tahu |
| `e49477efbea4` | Kernel berjalan sekitar 95 detik tanpa membeku, lalu masuk fastboot sendiri | Log kernel tidak ada, lihat [di bawah](#log-hilang-pada-uji-kelima) |
| `44899a65696e` | Kernel bertahan sampai akhir uji di setiap putaran, tetapi uji berulang dan tidak masuk fastboot | Log penuh oleh [underflow layar](#layar-pada-uji-keenam), jadi tanda selesai tertimpa |
| `1f5d81b2998b` | Semua 269 modul termuat dan eMMC terbaca. Uji selesai lalu masuk fastboot sendiri | [Layar macet karena fault IOMMU](#layar-macet-saat-serah-terima), data baterai kosong, GPU belum aktif |
| `7f94baddfcb1` | Logo tetap normal, tidak ada fault IOMMU, suhu dan tegangan baterai terbaca. Uji selesai lalu masuk fastboot sendiri | Image diagnostik: pin saat ini ditambah pelacak sementara |

### Boot Android pertama

Partisi `vendor` dibuat untuk kernel 4.19. Beberapa perintah antara pustaka vendor
dan driver berubah di 6.6, sehingga SurfaceFlinger berhenti berulang kali.
Ukuran dan nomor perintah dibandingkan dengan pustaka di dump stock.

| Gejala | Penyebab | Perbaikan di driver |
|---|---|---|
| `Failed to region_num, it must be 22`, lalu `output buffer not gpu writeable` | `gralloc` stock meminta 18 region per buffer, GED 6.6 hanya menerima 22 | GED menerima 18 sampai 22 region |
| `disp_idx 0, invalid layer num -1` | Argumen `LAYERING_RULE` stock 128 byte dengan lapisan 60 byte. Di 6.6 menjadi 288 dan 72 byte | Argumen lama dikenali dari ukurannya lalu diterjemahkan |
| `failed to initialize plane` | Composer stock mencari properti `PLANE_PROP_ALPHA_CON` dan `PLANE_PROP_PLANE_ALPHA` | Kedua properti ditambahkan dan diteruskan ke blending 6.6 |
| Belum sempat muncul di log | Composer stock menandai piksel premultiplied lewat modifier framebuffer yang ditolak 6.6 | Modifier itu diterima |
| `[hf_manager]Unknown command` | HAL sensor stock memakai paket 68 byte untuk semua perintah | Paket lama diterima |
| `hidlserver` crash tiap lima detik | Pustaka vendor mencari baris `Hardware` di `/proc/cpuinfo` | Modul `mtk_cpuinfo` mencetak baris itu |

Yang masih berbeda dari 4.19: 21 perintah PQ dan AAL tidak ada di 6.6, jadi warna
dan kecerahan adaptif belum mengikuti setelan vendor.

### Boot Android kedua

`system_server` crash sekitar empat detik setelah siap, di setiap putaran:

```text
StorageManagerService.isHevcDecoderSupported
IllegalArgumentException: lower must be less than or equal to upper
```

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| `system_server` crash | Daemon codec `vpud` stock memakai pesan 88 byte, sedangkan VCU 6.6 memakai 72 byte dan menolaknya. Daftar level H.264 dari encoder jadi kosong. Android lalu memakai batas 99 blok, lebih kecil dari ukuran minimum 160x160 (100 blok) di `media_codecs_c2.xml` stock | Driver codec 4.19 diport sebagai `mtk-vcodec-k419` dan VCU memakai protokol 4.19 |
| Baterai terbaca -1 lalu 0 persen | Daemon `fuelgauged` stock memakai pesan 4.19 yang ditolak driver 6.6, jadi persen tidak pernah dihitung | Penghitungan dilakukan di kernel, seperti saat recovery. Kini diganti [penerjemah pesan](#penghitung-baterai-dan-layar-saat-boot) |
| Wi-Fi tidak menyala | Driver Wi-Fi mengambil alamat memori bersama saat dimuat, padahal WMT baru menetapkannya kemudian. Firmware tidak tersalin dan chip menjalankan memori kosong sampai ujungnya | Alamat diambil saat Wi-Fi dinyalakan. Kegagalan menyalin kini dilaporkan |

```text
emi_mem_init: request_mem_region failed, pa(0x0) size(0x0) name(WIFI-EMI)
emi(0),off(1f8),val(7e500000);
<ASSERT> system/rom/cos/cos_dbg.c #211 - 0, 0xF0500001, 0xF0500000
```

Batas yang masih ada:

- Decode dan encode video di hardware belum pernah diuji. Daemon `vpud` memerlukan
  `/dev/ion`, yang baru ada sejak [perbaikan berikutnya](#boot-android-keempat).
- Penghitung di kernel tidak memakai data yang dipelajari `fuelgauged`, jadi persen
  baterai bisa sedikit kurang tepat. Sudah [diperbaiki](#penghitung-baterai-dan-layar-saat-boot).

### Boot Android ketiga

Android selesai boot dan berjalan sampai pengguna me-restart HP. Tidak ada crash
kernel atau galat eMMC. Yang rusak hanya SCP, prosesor kecil yang melayani sensor:

```text
[scp_dvfs]: [sync_ulposc_cali_data_to_scp]: ulposc2 calibration failed
```

SCP di-restart terus, sehingga rotasi, kecerahan otomatis dan sensor dekat mati.
Selama itu driver menahan HP agar tidak tidur, jadi baterai lebih boros.

| Penyebab | Perbaikan |
|---|---|
| `clk-fmeter-mt6833` tidak dikemas karena tidak punya node DTB. Tanpa pengukur frekuensi itu kalibrasi clock SCP selalu gagal | Modul dikemas dan dimuat di awal |
| Pesan pertama di mailbox 0 berukuran 11 kata di DTB 6.6, tetapi 9 kata di firmware stock. Semua pesan sesudahnya bergeser dua kata | Tabel kirim mengikuti DTB stock. Driver Voice Wakeup memakai format pesan 4.19 |
| 15 sensor khusus MediaTek dihapus di 6.6 dan sisanya bergeser nomor | Nomor dan daftar sensor 4.19 dikembalikan |

Dua penyebab terakhir ditemukan dari kode, karena uji berhenti di penyebab pertama.

### Boot Android keempat

Boot biasa pertama. Tidak ada crash kernel atau galat eMMC. Saat TikTok memutar
video, composer bawaan HP berhenti dan membawa serta SurfaceFlinger dan
`system_server`, sehingga tampilan Android mulai ulang.

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| Tampilan mulai ulang saat memutar video | `libdpframework` dan `vpud` bawaan HP mengambil buffer dan alamat hardware lewat `/dev/ion`, yang tidak ada di 6.6. Composer berhenti ketika penskalaan gambar gagal | Modul `mtk_ion` melayani perintah ION 4.19 dengan buffer dari DMA-BUF heap dan alamat dari IOMMU 6.6 |
| Getar mati | SELinux vendor hanya mengenal `/devices/platform/regulator_vibrator`. Node DTB 6.6 bernama `regulator-vibrator`, jadi HAL ditolak dan menganggap getar tidak ada | Nama node mengikuti stock, diperiksa pada setiap build |
| Log kernel hanya memuat beberapa detik terakhir | Satu underflow saat boot menyalakan log rinci layar untuk seterusnya. Ini juga membuang waktu CPU | Underflow tidak lagi mengubah tingkat log |
| Ketuk dua kali tidak menyalakan layar | **Belum diketahui.** Driver sentuh dan panel berperilaku sama dengan stock di komputer, dan peta tombol Android sudah benar. Layar mati tidak terekam di log | Gesture yang masuk saat HP tidur kini menunggu SPI siap. Setelan dan gesture dicatat di log |
| Kamera mati | Sensor S5KJN1, GC08A3 dan GC6133 serta lensa AW8601W belum diport ke 6.6 | — |

### Boot Android kelima

Getar bekerja. HP crash begitu TikTok memutar video. Kamera belum ada di image itu.

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| Crash saat memutar video | Node `ion` berada di luar bus `soc`, jadi jendela DMA-nya hanya 4 GB. Alamat codec mulai dari 4 GB dan MDP dari 8 GB. IOMMU gagal dipasang untuk keduanya dan alamatnya dikira alamat RAM | Node memakai jendela bus `soc`. `/dev/ion` tidak dibuat bila IOMMU gagal dipasang |
| Uji VM sebelumnya meloloskannya | IOMMU tiruan tidak menerjemahkan alamat dan tidak punya batas | IOMMU tiruan kini memakai jendela MT6833. Crash yang sama terulang sebelum perbaikan |
| Kamera mati | Driver belum diport | Driver sensor, lensa dan kalibrasi dari 4.19, serta driver ISP 6.6 |

```text
[   65.753133][ T2035] Unable to handle kernel paging request at virtual address ffffff81bfa00000
[   65.777164][ T2035]  dma_direct_sync_sg_for_device+0xd8/0x118
[   65.777244][ T2035]  ion_handle_map+0x104/0x198 [mtk_ion 14c4bcdf199c513f9151e11c5101649e66821b77]
```

Uji VM kamera menemukan empat masalah sebelum image dikirim: init DIP crash karena
dimuat sebelum MDP, init CCU memakai perangkat sebelum probe, EEPROM menolak nama
node X666, dan catu I/O sensor menunjuk regulator kosong.

### Boot Android keenam

Video TikTok bisa diputar. Gambar di layar rusak setelah beberapa menit, kamera
crash saat dibuka dan ketuk dua kali belum menyalakan layar.

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| Gambar rusak | DTBO stock mengganti daftar opsi layar dengan daftar 4.19, yang tidak memuat opsi bandwidth dan clock. Driver 6.6 menganggap opsi yang tidak tertulis sebagai mati, jadi layar tidak pernah meminta jatah memori dan kekurangan data | Kedua opsi ditulis di properti yang tidak diganti DTBO, dan driver kini membacanya |
| Ketuk dua kali | Tombolnya sampai ke Android, tetapi GSI hanya memetakannya ke bangun tidur bila `/proc/gesture_state` sudah ada saat skripnya jalan. Driver membuatnya setelah firmware sentuh dimuat, sekitar 10 detik terlambat | Berkas dibuat saat driver dimuat |
| Kamera crash | Pustaka vendor meminta alamat untuk larb 22 dan 23, nomor buatan 4.19 untuk CCU. `/dev/ion` menolaknya dan pustaka memakai pointer kosong | Satu jendela 64 MB untuk tiap inti CCU |
| Penghalang CCU berikutnya | Struktur permintaan memori program CCU berbeda dengan 4.19 | Memakai struktur 4.19 |
| Buffer ISP | Perintah menitipkan buffer ditolak, 78 kali di log | Driver memegang buffer sampai HAL melepasnya |

```text
[  124.354401] [DISP][E][IRQ] OVL0: frame underflow! 0 reqs are smi hang, cnt=4
```

Uji VM kamera gagal pada modul image lama di titik yang sama dan lulus pada yang
baru. Permintaan bandwidth layar tidak bisa diuji di VM. Hanya isi DTB gabungan
dan urutan muat drivernya yang diperiksa. Tanda tangan firmware CCU stock cocok
dengan kunci di driver, tetapi menjalankannya memerlukan HP.

### Boot Android ketujuh

Ketuk dua kali dan tampilan kamera bekerja. Foto dan video tidak bisa diambil,
senter mati dan kernel panic saat TikTok dipakai.

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| Video kamera gagal dan `vpud` crash | `/dev/ion` membagikan file milik HAL codec. SELinux stock melarang `vpud` memakainya, jadi buffer encoder tidak terpetakan. Di 4.19 setiap pembagian menghasilkan file baru milik pemanggil | `/dev/ion` membuat file milik pemanggil bila label SELinux-nya berbeda |
| Kernel panic saat TikTok dipakai | Setelah `vpud` crash, `mtk_vcu` memanggil fungsi pelepas decoder yang tidak pernah dipasang | Dipanggil hanya bila ada |
| Foto gagal | Pustaka kamera memakai dua kontrol encoder JPEG dari 4.19 untuk Exif dan letak gambar. Keduanya ditolak, sehingga gambar menimpa header | Kedua kontrol ditambahkan, dan encoder dijaga tetap di dalam buffer |
| Senter mati | Kanal flash MT6360 yang tidak tersambung terdaftar lebih dulu dari AW36514 dan menerima semua perintah | Kedua kanal dimatikan di DTB |

```text
type=1400 audit(0.0:1541): avc:  denied  { use } for  comm="venc_srv" path="/dmabuf:17020000.venc" dev="dmabuf" ino=554 scontext=u:r:vpud_native:s0 tcontext=u:r:mtk_hal_c2:s0 tclass=fd permissive=0
[  108.310375][ T8061] Unable to handle kernel paging request at virtual address fffffffffffffffc
[  108.333423][ T8061] pc : [0xffffffd7606fa4ec] mtk_vcu_release+0x15c/0x1ec [mtk_vcu]
```

Uji VM codec mengulang panic, penolakan SELinux dan kontrol JPEG yang hilang pada
modul image lama, lalu lulus pada yang baru. Encode H.264 dan JPEG serta nyala
senter memerlukan HP.

### Boot Android kedelapan

Foto tersimpan, senter menyala, video TikTok diputar dan gambar di layar tidak
rusak lagi. Kernel panic saat merekam video.

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| Kernel panic saat merekam | VCU menyalakan daya dan clock encoder lewat fungsi yang harus didaftarkan driver codec. Hasil port dari 4.19 tidak mendaftarkannya, jadi GCE menulis ke encoder yang mati | Fungsi kedua driver codec didaftarkan saat probe |

```text
[   75.456762][    C0] [DEVAPC]: Violation - master: GCE_M access violation slave: VENCSYS
[   75.456773][    C0] [DEVAPC]: Reason: power/clock is not enabled
[   75.464536][    C0] kernel BUG at ../kernel_device_modules-6.6/drivers/soc/mediatek/devapc/devapc-mtk-multi-ao.c:1016!
```

Uji VM codec kini merekam 60 gambar lewat `vpud` bawaan HP sampai ke GCE tiruan.
Modul image lama mengirim ke-60 perintah tanpa daya, yang baru selalu dengan daya.
Hardware encoder sendiri hanya bisa diuji di HP.

### Boot Android kesembilan

**Jangan pakai image `76f4c9cab19e` (20270102-1518).** Kernel panic saat modul
dimuat, sebelum Android berjalan.

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| Kernel panic pada detik ke-2 | Mailbox GCE aman menunda probe sampai driver MTEE siap, dan VCU ikut menunggu. Driver codec mendaftarkan fungsinya ke VCU saat probe, sebelum VCU ada | Fungsi didaftarkan saat codec dibuka, sama seperti driver `mtk-vcodec` donor |

```text
[    2.196415][    T1] Unable to handle kernel paging request at virtual address 0000000000011a00
[    2.237172][    T1] pc : [0xffffffd42a3e8b38] vcu_set_v4l2_callback+0x5c/0xc8 [mtk_vcu]
[    2.237215][    T1] lr : [0xffffffd42a402678] mtk_vcodec_dec_probe+0x60/0x47c [mtk_vcodec_k419]
```

Uji VM codec tidak menangkapnya karena mailbox aman dibuang dari DTB uji, sehingga
VCU selalu siap lebih dulu. Sekarang mailbox itu ditiru dan baru siap setelah semua
modul dimuat. Dengan urutan itu image lama panic di alamat yang sama seperti di HP.

### Boot Android kesepuluh

Image `c1e2d418f2a4` (20270102-1543) boot normal dan **merekam video bekerja**. Log
kernel tidak memuat panic, peringatan atau pelanggaran akses.

Yang tersisa di log:

- `destroying dmabuf with non-zero task refs` muncul 164 kali. Ini penghitung memori
  per proses di kernel AOSP yang tidak kembali ke nol saat buffer dilepas. Buffernya
  tetap dilepas. Jalur yang membuat hitungannya meleset belum dicari.
- Satu aplikasi crash sekali karena zygote gagal membuka APK overlay GSI.

### Pengisian daya tidak tampil

Di image `c1e2d418f2a4` Android tidak menampilkan tanda mengisi dan layar tidak
menyala saat kabel dipasang. Di kernel 4.19 keduanya normal. Log pengguna
menunjukkan baterai sebenarnya terisi dari charger PD, tetapi daftar charger yang
dibaca Android kosong:

```
Vbat=4395 vbats=4401 vbus:4956 ibus:310 I=303 T=37 uisoc:93 type:std>std
healthd: battery l=93 v=4296 t=37.0 h=2 st=2 c=-113500 fc=2946000 cc=1 chg=
mtk_charger_probe: No pd_adapter found
```

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| Android tidak tahu ada charger | Layanan health vendor mencatat catu daya sekali saat mulai dan melewati yang jenisnya belum diketahui. Kernel 4.19 menyediakan `ac` dan `usb`, kernel 6.6 tidak | `mtk_charger` menyediakan keduanya dengan jenis tetap |
| PD tidak pernah dipakai | `mtk_charger` mencari adaptor PD 0,2 detik sebelum port Type-C siap dan tidak mencari lagi | Adaptor dicari lagi setiap kali kabel dipasang |
| PD tetap tidak mulai setelah adaptor ditemukan | Batas arus suhu 3,15 A dianggap penghalang, padahal PD hanya memakai 3 A | Batas yang tidak lebih rendah dari arus PD diabaikan |
| Kernel akan crash saat PD mulai | Data baterai dicari terlalu awal dan hasil gagalnya tetap dipakai | Baterai dicari lagi lewat namanya |
| PD bisa meminta lebih dari 5 V | Kontrak awal dan indeks lama tidak diperiksa, sama seperti di 4.19 | Kembali ke 5 V |
| Arus charger biasa 2,05 A | Nilai 2 A dari DTB stock tertimpa nilai bawaan driver | Nilai DTB dipakai |

Dua yang pertama terlihat di log HP. Sisanya ditemukan di kode dan di VM. Uji
[`typec.py`](../../profiles/6.6/tools/vm/typec.py) gagal pada modul lama dan lulus
pada modul baru.

**Terbukti di HP** dengan image `4d8e85a99e50` (20270102-1606). Android membedakan
charger (`chg=a`) dari komputer (`chg=u`), dan kontrak PD 5 V terbentuk:

```
healthd: battery l=90 v=4399 t=38.0 h=2 st=2 c=559600 fc=2946000 cc=1 chg=a
TCPC-PE:SelectCap1, rdo:0x130320c8
TCPC-PE:pd_state=8
pd_adapter pd_adapter: pd_tcp_notifier_call: sink vbus mv:5000, ma:2000, type:132
Vbat=4402 vbats=4382 vbus:4637 ibus:1722 I=696 T=38 uisoc:90 type:std>std idx:0 ta_stat:0
```

Arus PD sampai 3 A belum teruji karena baterai masih 90 persen.

Seperti di stock, PD hanya dipakai di bawah 80 persen. Di atas itu charger yang sama
dipakai dengan batas charger biasa.

### Penghitung baterai dan layar saat boot

Dua perubahan sesudah image 1606. **Terbukti di HP** dengan image `fea6c507d4ec`
(20270102-1701): layar hitam hilang dan persen baterai wajar. Layanan asli membaca
data lama, sehingga siklus baterai terbaca 403, bukan lagi 1:

```
fuelgauged: [dod_init_result]NVRAM_ready 1 ... rtc_invalid 1 rtc_ui_soc 0
healthd: battery l=92 v=4220 t=39.0 h=2 st=2 c=10300 fc=2946000 cc=404 chg=u
```

`rtc_invalid 1` berarti persen terakhir di RTC belum dipakai saat boot itu. Mungkin
hanya karena peralihan dari penghitung kernel. Perlu dilihat lagi sesudah reboot.

**Penghitung baterai.** Kernel 6.6 menolak pesan `fuelgauged` stock, jadi selama ini
persen dihitung kernel tanpa data penuaan baterai. Driver kini menerjemahkan 88
perintah 4.19 ke perintah 6.6. Ke-191 setelan yang diterima layanan itu sama dengan
stock. Data yang dipelajari sejak 4.19 di `/mnt/vendor/nvcfg/fg` dipakai lagi.
Bila layanan tidak muncul dalam 60 detik, kernel menghitung sendiri.

| Uji [`baterai.py`](../../profiles/6.6/tools/vm/baterai.py) dengan layanan asli HP dan PMIC tiruan | Hasil |
|---|---|
| Baterai dikosongkan | 61 turun ke 54 persen |
| Layanan dimatikan lalu dijalankan ulang | Lanjut dari 54 persen |
| Baterai diisi | Naik ke 68 persen |
| Tanpa layanan | Kernel mengambil alih sesudah 60 detik |
| Semua di atas kecuali yang terakhir, dengan KASAN | Sama, tanpa laporan |
| Driver lama | Gagal, pesan layanan ditolak |

**Layar hitam sebelum animasi boot dan menu recovery.** Kernel 4.19 tidak begitu. Log
HP menunjukkan driver layar baru aktif sepuluh detik setelah modul terakhir:

```
13:11:40.603 x666-init: muat wlan_drv_gen4m_6833.ko 266
13:11:40.631 disable_unused clk [2]: mm_disp_ovl0 done
13:11:50.803 mediatek-drm 14000000.dispsys_config: bound 14013000.dsi
```

DTB menyebut kanal GCE milik chip jembatan MT6382. Kanal itu tidak dipakai dan tidak
punya driver, tetapi kernel menunggunya sampai batas waktu. Sementara itu jam layar
dimatikan karena dianggap tidak terpakai, sehingga logo bootloader hilang. Rujukan
itu dilepas. Tahap `audit` kini menolak DTB yang menunggu perangkat tanpa driver.

### Uji recovery pertama

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| adb tidak terbaca | Init stock menulis `cmode 2`, yang berarti mode host. Biasanya hanya berjalan pada `ro.debuggable=0`, tetapi syarat itu dihapus saat image dibuat | Baris `cmode` dihapus dari image |
| USB bisa tidak aktif bila kabel terpasang sejak boot | Driver extcon hanya menunggu perubahan dari driver pengisi daya. Ditemukan dari kode, belum terbukti di HP | Keadaan kabel diperiksa sekali saat probe |
| Volume terbalik | DTB memakai peta tombol papan referensi | Peta tombol mengikuti DTBO stock |
| Log tidak tersimpan | HP restart biasa sekitar 3,5 menit setelah boot, sebelum crash yang disengaja | Restart dari menu atau adb sekarang menyimpan log |
| Tombol terasa lambat | Belum diketahui, perlu log | — |

Menu recovery digambar oleh kernel 6.6, jadi jalur layar terbukti bekerja.

### Uji recovery kedua

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| adb tidak terbaca | `tcpci_late_sync` tidak dikemas karena tidak punya node DTB. Tanpa modul itu interupsi Type-C tidak pernah dinyalakan, sehingga kabel dan jenis charger tidak terdeteksi | Modul dikemas dan dimuat di akhir |
| Menu lambat | Keluar dari idle, driver menulis ulang porch ke bridge MT6382 walaupun tidak berubah. Penulisan itu menunggu DSI berhenti, yang tidak terjadi di mode video, sampai batas 1 detik | Penulisan dilewati bila panel tidak punya porch hemat daya |
| Log hanya memuat 12 detik terakhir | Satu underflow menyalakan log rinci layar tanpa batas | Log rinci dimatikan selama uji, pesan USB masuk ringkasan |

```text
[   59.710408] mt6360_pmu_chg mt6360-chg.2.auto: mt6360_pmu_pwr_rdy_evt_handler: pwr_rdy = 1
[   58.558790] [DISP]<0>(0)[cmdq][err] timeout for thread:0x00000000296a6bb2 idx:0 usage:2
[   58.559240] [DISP][E]mtk_crtc_cmdq_timeout_cb cmdq timeout, crtc id:0
```

Perbaikan Type-C dan menu terbukti di HP pada [uji ketiga](#uji-recovery-ketiga).

Sebuah Redmi MT6833 dengan kernel 6.6.118 dari pabrik dipakai sebagai pembanding.
`modules.load` dan `modules.load.recovery` di `vendor_boot`-nya sama-sama memuat
`tcpci_late_sync` sesudah `rt_pd_manager`, dan node Type-C-nya memakai GPIO
interupsi yang sama. Modul lain yang hanya ada di Redmi belum dibutuhkan: driver
khusus perangkat itu, alat diagnosis, driver tanpa node di DTB X666, dan
`cmdq-bdg-mailbox` yang tidak dipanggil driver layar. Tidak ada
berkas dari firmware itu yang dipakai atau disimpan di repo.

### Uji recovery ketiga

Port Type-C mengenali komputer dan adbd sudah siap, tetapi jenis charger tidak
pernah diteruskan ke driver USB:

```text
[   43.215379] <   43.215>TCPC-TYPEC:** Attached.SNK
[   43.216361] mtk-extcon-usb extcon_usb: old_state=0, new_state=1
[   43.229429] mt6360_pmu_chg mt6360-chg.2.auto: mt6360_pmu_pwr_rdy_evt_handler: pwr_rdy = 1
```

`mtk_chg_type_det` seharusnya ikut menjawab di antara baris itu. Modul itu
mencari `type_c_port0` lewat nama saat probe dan menyerah dengan `-ENODEV` bila
belum ada. Di image, `tcpc_mt6360` dimuat hampir satu detik sesudahnya.
`mtk_pd_adapter` punya cacat yang sama, sehingga PD juga tidak akan aktif.

| Perbaikan | Isi |
|---|---|
| Driver | Kedua driver kini menunggu port dengan `-EPROBE_DEFER` |
| Urutan muat | [`modules.order`](../../profiles/6.6/devices/modules.order) memuat port sebelum pemakainya, sama seperti di Redmi. `mtk_charger` mencari adaptor PD hanya sekali, jadi perbaikan driver saja tidak cukup |
| Uji VM | [`typec.py`](../../profiles/6.6/tools/vm/typec.py) memasang dan mencabut kabel tiruan. Image lama gagal dengan gejala yang sama seperti di HP, image baru lulus |

Perbaikannya terbukti di HP pada [uji keempat](#uji-recovery-keempat).

### Kunci enkripsi

**Terbukti di HP.** `vold` menyimpan kunci metadata dalam keadaan terbungkus, dan
hanya applet Keymaster di TEE yang bisa membukanya. TEE membukanya tanpa meminta
kenaikan versi. Superblock F2FS terbaca, dan empat potongan `userdata` yang
didekripsi kernel sama dengan hitungan program uji.

Belum terbukti: kunci per pengguna yang memakai PIN atau pola, penulisan ke
`userdata` dan RPMB, serta daemon TEE dengan argumen lengkap seperti di Android.

| Bagian | Hasil |
|---|---|
| Driver TEE | Versi 500. Antarmuka untuk daemon dan service sama dengan 4.19 |
| Daemon TEE bawaan | Memuat semua driver TEE lewat driver kernel di VM |
| Struktur eMMC yang disalin driver RPMB | Bagian yang dipakai sama dengan kernel 6.6.118 |
| Penolakan tulis RPMB | Benar di 64 kombinasi perintah, diuji di komputer |

**Versi patch di header `boot` harus sama dengan `boot` yang dipakai HP.** Image
6.6 sampai `6ccd94eca379` memakai dump 2024-06, sedangkan image 4.19 yang berjalan
di HP memakai 2023-04. Kunci terikat ke versi patch, sehingga Android bisa menaikkan
versi kunci dan membuat 4.19 tidak bisa membuka data lagi. Semua image sekarang
memakai basis B-OP 230421, sama seperti 4.19. Image lama tidak pernah menjalankan
Android, jadi data tidak terpengaruh.

TEE melaporkan versi patch boot 2030-01-01, bukan nilai dari header. Asalnya belum
ditelusuri, jadi aturan basis di atas tetap berlaku.

### Uji recovery keempat

| Bagian | Hasil di HP |
|---|---|
| USB | Peran `device`, `high-speed`, `configured`. adb dipakai mengambil laporan |
| Jenis charger | Port komputer dikenali sebagai SDP |
| Sentuh | Koordinat berubah mengikuti geseran jari |
| Tombol | Volume mengirim kode yang benar |
| Layar | Menu tampil, tidak ada batas waktu DSI. Dua underflow saat layar menyala pertama kali |
| Suhu | Baterai 33 °C, CPU 37 °C |
| Kestabilan | Sekitar 98 detik sampai crash yang disengaja |

```text
[   13.551817] mt6360_pmu_chg mt6360-chg.2.auto: mt6360_chgdet_post_process: Charger Type: STANDARD_HOST
[   14.388041] mt6360_pmu_chg mt6360-chg.2.auto: mt6360_dump_registers: ICHG = 500mA, AICR = 500mA, MIVR = 4400mV, IEOC = 200mA, CV = 4400mV
[   14.388129] mt6360_pmu_chg mt6360-chg.2.auto: mt6360_dump_registers: CHG_EN = 1, CHG_STATUS = done, CHG_STAT1 = 0x80
```

Batas arus dan tegangan sama dengan stock. Pengisian berhenti di 93 % dan
4,32 V, di bawah batas 4,4 V. Sebelum jenis charger dikenali, arusnya 769 mA.
Penyebabnya belum diketahui dan perlu diuji ulang dengan baterai di bawah 80 %.

### Layar macet saat serah terima

Ringkasan log dari uji ketujuh menunjukkan awal macetnya:

```text
translation fault:port=L1_OVL_2L_RDMA0,mva=0x76b69000,pa=0x0
[DISP][E][IRQ] OVL0_2L: frame underflow! 4 reqs are smi hang, cnt=0
```

`0x76b69000` berada di framebuffer bootloader (`0x769b0000`). Pelacak pada uji
kedelapan menunjukkan urutannya:

```text
x666 24 us: con=0 addr=769b0000
x666 2822 us: con=1 addr=769b0000
x666 2823 us: con=1 addr=fe000000
```

GCE menyalakan IOMMU dan mengganti alamat hampir bersamaan, tetapi OVL baru
memakai alamat baru di frame berikutnya. Sisa frame yang sedang dibaca memakai
alamat lama dan ditolak. Framebuffer itu sekarang dipetakan 1:1 selama serah
terima, seperti yang dilakukan driver untuk MT6989. Hasilnya:

- Tidak ada lagi fault IOMMU dan logo tetap tampil normal.
- Masih ada satu underrun sekitar 60 ms setelah serah terima, lalu layar stabil
  sampai akhir uji. Penyebabnya belum dicari.

### Baterai dan GPU

Manajer baterai dulu berhenti permanen karena probe lebih dulu daripada gauge.
Sekarang ia menunggu. Suhu 34,0 °C dan tegangan 4,14 V terbaca. Kapasitas masih
`-1` karena dihitung oleh layanan Android yang tidak berjalan di uji ini.

GPU menunggu `fhctl`, yang saat itu belum diaktifkan. Lihat
[GPU](#gpu).

### Layar pada uji keenam

Driver layar 6.6 mengambil alih panel dari bootloader dan DSI berjalan, tetapi
OVL tidak menerima data dari RAM. Sekitar 9.800 underflow tercatat:

```text
[DISP][E][IRQ] RDMA0: underflow! cnt=9814
[DISP]phy_L0:(0,0,1080x2408)
[DISP]pitch=4352,addr=0xfe000000,source=mem,aen=1,alpha=255,cl=0x0
[DISP]ovl rdma0 status:(en=1,fifo_used:0,GMC=0x3ff03ff)
[DISP]out_ready:0,out_valid:0,smi_busy:1,smi_greq:0
[DISP]mode:BURST_VDO_MODE,high_speed:1,FSM_State:idle
```

`0xfe000000` adalah alamat IOMMU, bukan alamat framebuffer bootloader. Clock SMI
dan IOMMU menyala menurut register MMSYS. Pesan awal boot tertimpa. Penyebabnya
baru terlihat pada [uji ketujuh](#layar-macet-saat-serah-terima).

### Log hilang pada uji kelima

Catatan bootloader di `expdb` menunjukkan LK menyalin pstore hanya setelah crash
atau watchdog, lalu memulihkannya di boot berikutnya. Uji kelima berakhir dengan
restart biasa, jadi tidak ada yang disimpan:

```text
[RGU] rst from: kernel
[RGU] STA from reg:       0x40000000
[FASTBOOT] reboot to boot loader
```

Setelah crash, catatannya berbeda:

```text
[RGU] STA from reg:       0xA0000000
kedump add: SYS_PSTORE_RAW[1] e0000/e0000@1a00
kedump: found content in expdb
kedump: read SYS_PSTORE_RAW from offset 0x1a00 size 0xe0000
```

Lama boot dihitung dari jam RTC di catatan itu. Image berikutnya mengakhiri uji
dengan crash yang disengaja. Status driver pada uji kelima tidak diketahui.

### Bukti uji sebelumnya

Bukti dari uji pertama:

```text
Machine model: MT6833V/PNZA
x666-init: muat clk-mt6833-bus.ko 47
Kernel panic - not syncing: Asynchronous SError Interrupt
 mtk_cg_bit_is_cleared+0x68/0xb8 [clk_common]
 disable_unused_probe+0xe8/0x224 [clk_disable_unused]
```

Uji itu membuktikan bootloader menerima kernel, DTB, DTBO dan ramdisk kita, dan
log bisa dibaca dari 4.19 sesudahnya. Urutan muat kini diatur di
[`modules.first`](../../profiles/6.6/devices/modules.first) dan
[`modules.last`](../../profiles/6.6/devices/modules.last). VM tidak bisa
menangkap bug seperti ini karena register MT6833 tidak ada di sana.

Bukti dari uji kedua:

```text
x666-init: muat scpsys-dummy.ko 52
[DEVAPC]: Vio Addr:0x15020004, High:0x0, Bus ID:0x132, Dom ID:0x0
[DEVAPC]: Reason: power/clock is not enabled
kernel BUG at ../kernel_device_modules-6.6/drivers/soc/mediatek/devapc/devapc-mtk-multi-ao.c:1016!
```

`scpsys-dummy` hanya mencatat urutan daya tanpa menyalakan blok apa pun.
Simbolnya sama dengan `mtk-scpsys`, dan modpost memilih yang tiruan. Driver itu
tidak lagi dibangun. Audit kini gagal bila driver tiruan menggantikan driver
asli. Register, bit status dan bit proteksi bus driver asli sama dengan 4.19.

Baris terakhir dari uji ketiga:

```text
x666-init: muat i2c-mt65xx.ko 130
mt6360-regulator mt6360-regulator.4.auto: mt6360_regulator_probe, sdcard_hlact: 1
```

Driver 6.6 membaca bit perintah untuk mengetahui apakah sebuah rel menyala,
sedangkan 4.19 membaca bit status. Rel RAM yang dinyalakan oleh urutan daya chip
bisa terlihat mati, lalu dinyalakan ulang. Perilakunya kini disamakan dengan
4.19, dan register tiap rel dicatat sebelum didaftarkan.

Bukti dari uji keempat:

```text
x666-init: modul dimuat 269
x666-init: modul gagal 0
x666-init: kernelsu 0
x666-init: uji berjalan 0
mt6359p-sound mt6359p-sound: get_hp_dctrim_offset(), get on_valueR
```

Log berhenti 45 ms setelah program uji mulai tidur. Modul yang dilewati adalah
`omnivision_tcm`, yang saat probe tidur sekitar 220 ms. Jadi kernel membeku dua
kali saat semua CPU menganggur, bukan karena driver tertentu.

Kernel 4.19 hanya memakai WFI sampai firmware MCUPM menerima pengaturannya,
menyatakan siap, dan HP sudah menyala 60 detik. Driver 6.6 melakukannya untuk
MT6781 saja. Ia juga memanggil fungsi firmware nomor 5 untuk tujuan lain,
padahal di firmware X666 nomor itu berarti alamat mailbox. Keduanya kini
disamakan dengan 4.19. `/init` menahan idle dalam sampai driver itu dimuat.
Jendela antara 0,07 detik dan `/init` belum tertutup, tetapi keempat boot
melewatinya. Sebab ini masih dugaan sampai image berikutnya diuji.

Charger juga salah driver: versi mainline `mt6360_charger` merebut node dari
`mt6360_pmu_chg`, sehingga Type-C terus menunggu. Yang mainline tidak lagi
dikemas. Batas pengisian tetap sama dengan stock.

Image uji kini [melanjutkan sendiri](FLASH.md#bila-kernel-crash) setelah crash.

### Modul yang gagal di VM

`scp`, `ccci_fsm_scp`, `nanohub`, `mtk-vow`, `mtk-scp-vow`, `mt6833_dcm` dan
`mtk_perf_common` memerlukan register atau firmware yang tidak ada di QEMU.
`cam_qos` dan `camera_isp` mencari node kamera. Keduanya termuat di uji kamera.

### Sentuh mati setelah bangun tidur

Di image `4d8e85a99e50` (20270102-1606) sentuh tiba-tiba mati setelah HP bangun
tidur. Log pengguna:

```
16:55:46.658 zeroflash_do_romboot_firmware_download info: Prepare ROMBOOT firmware download
16:55:46.710 spi_master spi4: noqueue transfer failed
16:55:46.710 ovt_tcm_spi_write error: (line 554) Failed to complete SPI transfer, error = -12
16:55:52.130 ovt_tcm_resume error: (line 2973) Failed to wait for completion of host download
```

Firmware sentuh dikirim ulang setiap kali layar menyala. Driver SPI 6.6 meminta
buffer terima pada setiap pengiriman, tidak seperti 4.19, jadi kernel mencari
157 KB memori berurutan setiap kali. Saat RAM penuh permintaan itu gagal. Driver
sentuh kini menyimpan buffer dari pengiriman pertama.

[`sentuh.py`](../../profiles/6.6/tools/vm/sentuh.py) menjalankan kode pengiriman yang asli
setelah semua memori berurutan habis. Kode lama gagal dengan galat yang sama, kode
baru lulus, juga dengan KASAN. **Terbukti di HP** dengan image `fea6c507d4ec`: sentuh
tetap bekerja setelah bangun tidur dan log tidak memuat galat sentuh.

## Bug yang ditemukan tanpa HP

| Bug | Akibat bila lolos |
|---|---|
| Driver log bootloader membaca alamat kosong karena format header berbeda | Kernel panic saat boot |
| Penanda Trustonic tidak ada di DTB | Penyimpanan aman tidak jalan, `userdata` bisa gagal dibuka |
| DTB memakai tabel baterai papan acuan MediaTek | Persentase baterai salah dan HP mati di tegangan yang keliru |
| Bootloader tidak menemukan `scp_sramSize` di DTB baru | SCP tidak dimuat, sensor mati |
| Driver BTIF menunggu tanpa batas | Boot tertahan bila perangkatnya tidak muncul |
| KernelSU tidak menghitung ukuran policy baru | Modul dengan banyak aturan merusak pemuatan policy berikutnya |
| KernelSU tidak menandai tipe tujuan transisi nama | Aturan `type_transition` dengan nama file diabaikan kernel |

Dua bug KernelSU itu sudah diperbaiki di port 4.19. Fork utamanya belum diubah.

## GPU

**Bekerja di HP.** Mali-G57 MC2 menjalankan 5.600 job tanpa kesalahan pada 45 titik,
dari 390 sampai 1068 MHz. Frekuensi dan tegangan yang dibaca kembali sama dengan
tabel. Chip ini segmen 3, yang juga mendapat 1068 MHz di kernel stock. Daya GPU
mati sendiri saat idle.

```text
x666: 0 GPU benar: 100 job, antarmuka 11.0 [GPU-REALOPP]   FmeterFreq: 0, Con1Freq: 1068000, ReguVolt: 85000, ReguVsram: 85000
x666: 44 GPU benar: 100 job, antarmuka 11.0 [GPU-REALOPP]   FmeterFreq: 0, Con1Freq: 390000, ReguVolt: 57500, ReguVsram: 75000
x666: GPU benar: 1000 job, antarmuka 11.0 [GPU-REALOPP]   FmeterFreq: 0, Con1Freq: 0, ReguVolt: 0, ReguVsram: 0
```

Job ini hanya menulis nilai ke memori. Shader, beban lama, suhu saat bermain dan
library vendor belum diuji. Frekuensi dibaca dari register PLL karena pengukur
frekuensi selalu melapor nol.

Yang dicocokkan dengan kernel dan firmware stock:

| Bagian | Hasil |
|---|---|
| Driver Mali | r32p1 di stock dan 6.6, sesuai library vendor |
| Urutan daya MFG0–3 dan proteksi bus, termasuk `WAY_EN` | Sama |
| Perintah pindah frekuensi ke MCUPM | Sama. Firmware HP membalas nomor transaksi yang diminta driver 6.6 |
| PLL selain MFGPLL | Firmware mengabaikan pembagi, jadi PLL itu tetap diatur langsung seperti di 4.19 |
| Tabel tegangan | Stock punya tiga, dipilih lewat efuse. 6.6 hanya membawa yang terendah, sampai 50 mV terlalu rendah. Dua tabel lain ditambahkan |
| Batas frekuensi | 6.6 memberi 1068 MHz pada chip kode 7 dan 8. Stock membatasinya di 955 MHz dan batas itu dipakai lagi |

Di VM, ketiga tabel tegangan menjalani semua titik frekuensi dengan register,
regulator dan firmware MCUPM tiruan. Mali tidak ada di VM. Di HP, program uji di
[image recovery](RECOVERY.md#jalankan) mengirim job ke GPU dan memeriksa hasilnya.

## Yang masih berisiko di HP

- **Bootloader.** Batas ukuran dan cara memakai DTB [sudah dibaca](BOOTLOADER.md)
  dari firmware yang lebih baru daripada yang ada di HP.
- **Firmware lama.** SSPM, MCUPM, SPM dan SCP dibuat untuk kernel 4.19.
- **Suspend.** Belum pernah terjadi di 6.6, karena SCP yang gagal menahan HP tetap
  bangun. HP bisa macet saat pertama kali tidur.
- **Kamera.** Rekaman panjang dan semua resolusi belum diuji.
- **Layar.** 21 perintah DRM untuk PQ dan AAL tidak ada, jadi HAL warna
  mungkin gagal.
- **Baterai.** Persen dari `fuelgauged` baru dipakai sebentar. Satu siklus penuh belum
  diuji.
- **Lampu layar.** Setiap perubahan kecerahan mencetak peringatan `leds-mtk.c:261`.
  Kecerahannya tetap berubah, tetapi log cepat penuh.
- **GPU.** Shader dan beban penuh belum diuji. Kegagalan pindah frekuensi
  sengaja menjatuhkan kernel, seperti di 4.19.
- **RAM.** Buffer `trace_printk` memakai sekitar 11 MB.
