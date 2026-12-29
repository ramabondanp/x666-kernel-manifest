#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan driver flash AW36514/OCP81373 dengan kernel stock.

Kedua driver dipanggil lewat callback yang sama. Urutan I2C, pin, jeda dan
timer harus sama, kecuali perbedaan yang tercatat di DIFFERENCES.
"""
import argparse
import random
import struct
import sys
import tempfile
from pathlib import Path

import emu

IOC = {"timeout": 0x80045364, "duty": 0x8004536e, "onoff": 0x80045373,
       "number": 0xc00453e0, "current": 0xc00453e1, "maxtorch": 0xc00453e6,
       "unknown": 0x800453ff}
ERR = -121  # -EREMOTEIO

# nama: (alasan, langkah pemicu, id chip, register yang gagal)
DIFFERENCES = {
    "chip tidak dikenal": (
        "stock menulis nilai yang belum diinisialisasi",
        [("set", 1), ("ioctl", 0, "duty", 9)], 0x55, None),
    "ID gagal dibaca": (
        "stock menulis nilai yang belum diinisialisasi",
        [("set", 1), ("ioctl", 1, "duty", 9)], 0x0a, 0x0c),
    "set_driver(0)": (
        "stock menambah hitungan sehingga chip tidak pernah dimatikan",
        [("set", 1), ("set", 0), ("release",)], 0x0a, None),
    "uji strobe": (
        "stock meninggalkan hitungan pemakaian",
        [("strobe", 0, 5, 20)], 0x0a, None),
    "register boost gagal dibaca": (
        "stock menulis nilai yang belum diinisialisasi", [], 0x0a, 0x07),
}

MUTANTS = {
    "satu kode arus": ("67, 71, 75,", "67, 72, 75,"),
    "register kanal tertukar": ("REG_TORCH_LEVEL_CH2\t0x06",
                                "REG_TORCH_LEVEL_CH2\t0x05"),
    "batas senter": ("LEVEL_TORCH\t\t7", "LEVEL_TORCH\t\t8"),
    "jumlah percobaan I2C": ("I2C_RETRIES\t\t5", "I2C_RETRIES\t\t4"),
    "kanal lain ikut mati": ("if (!(aw36514_reg_enable & other))", "if (1)"),
    "pin tidak diturunkan": ("aw36514_pinctrl_set(aw36514_hwen_low);", ";"),
    "timer tidak dibatalkan": ("ret = aw36514_disable(channel);\n"
                               "\t\thrtimer_cancel(timer);",
                               "ret = aw36514_disable(channel);"),
    "urutan init": ("AW36514_TIMING_INIT\t\t0x1f", "AW36514_TIMING_INIT\t\t0x1e"),
    "ID chip tertukar": (".id = AW36514_ID", ".id = OCP81373_ID + 1"),
}


class Board(emu.Kernel):
    """Bus I2C, pin dan timer yang dipakai driver flash."""

    def __init__(self, program, chip_id, fail_reg=None, fail_at=()):
        super().__init__(program)
        self.regs = {0x0c: chip_id, 0x07: 0x09}
        self.fail_reg, self.fail_at = fail_reg, set(fail_at)
        self.transfers = 0
        self.timers, self.works, self.ops = [], [], None
        self.pins = {}
        algo = self.alloc(64)
        self.functionality = emu.STUB_BASE + 0xf0000
        self.put64(algo + 16, self.functionality)
        adapter = self.alloc(256)
        self.put64(adapter + 16, algo)
        self.client = self.alloc(2048)
        self.put64(self.client + 24, adapter)
        init = next(n for n in ("flashlight_aw36514_init",
                                "aw36514_platform_driver_init",
                                "init_module") if n in program.addr)
        if self.call(init):
            raise RuntimeError("init gagal")
        if self.call(self.u64(self.platform), self.alloc(2048)):
            raise RuntimeError("probe platform gagal")
        self.probe = self.call(self.u64(self.i2c + 8), self.client, 0)

    def _call_stub(self, name, pc, args):
        if pc == self.functionality:
            return 1
        return super()._call_stub(name, pc, args)

    def k___platform_driver_register(self, driver, *_):
        self.platform = driver

    def k_i2c_register_driver(self, _owner, driver, *_):
        self.i2c = driver

    def k_flashlight_dev_register(self, name, ops, *_):
        assert self.text(name) == "aw36514"
        self.ops = ops

    def k_kmem_cache_alloc_trace(self, _cache, _flags, size, *_):
        return self.alloc(size)

    def k_devm_pinctrl_get(self, *_):
        return self.alloc(16)

    def k_pinctrl_lookup_state(self, _pinctrl, name, *_):
        state = self.alloc(16)
        self.pins[state] = self.text(name)
        return state

    def k_pinctrl_select_state(self, _pinctrl, state, *_):
        self.trace.append(("pin", self.pins[state]))

    def _fails(self, reg):
        self.transfers += 1
        return reg == self.fail_reg or self.transfers in self.fail_at

    def k_i2c_smbus_read_byte_data(self, client, reg, *_):
        assert client == self.client
        reg &= 0xff
        bad = self._fails(reg)
        self.trace.append(("baca", reg, bad))
        return ERR if bad else self.regs.get(reg, 0)

    def k_i2c_smbus_write_byte_data(self, client, reg, value, *_):
        assert client == self.client
        reg, value = reg & 0xff, value & 0xff
        bad = self._fails(reg)
        self.trace.append(("tulis", reg, value, bad))
        if not bad:
            self.regs[reg] = value
        return ERR if bad else 0

    def k_msleep(self, ms, *_):
        self.trace.append(("jeda ms", ms & 0xffffffff))

    def k_usleep_range(self, low, high, *_):
        self.trace.append(("jeda us", low, high))

    def k_hrtimer_init(self, timer, *_):
        self.timers.append(timer)

    def k_hrtimer_start_range_ns(self, timer, when, delta, mode, *_):
        self.trace.append(("timer", self.timers.index(timer), when, delta,
                           mode))

    def k_hrtimer_cancel(self, timer, *_):
        self.trace.append(("batal timer", self.timers.index(timer)))

    def k_queue_work_on(self, _cpu, _queue, work, *_):
        self.works.append(work)
        return 1

    # Langkah uji
    def op(self, index, *args):
        return self.call(self.u64(self.ops + 8 * index), *args)

    def step(self, kind, *args):
        if kind == "open":
            return self.op(0)
        if kind == "release":
            return self.op(1)
        if kind == "ioctl":
            channel, name, value = args
            arg = self.alloc(8, struct.pack("<ii", channel, value))
            ret = self.op(2, IOC[name], arg)
            return ret, self.i32(arg + 4)
        if kind == "strobe":
            channel, level, duration = args
            arg = self.alloc(24, struct.pack("<6i", 0, channel, 0, 0, level,
                                             duration))
            return self.op(3, arg)
        if kind == "set":
            return self.op(4, args[0])
        if kind == "waktu habis":
            timer = self.timers[args[0]]
            self.call(self.u64(timer + 0x28), timer)
            work = self.works.pop()
            self.call(self.u64(work + 0x18), work)
            return None
        if kind == "shutdown":
            self.call(self.u64(self.i2c + 32), self.client)
            return None
        raise ValueError(kind)


def run(program, steps, chip_id, fail_reg=None, fail_at=()):
    board = Board(program, chip_id, fail_reg, fail_at)
    log = [("probe", board.probe, tuple(board.trace))]
    for step in steps:
        board.trace = []
        result = board.step(*step)
        log.append((step, result, tuple(board.trace)))
    return log


def scenarios(seed, count):
    """Semua level di kedua kanal dan chip, lalu urutan acak."""
    for chip in (0x0a, 0x3a):
        steps = [("set", 1)]
        for channel in (0, 1):
            for level in range(-1, 34):
                steps += [("ioctl", channel, "duty", level),
                          ("ioctl", channel, "current", level),
                          ("ioctl", channel, "onoff", 1),
                          ("ioctl", channel, "onoff", 0)]
        yield steps + [("release",), ("shutdown",)], chip, None, ()
    # Register tulis yang selalu gagal menguji jumlah percobaan dan jedanya.
    for reg in (0x01, 0x03, 0x04, 0x05, 0x06, 0x08):
        steps = [("set", 1)]
        for channel in (0, 1):
            steps += [("ioctl", channel, "duty", 3),
                      ("ioctl", channel, "onoff", 1),
                      ("waktu habis", channel)]
        yield steps + [("release",), ("shutdown",)], 0x0a, reg, ()
    rng = random.Random(seed)
    for _ in range(count):
        steps = [("open",), ("set", 1)]
        for _ in range(rng.randint(5, 25)):
            channel = rng.randint(0, 1)
            steps.append(rng.choice([
                ("ioctl", channel, "duty", rng.randint(-2, 40)),
                ("ioctl", channel, "timeout",
                 rng.choice([0, 1, 100, 999, 1000, 1234, 600000])),
                ("ioctl", channel, "onoff", rng.choice([0, 1, 1, 2])),
                ("ioctl", channel, "number", 0),
                ("ioctl", channel, "maxtorch", 0),
                ("ioctl", channel, "current", rng.randint(-2, 40)),
                ("ioctl", channel, "unknown", 3),
                ("ioctl", rng.choice([2, 7, -1]), "duty", 3),
                ("waktu habis", channel),
                ("set", 1), ("release",)]))
        # Kegagalan sesaat, selalu kurang dari lima kali beruntun.
        fail = sorted(rng.sample(range(3, 60), rng.choice([0, 0, 3, 6])))
        fail = [n for i, n in enumerate(fail) if i < 4 or n - fail[i - 4] > 6]
        yield steps + [("release",)] * 3, rng.choice([0x0a, 0x3a]), None, fail


def first_difference(stock, port):
    for a, b in zip(stock, port):
        if a != b:
            return f"{a[0]}\n    stock {a[1:]}\n    port  {b[1:]}"
    return None


def compare(stock, port, cases):
    """Kembalikan perbedaan pertama dan jumlah akses yang dibandingkan."""
    events = 0
    for steps, chip, reg, fail in cases:
        want = run(stock, steps, chip, reg, fail)
        events += sum(len(entry[2]) for entry in want)
        found = first_difference(want, run(port, steps, chip, reg, fail))
        if found:
            where = f"register {reg}" if reg else f"transfer {fail}"
            return f"ID {chip:#x}, gagal di {where}: {found}", events
    return None, events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("source", help="flashlights-aw36514.c hasil port")
    parser.add_argument("kernel_out", help="direktori output kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=666)
    args = parser.parse_args()

    stock = emu.Stock(args.image, args.symbols, r"aw36514|ocp81373")
    source = Path(args.source).resolve()
    target = "drivers/misc/mediatek/flashlight/flashlights-aw36514.o"
    text = source.read_text()
    bad = 0

    with tempfile.TemporaryDirectory() as tmp:
        def port(name, content):
            path = Path(tmp, name + ".c")
            path.write_text(content)
            obj = Path(tmp, name + ".o")
            emu.build_object(args.kernel_out, path, obj, target,
                             args.wrapper.split())
            return emu.Port(str(obj))

        cases = list(scenarios(args.seed, args.count))
        real = port("port", text)
        found, events = compare(stock, real, cases)
        print(f"Skenario sama dengan stock: "
              f"{'TIDAK, ' + found if found else len(cases)}"
              f" ({events} akses hardware)")
        if found:
            return 1

        for name, (why, steps, chip, reg) in DIFFERENCES.items():
            same = run(stock, steps, chip, reg) == run(real, steps, chip, reg)
            print(f"Perbedaan sengaja, {name}: "
                  f"{'TIDAK MUNCUL' if same else why}")
            bad += same

        for i, (name, (old, new)) in enumerate(MUTANTS.items()):
            if text.count(old) != 1:
                sys.exit(f"mutasi '{name}' tidak cocok dengan source")
            found, _ = compare(stock, port(f"m{i}", text.replace(old, new)),
                               cases)
            print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}")
            bad += not found

    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
