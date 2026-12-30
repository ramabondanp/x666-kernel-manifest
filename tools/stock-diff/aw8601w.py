#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan driver lensa AW8601W dengan kernel stock.

Tulisan I2C, jeda, posisi dan informasi motor harus sama. Kode galat boleh
berbeda karena HAL hanya memeriksa nilai negatif.

Bila semua percobaan gerak gagal, stock tetap mencatat posisi baru dan melapor
berhasil. Port melapor gagal, jadi uji berhenti setelah perintah itu.

Saat pertama dibuka, stock mengirim init ke alamat dari DT sebelum memakai
alamat chip. Port langsung memakai alamat chip, jadi uji mulai dari alamat itu.
"""
import argparse
import random
import struct
import sys
import tempfile
from pathlib import Path

from unicorn.arm64_const import UC_ARM64_REG_SP_EL0

import emu

SOURCE = ("drivers/misc/mediatek/lens/mtk/main/common/aw8601waf/"
          "AW8601WAF.c")
LPJ, HZ = 4_000_000, 250
INFO, MOVE, SET_INF, SET_MACRO = (0x80104100, 0x40044101, 0x40044102,
                                  0x40044103)
MUTANTS = {
    "alamat": ("0x0c", "0x0d"),
    "register posisi": ("REG_POSITION\t0x03", "REG_POSITION\t0x04"),
    "nilai init": ("{ 0x07, 0x60 }", "{ 0x07, 0x61 }"),
    "jeda init": ("usleep_range(100, 200)", "usleep_range(50, 200)"),
    "ulang init": ("i < AW8601W_TRIES; i++) {\n\t\tret = aw8601w_send",
                   "i < 5; i++) {\n\t\tret = aw8601w_send"),
    "ulang gerak": ("i < AW8601W_TRIES; i++) {\n\t\tret = i2c",
                    "i < 5; i++) {\n\t\tret = i2c"),
    "urutan byte posisi": ("data[0] << 8 | data[1]", "data[1] << 8 | data[0]"),
    "batas posisi": ("position > aw8601w_macro)", "position > 1023)"),
    "status setelah init": ("*aw8601w_opened = 2", "*aw8601w_opened = 1"),
    "status setelah tutup": ("*aw8601w_opened = 0", "*aw8601w_opened = 1"),
}


class Board(emu.Kernel):
    IGNORED = emu.Kernel.IGNORED | {
        "_raw_spin_lock", "_raw_spin_unlock", "___ratelimit"}

    def __init__(self, program, seed, faults):
        super().__init__(program)
        if isinstance(program, emu.Stock):
            self.put64(program.addr["loops_per_jiffy"], LPJ)
        self.streak = 0
        self.rand, self.faults = random.Random(seed), faults
        self.position = self.rand.randrange(1024)
        self.client, self.lock = self.alloc(256), self.alloc(16)
        self.uc.mem_write(self.client + 2, struct.pack("<H", 0x0c))
        # Batas alamat userspace di thread_info dibuka penuh
        task = self.alloc(64, struct.pack("<QQ", 0, emu.MASK))
        self.uc.reg_write(UC_ARM64_REG_SP_EL0, task)
        self.opened, self.out = self.alloc(16), self.alloc(64)

    def _fails(self):
        """Paling banyak lima kegagalan berturut-turut."""
        bad = self.rand.random() < self.faults
        if self.faults < 1 and self.streak == 5:
            bad = False
        self.streak = self.streak + 1 if bad else 0
        return bad

    def k_i2c_transfer_buffer_flags(self, client, buf, count, flags, *_):
        addr = struct.unpack("<H", self.uc.mem_read(client + 2, 2))[0]
        data = bytes(self.uc.mem_read(buf, count & 0xffffffff)).hex()
        bad = self._fails()
        self.trace.append(("tulis", addr, flags & 0xffff, data, bad))
        return -5 if bad else count

    def k_i2c_transfer(self, _adapter, msgs, count, *_):
        assert count & 0xffffffff == 2
        bad = self.faults == 1
        item = []
        for i in range(2):
            addr, flags, size, buf = struct.unpack(
                "<HHH2xQ", self.uc.mem_read(msgs + 16 * i, 16))
            item.append((addr, flags, size))
            if not i:
                item.append(bytes(self.uc.mem_read(buf, size)).hex())
            elif not bad:
                self.uc.mem_write(buf, self.position.to_bytes(2, "big"))
        self.trace.append(("baca", *item, bad))
        return -5 if bad else 2

    def k___delay(self, cycles, *_):
        self.trace.append(("jeda us", round(cycles * 1e6 / LPJ / HZ)))

    def k_usleep_range(self, low, *_):
        self.trace.append(("jeda us", low))

    def k___arch_copy_to_user(self, dst, src, size, *_):
        self.uc.mem_write(dst, bytes(self.uc.mem_read(src, size)))
        return 0

    def k___memset(self, dst, value, size, *_):
        self.uc.mem_write(dst, bytes([value & 0xff]) * size)
        return dst

    k_memset = k___memset

    def do(self, action, arg=0):
        if action == "open":
            self.uc.mem_write(self.opened, struct.pack("<I", 1))
            return self.call("AW8601WAF_SetI2Cclient_Main", self.client,
                             self.lock, self.opened)
        if action == "close":
            self.call("AW8601WAF_Release_Main", 0, 0)
            return self.i32(self.opened)
        if action == INFO:
            ret = self.call("AW8601WAF_Ioctl_Main", 0, INFO, self.out)
            return ret, bytes(self.uc.mem_read(self.out, 15)).hex()
        if arg is None:  # posisi yang sudah tersimpan di chip
            arg = self.position
        return self.call("AW8601WAF_Ioctl_Main", 0, action, arg) < 0


def run(program, case):
    seed, faults, steps = case
    board, out = Board(program, seed, faults), []
    for step in steps:
        board.trace = []
        out.append((step, board.do(*step), board.trace))
    return out


def scenarios(count):
    values = (0, 1, 255, 256, 511, 700, 1022, 1023, 1024, 65536)
    fixed = [("open",), (INFO,)]
    fixed += [(MOVE, x) for x in values] + [(MOVE, 5), (MOVE, 5), (INFO,)]
    fixed += [(SET_INF, 100), (SET_MACRO, 800), (MOVE, 99), (MOVE, 801),
              (MOVE, 100), (SET_INF, 1024), (SET_MACRO, 1024), (INFO,),
              (0x40044110, 0), ("close",), (INFO,), ("open",), (MOVE, 300)]
    yield 1, 0, fixed
    yield 1, 0, [("open",), (MOVE, None), (INFO,), (MOVE, None)]
    yield 1, 1, [("open",), (MOVE, 300)]
    rand = random.Random(666)
    for seed in range(count):
        steps = [("open",)]
        for _ in range(12):
            steps.append(rand.choice((
                (MOVE, rand.choice(values)), (MOVE, rand.randrange(1024)),
                (INFO,), (SET_INF, rand.randrange(1100)),
                (SET_MACRO, rand.randrange(1100)), ("close",), ("open",))))
        yield seed, rand.choice((0, .3, .8)), steps


def compare(stock, port, cases):
    total = 0
    for case in cases:
        for want, got in zip(run(stock, case), run(port, case)):
            total += 1 + len(want[2])
            if want != got:
                return f"{case[:2]}\n  stock {want}\n  port  {got}", total
    return None, total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("kernel", type=Path)
    parser.add_argument("kernel_out", help="direktori output kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    args = parser.parse_args()
    stock = emu.Stock(args.image, args.symbols, r"^AW8601WAF_")
    text = (args.kernel / SOURCE).read_text()
    cases = list(scenarios(200))
    bad = 0
    with tempfile.TemporaryDirectory(dir=args.kernel_out) as tmp:
        def port(name, content):
            path, obj = Path(tmp, name + ".c"), Path(tmp, name + ".o")
            path.write_text(content)
            emu.build_object(args.kernel_out, path, obj, SOURCE[:-1] + "o",
                             args.wrapper.split())
            return emu.Port(str(obj))

        found, events = compare(stock, port("port", text), cases)
        print(f"Skenario sama dengan stock: "
              f"{'TIDAK, ' + found if found else len(cases)} "
              f"({events} kejadian)", flush=True)
        if found:
            return 1
        for i, (name, (old, new)) in enumerate(MUTANTS.items()):
            if text.count(old) != 1:
                sys.exit(f"mutasi '{name}' tidak cocok dengan source")
            found, _ = compare(stock, port(f"m{i}", text.replace(old, new)),
                               cases)
            print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}",
                  flush=True)
            bad += not found
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
