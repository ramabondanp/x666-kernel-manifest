/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef VM_H
#define VM_H

/* Kode keluar /init bila dijalankan lagi sebagai root lewat su. */
#define KSU_SU_OK 42

void result(const char *name, int ok);
int write_file(const char *path, const char *text);
void test_ksu(void);
void test_mmc(void);
void test_mem(void);
void test_erofs(int part, int parts);

#endif
