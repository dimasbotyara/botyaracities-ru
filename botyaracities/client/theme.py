"""
Цветовая палитра и кэш шрифтов.
Внимание: в шрифтах pygame нет emoji-глифов — иконки рисуем фигурами,
а не символами.
"""
import sys
from pathlib import Path

import pygame

SCREEN_W, SCREEN_H = 1200, 800
FPS = 60

# Палитра
BG_DARK = (15, 15, 35)
BG_GRADIENT_TOP = (20, 20, 50)
BG_GRADIENT_BOT = (10, 10, 30)
ACCENT = (0, 200, 255)
ACCENT2 = (255, 100, 150)
GOLD = (255, 215, 0)
WHITE = (255, 255, 255)
GRAY = (150, 150, 170)
DARK_GRAY = (60, 60, 80)
RED = (255, 60, 60)
GREEN = (60, 255, 120)
PANEL_BG = (25, 25, 55)
INPUT_BG = (35, 35, 65)
INPUT_ACTIVE = (45, 45, 85)
PURPLE = (170, 120, 255)

# Встроенный шрифт (Balsamiq Sans, SIL OFL — см. assets/fonts/OFL.txt).
# Если файлы вдруг отсутствуют, игра молча откатится на дефолтный шрифт pygame.
def _find_fonts_dir() -> Path:
    """Найти папку со шрифтами и в исходниках, и в собранном PyInstaller-бандле.

    В исходниках:  botyaracities/client/assets/fonts (относительно этого файла).
    В --onefile:   sys._MEIPASS/botyaracities/client/assets/fonts (распаковка при старте).
    В --onedir/.app: рядом с исполняемым файлом или внутри бандла.
    """
    candidates = [Path(__file__).resolve().parent / "assets" / "fonts"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "botyaracities" / "client" / "assets" / "fonts")
        candidates.append(Path(meipass) / "assets" / "fonts")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "botyaracities" / "client" / "assets" / "fonts")
        candidates.append(exe_dir / "assets" / "fonts")
        candidates.append(exe_dir / "_internal" / "botyaracities" / "client" / "assets" / "fonts")
    for c in candidates:
        if (c / "BalsamiqSans-Regular.ttf").is_file():
            return c
    return candidates[0]


FONTS_DIR = _find_fonts_dir()
FONT_REGULAR_FILE = FONTS_DIR / "BalsamiqSans-Regular.ttf"
FONT_BOLD_FILE = FONTS_DIR / "BalsamiqSans-Bold.ttf"

# Balsamiq крупнее freesansbold при том же кегле (~1.4x по ширине),
# поэтому запрошенный размер слегка уменьшаем — раскладки не разъезжаются.
FONT_SIZE_FACTOR = 0.85

_font_cache: dict[tuple[int, bool], pygame.font.Font] = {}
_gradient_cache: dict[tuple, pygame.Surface] = {}


def _drop_caches() -> None:
    """Сбросить кэш при pygame.quit().

    Шрифты и поверхности живут внутри SDL: после завершения подсистемы
    закэшированные объекты становятся висячими указателями, и первый же
    render() после повторного pygame.init() ловит SegmentationFault.
    """
    _font_cache.clear()
    _gradient_cache.clear()


pygame.register_quit(_drop_caches)


def font(size: int, bold: bool = False) -> pygame.font.Font:
    """Шрифт по размеру и начертанию с кэшированием."""
    size = max(10, int(size))
    key = (size, bold)
    f = _font_cache.get(key)
    if f is None:
        path = FONT_BOLD_FILE if bold else FONT_REGULAR_FILE
        f = None
        if path.exists():
            try:
                f = pygame.font.Font(str(path), int(size * FONT_SIZE_FACTOR))
            except Exception:
                f = None
        if f is None:
            f = pygame.font.Font(None, size)
        _font_cache[key] = f
    return f


def draw_gradient(surface: pygame.Surface, top=BG_GRADIENT_TOP, bot=BG_GRADIENT_BOT) -> None:
    """Вертикальный градиент (кэшируется в поверхность).

    Пересобирать 800 линий каждый кадр нельзя: на этом теряется ~40% кадра.
    Готовая поверхность кэшируется по размеру и цветам.
    """
    w, h = surface.get_size()
    if w <= 0 or h <= 0:
        return
    key = (w, h, tuple(top), tuple(bot))
    grad = _gradient_cache.get(key)
    if grad is None:
        grad = pygame.Surface((w, h))
        for y in range(h):
            ratio = y / h
            color = tuple(int(top[i] * (1 - ratio) + bot[i] * ratio) for i in range(3))
            pygame.draw.line(grad, color, (0, y), (w, y))
        if len(_gradient_cache) > 8:          # экран один — раздуваться нечему
            _gradient_cache.clear()
        _gradient_cache[key] = grad
    surface.blit(grad, (0, 0))
