"""
Чистые правила игры + ИИ бота. Ничего не знает про сокеты — легко тестировать.
"""
import random

from botyaracities.shared.cities_db import (
    CITIES_BY_LETTER,
    CITIES_SET,
    get_required_letter,
    normalize,
)


def validate_city(city: str, used_cities: set[str], required_letter: str | None) -> tuple[bool, str]:
    """Проверить город. Возвращает (ok, причина)."""
    norm = normalize(city)
    if not norm:
        return False, "Введите название города!"
    if norm not in CITIES_SET:
        return False, f"«{city}» — нет такого города в базе!"
    if norm in used_cities:
        return False, f"«{city}» уже был назван!"
    if required_letter and city.strip()[0].upper() != required_letter:
        return False, f"Город должен начинаться на букву «{required_letter}»!"
    return True, "OK"


def find_original_name(norm: str) -> str:
    """Оригинальное написание города по нормализованному."""
    for c in CITIES_BY_LETTER.get(norm[0].upper(), []):
        if normalize(c) == norm:
            return c
    for cities in CITIES_BY_LETTER.values():
        for c in cities:
            if normalize(c) == norm:
                return c
    return norm.title()


def available_cities(letter: str, used_cities: set[str]) -> list[str]:
    """Все неиспользованные города на букву."""
    return [c for c in CITIES_BY_LETTER.get(letter, []) if normalize(c) not in used_cities]


def random_available_letter(used_cities: set[str]) -> str | None:
    """Случайная буква, на которую остались города. None — всё использовано."""
    letters = [l for l, cities in CITIES_BY_LETTER.items()
               if any(normalize(c) not in used_cities for c in cities)]
    return random.choice(letters) if letters else None


class BotAI:
    """
    Бот для игры в города.

    difficulty:
      easy   — случайный валидный город;
      normal — в 70% случаев старается оставить сопернику "плохую" букву;
      hard   — всегда выбирает ход, минимизирующий варианты соперника.
    """

    DIFFICULTIES = ("easy", "normal", "hard")

    def __init__(self, difficulty: str = "normal", rng: random.Random | None = None):
        if difficulty not in self.DIFFICULTIES:
            difficulty = "normal"
        self.difficulty = difficulty
        self.rng = rng or random.Random()

    def choose_city(self, required_letter: str | None, used_cities: set[str]) -> str | None:
        candidates = available_cities(required_letter, used_cities) if required_letter \
            else [c for cities in CITIES_BY_LETTER.values() for c in cities
                  if normalize(c) not in used_cities]
        if not candidates:
            return None

        if self.difficulty == "easy":
            return self.rng.choice(candidates)

        smart = self.difficulty == "hard" or self.rng.random() < 0.7
        if not smart:
            return self.rng.choice(candidates)

        # Оцениваем каждый ход: сколько городов останется сопернику на новую букву.
        best, best_score = [], None
        for city in candidates:
            next_letter = get_required_letter(city)
            remaining = len(available_cities(next_letter, used_cities | {normalize(city)}))
            # Буква без городов -> сервер перебросит букву заново: средняя позиция.
            score = remaining if remaining > 0 else 40
            if best_score is None or score < best_score:
                best, best_score = [city], score
            elif score == best_score:
                best.append(city)
        return self.rng.choice(best)
