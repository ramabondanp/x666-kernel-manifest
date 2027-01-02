# Status kernel 6.6 X666

[Rencana](PLAN.md) · [Cara build](BUILD.md) · [Status 4.19](../4.19/STATUS.md)

**K1 sampai K3 selesai.** Di HP semua 269 modul termuat, eMMC terbaca, logo
bootloader tetap tampil dan log tersimpan. Android belum pernah dijalankan dengan
kernel ini. K4 berjalan lewat [uji recovery](RECOVERY.md): menu recovery tampil
dan tombol volume serta daya bekerja. Sentuh, USB, GPU, pengisian dan fungsi
lain belum terbukti.
Diperbarui 2 Januari 2027.

## Ringkasan

| Bagian | Hasil |
|---|---|
| Kernel | 6.6.118, terbangun dengan CFI dan tanpa LTO, sama seperti config GKI |
| Modul | 484 terbangun, 270 dikemas |
| Ukuran `boot` | Tersisa 6,2 MB dari 41,9 MB. Varian KernelSU tersisa 6,1 MB |
| Audit | Semua simbol dan CRC modul cocok dengan kernel dan modul build yang sama |
| DTB | Overlay stock dapat digabung |
| Batas pengisian dan data baterai | Sama dengan stock, diperiksa pada setiap build |
| Driver yang sudah diport | Panel, sentuh, sidik jari, flash, amplifier speaker, batas pengisian |
| Driver yang belum diport | Kamera dan lensa, HVDCP, TC30 |

## Pin

| Sumber | Commit |
|---|---|
| Kernel | AOSP `2a6719a1c8d1` ditambah satu [patch F2FS](../../profiles/6.6/patches/common/0001-f2fs-accept-the-tran_gc-mount-option.patch) |
| `x666-kernel_device_modules-6.6` | `6d6bbb86e08e`, dari Motorola `1561b421959f` |
| `x666-vendor_modules-6.6` | `6a6b909151f5` |
| KernelSU | `803701fe8f6f` ditambah satu [patch](../../profiles/6.6/patches/kernelsu/selinux-policy-size.patch) |

Dua repo `x666-` itu masih privat. Repo modul perangkat dimulai dari satu
commit impor. Riwayat Motorola tidak ikut karena terlalu besar. 45 berkas uji
Mali r47p0 dibuang karena bertanda rahasia milik ARM dan tidak dipakai X666.

| Image | SHA-256 |
|---|---|
| `boot-x666-6.6.img` | `e7db7dc48eb6f08e1bffa14b02eb87e3f942033e11d24ad6858c7b025701bddd` |
| `boot-x666-6.6-ksu.img` | `45e4f71735548fee68cdaf534aec370080ffe1d1f8f9b28b362d34a3dfbf3423` |
| `boot-x666-6.6-ksu-probe.img` | `44d083ea41f150702a9dd7e554327f82a76dd28f4156018a2819d2d02f8c2c80` |
| `boot-x666-6.6-recovery.img` | `89107f7cbe6e1e83bb0f72f0b00ae595d317eb8c44a272fc1c90f118b3f91470` |

## Uji

| Uji | Kernel yang dipakai | Hasil |
|---|---|---|
| Memuat 270 modul | Kernel HP | 263 termuat tanpa peringatan. Tujuh [butuh hardware](#modul-yang-gagal-di-vm) |
| Boot dengan alamat muat bootloader X666 | Kernel HP | Lulus |
| Image uji boot: menunggu, mencatat status, crash, lalu meminta fastboot di boot berikutnya | Kernel HP | Lulus |
| Image uji boot dengan satu modul yang sengaja macet | Kernel HP | Lulus, dilewati pada boot berikutnya |
| Enam modul sengaja macet berturut-turut, batas waktu dipendekkan | Kernel HP | Lulus, langsung ke fastboot dan potongan log tersimpan |
| Image `-recovery`: partisi dikunci, menu recovery stock tampil, hapus data ditolak, lalu fastboot | Kernel HP dengan layar, tombol dan eMMC tiruan | Lulus, isi disk tidak berubah |
| Image `-recovery`: restart lewat menu | Kernel HP dengan layar, tombol dan eMMC tiruan | Lulus, log tersimpan lalu ke fastboot |
| Image `-recovery` pada boot biasa, sebelum dan sesudah uji selesai | Kernel HP | Lulus, ke recovery lalu ke fastboot |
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

**NOT RUN:** image terbaru di HP, semua fungsi hardware, KASAN untuk 6.6, pengisian,
suhu dan pemakaian daya.

## Uji di HP

| Image `-recovery` | Hasil | Penyebab |
|---|---|---|
| `4ffc9fdd5877` | Menu tampil, tombol daya bekerja. Volume terbalik dan terasa lambat. adb tidak terbaca dan log tidak tersimpan | [Uraian](#uji-recovery-pertama) |
| `6dfaac39e996` | Log tersimpan lewat menu dan volume mengirim kode yang benar. adb tetap tidak terbaca | [Uraian](#uji-recovery-kedua) |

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

Penyebab adb dibuktikan dari kode dan isi image. Hasil perbaikannya belum diuji
di HP.

Sebuah Redmi MT6833 dengan kernel 6.6.118 dari pabrik dipakai sebagai pembanding.
`modules.load` dan `modules.load.recovery` di `vendor_boot`-nya sama-sama memuat
`tcpci_late_sync` sesudah `rt_pd_manager`, dan node Type-C-nya memakai GPIO
interupsi yang sama. Modul lain yang hanya ada di Redmi belum dibutuhkan: driver
khusus perangkat itu, alat diagnosis, driver tanpa node di DTB X666, dan
`cmdq-bdg-mailbox` yang tidak dipanggil driver layar. Tidak ada
berkas dari firmware itu yang dipakai atau disimpan di repo.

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

GPU menunggu `fhctl`, yang belum diaktifkan karena protokol MCUPM pada
firmware HP belum dicocokkan. GPU dikerjakan di [K5](PLAN.md#tahap).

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

## Yang masih berisiko di HP

- **Bootloader.** Batas ukuran dan cara memakai DTB [sudah dibaca](BOOTLOADER.md)
  dari firmware yang lebih baru daripada yang ada di HP.
- **Firmware lama.** SSPM, MCUPM, SPM dan SCP dibuat untuk kernel 4.19.
- **SCP.** Ukuran pesan deteksi kata kunci suara 9 kata di stock dan 11 di 6.6.
  Fitur ini perlu disesuaikan sebelum dipakai.
- **Layar.** 21 perintah DRM untuk PQ dan AAL tidak ada, jadi HAL warna
  mungkin gagal.
- **Baterai.** Tiga opsi perkiraan penuaan baterai aktif di stock tetapi mati di
  driver 6.6. Struktur data untuk layanan `fuelgauged` belum dibandingkan.
- **Lompatan frekuensi.** `fhctl` gagal karena jalur MCUPM mati di config.
  Protokolnya perlu dibandingkan dengan firmware stock sebelum dinyalakan.
- **GPU.** Domain daya `mfg1` di 4.19 punya satu langkah proteksi bus tambahan
  (`MFG1_PROT_STEP0_WAY_EN`) yang tidak ada di 6.6. Periksa sebelum uji GPU.
- **RAM.** Buffer `trace_printk` memakai sekitar 11 MB.
