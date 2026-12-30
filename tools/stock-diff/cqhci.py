#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji CQE eMMC menyala lagi setelah suspend saat HALT masih aktif.

Controller MediaTek mempertahankan bit HALT walaupun CQE dimatikan. Bila
__cqhci_enable() tidak membersihkannya, semua perintah berikutnya timeout.
"""
import argparse
import struct
import sys
import tempfile
from pathlib import Path

import emu

CFG, CTL, IS_ENABLE = 0x08, 0x0c, 0x14
ENABLE, HALT = 1, 1
FIX = """	if (cqhci_readl(cq_host, CQHCI_CTL) & CQHCI_HALT)
		cqhci_writel(cq_host, 0, CQHCI_CTL);

"""


class Host(emu.Kernel):
    """Register CQHCI berupa memori biasa, jadi HALT tetap tersimpan."""

    def k_cqhci_crypto_enable(self, *_):
        return 0


def run(program, halted):
    host = Host(program)
    regs, mmc, ops = (host.alloc(0x1000) for _ in range(3))
    cq_host = host.alloc(0x400)
    for i, value in enumerate((ops, regs, mmc)):
        host.put64(cq_host + 8 * i, value)
    host.uc.mem_write(regs + CTL, struct.pack("<I", HALT if halted else 0))
    host.call("__cqhci_enable", cq_host)
    return tuple(host.i32(regs + r) & 0xffffffff
                 for r in (CFG, CTL, IS_ENABLE))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("build", type=Path)
    parser.add_argument("image", help="Image stock")
    parser.add_argument("symbols", help="simbol stock")
    parser.add_argument("--wrapper", default="", help="pembungkus toolchain")
    args = parser.parse_args()
    source = args.kernel / "drivers/mmc/host/cqhci.c"
    text = source.read_text()
    if text.count(FIX) != 1:
        raise SystemExit("perbaikan HALT tidak ditemukan di source")
    programs = {"stock": emu.Stock(args.image, args.symbols,
                                   r"^__cqhci_enable|^cqhci_set_irqs")}
    with tempfile.TemporaryDirectory(dir=args.build) as tmp:
        for name, code in (("port", text), ("tanpa perbaikan",
                                            text.replace(FIX, ""))):
            src, obj = Path(tmp, "cqhci.c"), Path(tmp, "cqhci.o")
            src.write_text(code)
            emu.build_object(args.build, src, obj, "drivers/mmc/host/cqhci.o",
                             args.wrapper.split())
            programs[name] = emu.Port(obj)
    failed = 0
    expected = {h: run(programs["stock"], h) for h in (False, True)}
    for name, program in programs.items():
        result = {h: run(program, h) for h in (False, True)}
        clean = all(cfg & ENABLE and not ctl & HALT and irq
                    for cfg, ctl, irq in result.values())
        same = result == expected
        ok = (clean and same) != (name == "tanpa perbaikan")
        failed += not ok
        print(f"{name}: HALT sesudah enable = {result[True][1] & HALT}, "
              f"{'sesuai harapan' if ok else 'SALAH'}")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
