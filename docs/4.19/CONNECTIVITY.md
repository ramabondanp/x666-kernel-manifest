# Konektivitas built-in dan merge 4.19.325

[Rencana M8](PLAN.md#m8--konektivitas-built-in-dan-419325) · [CRC dan struct](ABI.md) · [Pin](SOURCES.md#konektivitas)

**Belum mulai.** Donor sudah dipilih dan dampak merge sudah diukur. Belum ada
kode yang diimpor. HP masih memakai modul stock.

Tujuannya mengganti tujuh modul stock dengan driver dari source, supaya kernel
tidak lagi terikat pada CRC stock.

## Progres

| Langkah | Selesai bila | Status |
|---|---|---|
| 1. Impor source | Source donor ada di repo kernel pada commit tersendiri | ⬜ |
| 2. Build sebagai modul | Tujuh modul terbangun dengan LTO dan CFI tanpa peringatan baru | ⬜ |
| 3. Banding dengan stock | Selisih fungsi dan config dijelaskan, selisih Transsion diport | ⬜ |
| 4. Built-in | Kernel tertaut, `insmod` dari init vendor gagal dengan bersih | ⬜ |
| 5. Uji di HP | Semua baris di [uji fungsi](#uji-di-hp) lulus | ⬜ |
| 6. Merge 4.19.325 | Konflik selesai, semua uji banding dan VM lulus | ⬜ |
| 7. Uji ulang di HP | Uji fungsi lulus pada 4.19.325 | ⬜ |

Langkah 5 dan 7 memakai image yang berbeda, supaya penyebab kerusakan jelas.
Langkah 6 juga bisa berjalan tanpa langkah 1 sampai 5 bila
[CRC lama dipertahankan](#crc-di-419325). Image dengan modul stock tetap
menjadi cadangan.

## Status per driver

| Driver | Modul stock | Impor | Build | Banding | Built-in | HP |
|---|---|---|---|---|---|---|
| Inti konektivitas | `wmt_drv.ko` | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
| Penguat antena | `connfem.ko` | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
| Penghubung Wi-Fi | `wmt_chrdev_wifi.ko` | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
| Wi-Fi | `wlan_drv_gen4m.ko` | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
| Bluetooth | `bt_drv_connac1x.ko` | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
| GPS | `gps_drv.ko` | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
| Radio FM | `fmradio_drv_mt6631.ko` | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |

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
| `wlan_drv_gen4m` | 3.722 | 25 |
| `wmt_drv` | 1.265 | 14, sebagian besar GPIO FM |
| `fmradio_drv_mt6631`, `gps_drv`, `wmt_chrdev_wifi`, `connfem`, `bt_drv_connac1x` | 509 | Tidak ada selain fungsi buatan kernel |

Angka ini hanya membandingkan nama. Isi fungsi belum dibandingkan.

## Yang harus dijaga

- Mode built-in memakai `MTK_WCN_REMOVE_KERNEL_MODULE` milik MediaTek di
  `wmt_drv`. Driver lain belum diperiksa.
- Pada donor, Bluetooth dan GPS dimuat setelah properti
  `vendor.connsys.driver.ready` dibuat. Pastikan properti itu tetap ada.
- Firmware dibaca dari vendor. Driver built-in tidak boleh memintanya sebelum
  partisi itu terpasang.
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

Merge percobaan tag AOSP ke commit `57970586a` konflik di 41 berkas. Hasilnya
belum dikompilasi. Berkas yang tergabung otomatis juga perlu diperiksa.

| Bagian | Jumlah | Berkas | Selesai |
|---|---|---|---|
| Inti kernel dan memori | 9 | `include/linux/rmap.h`, `init/main.c`, `kernel/cgroup/cpuset.c`, `kernel/sched/core.c`, `kernel/sched/sched.h`, `kernel/time/timer.c`, `mm/huge_memory.c`, `mm/memory.c`, `mm/rmap.c` | ⬜ |
| Jaringan | 3 | `drivers/net/ethernet/stmicro/stmmac/stmmac_pci.c`, `net/unix/af_unix.c`, `net/unix/scm.c` | ⬜ |
| USB | 7 | `drivers/usb/gadget/configfs.c`, `drivers/usb/gadget/function/rndis.c`, `drivers/usb/gadget/function/u_ether.c`, `drivers/usb/gadget/legacy/dbgp.c`, `drivers/usb/host/xhci.c`, `drivers/usb/host/xhci.h`, `drivers/usb/typec/class.c` | ⬜ |
| Penyimpanan | 5 | `drivers/md/dm-verity-target.c`, `drivers/mmc/core/block.c`, `drivers/nvmem/core.c`, `drivers/scsi/ufs/ufshcd.c`, `fs/fuse/file.c` | ⬜ |
| Layar dan media | 8 | `drivers/gpu/drm/mediatek/mtk_drm_drv.c`, `drivers/gpu/drm/mediatek/mtk_dsi.c`, `drivers/gpu/drm/panel/panel-innolux-p079zca.c`, `drivers/gpu/drm/panel/panel-simple.c`, `drivers/media/platform/mtk-vcodec/mtk_vcodec_enc_drv.c`, `drivers/media/platform/mtk-vcodec/vdec/vdec_vp9_if.c`, `drivers/media/v4l2-core/v4l2-mem2mem.c`, `drivers/pwm/pwm-mtk-disp.c` | ⬜ |
| Binder dan ION | 3 | `drivers/android/binder.c`, `drivers/android/binder_internal.h`, `drivers/staging/android/aosp_ion/ion.c` | ⬜ |
| Clock | 3 | `drivers/clk/clk-devres.c`, `drivers/clk/clk.c`, `include/linux/clk.h` | ⬜ |
| arm64 | 3 | `arch/arm64/boot/dts/mediatek/mt2712e.dtsi`, `arch/arm64/boot/dts/mediatek/mt8173-evb.dts`, `arch/arm64/include/asm/memory.h` | ⬜ |

## Uji di HP

**NOT RUN.** Bandingkan dengan image yang memakai modul stock.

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
| 30 Desember 2026 | Donor OPPO dan OnePlus dibandingkan, dampak CRC diukur, merge percobaan dijalankan |
