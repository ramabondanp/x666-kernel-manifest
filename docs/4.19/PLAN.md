# Rencana kernel X666

[Status](STATUS.md) · [Analisis](ANALYSIS.md) · [Strategi uji](TESTING.md)

**Tujuan awal:** kernel 4.19.191 dari source yang boot di X666 dengan vendor
Android 12 stock dan fungsi harian setara stock.

**Di luar lingkup awal:** naik versi kernel, custom ROM dan optimasi
Transsion seperti `TNEK`, `PNPMGR`, `F2FS_TRAN_*` dan `TRAN_RHI`. Fitur ini
ditinjau lagi hanya bila HAL atau sistem stock terbukti membutuhkannya.

## Papan tahap

| Tahap | Hasil | Butuh HP | Status |
|---|---|---|---|
| [M0](#m0--rencana) | Rencana disetujui | Tidak | Selesai |
| [M1](#m1--build-dasar) | Build dasar dan hasil CRC modul stock | Tidak | Selesai |
| [M2](#m2--alat-uji) | Uji banding dan VM berjalan | Tidak | Selesai |
| [M3](#m3--boot-layar-dan-sentuh) | Boot, layar dan sentuh | Ya | Bekerja di HP, uji lama belum selesai |
| [M4](#m4--konektivitas-dan-audio) | Wi-Fi, Bluetooth, GPS, modem dan audio | Ya | Berjalan, tersisa Bluetooth, earpiece dan headset |
| [M5](#m5--pengisian-daya) | Pengisian aman | Ya | Berjalan, menunggu [uji di HP](TESTING.md#pengisian-pd-hvdcp-dan-tc30-di-hp) |
| [M6](#m6--kamera-flash-dan-fingerprint) | Kamera, flash dan fingerprint | Ya | Berjalan, kamera, flash dan fingerprint bekerja di HP |
| [M7](#m7--keamanan-dan-rilis) | Patch keamanan dan rilis | Ya | Belum mulai |

| [M8](#m8--konektivitas-built-in-dan-419325) | Konektivitas built-in dan 4.19.325 | Ya | Usulan |

M4–M6 dapat bertukar urutan setelah M3 selesai.

## Keputusan terbuka

| Keputusan | Usulan | Diperlukan sebelum |
|---|---|---|
| Cara memulihkan HP | Cadangkan semua partisi dan uji pemulihan `boot` | M3 |

**Sudah terjawab:** bootloader HP sudah terbuka menurut pengguna. Sasaran pertama setara stock, source kernel di
[repo terpisah](SOURCES.md#source-kernel) dan donor diambil per driver.

## M0 — Rencana

Selesai bila lingkup, urutan tahap dan keputusan untuk M1 disetujui.

## M1 — Build dasar

1. Buat repo kernel dari [pin OPPO](SOURCES.md#source-kernel).
2. Siapkan Clang r383902 (11.0.1) seperti kernel stock.
3. Bangun config stock tanpa opsi yang tidak dikenal basis. Catat setiap
   opsi yang hilang atau berubah.
4. Bandingkan CRC simbol dengan 20 modul stock.

**Selesai bila** build berulang memberi hasil konsisten dan daftar CRC yang
cocok atau berbeda sudah lengkap. LTO dan CFI harus tetap aktif.

**Titik keputusan:** bila CRC modul konektivitas tidak cocok, telusuri
[struct yang berbeda](ABI.md) lebih dulu. Mencari source modul adalah cara kedua.
Jangan mematikan `MODVERSIONS` untuk melewati ketidakcocokan.

## M2 — Alat uji

1. Buktikan [uji banding](TESTING.md#lapis-2-banding-dengan-stock) dengan
   AW36514 karena drivernya kecil.
2. Buat [config VM](TESTING.md#lapis-4-qemu) dari source yang sama.

**Selesai bila** uji banding menemukan kesalahan yang sengaja dimasukkan dan
VM mencapai PID 1. Bila uji banding tidak layak, revisi strategi sebelum M3.

## M3 — Boot, layar dan sentuh

**Persiapan HP:**

1. Cocokkan `/proc/version` dan hash `boot` dengan [dump acuan](SOURCES.md#firmware-stock).
2. Cadangkan semua partisi kecuali `userdata`. Simpan salinan di luar HP
   dan di luar repo karena berisi data unik perangkat.
3. Coba pulihkan `boot` stock dan pastikan HP kembali normal.

**Pekerjaan:**

1. ~~Port panel TD4375, termasuk bias OCP2130 dan backlight 12 bit.~~ Selesai
   di source, belum diuji di HP.
2. ~~Port touch Omnivision TCM dari [donor UMS9230](SOURCES.md), termasuk
   gesture saat layar mati.~~ Selesai di source, belum diuji di HP.
3. Uji boot dengan DTB/DTBO stock. Pengisian cepat nonaktif.

**Syarat sebelum HP dipakai:** bootloader terbuka, cadangan partisi ada,
pemulihan sudah dicoba dan uji lapis 1–4 lulus.

**Selesai bila** Android boot, layar dan sentuh pulih setelah layar mati
serta log panic dapat diambil.

## M4 — Konektivitas dan audio

Modul Wi-Fi, Bluetooth, GPS dan FM stock dipakai bila CRC cocok pada M1.
Kontrol amplifier `tran_audio` sudah diport dan bekerja di HP.

**Selesai bila** tiap fungsi lulus uji di HP, termasuk setelah suspend.

## M5 — Pengisian daya

1. ✅ Uji charger dinding dengan batas 5 V 1 A. Lulus di HP.
2. ✅ Terapkan batas arus per suhu dari DT stock. Lulus di host. Di HP baru
   suhu normal yang teruji.
3. ✅ Naikkan arus charger 5 V biasa ke batas stock. Lulus 15 menit di HP. Jalur PD tetap nonaktif.
4. 🧪 Port HVDCP 2.0 dan TC30. Lulus uji banding dan uji host. RFC TA tidak diport karena chip `richtek,rfc_ta` tidak
   ada di DT X666.
5. 🧪 Port pengisian USB PD. Stock hanya memakai 5 V, dengan arus baterai
   sampai 3 A. Lulus uji banding dan uji host, belum diuji di HP.
6. 🧪 Aktifkan TC30 dan HVDCP 2.0 dengan arus baterai tetap paling tinggi 2 A.
   Aktif sejak `57970586a` atas keputusan pemilik HP, sebelum diukur di HP.
   Tegangan, arus dan suhu masih harus diukur.
7. Naikkan arus baterai ke 3,15 A bila langkah 6 lolos.

Batas pengisian cepat dari stock. Deteksi memakai arus baterai 1 A dan hanya
berjalan di bawah kapasitas 90%:

| Jenis | Cara meminta | Tegangan | Arus input | Arus baterai |
|---|---|---|---|---|
| TC30 | GPIO `mt6360,tc30_dm_gpio` | 7,5 V | 2,4 A | 3,15 A |
| HVDCP 2.0 | Register D+/D- MT6360 | 9 V | 2,0 A | 3,15 A |

Pengukuran langkah 6 menunggu charger yang sesuai. Charger yang tersedia hanya
USB PD, dan kedua cara ini tidak dipakai setelah kontrak PD ada.

Untuk USB PD, `pd_vbus_low_bound` dan `pd_vbus_upper_bound` di DT sama-sama
5 V. PPS tidak dipakai karena `enable_pe_4` dan `enable_pe_5` tidak ada. Input
mengikuti kemampuan charger, paling tinggi 3 A.

Pengisian berhenti bila VBUS melewati 10,5 V. Batas suhu di bawah tetap berlaku.

Batas dari overlay DT stock untuk charger 5 V biasa:

| Suhu baterai | Arus input | Arus baterai | Tegangan |
|---|---|---|---|
| 0 °C atau kurang | – | Berhenti | – |
| Di atas 0 sampai 15 °C | 3,0 A | 1,0 A | 4,40 V |
| 15 sampai 45 °C | 3,0 A | 2,0 A | 4,40 V |
| Di atas 45 sampai 55 °C | 3,0 A | 2,0 A | 4,10 V |
| Mulai 55 °C | – | Berhenti | – |

- Kernel stock memakai `jeita_temp_*_cc` di node `charger`. Nilai di node
  `tran,chg_fun` hanya dibaca `set_jeita_charging_current`, yang tidak
  dipanggil dari mana pun di image stock. Nilai itu tidak diport.
- Stock menulis arus per suhu setelah semua batas lain. Di atas 45 °C arusnya
  menjadi 2,5 A meski batas termal lebih rendah. Port ini mengambil nilai
  terendah, jadi arus tidak pernah naik karena suhu.
- Source X663 hanya referensi karena sebagian hasil rekonstruksi.

**Syarat pengisian cepat:** uji banding lulus, batas stock diterapkan, arus
dan suhu terukur di HP serta pengisian berhenti pada suhu batas dalam uji host.

## M6 — Kamera, flash dan fingerprint

Ketiga sensor, lensa AW8601W dan flash AW36514 sudah diport dan bekerja di
HP. Autofokus masih perlu dibandingkan dengan stock. Sidik jari FocalTech
bekerja di HP. Pendaftaran sidik jari baru belum diuji.

**Selesai bila** HAL stock mengenali semua sensor dan fungsinya lulus di HP.

## M7 — Keamanan dan rilis

1. Tinjau patch keamanan 4.19 yang relevan dan aktif di X666.
2. Uji penggunaan harian dan ulangi seluruh uji regresi.
3. Periksa [isi terlarang](../../AGENTS.md#isi-yang-dilarang-masuk-repo) di
   seluruh riwayat git sebelum repo dijadikan publik.

Source kernel yang sesuai wajib tersedia paling lambat saat image pertama
dibagikan kepada orang lain.

## M8 — Konektivitas built-in dan 4.19.325

**Usulan, belum mulai.** Driver konektivitas dari source menggantikan tujuh
modul stock, supaya kernel tidak lagi terikat pada
[CRC stock](ABI.md#merge-ke-419325).

1. Impor source [OPPO K10](SOURCES.md#konektivitas) ke repo kernel dan bangun
   sebagai modul. Bandingkan fungsinya dengan modul stock.
2. Port selisih Transsion yang ditemukan, misalnya GPIO penguat FM.
3. Jadikan built-in lewat mode `MTK_WCN_REMOVE_KERNEL_MODULE` milik MediaTek.
   Pastikan `insmod` dari init vendor gagal dengan bersih dan properti
   `vendor.connsys.driver.ready` tetap dibuat.
4. Uji Wi-Fi, hotspot, Bluetooth, GPS dan FM di HP. Image dengan modul stock
   tetap menjadi cadangan.
5. Merge tag AOSP 4.19.325, lalu ulangi semua uji banding dan VM.

Langkah 5 tidak bergantung pada langkah 1 sampai 4, karena CRC juga bisa
dipertahankan. Jangan gabungkan keduanya dalam satu image uji.

## Risiko utama

| Risiko | Dampak | Penanganan |
|---|---|---|
| CRC cocok tetapi isi struct berbeda | Modul stock merusak memori kernel | Offset [dibuktikan dari biner](ABI.md#batas-pembuktian), lalu uji muat modul sebelum fungsi |
| Batas pengisian salah | Baterai rusak atau panas berlebih | Pengisian cepat nonaktif sampai M5 |
| Struct berbeda dari HAL stock | Kamera atau audio gagal | Bandingkan akses field dengan biner stock |
| Selisih OPPO yang tidak terlihat dari simbol | Bug di driver bersama | Uji banding pada driver yang dicurigai |
