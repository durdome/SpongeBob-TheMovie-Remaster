# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
"""Сборка launcher\\frame.png из cutout'а title01.tga (800x600 RGBA, извлечён из оригинального
Elements\\Interface\\Menus\\Cutouts\\title01.sba).

Ячейки верхней рамки за логотипом (k=19..27) восстанавливаются зеркальной половиной бордюра
(бордюр симметричен относительно x=399.5, ячейка k <-> 32-k), затем логотип накладывается
и сдвигается на +16 px вправо.

Требуется: Pillow, numpy, scipy.
  python launcher\\make_frame.py --src title01.tga [--out launcher\\frame.png] [--preview]
"""
import argparse
import pathlib

import numpy as np
from PIL import Image
from scipy import ndimage

DX = 16
YB = 38
step = 23.8
c0 = 19.5
half = step / 2


def cen(k):
    return c0 + step * k


def build(A):
    H, W, _ = A.shape
    # clean border behind the logo: cells 19..27 <- mirror cells 13..5
    B = A.copy()
    for k in range(19, 28):
        km = 32 - k
        xl = int(np.ceil(cen(k) - half))
        xr = int(np.floor(cen(k) + half))
        for x in range(xl, xr + 1):
            sx = int(round(x - cen(k) + cen(km)))
            B[0:YB, x] = A[0:YB, sx]

    # logo matte inside the band: orange splat + white letters near it
    band = A[0:YB]
    R, G, Bc, Al = band[:, :, 0], band[:, :, 1], band[:, :, 2], band[:, :, 3]
    orange = (R - Bc > 112) & (R > 172) & (G > 118) & (Al > 200)
    orange[:, :470] = False
    orange[:, 690:] = False
    white = (R > 190) & (G > 180) & (Bc > 130) & (Al > 225)
    m = orange | (white & ndimage.binary_dilation(orange, iterations=3))
    lab, n = ndimage.label(m)
    sz = ndimage.sum(m, lab, range(1, n + 1))
    m = lab == (1 + int(np.argmax(sz)))
    m = ndimage.binary_dilation(m, iterations=1)

    La = np.zeros((H, W))
    Lc = np.zeros_like(A)
    La[:YB][m] = 1.0
    Lc[:YB][m] = band[m]
    La[YB:255, 460:762] = A[YB:255, 460:762, 3] / 255.0
    Lc[YB:255, 460:762] = A[YB:255, 460:762]

    new = B.copy()
    new[YB:255, 460:762] = 0
    fy, fx = np.where(La > 0.01)
    tx = fx + DX
    ok = tx < W
    fy, fx, tx = fy[ok], fx[ok], tx[ok]
    a = La[fy, fx][:, None]
    src = Lc[fy, fx]
    dst = new[fy, tx]
    dst_a = dst[:, 3:4] / 255.0
    out_a = a + dst_a * (1 - a)
    out_rgb = (src[:, :3] * a + dst[:, :3] * dst_a * (1 - a)) / np.maximum(out_a, 1e-6)
    new[fy, tx, :3] = out_rgb
    new[fy, tx, 3:4] = out_a * 255
    return np.clip(new, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", required=True, help="title01.tga (800x600 RGBA cutout из title01.sba)")
    ap.add_argument("--out", default=str(pathlib.Path(__file__).resolve().parent / "frame.png"))
    ap.add_argument("--preview", action="store_true", help="сохранить frame_preview.png на синем фоне")
    a = ap.parse_args()
    A = np.array(Image.open(a.src).convert("RGBA")).astype(np.float64)
    if A.shape[:2] != (600, 800):
        raise SystemExit(f"ожидался 800x600, получено {A.shape[1]}x{A.shape[0]}")
    out = build(A)
    Image.fromarray(out, "RGBA").save(a.out)
    if a.preview:
        bg = Image.new("RGBA", (800, 600), (10, 48, 96, 255))
        bg.alpha_composite(Image.fromarray(out, "RGBA"))
        bg.convert("RGB").save(str(pathlib.Path(a.out).with_name("frame_preview.png")))
    print("saved", a.out)


if __name__ == "__main__":
    main()
