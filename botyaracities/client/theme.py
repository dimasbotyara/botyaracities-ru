"""
Цветовая палитра и кэш шрифтов.
Внимание: в шрифтах pygame нет emoji-глифов — иконки рисуем фигурами,
а не символами.
"""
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

_font_cache: dict[int, pygame.font.Font] = {}


def font(size: int) -> pygame.font.Font:
    """Шрифт по размеру с кэшированием."""
    size = max(10, int(size))
    f = _font_cache.get(size)
    if f is None:
        f = pygame.font.Font(None, size)
        _font_cache[size] = f
    return f


def draw_gradient(surface: pygame.Surface, top=BG_GRADIENT_TOP, bot=BG_GRADIENT_BOT) -> None:
    """Вертикальный градиент (кэшируется в поверхность)."""
    h = surface.get_height()
    grad = pygame.Surface((surface.get_width(), h))
    for y in range(h):
        ratio = y / h
        color = tuple(int(top[i] * (1 - ratio) + bot[i] * ratio) for i in range(3))
        pygame.draw.line(grad, color, (0, y), (surface.get_width(), y))
    surface.blit(grad, (0, 0))
