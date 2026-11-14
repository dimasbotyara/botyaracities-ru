"""
Визуальные эффекты: частицы, всплывающий текст, звёзды фона.
"""
import math
import random

import pygame

from botyaracities.client import theme
from botyaracities.client.theme import font


class Particle:
    def __init__(self, x, y, color=None, size=None, lifetime=None, velocity=None, gravity=0):
        self.x = x
        self.y = y
        self.color = color or random.choice(
            [theme.ACCENT, theme.ACCENT2, theme.GOLD, theme.GREEN, theme.WHITE])
        self.size = size or random.uniform(2, 6)
        self.original_size = self.size
        self.lifetime = lifetime or random.uniform(0.5, 2.0)
        self.max_lifetime = self.lifetime
        if velocity:
            self.vx, self.vy = velocity
        else:
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(50, 200)
            self.vx = math.cos(angle) * speed
            self.vy = math.sin(angle) * speed
        self.gravity = gravity
        self.alpha = 255

    def update(self, dt) -> bool:
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vy += self.gravity * dt
        self.lifetime -= dt
        progress = max(0.0, self.lifetime / self.max_lifetime)
        self.alpha = int(255 * progress)
        self.size = self.original_size * progress
        return self.lifetime > 0

    def draw(self, surface: pygame.Surface) -> None:
        if self.alpha <= 0 or self.size <= 0:
            return
        s = max(1, int(self.size))
        color = (*self.color[:3], min(255, self.alpha))
        temp = pygame.Surface((s * 2, s * 2), pygame.SRCALPHA)
        pygame.draw.circle(temp, color, (s, s), s)
        surface.blit(temp, (int(self.x) - s, int(self.y) - s))


class ParticleSystem:
    def __init__(self):
        self.particles: list[Particle] = []

    def emit(self, x, y, count=20, **kwargs) -> None:
        for _ in range(count):
            self.particles.append(Particle(x, y, **kwargs))

    def emit_burst(self, x, y, count=50, colors=None) -> None:
        for _ in range(count):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(100, 400)
            color = random.choice(colors or [theme.ACCENT, theme.ACCENT2, theme.GOLD, theme.GREEN])
            self.particles.append(Particle(
                x, y, color=color, size=random.uniform(3, 8),
                lifetime=random.uniform(0.8, 2.5),
                velocity=(math.cos(angle) * speed, math.sin(angle) * speed),
                gravity=150))

    def emit_confetti(self, count=100) -> None:
        colors = [theme.ACCENT, theme.ACCENT2, theme.GOLD, theme.GREEN, theme.RED,
                  theme.WHITE, (255, 165, 0)]
        for _ in range(count):
            self.particles.append(Particle(
                random.uniform(0, theme.SCREEN_W), -10,
                color=random.choice(colors), size=random.uniform(4, 10),
                lifetime=random.uniform(3, 6),
                velocity=(random.uniform(-50, 50), random.uniform(100, 300)),
                gravity=50))

    def emit_trail(self, x, y, color=theme.ACCENT) -> None:
        self.particles.append(Particle(
            x + random.uniform(-5, 5), y + random.uniform(-5, 5),
            color=color, size=random.uniform(1, 3),
            lifetime=random.uniform(0.3, 0.8),
            velocity=(random.uniform(-20, 20), random.uniform(-40, -10))))

    def update(self, dt) -> None:
        self.particles = [p for p in self.particles if p.update(dt)]

    def draw(self, surface: pygame.Surface) -> None:
        for p in self.particles:
            p.draw(surface)


class FloatingText:
    def __init__(self, text, x, y, color=theme.WHITE, font_size=28, lifetime=2.0):
        self.text = text
        self.x = x
        self.y = y
        self.color = color
        self.font = font(font_size, bold=True)
        self.lifetime = lifetime
        self.max_lifetime = lifetime
        self.vy = -60

    def update(self, dt) -> bool:
        self.y += self.vy * dt
        self.lifetime -= dt
        return self.lifetime > 0

    def draw(self, surface: pygame.Surface) -> None:
        progress = max(0.0, self.lifetime / self.max_lifetime)
        rendered = self.font.render(self.text, True, self.color)
        rendered.set_alpha(int(255 * progress))
        surface.blit(rendered, rendered.get_rect(center=(int(self.x), int(self.y))))


class Star:
    def __init__(self, w=None, h=None):
        self.w = w or theme.SCREEN_W
        self.h = h or theme.SCREEN_H
        self.x = random.uniform(0, self.w)
        self.y = random.uniform(0, self.h)
        self.size = random.uniform(1, 3)
        self.speed = random.uniform(0.3, 1.5)
        self.phase = random.uniform(0, 2 * math.pi)

    def update(self, dt, t) -> None:
        self.y += self.speed * dt * 20
        if self.y > self.h:
            self.y = 0
            self.x = random.uniform(0, self.w)
        self.brightness = int(128 + 127 * math.sin(t * self.speed + self.phase))

    def draw(self, surface: pygame.Surface) -> None:
        b = self.brightness
        pygame.draw.circle(surface, (b, b, min(255, b + 50)),
                           (int(self.x), int(self.y)), max(1, int(self.size)))


def draw_background(surface, stars, t) -> None:
    """Градиент + звёзды + северное сияние."""
    theme.draw_gradient(surface)
    for star in stars:
        star.update(1 / 60, t)
        star.draw(surface)

    aurora = pygame.Surface((theme.SCREEN_W, theme.SCREEN_H), pygame.SRCALPHA)
    for i in range(3):
        cx = theme.SCREEN_W // 2 + math.sin(t * 0.3 + i * 2) * 300
        cy = 150 + math.cos(t * 0.2 + i) * 50
        radius = 250 + math.sin(t * 0.5 + i) * 50
        colors = [(0, 100, 200, 8), (100, 0, 200, 6), (0, 200, 100, 5)]
        pygame.draw.circle(aurora, colors[i], (int(cx), int(cy)), int(radius))
    surface.blit(aurora, (0, 0))


def draw_title_wave(surface, text, center_x, y, t, size=72) -> None:
    """Заголовок с волновым эффектом по буквам."""
    f = font(size, bold=True)
    total_w = 0
    char_surfs = []
    for i, ch in enumerate(text):
        oy = math.sin(t * 3 + i * 0.5) * 8
        shift = int(128 + 127 * math.sin(t * 2 + i * 0.3))
        surf = f.render(ch, True, (shift, 200, 255))
        char_surfs.append((surf, oy))
        total_w += surf.get_width()
    x = center_x - total_w // 2
    for surf, oy in char_surfs:
        surface.blit(surf, (x, y + oy))
        x += surf.get_width()
