"""
Тесты чек-листа релиза:
  * шрифты/иконка лежат в репозитории и прописаны в спеке сборки;
  * программа находит свои ресурсы и в исходниках, и в frozen-сборке (PyInstaller);
  * конфиги пишутся в папку конфигов ОС, а не в корень проекта;
  * в исходниках нет абсолютных путей, привязанных к чужой машине;
  * все внешние зависимости перечислены в requirements.txt и pyproject.toml.

Запуск:  python -m unittest discover -s tests
"""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = Path(__file__).resolve().parents[1]


class TestResourcesBundled(unittest.TestCase):
    """Все ресурсы на месте и попадают в сборку."""

    def test_fonts_and_icon_exist(self):
        assets = ROOT / "botyaracities" / "client" / "assets"
        self.assertTrue((assets / "fonts" / "BalsamiqSans-Regular.ttf").is_file())
        self.assertTrue((assets / "fonts" / "BalsamiqSans-Bold.ttf").is_file())
        self.assertTrue((assets / "fonts" / "OFL.txt").is_file())
        self.assertTrue((assets / "icon.png").is_file())

    def test_spec_bundles_all_assets(self):
        spec = (ROOT / "packaging" / "botyaracities.spec").read_text(encoding="utf-8")
        self.assertIn("botyaracities/client/assets", spec)
        self.assertIn("assets", spec)  # datas-секция с ресурсами


class TestResourceLookup(unittest.TestCase):
    """Корректное определение расположения собственных ресурсов."""

    def test_fonts_found_in_source_tree(self):
        from botyaracities.client import theme
        self.assertTrue((theme.FONTS_DIR / "BalsamiqSans-Regular.ttf").is_file())

    def test_fonts_found_when_frozen(self):
        # Симуляция PyInstaller-сборки: __file__ внутри _MEIPASS, sys.frozen = True
        from botyaracities.client import theme
        with tempfile.TemporaryDirectory() as tmp:
            meipass = Path(tmp)
            fake_fonts = meipass / "botyaracities" / "client" / "assets" / "fonts"
            fake_fonts.mkdir(parents=True)
            (fake_fonts / "BalsamiqSans-Regular.ttf").write_bytes(b"fake")
            old_file = theme.__file__
            old_frozen = getattr(sys, "frozen", None)
            old_meipass = getattr(sys, "_MEIPASS", None)
            try:
                theme.__file__ = str(meipass / "botyaracities" / "client" / "theme.py")
                sys.frozen = True
                sys._MEIPASS = str(meipass)
                self.assertEqual(theme._find_fonts_dir(), fake_fonts)
            finally:
                theme.__file__ = old_file
                for name, val in (("frozen", old_frozen), ("_MEIPASS", old_meipass)):
                    if val is None:
                        sys.__dict__.pop(name, None)
                    else:
                        setattr(sys, name, val)

    def test_fonts_found_via_meipass_fallback(self):
        # __file__ не рядом с ресурсами — поиск идёт через sys._MEIPASS
        from botyaracities.client import theme
        with tempfile.TemporaryDirectory() as tmp:
            meipass = Path(tmp)
            fake_fonts = meipass / "botyaracities" / "client" / "assets" / "fonts"
            fake_fonts.mkdir(parents=True)
            (fake_fonts / "BalsamiqSans-Regular.ttf").write_bytes(b"fake")
            old_file = theme.__file__
            old_frozen = getattr(sys, "frozen", None)
            old_meipass = getattr(sys, "_MEIPASS", None)
            try:
                theme.__file__ = str(meipass / "elsewhere" / "theme.py")
                sys.frozen = True
                sys._MEIPASS = str(meipass)
                self.assertEqual(theme._find_fonts_dir(), fake_fonts)
            finally:
                theme.__file__ = old_file
                for name, val in (("frozen", old_frozen), ("_MEIPASS", old_meipass)):
                    if val is None:
                        sys.__dict__.pop(name, None)
                    else:
                        setattr(sys, name, val)


class TestConfigDir(unittest.TestCase):
    """Конфиги живут в папке конфигов ОС, а не в корне проекта."""

    def test_env_override(self):
        from botyaracities import settings
        old = os.environ.get("BOTYARACITIES_CONFIG_DIR")
        try:
            os.environ["BOTYARACITIES_CONFIG_DIR"] = str(ROOT / "tmp-test-config")
            self.assertEqual(settings.get_config_dir(), ROOT / "tmp-test-config")
        finally:
            if old is None:
                os.environ.pop("BOTYARACITIES_CONFIG_DIR", None)
            else:
                os.environ["BOTYARACITIES_CONFIG_DIR"] = old

    def test_default_is_os_config_dir(self):
        from botyaracities import settings
        os.environ.pop("BOTYARACITIES_CONFIG_DIR", None)
        cfg = settings.get_config_dir()
        self.assertEqual(cfg.name, "botyaracities")
        # папка конфигов не внутри проекта
        self.assertFalse(str(cfg).startswith(str(ROOT)))
        # стандартные места для ОС
        home = Path.home()
        if sys.platform == "win32":
            self.assertTrue(str(cfg).startswith(str(home / "AppData" / "Roaming")))
        elif sys.platform == "darwin":
            self.assertEqual(cfg, home / "Library" / "Application Support" / "botyaracities")
        else:
            self.assertTrue(
                str(cfg).startswith(str(os.environ.get("XDG_CONFIG_HOME", home / ".config")))
            )


class TestNoMachineSpecificPaths(unittest.TestCase):
    """Нет абсолютных путей, привязанных к конкретной машине."""

    def test_sources_have_no_absolute_home_paths(self):
        # шаблон собран так, чтобы сам тест-файл не совпал сам с собой
        bad = re.compile("/" + "home" + r"/\w+|/Users/\w+|[A-Z]:\\Users\\")
        skip = {".git", ".venv", "build", "dist", "__pycache__", "node_modules"}
        offenders = []
        files = list(ROOT.rglob("*.py")) + list(ROOT.rglob("*.spec")) + list(ROOT.rglob("*.toml"))
        for f in files:
            if skip.intersection(f.parts):
                continue
            if bad.search(f.read_text(encoding="utf-8", errors="ignore")):
                offenders.append(str(f.relative_to(ROOT)))
        self.assertEqual(offenders, [], f"абсолютные пути найдены в: {offenders}")


class TestDependenciesDeclared(unittest.TestCase):
    """Внешние зависимости описаны в файлах зависимостей."""

    def test_requirements_and_pyproject_agree(self):
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8").lower()
        for dep in ("pygame", "prompt"):
            self.assertIn(dep, req, f"{dep} нет в requirements.txt")
            self.assertIn(dep, pyproject, f"{dep} нет в pyproject.toml")


if __name__ == "__main__":
    unittest.main()
