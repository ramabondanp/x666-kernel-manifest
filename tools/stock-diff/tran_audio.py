#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan sakelar amplifier speaker Transsion dengan kernel stock.

Urutan level GPIO, jeda dan msleep harus sama. Jeda setelah mati yang
tidak didahului perubahan GPIO diabaikan karena tidak berpengaruh ke amplifier.
"""
import argparse
import itertools
import random
import struct
import sys
import tempfile
from pathlib import Path

import emu

SOURCE = "sound/soc/mediatek/mt6833/mt6833-mt6359.c"
LPJ, HZ = 4_000_000, 250
GPIO = 131
SWITCH = {  # tindakan: (fungsi stock, fungsi port)
    "2n1": ("Tran_2N1_Speaker_Set", "tran_2n1_speaker_set"),
    "loopback": ("Tran_LoopBack_Set", "tran_loopback_set"),
    "midtest": ("Tran_MidTest_AudDrv_GPIO_Speaker_Set",
                "tran_midtest_loopback_set"),
}
MUTANTS = {
    "jumlah pulsa earpiece": ("tran_audio.receiver_pulses);\n\tmsleep",
                              "tran_audio.speech_pulses);\n\tmsleep"),
    "lebar pulsa": ("tran_audio.gpio, 1);\n\t\tudelay(1)",
                    "tran_audio.gpio, 1);\n\t\tudelay(2)"),
    "level terbalik": ("tran_audio.gpio, 0);\n\t\tudelay(1)",
                       "tran_audio.gpio, 1);\n\t\tudelay(1)"),
    "amplifier tidak dimatikan": ("\t\t\ttran_amp_off();", "\t\t\t;"),
    "mode suara panggilan": ("mtk_get_speech_status() ?",
                             "!mtk_get_speech_status() ?"),
    "loopback diabaikan": ("if (!tran_audio.loopback)\n\t\t\ttran_amp_on",
                           "if (1)\n\t\t\ttran_amp_on"),
    "midtest terbalik": ("if (on && amp)", "if (on && !amp)"),
    "tanpa jeda akhir": ("receiver_pulses);\n\tmsleep(40)",
                         "receiver_pulses);\n\tmsleep(4)"),
}


class Board(emu.Kernel):
    IGNORED = emu.Kernel.IGNORED | {"_dev_info"}

    def __init__(self, program, modes, gpio=GPIO):
        super().__init__(program)
        self.level, self.speech = 0, 0
        self.stock = isinstance(program, emu.Stock)
        addr = program.addr
        if self.stock:
            # gpio, gpio speaker kedua, mode normal, panggilan, earpiece
            data = struct.pack("<5i", gpio, -1, *modes)
            self.uc.mem_write(addr["g_spk_amp_data"], data)
            self.put64(addr["loops_per_jiffy"], LPJ)
        else:
            data = struct.pack("<i3I", gpio, *modes)
            self.uc.mem_write(addr["tran_audio"], data)
        card, dapm, self.widget = (self.alloc(256) for _ in range(3))
        self.put64(self.widget + 0x28, dapm)
        self.put64(dapm + 0x20, card)
        self.value = self.alloc(512)

    def k_gpio_to_desc(self, gpio, *_):
        gpio &= 0xffffffff
        return 0 if gpio >> 31 else gpio

    def k_gpiod_set_raw_value(self, desc, level, *_):
        if desc:
            assert desc == GPIO
            self.level = level & 1
            self.trace.append(("gpio", self.level))

    def k_gpiod_get_raw_value(self, _desc, *_):
        return self.level

    def k_mtk_get_speech_status(self, *_):
        return self.speech

    def _delay(self, us):
        if us == 1000 or self.trace[-1][0] == "gpio":
            self.trace.append(("jeda us", us))

    def k___delay(self, cycles, *_):
        self._delay(round(cycles * 2**32 / LPJ / HZ / 0x10c7))

    def k___const_udelay(self, xloops, *_):
        self._delay(round(xloops / 0x10c7))

    def k_msleep(self, ms, *_):
        self.trace.append(("msleep", ms & 0xffffffff))

    def do(self, action, arg):
        self.trace.append((action, arg))
        if action == "panggilan":
            self.speech = arg
        elif action == "event":
            self.call("mt6833_mt6359_spk_amp_event", self.widget, 0, arg)
        else:
            self.uc.mem_write(self.value + 0x48, struct.pack("<I", arg))
            self.call(SWITCH[action][0 if self.stock else 1], 0, self.value)


def run(program, modes, steps):
    board = Board(program, modes)
    for step in steps:
        board.do(*step)
    # mdelay stock tersusun dari 40 kali 1 ms, port memakai msleep
    out = []
    for item in board.trace:
        out.append(item)
        if out[-40:] == [("jeda us", 1000)] * 40:
            out[-40:] = [("msleep", 40)]
    return out


def scenarios(seed, count):
    steps = [("event", 2), ("event", 4), ("panggilan", 1), ("panggilan", 0),
             *((name, on) for name in SWITCH for on in (1, 0))]
    yield (2, 2, 6), [("event", 2), ("event", 4)]
    yield (2, 2, 6), [("2n1", 1), ("2n1", 0)]
    for pair in itertools.product(steps, repeat=2):
        yield (2, 3, 6), [*pair, ("event", 2), ("2n1", 1), ("event", 4)]
    rand = random.Random(seed)
    for _ in range(count):
        yield ([rand.randint(0, 9) for _ in range(3)],
               rand.choices(steps, k=12))


def compare(stock, port, cases):
    total = 0
    for modes, steps in cases:
        want, got = run(stock, modes, steps), run(port, modes, steps)
        if want != got:
            return f"{modes} {steps}\n  stock {want}\n  port  {got}", total
        total += len(want)
    return None, total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("kernel", type=Path)
    parser.add_argument("kernel_out", help="direktori output kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    args = parser.parse_args()
    stock = emu.Stock(args.image, args.symbols,
                      r"^(Tran_|tran_ext_amp|mt6833_mt6359_spk_amp)")
    text = (args.kernel / SOURCE).read_text()
    cases = list(scenarios(666, 60))
    bad = 0
    with tempfile.TemporaryDirectory(dir=args.kernel_out) as tmp:
        def port(name, content):
            path, obj = Path(tmp, name + ".c"), Path(tmp, name + ".o")
            path.write_text(content)
            emu.build_object(args.kernel_out, path, obj,
                             SOURCE[:-1] + "o", args.wrapper.split())
            return emu.Port(str(obj))

        found, events = compare(stock, port("port", text), cases)
        print(f"Skenario sama dengan stock: "
              f"{'TIDAK, ' + found if found else len(cases)} ({events} kejadian)")
        if found:
            return 1
        for i, (name, (old, new)) in enumerate(MUTANTS.items()):
            if text.count(old) != 1:
                sys.exit(f"mutasi '{name}' tidak cocok dengan source")
            found, _ = compare(stock, port(f"m{i}", text.replace(old, new)),
                               cases)
            print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}")
            bad += not found
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
