#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan pengisian TC30 dan HVDCP 2.0 dengan kernel stock.

Charger tiruan menaikkan VBUS ke 7,5 V atau 9 V bila diminta dengan benar.
Setelan MT6360, batas VBUS, jeda, arus dan status harus sama dengan stock pada
setiap putaran. Penulisan ulang nilai yang sama tidak dihitung.

Yang sengaja berbeda dan tidak dibandingkan:
- port tidak menaikkan tegangan bila pengisian tegangan tinggi dilarang;
- port memperlakukan charger USB PD seperti larangan itu;
- port menunggu 250 ms sebelum membaca ulang VBUS yang belum turun;
- setelah kabel dicabut, port mereset TC30 dan HVDCP sebelum mencari charger.
  Bila TC30 ditemukan, stock tidak mereset HVDCP sehingga status lamanya
  terbawa ke charger berikutnya. Uji memanggil reset itu pada stock;
- pada selisih tepat 1 V dari 5 V, stock menganggap VBUS sudah turun.
"""
import argparse
import multiprocessing
import random
import struct
import sys
import tempfile
from pathlib import Path

import emu

ALGO = "drivers/power/supply/mediatek/charger/mtk_dpdm_ta.c"
CHIP = "drivers/misc/mediatek/pmic/mt6360/v1/pmu/mt6360_pmu_chg.c"
OTHER, STANDARD = 1, 4
PD = (0, 0, 2, 3, 4)  # tanpa PD, PD 2.0, PD 3.0, APDO
FIELDS = {
    "chg1_dev": 0xa8, "data.min_charger_voltage": 0x4e4,
    "data.ta_ac_charger_current": 0x518, "data.ta_start_battery_soc": 0x5b4,
    "data.ta_stop_battery_soc": 0x5b8, "enable_hv_charging": 0x65e,
    "pd_type": 0,  # hanya dipakai pada port
}
STATE = ("to_check_chr_type", "is_cable_out_occur", "is_connect",
         "is_enabled")
TYPES = {"hvdcp20": (0x778, 0x7d0), "tc30": (0x7d8, 0x830)}
for _name, (_support, _state) in TYPES.items():
    _path = f"dpdm_ta[DPDM_TA_{_name.upper()}]."
    FIELDS[_path + "is_supported"] = _support
    FIELDS.update({_path + x: _state + i for i, x in enumerate(STATE)})
STOCK_LEAVE_CURRENT = (0x5bc, 0x5c0)  # bawaan 1 A, tidak ada di DT X666
MUTANTS = {
    "arus input HVDCP": ("input_current = 2000000",
                         "input_current = 2100000"),
    "arus input TC30": ("input_current = 2400000", "input_current = 2500000"),
    "MIVR TC30": ("mivr_when_detected = true", "mivr_when_detected = false"),
    "tegangan TC30": ("vbus = 7500000", "vbus = 7600000"),
    "urutan jenis": ("(i = 0; i < NR_DPDM_TA; i++) {\n\t\tdpdm_ta_check",
                     "(i = NR_DPDM_TA; i--;) {\n\t\tdpdm_ta_check"),
    "arus saat deteksi": ("DPDM_TA_DETECT_CURRENT\t1000000",
                          "DPDM_TA_DETECT_CURRENT\t2000000"),
    "arus selesai": ("DPDM_TA_LEAVE_CURRENT\t1000000",
                     "DPDM_TA_LEAVE_CURRENT\t500000"),
    "MIVR": ("DPDM_TA_MIVR_GAP\t800000", "DPDM_TA_MIVR_GAP\t700000"),
    "toleransi": ("DPDM_TA_VBUS_TOLERANCE\t1000000",
                  "DPDM_TA_VBUS_TOLERANCE\t1100000"),
    "jumlah percobaan": ("i < 2; i++", "i < 3; i++"),
    "jeda pengukuran": ("msleep(250);\n\treturn", "msleep(200);\n\treturn"),
    "batas VBUS": ("charger_enable_vbus_ovp(pinfo, false)",
                   "charger_enable_vbus_ovp(pinfo, true)"),
    "coba lagi": ("unexpected_leave_cnt < 3", "unexpected_leave_cnt < 4"),
    "batas SOC": ("soc >= pinfo", "soc > pinfo"),
    "jenis charger": ("!= STANDARD_CHARGER", "== CHARGER_UNKNOWN"),
    "kabel dicabut": ("ta->is_cable_out_occur = false;", ";"),
    "arus baterai": ("*ichg = pinfo->data.ta_ac_charger_current",
                     "*ichg = pinfo->data.ac_charger_current"),
    "charger PD": ("pd_type != MTK_PD_CONNECT_PE_READY_SNK_PD30",
                   "pd_type != -1"),
    "D+/D- dilepas": ("ret = ta->desc->set_vbus_high(pinfo->chg1_dev, false);",
                      "ret = 0;"),
}
CHIP_MUTANTS = {
    "jeda HZ": ("msleep(500)", "msleep(400)"),
    "jeda 0,6 V": ("msleep(1800)", "msleep(1000)"),
    "nilai 0,6 V": ("MT6360_DPDM_DP_0V6);", "MT6360_DPDM_HZ);"),
}


class Chip(emu.Kernel):
    """Fungsi D+/D- pada driver MT6360."""

    IGNORED = emu.Kernel.IGNORED | {"___ratelimit"}

    def __init__(self, program, fail):
        super().__init__(program)
        self.fail = fail
        self.dev, info = self.alloc(1024), self.alloc(1024)
        self.put64(self.dev + 0xf0, info)
        self.put64(info + 8, self.alloc(64))

    def k_mt6360_pmu_reg_write(self, _mpi, reg, value, *_):
        bad = len([x for x in self.trace if x[0] == "tulis"]) == self.fail
        self.trace.append(("tulis", reg & 0xff, value & 0xff))
        return -5 if bad else 0

    def k_msleep(self, ms, *_):
        self.trace.append(("jeda", ms & 0xffffffff))

    def run(self, names, high=1):
        for name in names:
            if self.call(name, self.dev, high) < 0:
                return self.trace, "gagal"
        return self.trace, "ok"


class Board(emu.Kernel):
    IGNORED = emu.Kernel.IGNORED | {"___ratelimit", "__pm_stay_awake",
                                    "chr_get_debug_level",
                                    "__pm_relax"}

    def __init__(self, program, offsets, kind, seed, types):
        super().__init__(program)
        self.kind, self.rand = kind, random.Random(seed)
        self.seed, self.raises = seed, 0
        self.offsets, self.last, self.asked = offsets, {}, {}
        self.now, self.unplug_at = 0, None
        self.vbus, self.current, self.soc, self.type = 0, 1500, 50, 0
        self.info = self.alloc(0x2000)
        self.chip = self.alloc(64)
        if isinstance(program, emu.Stock):
            for offset in STOCK_LEAVE_CURRENT:
                self.put32(self.info + offset, 1000000)
        self.put64(self.info + offsets["chg1_dev"], self.chip)
        for name, value in (("data.min_charger_voltage", 4400000),
                            ("data.ta_ac_charger_current", 3150000),
                            ("data.ta_start_battery_soc", 0),
                            ("data.ta_stop_battery_soc", 90)):
            self.put32(self.info + offsets[name], value)
        self.hv, self.pd = 1, 0
        self.flag("enable_hv_charging", 1)
        if isinstance(program, emu.Stock):
            self.call("mtk_hvdcp20_init", self.info)
            self.call("mtk_tc30_init", self.info)
        else:
            self.call("mtk_dpdm_ta_init", self.info, 0)
        for name in TYPES:
            self.flag(self.path(name) + "is_supported", name in types)

    def put32(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<I", value))

    def flag(self, name, value=None):
        addr = self.info + self.offsets[name]
        if value is not None:
            self.uc.mem_write(addr, bytes([value]))
        return self.uc.mem_read(addr, 1)[0]

    def allow(self, hv=None, pd=None):
        self.hv = self.hv if hv is None else hv
        self.pd = self.pd if pd is None else pd
        if isinstance(self.program, emu.Stock):
            self.flag("enable_hv_charging", self.hv and not self.pd)
        else:
            self.flag("enable_hv_charging", self.hv)
            self.put32(self.info + self.offsets["pd_type"], self.pd)

    @staticmethod
    def path(name):
        return f"dpdm_ta[DPDM_TA_{name.upper()}]."

    def setting(self, name, value):
        if self.last.get(name) != value:
            self.last[name] = value
            self.trace.append((name, value))

    def pass_time(self, ms):
        self.now += ms
        if self.unplug_at is not None and self.now >= self.unplug_at:
            self.unplug()

    def unplug(self):
        self.unplug_at, self.vbus, self.type = None, 0, 0
        self.asked["tc30"] = False  # diturunkan driver MT6360
        for name in TYPES:
            self.flag(self.path(name) + "is_cable_out_occur", 1)

    def plug(self, kind):
        self.kind, self.type = kind, OTHER if kind == "usb" else STANDARD
        self.vbus = 5000 + self.rand.randrange(-900, 900)

    def drive(self, line, high):
        """Minta atau lepas tegangan tinggi, 9 V lewat D+/D- atau 7,5 V."""
        if self.asked.get(line, False) == high:
            return  # pelepasan berulang
        self.asked[line] = high
        self.setting(line, high)
        if not self.type:
            return
        self.raises += high
        rand = random.Random(f"{self.seed} {self.raises} {high}")
        ready = self.kind == line or (
            self.kind == "kadang" and rand.random() < .5)
        level = {"hvdcp20": 9000, "tc30": 7500}[line] if high and ready else 5000
        self.vbus = level + rand.choice(
            (0, rand.randrange(-999, 999), 999, -999))
        if high and self.kind == "aneh":
            self.vbus = rand.choice((6000, 6500, 6501, 7000, 7999, 8000, 8001,
                                     8499, 8500, 9999, 10000, 10001, 11000))

    # D+/D- stock terdiri dari tiga langkah, port satu
    def k_charger_dev_set_dp_0_6_v(self, *_):
        self.pass_time(2300)

    def k_charger_dev_set_dp_3_0_v(self, *_):
        return 0

    def k_charger_dev_set_dm_0_6_v(self, *_):
        self.drive("hvdcp20", True)

    def k_charger_dev_set_dp_dm_recover(self, *_):
        self.drive("hvdcp20", False)

    def k_charger_dev_set_hvdcp_9v(self, _dev, high, *_):
        if high & 1:
            self.pass_time(2300)
        self.drive("hvdcp20", bool(high & 1))

    def k_charger_dev_set_tc30_7v5(self, _dev, high, *_):
        self.drive("tc30", bool(high & 1))

    k_charger_dev_set_tc30_gpio_enable = k_charger_dev_set_tc30_7v5

    def k_of_property_read_variable_u32_array(self, *_):
        return -22

    def k_of_find_property(self, *_):
        return 0

    def k_msleep(self, ms, *_):
        ms &= 0xffffffff
        if ms == 250 and not any(self.asked.values()):
            return  # port menunggu VBUS turun, lihat penjelasan di atas
        self.trace.append(("jeda", ms))
        self.pass_time(ms)

    def k_charger_dev_set_mivr(self, _dev, value, *_):
        self.setting("MIVR", value & 0xffffffff)

    def k_charger_dev_set_charging_current(self, _dev, value, *_):
        self.trace.append(("arus", value & 0xffffffff))

    def k_charger_enable_vbus_ovp(self, _info, enable, *_):
        self.setting("batas VBUS", enable & 1)

    def k_wakeup_source_register(self, *_):
        return self.alloc(16)

    def k_battery_get_vbus(self, *_):
        return self.vbus

    def k_charger_get_vbus(self, *_):
        return self.vbus

    def k_battery_get_bat_current(self, *_):
        return self.current * 10

    def k_battery_get_soc(self, *_):
        return self.soc

    def k_mt_get_charger_type(self, *_):
        return self.type

    def poll_stock(self, out):
        """Satu putaran seperti mtk_switch_charging_run pada stock."""
        connected = "mtk_tc30_get_is_connect"
        if self.flag("enable_hv_charging"):
            path = self.path("hvdcp20")
            if self.flag(path + "is_supported") and \
                    self.flag(path + "is_cable_out_occur"):
                self.call("mtk_hvdcp20_plugout_reset", self.info)
            self.call("mtk_tc30_check_charger", self.info)
            if not self.call(connected, self.info) & 1:
                self.call("mtk_hvdcp20_check_charger", self.info)
        self.call("mtk_tc30_start_algotithm", self.info)
        if not self.call(connected, self.info) & 1:
            self.call("mtk_hvdcp20_start_algotithm", self.info)
        for name in ("tc30", "hvdcp20"):
            if self.call(f"mtk_{name}_get_is_connect", self.info) & 1:
                self.call(f"mtk_{name}_set_charging_current", self.info, out,
                          out + 4)

    def poll_port(self, out):
        self.call("mtk_dpdm_ta_check_charger", self.info)
        self.call("mtk_dpdm_ta_start_algorithm", self.info)
        self.call("mtk_dpdm_ta_set_charging_current", self.info, out, out + 4)

    def poll(self):
        out = self.alloc(16)
        stock = isinstance(self.program, emu.Stock)
        (self.poll_stock if stock else self.poll_port)(out)
        return self.i32(out), self.i32(out + 4)


def run(program, offsets, case):
    seed, kind, types, steps = case
    board, out = Board(program, offsets, kind, seed, types), []
    board.plug(kind)
    for step, value in steps:
        board.trace, result = [], None
        if step == "putar":
            result = board.poll()
        elif step == "colok":
            if board.type:
                board.unplug()
            board.plug(value)
        elif step == "cabut":
            board.unplug()
        elif step == "cabut nanti":
            board.unplug_at = board.now + value
        elif step == "turun":
            if board.type:
                board.vbus = value
        elif step == "hv":
            board.allow(hv=value)
        elif step == "pd":
            board.allow(pd=value)
        else:
            setattr(board, step, value)
        out.append((step, value, result, board.trace,
                    *(board.flag(board.path(name) + x) for name in types
                      for x in STATE)))
    return out


def scenarios(count):
    turn, both = ("putar", None), ("tc30", "hvdcp20")
    for kind in both:
        yield 0, kind, both, [turn] * 3 + [("cabut", None), ("colok", kind),
                                           turn]
        yield 0, kind, both, [turn] + [("turun", 5000), turn] * 5
        for soc in (0, 89, 90, 91, 100):
            yield 0, kind, both, [("soc", soc), turn, turn]
            yield 0, kind, both, [turn, ("soc", soc), ("current", 999), turn,
                                  ("current", 1000), turn, ("current", 0),
                                  turn]
    yield 0, "dcp", both, [turn] * 3
    yield 0, "usb", both, [turn] * 2
    rand = random.Random(666)
    kinds = ("tc30", "tc30", "hvdcp20", "hvdcp20", "dcp", "usb", "kadang",
             "aneh")
    for seed in range(count):
        steps = []
        for _ in range(10):
            steps.append(rand.choice((
                turn, turn, ("soc", rand.choice((0, 50, 89, 90, 91, 100))),
                ("current", rand.choice((-500, 0, 499, 999, 1000, 2500))),
                ("hv", rand.randrange(2)), ("pd", rand.choice(PD)),
                ("cabut", None),
                ("cabut nanti", rand.randrange(6000)),
                ("colok", rand.choice(kinds)),
                ("turun", rand.choice((4001, 5000, 5999, 6501, 7999, 8001))))))
            steps.append(turn)
        types = rand.choice((both, both, both[:1], both[1:]))
        yield seed, rand.choice(kinds), types, steps


def compare(stock, port, offsets, cases):
    total = 0
    for case in cases:
        for want, got in zip(run(stock, FIELDS, case),
                             run(port, offsets, case)):
            total += 1 + len(want[3])
            if want != got:
                return f"{case[:3]}\n  stock {want}\n  port  {got}", total
    return None, total


def compare_chip(stock, port):
    raise_stock = ["mt6360_hvdcp20_set_dp_0_6_v", "mt6360_hvdcp20_set_dp_3_0_v",
                   "mt6360_hvdcp20_set_dm_0_6_v"]
    for fail in (None, 0, 1, 2):
        for old, high in ((raise_stock, 1),
                          (["mt6360_hvdcp20_set_dp_dm_recover"], 0)):
            want = Chip(stock, fail).run(old)
            got = Chip(port, fail).run(["mt6360_set_hvdcp_9v"], high)
            if want != got:
                return f"\n  stock {want}\n  port  {got}"
    return None


MUTATE = []


def call_mutate(item):
    return MUTATE[0](item)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("kernel", type=Path)
    parser.add_argument("kernel_out", help="output dengan MTK_DPDM_TA_SUPPORT")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    algo = emu.Stock(args.image, args.symbols, r"^(mtk_|__)?(hvdcp20|tc30)_")
    chip = emu.Stock(args.image, args.symbols, r"^mt6360_hvdcp20_")
    cases = list(scenarios(400))
    table = "\nconst unsigned int x666_offsets[] = {\n" + "".join(
        f"offsetof(struct charger_manager, {x}),\n" for x in FIELDS) + "};\n"
    bad = 0
    with tempfile.TemporaryDirectory(dir=args.kernel_out) as tmp:
        def port(name, source, content):
            path, obj = Path(tmp, name + ".c"), Path(tmp, name + ".o")
            path.write_text(content)
            emu.build_object(args.kernel_out, path, obj, source[:-1] + "o",
                             args.wrapper.split())
            return emu.Port(str(obj))

        def check_algo(name, content):
            program = port(name, ALGO, content + table)
            at = program.addr["x666_offsets"] - emu.PORT_BASE
            offsets = dict(zip(FIELDS, struct.unpack_from(
                f"<{len(FIELDS)}I", program.blob, at)))
            return compare(algo, program, offsets, cases)

        text = {ALGO: (args.kernel / ALGO).read_text(),
                CHIP: (args.kernel / CHIP).read_text()}
        found, events = check_algo("port", text[ALGO])
        print(f"Algoritma sama dengan stock: "
              f"{'TIDAK, ' + found if found else len(cases)} skenario, "
              f"{events} kejadian", flush=True)
        if found:
            return 1
        broken = compare_chip(chip, port("chip", CHIP, text[CHIP]))
        print(f"D+/D- MT6360 sama dengan stock: {broken or 'ya'}", flush=True)
        if found or broken:
            return 1
        todo = [(ALGO, *x) for x in MUTANTS.items()]
        todo += [(CHIP, *x) for x in CHIP_MUTANTS.items()]
        for source, name, (old, _) in todo:
            if text[source].count(old) != 1:
                sys.exit(f"mutasi '{name}' tidak cocok dengan source")

        def mutate(item):
            i, (source, name, (old, new)) = item
            content = text[source].replace(old, new)
            if source == ALGO:
                return name, bool(check_algo(f"m{i}", content)[0])
            return name, bool(compare_chip(chip, port(f"m{i}", source,
                                                      content)))

        MUTATE.append(mutate)  # diwariskan ke proses anak lewat fork
        with multiprocessing.get_context("fork").Pool(args.jobs) as pool:
            for name, found in pool.imap(call_mutate, enumerate(todo)):
                print(f"Mutasi {name}: {'terdeteksi' if found else 'LOLOS'}",
                      flush=True)
                bad += not found
    print("GAGAL" if bad else f"OK, {len(todo)} mutasi terdeteksi")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
