# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
"""Конвертер 2x-апскейлов меню (PNG) в игровые вырезки .sba (TGA 32bpp BGRA).

.sba — это обычный TGA 2.0: 18-байтный заголовок (без сжатия, 32bpp),
пиксели BGRA снизу вверх и 26-байтный футер TrueVision.  Для меню берутся
12 апскейлов 2x (1600x1200 и т.д.); патч sb4.exe (хуки cutout_load_hook,
cutout_tile_hook, tga_loader_hook) рисует их в прежних логических размерах.

Использование (из папки HD):
  python patch\make_cutouts.py --src "C:\...\main menu replace" --apply
  python patch\make_cutouts.py --src DIR           # только показать размеры
"""
import argparse
import struct
import sys
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
HD = HERE.parent
GAME = HD.parent
CUT = Path("Elements/Interface/Menus/Cutouts")
NAMES = ["title01", "sign", "continue", "newover", "loadover", "optionsover",
         "continueover", "quitover", "sliderbar", "slider", "options1", "options2"]


def convert(png_path, orig_sba):
    orig = orig_sba.read_bytes()
    ow, oh = struct.unpack_from("<HH", orig, 12)
    hdr = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, ow, oh, 32, 8)
    assert orig[:18] == hdr, orig_sba.name
    assert len(orig) == 18 + ow * oh * 4 + 26, orig_sba.name
    img = Image.open(png_path).convert("RGBA")
    nw, nh = img.size
    assert (nw, nh) == (ow * 2, oh * 2), (png_path.name, img.size, (ow, oh))
    flipped = img.transpose(Image.FLIP_TOP_BOTTOM)
    out = hdr[:12] + struct.pack("<HH", nw, nh) + hdr[16:] + flipped.tobytes("raw", "BGRA") + orig[-26:]
    chk = Image.frombytes("RGBA", (nw, nh), out[18:18 + nw * nh * 4], "raw", "BGRA").transpose(Image.FLIP_TOP_BOTTOM)
    assert chk.tobytes() == img.tobytes(), png_path.name
    return out, (ow, oh), (nw, nh)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, required=True, help="папка с 2x PNG")
    ap.add_argument("--apply", action="store_true", help="записать .sba в игру и payload")
    a = ap.parse_args()
    for n in NAMES:
        orig = (GAME / CUT / (n + ".sba"))
        data, old, new = convert(a.src / (n + ".png"), orig)
        if a.apply:
            orig.write_bytes(data)
            (HD / "payload" / CUT / (n + ".sba")).write_bytes(data)
        print(f"{n:12s} {old[0]}x{old[1]} -> {new[0]}x{new[1]}, {len(data)} bytes")
    if not a.apply:
        print("(пробный прогон; добавьте --apply)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
