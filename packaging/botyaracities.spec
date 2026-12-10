# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller-спека «Города России» — одна для всех ОС.

Ручной запуск:  python -m PyInstaller packaging/botyaracities.spec
Обычный путь:   python scripts/build_release.py  (сам конвертирует иконку
                в .ico/.icns и упакует артефакты).

Платформы:
  Windows — onefile botyaracities.exe без консоли;
  Linux   — onefile botyaracities с консолью (видны логи сервера);
  macOS   — бандл botyaracities.app (windowed).

Ресурсы (шрифты + icon.png) кладутся внутрь бандла как
botyaracities/client/assets/... — их находит
botyaracities.client.theme._find_fonts_dir и (для иконки) app.py.
"""
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent.resolve()  # корень репозитория (спека лежит в packaging/)

VERSION = re.search(
    r'__version__\s*=\s*"([^"]+)"',
    (ROOT / "botyaracities" / "__init__.py").read_text(encoding="utf-8"),
).group(1)

ICON_PNG = ROOT / "botyaracities" / "client" / "assets" / "icon.png"
ICON_ICO = ROOT / "packaging" / "icon.ico"    # создаёт scripts/build_release.py
ICON_ICNS = ROOT / "packaging" / "icon.icns"  # создаёт scripts/build_release.py

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        # все ресурсы клиента (шрифты, лицензия OFL, иконка) — внутрь бандла
        (str(ROOT / "botyaracities" / "client" / "assets"),
         "botyaracities/client/assets"),
    ],
    hiddenimports=[],
    hookspath=[],
    excludes=[
        "tkinter",        # не используется
        "prompt_toolkit", # только CLI-утилита search.py, в игру не входит
        "unittest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="botyaracities",
        debug=False,
        console=False,
        icon=str(ICON_ICNS) if ICON_ICNS.is_file() else None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="botyaracities",
    )
    app = BUNDLE(
        coll,
        name="botyaracities.app",
        icon=str(ICON_ICNS) if ICON_ICNS.is_file() else None,
        bundle_identifier="ru.dimasbotyara.botyaracities",
        info_plist={
            "CFBundleName": "botyaracities",
            "CFBundleDisplayName": "Города России",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.games",
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="botyaracities",
        debug=False,
        # на Windows не показываем чёрное окно консоли, на Linux оставляем
        # (видны логи встроенного сервера при запуске из терминала)
        console=(sys.platform != "win32"),
        icon=str(ICON_ICO) if (sys.platform == "win32" and ICON_ICO.is_file()) else None,
    )
