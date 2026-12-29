# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
"""Сборка установщика «Губка боб The Movie — Обновленное издание».

Что делает (режимы: all | uninst | exe | data):
  1) компилирует installer\\Uninstaller.cs -> payload\\Uninstall.exe;
  2) шифрует ресурсы frame.png и Eula.txt (XorShift64* поток, ключ KEY_FRAME) -> frame.dat, eula.dat;
  3) компилирует installer\\Installer.cs с ресурсами -> ..\\..\\<игра>_SETUP\\SpongeBobMovieHD_Setup.exe;
  4) собирает ..\\..\\<игра>_SETUP\\data.bin: файлы ..\\..\\<игра>_ORIGINAL + оверлей из payload
     (tex3d\\*.bnd -> HD\\tex3d\\*.bnd), манифест и данные шифруются потоком с ключом KEY_DATA.

Зависимости: Python 3, numpy; csc.exe из .NET Framework 4 (Windows).
Запуск: python installer\\build.py [all|uninst|exe|data]
"""
import pathlib
import subprocess
import sys
import tempfile
import time

import numpy as np

HD = pathlib.Path(__file__).resolve().parent.parent
GAME = HD.parent
ORIG = GAME.parent / (GAME.name + "_ORIGINAL")
SETUP = GAME.parent / (GAME.name + "_SETUP")
PAYLOAD = HD / "payload"
TMP = pathlib.Path(tempfile.gettempdir()) / "opencode" / "sbhd_build"
CSC = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
ICON = str(GAME / "sb4.ico")

M64 = (1 << 64) - 1
MUL = 0x2545F4914F6CDD1D
KEY_FRAME = 0x9E3779B97F4A7C15   # ресурсы установщика (frame.dat, eula.dat)
KEY_DATA = 0xD1B54A32D192ED03    # data.bin (тот же ключ в Installer.cs)


def keystream(state, nbytes):
    """Поток XorShift64* (как Xor.Apply в C#): байты слова от старшего к младшему."""
    nwords = (nbytes + 7) // 8
    words = np.empty(nwords, dtype=np.uint64)
    s = state & M64
    for i in range(nwords):
        s ^= s >> 12
        s ^= (s << 25) & M64
        s ^= s >> 27
        words[i] = (s * MUL) & M64
    return words.astype(">u8").tobytes()[:nbytes], s & M64


def xor_bytes(data, state):
    ks, state = keystream(state, len(data))
    return (np.frombuffer(data, dtype=np.uint8) ^ np.frombuffer(ks, dtype=np.uint8)).tobytes(), state


def run(args):
    print(">", " ".join(str(a) for a in args))
    r = subprocess.run(args, capture_output=True)
    out = (r.stdout or b"").decode("utf-8", "replace")
    if out.strip():
        print(out.strip())
    if r.returncode != 0:
        print((r.stderr or b"").decode("utf-8", "replace"))
        raise SystemExit("FAILED: " + str(r.returncode))


def build_uninstaller():
    PAYLOAD.mkdir(exist_ok=True)
    run([CSC, "/nologo", "/codepage:65001", "/target:winexe", "/optimize+",
         "/out:" + str(PAYLOAD / "Uninstall.exe"), "/win32icon:" + ICON,
         str(HD / "installer" / "Uninstaller.cs")])


def build_resources():
    TMP.mkdir(parents=True, exist_ok=True)
    frame = (HD / "launcher" / "frame.png").read_bytes()
    enc, _ = xor_bytes(frame, KEY_FRAME)
    (TMP / "frame.dat").write_bytes(enc)
    eula = (HD / "installer" / "Eula.txt").read_bytes().replace(b"\r\n", b"\n")
    enc, _ = xor_bytes(eula, KEY_FRAME)
    (TMP / "eula.dat").write_bytes(enc)
    print("res ok", len(frame), len(eula))


def build_exe():
    build_resources()
    SETUP.mkdir(exist_ok=True)
    run([CSC, "/nologo", "/codepage:65001", "/target:winexe", "/optimize+",
         "/resource:%s,frame.dat" % (TMP / "frame.dat"),
         "/resource:%s,eula.dat" % (TMP / "eula.dat"),
         "/out:" + str(SETUP / "SpongeBobMovieHD_Setup.exe"), "/win32icon:" + ICON,
         str(HD / "installer" / "Installer.cs")])


def build_data():
    t0 = time.time()
    SETUP.mkdir(exist_ok=True)
    files = {}
    for f in ORIG.rglob("*"):
        if f.is_file():
            rel = f.relative_to(ORIG).as_posix()
            # сохранения и старый readme.txt из ORIGINAL в установку не входят
            low = rel.lower()
            if low.startswith("saved/") or low == "readme.txt":
                continue
            files[rel] = f
    n_orig = len(files)
    n_pay = 0
    for f in PAYLOAD.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(PAYLOAD).as_posix()
        dst = "HD/" + rel if rel.startswith("tex3d/") else rel
        files[dst] = f
        n_pay += 1
    print("entries: orig", n_orig, "payload", n_pay, "total", len(files))

    names = sorted(files.keys(), key=lambda s: s.lower())
    total = sum(files[p].stat().st_size for p in names)
    man = "".join("%d\t%s\n" % (files[p].stat().st_size, p) for p in names).encode("utf-8")
    man_enc, _ = xor_bytes(man, KEY_DATA)

    out = SETUP / "data.bin"
    tmp_out = SETUP / "data.bin.tmp"
    chunk = 4 << 20
    state = KEY_DATA
    done = 0
    with open(tmp_out, "wb") as o:
        o.write(b"SBHDARC1")
        o.write(len(man).to_bytes(4, "little"))
        o.write(man_enc)
        for idx, p in enumerate(names):
            with open(files[p], "rb") as fi:
                while True:
                    buf = fi.read(chunk)
                    if not buf:
                        break
                    enc, state = xor_bytes(buf, state)
                    o.write(enc)
                    done += len(buf)
            if idx % 500 == 0:
                print("  %d/%d %.0f%% %.1fs" % (idx + 1, len(names), 100.0 * done / max(total, 1), time.time() - t0), flush=True)
    tmp_out.replace(out)
    print("data.bin ok: %d files, %.1f MB, manifest %d bytes, %.0fs" % (len(names), out.stat().st_size / 1048576.0, len(man), time.time() - t0))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("all", "uninst"):
        build_uninstaller()
    if mode in ("all", "exe"):
        build_exe()
    if mode in ("all", "data"):
        build_data()
