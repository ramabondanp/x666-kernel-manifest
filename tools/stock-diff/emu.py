# SPDX-License-Identifier: GPL-2.0-only
"""Jalankan kode driver stock dan hasil port di Unicorn dengan kernel tiruan.

Setiap panggilan keluar dari driver wajib punya pengganti di kelas Kernel.
Panggilan yang tidak dikenal menghentikan uji agar tidak lolos diam-diam.
"""
import bisect
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_MODE_ARM, Uc, UcError
from unicorn.arm64_const import (UC_ARM64_REG_LR, UC_ARM64_REG_PC,
                                 UC_ARM64_REG_SP, UC_ARM64_REG_X0)
from unicorn.unicorn_const import UC_TLB_VIRTUAL

STOCK_BASE = 0xffffff8008080000
PORT_BASE = 0xffffff8020000000
STUB_BASE = 0xffffff8030000000
EXTERN_DATA = 0xffffff8030100000
HEAP_BASE = 0xffffff8040000000
STACK_TOP = 0xffffff8050100000
STOP = STUB_BASE + 0xff000
PAGE = 0x1000
MASK = (1 << 64) - 1
STEP_LIMIT = 2_000_000


class Unhandled(Exception):
    """Driver memanggil fungsi yang belum punya pengganti."""


def base_name(name):
    return re.split(r"\$|\.cfi|\.llvm", name)[0]


class Stock:
    """Image stock beserta simbolnya."""

    def __init__(self, image, symbols, driver):
        self.data = Path(image).read_bytes()
        table = []
        for line in Path(symbols).read_text().splitlines():
            part = line.split()
            if len(part) == 3:
                table.append((int(part[0], 16), part[2]))
        # Pola dicocokkan dengan nama lengkap. Akhiran $<hash> membedakan
        # fungsi static bernama sama dari berkas yang berbeda.
        own = re.compile(driver)
        self.own = set()
        self.names = {}
        self.addr = {}
        for addr, name in table:
            if name.endswith(".cfi_jt") or name.startswith("__typeid__"):
                self.names.setdefault(addr, None)
                continue
            if self.names.get(addr) is None:
                self.names[addr] = base_name(name)
            if own.search(name):
                self.own.add(addr)
                self.addr[base_name(name)] = addr
            self.addr.setdefault(base_name(name), addr)
        self.starts = sorted(self.names)

    def segments(self):
        size = (len(self.data) + 0x1800000) & ~(PAGE - 1)
        return [(STOCK_BASE, size, self.data)]

    def outside(self, pc):
        """Nama fungsi luar bila pc berada di awal fungsi itu."""
        return None if pc in self.own else self.names.get(pc)


class Port:
    """Objek hasil port yang ditautkan ke alamat pengganti."""

    def __init__(self, obj, nm="llvm-nm", ld="ld.lld"):
        out = subprocess.run([nm, "-u", obj], check=True, text=True,
                             capture_output=True).stdout
        undefined = sorted({x.split()[-1] for x in out.splitlines()})
        self.names = {}
        self.addr = {}
        args = []
        for i, name in enumerate(undefined):
            addr = STUB_BASE + 16 * i
            if name.startswith("__crc_"):
                addr = 0  # CRC ekspor hanya muat 32 bit
            elif name in Kernel.EXTERN_DATA:
                addr = EXTERN_DATA + 8 * i
            else:
                self.names[addr] = name
            args.append(f"--defsym={name}={addr:#x}")
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "port.elf"
            subprocess.run([ld, "-m", "aarch64linux", "-static", "-e", "0",
                            f"--image-base={PORT_BASE:#x}", "-o", elf, obj,
                            *args], check=True, capture_output=True)
            raw = elf.read_bytes()
            out = subprocess.run([nm, elf], check=True, text=True,
                                 capture_output=True).stdout
        for line in out.splitlines():
            part = line.split()
            if len(part) == 3:
                self.addr.setdefault(part[2], int(part[0], 16))
        self.loads = []
        phoff, = struct.unpack_from("<Q", raw, 0x20)
        size, count = struct.unpack_from("<HH", raw, 0x36)
        for i in range(count):
            kind, _, off, va, _, filesz, memsz, _ = struct.unpack_from(
                "<IIQQQQQQ", raw, phoff + i * size)
            if kind == 1:
                self.loads.append((va, memsz, raw[off:off + filesz]))
        top = max(va + mem for va, mem, _ in self.loads)
        blob = bytearray((top - PORT_BASE + PAGE) & ~(PAGE - 1))
        for va, _, data in self.loads:
            blob[va - PORT_BASE:va - PORT_BASE + len(data)] = data
        self.blob = bytes(blob)

    def segments(self):
        return [(PORT_BASE, len(self.blob), self.blob),
                (STUB_BASE, 0x200000, b"")]

    def outside(self, pc):
        return self.names.get(pc)


