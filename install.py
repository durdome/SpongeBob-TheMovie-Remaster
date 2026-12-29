# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
"""Установщик «Обновленное издание» для «Губка Боб Квадратные Штаны movie».

Что делает:
  1. Копирует оригинальную игру из папки ..._ORIGINAL в целевую папку
     (только недостающие файлы; существующие сохранения не трогает).
  2. Копирует файлы обновленного издания из payload: sb4.exe, Elements/Text/interface.sbt,
     dgVoodoo.conf, лаунчер spongebob_launcher.exe., HD-видео Movies/*.bik и MENU01.bik

Toolkit лежит в папке HD внутри папки игры; папка игры и ORIGINAL
определяются относительно install.py.

Использование:
  python install.py                      # установить/обновить в папку игры (родитель HD)
  python install.py --target DIR         # указать папку игры
  python install.py --source ORIG        # указать папку ORIGINAL
  python install.py --restore            # вернуть оригинальные файлы (откат)

Откат: --restore возвращает оригинальные sb4.exe, interface.sbt, dgVoodoo.conf, курсоры и вырезки меню.
"""
import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE / "payload"
GAME_DEFAULT = HERE.parent
PAYLOAD_FILES = [
    "sb4.exe",
    "sb4.ico",
    "dgVoodoo.conf",
    "Elements/Text/interface.sbt",
    "Elements/Interface/Cursors/cursor01.sba",
    "Elements/Interface/Cursors/cursor02.sba",
    "Elements/Interface/Menus/Cutouts/title01.sba",
    "Elements/Interface/Menus/Cutouts/sign.sba",
    "Elements/Interface/Menus/Cutouts/continue.sba",
    "Elements/Interface/Menus/Cutouts/newover.sba",
    "Elements/Interface/Menus/Cutouts/loadover.sba",
    "Elements/Interface/Menus/Cutouts/optionsover.sba",
    "Elements/Interface/Menus/Cutouts/continueover.sba",
    "Elements/Interface/Menus/Cutouts/quitover.sba",
    "Elements/Interface/Menus/Cutouts/sliderbar.sba",
    "Elements/Interface/Menus/Cutouts/slider.sba",
    "Elements/Interface/Menus/Cutouts/options1.sba",
    "Elements/Interface/Menus/Cutouts/options2.sba",
    "spongebob_launcher.exe",
    "Movies/chapter1.bik",
    "Movies/chapter2.bik",
    "Movies/chapter3.bik",
    "Movies/chapter3b.bik",
    "Movies/chapter4.bik",
    "Movies/chapter5.bik",
    "Movies/chapter6.bik",
    "Movies/chapter7.bik",
    "Movies/chapter8.bik",
    "Movies/credits.bik",
    "Movies/EndGame.bik",
    "Elements/Interface/Menus/Backgrounds/MENU01.bik",
]
ORIGINAL_ONLY = [
    "sb4.exe",
    "Elements/Text/interface.sbt",
    "dgVoodoo.conf",
    "Elements/Interface/Cursors/cursor01.sba",
    "Elements/Interface/Cursors/cursor02.sba",
    "Elements/Interface/Menus/Cutouts/title01.sba",
    "Elements/Interface/Menus/Cutouts/sign.sba",
    "Elements/Interface/Menus/Cutouts/continue.sba",
    "Elements/Interface/Menus/Cutouts/newover.sba",
    "Elements/Interface/Menus/Cutouts/loadover.sba",
    "Elements/Interface/Menus/Cutouts/optionsover.sba",
    "Elements/Interface/Menus/Cutouts/continueover.sba",
    "Elements/Interface/Menus/Cutouts/quitover.sba",
    "Elements/Interface/Menus/Cutouts/sliderbar.sba",
    "Elements/Interface/Menus/Cutouts/slider.sba",
    "Elements/Interface/Menus/Cutouts/options1.sba",
    "Elements/Interface/Menus/Cutouts/options2.sba",
    "Movies/chapter1.bik",
    "Movies/chapter2.bik",
    "Movies/chapter3.bik",
    "Movies/chapter3b.bik",
    "Movies/chapter4.bik",
    "Movies/chapter5.bik",
    "Movies/chapter6.bik",
    "Movies/chapter7.bik",
    "Movies/chapter8.bik",
    "Movies/credits.bik",
    "Movies/EndGame.bik",
    "Elements/Interface/Menus/Backgrounds/MENU01.bik",
]


