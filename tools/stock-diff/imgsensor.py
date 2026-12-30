#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bandingkan driver sensor kamera X666 dengan kernel stock.

Yang harus sama: semua tulisan I2C beserta kecepatannya, jeda, nilai balik,
isi struktur keluaran dan data kalibrasi. Jumlah pembacaan I2C tidak
dibandingkan karena tidak mengubah keadaan sensor.
"""
import argparse
import random
import re
import struct
import sys
import tempfile
from pathlib import Path

import emu

ROOT = "drivers/misc/mediatek/imgsensor/src/common/v1_1"
LPJ, HZ = 4_000_000, 250
# Nomor fitur dari enum ACDK_SENSOR_FEATURE_ENUM
SHUTTER, GAIN, SET_REG, GET_REG, VIDEO_MODE = 3004, 3006, 3011, 3012, 3028
AE_STATUS, CHECK_ID, FLICKER, PATTERN = 3037, 3041, 3042, 3043
SCENARIO_FPS, FPS, SHUTTER_FRAME = 3058, 3079, 3094
SUSPEND, RESUME, FOURCELL, SET_SYNC, Y_AVERAGE = 3103, 3104, 3109, 3118, 3132
PLAIN = (3002, 3003, 3026, 3062, 3116, 3117, 3125, 3126, 3131)
BY_SCENARIO = (3059, 3081, 3089, 3111, 3119, 3128, 3129, 3130, 3133, 3134,
               3135, 3137, 3138)
OTP_REGS = {0x0313, 0x0a69, 0x0a6a}

SENSORS = {
    "S5KJN1": {
        "dir": "s5kjn1p740", "id": 0x38e1, "addr": (0x20, 0x5a),
        "modes": 8, "extra": (3082, 3086), "own": r"s5kjn1p740_",
        "mutants": {
            "batas shutter panjang": ("LONG_SHUTTER\t\t0xfffc",
                                      "LONG_SHUTTER\t\t0xfffe"),
            "margin": ("S5KJN1_MARGIN\t\t\t4", "S5KJN1_MARGIN\t\t\t5"),
            "gain mode 50 MP": ("== MSDK_SCENARIO_ID_CUSTOM3)\n\t\tmax",
                                "== MSDK_SCENARIO_ID_CUSTOM2)\n\t\tmax"),
            "alamat kedua": ("{ 0x20, 0x5a }", "{ 0x20, 0x5b }"),
            "panjang burst": ("BURST_REGS\t\t255", "BURST_REGS\t\t254"),
            "alamat EEPROM": ("0x1a41", "0x1a42"),
            "flicker 15 fps": ("fps == 150)\n\t\tfps = 146",
                               "fps == 150)\n\t\tfps = 147"),
            "orientasi": ("ORIENTATION, IMAGE_HV_MIRROR",
                          "ORIENTATION, IMAGE_H_MIRROR"),
            "titik PDAF": ("{13, 12}", "{12, 13}"),
            "jeda init": ("usleep_range(5000, 5100)",
                          "usleep_range(4000, 5100)"),
        },
    },
    "GC08A3": {
        "dir": "gc08a3p740", "id": 0x08a3, "addr": (0x24, 0x25),
        "modes": 5, "extra": (), "own": r"gc08a3p740_|gc08a3_|otp_eeprom_",
        "mutants": {
            "frame ganjil": ("frame_length & ~1", "frame_length"),
            "margin": ("GC08A3_MARGIN\t\t\t16", "GC08A3_MARGIN\t\t\t15"),
            "gain": ("gain << 4", "gain << 3"),
            "grup OTP kedua": ("0x5158", "0x5150"),
            "checksum OTP": ("MODULE_SIZE - 1; i++", "MODULE_SIZE - 2; i++"),
            "mode foto": ("mipi_rate = 280800000", "mipi_rate = 268800000"),
            "batas frame": ("FRAME_LENGTH\t\t0xfffe", "FRAME_LENGTH\t\t0xffff"),
        },
    },
    "GC6133": {
        "dir": "gc6133p740", "id": 0xba, "addr": (0x80,),
        "modes": 5, "extra": (AE_STATUS, Y_AVERAGE), "own": r"gc6133p740",
        "mutants": {
            "register": ("{0x33, 0x10}", "{0x33, 0x11}"),
            "rata-rata cahaya": ("Y_AVERAGE\t0x93", "Y_AVERAGE\t0x94"),
            "kecepatan I2C": ("I2C_SPEED\t400", "I2C_SPEED\t100"),
        },
    },
}


def noise(*key):
    """Byte semu yang tetap untuk tiap kunci."""
    return random.Random(repr(key)).randrange(256)


class Board(emu.Kernel):
    IGNORED = emu.Kernel.IGNORED | {
        "_raw_spin_lock", "_raw_spin_unlock", "_raw_spin_lock_irqsave",
        "_raw_spin_unlock_irqrestore", "full_product_device_info"}

    def __init__(self, program, sensor, address, seed, otp_flag):
        super().__init__(program)
        self.sensor, self.address, self.seed = sensor, address, seed
        self.regs, self.otp_flag = {}, otp_flag
        self.otp_base, self.otp_next, self.frames = 0, 0, 0
        if isinstance(program, emu.Stock):
            self.put64(program.addr["loops_per_jiffy"], LPJ)
        slot = self.alloc(8)
        name = SENSORS[sensor]["dir"].upper() + "_MIPI_RAW_SensorInit"
        self.call(name, slot)
        base = self.u64(slot)
        self.func = [self.u64(base + 8 * i) for i in range(6)]
        self.para, self.length = self.alloc(64), self.alloc(8)
        self.out = self.alloc(0x2100)

    # Perangkat I2C
    def _otp(self):
        """Isi memori GC08A3, satu byte untuk tiap pembacaan 0x0a6c."""
        index, self.otp_next = self.otp_next, self.otp_next + 1
        if self.otp_base == 0x15a0:
            return self.otp_flag
        data = [noise(self.seed, self.otp_base, i) for i in range(7)]
        if self.otp_base in (0x15c0, 0x5118) and index == 7:
            return (sum(data) + (self.seed % 5 == 0)) & 0xff
        return noise(self.seed, self.otp_base, index)

    def _read(self, send, size, recv, count, dev):
        addr = int.from_bytes(self.uc.mem_read(send, size), "big")
        spec = SENSORS[self.sensor]
        if dev == 0xa0:
            data = bytes(noise(self.seed, addr + i) for i in range(count))
        elif dev != self.address:
            return -1 & emu.MASK
        elif addr == 0x0a6c:
            data = bytes([self._otp()])
        elif addr == 0x0005:
            self.frames += 1
            data = bytes([0xff if self.frames % (self.seed % 9 + 1) == 0
                          else self.frames & 0x7f])
        else:
            chip = {"S5KJN1": (0, 1), "GC08A3": (0x3f0, 0x3f1),
                    "GC6133": (None, 0xf0)}[self.sensor]
            value = spec["id"].to_bytes(2, "big")
            data = bytes([value[chip.index(addr)] if addr in chip
                          else noise(self.seed, addr)])
        self.uc.mem_write(recv, data)
        return 0

    def k_iReadRegI2C(self, send, size, recv, count, dev, *_):
        return self._read(send, size & 0xffff, recv, count & 0xffff,
                          dev & 0xffff)

    def k_iReadRegI2CTiming(self, send, size, recv, count, dev, _speed):
        return self._read(send, size & 0xffff, recv, count & 0xffff,
                          dev & 0xffff)

    def _write(self, kind, buf, size, dev, speed):
        data = bytes(self.uc.mem_read(buf, size))
        self.trace.append((kind, dev, speed, data.hex()))
        if len(data) == 3:
            reg = int.from_bytes(data[:2], "big")
            self.regs[reg] = data[2]
            if reg in OTP_REGS:
                self.otp_base = (self.regs.get(0x0a69, 0) << 8
                                 | self.regs.get(0x0a6a, 0))
                self.otp_next = 0
        return 0

    def k_iWriteRegI2C(self, buf, size, dev, *_):
        return self._write("tulis", buf, size & 0xffff, dev & 0xffff, None)

    def k_iWriteRegI2CTiming(self, buf, size, dev, speed, *_):
        return self._write("tulis", buf, size & 0xffff, dev & 0xffff,
                           speed & 0xffff)

    def k_iBurstWriteReg_multi(self, buf, size, dev, per, speed, *_):
        return self._write(("burst", per & 0xffff), buf, size & 0xffffffff,
                           dev & 0xffff, speed & 0xffff)

    # Jeda dijumlahkan karena mdelay stock tersusun dari beberapa bagian
    def _delay(self, us):
        if self.trace and self.trace[-1][0] == "jeda us":
            us += self.trace.pop()[1]
        self.trace.append(("jeda us", us))

    def k___delay(self, cycles, *_):
        self._delay(round(cycles * 2**32 / LPJ / HZ / 0x10c7))

    def k___const_udelay(self, xloops, *_):
        self._delay(round(xloops / 0x10c7))

    def k_usleep_range(self, low, *_):
        self._delay(low)

    def k_memcpy(self, dst, src, size, *_):
        if size:
            self.uc.mem_write(dst, bytes(self.uc.mem_read(src, size)))
        return dst

    def k_memset(self, dst, value, size, *_):
        self.uc.mem_write(dst, bytes([value & 0xff]) * size)
        return dst

    k___memcpy, k___memset = k_memcpy, k_memset

    # Panggilan dari kerangka kerja kamera
    def feature(self, number, para=b""):
        self.uc.mem_write(self.para, (para + b"\xa5" * 64)[:64])
        self.uc.mem_write(self.length, struct.pack("<I", 64))
        self.uc.mem_write(self.out, b"\x5a" * 0x2100)
        self.call(self.func[3], number, self.para, self.length)
        return (bytes(self.uc.mem_read(self.para, 64)).hex(),
                self.i32(self.length),
                bytes(self.uc.mem_read(self.out, 0x2100)).rstrip(b"\x5a"))

    def do(self, action, *args):
        two = struct.pack("<QQ", args[0] if args else 0, self.out)
        if action == "open":
            return self.call(self.func[0])
        if action in ("info", "resolusi"):
            size = 0x120
            self.uc.mem_write(self.out, b"\x5a" * size)
            if action == "info":
                ret = self.call(self.func[1], args[0], self.out, 0)
            else:
                ret = self.call(self.func[2], self.out)
            return ret, bytes(self.uc.mem_read(self.out, size)).hex()
        if action == "control":
            return self.call(self.func[4], args[0], 0, 0)
        if action == "close":
            return self.call(self.func[5])
        if action == "otp":
            return self._read_region()
        if action == CHECK_ID:
            mark = len(self.trace)
            ident = self.feature(CHECK_ID)[0][:8]
            del self.trace[mark:]  # port membaca OTP dalam satu sesi
            return ident
        if action in PLAIN:
            return self.feature(action)
        if action in (SHUTTER_FRAME, SCENARIO_FPS):
            return self.feature(action, struct.pack("<QQ", *args))
        if action in (SHUTTER, GAIN, VIDEO_MODE, FPS, SET_SYNC, RESUME):
            return self.feature(action, struct.pack("<Q", args[0]))
        if action == FOURCELL:
            return self.feature(action, two)
        if action in (SET_REG, GET_REG):
            return self.feature(action, struct.pack("<II", *args))
        if action in (FLICKER, PATTERN):
            return self.feature(action, bytes([args[0]]) + b"\0" * 7)
        return self.feature(action, two)

    def _read_region(self):
        name = "gc08a3_read_region"
        out = []
        for addr, size in ((0x15c0, 1), (0x5118, 1), (0x15a0, 1), (0x1600, 22),
                           (0x16b0, 1868), (0x16b0, 1869)):
            self.uc.mem_write(self.out, b"\x5a" * 0x800)
            ret = self.call(name, 0, addr, self.out, size)
            out.append((ret, bytes(self.uc.mem_read(self.out, 0x800))))
        return out


def scenarios(sensor, count):
    spec = SENSORS[sensor]
    modes = spec["modes"]
    fixed = [("open",), ("resolusi",), ("info", 0), ("info", 1), (CHECK_ID,),
             ("close",), (SUSPEND, 0), ("control", modes + 1)]
    fixed += [("control", i) for i in range(modes)]
    fixed += [(n,) for n in PLAIN]
    fixed += [(n, i) for n in BY_SCENARIO + spec["extra"] for i in range(8)]
    if sensor == "GC08A3":
        fixed += [("otp",)]
    if sensor == "S5KJN1":
        fixed += [(FOURCELL, 0), (FOURCELL, 1), ("control", 0), (FLICKER, 1),
                  (VIDEO_MODE, 150), (VIDEO_MODE, 300), (3002,)]
    for flag in (1, 7, 0):
        for address in spec["addr"]:
            yield address, 3, flag, fixed
        # Sensor tidak terpasang
        yield 0x11, 3, flag, [("open",), (CHECK_ID,), ("open",)]
        yield spec["addr"][0], 5, flag, fixed
    if sensor == "GC6133":
        return
    rand = random.Random(sensor)
    lines = (0, 1, 2, 3, 4, 100, 1188, 2270, 2532, 2533, 3482, 4050, 4051,
             9000, 30000, 65510, 65518, 65519, 65530, 65531, 65532)
    long = (65533, 65535, 65536, 100000, 1234567, 3200000)
    fps = (100, 146, 150, 200, 240, 300, 600, 1200)

    def step():
        kind = rand.randrange(12)
        if kind < 4:
            return (SHUTTER, rand.choice(lines + long * (kind == 0)))
        return [
            (GAIN, rand.choice((0, 63, 64, 65, 200, 1023, 1024, 1025, 4095,
                                4096, 4097, 65535))),
            (FLICKER, rand.randrange(2)),
            (SCENARIO_FPS, rand.randrange(modes + 1), rand.choice(fps)),
            (SHUTTER_FRAME, rand.choice(lines), rand.choice(lines)),
            rand.choice(((SUSPEND, 0), (RESUME, 0), (RESUME, 5000),
                         (FPS, rand.choice(fps)),
                         (VIDEO_MODE, rand.choice(fps + (0,))))),
            ("control", rand.randrange(modes)),
            rand.choice(((PATTERN, 1), (PATTERN, 0), (SET_REG, 0x301, 0x7f),
                         (GET_REG, 0x3344, 0), (SET_SYNC, 2), (3117,))),
            (3002,),
        ][kind - 4]

    for seed in range(count):
        # Mode khusus stock memakai ulang orientasi mode sebelumnya
        steps = [("open",), ("control", 0), ("control", rand.randrange(modes))]
        for _ in range(25):
            steps += [step(), (3002,)]
        yield rand.choice(spec["addr"]), seed, 1, steps


def run(program, sensor, case):
    address, seed, flag, steps = case
    board = Board(program, sensor, address, seed, flag)
    out = []
    for item in steps:
        board.trace = []
        result = board.do(*item)
        out.append((item, result, board.trace))
    out.append(("register", board.regs, []))
    return out


def compare(stock, port, sensor, cases):
    events = 0
    for number, case in enumerate(cases):
        want, got = run(stock, sensor, case), run(port, sensor, case)
        for one, two in zip(want, got):
            events += 1 + len(one[2])
            if one != two:
                text = f"kasus {number} {case[:3]} langkah {one[0]}"
                same = 0
                if isinstance(one[2], list) and one[1] == two[1]:
                    pairs = zip(one[2], two[2])
                    same = next((i for i, (x, y) in enumerate(pairs)
                                 if x != y), min(len(one[2]), len(two[2])))
                for name, item in (("stock", one), ("port ", two)):
                    text += (f"\n  {name} {str(item[1])[:500]} "
                             f"{str(item[2][same:same + 4])[:400]}")
                return text, events
    return None, events


def find_hash(symbols, sensor):
    """Hash LTO dari berkas driver, diambil dari open() terdekat."""
    init = SENSORS[sensor]["dir"].upper() + "_MIPI_RAW_SensorInit"
    table = [x.split() for x in Path(symbols).read_text().splitlines()]
    table = [(int(x[0], 16), x[2]) for x in table if len(x) == 3]
    start = next(a for a, n in table if n == init)
    return min((a - start, n.split("$")[1]) for a, n in table
               if re.fullmatch(r"open\$[0-9a-f]+", n) and a > start)[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Image stock tanpa kompresi")
    parser.add_argument("symbols", help="keluaran nm dari ELF stock")
    parser.add_argument("kernel", type=Path)
    parser.add_argument("kernel_out", help="direktori output kernel")
    parser.add_argument("--wrapper", default="", help="awalan perintah clang")
    parser.add_argument("--sensor", choices=SENSORS, action="append")
    args = parser.parse_args()
    bad = 0
    for sensor in args.sensor or SENSORS:
        spec = SENSORS[sensor]
        stock = emu.Stock(args.image, args.symbols,
                          rf"\${find_hash(args.symbols, sensor)}$"
                          rf"|^({spec['own']}|table_write_cmos_sensor)"
                          r"|P740_MIPI_RAW_SensorInit$"
                          r"|^(preview|set_shutter|set_max_framerate"
                          r"|set_mirror_flip|get_imgsensor_id)$")
        source = f"{ROOT}/{spec['dir']}_mipi_raw/{spec['dir']}mipiraw_Sensor.c"
        text = (args.kernel / source).read_text()
        cases = list(scenarios(sensor, 40))
        with tempfile.TemporaryDirectory(dir=args.kernel_out) as tmp:
            def port(name, content):
                path, obj = Path(tmp, name + ".c"), Path(tmp, name + ".o")
                path.write_text(content)
                emu.build_object(args.kernel_out, path, obj,
                                 source[:-1] + "o", args.wrapper.split())
                return emu.Port(str(obj))

            found, events = compare(stock, port("port", text), sensor, cases)
            print(f"{sensor} sama dengan stock: "
                  f"{'TIDAK, ' + found if found else len(cases)}"
                  f" ({events} kejadian)", flush=True)
            if found:
                bad += 1
                continue
            for i, (name, (old, new)) in enumerate(spec["mutants"].items()):
                if text.count(old) != 1:
                    sys.exit(f"mutasi '{name}' tidak cocok dengan source")
                found, _ = compare(stock, port(f"m{i}", text.replace(old, new)),
                                   sensor, cases)
                print(f"  mutasi {name}: "
                      f"{'terdeteksi' if found else 'LOLOS'}", flush=True)
                bad += not found
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
