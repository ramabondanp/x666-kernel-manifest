#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Uji pengiriman firmware sentuh saat tidak ada lagi memori berurutan."""
import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

import load


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Image kernel HP")
    parser.add_argument("init", type=Path)
    parser.add_argument("end", type=Path)
    parser.add_argument("fake", type=Path, help="keluaran vm/fake.sh")
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    load.NODES += '/ { touch-vm { compatible = "x666,touch-vm"; }; };\n'
    with tempfile.TemporaryDirectory() as name:
        shutil.copyfile(args.fake / "touch_vm.ko", Path(name) / "touch_vm.ko")
        (Path(name) / "modules.load").write_text("touch_vm.ko\n")
        sys.argv = ["load.py", *map(str, (args.image, args.init, args.end, name)),
                    "--log", str(args.log), "--timeout", "90"]
        failed = load.main()
    text = args.log.read_text()
    print("\n".join(re.findall(r"touch-vm: .*", text)))
    if "touch-vm: LULUS" not in text:
        failed = True
    print("GAGAL" if failed else "LULUS")
    return failed


if __name__ == "__main__":
    sys.exit(main())
