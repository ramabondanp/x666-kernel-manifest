#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan driver panel TD4375 dengan kernel stock.

Kedua driver dipanggil lewat callback DRM dan DSI yang sama. Yang dibandingkan
adalah akibatnya pada hardware: level pin, tegangan, I2C, perintah DSI dan
lama tunggu, ditambah mode serta parameter untuk pengendali layar.
"""
import argparse
import random
import struct
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import emu

# Akhiran simbol static dari berkas driver panel di image stock.
STOCK_FILE = r"\$32413b3debb36091c27d03a92aa6d59f|^_lcm_i2c_of_match"
ERR = -5  # -EIO
PROBE_DEFER = -517
LPJ = 52000  # 13 MHz dengan HZ=250, jadi 13 hitungan per mikrodetik
MODE_SIZE = 240
# Stock punya 72 byte tambahan setelah tabel ESD. Isinya harus nol.
PARAMS_SPLIT, PARAMS_EXTRA, PARAMS_SIZE = 1640, 72, 2064

CYCLE = [("disable",), ("unprepare",), ("power", 0),
         ("power", 1), ("prepare",), ("enable",)]

# nama: (alasan, langkah pemicu, kegagalan)
DIFFERENCES = {
    "reset(0) saat pin sudah rendah": (
        "stock menaikkan pin sesaat", [("reset", 0), ("reset", 0)], {}),
    "perintah init gagal": (
        "stock menganggap panel siap sehingga tidak dicoba lagi",
        CYCLE[:4] + [("prepare",), ("prepare",)], {"dsi": {7}}),
    "perintah mati gagal": (
        "stock tetap menunggu walau perintah tidak terkirim",
        CYCLE[:2], {"dsi": {1}}),
    "pin bias gagal saat menyala": (
        "stock meninggalkan regulator menyala",
        CYCLE[:4] + CYCLE[3:4], {"gpio": {("bias", 1): {3}}}),
}

MUTANTS = {
    "satu byte init": ("0xb6, 0x30, 0x6b", "0xb6, 0x30, 0x6a"),
    "satu byte gamma": ("0x02, 0x1c, 0x02, 0x1c", "0x02, 0x1c, 0x02, 0x1d"),
    "jeda sleep out": ("TD4375_CMD(120000, 0x11", "TD4375_CMD(100000, 0x11"),
    "tegangan bias": ("OCP2130_6V0\t\t0x14", "OCP2130_6V0\t\t0x15"),
    "register bias": ("OCP2130_VNEG\t\t0x01", "OCP2130_VNEG\t\t0x02"),
    "tegangan vddi": ("TD4375_VDDI_UV\t\t1800000", "TD4375_VDDI_UV\t\t1850000"),
    "urutan mati": ('td4375_set_gpio(ctx, "bias", 1, false);\n'
                    '\tusleep_range(5000, 5100);\n'
                    '\ttd4375_set_gpio(ctx, "bias", 0, false);',
                    'td4375_set_gpio(ctx, "bias", 0, false);\n'
                    '\tusleep_range(5000, 5100);\n'
                    '\ttd4375_set_gpio(ctx, "bias", 1, false);'),
    "lebar reset": ("msleep(23);", "msleep(20);"),
    "batas perintah vendor": ("TD4375_VENDOR_CMD\t0xb0",
                              "TD4375_VENDOR_CMD\t0x10"),
    "porch 90 Hz": ("TD4375_VFP_90HZ\t\t920", "TD4375_VFP_90HZ\t\t921"),
    "tinggi slice DSC": (".slice_height = 8", ".slice_height = 20"),
    "nilai ESD": ("{ 0x1c }", "{ 0x9c }"),
    "mode burst": (" | MIPI_DSI_MODE_VIDEO_BURST", ""),
    "gesture tidak menahan daya": ("if (tran_gesture_fun_enable)",
                                   "if (tran_gesture_fun_enable < 0)"),
    "regulator tetap menyala": ("usleep_range(5000, 5100);\n"
                                "\tregulator_disable(ctx->vddi);",
                                "usleep_range(5000, 5100);"),
}


class Board(emu.Kernel):
    """Pin, regulator, bus I2C dan DSI milik panel."""

    EXTERN = ("disp_vddi", "tran_gesture_fun_enable")

    def __init__(self, program, has_bias=True, has_backlight=False, fail=None):
        super().__init__(program)
        self.fail = fail or {}
        self.count = {}
        self.pins = {}
        self.descs = {}
        self.users = 0
        self.wait = 0
        self.ext = 0
        self.modes = []
        self.panel = 0
        if "loops_per_jiffy" in program.addr:
            self.put64(program.addr["loops_per_jiffy"], LPJ)
        self.update = emu.STUB_BASE + 0xf0000
        self.backlight = 0
        if has_backlight:
            ops = self.alloc(64)
            self.put64(ops + 8, self.update)
            self.backlight = self.alloc(2048)
            self.put64(self.backlight + 0x58, ops)
        for init in ("ocp2130_i2c_init", "lcm_driver_init", "td4375_init"):
            if init in program.addr and self.call(init):
                raise RuntimeError("init gagal")
        if has_bias:
            client = self.alloc(2048)
            assert self.call(self.u64(self.i2c + 8), client, 0) == 0
        self.dsi = self.alloc(4096)
        # Stock mencatat dev->driver->name setelah probe berhasil.
        self.put64(self.dsi + 0xb0, self.driver)
        self.trace = []
        self.probe = self.call(self.u64(self.driver + 168), self.dsi)

    def _call_stub(self, name, pc, args):
        if pc == self.update:
            self.event("backlight", self.i32(args[0] + 8))
            return 0
        return super()._call_stub(name, pc, args)

    def event(self, *what):
        """Catat kejadian beserta total jeda sebelumnya."""
        self.trace.append((self.wait, *what))
        self.wait = 0

    def fails(self, kind, key=None):
        """Gagalkan panggilan ke-n dari jenis ini bila diminta."""
        plan = self.fail.get(kind, ())
        if key is not None:
            plan = plan.get(key, ()) if plan else ()
        self.count[kind, key] = nth = self.count.get((kind, key), 0) + 1
        return nth in plan

    # Pendaftaran
    def k_i2c_register_driver(self, _owner, driver, *_):
        self.i2c = driver

    def k_mipi_dsi_driver_register_full(self, driver, *_):
        self.driver = driver

    def k_devm_kmalloc(self, _dev, size, *_):
        return self.alloc(size)

    k_devm_kzalloc = k_devm_kmalloc

    def k_drm_panel_init(self, panel, *_):
        self.panel = panel

    def k_drm_panel_add(self, *_):
        return 0

    def k_drm_panel_remove(self, *_):
        return 0

    def k_mipi_dsi_attach(self, *_):
        return ERR if self.fails("attach") else 0

    def k_mtk_panel_ext_create(self, _dev, params, funcs, panel, *_):
        assert panel == self.panel
        self.ext = self.alloc(16)
        self.put64(self.ext, funcs)
        self.put64(self.ext + 8, params)

    def k_find_panel_ext(self, panel, *_):
        return self.ext if panel == self.panel else 0

    def k_full_product_device_info(self, *_):
        return 0

    def k_of_node_put(self, *_):
        return 0

    def k_put_device(self, *_):
        return 0

    def k_of_parse_phandle(self, _np, name, *_):
        assert self.text(name) == "backlight"
        return self.backlight and self.alloc(16)

    def k_of_find_backlight_by_node(self, *_):
        return 0 if self.fails("backlight") else self.backlight

    # Pin
    def k_devm_gpiod_get_index(self, _dev, name, index, flags, *_):
        key = self.text(name), index & 0xffffffff
        if self.fails("gpio", key):
            return ERR
        flags &= 0xffffffff
        assert flags in (3, 7), "pin harus langsung menjadi keluaran"
        desc = self.alloc(16)
        self.descs[desc] = key
        self.set_pin(key, flags >> 2)
        return desc

    def k_devm_gpiod_get(self, dev, name, flags, *_):
        return self.k_devm_gpiod_get_index(dev, name, 0, flags)

    def k_devm_gpiod_put(self, _dev, desc, *_):
        del self.descs[desc]

    def k_gpiod_set_value(self, desc, value, *_):
        self.set_pin(self.descs[desc], int(bool(value & 0xffffffff)))

    def set_pin(self, key, value):
        if self.pins.get(key) != value:
            self.pins[key] = value
            self.event("pin", *key, value)

    # Daya
    def k_devm_regulator_get(self, _dev, name, *_):
        assert self.text(name) == "disp_vddi"
        self.vddi = self.alloc(16)
        return self.vddi

    def k_regulator_set_voltage(self, reg, low, high, *_):
        assert reg == self.vddi
        self.event("tegangan", low & 0xffffffff, high & 0xffffffff)
        return ERR if self.fails("tegangan") else 0

    def k_regulator_enable(self, reg, *_):
        assert reg == self.vddi
        if self.fails("regulator"):
            return ERR
        self.users += 1
        self.event("vddi", self.users)

    def k_regulator_disable(self, reg, *_):
        assert reg == self.vddi and self.users > 0
        self.users -= 1
        self.event("vddi", self.users)

    def k_i2c_transfer_buffer_flags(self, _client, buf, count, *_):
        count &= 0xffffffff
        self.event("i2c", bytes(self.uc.mem_read(buf, count)).hex())
        return ERR if self.fails("i2c") else count

    # DSI
    def write(self, kind, dsi, buf, size):
        assert dsi == self.dsi
        bad = self.fails("dsi")
        self.event(kind, bytes(self.uc.mem_read(buf, size)).hex(), bad)
        return ERR if bad else size

    def k_mipi_dsi_generic_write(self, dsi, buf, size, *_):
        return self.write("generic", dsi, buf, size)

    def k_mipi_dsi_dcs_write_buffer(self, dsi, buf, size, *_):
        return self.write("dcs", dsi, buf, size)

    # Waktu
    def k___delay(self, cycles, *_):
        self.wait += round(cycles / 13)

    def k_msleep(self, ms, *_):
        self.wait += 1000 * (ms & 0xffffffff)

    def k_usleep_range(self, low, _high, *_):
        self.wait += low

    # Mode
    def k_drm_mode_duplicate(self, _drm, mode, *_):
        return self.alloc(MODE_SIZE,
                          bytes(self.uc.mem_read(mode, MODE_SIZE)))

    def k_drm_mode_set_name(self, *_):
        return 0

    def k_drm_mode_probed_add(self, _connector, mode, *_):
        self.modes.append(mode)

    # Langkah uji
    def panel_op(self, index):
        funcs = self.u64(self.panel + 24)
        return self.call(self.u64(funcs + 8 * index), self.panel)

    def params(self):
        """Parameter aktif dalam tata letak hasil port."""
        base = self.u64(self.ext + 8)
        if isinstance(self.program, emu.Stock):
            raw = bytes(self.uc.mem_read(base, PARAMS_SIZE + PARAMS_EXTRA))
            extra = raw[PARAMS_SPLIT:PARAMS_SPLIT + PARAMS_EXTRA]
            assert not any(extra), "ada parameter stock yang belum dikenal"
            return raw[:PARAMS_SPLIT] + raw[PARAMS_SPLIT + PARAMS_EXTRA:]
        return bytes(self.uc.mem_read(base, PARAMS_SIZE))

    def step(self, kind, *args):
        ops = ("disable", "unprepare", "prepare", "enable")
        if kind in ops:
            return self.panel_op(ops.index(kind))
        funcs = self.u64(self.ext)
        if kind == "reset":
            return self.call(self.u64(funcs + 24), self.panel, *args)
        if kind == "power":
            # Callback terakhir di struct masing-masing.
            offset = 176 if isinstance(self.program, emu.Stock) else 160
            return self.call(self.u64(funcs + offset), self.panel, *args)
        if kind == "gesture":
            flag = self.program.addr["tran_gesture_fun_enable"]
            self.uc.mem_write(flag, struct.pack("<i", *args))
            return 0
        if kind == "param":
            # Stock punya satu callback tambahan sebelum ata_check.
            offset = 48 if isinstance(self.program, emu.Stock) else 40
            ret = self.call(self.u64(funcs + offset), self.panel, *args)
            return ret, self.params()
        if kind == "modes":
            self.modes = []
            connector = self.alloc(4096)
            self.put64(self.panel, self.alloc(256))
            self.put64(self.panel + 8, connector)
            ret = self.panel_op(4)
            return (ret, bytes(self.uc.mem_read(connector, 4096)),
                    [bytes(self.uc.mem_read(m, MODE_SIZE))
                     for m in self.modes])
        raise ValueError(kind)


def drop_pulses(trace):
    """Buang pulsa naik-turun tanpa jeda pada pin yang sama.

    Stock selalu meminta pin dalam keadaan tinggi sebelum menurunkannya.
    """
    out = []
    for item in trace:
        if (out and item[:2] == (0, "pin") and out[-1][1:4] == item[1:4]
                and (out[-1][4], item[4]) == (1, 0)):
            wait = out.pop()[0]
            if wait:
                raise RuntimeError("pulsa setelah jeda belum ditangani")
        else:
            out.append(item)
    return out


def run(program, steps, options, raw=False):
    board = Board(program, **options)
    dsi = bytes(board.uc.mem_read(board.dsi + 0x3c0, 0x40))
    log = [("probe", board.probe, dsi, tuple(board.trace),
            tuple(sorted(board.pins.items())), board.users)]
    if board.probe:
        return [("probe", board.probe)]
    for step in steps:
        board.trace, board.wait = [], 0
        result = board.step(*step)
        assert not board.descs, "pin tidak dilepas"
        trace = board.trace if raw else drop_pulses(board.trace)
        log.append((step, result, tuple(trace), board.wait))
    return log


def scenarios(seed, count):
    checks = [("modes",)] + [("param", n) for n in range(5)]
    for bias in (True, False):
        for backlight in (True, False):
            yield checks + CYCLE * 2, {"has_bias": bias,
                                       "has_backlight": backlight}
    yield [("gesture", 1)] + CYCLE * 2 + [("gesture", 0)] + CYCLE * 2, {}
    yield CYCLE[:2] + [("gesture", 1), ("power", 0), ("gesture", 0),
                       ("power", 0)] + CYCLE[3:], {}
    yield [], {"has_backlight": True, "fail": {"backlight": {1}}}
    yield [], {"fail": {"regulator": {1}}}
    yield [], {"fail": {"tegangan": {1}}}
    for pin in (("reset", 0), ("tp_reset", 0), ("bias", 0), ("bias", 1)):
        yield [], {"fail": {"gpio": {pin: {1}}}}
    for n in (1, 2):
        yield CYCLE * 2, {"fail": {"i2c": {n}}}
    yield CYCLE[:4], {"fail": {"tegangan": {2}}}
    yield CYCLE[:4], {"fail": {"regulator": {2}}}
    rng = random.Random(seed)
    for _ in range(count):
        steps = []
        for _ in range(rng.randint(6, 30)):
            steps += rng.choice(
                [[step] for step in CYCLE] + [
                    CYCLE, [("reset", 1), ("reset", 0), ("reset", 1)],
                    [("param", rng.randint(0, 4))], [("modes",)]])
        yield steps, {"has_bias": rng.random() < 0.9,
                      "has_backlight": rng.random() < 0.5}


def first_difference(stock, port):
    for a, b in zip(stock, port):
        if a != b:
            for x, y in zip(a[1:], b[1:]):
                if x != y:
                    return f"{a[0]}\n    stock {x!r:.600}\n    port  {y!r:.600}"
            return f"{a[0]}: panjang berbeda"
    return None


def compare(wanted, port, cases):
    for want, (steps, options) in zip(wanted, cases):
        found = first_difference(want, run(port, steps, options))
        if found:
            return f"{options}: {found}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("source", help="panel-tianma-td4375-vdo-120hz.c")
    parser.add_argument("kernel_out", help="direktori output kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=666)
    args = parser.parse_args()

    stock = emu.Stock(args.image, args.symbols, STOCK_FILE)
    source = Path(args.source).resolve()
    target = "drivers/gpu/drm/panel/panel-tianma-td4375-vdo-120hz.o"
    text = source.read_text()
    for name, (old, _) in MUTANTS.items():
        if text.count(old) != 1:
            sys.exit(f"mutasi '{name}' tidak cocok dengan source")
    bad = 0

    with tempfile.TemporaryDirectory() as tmp:
        def port(name, content):
            path = Path(tmp, name + ".c")
            path.write_text(content)
            obj = Path(tmp, name + ".o")
            emu.build_object(args.kernel_out, path, obj, target,
                             args.wrapper.split())
            return emu.Port(str(obj))

        jobs = [("port", text)] + [
            (f"m{i}", text.replace(old, new))
            for i, (old, new) in enumerate(MUTANTS.values())]
        with ThreadPoolExecutor(4) as pool:
            real, *mutants = pool.map(lambda job: port(*job), jobs)

        cases = list(scenarios(args.seed, args.count))
        wanted = [run(stock, *case) for case in cases]
        events = sum(len(e[-2]) for log in wanted for e in log[1:])
        found = compare(wanted, real, cases)
        print(f"Skenario sama dengan stock: "
              f"{'TIDAK, ' + found if found else len(cases)}"
              f" ({events} kejadian hardware)")
        if found:
            return 1

        for name, (why, steps, fail) in DIFFERENCES.items():
            options = {"fail": fail}
            same = (run(stock, steps, options, raw=True)
                    == run(real, steps, options, raw=True))
            print(f"Perbedaan sengaja, {name}: "
                  f"{'TIDAK MUNCUL' if same else why}")
            bad += same

        for name, mutant in zip(MUTANTS, mutants):
            found = compare(wanted, mutant, cases)
            print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}")
            bad += not found

    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