def find_dirs():
    game = GAME_DEFAULT
    orig = game.with_name(game.name + "_ORIGINAL")
    return (orig if orig.is_dir() else None, game if game.is_dir() else None)


def is_game_dir(p):
    return (p / "sb4.exe").is_file() and (p / "D3D8.dll").is_file()


def copy_tree_missing(src, dst):
    """Копирует файлы из src в dst, не перезаписывая существующие."""
    copied = 0
    total = 0
    for f in src.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(src)
        # старый readme.txt оригинала в установку не копируем
        if rel.as_posix().lower() == "readme.txt":
            continue
        out = dst / rel
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, out)
        copied += 1
        total += f.stat().st_size
    return copied, total


def install(target, source):
    if not PAYLOAD.is_dir():
        sys.exit("Нет папки payload рядом с install.py")
    for rel in PAYLOAD_FILES:
        if not (PAYLOAD / rel).is_file():
            sys.exit(f"В payload отсутствует {rel}")
    if source is None:
        sys.exit("Не найдена папка ORIGINAL. Укажите её через --source.")
    if not is_game_dir(source):
        sys.exit(f"{source} не похожа на оригинальную игру (нет sb4.exe/D3D8.dll)")
    if target.resolve() == source.resolve():
        sys.exit("Целевая папка совпадает с ORIGINAL — откажитесь от такого выбора.")

    print(f"Оригинал: {source}")
    print(f"Установка: {target}")
    target.mkdir(parents=True, exist_ok=True)
    n, size = copy_tree_missing(source, target)
    print(f"Скопировано из оригинала: {n} файлов ({size / 1048576:.0f} МБ)")
    for rel in PAYLOAD_FILES:
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PAYLOAD / rel, out)
        print(f"  {rel} ({out.stat().st_size} байт)")
    tex_src = PAYLOAD / "tex3d"
    tex_dst = target / "HD" / "tex3d"
    if tex_src.is_dir():
        tex_dst.mkdir(parents=True, exist_ok=True)
        n = 0
        for f in sorted(tex_src.glob("*.bnd")):
            shutil.copy2(f, tex_dst / f.name)
            n += 1
        print(f"  HD\\tex3d\\*.bnd ({n} файлов, {sum(f.stat().st_size for f in tex_dst.glob('*.bnd')) / 1048576:.1f} МБ)")
    print("Готово. Запускайте игру через spongebob_launcher.exe (лаунчер).")


def restore(target, source):
    if not is_game_dir(source):
        sys.exit(f"{source} не похожа на оригинальную игру")
    for rel in ORIGINAL_ONLY:
        shutil.copy2(source / rel, target / rel)
        print(f"  восстановлен: {rel}")
    print("Оригинальные файлы возвращены. Лаунчер spongebob_launcher.exe и sb4hd.cfg можно удалить вручную.")


def main():
    ap = argparse.ArgumentParser(description="Установщик «Обновленное издание» игры «Губка Боб Квадратные Штаны movie»")
    ap.add_argument("--target", type=Path, default=None, help="папка игры (по умолчанию родитель папки HD)")
    ap.add_argument("--source", type=Path, default=None, help="папка с оригиналом (по умолчанию соседняя ..._ORIGINAL)")
    ap.add_argument("--restore", action="store_true", help="вернуть оригинальные файлы")
    a = ap.parse_args()
    orig, work = find_dirs()
    target = a.target or work
    source = a.source or orig
    if target is None:
        sys.exit("Не удалось определить папку игры, укажите --target")
    if a.restore:
        restore(target, source)
    else:
        install(target, source)


if __name__ == "__main__":
    main()
