# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
"""HD-текстуры 3D-моделей (вариант A): Lanczos 2x/4x + лёгкий unsharp, без AI.

Вход: hdtex.bin — дамп оригинальных текстур (пишет отладочная сборка патча в папку игры;
формат записи: 64-байтный заголовок <16I: w, h, fmt, sub, tex, size, rb, cnt, h1, h2, ... + пиксели BGRA).
Выход: HD\\tex3d\\<h1:08x><h2:08x>.bnd (копия — в HD\\payload\\tex3d):
    <4s magic 'SBT3', u32 w, u32 h, u32 levels, u32 format, u32 size, u32 r0, u32 r1> + пиксели BGRA.

Хэш (h1, h2) считается по оригинальным пикселям (mip 0): тот же алгоритм в патче (build_tex_hd);
по нему игра находит HD-файл для только что созданной Granny-текстуры. Нет файла — остаётся оригинал.

Запуск (из папки HD):  python patch\\make_tex3d.py            — только отчёт
                        python patch\\make_tex3d.py --apply    — записать .bnd в игру и payload
                        python patch\\make_tex3d.py --preview  — ещё и PNG-превью (orig | HD) в temp
"""
import glob
import os
import struct
import sys
from PIL import Image, ImageFilter

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
HD = os.path.dirname(HERE)
GAME = os.path.dirname(HD)
MAGIC = 0x33544253          # 'SBT3'
FMT_A8R8G8B8 = 0x15
UNSHARP_RADIUS = 1.0
UNSHARP_PERCENT = 55
UNSHARP_THRESHOLD = 2


def fnv_tables(pix):
    h1 = 0x811c9dc5
    h2 = 5381
    for (v,) in struct.iter_unpack("<I", pix):
        h1 = ((h1 ^ v) * 0x01000193) & 0xffffffff
        h2 = (h2 * 33 + v) & 0xffffffff
    return h1, h2


def factor_for(w, h):
    m = max(w, h)
    if m <= 128:
        return 4
    if m <= 512:
        return 2
    return 1


def read_dump(path):
    b = open(path, "rb").read()
    off = 0
    out = []
    while off + 64 <= len(b):
        d = struct.unpack_from("<16I", b, off)
        w, h, fmt, sub, tex, size, rb, cnt, h1, h2 = d[:10]
        off += 64
        pix = b[off:off + size]
        off += size
        if len(pix) != size or size != w * h * 4:
            print(f"  skip record: w={w} h={h} size={size} (bad size)")
            continue
        out.append(dict(w=w, h=h, fmt=fmt, sub=sub, cnt=cnt, h1=h1, h2=h2, pix=pix))
    return out


def key_of(r):
    return "%08x%08x" % (r["h1"], r["h2"])


def upscale(pix, w, h):
    """BGRA -> (BGRA HD, w2, h2, factor)"""
    f = factor_for(w, h)
    if f == 1:
        return None
    im = Image.frombytes("RGBA", (w, h), pix, "raw", "BGRA")
    r, g, b, a = im.split()
    rgb = Image.merge("RGB", (r, g, b))
    rgb2 = rgb.resize((w * f, h * f), Image.LANCZOS)
    rgb2 = rgb2.filter(ImageFilter.UnsharpMask(radius=UNSHARP_RADIUS, percent=UNSHARP_PERCENT,
                                               threshold=UNSHARP_THRESHOLD))
    a2 = a.resize((w * f, h * f), Image.LANCZOS)
    out = Image.merge("RGBA", (*rgb2.split(), a2))
    return out.tobytes("raw", "BGRA"), w * f, h * f, f, im, out


def main():
    apply = "--apply" in sys.argv
    preview = "--preview" in sys.argv
    dump = os.path.join(GAME, "hdtex.bin")
    for i, a in enumerate(sys.argv):
        if a == "--dump" and i + 1 < len(sys.argv):
            dump = sys.argv[i + 1]
    if not os.path.exists(dump):
        print("нет дампа:", dump)
        return 1
    recs = read_dump(dump)
    uniq = {}
    for r in recs:
        uniq.setdefault(key_of(r), r)
    print(f"записей в дампе: {len(recs)}, уникальных текстур: {len(uniq)}")
    out_dir = os.path.join(HD, "tex3d")
    pay_dir = os.path.join(HD, "payload", "tex3d")
    tmp = os.path.join(os.environ.get("TEMP", HERE), "tex3d_preview")
    if apply:
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(pay_dir, exist_ok=True)
    if preview:
        os.makedirs(tmp, exist_ok=True)
    ok = skip = 0
    total_hd = 0
    bad_hash = 0
    for k in sorted(uniq):
        r = uniq[k]
        if fnv_tables(r["pix"]) != (r["h1"], r["h2"]):
            bad_hash += 1
        if r["fmt"] != 3:
            print(f"  {k} {r['w']}x{r['h']} fmt={r['fmt']} — не A8R8G8B8, пропуск (оригинал)")
            skip += 1
            continue
        res = upscale(r["pix"], r["w"], r["h"])
        if res is None:
            print(f"  {k} {r['w']}x{r['h']} — слишком большая, пропуск")
            skip += 1
            continue
        pix2, w2, h2, f, im, im2 = res
        hdr = struct.pack("<4s7I", b"SBT3", w2, h2, 1, FMT_A8R8G8B8, len(pix2), 0, 0)
        data = hdr + pix2
        total_hd += len(data)
        if apply:
            for d in (out_dir, pay_dir):
                with open(os.path.join(d, k + ".bnd"), "wb") as fp:
                    fp.write(data)
        if preview:
            canvas = Image.new("RGB", (w2 * 2 + 8, h2), (30, 30, 30))
            canvas.paste(im.convert("RGB").resize((w2, h2), Image.NEAREST), (0, 0))
            canvas.paste(im2.convert("RGB"), (w2 + 8, 0))
            canvas.save(os.path.join(tmp, k + "_" + str(f) + "x.png"))
        ok += 1
        print(f"  {k} {r['w']}x{r['h']} -> {w2}x{h2} ({f}x) {len(data)} байт")
    print(f"готово: {ok} HD-текстур, пропущено {skip}, суммарно {total_hd} байт"
          + (f", не сошёлся хэш в {bad_hash} записях" if bad_hash else ""))
    if apply:
        print("записано в:", out_dir)
        print("копия:      ", pay_dir)
        print("не забудьте удалить hdtex.bin из папки игры (это дамп для отладки)")
    if preview:
        print("превью:     ", tmp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
