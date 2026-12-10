#!/usr/bin/env python3
"""
Собирает релизные артефакты для ТЕКУЩЕЙ ОС (PyInstaller + упаковка).

Запуск:  python scripts/build_release.py
(нужны зависимости из requirements.txt и requirements-build.txt)

Что делает:
  1. конвертирует botyaracities/client/assets/icon.png в
     packaging/icon.ico (Windows) и packaging/icon.icns (macOS);
  2. собирает standalone-бандл через packaging/botyaracities.spec;
  3. упаковывает артефакты в dist/:
       Windows: botyaracities-<ver>-windows-<arch>.zip      (botyaracities.exe)
       macOS:   botyaracities-<ver>-macos-<arch>.zip        (botyaracities.app)
       Linux:   botyaracities-<ver>-linux-<arch>.tar.gz     (бинарник botyaracities)
                botyaracities_<ver>_<deb-arch>.deb          (пакет Debian/Ubuntu)

В GitHub Actions скрипт запускается на каждой ОС отдельно
(.github/workflows/release.yml), затем релиз публикуется по тегу vX.Y.Z.
"""
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

# Windows-консоли по умолчанию cp1252 и не кодируют кириллицу — принудительно
# UTF-8, чтобы логи сборки не падали с UnicodeEncodeError.
for _s in (sys.stdout, sys.stderr):
    if _s is not None and hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
BUILD = ROOT / "build"
PKG = ROOT / "packaging"

DOCS = ["README.md", "README.ru.md", "LICENSE"]


def get_version() -> str:
    text = (ROOT / "botyaracities" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def get_arch() -> str:
    m = platform.machine().lower()
    return {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}.get(m, m)


def make_icons() -> None:
    """icon.png -> packaging/icon.ico и packaging/icon.icns (best-effort)."""
    try:
        from PIL import Image
    except ImportError:
        print("[СБОРКА] Pillow не установлен — иконки .ico/.icns не сделаны")
        return
    src = ROOT / "botyaracities" / "client" / "assets" / "icon.png"
    if not src.is_file():
        return
    img = Image.open(src).convert("RGBA")
    try:
        img.save(PKG / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        print("[СБОРКА] packaging/icon.ico готов")
    except (OSError, ValueError, KeyError) as e:
        print(f"[СБОРКА] не удалось сделать .ico: {e}")
    if sys.platform == "darwin":
        try:
            img.save(PKG / "icon.icns", sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)])
            print("[СБОРКА] packaging/icon.icns готов")
        except (OSError, ValueError, KeyError) as e:
            print(f"[СБОРКА] не удалось сделать .icns: {e}")


def run_pyinstaller() -> None:
    cmd = [
        sys.executable, "-m", "PyInstaller",
        str(PKG / "botyaracities.spec"),
        "--noconfirm", "--clean",
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
    ]
    print("[СБОРКА]", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)


def stage_common(stage: Path) -> None:
    stage.mkdir(parents=True, exist_ok=True)
    for name in DOCS:
        shutil.copy2(ROOT / name, stage / name)


def build_windows(ver: str, arch: str) -> Path:
    exe = DIST / "botyaracities.exe"
    if not exe.is_file():
        raise FileNotFoundError(f"нет {exe} — PyInstaller что-то не собрал")
    stage = BUILD / "stage" / f"botyaracities-{ver}-windows-{arch}"
    if stage.exists():
        shutil.rmtree(stage)
    stage_common(stage)
    shutil.copy2(exe, stage / "botyaracities.exe")
    out = DIST / f"botyaracities-{ver}-windows-{arch}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(stage.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(stage.parent))
    print(f"[СБОРКА] {out.name}")
    return out


def build_macos(ver: str, arch: str) -> Path:
    app = DIST / "botyaracities.app"
    if not app.is_dir():
        raise FileNotFoundError(f"нет {app} — PyInstaller что-то не собрал")
    stage = BUILD / "stage" / f"botyaracities-{ver}-macos-{arch}"
    if stage.exists():
        shutil.rmtree(stage)
    stage_common(stage)
    shutil.copytree(app, stage / "botyaracities.app", symlinks=True)
    out = DIST / f"botyaracities-{ver}-macos-{arch}.zip"
    # ditto сохраняет симлинки внутри .app (в отличие от zipfile)
    subprocess.run(
        ["ditto", "-c", "-k", "--keepParent", str(stage), str(out)],
        check=True,
    )
    print(f"[СБОРКА] {out.name}")
    return out


