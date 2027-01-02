#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Pilih modul yang dibutuhkan X666 dan susun direktori x666/ untuk ramdisk.

Modul dipilih bila cocok dengan node aktif di DTB gabungan atau tercantum di
modules.add. Ketergantungannya ikut dibawa. modules.skip menang atas keduanya.
modinit.c memuat modul menurut urutan modules.load. modules.first,
modules.order dan modules.last hanya mengatur urutan modul yang sudah terpilih.
"""
import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def read_list(path):
    rows = (line.split("#")[0].strip() for line in path.read_text().splitlines())
    return [row for row in rows if row]


def compatibles(dtb):
    """Semua compatible pada node yang aktif beserta induk yang aktif."""
    text = subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", dtb], check=True,
                          stdout=subprocess.PIPE, text=True).stdout
    found, stack = set(), []
    for line in text.splitlines():
        line = line.strip()
        if line.endswith("{"):
            stack.append({"on": True, "names": []})
        elif line.startswith("};"):
            node = stack.pop()
            if node["on"]:
                target = stack[-1]["names"] if stack else found
                (target.extend if stack else target.update)(node["names"])
        elif stack and line.startswith("status ="):
            stack[-1]["on"] = "okay" in line or '"ok"' in line
        elif stack and line.startswith("compatible ="):
            stack[-1]["names"] += re.findall(r'"([^"]*)"', line)[0].split("\\0")
    return found


def modinfo(path):
    out = {}
    for row in subprocess.run(["modinfo", "-0", path], check=True,
                              stdout=subprocess.PIPE).stdout.split(b"\0"):
        key, _, value = row.decode(errors="replace").partition("=")
        out.setdefault(key, []).append(value.strip())
    return out


def matches(aliases, names):
    for alias in aliases:
        if alias.startswith("of:") and "C" in alias:
            # of:N*T*Cvendor,chip atau of:N*T*Cvendor,chipC*
            want = alias.split("C", 1)[1].removesuffix("C*")
            hit = fnmatch.filter(names, want)
            if hit:
                return hit[0]
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("dtb", help="DTB yang sudah digabung dengan DTBO stock")
    parser.add_argument("lists", type=Path, help="direktori modules.add dan modules.skip")
    parser.add_argument("out", type=Path)
    parser.add_argument("--strip", default="llvm-strip")
    args = parser.parse_args()

    paths = {}
    order = []
    sources = [args.lab / "obj/mgk", args.lab / "obj/kernel_device_modules-6.12"]
    for base in sources:
        rows = (base / "modules.order").read_text().splitlines()
        for row in rows:
            path = (args.lab / "obj/mgk" / row).resolve().with_suffix(".ko")
            paths[path.stem.replace("-", "_")] = path
            order.append(path.stem.replace("-", "_"))
    for row in (args.lab / "obj/vendor.order").read_text().splitlines():
        path = (args.lab / "obj/mgk" / row).resolve().with_suffix(".ko")
        paths[path.stem.replace("-", "_")] = path
        order.append(path.stem.replace("-", "_"))
    # Modul GKI yang tidak dibangun ulang bersama konfigurasi MediaTek.
    for row in (args.lab / "kernel/modules.order").read_text().splitlines():
        path = (args.lab / "kernel" / row).with_suffix(".ko")
        name = path.stem.replace("-", "_")
        if name not in paths:
            paths[name] = path
            order.append(name)

    info = {name: modinfo(path) for name, path in paths.items()}
    names = compatibles(args.dtb)
    add = [x.replace("-", "_") for x in read_list(args.lists / "modules.add")]
    skip = [x.replace("-", "_") for x in read_list(args.lists / "modules.skip")]
    first = [x.replace("-", "_") for x in read_list(args.lists / "modules.first")]
    last = [x.replace("-", "_") for x in read_list(args.lists / "modules.last")]
    chain = [x.replace("-", "_") for x in read_list(args.lists / "modules.order")]
    unknown = [x for x in add + skip + first + chain + last if x not in paths]
    if unknown:
        sys.exit("Tidak ada modul bernama: " + " ".join(unknown))

    why = {}
    for name in order:
        hit = matches(info[name].get("alias", []), names)
        if hit:
            why[name] = f"dt {hit}"
    for name in add:
        why.setdefault(name, "daftar")
    for name in skip:
        why.pop(name, None)

    load, seen = [], set()

    def visit(name, parents=()):
        if name in seen:
            return
        if name in parents:
            sys.exit("Ketergantungan melingkar: " + " ".join((*parents, name)))
        deps = [d for row in info[name].get("depends", []) for d in row.split(",") if d]
        for dep in deps:
            dep = dep.replace("-", "_")
            if dep in skip:
                sys.exit(f"{name} membutuhkan {dep} yang dilewati")
            visit(dep, (*parents, name))
        if name in chain[1:]:
            visit(chain[chain.index(name) - 1], (*parents, name))
        # Modul yang diminta dimuat lebih dulu bila ikut dikemas.
        for row in info[name].get("softdep", []):
            for dep in row.partition("post:")[0].replace("pre:", " ").split():
                dep = dep.removesuffix(".ko").replace("-", "_")
                if dep in why and dep not in parents:
                    visit(dep, (*parents, name))
        seen.add(name)
        load.append(name)
        why.setdefault(name, f"untuk {parents[-1]}" if parents else "")

    missing = [x for x in first + chain + last if x not in why]
    if missing:
        sys.exit("Modul yang diatur urutannya tidak terpilih: " + " ".join(missing))
    for name in [*first, *(x for x in order if x not in last), *last]:
        if name in why:
            visit(name)
    if load[-len(last):] != last:
        sys.exit("Modul di modules.last dibutuhkan modul lain")

    target = args.out / "x666"
    shutil.rmtree(args.out, ignore_errors=True)
    target.mkdir(parents=True)
    for name in load:
        shutil.copyfile(paths[name], target / paths[name].name)
    subprocess.run([args.strip, "--strip-debug", *sorted(target.glob("*.ko"))], check=True)
    (target / "modules.load").write_text("".join(paths[n].name + "\n" for n in load))
    (args.out / "why.json").write_text(json.dumps(
        {n: [why[n], (target / paths[n].name).stat().st_size] for n in load},
        indent=1))
    print(f"{len(load)} modul dari {len(paths)}, "
          f"{sum(x.stat().st_size for x in target.iterdir())} bita")


if __name__ == "__main__":
    main()
