"""
Настройки и статистика игрока, сохраняемые на диск (JSON).

Файлы лежат в стандартной папке конфигов ОС (не в корне проекта):
  Windows:  %APPDATA%\\botyaracities\\          (settings.json, stats.json)
  macOS:    ~/Library/Application Support/botyaracities/
  Linux:    $XDG_CONFIG_HOME/botyaracities/ или ~/.config/botyaracities/

Переопределить можно переменной окружения BOTYARACITIES_CONFIG_DIR.
"""
import json
import os
import shutil
import sys
from pathlib import Path


def get_config_dir() -> Path:
    """Стандартная папка конфигов ОС для botyaracities."""
    override = os.environ.get("BOTYARACITIES_CONFIG_DIR")
    if override:
        return Path(override).expanduser()

    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "botyaracities"
        return Path.home() / "AppData" / "Roaming" / "botyaracities"

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "botyaracities"

    # Linux и прочие Unix: XDG Base Directory
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "botyaracities"
    return Path.home() / ".config" / "botyaracities"


def _legacy_config_dir() -> Path:
    """Старый путь (~/.config/botyaracities) — для миграции на Windows/macOS."""
    return Path.home() / ".config" / "botyaracities"


def _migrate_legacy_config(config_dir: Path) -> None:
    """Однократно перенести settings/stats со старого пути на новый (если есть).

    На Linux старый и новый пути совпадают — ничего не делает.
    Ошибки миграции никогда не должны ломать запуск игры.
    """
    try:
        legacy = _legacy_config_dir()
        if legacy == config_dir or not legacy.is_dir():
            return
        if (config_dir / "settings.json").exists() or (config_dir / "stats.json").exists():
            return  # новый конфиг уже есть — не затираем
        config_dir.mkdir(parents=True, exist_ok=True)
        for name in ("settings.json", "stats.json"):
            src = legacy / name
            if src.is_file():
                shutil.copy2(src, config_dir / name)
    except OSError:
        pass


CONFIG_DIR = get_config_dir()
SETTINGS_FILE = CONFIG_DIR / "settings.json"
STATS_FILE = CONFIG_DIR / "stats.json"

_migrate_legacy_config(CONFIG_DIR)

DEFAULT_SETTINGS = {
    "player_name": "",
    "sound": True,
    "volume": 0.8,
    "last_ip": "localhost",
    "last_port": 5555,
    "lobby_name": "",
    "lan_visible": True,
    "turn_time": 30,
    "bot_difficulty": "normal",
}


def _read_json(path: Path, default: dict) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return dict(default)


def _write_json(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"[НАСТРОЙКИ] Не удалось сохранить {path}: {e}")


class Settings:
    """Настройки приложения с автосохранением."""

    def __init__(self):
        self._data = dict(DEFAULT_SETTINGS)
        self._data.update(_read_json(SETTINGS_FILE, DEFAULT_SETTINGS))

    def get(self, key: str):
        return self._data.get(key, DEFAULT_SETTINGS.get(key))

    def set(self, key: str, value) -> None:
        self._data[key] = value
        _write_json(SETTINGS_FILE, self._data)

    def set_many(self, **values) -> None:
        """Несколько настроек за одну запись на диск."""
        self._data.update(values)
        _write_json(SETTINGS_FILE, self._data)

    def player_name(self) -> str:
        name = str(self.get("player_name") or "").strip()
        return name[:16] if name else "Игрок"

    def lobby_name(self) -> str:
        name = str(self.get("lobby_name") or "").strip()
        return name[:32] if name else f"Игра {self.player_name()}"


DEFAULT_STATS = {
    "games": 0,
    "wins": 0,
    "losses": 0,
    "draws": 0,
    "cities_named": 0,
    "best_score": 0,
    "best_streak": 0,
}


def _as_int(value, default: int = 0) -> int:
    """Число из файла статистики: битые/ручные правки не должны ронять игру."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Stats:
    """Накопленная статистика матчей."""

    def __init__(self):
        raw = _read_json(STATS_FILE, DEFAULT_STATS)
        self._data = {key: _as_int(raw.get(key), default)
                      for key, default in DEFAULT_STATS.items()}

    def get(self, key: str):
        return self._data.get(key, 0)

    def record_match(self, *, won: bool | None, cities: int, score: int, streak: int = 0) -> None:
        d = self._data
        cities = _as_int(cities)
        score = _as_int(score)
        streak = _as_int(streak)
        d["games"] += 1
        if won is True:
            d["wins"] += 1
        elif won is False:
            d["losses"] += 1
        else:
            d["draws"] += 1
        d["cities_named"] += cities
        d["best_score"] = max(d["best_score"], score)
        d["best_streak"] = max(d["best_streak"], streak)
        _write_json(STATS_FILE, d)

    def reset(self) -> None:
        self._data = dict(DEFAULT_STATS)
        _write_json(STATS_FILE, self._data)
