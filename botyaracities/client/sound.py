"""
Звуковые эффекты, синтезируемые на лету — без внешних файлов.

Генерируем простые тоны (синус с огибающей) и склеиваем их в мелодии,
pygame.mixer.Sound принимает буфер int16.
"""
import array
import math

import pygame

RATE = 22050


def _tone(freq: float, ms: float, volume: float = 1.0, shape: str = "sine") -> array.array:
    n = int(RATE * ms / 1000)
    buf = array.array("h")
    for i in range(n):
        t = i / RATE
        if shape == "square":
            raw = 1.0 if math.sin(2 * math.pi * freq * t) >= 0 else -1.0
        elif shape == "triangle":
            raw = 2 / math.pi * math.asin(math.sin(2 * math.pi * freq * t))
        else:
            raw = math.sin(2 * math.pi * freq * t)
        # огибающая: короткая атака, плавное затухание
        fade_in = min(1.0, i / (RATE * 0.005))
        fade_out = min(1.0, (n - i) / (RATE * ms / 1000 * 0.4))
        sample = int(raw * volume * fade_in * fade_out * 32000)
        buf.append(max(-32000, min(32000, sample)))
    return buf


def _silence(ms: float) -> array.array:
    return array.array("h", [0] * int(RATE * ms / 1000))


def _noise(ms: float, volume: float = 1.0) -> array.array:
    import random
    n = int(RATE * ms / 1000)
    buf = array.array("h")
    for i in range(n):
        fade = (n - i) / n
        buf.append(int(random.uniform(-1, 1) * volume * fade * 16000))
    return buf


class SoundManager:
    """Загружает/синтезирует эффекты, раздаёт их с учётом общей громкости."""

    # название -> (список сегментов, базовая громкость)
    RECIPES = {
        "click":   ([_tone(1250, 45, 0.5)], 0.8),
        "send":    ([_tone(700, 35, 0.4)], 0.7),
        "join":    ([_tone(880, 70, 0.5), _tone(1320, 90, 0.5)], 0.9),
        "start":   ([_tone(523, 100, 0.6), _tone(659, 100, 0.6),
                     _tone(784, 100, 0.6), _tone(1047, 160, 0.6)], 1.0),
        "accept":  ([_tone(660, 60, 0.55), _tone(990, 90, 0.55)], 0.9),
        "reject":  ([_tone(330, 90, 0.5, "square"), _tone(196, 140, 0.5, "square")], 0.8),
        "timeout": ([_tone(140, 250, 0.8), _tone(110, 350, 0.8), _noise(180, 0.4)], 1.0),
        "tick":    ([_tone(1500, 30, 0.35)], 0.6),
        "hint":    ([_tone(1760, 50, 0.45), _tone(2217, 70, 0.45)], 0.8),
        "turn":    ([_tone(520, 60, 0.4), _tone(660, 70, 0.4)], 0.7),
        "win":     ([_tone(523, 120, 0.6), _tone(659, 120, 0.6), _tone(784, 120, 0.6),
                     _tone(1047, 150, 0.6), _tone(1319, 240, 0.7)], 1.0),
        "lose":    ([_tone(330, 180, 0.6), _tone(262, 180, 0.6), _tone(220, 260, 0.6),
                     _tone(165, 400, 0.7)], 1.0),
    }

    def __init__(self, enabled: bool = True, volume: float = 0.8):
        self.enabled = enabled
        self.volume = volume
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        if not enabled:
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(RATE, -16, 1, 512)
        except pygame.error:
            return
        for name, (segments, base) in self.RECIPES.items():
            buf = array.array("h")
            for seg in segments:
                buf.extend(seg)
            try:
                snd = pygame.mixer.Sound(buffer=bytes(buf))
                snd.set_volume(base * volume)
                self.sounds[name] = snd
            except pygame.error:
                pass

    def play(self, name: str) -> None:
        if not self.enabled:
            return
        snd = self.sounds.get(name)
        if snd:
            try:
                snd.play()
            except pygame.error:
                pass

    def set_volume(self, volume: float) -> None:
        self.volume = volume
        for name, snd in self.sounds.items():
            _, base = self.RECIPES[name]
            snd.set_volume(base * volume)
