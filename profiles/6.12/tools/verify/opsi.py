#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Gagal bila Kconfig menghapus atau mengubah opsi yang diminta.

Alat yang hilang, misalnya Rust, mematikan opsi tanpa pesan.
"""
import re
import sys
from pathlib import Path

LINE = re.compile(r"^(?:(CONFIG_\w+)=(.*)|# (CONFIG_\w+) is not set)$", re.M)


def read(path):
    return {m[1] or m[3]: m[2] or "n" for m in LINE.finditer(Path(path).read_text())}


config, requested = map(read, sys.argv[1:])
wrong = [f"{name}={value} menjadi {config.get(name, 'tidak ada')}"
         for name, value in requested.items() if config.get(name, "n") != value]
if wrong:
    sys.exit("Opsi kernel tidak terpenuhi:\n" + "\n".join(wrong))
