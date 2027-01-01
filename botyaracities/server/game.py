"""
Игровой цикл одного матча: таймер, валидация, боты, подсказки, таймауты.
Запускается в отдельном потоке LobbyServer'ом.
"""
import random
import threading
import time
import traceback

from botyaracities.shared.cities_db import CITIES_BY_LETTER, get_required_letter
from botyaracities.server.rules import (
    BotAI,
    available_cities,
    find_original_name,
    normalize,
    random_available_letter,
    validate_city,
)

START_LIVES = 3
DEFAULT_HINTS = 3


class GameMatch:
    """Один матч для 2 мест (человек или бот). Живёт в своём потоке."""

    def __init__(self, server, turn_time: int = 30):
        self.server = server
        self.turn_time_base = max(10, int(turn_time))
        self.lock = threading.Lock()
        self.used_cities: set[str] = set()
        self.scores = [0, 0]
        self.lives = [START_LIVES, START_LIVES]
        self.hints_left = [DEFAULT_HINTS, DEFAULT_HINTS]
        self.turn_number = 0
        self.required_letter: str | None = None
        self.current_player = 0
        self._pending_answer = None
        self.aborted = False
        self.bots = {seat: BotAI(server.bot_difficulty) for seat, p in enumerate(server.players)
                     if p is not None and p.is_bot}

    # ---------- вспомогательные ----------

    def get_turn_time(self) -> int:
        """Полное время первые 10 ходов, начиная с 11-го — вдвое меньше (не меньше 8с).

        Вызывается до инкремента turn_number, поэтому «сыгранных ходов» здесь
        на один меньше, чем номер текущего: сравнение строго меньше 10.
        """
        if self.turn_number < 10:
            return self.turn_time_base
        return max(8, self.turn_time_base // 2)

    def player_name(self, seat: int) -> str:
        """Имя игрока на месте. Соперник мог отключиться — место пустое."""
        players = self.server.players
        p = players[seat] if 0 <= seat < len(players) else None
        return p.name if p is not None else "Игрок"

    def broadcast(self, data: dict) -> None:
        self.server.broadcast(data)

    # ---------- основной цикл ----------

    def run(self) -> None:
        try:
            self.current_player = random.randint(0, 1)
            names = [self.player_name(seat) for seat in range(len(self.server.players))]
            self.broadcast({
                "type": "game_start",
                "players": names,
                "first_player": self.current_player,
                "lives": self.lives,
                "message": f"Игра начинается! Первым ходит {names[self.current_player]}",
            })
            time.sleep(1.2)

            while not self.aborted and self.server.phase == "playing":
                if self.lives[0] <= 0 or self.lives[1] <= 0:
                    if self.lives[0] <= 0 and self.lives[1] <= 0:
                        self._end_game("Ничья — жизни закончились у обоих!", winner=-1)
                    elif self.lives[0] <= 0:
                        self._end_game(f"{self.player_name(1)} победил!", winner=1)
                    else:
                        self._end_game(f"{self.player_name(0)} победил!", winner=0)
                    return

                self._run_turn()
                time.sleep(1.0)
        except Exception:
            traceback.print_exc()

    def _run_turn(self) -> None:
        turn_time = self.get_turn_time()
        self.turn_number += 1

        self.broadcast({
            "type": "turn_start",
            "current_player": self.current_player,
            "player_name": self.player_name(self.current_player),
            "required_letter": self.required_letter,
            "turn_time": turn_time,
            "turn_number": self.turn_number,
            "scores": self.scores,
            "lives": self.lives,
            "used_count": len(self.used_cities),
            "hints_left": self.hints_left,
        })

        bot_seat = self.current_player if self.current_player in self.bots else None
        bot_choice = None
        bot_delay = 0.0
        if bot_seat is not None:
            bot_choice = self.bots[bot_seat].choose_city(self.required_letter, self.used_cities)
            bot_delay = min(1.2 + random.uniform(0, 1.5), turn_time * 0.4)

        start_time = time.time()
        answered = False

        while time.time() - start_time < turn_time and not self.aborted \
                and self.server.phase == "playing":
            elapsed = time.time() - start_time

            with self.lock:
                pending = self._pending_answer
                self._pending_answer = None

            if pending is not None:
                answered = self._process_answer(pending[0], pending[1])
                if answered:
                    break
            elif bot_seat is not None and bot_choice and elapsed >= bot_delay:
                self._simulate_bot_typing(bot_seat, bot_choice)
                answered = self._process_answer(bot_seat, bot_choice)
                if answered:
                    break
            else:
                self.broadcast({
                    "type": "timer_tick",
                    "remaining": max(0.0, turn_time - elapsed),
                    "total": turn_time,
                })
                time.sleep(0.3)

        if answered or self.aborted or self.server.phase != "playing":
            return

        # Таймаут — игрок теряет жизнь
        loser = self.current_player
        self.lives[loser] -= 1
        new_letter = random_available_letter(self.used_cities)
        if new_letter:
            self.required_letter = new_letter
        msg = (f"Время вышло! {self.player_name(loser)} теряет жизнь "
               f"(осталось: {max(0, self.lives[loser])}).")
        if new_letter:
            msg += f" Новая буква: «{new_letter}»"

        self.broadcast({
            "type": "timeout",
            "player": loser,
            "player_name": self.player_name(loser),
            "lives": self.lives,
            "scores": self.scores,
            "new_letter": new_letter,
            "hints_left": self.hints_left,
            "message": msg,
        })
        self.current_player = 1 - self.current_player
        time.sleep(2.0)

    # ---------- обработка ответов ----------

    def _process_answer(self, seat: int, city: str) -> bool:
        if self.server.phase != "playing" or self.aborted:
            return True

        if seat != self.current_player:
            self.server.send_to(seat, {"type": "error", "message": "Сейчас не ваш ход!"})
            return False

        ok, reason = validate_city(city, self.used_cities, self.required_letter)
        if not ok:
            self.server.send_to(seat, {"type": "city_rejected", "city": city, "reason": reason})
            return False

        original = find_original_name(normalize(city))
        self.used_cities.add(normalize(city))
        next_letter = get_required_letter(original)
        self.scores[seat] += len(original)

        no_cities_left = not available_cities(next_letter, self.used_cities)
        if no_cities_left:
            new_letter = random_available_letter(self.used_cities)
            if not new_letter:
                self._end_game("Все города использованы — ничья!", winner=-1)
                return True
            self.required_letter = new_letter
            warning = f"На букву «{next_letter}» городов не осталось! Новая буква: «{new_letter}»"
        else:
            self.required_letter = next_letter
            warning = ""

        self.broadcast({
            "type": "city_accepted",
            "city": original,
            "player": seat,
            "player_name": self.player_name(seat),
            "next_letter": self.required_letter,
            "points": len(original),
            "no_cities_warning": no_cities_left,
            "warning_message": warning,
            "scores": self.scores,
            "lives": self.lives,
            "used_count": len(self.used_cities),
        })

        self.current_player = 1 - self.current_player
        return True

    def _simulate_bot_typing(self, seat: int, city: str) -> None:
        """Показывает другим игрокам, что бот «печатает»."""
        other = 1 - seat
        other_player = self.server.players[other]
        if other_player is None or other_player.is_bot:
            return
        shown = city[:1]
        for i in range(2, len(city) + 1):
            if self.aborted or self.server.phase != "playing":
                return
            self.server.send_to(other, {"type": "opponent_typing", "text": shown})
            time.sleep(0.09)
            shown = city[:i]

    def give_hint(self, seat: int) -> None:
        """Выдать подсказку игроку (за трату одной из трёх на игру)."""
        with self.lock:
            if self.hints_left[seat] <= 0:
                self.server.send_to(seat, {"type": "error", "message": "Подсказки закончились!"})
                return
            if self.required_letter:
                candidates = available_cities(self.required_letter, self.used_cities)
            else:
                candidates = [c for cities in CITIES_BY_LETTER.values()
                              for c in cities if normalize(c) not in self.used_cities]
            if not candidates:
                self.server.send_to(seat, {"type": "error", "message": "Подсказок нет!"})
                return
            self.hints_left[seat] -= 1
            city = random.choice(candidates)
        self.server.send_to(seat, {
            "type": "hint",
            "city": city,
            "hints_left": self.hints_left[seat],
        })

    def submit(self, seat: int, city: str) -> None:
        with self.lock:
            self._pending_answer = (seat, city)

    def _end_game(self, reason: str, winner: int) -> None:
        self.aborted = True
        self.server.finish_match(reason, winner, self.scores, self.lives)
