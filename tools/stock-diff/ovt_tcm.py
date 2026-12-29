#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan driver sentuh Omnivision TCM dengan kernel stock.

Kedua driver berjalan dengan chip sentuh tiruan yang meminta firmware lewat
SPI, lalu melaporkan sentuhan sesuai format yang diatur driver. Thread IRQ,
workqueue, mutex dan waktu ikut ditiru. Yang dibandingkan adalah isi SPI,
pin, IRQ, event input, sysfs dan waktunya.
"""
import argparse
import binascii
import random
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from unicorn import UcError
from unicorn.arm64_const import (UC_ARM64_REG_CP_REG, UC_ARM64_REG_LR,
                                 UC_ARM64_REG_PC, UC_ARM64_REG_SP,
                                 UC_ARM64_REG_X0)

import emu

SOURCES = ["spi", "core", "touch", "gesture", "zeroflash", "device",
           "reflash", "recovery", "diagnostics"]
MODULES = ["device", "reflash", "recovery", "diag", "zeroflash"]
# Alamat driver ini di image stock, tanpa uji pabrik.
STOCK_CODE = [(0xffffff8008c46e3c, 0xffffff8008c5aff0),
              (0xffffff8008c5d8c8, 0xffffff8008c61430)]
HEAP = 0xffffff8060000000
HEAP_SIZE = 0x2000000
STACKS = 0xffffff8070000000
STACK_SIZE = 0x8000
HZ = 250
MASK = emu.MASK

PIN_RESET, PIN_IRQ, PIN_CS, PIN_CLK = 0, 1, 3, 4
KEY_F13 = 183

# Node omnivision@0 dari DTBO stock.
DT = {"omnivision,block-delay-us": 0, "omnivision,byte-delay-us": 0,
      "omnivision,irq-gpio": 14, "omnivision,irq-on-state": 0,
      "omnivision,power-delay-ms": 200, "omnivision,reset-active-ms": 20,
      "omnivision,reset-delay-ms": 200, "omnivision,reset-on-state": 0,
      "omnivision,spi-mode": 3, "omnivision,ubl-byte-delay-us": 20,
      "omnivision,ubl-max-freq": 8000000}

# struct spi_transfer, spi_device dan device pada config stock
XFER_LIST, XFER_SPEED, XFER_DELAY = 80, 76, 74
SPI_MASTER, SPI_SPEED, SPI_BITS, SPI_MODE, SPI_CDATA = 960, 968, 973, 974, 992
MASTER_FLAGS = 988
DEV_PDATA, DEV_DDATA, DEV_NODE = 176, 184, 760
SPI_DRIVER_MATCH = 72
PDEV_DEV, TASK_PID, WORK_FUNC = 16, 1456, 24


def s32(value):
    value &= 0xffffffff
    return value - (1 << 32) if value >> 31 else value


def image(areas, sensor):
    """Susun berkas firmware kecil dalam format hdl_firmware.img."""
    names = [sensor, b"APP_CONFIG", b"DISPLAY"]
    out = bytearray(struct.pack("<II", 0x4818472b, len(areas)))
    offset = len(out) + 4 * len(areas)
    body = b""
    for name, data in zip(names, areas):
        out += struct.pack("<I", offset + len(body))
        body += struct.pack("<I16s4xIII", 0x7c05e516, name, 0x100,
                            len(data), binascii.crc32(data)) + data
    return bytes(out + body)


def sample_image(sensor=b"ROMBOOT_APP_CODE", seed=1):
    rng = random.Random(seed)
    return image([rng.randbytes(4096), rng.randbytes(600),
                  rng.randbytes(300)], sensor)


class Chip:
    """Chip sentuh TCM: bootloader ROM atau F35, lalu firmware."""

    BITS_ONLY = {0x04}  # kode tanpa argumen

    def __init__(self, dead_boots=0, silent=(), status=0x16, rom=True):
        self.rom = rom
        self.dead_boots = dead_boots
        self.silent = dict(silent)
        self.status = status
        self.firmware = None
        self.reset()

    def reset(self):
        self.mode = "f35"
        self.config = b""
        if self.dead_boots:
            self.dead_boots -= 1
            self.mode = "dead"
        self.queue, self.tail, self.partial = [], None, None
        self.need = self.status
        self.loaded = None
        if self.rom and self.mode == "f35":
            self.mode = "rom"
            self.send(0x10, self.identity())

    def off(self):
        self.mode = "off"
        self.queue, self.tail = [], None

    @property
    def irq_low(self):
        return self.mode == "f35" or bool(self.queue) or self.tail is not None

    # Bootloader memakai alamat register RMI.
    REGS = {0xee: b"\x35", 0xe9: bytes([0x20, 0x30, 0x40, 0x50, 0, 0x35]),
            0x20: b"\x80\x00\x03", 0x50: b"\x0b"}

    def rmi(self, tx):
        addr = (tx[0] & 0x7f) << 8 | tx[1]
        size = len(tx) - 2
        if tx[0] & 0x80:
            data = self.REGS.get(addr, b"") if self.mode == "f35" else b""
            return b"\0\0" + data[:size].ljust(size, b"\0")
        if addr == 0x40 + 22 and self.mode == "f35":
            self.start(tx[2:])
        return b"\0" * len(tx)

    def start(self, firmware):
        self.firmware = firmware
        self.mode = "app"
        self.send(0x10, self.identity())
        self.send(0x1b, struct.pack("<H", self.need))

    def identity(self):
        mode = 4 if self.mode == "rom" else 2
        return struct.pack("<BB16sIH", 1, mode, b"TD4375", 1234567, 256)

    def app_info(self):
        return struct.pack("<8H16s8H", 1, 0, 500, 60, 0, 600, 128, 200,
                           bytes(range(16)), 1079, 2407, 10, 0, 16, 36, 0, 0)

    def send(self, code, payload=b""):
        self.queue.append((code, payload))

    def read(self, size):
        if self.tail is not None:
            data, self.tail = self.tail[:size - 2], self.tail[size - 2:]
            self.tail = self.tail if self.tail else None
            return (b"\xa5\x03" + data).ljust(size, b"\xff")
        code, payload = self.queue.pop(0) if self.queue else (0, b"")
        data = struct.pack("<BBH", 0xa5, code, len(payload)) + payload
        # Driver mengisi sendiri byte penutup yang tersisa satu.
        if len(data) > size:
            self.tail = data[size:] + b"\x5a"
        return (data + b"\x5a")[:size].ljust(size, b"\xff")

    def command(self, code, payload):
        if self.silent.get(code):
            self.silent[code] -= 1
            return
        if code == 0x02:
            self.send(1, self.identity())
        elif code == 0x20:
            self.send(1, self.app_info())
        elif code == 0x23:
            self.send(1, b"\x01\x00")
        elif code == 0x26:
            self.config = payload
            self.send(1)
        elif code == 0x25:
            self.send(1, self.config)
        elif code == 0x30:
            # Byte kedua: 1 = aplikasi, 2 = display
            self.need &= ~{1: 0x04, 2: 0x02}.get(payload[1], 0)
            self.send(1, struct.pack("<H", self.need))
        elif code == 0x04:
            self.reset()
        elif code == 0x40:
            self.send(1, bytes([1, 0, 0x75, 0x43, 8, 0, 1, 0, 0, 0]))
        elif code == 0x45 and self.mode == "rom":
            self.loaded = payload
            self.send(1)
        elif code == 0x42 and self.mode == "rom" and self.loaded:
            self.start(self.loaded)
        else:
            self.send(1)

    def transfer(self, tx, size):
        if self.mode in ("off", "dead"):
            return b"\0" * size
        if self.mode == "f35":
            return self.rmi(tx)
        if all(b == 0xff for b in tx):
            return self.read(size)
        if tx[0] == 1:
            self.partial[1] += tx[1:]
        else:
            self.partial = [tx[0], bytes(tx[1:])]
        code, data = self.partial
        if code == 0x45:
            # Panjang 16 bit tidak cukup; byte pertama isi memuat sisanya.
            size = struct.unpack_from("<H", data)[0] | data[2] << 16
            if len(data) - 2 != size:
                raise emu.Unhandled("panjang firmware ROM salah")
        if len(data) - 2 >= struct.unpack_from("<H", data)[0]:
            self.command(code, data[2:])
        return b"\0" * size

    def touch(self, points, gesture=0):
        """Susun laporan dengan format yang diminta driver."""
        out, bits = 0, 0
        cfg, i = self.config, 0
        start, todo = 0, list(points)

        def add(value, width):
            nonlocal out, bits
            out |= (value & ((1 << width) - 1)) << bits
            bits += width

        while i < len(cfg):
            code = cfg[i]
            i += 1
            if code == 0:
                break
            if code == 1:
                start = i
                if not todo:
                    i = cfg.index(3, i) + 1
            elif code == 3:
                todo.pop(0)
                if todo:
                    i = start
            else:
                width = cfg[i]
                i += 1
                finger = todo[0] if todo else ()
                field = {6: 0, 7: 1, 8: 2, 9: 3, 11: 4, 12: 5}
                value = gesture if code not in field else finger[field[code]]
                add(value, width)
        self.send(0x11, out.to_bytes((bits + 7) // 8, "little"))


class Thread:
    def __init__(self, name, stack, task):
        self.name, self.stack, self.task = name, stack, task
        self.context = None
        self.ready = None
        self.until = None
        self.done = False
        self.result = None
        self.mark = 0


class Phone(emu.Kernel):
    """Kernel tiruan dengan thread, waktu, IRQ dan bus SPI."""

    EXTERN = ("tpd", "tpd_load_status", "touch_of_match",
              "tran_gesture_fun_enable", "jiffies", "delayed_work_timer_fn")
    IGNORED = emu.Kernel.IGNORED | {
        "__cfi_slowpath",
        "__check_object_size", "of_node_put", "init_timer_key",
        "device_init_wakeup", "full_product_device_info", "pm_relax",
        "pm_stay_awake", "input_set_capability", "tpd_get_dts_info",
        "cdev_init", "cdev_add", "cdev_del", "alloc_chrdev_region",
        "register_chrdev_region", "unregister_chrdev_region",
        "device_destroy", "class_destroy", "finish_wait", "gpiod_free",
        "gpiod_set_debounce", "init_wait_entry", "__init_waitqueue_head",
        "gpio_to_desc", "blocking_notifier_chain_unregister",
        "platform_device_put", "__module_get", "module_put", "might_sleep",
        "___might_sleep"}
    IGNORED -= {"mutex_lock", "mutex_unlock", "__mutex_init", "kfree",
                "_dev_err"}

    def __init__(self, program, chip, firmware, panel):
        super().__init__(program)
        self.uc.mem_map(HEAP, HEAP_SIZE)
        self.uc.mem_map(STACKS, 0x400000)
        self.heap = HEAP
        self.chip, self.firmware, self.panel = chip, firmware, panel
        self.now = 0
        self.trace, self.log = [], []
        self.threads, self.free_stacks = [], list(range(60))
        self.current = None
        self.pid = 100
        self.block = None
        self.mutex, self.sizes, self.works = {}, {}, []
        self.running = {}
        self.wakes = 0
        self.irq = None
        self.irq_thread = None
        self.irq_runs = 0
        self.kobj, self.files, self.procs, self.text_out = {}, {}, {}, None
        self.drivers, self.wake_depth = {}, 0
        self.slowpath = 0
        self.input = self.alloc(4096)
        tpd = self.alloc(256)
        self.put64(tpd + 24, self.input)
        self.put64(program.shared["tpd"], tpd)
        self.gesture_flag = program.shared["tran_gesture_fun_enable"]

    # Penjadwal
    def _new(self, name, func, args):
        slot = self.free_stacks.pop(0)
        task = self.alloc(4096)
        self.pid += 1
        self.put64(task + 8, MASK)
        self.uc.mem_write(task + TASK_PID, struct.pack("<i", self.pid))
        thread = Thread(name, slot, task)
        self._regs(thread, func, args)
        self.threads.append(thread)
        return thread

    def _regs(self, thread, func, args):
        uc = self.uc
        uc.reg_write(UC_ARM64_REG_SP,
                     STACKS + (thread.stack + 1) * STACK_SIZE - 0x100)
        uc.reg_write(UC_ARM64_REG_LR, emu.STOP)
        uc.reg_write(UC_ARM64_REG_PC, func)
        for i in range(8):
            uc.reg_write(UC_ARM64_REG_X0 + i,
                         (args[i] if i < len(args) else 0) & MASK)
        thread.context = uc.context_save()

    def _set_task(self, task):
        # SP_EL0 menunjuk task yang sedang berjalan.
        self.uc.reg_write(UC_ARM64_REG_CP_REG, (4, 1, 3, 0, 0, task))

    def _spawn_ready(self):
        irq = self.irq
        if (irq and not irq["off"] and self.chip.irq_low
                and not self.irq_thread):
            self.irq_runs += 1
            if self.irq_runs > 40:
                raise emu.Unhandled("terus mencoba mengunduh firmware")
            self.irq_thread = self._new("irq", irq["fn"],
                                        (irq["nr"], irq["dev"]))
        for item in list(self.works):
            queue, work = item
            if queue in self.running:
                continue
            self.works.remove(item)
            func = self.u64(work + WORK_FUNC)
            self.running[queue] = (work, self._new("work", func, (work,)))

    def _finish(self, thread):
        self.threads.remove(thread)
        self.free_stacks.insert(0, thread.stack)
        if thread is self.irq_thread:
            self.irq_thread = None
        for queue, (_, owner) in list(self.running.items()):
            if owner is thread:
                del self.running[queue]
        if thread in self.mutex.values():
            raise emu.Unhandled(f"{thread.name} selesai dengan mutex")

    def _resume(self, thread):
        uc = self.uc
        uc.context_restore(thread.context)
        if thread.ready:
            value = thread.ready_value(thread)
            thread.ready = thread.until = None
            uc.reg_write(UC_ARM64_REG_X0, value & MASK)
        self._set_task(thread.task)
        self.current, self.block, self.failure = thread, None, None
        self.steps = 0
        try:
            uc.emu_start(uc.reg_read(UC_ARM64_REG_PC), 0)
        except UcError as err:
            pc = uc.reg_read(UC_ARM64_REG_PC)
            raise RuntimeError(f"{thread.name} gagal di {pc:#x}: {err}"
                               ) from err
        if self.failure:
            raise self.failure
        if self.block:
            thread.ready, thread.until, thread.ready_value = self.block
            thread.context = uc.context_save()
        else:
            thread.done = True
            thread.result = uc.reg_read(UC_ARM64_REG_X0)
            self._finish(thread)

    def _runnable(self, thread):
        return thread.ready is None or thread.ready()

    def pump(self, main=None):
        """Jalankan semua thread sampai main selesai dan sistem diam."""
        while True:
            self._spawn_ready()
            order = ([self.irq_thread] if self.irq_thread else []) + [
                t for t in self.threads if t is not self.irq_thread]
            for thread in order:
                if self._runnable(thread):
                    self._resume(thread)
                    break
            else:
                waits = [t.until for t in self.threads
                         if t.until is not None]
                if waits:
                    self.now = max(self.now, min(waits))
                    for t in self.threads:
                        if t.until is not None and t.until <= self.now:
                            t.ready = lambda: True
                elif self.threads:
                    names = ", ".join(t.name for t in self.threads)
                    raise emu.Unhandled(f"deadlock: {names}")
                else:
                    return

    def call(self, addr, *args):
        if isinstance(addr, str):
            addr = self.program.addr[addr]
        if not addr:
            raise ValueError("callback kosong")
        thread = self._new("main", addr, args)
        self.irq_runs = 0
        self.pump(thread)
        return s32(thread.result)

    def wait(self, ready, delay=None, value=lambda thread: 0):
        """Tahan thread ini sampai ready() atau delay mikrodetik lewat."""
        until = None if delay is None else self.now + delay
        self.block = (ready, until, value)
        return 0

    def _step(self, uc, pc, size, user):
        super()._step(uc, pc, size, user)
        if self.block and not self.failure:
            uc.emu_stop()

    def _call_stub(self, name, pc, args):
        name = {"__pi_strcmp": "strcmp", "__pi_strncmp": "strncmp",
                "__pi_strlen": "strlen", "__memcpy": "memcpy",
                "__memset": "memset", "__pi_memcpy": "memcpy",
                "__pi_memset": "memset", "cancel_work_sync": "_cancel",
                "__cancel_work_timer": "_cancel",
                "cancel_delayed_work_sync": "_cancel",
                "_request_firmware": "request_firmware",
                "__wake_up_common_lock": "__wake_up"}.get(name, name)
        return super()._call_stub(name, pc, args)

    def event(self, *what):
        self.trace.append((self.now, *what))

    # Memori
    def alloc(self, size, data=b""):
        addr = super().alloc(size, data)
        self.sizes[addr] = size
        return addr

    def raw(self, addr, size):
        return bytes(self.uc.mem_read(addr, size))

    def u32(self, addr):
        return struct.unpack("<I", self.raw(addr, 4))[0]

    def put32(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<I", value & 0xffffffff))

    def text(self, addr):
        out = b""
        while b"\0" not in out:
            out += self.raw(addr + len(out), 32)
        return out.split(b"\0")[0].decode("latin1")

    def k_kmem_cache_alloc_trace(self, _cache, _flags, size, *_):
        return self.alloc(size)

    def k___kmalloc(self, size, *_):
        # Byte sampah membuat pemakaian memori tanpa isi terlihat.
        return self.alloc(size, b"" if _[0] & 0x8000 else b"\xe7" * size)

    def k_kmalloc_order_trace(self, size, *_):
        return self.alloc(size)

    def k_devm_kmalloc(self, _dev, size, *_):
        return self.alloc(size)

    def k_kfree(self, addr, *_):
        if not addr:
            return
        size = self.sizes.pop(addr, None)
        if size is None:
            raise emu.Unhandled(f"kfree salah alamat {addr:#x}")
        self.uc.mem_write(addr, b"\x6b" * size)

    def k_memcpy(self, dst, src, size, *_):
        if size:
            self.uc.mem_write(dst, self.raw(src, size))
        return dst

    def k_memset(self, dst, value, size, *_):
        if size:
            self.uc.mem_write(dst, bytes([value & 255]) * size)
        return dst

    def k___arch_copy_from_user(self, dst, src, size, *_):
        self.k_memcpy(dst, src, size)
        return 0

    k___arch_copy_to_user = k___arch_copy_from_user

    def k___list_add_valid(self, *_):
        return 1

    k___list_del_entry_valid = k___list_add_valid

    def k___ll_sc_atomic64_or(self, bits, addr, *_):
        self.put64(addr, self.u64(addr) | bits)

    def k___ll_sc_atomic64_andnot(self, bits, addr, *_):
        self.put64(addr, self.u64(addr) & ~bits)

    # Teks
    def k_strcmp(self, a, b, *_):
        a, b = self.text(a), self.text(b)
        return (a > b) - (a < b)

    def k_strncmp(self, a, b, size, *_):
        a, b = self.text(a)[:size], self.text(b)[:size]
        return (a > b) - (a < b)

    def k_strlen(self, a, *_):
        return len(self.text(a))

    def k_strlcpy(self, dst, src, size, *_):
        text = self.text(src).encode("latin1")
        self.uc.mem_write(dst, text[:size - 1] + b"\0")
        return len(text)

    def k_strncpy(self, dst, src, size, *_):
        text = self.text(src).encode("latin1")[:size]
        self.uc.mem_write(dst, text.ljust(size, b"\0"))
        return dst

    def k_simple_strtoul(self, text, _end, base, *_):
        return int(self.text(text), base)

    def k_kstrtou8(self, text, base, out, *_):
        try:
            value = int(self.text(text), base)
        except ValueError:
            return -22
        self.uc.mem_write(out, bytes([value]))

    def k_crc32_le(self, crc, data, size, *_):
        # Python membalik nilai awal dan akhir.
        value = binascii.crc32(self.raw(data, size),
                               (crc & 0xffffffff) ^ 0xffffffff)
        return value ^ 0xffffffff

    def varargs(self, first):
        for i in range(first, 8):
            yield self.uc.reg_read(UC_ARM64_REG_X0 + i)
        sp = self.uc.reg_read(UC_ARM64_REG_SP)
        while True:
            yield self.u64(sp)
            sp += 8

    def format(self, fmt, values):
        out, i = "", 0
        while i < len(fmt):
            if fmt[i] != "%":
                out += fmt[i]
                i += 1
                continue
            j = i + 1
            while fmt[j] in "0123456789l":
                j += 1
            flags, kind = fmt[i + 1:j].replace("l", ""), fmt[j]
            i = j + 1
            if kind == "%":
                out += "%"
                continue
            value = next(values)
            if kind == "s":
                out += self.text(value)
            elif kind == "c":
                out += chr(value & 255)
            elif kind in "di":
                out += f"%{flags}d" % s32(value)
            else:
                out += f"%{flags}{kind}" % (value & 0xffffffff)
        return out

    def k_snprintf(self, dst, _size, fmt, *_):
        text = self.format(self.text(fmt), self.varargs(3))
        self.uc.mem_write(dst, text.encode("latin1") + b"\0")
        return len(text)

    def k_sprintf(self, dst, fmt, *_):
        text = self.format(self.text(fmt), self.varargs(2))
        self.uc.mem_write(dst, text.encode("latin1") + b"\0")
        return len(text)

    def k_seq_printf(self, _m, fmt, *_):
        self.text_out += self.format(self.text(fmt), self.varargs(2))

    def k_sscanf(self, buf, fmt, out, *_):
        assert self.text(fmt) == "%u"
        self.put32(out, int(self.text(buf)))
        return 1

    def k_simple_read_from_buffer(self, to, count, ppos, src, size, *_):
        pos = self.u64(ppos)
        count = max(0, min(count, size - pos))
        self.k_memcpy(to, src + pos, count)
        self.put64(ppos, pos + count)
        return count

    def k__dev_err(self, _dev, fmt, *_):
        text = self.format(self.text(fmt), self.varargs(2)).strip()
        self.log.append((self.now, self.current.name, text))

    k__dev_info = k__dev_notice = k__dev_warn = k__dev_err

    # Kunci dan tunggu
    def k___mutex_init(self, lock, *_):
        self.mutex.pop(lock, None)

    def k_mutex_lock(self, lock, *_):
        me = self.current
        if lock not in self.mutex:
            self.mutex[lock] = me
            return 0
        if self.mutex[lock] is me:
            raise emu.Unhandled(f"{me.name} mengunci mutex dua kali")

        def take(thread):
            self.mutex[lock] = thread
            return 0
        return self.wait(lambda: lock not in self.mutex, value=take)

    def k_mutex_unlock(self, lock, *_):
        if self.mutex.pop(lock, None) is not self.current:
            raise emu.Unhandled("mutex dilepas bukan oleh pemiliknya")

    def k_complete(self, done, *_):
        self.put32(done, self.u32(done) + 1)

    def k_wait_for_completion_timeout(self, done, jiffies, *_):
        def take(_thread):
            count = self.u32(done)
            if count:
                self.put32(done, count - 1)
            return 1 if count else 0
        return self.wait(lambda: self.u32(done) > 0,
                         (jiffies & 0xffffffff) * 1000000 // HZ, take)

    def k___msecs_to_jiffies(self, ms, *_):
        return -(-(ms & 0xffffffff) * HZ // 1000)

    def k_prepare_to_wait_event(self, *_):
        self.current.mark = self.wakes

    def k___wake_up(self, *_):
        self.wakes += 1

    def k_schedule_timeout(self, jiffies, *_):
        me, delay = self.current, jiffies * 1000000 // HZ
        end = self.now + delay
        return self.wait(lambda: self.wakes != me.mark, delay,
                         lambda t: max(0, (end - self.now) * HZ // 1000000))

    def k_msleep(self, ms, *_):
        return self.wait(lambda: False, 1000 * (ms & 0xffffffff))

    def k_usleep_range(self, low, _high, *_):
        return self.wait(lambda: False, low)

    def k___const_udelay(self, loops, *_):
        self.now += round((loops & MASK) / 0x10c7)

    def k___delay(self, cycles, *_):
        self.now += round(cycles / 13)

    # Workqueue
    def k___alloc_workqueue_key(self, *_):
        return self.alloc(64)

    def k_queue_work_on(self, _cpu, queue, work, *_):
        if (queue, work) in self.works:
            return 0
        self.works.append((queue, work))
        return 1

    def _busy(self, queue=None, work=None):
        return any(q == queue or w == work for q, w in self.works) or any(
            q == queue or w == work for q, (w, _) in self.running.items())

    def k_flush_workqueue(self, queue, *_):
        return self.wait(lambda: not self._busy(queue=queue))

    k_destroy_workqueue = k_flush_workqueue

    def k__cancel(self, work, *_):
        self.works = [x for x in self.works if x[1] != work]
        return self.wait(lambda: not self._busy(work=work))

    def k_cancel_delayed_work(self, *_):
        return 0

    # Driver, device tree dan firmware
    def k___spi_register_driver(self, _owner, driver, *_):
        spi, master = self.alloc(2048), self.alloc(2048)
        self.spi = spi
        self.put64(spi + SPI_MASTER, master)
        self.put64(spi + DEV_NODE, self.alloc(16))
        self.put32(spi + SPI_SPEED, 8000000)
        match = self.u64(driver + SPI_DRIVER_MATCH)
        assert self.text(match + 64) == "mediatek,cap_touch_2"
        self.drivers["spi"] = driver
        return 0

    def k___platform_driver_register(self, driver, *_):
        self.drivers["platform"] = driver
        return 0

    def k_tpd_driver_add(self, driver, *_):
        self.drivers["tpd"] = driver
        return 0

    def k_platform_device_alloc(self, name, *_):
        assert self.text(name) == "omnivision_tcm"
        self.pdev = self.alloc(2048)
        return self.pdev

    def k_platform_device_add(self, pdev, *_):
        assert self.u64(pdev + PDEV_DEV) == self.spi
        return 0

    def k_spi_setup(self, spi, *_):
        config = self.u64(spi + SPI_CDATA)
        self.event("spi_setup", self.raw(spi + SPI_BITS, 1).hex(),
                   self.raw(spi + SPI_MODE, 2).hex(),
                   self.raw(config, 16).hex())
        return 0

    def k_of_find_property(self, _np, name, *_):
        if self.text(name) not in DT:
            return 0
        prop = self.alloc(32)
        self.put32(prop + 8, 4)
        return prop

    def k_of_property_read_variable_u32_array(self, _np, name, out, *_):
        if self.text(name) not in DT:
            return -22
        self.put32(out, DT[self.text(name)])
        return 0

    def k_of_property_read_string(self, *_):
        return -22

    def k_of_get_named_gpio_flags(self, _np, name, *_):
        return DT[self.text(name)]

    def k_of_find_matching_node_and_match(self, *_):
        return self.alloc(16)

    def k_irq_of_parse_and_map(self, *_):
        return 77

    def k_gpiod_to_irq(self, *_):
        return 77

    def k_mtkfb_find_lcm_driver(self, *_):
        return self.alloc(64, self.panel.encode() + b"\0")

    def k_request_firmware(self, out, name, *_):
        self.event("firmware", self.text(name))
        if not self.firmware:
            return -2
        fw = self.alloc(64)
        self.put64(fw, len(self.firmware))
        self.put64(fw + 8, self.alloc(len(self.firmware), self.firmware))
        self.put64(out, fw)
        return 0

    def k_release_firmware(self, fw, *_):
        if fw:
            self.k_kfree(self.u64(fw + 8))
            self.k_kfree(fw)

    # Pin dan IRQ
    def k_tpd_gpio_output(self, pin, level, *_):
        pin, level = pin & 0xffffffff, level & 0xffffffff
        self.event("pin", pin, level)
        if pin == PIN_RESET:
            self.chip.off() if not level else self.chip.reset()

    def k_tpd_gpio_as_int(self, pin, *_):
        self.event("pin_int", pin & 0xffffffff)

    def k_request_threaded_irq(self, nr, hard, fn, flags, _name, dev):
        assert not self.irq and not hard
        self.event("request_irq", nr & 0xffffffff, flags)
        self.irq = {"nr": nr, "fn": fn, "dev": dev & MASK, "off": 0}
        # Argumen keenam ada di x5.
        return 0

    def k_free_irq(self, *_):
        assert self.irq, "IRQ dilepas dua kali"
        self.event("free_irq")
        self.irq = None
        return self.wait(lambda: not self.irq_thread)

    def k_disable_irq_nosync(self, *_):
        self.event("disable_irq")
        self.irq["off"] += 1

    def k_disable_irq(self, *_):
        self.k_disable_irq_nosync()
        return self.wait(lambda: not self.irq_thread)

    def k_enable_irq(self, *_):
        self.event("enable_irq")
        self.irq["off"] -= 1
        assert self.irq["off"] >= 0

    def k_irq_set_irq_wake(self, _nr, on, *_):
        self.wake_depth += 1 if on & 1 else -1
        assert self.wake_depth in (0, 1)
        self.event("irq_wake", on & 1)
        return 0

    def k_wakeup_source_register(self, *_):
        return self.alloc(64)

    def k_wakeup_source_unregister(self, *_):
        return 0

    def k_pm_wakeup_ws_event(self, _ws, ms, *_):
        self.event("wakeup", ms & 0xffffffff)

    # SPI
    def k_spi_sync(self, spi, msg, *_):
        parts, total = [], b""
        node = self.u64(msg)
        while node != msg:
            xfer = node - XFER_LIST
            tx, rx = self.u64(xfer), self.u64(xfer + 8)
            size = self.u32(xfer + 16)
            parts.append((size, rx, self.u32(xfer + XFER_SPEED),
                          struct.unpack("<H", self.raw(
                              xfer + XFER_DELAY, 2))[0]))
            total += self.raw(tx, size)
            node = self.u64(node)
        reply = self.chip.transfer(total, len(total))
        pos, shape = 0, []
        for size, rx, speed, delay in parts:
            if rx:
                self.uc.mem_write(rx, reply[pos:pos + size])
            pos += size
            shape.append((size, bool(rx), speed, delay))
        mode = self.raw(spi + SPI_MODE, 2).hex()
        self.event("spi", mode, total.hex(), tuple(shape))
        return 0

    # Input
    def k_input_event(self, dev, kind, code, value, *_):
        assert dev == self.input
        self.event("input", kind & 0xffffffff, code & 0xffffffff, s32(value))

    def k_input_mt_report_slot_state(self, dev, tool, active, *_):
        assert dev == self.input
        self.event("slot", tool & 0xffffffff, active & 1)
        return 0

    def k_input_set_abs_params(self, dev, axis, low, high, *_):
        if dev == self.input:
            self.event("abs", axis & 0xffffffff, s32(low), s32(high))

    def k_input_mt_init_slots(self, dev, count, flags, *_):
        assert dev == self.input
        self.event("slots", count & 0xffffffff, flags & 0xffffffff)
        return 0

    def k_input_allocate_device(self, *_):
        return self.alloc(4096)

    # Sysfs dan proc
    def k_kobject_create_and_add(self, name, parent, *_):
        kobj = self.alloc(256)
        self.kobj[kobj] = self.kobj.get(parent, "") + "/" + self.text(name)
        return kobj

    def k_kobject_put(self, *_):
        return 0

    def k_sysfs_create_file_ns(self, kobj, attr, *_):
        path = self.kobj[kobj] + "/" + self.text(self.u64(attr))
        self.files[path] = attr, oct(self.u32(attr + 8) & 0o7777)
        return 0

    def k_sysfs_remove_file_ns(self, kobj, attr, *_):
        del self.files[self.kobj[kobj] + "/" + self.text(self.u64(attr))]

    k_sysfs_create_bin_file = k_sysfs_create_file_ns
    k_sysfs_remove_bin_file = k_sysfs_remove_file_ns

    def k___class_create(self, *_):
        return self.alloc(256)

    def k_device_create(self, *_):
        return self.alloc(1024)

    def k_proc_create(self, name, _mode, _parent, fops, *_):
        self.procs[self.text(name)] = ("fops", fops, 0)
        return self.alloc(16)

    def k_proc_create_data(self, name, mode, parent, fops, data, *_):
        self.k_proc_create(name, mode, parent, fops)
        self.procs[self.text(name)] = ("fops", fops, data)
        return self.alloc(16)

    def k_proc_create_single_data(self, name, _mode, _parent, show, *_):
        self.procs[self.text(name)] = ("show", show, 0)
        return self.alloc(16)

    def k_proc_remove(self, *_):
        return 0

    def k_PDE_DATA(self, inode, *_):
        return inode

    # Langkah uji
    def boot(self):
        init = self.program.addr
        for name in ["ovt_tcm"] + MODULES:
            if self.call(init[name + "_module_init"]):
                raise RuntimeError(f"init {name} gagal")
        driver = self.drivers["tpd"]
        assert self.call(self.u64(driver + 8)) == 0
        result = self.call(self.u64(self.drivers["spi"] + 8), self.spi)
        if result:
            return result
        return self.call(self.u64(self.drivers["platform"]), self.pdev)

    def step(self, kind, *args):
        driver = self.drivers.get("tpd")
        if kind == "boot":
            return self.boot()
        if kind == "touch":
            self.chip.touch(*args)
            return self.pump()
        if kind == "report":
            self.chip.send(*args)
            return self.pump()
        if kind == "suspend":
            self.call(self.u64(driver + 16), 0)
            return None
        if kind == "power":
            self.chip.reset() if args[0] else self.chip.off()
            return self.pump()
        if kind == "resume":
            self.call(self.u64(driver + 24), 0)
            return None
        if kind == "attr":
            table = self.u64(driver + 40)
            count = self.u32(driver + 48)
            out = []
            for i in range(count):
                attr = self.u64(table + 8 * i)
                out.append((self.text(self.u64(attr)),
                            self.show(attr)))
            return out
        if kind == "sysfs":
            size, text = self.show(self.files[args[0]][0])
            # Hasil port berasal dari versi 3.0.2, stock dari 3.0.
            return text.replace(b"3.0.2\n", b"3.0\n")
        if kind == "remove":
            return self.call(self.u64(self.drivers["platform"] + 8),
                             self.pdev)
        if kind == "store":
            text = args[1].encode()
            buf = self.alloc(64, text + b"\0")
            attr = self.files[args[0]][0]
            return self.call(self.u64(attr + 24), 0, attr, buf, len(text))
        if kind == "files":
            return sorted((k, v[1]) for k, v in self.files.items())
        if kind == "gesture_raw":
            return self.proc("gesture_function", args[0].encode()) >= 0
        if kind == "gesture":
            # Stock menyimpan gesture yang baru diatur, jadi buang isinya.
            good = self.proc("gesture_function", args[0].encode()) >= 0
            self.proc("gesture_function")
            return good, self.u32(self.gesture_flag)
        if kind == "gesture_read":
            return self.proc("gesture_function")
        if kind == "gesture_state":
            return self.proc("gesture_state")
        raise ValueError(kind)

    def show(self, attr):
        page = self.alloc(4096)
        size = self.call(self.u64(attr + 16), 0, attr, page)
        return size, self.raw(page, max(size, 0))

    def proc(self, name, data=None):
        kind, func, private = self.procs[name]
        if kind == "show":
            self.text_out = ""
            self.call(func, 0, 0)
            return len(self.text_out), self.text_out.encode("latin1")
        file, pos = self.alloc(512), self.alloc(8)
        self.put64(file + 32, private)
        buf = self.alloc(4096, data or b"")
        if data is not None:
            return self.call(self.u64(func + 24), file, buf, len(data), pos)
        size = self.call(self.u64(func + 16), file, buf, 4096, pos)
        return size, self.raw(buf, max(size, 0))


class Stock(emu.Stock):
    def __init__(self, image_path, symbols):
        super().__init__(image_path, symbols, r"^\0")
        for addr in self.names:
            if any(low <= addr < high for low, high in STOCK_CODE):
                self.own.add(addr)
                if self.names[addr]:
                    self.addr[self.names[addr]] = addr
        for name in MODULES + ["ovt_tcm"]:
            self.own.add(self.addr[name + "_module_init"])
        self.shared = self.addr


class Port(emu.Port):
    def __init__(self, obj, nm, ld):
        emu.Kernel.EXTERN_DATA |= set(Phone.EXTERN)
        super().__init__(obj, nm, ld)
        self.shared = self.addr


def run(program, firmware, steps, panel="panel-tm-td4375-vdo-120hz",
        messages=None, **chip):
    phone = Phone(program, Chip(**chip), firmware, panel)
    log = []
    for step in steps:
        phone.trace = []
        try:
            result = phone.step(*step)
        except (emu.Unhandled, RuntimeError) as err:
            log.append((step, f"GAGAL {err}", tuple(phone.trace)))
            break
        log.append((step, result, tuple(phone.trace)))
    if messages is not None:
        messages += phone.log
    return log


class Builder:
    """Kompilasi berkas driver sekali, lalu tautkan ulang untuk mutasi."""

    TARGET = "drivers/input/touchscreen/omnivision_tcm/omnivision_tcm_spi.o"

    def __init__(self, source, kernel_out, wrapper, nm, ld, tmp):
        self.source = Path(source).resolve()
        self.kernel_out, self.wrapper = kernel_out, wrapper
        self.nm, self.ld, self.tmp = nm, ld, Path(tmp)
        with ThreadPoolExecutor(4) as pool:
            self.objects = dict(zip(SOURCES, pool.map(
                lambda name: self.compile(name, self.path(name)), SOURCES)))

    def path(self, name):
        return self.source / f"omnivision_tcm_{name}.c"

    def compile(self, name, source, tag="port"):
        obj = self.tmp / f"{tag}-{name}.o"
        emu.build_object(self.kernel_out, source, obj, self.TARGET,
                         self.wrapper)
        return obj

    def link(self, tag="port", **changed):
        out = self.tmp / f"{tag}.o"
        parts = [str(x) for x in {**self.objects, **changed}.values()]
        subprocess.run([self.ld, "-r", "-o", out, *parts], check=True)
        return Port(str(out), self.nm, self.ld)

    def mutate(self, tag, name, old, new):
        text = self.path(name).read_text()
        if text.count(old) != 1:
            raise SystemExit(f"mutasi '{old}' ada {text.count(old)} kali")
        path = self.tmp / f"{tag}.c"
        path.write_text(text.replace(old, new))
        return self.link(tag, **{name: self.compile(name, path, tag)})


def finger(*points):
    return [(slot, 1, x, y, 5, 6) for slot, x, y in points]


SLEEP = [("suspend",), ("power", 0)]
WAKE = [("power", 1), ("resume",)]
TAP = [("touch", finger((0, 100, 200))), ("touch", [])]
PRESETS = ["cc1", "aa1", "ab1", "ba1", "bb1", "cc2", "aa2", "bb2", "al1",
           "al2", "w01", "o01", "v01", "e02", "^01", ">01", "zz1"]
NODES = ["no_doze", "disable_noise_mitigation", "inhibit_frequency_shift",
         "requested_frequency", "disable_hsync", "rezero_on_exit_deep_sleep",
         "charger_connected", "no_baseline_relaxation",
         "in_wakeup_gesture_mode", "stimulus_fingers",
         "grip_suppression_enabled", "enable_thick_glove", "enable_glove"]
CHECK = [("files",), ("attr",), ("sysfs", "/omnivision_tcm/info")]
GESTURES = [0x01, 0x05, 0x10, 0x41, 0x42, 0x44, 0x48, 0x63, 0x65, 0x6d,
            0x73, 0x77, 0x7a, 0x02, 0x33]


def all_gestures():
    steps = [("gesture", name) for name in PRESETS[:5] + ["al1"] + [
        letter + "01" for letter in "womeczsv"]]
    steps += [("gesture_state",), ("suspend",)]
    for code in GESTURES:
        steps += [("touch", [], code), ("gesture_read",)]
    return steps + [("resume",)] + TAP


def scenarios(seed, count, firmware):
    """Menghasilkan (nama, firmware, langkah, opsi chip)."""
    yield "normal", firmware, [("boot",)] + CHECK + TAP * 2 + (
        SLEEP + WAKE + TAP) * 2, {}
    yield "gesture", firmware, [("boot",)] + all_gestures(), {}
    yield "gesture mati lagi", firmware, [
        ("boot",), ("gesture", "cc1"), ("suspend",), ("resume",),
        ("gesture", "cc2")] + SLEEP + WAKE + TAP, {}
    yield "huruf tanpa al1", firmware, [
        ("boot",), ("gesture", "cc1"), ("gesture", "w01"), ("suspend",),
        ("touch", [], 0x77), ("gesture_read",), ("resume",)], {}
    path = "/omnivision_tcm/dynamic_config/"
    yield "konfigurasi dinamis", firmware, [("boot",)] + [
        step for name in NODES for step in (
            ("store", path + name, "1"), ("sysfs", path + name))], {}
    for status in (0x12, 0x14, 0x10):
        yield f"status {status:#x}", firmware, [("boot",)] + TAP, {
            "status": status}
    for boots in (1, 2, 3):
        yield f"chip diam {boots} kali", firmware, [("boot",)] + TAP, {
            "dead_boots": boots}
    yield "info aplikasi diam", firmware, [("boot",)] + TAP + SLEEP + WAKE + (
        TAP), {"silent": {0x20: 1}}
    yield "tanpa firmware", None, [("boot",)], {}
    broken = bytearray(firmware)
    broken[-1] ^= 1
    yield "firmware rusak", bytes(broken), [("boot",)], {}
    yield "reset lewat sysfs", firmware, [
        ("boot",), ("store", "/omnivision_tcm/reset", "1")] + TAP, {}
    for boots in (0, 1, 2, 3):
        yield f"bootloader F35, diam {boots} kali", sample_image(
            b"F35_APP_CODE"), [("boot",)] + TAP + SLEEP + WAKE + TAP, {
                "rom": False, "dead_boots": boots}
    yield "firmware untuk bootloader lain", firmware, [("boot",)], {
        "rom": False}
    yield "panel lain", firmware, [("boot",), ("attr",)], {"panel": "lain"}
    rng = random.Random(seed)
    for number in range(count):
        steps, awake = [("boot",)], True
        for _ in range(rng.randint(5, 25)):
            pick = rng.random()
            if pick < 0.5 and awake:
                slots = rng.sample(range(10), rng.randint(0, 10))
                steps.append(("touch", [
                    (n, rng.choice([1, 1, 1, 2, 0]), rng.randrange(1080),
                     rng.randrange(2408), rng.randrange(256),
                     rng.randrange(256)) for n in slots]))
            elif pick < 0.6 and awake:
                steps.append(("gesture", rng.choice(PRESETS)))
            elif pick < 0.65:
                steps.append(("report", 0x84, b"log firmware"))
            elif pick < 0.7:
                steps.append(("gesture_state",))
            elif pick < 0.8 and awake:
                steps.append(("store", path + rng.choice(NODES),
                              str(rng.randint(0, 1))))
            elif awake:
                steps.append(("suspend",))
                awake = False
            elif pick < 0.7:
                steps += [("touch", [], rng.choice(GESTURES)),
                          ("gesture_read",)]
            else:
                steps.append(("resume",))
                awake = True
        rom = number % 4 != 3
        yield f"acak {number}", (
            firmware if rom else sample_image(b"F35_APP_CODE")), steps, {
                "rom": rom}


DIFFERENCES = {
    "gesture_function dibaca setelah diatur": (
        "stock mengembalikan gesture yang baru diatur",
        [("boot",), ("gesture_raw", "aa1"), ("gesture_read",)]),
    "kode gesture di luar daftar": (
        "stock menerima kode yang tidak pernah dikirim chip",
        [("boot",), ("gesture_raw", "da1")]),
}

MUTANTS = {
    "lebar sentuhan": ("touch", "TOUCH_OBJECT_N_X_WIDTH;\n"
                       "\ttouch_hcd->out.buf[idx++] = 8;",
                       "TOUCH_OBJECT_N_X_WIDTH;\n"
                       "\ttouch_hcd->out.buf[idx++] = 16;"),
    "batas sentuhan": ("touch", "ABS_MT_TOUCH_MAJOR, 0, 255",
                       "ABS_MT_TOUCH_MAJOR, 0, 254"),
    "wake IRQ tertinggal": ("touch", "disable_irq_wake(tcm_hcd->irq);", ";"),
    "jeda CS": ("spi", ".cs_setuptime = 625", ".cs_setuptime = 62"),
    "urutan bit SPI": ("spi", ".rx_mlsb = 1", ".rx_mlsb = 0"),
    "percobaan F35": ("core", "F35_RETRY_COUNT 2", "F35_RETRY_COUNT 1"),
    "perintah jalan setelah unduh": (
        "zeroflash", "tcm_hcd->switch_mode(tcm_hcd, FW_MODE_BOOTLOADER)",
        "tcm_hcd->switch_mode(tcm_hcd, FW_MODE_APPLICATION)"),
    "ukuran firmware ROM": (
        "zeroflash", "zeroflash_hcd->image_info.app_firmware.size >> 16;",
        "zeroflash_hcd->image_info.app_firmware.size >> 8;"),
    "lebar reset": ("core", "RESET_PULSE_MS 5", "RESET_PULSE_MS 6"),
    "lama wakeup": ("core", "GESTURE_WAKEUP_MS 1250",
                    "GESTURE_WAKEUP_MS 1000"),
    "pemicu IRQ": ("core", "IRQF_TRIGGER_LOW", "IRQF_TRIGGER_FALLING"),
    "reset saat info diam": (
        "core", "if (tcm_hcd->command == CMD_GET_APPLICATION_INFO &&",
        "if (tcm_hcd->command == CMD_IDENTIFY &&"),
    "pin CLK saat suspend": ("core", "tpd_gpio_output(TPD_PIN_CLK, 0);",
                             "tpd_gpio_output(TPD_PIN_CLK, 1);"),
    "versi firmware": ("core", "customer_config_id[15]",
                       "customer_config_id[14]"),
    "nama panel": ("core", "panel-tm-td4375-vdo-120hz", "panel-tm-td4375"),
    "versi image": ("zeroflash", "content[33]", "content[32]"),
    "jeda baca firmware": ("zeroflash", "FW_REQUEST_DELAY_MS 3000",
                           "FW_REQUEST_DELAY_MS 2000"),
    "nama firmware": ("zeroflash", '"hdl_firmware.img"', '"hdl.img"'),
    "firmware dibaca ulang": (
        "zeroflash", "if (zeroflash_hcd->fw_entry != NULL)\n\t\treturn 0;",
        ""),
    "kode gesture": ("gesture", "return GESTURE_MUSIC_AB;",
                     "return GESTURE_MUSIC_BA;"),
    "tombol gesture tertahan": (
        "gesture", "input_report_key(input_dev, KEY_F13, 0);", ";"),
    "huruf selalu aktif": ("gesture", " && !gesture_letters_enabled",
                           " && false"),
    "tanda untuk panel": ("gesture", "tran_gesture_fun_enable = en;", ";"),
}

REMOVE_AFTER = [[], TAP, SLEEP, SLEEP + WAKE,
                [("gesture", "cc1"), ("suspend",)]]


def first_difference(stock, port):
    for a, b in zip(stock, port):
        if a[1] != b[1]:
            return f"{a[0]}\n    stock {a[1]!r:.400}\n    port  {b[1]!r:.400}"
        for x, y in zip(a[2], b[2]):
            if x != y:
                return f"{a[0]}\n    stock {x!r:.400}\n    port  {y!r:.400}"
        if a != b:
            return f"{a[0]}: jumlah kejadian berbeda"
    return None


def compare(wanted, port, cases):
    for want, (name, firmware, steps, options) in zip(wanted, cases):
        found = first_difference(want, run(port, firmware, steps, **options))
        if found:
            return f"{name}: {found}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("source", help="direktori omnivision_tcm")
    parser.add_argument("kernel_out", help="direktori output kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    parser.add_argument("--nm", default="llvm-nm")
    parser.add_argument("--ld", default="ld.lld")
    parser.add_argument("--firmware", help="hdl_firmware.img asli")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=666)
    args = parser.parse_args()

    stock = Stock(args.image, args.symbols)
    firmware = (Path(args.firmware).read_bytes() if args.firmware
                else sample_image())
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        builder = Builder(args.source, args.kernel_out, args.wrapper.split(),
                          args.nm, args.ld, tmp)
        port = builder.link()
        cases = list(scenarios(args.seed, args.count, firmware))
        wanted = [run(stock, fw, steps, **options)
                  for _, fw, steps, options in cases]
        events = sum(len(step[2]) for log in wanted for step in log)
        found = compare(wanted, port, cases)
        print("Skenario sama dengan stock: "
              f"{'TIDAK, ' + found if found else len(cases)}"
              f" ({events} kejadian hardware)")
        if found:
            return 1

        for name, (why, steps) in DIFFERENCES.items():
            same = run(stock, firmware, steps) == run(port, firmware, steps)
            print(f"Perbedaan sengaja, {name}: "
                  f"{'TIDAK MUNCUL' if same else why}")
            bad += same

        for steps in REMOVE_AFTER:
            log = run(port, firmware, [("boot",), *steps, ("remove",)])
            if log[-1][1] != 0:
                print(f"Pelepasan driver gagal: {log[-1]}")
                bad += 1
        print(f"Pelepasan driver: {len(REMOVE_AFTER)} keadaan diuji")

        with ThreadPoolExecutor(4) as pool:
            mutants = list(pool.map(
                lambda job: builder.mutate(f"m{job[0]}", *job[1]),
                enumerate(MUTANTS.values())))
        for name, mutant in zip(MUTANTS, mutants):
            found = compare(wanted, mutant, cases)
            print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}")
            bad += not found

    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
