# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
"""HD-курсоры: конвертер PNG-апскейлов cursor01/02 (1024x1024 RGBA) в .sba.

.sba — обычный TGA 2.0: 32bpp BGRA, начало координат внизу (bottom-up), с футером.
Готовые файлы кладутся в payload\\Elements\\Interface\\Cursors, а с --apply — и в игру.
"""
import argparse
import struct
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE.parent / "payload" / "Elements" / "Interface" / "Cursors"
CURSORS = ["cursor01", "cursor02"]
DEFAULT_SRC = Path.home() / "Desktop" / "123" / "new"
TGA_FOOTER = b"\x00" * 8 + b"TRUEVISION-XFILE.\x00"


def save_tga(im, path):
    w, h = im.size
    hdr = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 0x08)
    raw = im.convert("RGBA").tobytes("raw", "BGRA")
    stride = w * 4
    data = bytearray(w * h * 4)
    for y in range(h):                      # descriptor 0x08: строки хранятся снизу вверх
        data[y * stride:(y + 1) * stride] = raw[(h - 1 - y) * stride:(h - y) * stride]
    Path(path).write_bytes(hdr + bytes(data) + TGA_FOOTER)


def main():
    ap = argparse.ArgumentParser(description="PNG-курсоры -> .sba (TGA)")
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC, help="папка с cursor01.png / cursor02.png")
    ap.add_argument("--apply", action="store_true", help="скопировать также в папку игры")
    args = ap.parse_args()
    PAYLOAD.mkdir(parents=True, exist_ok=True)
    for name in CURSORS:
        im = Image.open(args.src / (name + ".png"))
        if im.mode != "RGBA" or im.size[0] != im.size[1]:
            raise SystemExit(f"{name}.png: нужен квадратный RGBA, получено {im.mode} {im.size}")
        out = PAYLOAD / (name + ".sba")
        save_tga(im, out)
        print(f"{name}: {im.size[0]}x{im.size[1]} -> {out.stat().st_size} байт")
        if args.apply:
            game = HERE.parent.parent
            dst = game / "Elements" / "Interface" / "Cursors" / (name + ".sba")
            dst.parent.mkdir(parents=True, exist_ok=True)
            save_tga(im, dst)


if __name__ == "__main__":
    main()
