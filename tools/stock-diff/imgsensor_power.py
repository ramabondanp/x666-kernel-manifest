#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan urutan daya kamera X666 dengan kernel stock.

Perubahan pin dan tegangan harus sama dan berurutan. Pin AVDD bersama milik
kamera utama dan sensor cahayanya hanya dicatat bila levelnya berubah. Jeda
tidak boleh lebih pendek dari stock atau lebih lama dari 2 ms.
"""
import argparse
import itertools
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import emu

ROOT = "drivers/misc/mediatek/imgsensor/src"
HW = f"{ROOT}/common/v1_1/imgsensor_hw.c"
SEQ = f"{ROOT}/common/v1_1/imgsensor_pwr_seq.c"
TARGET = f"{ROOT}/mt6853/../common/v1_1/"
LPJ, HZ = 4_000_000, 250
PIN_SET = emu.STUB_BASE + 0xfe000
PINS = ("", "PDN", "RST", "AVDD", "DVDD", "DOVDD", "MIPI_EN", "MIPI_SEL",
        "MCLK")
# Nomor level berbeda karena stock punya tiga tegangan tambahan. Nilainya
# dari tabel regulator_voltage stock dan enum IMGSENSOR_HW_PIN_STATE.
STOCK_LEVELS = (0, 900, 1000, 1050, 1100, 1200, 1210, 1220, 1500, 1800, 2200,
                2500, 2800, 2900, "HIGH")
PORT_LEVELS = (0, 1000, 1100, 1200, 1210, 1220, 1500, 1800, 2500, 2800, 2900,
               "HIGH")
SENSORS = {0: b"s5kjn1p740_mipi_raw", 1: b"gc08a3p740_mipi_raw",
           2: b"gc6133p740_mipi_raw"}
MUTANTS = {
    "AVDD dilepas terlalu cepat": (HW, "(!avdd_main && !avdd_main2)",
                                   "(!avdd_main || !avdd_main2)"),
    "AVDD tidak pernah dilepas": (HW, "(!avdd_main && !avdd_main2)", "0"),
    "sensor cahaya tidak dihitung": (HW, "avdd_main2 = state !=",
                                     "avdd_main2 = state =="),
    "tegangan DVDD utama": (SEQ, "{DVDD, Vol_1100, 2},\n\t\t\t"
                            "{AVDD, Vol_2800, 2},\n\t\t\t{RST, Vol_High, 5}",
                            "{DVDD, Vol_1200, 2},\n\t\t\t"
                            "{AVDD, Vol_2800, 2},\n\t\t\t{RST, Vol_High, 5}"),
    "level PDN saat mati": (SEQ, "{PDN, Vol_Low, 1, Vol_High, 0}",
                            "{PDN, Vol_Low, 1}"),
    "AVDD dilepas sebelum PDN": (SEQ, "{AVDD, Vol_2800, 1, Vol_2800, 0}",
                                 "{AVDD, Vol_2800, 1}"),
}


class Board(emu.Kernel):
    IGNORED = emu.Kernel.IGNORED | {"___ratelimit"}

    def __init__(self, program):
        super().__init__(program)
        program.names[PIN_SET] = "pin_set"
        self.levels, self.avdd = PORT_LEVELS, 0
        if isinstance(program, emu.Stock):
            self.put64(program.addr["loops_per_jiffy"], LPJ)
            self.levels = STOCK_LEVELS
        # Semua pin diarahkan ke satu perangkat tiruan
        device = self.alloc(64, struct.pack("<4Q", 2, 0, 0, PIN_SET))
        self.hw = self.alloc(0x400)
        self.put64(self.hw + 0x28, device)
        self.sensors = {}
        for index, name in SENSORS.items():
            entry = self.alloc(64, struct.pack("<I", 0) + name)
            sensor = self.alloc(0x1100, struct.pack("<II", 0, index))
            self.put64(sensor + 0x1030, entry)
            self.sensors[index] = sensor

    def k_pin_set(self, _instance, index, pin, state, *_):
        event = (index, PINS[pin], self.levels[state])
        if event[1] == "AVDD" and index != 1:
            if self.avdd == event[2]:
                return
            self.avdd = event[2]
        self.trace.append([event, 0])

    def k_strcmp(self, one, two, *_):
        return self.text(one) != self.text(two)

    k___pi_strcmp = k_strcmp

    def k_strstr(self, *_):
        raise AssertionError("daftar sensor aktif harus kosong")

    def k_snprintf(self, buf, _size, _fmt, value, *_):
        self.uc.mem_write(buf, b"%d\0" % value)
        return 1

    def _delay(self, us):
        self.trace[-1][1] += us

    def k___delay(self, cycles, *_):
        self._delay(round(cycles * 2**32 / LPJ / HZ / 0x10c7))

    def k___const_udelay(self, xloops, *_):
        self._delay(round(xloops / 0x10c7))

    def power(self, index, on):
        self.trace.append([("sensor", index, on), 0])
        self.call("imgsensor_hw_power", self.hw, self.sensors[index], on)


def run(program, steps):
    board = Board(program)
    for step in steps:
        board.power(*step)
    return board.trace


def scenarios():
    """Semua urutan nyala dan mati yang berpasangan, paling panjang enam.

    Stock ikut menghitung kamera depan, sehingga AVDD kamera belakang tetap
    menyala bila keduanya dipakai bersama. Port sengaja tidak menirunya, jadi
    kamera depan hanya dibandingkan saat menyala sendiri.
    """
    for steps in itertools.product(SENSORS, repeat=6):
        active, out = set(), []
        for index in steps:
            active ^= {index}
            out.append((index, int(index in active)))
            if 1 in active and len(active) > 1:
                break
        else:
            yield out


def same_step(want, got):
    return want[0] == got[0] and 0 <= got[1] - want[1] <= 2000


def compare(stock, port):
    total = count = 0
    for steps in scenarios():
        want, got = run(stock, steps), run(port, steps)
        same = next((i for i, (x, y) in enumerate(zip(want, got))
                     if not same_step(x, y)), min(len(want), len(got)))
        if same < max(len(want), len(got)):
            return (f"{steps}\n  stock {want[max(0, same - 3):same + 5]}"
                    f"\n  port  {got[max(0, same - 3):same + 5]}"), total
        total += len(want)
        count += 1
    return None, (count, total)


def front_isolated(port):
    """Kamera depan tidak boleh mengubah urutan daya kamera belakang."""
    alone = [(0, 1), (2, 1), (0, 0), (2, 0)]
    mixed = [(0, 1), (1, 1), (2, 1), (0, 0), (1, 0), (2, 0)]

    def rear(steps):
        return [x for x in run(port, steps)
                if (x[0][1] if x[0][0] == "sensor" else x[0][0]) != 1]

    return rear(mixed) == rear(alone)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("kernel", type=Path)
    parser.add_argument("kernel_out", help="direktori output kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    args = parser.parse_args()
    stock = emu.Stock(args.image, args.symbols, r"^imgsensor_hw_power")
    text = {name: (args.kernel / name).read_text() for name in (HW, SEQ)}
    bad = 0
    with tempfile.TemporaryDirectory(dir=args.kernel_out) as tmp:
        def port(tag, change=None):
            objects = []
            for name, content in text.items():
                if change and change[0] == name:
                    if content.count(change[1]) != 1:
                        sys.exit(f"mutasi '{change[1]}' tidak cocok")
                    content = content.replace(*change[1:])
                path = Path(tmp, f"{tag}_{Path(name).name}")
                path.write_text(content)
                objects.append(path.with_suffix(".o"))
                emu.build_object(args.kernel_out, path, objects[-1],
                                 TARGET + Path(name).stem + ".o",
                                 args.wrapper.split())
            joined = Path(tmp, tag + ".o")
            subprocess.run(["ld.lld", "-m", "aarch64linux", "-r", "-o", joined,
                            *objects], check=True)
            return emu.Port(str(joined))

        program = port("port")
        found, total = compare(stock, program)
        print(f"Urutan daya sama dengan stock: "
              f"{'TIDAK, ' + found if found else total}", flush=True)
        if found:
            return 1
        if not front_isolated(program):
            print("Kamera depan mengubah daya kamera belakang")
            return 1
        for i, (name, change) in enumerate(MUTANTS.items()):
            found, _ = compare(stock, port(f"m{i}", change))
            print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}",
                  flush=True)
            bad += not found
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