def build_linux(ver: str, arch: str) -> list[Path]:
    binary = DIST / "botyaracities"
    if not binary.is_file():
        raise FileNotFoundError(f"нет {binary} — PyInstaller что-то не собрал")
    binary.chmod(0o755)
    stage = BUILD / "stage" / f"botyaracities-{ver}-linux-{arch}"
    if stage.exists():
        shutil.rmtree(stage)
    stage_common(stage)
    shutil.copy2(binary, stage / "botyaracities")
    (stage / "botyaracities").chmod(0o755)
    out = DIST / f"botyaracities-{ver}-linux-{arch}.tar.gz"
    with tarfile.open(out, "w:gz") as tf:
        tf.add(stage, arcname=stage.name)
    print(f"[СБОРКА] {out.name}")
    return [out, build_deb(ver, arch, binary)]


def build_deb(ver: str, arch: str, binary: Path) -> Path | None:
    """Пакет .deb для Debian/Ubuntu (dpkg-deb должен быть в системе)."""
    deb_arch = {"x86_64": "amd64", "arm64": "arm64"}.get(arch, arch)
    pkg = BUILD / "deb" / "botyaracities"
    if pkg.exists():
        shutil.rmtree(pkg)

    (pkg / "DEBIAN").mkdir(parents=True)
    (pkg / "usr" / "bin").mkdir(parents=True)
    (pkg / "usr" / "share" / "applications").mkdir(parents=True)
    (pkg / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps").mkdir(parents=True)
    (pkg / "usr" / "share" / "doc" / "botyaracities").mkdir(parents=True)

    bin_dst = pkg / "usr" / "bin" / "botyaracities"
    shutil.copy2(binary, bin_dst)
    bin_dst.chmod(0o755)

    (pkg / "usr" / "share" / "applications" / "botyaracities.desktop").write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Города России\n"
        "Name[ru]=Города России\n"
        "Comment=Мультиплеерная игра «Города России» по локальной сети\n"
        "Exec=botyaracities\n"
        "Icon=botyaracities\n"
        "Categories=Game;BoardGame;\n"
        "Terminal=false\n",
        encoding="utf-8",
    )

    try:
        from PIL import Image
        icon = Image.open(ROOT / "botyaracities" / "client" / "assets" / "icon.png")
        icon.resize((256, 256), Image.LANCZOS).save(
            pkg / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps" / "botyaracities.png"
        )
    except ImportError:
        pass

    shutil.copy2(ROOT / "README.md", pkg / "usr" / "share" / "doc" / "botyaracities" / "README.md")
    shutil.copy2(ROOT / "LICENSE", pkg / "usr" / "share" / "doc" / "botyaracities" / "copyright")
    for f in (pkg / "usr" / "share" / "doc" / "botyaracities").iterdir():
        f.chmod(0o644)

    (pkg / "DEBIAN" / "control").write_text(
        f"Package: botyaracities\n"
        f"Version: {ver}\n"
        f"Section: games\n"
        f"Priority: optional\n"
        f"Architecture: {deb_arch}\n"
        f"Maintainer: dimasbotyara <noreply@users.noreply.github.com>\n"
        f"Homepage: https://github.com/dimasbotyara/botyaracities-ru\n"
        f"Description: Мультиплеерная игра «Города России» по локальной сети\n"
        f" Игра в города с друзьями по локальной сети: pygame-клиент со\n"
        f" встроенным сервером, боты, подсказки и таймеры хода.\n",
        encoding="utf-8",
    )

    out = DIST / f"botyaracities_{ver}_{deb_arch}.deb"
    try:
        subprocess.run(
            ["dpkg-deb", "--build", "--root-owner-group", str(pkg), str(out)],
            check=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError) as e:
        print(f"[СБОРКА] .deb не собрался ({e}) — остаётся tar.gz с бинарником")
        return None
    print(f"[СБОРКА] {out.name}")
    return out


def main() -> None:
    ver, arch = get_version(), get_arch()
    print(f"[СБОРКА] botyaracities {ver}, платформа: {sys.platform}-{arch}")
    DIST.mkdir(exist_ok=True)
    make_icons()
    run_pyinstaller()

    if sys.platform == "win32":
        artifacts = [build_windows(ver, arch)]
    elif sys.platform == "darwin":
        artifacts = [build_macos(ver, arch)]
    else:
        artifacts = build_linux(ver, arch)

    print("[СБОРКА] Готово:")
    for a in filter(None, artifacts):
        print("  -", a)


if __name__ == "__main__":
    main()
