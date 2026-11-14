"""
Настройки и статистика игрока, сохраняемые на диск (JSON).

Файлы лежат в ~/.config/botyaracities/ (или $XDG_CONFIG_HOME/botyaracities).
"""
import json
import os
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "botyaracities"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
STATS_FILE = CONFIG_DIR / "stats.json"

DEFAULT_SETTINGS = {
    "player_name": "",
    "sound": True,
    "volume": 0.8,
    "last_ip": "localhost",
    "last_port": 5555,
    "lobby_name": "",
    "lan_visible": True,
    "turn_time": 30,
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


class Stats:
    """Накопленная статистика матчей."""

    def __init__(self):
        self._data = dict(DEFAULT_STATS)
        self._data.update(_read_json(STATS_FILE, DEFAULT_STATS))

    def get(self, key: str):
        return self._data.get(key, 0)

    def record_match(self, *, won: bool | None, cities: int, score: int, streak: int = 0) -> None:
        d = self._data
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