class Kernel:
    """Kernel tiruan. Mencatat akses hardware ke self.trace."""

    EXTERN_DATA = {"__stack_chk_guard", "system_wq", "kmalloc_caches",
                   "__this_module"}
    IGNORED = {"printk", "__mutex_init", "mutex_lock", "mutex_unlock",
               "kfree", "device_create_file", "__cfi_slowpath", "_dev_err",
               "__cfi_slowpath_diag"}

    def __init__(self, program):
        self.program = program
        self.trace = []
        self.heap = HEAP_BASE
        self.failure = None
        self.depth = 0
        self.uc = uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.ctl_set_tlb_mode(UC_TLB_VIRTUAL)
        for base, size, data in program.segments():
            uc.mem_map(base, size)
            if data:
                uc.mem_write(base, data)
        if isinstance(program, Stock):
            uc.mem_map(STUB_BASE, 0x200000)
        uc.mem_map(HEAP_BASE, 0x100000)
        uc.mem_map(STACK_TOP - 0x100000, 0x100000)
        uc.hook_add(UC_HOOK_CODE, self._step)

    # Memori
    def alloc(self, size, data=b""):
        addr = self.heap
        self.heap += (size + 31) & ~15
        if data:
            self.uc.mem_write(addr, data)
        return addr

    def u64(self, addr):
        return struct.unpack("<Q", self.uc.mem_read(addr, 8))[0]

    def i32(self, addr):
        return struct.unpack("<i", self.uc.mem_read(addr, 4))[0]

    def text(self, addr):
        raw = bytes(self.uc.mem_read(addr, 128))
        return raw.split(b"\0")[0].decode()

    def put64(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<Q", value & MASK))

    # Eksekusi
    def _step(self, uc, pc, _size, _user):
        self.steps += 1
        if self.steps > STEP_LIMIT:
            self.failure = Unhandled("terlalu banyak instruksi")
            uc.emu_stop()
            return
        if pc == STOP:
            uc.emu_stop()
            return
        name = self.program.outside(pc)
        if not name and not STUB_BASE <= pc < STUB_BASE + 0x100000:
            return
        try:
            args = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(6)]
            value = self._call_stub(name, pc, args)
        except Exception as err:  # diteruskan dari callback Unicorn
            self.failure = err
            uc.emu_stop()
            return
        uc.reg_write(UC_ARM64_REG_X0, (value or 0) & MASK)
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))

    def _call_stub(self, name, pc, args):
        if name in self.IGNORED:
            return 0
        handler = getattr(self, "k_" + (name or ""), None)
        if not handler:
            raise Unhandled(f"{name or hex(pc)} belum punya pengganti")
        return handler(*args)

    def call(self, addr, *args):
        """Panggil fungsi dan kembalikan x0 sebagai bilangan 32 bit."""
        if isinstance(addr, str):
            addr = self.program.addr[addr]
        if not addr:
            raise ValueError("callback kosong")
        uc = self.uc
        uc.reg_write(UC_ARM64_REG_SP, STACK_TOP - 0x1000)
        uc.reg_write(UC_ARM64_REG_LR, STOP)
        for i in range(8):
            uc.reg_write(UC_ARM64_REG_X0 + i,
                         (args[i] if i < len(args) else 0) & MASK)
        self.steps, self.failure = 0, None
        try:
            uc.emu_start(addr, 0)
        except UcError as err:
            pc = uc.reg_read(UC_ARM64_REG_PC)
            raise RuntimeError(f"emulasi gagal di {pc:#x}: {err}") from err
        if self.failure:
            raise self.failure
        value = uc.reg_read(UC_ARM64_REG_X0) & 0xffffffff
        return value - (1 << 32) if value >> 31 else value


def build_object(kernel_out, source, obj, target, wrapper):
    """Kompilasi source dengan flag kernel, tanpa LTO dan CFI.

    target adalah objek kbuild dari berkas yang sama, relatif ke kernel_out.
    """
    cmd = Path(kernel_out, target).with_name("." + Path(target).name + ".cmd")
    line = cmd.read_text().split("\n")[0].split(":=", 1)[1].strip()
    line = line.split(";")[0]
    words = [w for w in line.split(" ") if not w.startswith((
        "-flto", "-fsanitize=cfi", "-fno-sanitize-cfi", "-fsplit-lto",
        "-fvisibility", "-Wp,-MD", "-Wp,-MMD"))]
    origin = words[-1]
    words[-1] = str(source)
    words[words.index("-o") + 1] = str(obj)
    include = Path(origin).parent
    text = " ".join(words) + f" -I{include}"
    subprocess.run([*wrapper, "sh", "-c", text], cwd=kernel_out, check=True)
