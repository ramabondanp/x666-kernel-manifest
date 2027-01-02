// SPDX-License-Identifier: GPL-2.0-only
/* Uji semua kombinasi aturan di guard.h. Jalankan di komputer. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;

#include "guard.h"

/* Bit boot di PARTITION_CONFIG yang tidak boleh berubah. */
#define BOOT 0x48

int main(void)
{
	static const u8 fields[] = { 15, 32, 33, 34, 161, 175, 183, 185, 187 };
	u32 op, part, frame, access, index, value, i, bad = 0;

	for (op = 0; op < 64; op++)
		for (part = 0; part < 8; part++)
			for (frame = 0; frame < 0x10000; frame++)
				bad += command_allowed(op, 0, true, true, BOOT | part, frame) !=
				       (op == 25 && part == 3 &&
					(frame == 2 || frame == 4 || frame == 5));
	for (op = 0; op < 64; op++) {
		bool harmful = op == 20 || (op >= 24 && op <= 29) ||
			       (op >= 32 && op <= 39) || op == 42 || op == 56;

		if (op != 6)
			bad += command_allowed(op, 0, true, false, BOOT, 0) == harmful;
		/* Kartu SD tidak punya RPMB, jadi tidak ada tulisan yang boleh lewat. */
		bad += command_allowed(op, 0, false, true, 3, 4);
	}
	for (access = 0; access < 4; access++)
		for (index = 0; index < 256; index++)
			for (value = 0; value < 256; value++) {
				bool want = index == 179 && (value & ~7) == BOOT;

				for (i = 0; i < sizeof(fields); i++)
					want |= index == fields[i];
				bad += switch_allowed(access << 24 | index << 16 | value << 8 | 1,
						      BOOT | 3) != (want && access == 3);
			}
	printf("%s, %u kombinasi salah\n", bad ? "GAGAL" : "LULUS", bad);
	return !!bad;
}
