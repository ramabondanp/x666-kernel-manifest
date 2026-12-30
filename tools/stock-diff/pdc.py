#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan pemilihan daya USB PD dengan kernel stock.

Charger PD tiruan menawarkan beberapa tegangan dan arus. Permintaan ke
charger, batas VBUS, MIVR, arus input dan status harus sama dengan stock.
Tegangan yang diminta tidak boleh melewati batas DT, yaitu 5 V di X666.

Yang sengaja berbeda dan diuji terpisah: port kembali ke 5 V bila kontrak awal
di atas batas DT, atau bila charger mengubah daftar dayanya tanpa dicabut.
Stock mempertahankan kontrak itu dan memakai indeks dari daftar lama.
"""
import argparse
import multiprocessing
import random
import struct
import sys
import tempfile
from pathlib import Path

import emu

SOURCE = "drivers/power/supply/mediatek/charger/mtk_pdc_intf.c"
MAX_CAPS = 10
FIELDS = {
    "chg1_dev": 0xa8, "chg2_dev": 0xf8, "pd_adapter": 0x218,
    "data.min_charger_voltage": 0x4e4, "data.pd_vbus_upper_bound": 0x644,
    "data.pd_vbus_low_bound": 0x648, "data.vsys_watt": 0x654,
    "data.ibus_err": 0x658, "enable_hv_charging": 0x65e, "pd_type": 0xc2c,
    "pdc.pd_cap_max_watt": 0xae8, "pdc.pd_idx": 0xaec,
    "pdc.pd_reset_idx": 0xaf0, "pdc.pd_boost_idx": 0xaf4,
    "pdc.pd_buck_idx": 0xaf8, "pdc.vbus_l": 0xafc, "pdc.vbus_h": 0xb00,
}
STATE = [x for x in FIELDS if x.startswith("pdc.")]
CAPS = [((5000, 3000),), ((5000, 3000), (9000, 2220)),
        ((5000, 3000), (9000, 3000), (15000, 3000), (20000, 3250)),
        ((5000, 2000), (9000, 2000), (12000, 1500)), ((5000, 500),),
        ((5000, 3000), (5000, 2000), (9000, 2000)), ()]
MUTANTS = {
    "OVP": ("max_mv[idx] > 5000)", "max_mv[idx] > 4000)"),
    "MIVR saat meminta": (
        "mtk_pdc_set_mivr(info, info->data.min_charger_voltage);",
        "mtk_pdc_set_mivr(info, 4000000);"),
    "arus sebelum meminta": ("(oldmA > pd->cap.ma[idx]))\n\t\t\tcharger",
                             "(oldmA > 9999))\n\t\t\tcharger"),
    "arus setelah meminta": ("(oldmA < pd->cap.ma[idx]))",
                             "(oldmA < 1))"),
    "jenis permintaan": ("info->pd_adapter, MTK_PD,\n",
                         "info->pd_adapter, MTK_PD_APDO,\n"),
    "penolakan": ("ret == MTK_ADAPTER_OK", "ret != -99"),
    "batas atas": ("pd_vbus_upper_bound / 1000", "pd_vbus_low_bound / 500"),
    "batas bawah": ("vbus_l = info->data.pd_vbus_low_bound / 1000",
                    "vbus_l = 4000"),
    "tegangan tinggi dilarang": ("enable_hv_charging == false",
                                 "enable_hv_charging == 3"),
    "VBUS turun": ("chg1_mivr && (vbus < mivr1 / 1000 - 500)",
                   "chg1_mivr && (vbus < 0)"),
}


class Board(emu.Kernel):
    IGNORED = emu.Kernel.IGNORED | {"___ratelimit", "chr_get_debug_level"}

    def __init__(self, program, offsets, seed, bounds):
        super().__init__(program)
        self.offsets, self.rand = offsets, random.Random(seed)
        self.caps, self.selected = (), 0
        self.mivr, self.input, self.ibus = 4400000, 3000000, 1000000
        self.low, self.vbus, self.answer = 0, 5000, 0
        self.info = self.alloc(0x2000)
        self.put("chg1_dev", self.alloc(16), "<Q")
        self.put("pd_adapter", self.alloc(16), "<Q")
        for name, value in (("data.min_charger_voltage", 4400000),
                            ("data.pd_vbus_low_bound", bounds[0]),
                            ("data.pd_vbus_upper_bound", bounds[1]),
                            ("data.vsys_watt", 5000000),
                            ("data.ibus_err", 14)):
            self.put(name, value)
        self.put("enable_hv_charging", 1, "<B")
        self.call("mtk_pdc_init", self.info)

    def put(self, name, value, kind="<i"):
        self.uc.mem_write(self.info + self.offsets[name],
                          struct.pack(kind, value))

    def write32(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<I", value & 0xffffffff))

    def k_adapter_dev_get_cap(self, _dev, kind, cap, *_):
        assert kind & 0xffffffff == 2
        rows = list(self.caps) + [(0, 0)] * (MAX_CAPS - len(self.caps))
        raw = struct.pack("<BB14x", self.selected, len(self.caps))
        for row in ([v for v, _ in rows], [v for v, _ in rows],
                    [a for _, a in rows], [v * a for v, a in rows],
                    [v * a for v, a in rows]):
            raw += struct.pack("<10i", *row)
        self.uc.mem_write(cap, raw)
        return 0

    def k_adapter_dev_set_cap(self, _dev, kind, mv, ma, *_):
        mv &= 0xffffffff
        self.trace.append(("minta", kind & 0xffffffff, mv, ma & 0xffffffff,
                           self.answer))
        if not self.answer:
            self.vbus = mv
        return self.answer

    def k_charger_dev_get_mivr(self, _dev, out, *_):
        self.write32(out, self.mivr)
        return 0

    def k_charger_dev_set_mivr(self, _dev, value, *_):
        self.mivr = value & 0xffffffff
        self.trace.append(("MIVR", self.mivr))
        return 0

    def k_charger_dev_get_mivr_state(self, _dev, out, *_):
        self.uc.mem_write(out, bytes([self.low]))
        return 0

    def k_charger_dev_get_input_current(self, _dev, out, *_):
        self.write32(out, self.input)
        return 0

    def k_charger_dev_set_input_current(self, _dev, value, *_):
        self.input = value & 0xffffffff
        self.trace.append(("input", self.input))
        return 0

    def k_charger_dev_get_ibus(self, _dev, out, *_):
        self.write32(out, self.ibus)
        return 0 if self.ibus >= 0 else -5

    def k_charger_enable_vbus_ovp(self, _info, on, *_):
        self.trace.append(("batas VBUS", on & 1))

    def k_battery_get_vbus(self, *_):
        return self.vbus

    k_charger_get_vbus = k_battery_get_vbus

    def k_is_dual_charger_supported(self, *_):
        return 0

    def k___memset(self, dst, value, size, *_):
        self.uc.mem_write(dst, bytes([value & 0xff]) * size)
        return dst

    k_memset = k___memset

    def state(self):
        return tuple(self.i32(self.info + self.offsets[x]) for x in STATE)

    def poll(self):
        """Bagian PD dari swchg_select_charging_current_limit()."""
        if not self.call("mtk_pdc_check_charger", self.info) & 1:
            return None
        out = self.alloc(16)
        ret = self.call("mtk_pdc_get_setting", self.info, out, out + 4,
                        out + 8)
        found = tuple(self.i32(out + x) for x in (0, 4, 8))
        if ret != -1 and found[2] != -1:
            self.call("mtk_pdc_setup", self.info, found[2])
        return ret, found


def run(program, offsets, case, change=False):
    """Dengan change, daftar daya diganti tanpa mencabut charger."""
    program_is_stock = isinstance(program, emu.Stock)
    seed, bounds, steps = case
    board, out = Board(program, offsets, seed, bounds), []
    for step, value in steps:
        board.trace, result = [], None
        if step == "putar":
            result = board.poll()
        elif step == "colok":
            if program_is_stock or not change:
                board.call("mtk_pdc_plugout", board.info)
            board.caps, kind = value
            board.selected, board.vbus = 0, 5000
            board.put("pd_type", kind)
        elif step == "cabut":
            board.caps = ()
            board.put("pd_type", 0)
            board.call("mtk_pdc_plugout", board.info)
        elif step == "berhenti":
            if board.call("mtk_pdc_check_charger", board.info) & 1:
                board.call("mtk_pdc_reset", board.info)
        elif step == "hv":
            board.put("enable_hv_charging", value, "<B")
        else:
            setattr(board, step, value)
        out.append((step, value, result, board.trace, board.state()))
    return out


def scenarios(count):
    turn, x666 = ("putar", None), (5000000, 5000000)
    for caps in CAPS:
        for kind in (2, 3, 4, 5):
            yield 0, x666, [("colok", (caps, kind))] + [turn] * 3 + [
                ("ibus", 2900000), turn, ("ibus", 200000), turn,
                ("low", 1), turn, ("vbus", 3800), turn,
                ("berhenti", None), turn, ("cabut", None), turn]
    rand = random.Random(666)
    for seed in range(count):
        steps = [("colok", (rand.choice(CAPS), rand.choice((2, 3, 4))))]
        for _ in range(12):
            steps.append(rand.choice((
                turn, ("ibus", rand.choice((-1, 0, 500000, 1500000, 2400000,
                                            2900000, 3000000))),
                ("low", rand.randrange(2)), ("hv", rand.randrange(2)),
                ("vbus", rand.choice((3800, 3899, 3900, 4400, 5000))),
                ("answer", rand.choice((0, 0, 0, 3, 4))),
                ("input", rand.choice((100000, 500000, 2000000, 3000000))),
                ("mivr", rand.choice((3700000, 4400000))),
                ("berhenti", None), ("cabut", None),
                ("colok", (rand.choice(CAPS), rand.choice((0, 2, 3, 4, 5)))))))
            steps.append(turn)
        # Batas lain dari DT membuktikan bahwa pilihan tegangan ikut diuji
        bounds = rand.choice((x666, x666, (5000000, 9000000),
                              (5000000, 12000000)))
        yield seed, bounds, steps


def compare(stock, port, offsets, cases):
    total = 0
    for case in cases:
        for want, got in zip(run(stock, FIELDS, case),
                             run(port, offsets, case)):
            total += 1 + len(want[3])
            if want != got:
                return f"{case[:2]}\n  stock {want}\n  port  {got}", total
            for item in got[3]:
                if item[0] == "minta" and item[2] * 1000 > case[1][1]:
                    return f"{case[:2]}: melewati batas DT, {item}", total
    return None, total


def first_contract(port, offsets):
    """Kontrak awal 9 V harus dikembalikan ke 5 V."""
    board = Board(port, offsets, 0, (5000000, 5000000))
    board.caps, board.selected, board.vbus = CAPS[2], 1, 9000
    board.put("pd_type", 3)
    board.put("pdc.pd_cap_max_watt", 1)
    # Paksa cabang yang memakai kontrak terpilih
    board.ibus = 1500000
    board.poll()
    asked = [x for x in board.trace if x[0] == "minta"]
    return bool(asked) and all(x[2] == 5000 for x in asked)


def changed_list(port, offsets, cases):
    """Jumlah permintaan yang salah bila daftar daya berubah."""
    asked = wrong = 0
    for case in cases:
        caps = ()
        for step, value, _, trace, _ in run(port, offsets, case, True):
            caps = value[0] if step == "colok" else () if step == "cabut" \
                else caps
            for item in trace:
                if item[0] == "minta" and caps:
                    asked += 1
                    wrong += item[2] * 1000 > case[1][1] or \
                        item[2:4] not in caps
    return asked, wrong


MUTATE = []


def call_mutate(item):
    return MUTATE[0](item)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("kernel", type=Path)
    parser.add_argument("kernel_out", help="output build kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    parser.add_argument("--basic", action="store_true",
                        help="output memakai MTK_CHARGER_BASIC_CURRENT, "
                        "hanya batas 5 V yang dibandingkan")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    stock = emu.Stock(args.image, args.symbols, r"^mtk_(is_)?pdc_")
    text = (args.kernel / SOURCE).read_text()
    cases = [x for x in scenarios(400)
             if not args.basic or x[1][1] == 5000000]
    table = "\nconst unsigned int x666_offsets[] = {\n" + "".join(
        f"offsetof(struct charger_manager, {x}),\n" for x in FIELDS) + "};\n"
    bad = 0
    with tempfile.TemporaryDirectory(dir=args.kernel_out) as tmp:
        def build(name, content):
            path, obj = Path(tmp, name + ".c"), Path(tmp, name + ".o")
            path.write_text(content + table)
            emu.build_object(args.kernel_out, path, obj, SOURCE[:-1] + "o",
                             args.wrapper.split())
            port = emu.Port(str(obj))
            at = port.addr["x666_offsets"] - emu.PORT_BASE
            return port, dict(zip(FIELDS, struct.unpack_from(
                f"<{len(FIELDS)}I", port.blob, at)))

        port, offsets = build("port", text)
        found, events = compare(stock, port, offsets, cases)
        print(f"USB PD sama dengan stock: "
              f"{'TIDAK, ' + found if found else len(cases)} skenario, "
              f"{events} kejadian", flush=True)
        safe = first_contract(port, offsets)
        print(f"Kontrak awal 9 V kembali ke 5 V: {'ya' if safe else 'TIDAK'}")
        asked, wrong = changed_list(port, offsets, cases)
        print(f"Daftar daya berubah: {asked} permintaan, {wrong} salah")
        if found or not safe or wrong or not asked:
            return 1
        todo = {} if args.basic else MUTANTS
        for name, (old, _) in todo.items():
            if text.count(old) != 1:
                sys.exit(f"mutasi '{name}' tidak cocok dengan source")

        def mutate(item):
            i, (name, (old, new)) = item
            return name, bool(compare(stock, *build(
                f"m{i}", text.replace(old, new)), cases)[0])

        MUTATE.append(mutate)  # diwariskan ke proses anak lewat fork
        with multiprocessing.get_context("fork").Pool(args.jobs) as pool:
            for name, found in pool.imap(call_mutate, enumerate(todo.items())):
                print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}",
                      flush=True)
                bad += not found
    print("GAGAL" if bad else f"OK, {len(todo)} mutasi terdeteksi")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
