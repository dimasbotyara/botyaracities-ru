"""
UI-виджеты: кнопки, поля ввода, переключатели, панели, слайдеры.
"""
import math
import time

import pygame

from botyaracities.client import theme


class Button:
    def __init__(self, x, y, w, h, text, color=theme.ACCENT, font_size=30,
                 enabled=True, small_text=""):
        self.rect = pygame.Rect(x, y, w, h)
        self.text = text
        self.small_text = small_text
        self.color = color[:3]
        self.font_size = font_size
        self.enabled = enabled
        self.hover = False
        self.click_anim = 0
        self.glow = 0
        self.visible = True

    def set_enabled(self, value: bool) -> None:
        self.enabled = value

    def update(self, mouse_pos, dt) -> None:
        self.hover = self.visible and self.enabled and self.rect.collidepoint(mouse_pos)
        if self.click_anim > 0:
            self.click_anim -= dt * 5
        self.glow = min(1, self.glow + dt * 4) if self.hover else max(0, self.glow - dt * 4)

    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return

        if self.glow > 0:
            glow_surf = pygame.Surface((self.rect.w + 20, self.rect.h + 20), pygame.SRCALPHA)
            pygame.draw.rect(glow_surf, (*self.color, int(60 * self.glow)),
                             (0, 0, self.rect.w + 20, self.rect.h + 20), border_radius=15)
            surface.blit(glow_surf, (self.rect.x - 10, self.rect.y - 10))

        shadow_rect = self.rect.move(3, 3)
        pygame.draw.rect(surface, (0, 0, 0, 80), shadow_rect, border_radius=12)

        scale = 1 - self.click_anim * 0.05
        draw_rect = self.rect.copy()
        if scale != 1:
            draw_rect.inflate_ip(-int(self.rect.w * (1 - scale)),
                                 -int(self.rect.h * (1 - scale)))

        base = self.color if self.enabled else theme.DARK_GRAY
        color = tuple(min(255, c + int(30 * self.glow)) for c in base)
        pygame.draw.rect(surface, color, draw_rect, border_radius=12)
        highlight = pygame.Surface((draw_rect.w, draw_rect.h // 2), pygame.SRCALPHA)
        highlight.fill((255, 255, 255, 30))
        surface.blit(highlight, draw_rect.topleft)
        pygame.draw.rect(surface, tuple(min(255, c + 50) for c in color),
                         draw_rect, 2, border_radius=12)

        f = theme.font(self.font_size, bold=True)
        text_color = theme.WHITE if self.enabled else (120, 120, 140)
        text_surf = f.render(self.text, True, text_color)
        text_rect = text_surf.get_rect(center=draw_rect.center)
        if self.small_text:
            text_rect.centery -= 8
        surface.blit(text_surf, text_rect)
        if self.small_text:
            sub = theme.font(20).render(self.small_text, True,
                                        (*text_color[:3],) if self.enabled else theme.GRAY)
            surface.blit(sub, sub.get_rect(center=(draw_rect.centerx, draw_rect.centery + 16)))

    def is_clicked(self, event) -> bool:
        if not (self.visible and self.enabled):
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                self.click_anim = 1
                return True
        return False


class InputBox:
    def __init__(self, x, y, w, h, placeholder="", font_size=36, max_len=40):
        self.rect = pygame.Rect(x, y, w, h)
        self.text = ""
        self.placeholder = placeholder
        self.font = theme.font(font_size)
        self.max_len = max_len
        self.active = False
        self.cursor_visible = True
        self.cursor_timer = 0
        self.shake_amount = 0
        self.glow_color = theme.ACCENT

    def handle_event(self, event) -> str | None:
        """Возвращает текст по Enter (и очищает поле)."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.active = self.rect.collidepoint(event.pos)
        if event.type == pygame.KEYDOWN and self.active:
            if event.key == pygame.K_RETURN:
                result = self.text
                self.text = ""
                return result
            if event.key == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
            elif event.key == pygame.K_ESCAPE:
                self.active = False
            elif event.unicode and event.unicode.isprintable():
                if len(self.text) < self.max_len:
                    self.text += event.unicode
        return None

    def shake(self) -> None:
        self.shake_amount = 10

    def update(self, dt) -> None:
        self.cursor_timer += dt
        if self.cursor_timer > 0.5:
            self.cursor_timer = 0
            self.cursor_visible = not self.cursor_visible
        if self.shake_amount > 0:
            self.shake_amount *= 0.9
            if self.shake_amount < 0.5:
                self.shake_amount = 0

    def draw(self, surface: pygame.Surface) -> None:
        offset_x = int(math.sin(time.time() * 30) * self.shake_amount)
        draw_rect = self.rect.move(offset_x, 0)

        if self.active:
            glow = pygame.Surface((draw_rect.w + 16, draw_rect.h + 16), pygame.SRCALPHA)
            pygame.draw.rect(glow, (*self.glow_color, 40),
                             (0, 0, draw_rect.w + 16, draw_rect.h + 16), border_radius=14)
            surface.blit(glow, (draw_rect.x - 8, draw_rect.y - 8))

        color = theme.INPUT_ACTIVE if self.active else theme.INPUT_BG
        pygame.draw.rect(surface, color, draw_rect, border_radius=10)
        border_color = self.glow_color if self.active else theme.DARK_GRAY
        pygame.draw.rect(surface, border_color, draw_rect, 2, border_radius=10)

        if self.text:
            text_surf = self.font.render(self.text, True, theme.WHITE)
        else:
            text_surf = self.font.render(self.placeholder, True, theme.GRAY)

        clip_rect = pygame.Rect(draw_rect.x + 12, draw_rect.y, draw_rect.w - 24, draw_rect.h)
        text_rect = text_surf.get_rect(midleft=(draw_rect.x + 15, draw_rect.centery))
        if text_rect.right > draw_rect.right - 15:
            text_rect.right = draw_rect.right - 15

        old_clip = surface.get_clip()
        surface.set_clip(clip_rect)
        surface.blit(text_surf, text_rect)
        surface.set_clip(old_clip)

        if self.active and self.cursor_visible:
            cursor_x = min(text_rect.right + 2, draw_rect.right - 15)
            pygame.draw.line(surface, theme.WHITE,
                             (cursor_x, draw_rect.y + 8),
                             (cursor_x, draw_rect.bottom - 8), 2)


class Toggle:
    """Переключатель вкл/выкл: кликабельный рядок с подписью."""

    def __init__(self, x, y, label, value=True, width=220):
        self.rect = pygame.Rect(x, y, width, 34)
        self.label = label
        self.value = value
        self.hover = False

    def update(self, mouse_pos) -> None:
        self.hover = self.rect.collidepoint(mouse_pos)

    def handle_event(self, event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                self.value = not self.value
                return True
        return False

    def draw(self, surface: pygame.Surface) -> None:
        color = theme.WHITE if self.hover else theme.GRAY
        label_surf = theme.font(24).render(self.label, True, color)
        surface.blit(label_surf, (self.rect.x, self.rect.centery - 12))

        switch_rect = pygame.Rect(self.rect.right - 64, self.rect.y, 58, 26)
        on_color = theme.GREEN if self.value else theme.DARK_GRAY
        pygame.draw.rect(surface, on_color, switch_rect, border_radius=13)
        knob_x = switch_rect.right - 22 if self.value else switch_rect.x + 4
        pygame.draw.circle(surface, theme.WHITE, (knob_x + 8, switch_rect.centery), 9)

    def is_clicked(self, event) -> bool:
        return event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 \
            and self.rect.collidepoint(event.pos)


def draw_panel(surface: pygame.Surface, rect: pygame.Rect, alpha=200,
               border_color=theme.DARK_GRAY) -> None:
    """Стеклянная панель."""
    panel = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    panel.fill((*theme.PANEL_BG, alpha))
    pygame.draw.rect(panel, (255, 255, 255, 10), (0, 0, rect.w, rect.h // 3))
    surface.blit(panel, rect.topleft)
    pygame.draw.rect(surface, border_color, rect, 1, border_radius=8)


def draw_hearts(surface: pygame.Surface, x, y, count, max_count=3, scale=1.0) -> None:
    """Сердечки-жизни, нарисованные двумя кругами и треугольником."""
    size = int(11 * scale)
    pulse = 1 + 0.08 * math.sin(time.time() * 3)
    for i in range(max_count):
        hx = x + i * int(30 * scale) + size
        hy = y
        if i < count:
            r = max(1, int(size * pulse))
            glow = pygame.Surface((r * 4, r * 4), pygame.SRCALPHA)
            pygame.draw.circle(glow, (*theme.RED, 40), (r * 2, r * 2), r + 6)
            surface.blit(glow, (hx - r * 2, hy - r * 2))
            # сердце = два круга + треугольник
            pygame.draw.circle(surface, theme.RED, (hx - r // 2, hy - r // 3), r // 2 + 2)
            pygame.draw.circle(surface, theme.RED, (hx + r // 2, hy - r // 3), r // 2 + 2)
            pygame.draw.polygon(surface, theme.RED, [
                (hx - r, hy - r // 6), (hx + r, hy - r // 6), (hx, hy + r)])
            pygame.draw.circle(surface, (255, 150, 150),
                               (hx - r // 2, hy - r // 3), max(1, r // 4))
        else:
            pygame.draw.circle(surface, theme.DARK_GRAY, (hx, hy), size // 2 + 2, 2)


def draw_star(surface: pygame.Surface, x, y, r, color=theme.GOLD) -> None:
    """Пятиконечная звезда."""
    points = []
    for i in range(10):
        radius = r if i % 2 == 0 else r * 0.45
        angle = -math.pi / 2 + i * math.pi / 5
        points.append((x + radius * math.cos(angle), y + radius * math.sin(angle)))
    pygame.draw.polygon(surface, color, points)
