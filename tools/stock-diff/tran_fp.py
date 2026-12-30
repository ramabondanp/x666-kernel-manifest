#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan driver sidik jari FocalTech dengan kernel stock.

Isi SPI, reset, jeda, daya, IRQ, clock, uevent dan tombol harus sama.
Perbedaan yang disengaja tidak dibandingkan:
- Stock mematikan IRQ sesaat dan menyalakan semua CPU di handler. Port tidak.
- FREE_DRIVER stock ikut melepas input dan pinctrl sehingga INIT_DRIVER
  berikutnya gagal. Port tetap bisa dipakai lagi.
- Handler IRQ stock membaca pointer NULL bila HAL belum mengirim konfigurasi.
  Uji selalu mengirim SYNC_CONFIG dulu, sama seperti HAL.
- Stock mengabaikan galat regulator dan salinan userspace. Port melaporkannya.
"""
import argparse
import random
import struct
import sys
import tempfile
from pathlib import Path

from unicorn.arm64_const import UC_ARM64_REG_SP_EL0

import emu

SOURCE = "drivers/input/fingerprint/tran_fp.c"
LPJ, HZ, IRQ = 4_000_000, 250, 177
(INIT, FREE, RESET, IRQ_ON, IRQ_OFF, CLK_ON, CLK_OFF, PWR_ON,
 PWR_OFF) = range(0x6600, 0x6609)
KEY, CONFIG, VERSION = 0x40086609, 0xc058660a, 0x8001660b
VENDOR = 0x4001660c
# Fungsi static ini dipanggil langsung oleh uji
EXPOSE = ("int tran_fp_detect", "int tran_fp_probe")
MUTANTS = {
    "perintah bangun": ("0xc6, 0x01 };", "0xc7, 0x01 };"),
    "alamat ID pertama": ("0x9a, 0x8b", "0x9a, 0x8a"),
    "nilai setup": ("0x11, 0xee, 0x02", "0x11, 0xee, 0x03"),
    "ID chip HP": ("*id == 0x9391", "*id == 0x9390"),
    "ID chip kedua": ("*id == 0x95a8", "*id == 0x95a9"),
    "ulang baca ID": ("TRAN_FP_ID_TRIES\t2", "TRAN_FP_ID_TRIES\t3"),
    "lama reset": ("RESET_LOW_US\t5000", "RESET_LOW_US\t3000"),
    "kecepatan SPI": ("PROBE_HZ\t1000000", "PROBE_HZ\t2000000"),
    "pemicu IRQ": ("IRQF_TRIGGER_RISING", "IRQF_TRIGGER_FALLING"),
    "clock saat init": ("tran_fp_clk(fp, true);\n\treturn 0;", "return 0;"),
    "clock saat lepas": ("fp->fb_registered = false;\n\ttran_fp_clk",
                         "fp->fb_registered = false;\n\tif (0) tran_fp_clk"),
    "lama wakelock": ("WAKE_MS\t2000", "WAKE_MS\t1000"),
    "event layar": ("case FB_BLANK_UNBLANK", "case FB_BLANK_NORMAL"),
    "versi": ("v2.1.1", "v2.1.2"),
    "nilai tombol": ("key.code, key.value", "key.code, !key.value"),
    "tombol terdaftar": ("KEY_WAKEUP,", "KEY_SLEEP,"),
    "perintah baru": ('"ignored command %#x\\n", cmd);',
                      '"ignored command %#x\\n", cmd);\n\t\tret = -ENOTTY;'),
}


class ProbeFailed(Exception):
    """Probe port gagal pada chip yang ada di HP."""


class Board(emu.Kernel):
    EXTERN_DATA = emu.Kernel.EXTERN_DATA | {"kernel_kobj"}
    IGNORED = emu.Kernel.IGNORED | {
        "_raw_spin_lock_irq", "_raw_spin_unlock_irq", "put_device",
        "_dev_info", "_dev_warn", "spi_setup", "input_unregister_device",
        "devm_pinctrl_put", "cancel_work_sync",
        "input_register_device", "sysfs_create_file_ns", "sysfs_create_file"}

    def __init__(self, program, seed, chip, faults):
        super().__init__(program)
        self.stock = isinstance(program, emu.Stock)
        self.rand, self.chip = random.Random(seed), chip
        self.faults, self.caps, self.in_irq = 0, set(), False
        task = self.alloc(64, struct.pack("<QQ", 0, emu.MASK))
        self.uc.reg_write(UC_ARM64_REG_SP_EL0, task)
        self.user, self.filp = self.alloc(256), self.alloc(256)
        self.misc_dev, self.spi = self.alloc(1024), self.alloc(1024)
        if self.stock:
            self._stock_data()
        else:
            self._port_data()
        self.trace, self.faults = [], faults

    def _stock_data(self):
        addr = self.program.addr
        self.put64(addr["loops_per_jiffy"], LPJ)
        fp = self.fp = self.alloc(0x4a0)
        self.put64(addr["g_tran_fp_datap"], fp)
        self.call("tran_register_base_ops", fp)
        for off, value in ((8, self.spi), (0xb8, 1),
                           (0x1b0, self._name("pinctrl")),
                           (0x1c0, self._name("tran_fp_reset_high")),
                           (0x1c8, self._name("tran_fp_reset_low")),
                           (0x1f0, self._name("ws")),
                           (0x250, self.misc_dev), (0x2a8, 1)):
            self.put64(fp + off, value)
        for off, value in ((0xd0, 1), (0xd4, 1), (0x198, 226), (0x1a0, IRQ),
                           (0x334, 5000), (0x338, 3000)):
            self.uc.mem_write(fp + off, struct.pack("<I", value))
        self.uc.mem_write(fp + 0x1e6, b"\1")
        self.input = self.alloc(1024)
        assert not self.call("tran_fp_input_init")
        self.caps = {i for i in range(256) if self.uc.mem_read(
            self.input + 0x30 + i // 8, 1)[0] >> i % 8 & 1}
        self.put64(fp + 0x278, 0)
        self.put64(self.filp + 0xc8, fp)

    def _port_data(self):
        chip, self.chip = self.chip, 0x9391
        self.uc.mem_write(self.spi + self.irq_offset,
                          struct.pack("<I", IRQ))
        if self.call("tran_fp_probe", self.spi):
            raise ProbeFailed
        self.put64(self.filp + 0xc8, self.misc)
        self.chip = chip

    def _name(self, text):
        return self.alloc(64, text.encode() + b"\0")

    def _fail(self):
        return bool(self.faults) and self.rand.random() < self.faults

    # Sumber daya
    def k_devm_kmalloc(self, _dev, size, *_):
        self.fp = self.alloc(size)
        return self.fp

    def k_input_allocate_device(self, *_):
        return self.input

    def k_devm_input_allocate_device(self, *_):
        return self.alloc(1024)

    def k_input_set_capability(self, _dev, kind, code, *_):
        assert kind == 1
        self.caps.add(code)

    def k_devm_pinctrl_get(self, *_):
        return self._name("pinctrl")

    def k_pinctrl_lookup_state(self, _pinctrl, name, *_):
        return self._name(self.text(name))

    def k_devm_regulator_get(self, _dev, name, *_):
        assert self.text(name) == "vmch"
        return 1

    def k_regulator_set_voltage(self, _reg, low, high, *_):
        assert low == high == 3000000

    def k_wakeup_source_register(self, *_):
        return self._name("ws")

    def k_kobject_create_and_add(self, *_):
        return self.alloc(64)

    def k_misc_register(self, misc, *_):
        self.misc = misc
        self.put64(misc + 0x30, self.misc_dev)

    def k_get_device(self, dev, *_):
        return dev

    def k___list_add_valid(self, *_):
        return 1

    # Hardware
    def k_spi_sync(self, spi, msg, *_):
        assert spi == self.spi
        head = self.u64(msg)
        assert self.u64(head) == msg
        xfer = head - 0x50
        tx, rx = self.u64(xfer), self.u64(xfer + 8)
        size = self.i32(xfer + 16)
        bits, delay, speed = struct.unpack(
            "<BHI", self.uc.mem_read(xfer + 0x49, 7))
        data = bytes(self.uc.mem_read(tx, size))
        bad = self._fail()
        self.trace.append(("spi", data.hex(), bits, delay, speed, bad))
        if bad:
            return -5
        ident = b"\0\0"
        first = self.chip in (0x9362, 0x9371, 0x9391)
        if data[2:4] == (b"\x9a\x8b" if first else b"\x85\xc0"):
            ident = self.chip.to_bytes(2, "big")
        self.uc.mem_write(rx, (b"\0" * 6 + ident)[:size])
        return 0

    def k_pinctrl_select_state(self, _pinctrl, state, *_):
        self.trace.append(("pin", self.text(state)))

    def _wait(self, us):
        self.trace.append(("jeda us", us))

    def k___udelay(self, us, *_):
        self._wait(us)

    def k_usleep_range(self, low, *_):
        self._wait(low)

    def k___delay(self, cycles, *_):
        self._wait(round(cycles * 1e6 / LPJ / HZ))

    def k_gpio_to_desc(self, *_):
        return 1

    def k_gpiod_get_raw_value_cansleep(self, *_):
        return 0

    def k_regulator_enable(self, *_):
        self.trace.append("daya nyala")

    def k_regulator_disable(self, *_):
        self.trace.append("daya mati")

    def k_mt_spi_enable_master_clk(self, spi, *_):
        self.trace.append(("clock nyala", spi == self.spi))

    def k_mt_spi_disable_master_clk(self, spi, *_):
        self.trace.append(("clock mati", spi == self.spi))

    def k_request_threaded_irq(self, irq, handler, thread, flags, *_):
        bad = self._fail()
        # Tanpa thread, IRQF_ONESHOT tidak berpengaruh
        self.trace.append(("minta irq", irq & 0xffff, flags & ~0x2000, thread,
                           bad))
        self.handler = handler
        return -16 if bad else 0

    def k_irq_set_irq_wake(self, irq, on, *_):
        bad = bool(on) and self._fail()
        self.trace.append(("irq bangun", irq & 0xffff, on & 1, bad))
        return -6 if bad else 0

    def k_free_irq(self, irq, *_):
        self.trace.append(("lepas irq", irq & 0xffff))

    def k_enable_irq(self, *_):
        if not self.in_irq:
            self.trace.append("irq nyala")

    def k_disable_irq_nosync(self, *_):
        if not self.in_irq:
            self.trace.append("irq mati")

    def k_fb_register_client(self, *_):
        self.trace.append("fb daftar")

    def k_fb_unregister_client(self, *_):
        self.trace.append("fb lepas")

    def k_blocking_notifier_chain_register(self, *_):
        self.trace.append("fb daftar")

    def k_blocking_notifier_chain_unregister(self, *_):
        self.trace.append("fb lepas")

    # Peristiwa
    def k_queue_work_on(self, _cpu, _wq, work, *_):
        if work != self.program.addr.get("ff_core_work"):
            self.trace.append("jadwalkan event")

    def k_kill_fasync(self, _queue, sig, band, *_):
        self.trace.append(("fasync", sig, band))

    def k_pm_wakeup_ws_event(self, ws, ms, hard, *_):
        self.trace.append(("wakelock", self.text(ws), ms, hard & 1))

    def k_kobject_uevent_env(self, kobj, action, envp, *_):
        self.trace.append(("uevent", kobj - self.misc_dev, action,
                           self.text(self.u64(envp)), self.u64(envp + 8)))

    def k_input_event(self, _dev, kind, code, value, *_):
        self.trace.append(("input", *(x & 0xffffffff
                                      for x in (kind, code, value))))

    # Memori
    def k___arch_copy_from_user(self, dst, src, size, *_):
        if self._fail():
            self.trace.append("salin gagal")
            return size
        self.uc.mem_write(dst, bytes(self.uc.mem_read(src, size)))
        return 0

    def k___arch_copy_to_user(self, dst, src, size, *_):
        if self._fail():
            self.trace.append("salin gagal")
            return size
        self.uc.mem_write(dst, bytes(self.uc.mem_read(src, size)))
        return 0

    def k___memset(self, dst, value, size, *_):
        self.uc.mem_write(dst, bytes([value & 0xff]) * size)
        return dst

    k_memset = k___memset

    def k___memcpy(self, dst, src, size, *_):
        self.uc.mem_write(dst, bytes(self.uc.mem_read(src, size)))
        return dst

    k_memcpy = k___memcpy

    def k_strlen(self, addr, *_):
        return len(self.text(addr))

    k___pi_strlen = k_strlen

    # Langkah uji
    def detect(self):
        if self.stock:
            buf = self.alloc(16)
            self.call("ftf_spi_transfer", buf)
            ident = int.from_bytes(self.uc.mem_read(buf + 6, 2), "big")
            return ident in (0x9362, 0x9371, 0x9391, 0x95a8)
        return self.call("tran_fp_detect", self.fp) == 0

    def irq(self):
        self.in_irq = True
        self.call(self.handler, IRQ, self.fp)
        self.in_irq = False
        if "jadwalkan event" in self.trace:
            if self.stock:
                self.call("ff_ctl_device_event", self.fp + 0x278)
            else:
                self.call("tran_fp_event_work", self.fp + self.work)

    def blank(self, event, value):
        data = self.alloc(8, struct.pack("<I", value))
        evdata = self.alloc(32, struct.pack("<QQ", 0, data))
        if self.stock:
            self.call("ftf_fb_notifier_callback", 0, event, evdata)
        else:
            self.call("tran_fp_fb_event", self.fp + self.nb, event, evdata)

    def ioctl(self, cmd, data=b""):
        self.uc.mem_write(self.user, bytes(256))
        self.uc.mem_write(self.user, data)
        ret = self.call("tran_fp_ioctl", self.filp, cmd, self.user)
        out = None
        if "salin gagal" in self.trace:
            return self.stock or ret == -14, out
        if cmd == VERSION:
            out = bytes(self.uc.mem_read(self.user, 32)).split(b"\0")[0]
        if cmd in (INIT, FREE):
            self.trace.sort(key=str)
        return ret < 0, out

    def subscribe(self):
        """Isi antrean fasync seperti setelah fcntl(FASYNC)."""
        self.put64(self.fp + (0x410 if self.stock else self.queue), 1)


def layout(program, kernel_out, wrapper, tmp):
    """Offset field milik port, dibaca dari kompiler."""
    text = (tmp / "port.c").read_text() + """
