# Status kernel 6.6 X666

[Rencana](PLAN.md) · [Cara build](BUILD.md) · [Status 4.19](../4.19/STATUS.md)

**K1 dan K2 selesai tanpa HP. K3 berjalan: semua modul kecuali satu sudah
termuat di HP, lalu kernel membeku saat mulai menganggur.** Layar, sentuh, pengisian dan
fungsi lain belum terbukti.
Diperbarui 1 Januari 2027.

## Ringkasan

| Bagian | Hasil |
|---|---|
| Kernel | 6.6.118, terbangun dengan CFI dan tanpa LTO, sama seperti config GKI |
| Modul | 484 terbangun, 269 dikemas |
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
| `x666-kernel_device_modules-6.6` | `380f1987ecfb`, dari Motorola `1561b421959f` |
| `x666-vendor_modules-6.6` | `6a6b909151f5` |
| KernelSU | `803701fe8f6f` ditambah satu [patch](../../profiles/6.6/patches/kernelsu/selinux-policy-size.patch) |

Dua repo `x666-` itu masih privat. Repo modul perangkat dimulai dari satu
commit impor. Riwayat Motorola tidak ikut karena terlalu besar. 45 berkas uji
Mali r47p0 dibuang karena bertanda rahasia milik ARM dan tidak dipakai X666.

| Image | SHA-256 |
|---|---|
| `boot-x666-6.6.img` | `f724848df1f413678112a3d93f03cfe0aca5864f91df31890818e6439b673355` |
| `boot-x666-6.6-ksu.img` | `508b946349dd3667bd8f9a95b6e935e39bea216eb2d6e9b36e99960134780203` |
| `boot-x666-6.6-ksu-probe.img` | `1f5d81b2998bc5592bd523ab8b73277efe85bbcc85d87450ceecf96e2b744b76` |

## Uji

| Uji | Kernel yang dipakai | Hasil |
|---|---|---|
| Memuat 269 modul | Kernel HP | 262 termuat tanpa peringatan. Tujuh [butuh hardware](#modul-yang-gagal-di-vm) |
| Boot dengan alamat muat bootloader X666 | Kernel HP | Lulus |
| Image uji boot: menunggu, mencatat status, crash, lalu meminta fastboot di boot berikutnya | Kernel HP | Lulus |
| Image uji boot dengan satu modul yang sengaja macet | Kernel HP | Lulus, dilewati pada boot berikutnya |
| Enam modul sengaja macet berturut-turut, batas waktu dipendekkan | Kernel HP | Lulus, langsung ke fastboot dan potongan log tersimpan |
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

| Image `-probe` | Hasil | Penyebab |
|---|---|---|
| `87a565739ea1` | Kernel berjalan 3,2 detik, 48 modul dimuat, lalu restart berulang | `clk-disable-unused` dimuat terlalu awal dan membaca register I2C yang clock-nya mati |
| `eb88f45798e1` | Berhenti pada 1,2 detik, 80 modul dimuat | Driver daya tiruan `scpsys-dummy` terpasang menggantikan `mtk-scpsys` |
| `bfc32e9813dc` | Membeku pada 1,7 detik tanpa pesan, 130 modul dimuat | Belum terbukti, mungkin juga idle dalam. Saat itu regulator MT6360, yang memasok RAM, sedang didaftarkan |
| `62e201d66279` | 269 dari 270 modul dan KernelSU dimuat, lalu membeku pada 2,7 detik | Idle dalam CPU dipakai sebelum firmware MCUPM diberi tahu |
| `e49477efbea4` | Kernel berjalan sekitar 95 detik tanpa membeku, lalu masuk fastboot sendiri | Log kernel tidak ada, lihat [di bawah](#log-hilang-pada-uji-kelima) |
| `44899a65696e` | Kernel bertahan sampai akhir uji di setiap putaran, tetapi uji berulang dan tidak masuk fastboot | Log penuh oleh [underflow layar](#layar-pada-uji-keenam), jadi tanda selesai tertimpa |
| `1f5d81b2998b` | Semua 269 modul termuat dan eMMC terbaca. Uji selesai lalu masuk fastboot sendiri | [Layar macet karena fault IOMMU](#layar-macet-saat-serah-terima), data baterai kosong, GPU belum aktif |
| `7f94baddfcb1` | NOT RUN | Image diagnostik dengan pelacak sementara, tidak sama dengan pin |

### Layar macet saat serah terima

Ringkasan log dari uji ketujuh menunjukkan awal macetnya:

```text
translation fault:port=L1_OVL_2L_RDMA0,mva=0x76b69000,pa=0x0
[DISP][E][IRQ] OVL0_2L: frame underflow! 4 reqs are smi hang, cnt=0
```

`0x76b69000` berada di framebuffer bootloader (`0x769b0000`). Jadi IOMMU
sudah aktif saat OVL masih membaca alamat fisik. Calon perbaikannya memetakan
framebuffer itu 1:1 selama serah terima, seperti yang dilakukan driver untuk
MT6989. Perbaikan ini belum diuji di HP. Yang menyalakan port di luar jeda
antar frame juga belum diketahui.

Manajer baterai juga berhenti permanen karena probe lebih dulu daripada gauge.
Calon perbaikannya menunda probe. GPU menunggu `fhctl`, yang belum diaktifkan
karena protokol MCUPM pada firmware HP belum dicocokkan.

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
