# Konektivitas built-in dan merge 4.19.325

[Rencana M8](PLAN.md#m8--konektivitas-built-in-dan-419325) · [CRC dan struct](ABI.md) · [Pin](SOURCES.md#konektivitas)

**Berjalan.** Kernel 4.19.325 dengan tujuh driver bawaan sudah di `main`.
Wi-Fi bekerja di HP, radio lain belum diuji. Tanpa `CONFIG_MTK_COMBO_DRV=y`, HP memakai modul stock.

Tujuannya mengganti tujuh modul stock dengan driver dari source, supaya kernel
tidak lagi terikat pada CRC stock.

## Progres

| Langkah | Selesai bila | Status |
|---|---|---|
| 1. Impor source | Source donor ada di repo kernel pada commit tersendiri | ✅ |
| 2. Build sebagai modul | Tujuh modul terbangun dengan LTO dan CFI tanpa peringatan baru | ✅ |
| 3. Banding dengan stock | Selisih fungsi dan config dijelaskan, selisih Transsion diport | 🔄 Tabel dan nama fungsi |
| 4. Built-in | Kernel tertaut, `insmod` dari init vendor gagal dengan bersih | ✅ [Lulus di VM](#driver-bawaan-di-kernel) |
| 5. Uji di HP | Semua baris di [uji fungsi](#uji-di-hp) lulus | 🔄 Wi-Fi bekerja |
| 6. Merge 4.19.325 | Konflik selesai, semua uji banding dan VM lulus | 🔄 [Lulus di VM](#hasil-uji-merge), uji banding belum diulang |
| 7. Uji ulang di HP | Uji fungsi lulus pada 4.19.325 | 🔄 [Wi-Fi bekerja](STATUS.md#uji-di-hp) |

✅ selesai, 🔄 berjalan, ⬜ belum.

Langkah 5 dan 7 memakai image yang berbeda, supaya penyebab kerusakan jelas.
Langkah 6 juga bisa berjalan tanpa langkah 1 sampai 5 bila
[CRC lama dipertahankan](#crc-di-419325). Image dengan modul stock tetap
menjadi cadangan.

## Status per driver

| Driver | Modul stock | Impor | Build | Banding | Built-in | HP |
|---|---|---|---|---|---|---|
| Inti konektivitas | `wmt_drv.ko` | ✅ | ✅ | [Kurang 10](#selisih-dengan-stock) | ✅ | ⬜ |
| Penguat antena | `connfem.ko` | ✅ | ✅ | Fungsi sama | ✅ | ⬜ |
| Penghubung Wi-Fi | `wmt_chrdev_wifi.ko` | ✅ | ✅ | Fungsi sama | ✅ | ⬜ |
| Wi-Fi | `wlan_drv_gen4m.ko` | ✅ | ✅ | [Kurang 17](#selisih-dengan-stock) | ✅ | ⬜ |
| Bluetooth | `bt_drv_connac1x.ko` | ✅ | ✅ | Fungsi sama | ✅ | ⬜ |
| GPS | `gps_drv.ko` | ✅ | ✅ | Fungsi sama | ✅ | ⬜ |
| Radio FM | `fmradio_drv_mt6631.ko` | ✅ | ✅ | [GPIO FM diport](#gpio-radio-fm) | ✅ | ⬜ |

Ketujuh driver ada di `drivers/misc/mediatek/connectivity/drv`, satu commit per
driver. Kode untuk chip lain, alat bantu dan kode uji tidak ikut diimpor.

Dibangun pada `587331b59` dengan config HP, LTO dan CFI, tanpa peringatan baru.
CRC semua simbol yang diimpor cocok dengan kernelnya. CRC itu juga sama dengan
yang diminta modul stock, kecuali `remap_pfn_range` yang
[sudah diketahui berbeda](ABI.md). **NOT RUN:** memuat modul di HP.

### Uji muat di VM

Ketujuh modul termuat pada [salinan kernel HP di QEMU](TESTING.md#modul-konektivitas-di-vm)
dengan LTO dan CFI. Pemuatan, inisialisasi, pembukaan 13 perangkat dan upaya
menyalakan Wi-Fi memberi nilai balik yang sama dengan modul stock. 12 dari 12
putaran lulus. Wi-Fi gagal menyala dengan bersih karena chip tidak ada.

| Temuan | Berlaku juga di stock | Tindakan |
|---|---|---|
| `mtk_emimpu_free_region()` membebaskan pointer acak bila EMI MPU tidak ada | Ya | Diperbaiki pada `c15034453` |
| Tanpa node `consys` di DT, `mtk_wcn_consys_hw_init()` jatuh | Ya | Dibiarkan, node itu selalu ada di HP |
| Melepas `gps_drv` memunculkan peringatan. Setelah semua modul dimuat ulang, membaca perangkatnya bisa menjatuhkan kernel | Ya | Dibiarkan, modul tidak dilepas di Android |

## Driver bawaan di kernel

`CONFIG_MTK_COMBO_DRV=y` menanam ketujuh driver. Android tidak perlu diubah.

| Tahap boot | Yang terjadi |
|---|---|
| Kernel mulai | Hanya `/dev/wmtdetect` dan `/dev/connfem` yang terdaftar |
| Init vendor memuat modul stock | Ditolak dengan `EPERM` sebelum kode modul dipakai |
| `wmt_loader` memanggil `ioctl` inisialisasi | Inti, Bluetooth, GPS, FM lalu Wi-Fi mulai berurutan |

Daftar modul yang ditolak ada di `CONFIG_MODULE_BLOCKLIST`. Efeknya sama dengan
parameter boot `module_blacklist=`, tetapi tidak bergantung pada cmdline dari
bootloader. Bila driver tidak ditanam, daftarnya kosong.

Mode bawaan MediaTek memerlukan tiga perbaikan:

| Masalah | Perbaikan |
|---|---|
| Bluetooth dilewati karena `CONFIG_MTK_COMBO_BT` mati | Opsi itu ikut dipilih |
| GPS terdaftar dua kali | Initcall GPS dilepas, perangkat EMI dan log ikut disiapkan |
| Klien SDIO selalu gagal mendaftar dan menghentikan semua driver | Galatnya diabaikan seperti pada mode modul, karena MT6833 memakai BTIF |

**Hasil VM:** 10 dari 10 putaran lulus pada kernel HP dengan LTO, CFI dan
KernelSU. Modul stock ditolak sebelum dan sesudah driver mulai. Nilai balik 13
perangkat sama dengan modul stock. CRC simbol lama tidak berubah.
Hasil di HP ada di [uji fungsi](#uji-di-hp).

## Selisih dengan stock

Dibandingkan dari nama fungsi, ekspor dan impor simbol. Isi fungsi belum
dibandingkan.

| Modul | Yang belum ada | Keputusan |
|---|---|---|
| `wmt_drv` | `fm_gpio_func_init`, `FM_GPIO_FUNC_ENABLE`, `FM_GPIO_FUNC_DISABLE` dan tiga `fm_exclusion_lna_*` | Dilewati, di stock hanya mencetak log |
| `wmt_drv`, `fmradio_drv_mt6631` | `mark_nfbd_module_errorcode` | Dilewati, di stock kosong |
| `wmt_drv` | `connsys_pm_notifier_callback` | Dilewati. Donor mengurus statistik tidur dan log firmware yang sama lewat callback suspend lain |
| `wmt_drv` | `mtk_wcn_consys_wakeup_btif_irq_pull_low` | Dilewati, operasinya kosong untuk MT6833 di stock |
| `wlan_drv_gen4m` | 17 fungsi, di antaranya perintah `AP_SET_BW`, penanganan IE Wi-Fi Direct dan catatan debug | Ditunda, tidak ada yang tampak wajib untuk Wi-Fi dasar |

### GPIO radio FM

DTBO stock memberi node `consys` dua keadaan pin untuk GPIO 21. Tiga fungsi
stock yang mengaturnya sudah diport.

| Kejadian | Keadaan pin | GPIO 21 |
|---|---|---|
| FM menyala, atau memilih antena pendek | `fm_ena_1` | Tinggi |
| FM mati, atau memilih antena panjang | `fm_ena_0` | Rendah |

CRC `fm_gpio_init`, `BIRD_FM_EN` dan `BIRD_FM_UNANBLE` sama dengan yang diminta
modul FM stock. Uji host pada kode aslinya lulus, termasuk saat keadaan pin
tidak ada. Berbeda dari stock, pin dibiarkan bila keadaannya tidak ditemukan.
**NOT RUN:** suara dan penerimaan FM di HP.

### Tabel Wi-Fi

Dari 342 tabel data Wi-Fi, 337 sama byte per byte dengan stock,
tidak termasuk pointer di dalamnya. Tiga selisih yang memengaruhi fungsi sudah
disamakan dengan stock:

| Bagian | Donor | Stock |
|---|---|---|
| Kanal 5 GHz Indonesia | 149 sampai 161 | 36 sampai 64 dan 149 sampai 165 |
| Batas waktu kirim data | Tanpa batas | 2000 ms |
| Frame yang dilaporkan untuk Wi-Fi Direct | Dua jenis | Tujuh jenis untuk GO dan tiga untuk client |

Lima tabel sisanya milik `AP_SET_BW`, daya kirim 6 GHz dan alat uji pabrik.

## Donor

Cabang K10 dipilih karena paling dekat dengan modul Wi-Fi stock.

| Cabang | Commit | Baris cocok dengan `wlan_drv_gen4m.ko` |
|---|---|---|
| `oppo/mt6833_s_12.1_oppo_k10_5g` | `5e269ef92d9c0d56f3c7331bcf9933a0ad8667a4` | 52 dari 136 |
| `oppo/mt6833_s_12.1_a56` | `35425552014cd5e07e1b567f2b5d41965a3cc9bc` | 51 dari 136 |

Enam pohon source lain yang dibandingkan mencapai paling tinggi 34. Nama fungsi
modul stock yang tidak ada di source K10:

| Modul | Fungsi stock | Tidak ada di K10 |
|---|---|---|
| `wlan_drv_gen4m` | 3.722 | 22 |
| `wmt_drv` | 1.265 | 14, sebagian besar GPIO FM |
| `fmradio_drv_mt6631`, `gps_drv`, `wmt_chrdev_wifi`, `connfem`, `bt_drv_connac1x` | 509 | Tidak ada selain fungsi buatan kernel |

Angka ini hanya membandingkan nama. Isi fungsi belum dibandingkan.

### Donor Wi-Fi

Source Motorola lebih dekat ke stock daripada K10, jadi dipakai untuk Wi-Fi.

| Pemeriksaan | OPPO K10 | Motorola |
|---|---|---|
| Baris cocok | 52 dari 136 | 70 dari 136 |
| Fungsi stock yang tidak ada di source | 22 | 17 |

| Bagian | Cabang | Commit |
|---|---|---|
| Driver | `android-12-release-s1rs32.38-20-9` | `aadf50d216ced619456f3058726005cc3216a8fe` |
| Tabel negara, `mgmt/rlm_domain.c` | `android-12-release-ssa` | `a2ec7827ee6391e03ba5373712c3d42473eb7545` |
| `include/wsys_cmd_handler_fw.h` | `android-15-release-v2uis35.43-12-4-1` | `3a5792761d9068c42fd830e214ca57e0b39b69c4` |

`plat_priv.c` untuk MT6833 tetap dari K10. Perubahan khusus Motorola pada
alamat MAC, daya kirim, kanal dan nama berkas config dilepas.

**Lisensi:** header perintah firmware di cabang pertama melarang penyalinan,
jadi dipakai versi BSD-2-Clause yang disesuaikan dengan susunan lama. Kode
mesin 103 objek sama persis dengan kedua header.

## Yang harus dijaga

- `wmt_loader` hanya membuat properti `vendor.connsys.driver.ready` setelah
  `ioctl` inisialisasi berhasil. Satu driver yang gagal bisa menahan semuanya.
- Firmware dibaca dari vendor. Driver bawaan tidak boleh memintanya sebelum
  `wmt_loader` berjalan.
- Kecocokan driver donor dengan firmware Wi-Fi di HP belum terbukti.

## CRC di 4.19.325

Diukur antara merge 4.19.191 di `android-4.19-stable` (`011b73c995f3`) dan tag
`ASB-2025-01-05_4.19-stable` (`a8bf86a0e0fa`), dengan config HP.

**Merge apa adanya mengubah CRC, sehingga modul konektivitas stock ditolak.**
Dari 315 simbol konektivitas yang tipenya terukur, seluruh perubahan berasal
dari definisi berikut:

| Definisi | Perubahan di 4.19.325 |
|---|---|
| `module` | `using_gplonly_symbols` dihapus |
| `packet_type` | `af_packet_net` disisipkan |
| `pernet_operations` | `pre_exit` disisipkan |
| `block_device_operations` | `media_changed` dihapus, `set_read_only` ditambah |
| `hrtimer_cpu_base` | Bit `online` ditambah |
| `dst_ops`, `bpf_map_ops` | Tanda tangan callback berubah |
| `pneigh_entry` | `flags` melebar dari `u8` ke `u32` |
| `psched_ratecfg` | `mpu` ditambah |
| `pcpu_lstats` | Definisinya kini terlihat |
| `get_random_bytes` | Hanya kata `extern` yang dihapus |

Untuk mempertahankan modul stock, kembalikan susunan lama atau letakkan field
baru di akhir dan sembunyikan dari genksyms setelah offsetnya diperiksa.
`anon_vma` di AOSP sudah memakai cara yang sama dengan kernel ini.

**Belum terukur:** 150 simbol lain, terutama milik MediaTek,
assembly dan makro.

## Konflik merge

Tag AOSP digabung lebih dulu, disusul [Linux CIP](#merge-linux-cip). Keduanya
masuk `main` pada 30 Desember 2026 setelah pengguna mencoba image `2028`.

MediaTek menyalin 4.19.189 sampai 4.19.191 tanpa merge. Karena itu isi berkas
dihitung dari merge 4.19.191 (`011b73c995f3`). Konflik turun dari 77 ke 41
berkas, sedangkan riwayat git tetap memakai titik temu asli.

| Bagian | Jumlah | Berkas | Selesai |
|---|---|---|---|
| Inti kernel dan memori | 9 | `include/linux/rmap.h`, `init/main.c`, `kernel/cgroup/cpuset.c`, `kernel/sched/core.c`, `kernel/sched/sched.h`, `kernel/time/timer.c`, `mm/huge_memory.c`, `mm/memory.c`, `mm/rmap.c` | ✅ |
| Jaringan | 3 | `drivers/net/ethernet/stmicro/stmmac/stmmac_pci.c`, `net/unix/af_unix.c`, `net/unix/scm.c` | ✅ |
| USB | 7 | `drivers/usb/gadget/configfs.c`, `drivers/usb/gadget/function/rndis.c`, `drivers/usb/gadget/function/u_ether.c`, `drivers/usb/gadget/legacy/dbgp.c`, `drivers/usb/host/xhci.c`, `drivers/usb/host/xhci.h`, `drivers/usb/typec/class.c` | ✅ |
| Penyimpanan | 5 | `drivers/md/dm-verity-target.c`, `drivers/mmc/core/block.c`, `drivers/nvmem/core.c`, `drivers/scsi/ufs/ufshcd.c`, `fs/fuse/file.c` | ✅ |
| Layar dan media | 8 | `drivers/gpu/drm/mediatek/mtk_drm_drv.c`, `drivers/gpu/drm/mediatek/mtk_dsi.c`, `drivers/gpu/drm/panel/panel-innolux-p079zca.c`, `drivers/gpu/drm/panel/panel-simple.c`, `drivers/media/platform/mtk-vcodec/mtk_vcodec_enc_drv.c`, `drivers/media/platform/mtk-vcodec/vdec/vdec_vp9_if.c`, `drivers/media/v4l2-core/v4l2-mem2mem.c`, `drivers/pwm/pwm-mtk-disp.c` | ✅ |
| Binder dan ION | 3 | `drivers/android/binder.c`, `drivers/android/binder_internal.h`, `drivers/staging/android/aosp_ion/ion.c` | ✅ |
| Clock | 3 | `drivers/clk/clk-devres.c`, `drivers/clk/clk.c`, `include/linux/clk.h` | ✅ |
| arm64 | 3 | `arch/arm64/boot/dts/mediatek/mt2712e.dtsi`, `arch/arm64/boot/dts/mediatek/mt8173-evb.dts`, `arch/arm64/include/asm/memory.h` | ✅ |

### Hasil uji merge

Diuji pada `5f07648c3beb`, 30 Desember 2026. Di HP **NOT RUN**.

| Pemeriksaan | LTO dan CFI | KASAN dan lockdep |
|---|---|---|
| Kernel biasa, binder, zram, ext4 dan f2fs | Lulus | Lulus |
| KernelSU | Lulus | Lulus |
| exFAT, 150 disk rusak | Lulus | Lulus, dibagi 3 VM |
| Konektivitas bawaan di kernel HP | Lulus 4 dari 4 putaran | **NOT RUN** |

Kernel uji memuat port KernelSU `761cd89fa`. Uji banding fungsi driver dengan
stock belum diulang pada hasil merge.

### Masalah tanpa konflik

Kompilasi atau perbandingan duplikat menemukan masalah berikut di berkas yang
tergabung otomatis:

| Bagian | Masalah | Perbaikan |
|---|---|---|
| `schedtune` | AOSP mematikan uclamp sampai dipakai, tetapi `schedtune` tidak menyalakannya | Dinyalakan saat grup `schedtune` memakai uclamp |
| `mrdump` | Makro lokal `array_size` bentrok dengan fungsi upstream | Memakai `ARRAY_SIZE` |
| Gadget USB dan UFS | Kode yang sama ditambahkan kedua pihak | Salinan ganda dihapus |
| Config | Default `NF_CONNTRACK_PROCFS` dan `INIT_STACK` berubah | Nilai stock ditulis di `x666_defconfig` |

### Perubahan antarmuka

AOSP mengubah nomor perangkat di `struct binderfs_device` dari 8 ke 32 bit,
sehingga ioctl `BINDER_CTL_ADD` dengan format lama ditolak. `binder`,
`hwbinder` dan `vndbinder` dibuat saat mount, jadi tidak memakai ioctl itu.
Program vendor belum diperiksa. Ukuran struct lain di header userspace yang
dipakai Android tidak berubah.

### Modul stock lain yang ditolak

CRC berubah pada 7.950 simbol. Selain modul konektivitas, tiga modul yang
masih cocok di 4.19.191 juga ditolak:

| Modul | Dampak |
|---|---|
| `fpsgo.ko` | Perkiraan waktu tiap frame hilang, jadi pengaturan clock per frame oleh FPSGO tidak bekerja penuh. Lisensinya `Proprietary`, tidak diport |
| `trace_mmstat.ko` | Hanya pencatatan memori. Source ada di kernel |
| `met.ko` | Tidak ada, modul ini hanya mencetak log |

Tanpa `fpsgo.ko`, kode MediaTek mencetak peringatan dengan jejak lengkap di
setiap frame. Peringatan itu diganti satu pesan. Dampak pada kelancaran layar
dan game perlu diukur di HP.

Modul fitur Transsion dilewati dan tidak akan diport. Modul itu sudah tidak
bisa dimuat sejak 4.19.191.

## Merge Linux CIP

Linux 4.19 resmi berakhir di 4.19.325. Proyek
[CIP](https://gitlab.com/cip-project/cip-kernel/linux-cip) masih menambahkan
perbaikan keamanan dan bug. Tag `v4.19.325-cip138` (`7795bc673e5d`) digabung di
atas merge 4.19.325. Isinya 7.472 commit, dengan
32 berkas konflik. Penyesuaian tiap bagian tercatat di pesan commit merge.

Nama rilis menjadi `4.19.325-cip138-st22-x666-rama982`.

| Bagian | Masalah tanpa konflik | Perbaikan |
|---|---|---|
| Tethering RNDIS | Pemeriksaan panjang paket masuk ke dalam loop MediaTek dan menolak paket 1 byte yang sah | Dilepas, MediaTek sudah memeriksanya |
| Audio PCM | Batas tunggu berubah dari detik ke milidetik, jadi nilai MediaTek menjadi 2 ms | Ditulis 2000 ms |
| Timer dan statistik jaringan | Memakai `timer_delete_sync()` dan `DEV_STATS_INC()` yang dibatalkan AOSP | Memakai fungsi lama yang setara |
| `dma-iommu` | MediaTek memecah fungsinya, sehingga jalur galat CIP hilang | Fungsi bantu mengembalikan 0 dan pemanggil memulihkan daftar |

| Wi-Fi | CIP melaporkan permintaan pool DMA kedua sebagai `-EBUSY`. Pool Wi-Fi sudah dipasang saat perangkat dibuat dari DT, sehingga probe gagal | Driver hanya meminta pool bila belum ada |
| uclamp | Flag idle tertinggal saat batas grup diubah pada CPU yang hanya punya satu tugas, lalu muncul `WARNING` | Backport `ca4984a7dd86` dari Linux |

Dua masalah terakhir baru ditemukan di HP pada image `1958`:

```text
axiDmaSetup: (INIT ERROR) of_reserved_mem_device_init failed(-16).
wlan: probe of 18000000.wifi failed with error -16
bucket->value > rq_clamp
```

Galat Wi-Fi itu sudah ada di log VM image `1958`, tetapi alat uji waktu itu
tidak menilai probe yang gagal. [Alat uji](TESTING.md#modul-konektivitas-di-vm)
kini gagal pada kedua masalah bila dijalankan dengan kernel `1958`.

CIP juga menolak clock dari node DT yang nonaktif. Pada DTB stock, 30 penyedia
clock tidak ada yang nonaktif.

### Hasil uji CIP

Merge `b6d1fa4511c6` diuji pada 30 Desember 2026. Setelah Wi-Fi dan uclamp
diperbaiki, uji berikut diulang dan lulus, kecuali exFAT dengan KASAN yang
**NOT RUN** karena kodenya tidak berubah. Hasil di HP ada di
[status](STATUS.md#uji-di-hp).

| Pemeriksaan | LTO dan CFI | KASAN dan lockdep |
|---|---|---|
| Kernel biasa, binder, zram, ext4 dan f2fs | Lulus | Lulus |
| KernelSU | Lulus | Lulus |
| exFAT, 150 disk rusak | Lulus | Lulus, dibagi 3 VM |
| Konektivitas bawaan, probe dan uclamp di kernel HP | Merge gagal 2 dari 2, setelah perbaikan lulus 4 dari 4 | **NOT RUN** |
| Uji banding antrean eMMC dengan stock | Lulus | Tidak berlaku |

CRC berubah pada 7.590 dari 12.350 simbol terhadap 4.19.325. Uji banding driver
lain dengan stock belum diulang.

## Uji di HP

Wi-Fi bekerja pada image `1705` dan `2028`. Pita, hotspot dan tidur
belum dirinci. Fungsi lain **NOT RUN**. Bandingkan dengan image yang memakai
modul stock.

| Fungsi | Lulus bila |
|---|---|
| Wi-Fi 2,4 dan 5 GHz | Tersambung, unduhan stabil dan tersambung lagi setelah tidur |
| Hotspot | Perangkat lain mendapat internet |
| Bluetooth | Pairing, audio dan sambung ulang bekerja |
| GPS | Lokasi terkunci di luar ruangan |
| Radio FM | Siaran terdengar dengan headset |
| Mode pesawat | Semua radio mati dan hidup lagi 5 kali |
| Suspend | Baterai tidak boros karena wakelock konektivitas |

## Catatan

| Tanggal | Hasil |
|---|---|
| 30 Desember 2026 | Merge 4.19.325 dan Linux CIP masuk `main` |
| 30 Desember 2026 | 4.19.325 digabung di `merge/4.19.325`, lulus uji VM dengan LTO dan KASAN |
| 30 Desember 2026 | Enam driver K10 dan driver Wi-Fi Motorola diimpor dan dibangun sebagai modul. Tabel Wi-Fi disamakan dengan stock, GPIO FM diport, uji muat di VM lulus |
| 30 Desember 2026 | Donor OPPO dan OnePlus dibandingkan, dampak CRC diukur, merge percobaan dijalankan |
