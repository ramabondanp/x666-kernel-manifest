#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cari perangkat DT yang menunggu pemasok tanpa driver.

Driver core menahan perangkat seperti itu sampai batas deferred probe habis,
yaitu sepuluh detik setelah modul terakhir. Layar X666 pernah gelap selama itu.
"""
import re
import struct
import sys
from pathlib import Path

CELLS = {"clocks": "#clock-cells", "interconnects": "#interconnect-cells", "iommus": "#iommu-cells",
         "mboxes": "#mbox-cells", "io-channels": "#io-channel-cells", "dmas": "#dma-cells",
         "power-domains": "#power-domain-cells", "hwlocks": "#hwlock-cells", "extcon": None,
         "nvmem-cells": "#nvmem-cell-cells", "phys": "#phy-cells", "wakeup-parent": None,
         "pwms": "#pwm-cells", "resets": "#reset-cells", "leds": None, "backlight": None, "panel": None}
# Dibuat kernel sendiri tanpa platform driver.
BUILTIN = {"fixed-clock", "fixed-factor-clock", "arm,gic-v3", "syscon"}
# MFD membuat perangkat ini tanpa node DT, jadi induknya yang dianggap pemasok.
KNOWN = {"mediatek,mt6360-regulator"}


class Node:
    def __init__(self, name, parent):
        self.name, self.parent, self.props, self.children = name, parent, {}, []
        if parent:
            parent.children.append(self)

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def words(self, name):
        value = self.props.get(name, b"")
        return struct.unpack(f">{len(value) // 4}I", value[:len(value) // 4 * 4])

    def compatible(self):
        return [x for x in self.props.get("compatible", b"").decode().split("\0") if x]

    def device(self):
        node = self
        while node and not node.compatible():
            node = node.parent
        return node

    def available(self):
        return self.props.get("status", b"okay").rstrip(b"\0") in (b"okay", b"ok") and (
            not self.parent or self.parent.available())


def parse(blob):
    at, strings = struct.unpack(">II", blob[8:16])
    node = None
    while True:
        tag, = struct.unpack(">I", blob[at:at + 4])
        at += 4
        if tag == 1:
            end = blob.index(0, at)
            node = Node(blob[at:end].decode(), node)
            at = (end + 4) & ~3
        elif tag == 2:
            if not node.parent:
                return node
            node = node.parent
        elif tag == 3:
            size, name = struct.unpack(">II", blob[at:at + 8])
            at += 8
            name = blob[strings + name:blob.index(0, strings + name)].decode()
            node.props[name] = blob[at:at + size]
            at = (at + size + 3) & ~3


def suppliers(node, handles):
    for name in node.props:
        if re.fullmatch(r"pinctrl-[0-8]|.*-supply", name):
            cells = None
        elif re.search(r"(^|-)gpios?$", name):
            cells = "#gpio-cells"
        elif name in CELLS:
            cells = CELLS[name]
        else:
            continue
        values, at = node.words(name), 0
        while at < len(values):
            target = handles.get(values[at])
            at += 1
            if target:
                yield target
                at += (target.words(cells) or [0])[0] if cells else 0


def main():
    dtb, kernel, modules = map(Path, sys.argv[1:])
    text = set()
    for path in [kernel, *modules.glob("*.ko")]:
        text.update(re.findall(rb"[\x20-\x7e]{4,}", path.read_bytes()))
    nodes = list(parse(dtb.read_bytes()).walk())
    handles = {x.words("phandle")[0]: x for x in nodes if x.words("phandle")}

    def driver(node):
        return any(x in BUILTIN | KNOWN or x.encode() in text for x in node.compatible())

    bad = set()
    for node in nodes:
        user = node.device()
        if not user or not user.parent or not node.available() or not driver(user):
            continue
        for target in suppliers(node, handles):
            supplier = target.device()
            if supplier and supplier.parent and supplier is not user and supplier.available() \
                    and not driver(supplier):
                bad.add((user.name, supplier.name, supplier.compatible()[0]))
    for user, supplier, name in sorted(bad):
        print(f"{user} menunggu {supplier} ({name}) yang tidak punya driver")
    print("Pemasok DT", "GAGAL" if bad else "lengkap")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
