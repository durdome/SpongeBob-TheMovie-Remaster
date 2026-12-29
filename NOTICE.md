# Уведомления об авторстве и лицензиях

**«Губка Боб Квадратные Штаны movie — Обновленное издание»** — неофициальный фан-проект.
Автор обновленного издания: **durdome** (2026), https://github.com/durdome

Проект не связан с Nickelodeon, Viacom International Inc., THQ, THQ Nordic и правообладателями игры.
Все права на игру, её ресурсы и персонажей принадлежат им. Для использования нужна собственная
лицензионная копия игры.

## Лицензии на оригинальные материалы автора

| Что | Лицензия |
|---|---|
| Код toolkit: `install.py`, `patch\*.py`, `launcher\Launcher.cs`, `launcher\make_frame.py`, `installer\Installer.cs`, `installer\Uninstaller.cs`, `installer\build.py` | GNU GPL v3.0 или новее, см. `LICENSE` |
| Документация: `README.md`, `NOTICE.md`, `installer\Eula.txt` | CC BY-NC-SA 4.0 — https://creativecommons.org/licenses/by-nc-sa/4.0/ |

GPL-3.0: код можно использовать, изменять и распространять, в том числе в составе производных работ,
только под той же лицензией GPL-3.0 (или новее), с сохранением уведомлений об авторстве и указанием,
что файлы изменены. Закрытые производные работы и распространение без исходников запрещены.

## Что не входит в лицензию и не распространяется

Следующее является производными от ресурсов оригинальной игры (права Nickelodeon / Viacom / THQ)
либо сторонним ПО, поэтому в публичный репозиторий не входит (см. `.gitignore`):

- `payload\sb4.exe` — пропатченный exe оригинальной игры (распространять оригинальные файлы игры нельзя);
- `payload\Elements\**` — `.sba`, `.sbg`, `.sbt` (интерфейс, курсоры, меню, тексты);
- `payload\tex3d\*.bnd`, `HD\tex3d\*.bnd` — HD-текстуры 3D;
- `payload\Movies\*.bik`, `payload\Elements\Interface\Menus\Backgrounds\MENU01.bik` — апскейленные видео
  (chapter1…8, chapter3b, credits, EndGame, MENU01), производные от оригинальных роликов;
- `launcher\frame.png` — рамка с логотипом, собранная из `title01.sba`;
- `sb4.ico` — иконка из апскейла (вшивается в exe при сборке);
- `dgVoodoo.conf`, `dgVoodoo2_87_8\` — dgVoodoo2 (автор — Dege), собственные условия распространения;
- `payload\Uninstall.exe`, `payload\spongebob_launcher.exe`, `..._SETUP\SpongeBobMovieHD_Setup.exe`, `..._SETUP\data.bin` —
  собранные из исходников бинарники (в них вшита иконка `sb4.ico`, а `data.bin` содержит файлы оригинальной игры и её HD-ресурсы);
  из исходников собираются заново `installer\build.py` (лаунчер — командой из раздела `launcher\Launcher.cs` в README).

Всё это пользователь получает или собирает сам из своей копии игры:

1. `patch\set_icon.py` + `patch\apply_patch.py` — пропатченный `sb4.exe` и `interface.sbt` из оригинального exe
   (иконка `sb4.ico` вшивается на этом же шаге);
2. `patch\make_cursor.py`, `patch\make_cutouts.py` — HD-курсоры и вырезки меню из PNG-апскейлов;
3. `patch\make_tex3d.py` — `HD\tex3d\*.bnd` из дампа оригинальных текстур;
4. `launcher\make_frame.py` — `frame.png` из `title01.tga` (cutout из `title01.sba`);
5. `install.py` — установка файлов из `payload` в папку игры;
6. `installer\build.py` — сборка `Uninstall.exe`, установщика `SpongeBobMovieHD_Setup.exe` и архива `data.bin`
   в соседнюю папку `..._SETUP` (нужны файлы из пунктов 1–4, иконка `sb4.ico` и HD-видео в `payload`).

HD-видео (`payload\Movies\*.bik`, `payload\Elements\Interface\Menus\Backgrounds\MENU01.bik`) — апскейл оригинальных
роликов; скрипта сборки в toolkit нет, файлы кладутся в `payload` вручную и попадают в `data.bin` при сборке установщика.

Зависимости скриптов (не входят в toolkit): Python 3, Pillow, numpy, scipy, capstone, pefile;
для сборки лаунчера — `csc.exe` из .NET Framework 4 (Windows).
