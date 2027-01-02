# Aturan Kerja X666

Aturan umum repo ini. Simpan rencana, pin dan hasil uji di
[dokumentasi](docs/README.md).

## Prinsip

- **Jangan mulai build atau RE sebelum tahapnya disetujui pengguna.** Lihat
  tahap di [rencana 6.6](docs/6.6/PLAN.md#tahap) dan [rencana 6.12](docs/6.12/PLAN.md#tahap).
- Utamakan perbaikan nyata. Jangan membuat stub, modul palsu atau ioctl
  palsu untuk menyembunyikan log.
- Kernel, DTB, DTBO dan modul stock adalah acuan perilaku. Donor hanya
  referensi. Jangan menyimpulkan isi stock dari donor.
- Pastikan jalur kode aktif di X666 sebelum mengubahnya.
- Batasi perubahan pada topik yang diminta.
- **Kerjakan 6.6 kecuali pengguna menyebut versi lain.** 4.19 sudah
  [diarsipkan](docs/archive/4.19/STATUS.md). Jangan commit, backport atau build
  rutin di sana.

## Isi yang dilarang masuk repo

Riwayat git ikut terbuka bila repo dijadikan publik. Jangan commit:

- dump firmware, image, modul `.ko`, blob firmware atau ELF hasil ekstraksi;
- hasil dekompilasi Ghidra atau IDA, termasuk potongannya;
- log mentah, path mesin, IMEI, nomor seri atau kunci.

Modul stock berlisensi `Proprietary` tidak boleh didistribusikan ulang.
Catat hash dan fakta teknis saja.

## Menulis driver dari hasil RE

- Dekompilasi dipakai untuk memahami perilaku. Tulis ulang drivernya
  dengan gaya kernel, lalu [bandingkan dengan stock](docs/archive/4.19/TESTING.md#lapis-2-banding-dengan-stock).
- Catat asal tiap driver: donor beserta SHA, atau simbol stock yang diacu.
- Pertahankan ABI ioctl, sysfs dan procfs yang dipakai HAL stock.
- Pertahankan header lisensi dan hak cipta donor.

## Charger dan daya

- Ambil batas arus, tegangan dan suhu dari DTB/DTBO stock. Jangan memakai
  nilai donor atau menaikkan batas.
- Pengisian cepat tetap nonaktif sampai [syaratnya](docs/archive/4.19/PLAN.md#m5--pengisian-daya) terpenuhi.

## DTB, DTBO dan image

- Gunakan DTB dan DTBO stock tanpa perubahan. Perbaiki driver, bukan DT.
- Image untuk HP hanya boleh diberikan setelah [uji lapis 1–4](docs/archive/4.19/TESTING.md) lulus.
  Uji exFAT dengan KASAN hanya wajib untuk
  [perubahan terkait](docs/archive/4.19/TESTING.md#lapis-4-qemu).
- Image dari config VM tidak boleh dipasang di HP.

## Commit

- Satu commit untuk satu topik. Di manifest gunakan bahasa Indonesia, di
  repo kernel gunakan bahasa Inggris dengan format commit kernel. Batasi
  sekitar 72 kolom.
- Author, committer dan sign-off lokal:
  `Signed-off-by: Rama Bondan Prakoso <ramanarubp@gmail.com>`.
  Pertahankan author dan trailer asli pada patch impor.
- Jangan menambahkan `Co-Authored-By`, tautan sesi atau atribusi alat.
- Jalankan `python3 tools/check-doc-links.py` sebelum commit dokumentasi.
- Jangan amend commit yang sudah di-push, memulai GitHub Actions, membuat
  pull request atau mengubah visibilitas repo tanpa permintaan pengguna.

## Pelaporan

Bedakan hasil statis, emulator, QEMU dan HP. Tulis **NOT RUN** untuk
pemeriksaan yang belum dilakukan. Jangan memakai `/tmp` untuk pekerjaan.
