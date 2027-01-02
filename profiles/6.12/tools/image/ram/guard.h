/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Aturan perintah eMMC yang boleh lewat saat uji. Dipisah supaya bisa diuji di
 * komputer.
 */
#ifndef X666_GUARD_H
#define X666_GUARD_H

#define RPMB_ACCESS 3

/* Isi EXT_CSD yang diubah kernel saat eMMC dipakai biasa. */
static bool switch_allowed(u32 arg, u8 part_config)
{
	u8 index = arg >> 16, value = arg >> 8;

	/* Akses 0 memilih set perintah, sisanya menulis satu bita. */
	if (arg >> 24 != 3)
		return false;
	switch (index) {
	case 15:	/* CMDQ_MODE_EN */
	case 32:	/* FLUSH_CACHE */
	case 33:	/* CACHE_CTRL */
	case 34:	/* POWER_OFF_NOTIFICATION */
	case 161:	/* HPI_MGMT */
	case 175:	/* ERASE_GROUP_DEF */
	case 183:	/* BUS_WIDTH */
	case 185:	/* HS_TIMING */
	case 187:	/* POWER_CLASS */
		return true;
	case 179:	/* PARTITION_CONFIG, hanya pilihan partisi aktif */
		return !((value ^ part_config) & ~7);
	}
	return false;
}

/*
 * frame adalah jenis permintaan RPMB di bingkai pertama, atau 0 bila bukan
 * bingkai RPMB. Membaca RPMB juga memakai perintah tulis untuk permintaannya.
 */
static bool command_allowed(u32 opcode, u32 arg, bool emmc, bool writes,
			    u8 part_config, u16 frame)
{
	if (writes)
		return emmc && opcode == 25 && (part_config & 7) == RPMB_ACCESS &&
			(frame == 2 || frame == 4 || frame == 5);
	switch (opcode) {
	case 6:
		return !emmc || switch_allowed(arg, part_config);
	case 20:
	case 24 ... 29:	/* Tulis, CSD dan kunci tulis */
	case 32 ... 39:	/* Hapus dan FAST_IO */
	case 42:	/* Kunci kartu */
	case 56:	/* Perintah pabrikan */
		return false;
	}
	return true;
}

#endif