const int probe_offsets[] = {
	offsetof(struct tran_fp, event_work), offsetof(struct tran_fp, fb_nb),
	offsetof(struct tran_fp, fasync), offsetof(struct spi_device, irq),
};
"""
    path, obj = tmp / "off.c", tmp / "off.o"
    path.write_text(text)
    emu.build_object(kernel_out, path, obj, SOURCE[:-1] + "o", wrapper)
    port = emu.Port(str(obj))
    at = port.addr["probe_offsets"] - emu.PORT_BASE
    (Board.work, Board.nb, Board.queue,
     Board.irq_offset) = struct.unpack_from("<4i", port.blob, at)


def run(program, case):
    seed, chip, faults, steps = case
    board, out = Board(program, seed, chip, faults), []
    out.append(("tombol", sorted(board.caps), []))
    for name, *args in steps:
        board.trace = []
        out.append(((name, *args), getattr(board, name)(*args), board.trace))
    return out


def config(fasync):
    data = bytearray(0x58)
    data[0] = fasync
    data[0x50] = 3
    return bytes(data)


def scenarios(count):
    for chip in (0x9362, 0x9371, 0x9391, 0x95a8, 0x9363, 0x9390, 0, 0xffff):
        yield 1, chip, 0, [("detect",)]
    every = [("ioctl", x) for x in range(CLK_ON, PWR_OFF + 1)]
    every += [("ioctl", RESET), ("ioctl", VERSION), ("ioctl", VENDOR, b"x")]
    keys = [("ioctl", KEY, struct.pack("<Ii", c, v))
            for c, v in ((102, 1), (102, 0), (116, 5), (212, -1))]
    screen = [("blank", e, v) for e, v in ((9, 0), (9, 4), (16, 0), (1, 4))]
    irqs = [("ioctl", IRQ_ON), ("ioctl", IRQ_OFF), ("ioctl", IRQ_OFF),
            ("ioctl", IRQ_ON), ("irq",)]
    sync = [("ioctl", CONFIG, config(x)) for x in (0, 1)]
    # Urutan HAL dari log stock
    yield 1, 0x9391, 0, [
        ("detect",), sync[0], ("ioctl", INIT), ("ioctl", VERSION),
        ("ioctl", CLK_ON), ("ioctl", CLK_OFF), ("ioctl", IRQ_OFF),
        ("ioctl", PWR_ON), ("ioctl", RESET), ("ioctl", IRQ_ON), ("irq",),
        *screen, *keys, ("ioctl", CLK_ON), ("ioctl", INIT), ("ioctl", FREE)]
    yield 1, 0x9391, 0, [sync[1], ("ioctl", INIT), ("subscribe",), ("irq",),
                         ("ioctl", FREE), ("ioctl", FREE)]
    rand = random.Random(666)
    for seed in range(count):
        faults = rand.choice((0, 0, .2, .5))
        steps = [("detect",)]
        steps += rand.choices(every + screen + keys + sync[:1], k=5)
        if not faults:
            steps += [sync[0], ("ioctl", INIT)]
            steps += rand.choices(every + screen + keys + irqs + sync[:1],
                                  k=25)
            steps += [("ioctl", FREE)]
        else:
            steps += [("ioctl", INIT)] * 3
        yield seed, rand.choice((0x9391, 0x95a8, 0)), faults, steps


def compare(stock, port, cases):
    total = 0
    for case in cases:
        for want, got in zip(run(stock, case), run(port, case)):
            total += 1 + len(want[2])
            if want != got:
                return f"{case[:3]}\n  stock {want}\n  port  {got}", total
    return None, total


def reinit(port):
    """Port harus tetap bekerja setelah HAL melepas dan membuka lagi."""
    board = Board(port, 1, 0x9391, 0)
    first, second = [], []
    for trace in (first, second):
        board.trace = trace
        if board.ioctl(INIT)[0]:
            return False
        board.trace = []
        board.ioctl(FREE)
    return ("minta irq", IRQ, 1, 0, False) in second and "fb daftar" in second


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("kernel", type=Path)
    parser.add_argument("kernel_out", help="direktori output kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    args = parser.parse_args()
    wrapper = args.wrapper.split()
    stock = emu.Stock(
        args.image, args.symbols,
        r"^(tran_fp_|tran_register_base_ops|ff_ctl_|ftf_|"
        r"focaltech_customize|tran_get_fp)")
    text = (args.kernel / SOURCE).read_text()
    for name in EXPOSE:
        if f"static {name}(" not in text:
            sys.exit(f"fungsi '{name}' tidak ada di source")
        text = text.replace(f"static {name}(", f"noinline {name}(")
    cases = list(scenarios(200))
    bad = 0
    with tempfile.TemporaryDirectory(dir=args.kernel_out) as tmp:
        tmp = Path(tmp)

        def port(name, content):
            path, obj = tmp / f"{name}.c", tmp / f"{name}.o"
            path.write_text(content)
            emu.build_object(args.kernel_out, path, obj, SOURCE[:-1] + "o",
                             wrapper)
            return emu.Port(str(obj))

        ours = port("port", text)
        layout(ours, args.kernel_out, wrapper, tmp)
        found, events = compare(stock, ours, cases)
        print(f"Skenario sama dengan stock: "
              f"{'TIDAK, ' + found if found else len(cases)} "
              f"({events} kejadian)", flush=True)
        if found:
            return 1
        again = reinit(ours)
        print(f"INIT lagi setelah FREE: {'LULUS' if again else 'GAGAL'}")
        bad += not again
        for i, (name, (old, new)) in enumerate(MUTANTS.items()):
            if text.count(old) != 1:
                sys.exit(f"mutasi '{name}' tidak cocok dengan source")
            mutant = port(f"m{i}", text.replace(old, new))
            try:
                found, _ = compare(stock, mutant, cases)
            except ProbeFailed:
                found = "probe gagal"
            print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}",
                  flush=True)
            bad += not found
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
