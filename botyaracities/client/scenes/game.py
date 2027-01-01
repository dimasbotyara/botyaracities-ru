"""
Игровой экран: таймер, буква, счёт, жизни, история, подсказки, чат набора.
"""
import math
import random
import time

import pygame

from botyaracities.client import theme
from botyaracities.client.effects import draw_background, FloatingText
from botyaracities.client.scenes.base import Scene
from botyaracities.client.widgets import Button, InputBox, draw_hearts, draw_panel, draw_star


class GameScene(Scene):
    name = "game"

    def enter(self, start_msg: dict | None = None, **kwargs) -> None:
        w, h = theme.SCREEN_W, theme.SCREEN_H
        self.mouse = (0, 0)

        # Состояние матча
        self.player_names: list[str] = []
        self.scores = [0, 0]
        self.lives = [3, 3]
        self.current_player = -1
        self.required_letter: str | None = None
        self.turn_time = 30
        self.time_remaining = 30
        self.turn_number = 0
        self.used_count = 0
        self.hints_left = [3, 3]
        self.is_my_turn = False

        self.history: list[dict] = []
        self.opponent_typing = ""
        self.last_city = ""
        self.error_message = ""
        self.error_timer = 0.0
        self.accepted_flash = 0.0
        self.letter_scale = 1.0
        self.screen_shake = 0.0
        self._last_tick_second = 99
        self._last_typing_text = ""

        # UI
        self.city_input = InputBox(60, h - 75, 720, 50, "Введите город...", font_size=36)
        self.send_btn = Button(990, h - 75, 150, 50, "ОТПРАВИТЬ", theme.GREEN, 24)
        self.hint_btn = Button(800, h - 75, 170, 50, "ПОДСКАЗКА", theme.GOLD, 22)
        self.leave_btn = Button(theme.SCREEN_W - 126, 14, 110, 38, "ВЫЙТИ", theme.DARK_GRAY, 22)

        if start_msg:
            self._on_game_start(start_msg)

    # ------------------------------------------------------------------
    # Сеть

    def handle_message(self, msg: dict) -> bool:
        mtype = msg.get("type")
        handler = {
            "game_start": self._on_game_start,
            "turn_start": self._on_turn_start,
            "timer_tick": self._on_timer_tick,
            "opponent_typing": self._on_opponent_typing,
            "city_accepted": self._on_city_accepted,
            "city_rejected": self._on_city_rejected,
            "timeout": self._on_timeout,
            "hint": self._on_hint,
            "error": self._on_error,
            "game_over": self._on_game_over,
        }.get(mtype)
        if handler:
            handler(msg)
            return True
        if mtype == "lobby":
            # Обновление лобби часто приходит сразу после game_over (соперник
            # вышел) — не даём ему перебить переход на экран конца матча.
            if self.app.pending_scene_is("gameover"):
                self.app.note_lobby(msg)
            else:
                self.app.switch_scene("lobby")
            return True
        return False

    def _on_game_start(self, msg: dict) -> None:
        self.player_names = msg["players"]
        self.current_player = msg["first_player"]
        self.lives = list(msg.get("lives", [3, 3]))
        self.scores = [0, 0]
        self.history.clear()
        self.last_city = ""
        self.turn_number = 0
        self.used_count = 0
        self.app.floating_texts.append(FloatingText(
            "ИГРА НАЧАЛАСЬ!", theme.SCREEN_W // 2, theme.SCREEN_H // 2 - 60,
            theme.GOLD, 56, 2.6))
        self.app.effects.emit_confetti(80)
        self.play_sound("start")

    def _on_turn_start(self, msg: dict) -> None:
        self.current_player = msg["current_player"]
        self.required_letter = msg.get("required_letter")
        self.turn_time = msg["turn_time"]
        self.time_remaining = msg["turn_time"]
        self.turn_number = msg["turn_number"]
        self.scores = msg["scores"]
        self.lives = list(msg.get("lives", self.lives))
        self.used_count = msg["used_count"]
        hints = msg.get("hints_left")
        if hints:
            self.hints_left = list(hints)
        self.is_my_turn = (self.current_player == self.app.player_id)
        self.opponent_typing = ""
        self.city_input.active = self.is_my_turn
        self.city_input.glow_color = theme.GREEN if self.is_my_turn else theme.ACCENT
        if self.is_my_turn:
            self.city_input.text = ""
            self._last_tick_second = 99
            self.app.effects.emit(theme.SCREEN_W // 2, theme.SCREEN_H // 2, 15, color=theme.GREEN)
            self.play_sound("turn")
        if self.required_letter:
            self.letter_scale = 2.0

    def _on_timer_tick(self, msg: dict) -> None:
        self.time_remaining = msg["remaining"]

    def _on_opponent_typing(self, msg: dict) -> None:
        self.opponent_typing = msg["text"]

    def _on_city_accepted(self, msg: dict) -> None:
        city = msg["city"]
        player = msg["player"]
        self.scores = msg["scores"]
        self.lives = list(msg.get("lives", self.lives))
        self.used_count = msg.get("used_count", self.used_count)
        self.last_city = city

        color = theme.GREEN if player == self.app.player_id else theme.ACCENT
        self.history.append({
            "player": msg["player_name"], "city": city, "color": color, "time": time.time(),
        })

        self.accepted_flash = 1.0
        cx, cy = theme.SCREEN_W // 2, theme.SCREEN_H // 2
        self.app.effects.emit_burst(cx, cy, 40, colors=[color, theme.GOLD, theme.WHITE])
        self.app.floating_texts.append(FloatingText(f"+ {city}", cx, cy - 20, color, 42, 2.0))
        self.app.floating_texts.append(FloatingText(
            f"+{msg.get('points', len(city))} очк.", cx, cy + 30, theme.GOLD, 32, 1.5))
        if msg.get("no_cities_warning"):
            self.app.floating_texts.append(FloatingText(
                msg["warning_message"], cx, cy + 70, theme.RED, 28, 3.0))
            self.screen_shake = 8
        self.opponent_typing = ""
        self.play_sound("accept" if player == self.app.player_id else "send")

    def _on_city_rejected(self, msg: dict) -> None:
        self.error_message = msg["reason"]
        self.error_timer = 3.0
        self.city_input.shake()
        self.screen_shake = 5
        self.app.effects.emit(theme.SCREEN_W // 2, theme.SCREEN_H - 100, 15, color=theme.RED)
        self.app.floating_texts.append(FloatingText(
            "× " + msg["reason"], theme.SCREEN_W // 2, theme.SCREEN_H - 150,
            theme.RED, 30, 2.5))
        self.play_sound("reject")

    def _on_timeout(self, msg: dict) -> None:
        self.scores = msg["scores"]
        self.lives = list(msg.get("lives", self.lives))
        new_letter = msg.get("new_letter")
        cx, cy = theme.SCREEN_W // 2, theme.SCREEN_H // 2
        self.app.floating_texts.append(FloatingText(
            msg.get("message", "Время вышло!"), cx, cy - 50, theme.RED, 34, 3.5))
        self.app.floating_texts.append(FloatingText("-1 ЖИЗНЬ", cx, cy, theme.RED, 48, 3.0))
        if new_letter:
            self.app.floating_texts.append(FloatingText(
                f"Новая буква: {new_letter}", cx, cy + 50, theme.ACCENT, 36, 3.0))
            self.letter_scale = 2.5
        self.screen_shake = 15
        self.app.effects.emit_burst(cx, cy, 80,
                                    colors=[theme.RED, (255, 100, 0), (150, 0, 0)])
        self.play_sound("timeout")

    def _on_hint(self, msg: dict) -> None:
        self.hints_left[self.app.player_id] = msg.get("hints_left", 0)
        cx, cy = theme.SCREEN_W // 2, theme.SCREEN_H // 2
        self.app.floating_texts.append(FloatingText(
            f"Подсказка: {msg['city']}", cx, cy + 90, theme.GOLD, 36, 3.5))
        self.app.effects.emit_burst(cx, cy + 90, 25, colors=[theme.GOLD, theme.WHITE])
        self.play_sound("hint")

    def _on_error(self, msg: dict) -> None:
        self.error_message = msg.get("message", "")
        self.error_timer = 3.0

    def _on_game_over(self, msg: dict) -> None:
        self.app.switch_scene("gameover",
                              result=msg,
                              cities_named=len(self.history))
        return True

    # ------------------------------------------------------------------
    # События

    def handle_event(self, event) -> bool:
        if self.leave_btn.is_clicked(event):
            self.play_sound("click")
            self.app.leave_and_menu()
            return True

        if self.is_my_turn:
            result = self.city_input.handle_event(event)
            if result and result.strip():
                self._submit(result)
            if self.send_btn.is_clicked(event) and self.city_input.text.strip():
                self._submit(self.city_input.text)

        if self.hint_btn.is_clicked(event):
            if self.hints_left[self.app.player_id] > 0 and self.is_my_turn:
                self.app.send({"type": "hint"})
            elif not self.is_my_turn:
                self.error_message = "Подсказка доступна только в свой ход!"
                self.error_timer = 2.0
        return True

    def _submit(self, city: str) -> None:
        self.city_input.text = ""
        self.app.send({"type": "submit", "city": city.strip()})
        self.play_sound("send")

    # ------------------------------------------------------------------
    # Обновление

    def update(self, dt) -> None:
        self.mouse = pygame.mouse.get_pos()
        self.city_input.update(dt)
        for btn in (self.send_btn, self.hint_btn, self.leave_btn):
            btn.update(self.mouse, dt)

        # Плавный таймер между тиками сервера
        self.time_remaining = max(0.0, self.time_remaining - dt)

        # Тиканье в последние 5 секунд
        sec = int(self.time_remaining)
        if sec < self._last_tick_second and 0 < sec <= 5:
            self.play_sound("tick")
        self._last_tick_second = sec

        if self.error_timer > 0:
            self.error_timer -= dt
        if self.accepted_flash > 0:
            self.accepted_flash = max(0.0, self.accepted_flash - 3 * dt)
        if self.letter_scale > 1.0:
            self.letter_scale = max(1.0, self.letter_scale - 2.2 * dt)
        if self.screen_shake > 0:
            self.screen_shake *= 0.92
            if self.screen_shake < 0.5:
                self.screen_shake = 0

        # Отправка набранного текста сопернику
        if self.is_my_turn and self.city_input.text != self._last_typing_text:
            self._last_typing_text = self.city_input.text
            self.app.send({"type": "typing", "text": self._last_typing_text})

        if self.is_my_turn and random.random() < 0.25:
            self.app.effects.emit_trail(random.randint(0, 260), 95, theme.GREEN)

    # ------------------------------------------------------------------
    # Отрисовка

    def draw(self, surface, t) -> None:
        draw_background(surface, self.app.stars, t)

        shake_x = shake_y = 0
        if self.screen_shake > 0:
            shake_x = int(math.sin(t * 50) * self.screen_shake)
            shake_y = int(math.cos(t * 47) * self.screen_shake * 0.5)

        board = pygame.Surface((theme.SCREEN_W, theme.SCREEN_H), pygame.SRCALPHA)
        self._draw_top_bar(board, t)
        self._draw_turn_indicator(board, t)
        self._draw_letter(board, t)
        self._draw_scores(board)
        self._draw_lives(board)
        self._draw_history(board)
        self._draw_last_city(board, t)
        self._draw_opponent_typing(board)
        self._draw_bottom_bar(board)

        if self.accepted_flash > 0:
            flash = pygame.Surface((theme.SCREEN_W, theme.SCREEN_H), pygame.SRCALPHA)
            flash.fill((*theme.GREEN, int(30 * self.accepted_flash)))
            board.blit(flash, (0, 0))

        surface.blit(board, (shake_x, shake_y))

        # Поля ввода рисуем без тряски, чтобы удобно было печатать
        if self.is_my_turn:
            self.city_input.draw(surface)
        self.send_btn.draw(surface)
        self.hint_btn.draw(surface)
        self.leave_btn.draw(surface)
        hint_txt = f"осталось: {self.hints_left[self.app.player_id]}" \
            if self.app.player_id in (0, 1) else ""
        label = theme.font(18).render(hint_txt, True, theme.GRAY)
        surface.blit(label, label.get_rect(center=(self.hint_btn.rect.centerx,
                                                   self.hint_btn.rect.top - 10)))

    def _draw_top_bar(self, surface, t) -> None:
        bar = pygame.Surface((theme.SCREEN_W, 70), pygame.SRCALPHA)
        bar.fill((15, 15, 40, 220))
        surface.blit(bar, (0, 0))

        turn_surf = theme.font(24).render(f"Ход #{self.turn_number}", True, theme.GRAY)
        surface.blit(turn_surf, (20, 10))
        used_surf = theme.font(20).render(f"Городов названо: {self.used_count}", True, theme.GRAY)
        surface.blit(used_surf, (20, 40))

        # Таймер
        x, y, w, h = theme.SCREEN_W // 2 - 200, 15, 400, 35
        ratio = max(0.0, self.time_remaining / self.turn_time) if self.turn_time else 0
        pygame.draw.rect(surface, theme.DARK_GRAY, (x, y, w, h), border_radius=h // 2)
        fill_w = int(w * ratio)
        if fill_w > 0:
            if ratio > 0.5:
                color = theme.GREEN
            elif ratio > 0.25:
                color = theme.GOLD
            else:
                pulse = abs(math.sin(time.time() * 6))
                color = tuple(int(c * (0.5 + 0.5 * pulse)) for c in theme.RED)
            pygame.draw.rect(surface, color, (x, y, fill_w, h), border_radius=h // 2)
            shine = pygame.Surface((fill_w, h // 2), pygame.SRCALPHA)
            shine.fill((255, 255, 255, 40))
            surface.blit(shine, (x, y))
        time_surf = theme.font(28).render(f"{self.time_remaining:.0f}", True, theme.WHITE)
        surface.blit(time_surf, time_surf.get_rect(center=(x + w // 2, y + h // 2)))

        turn_time_small = theme.font(18).render(
            f"лимит хода: {self.turn_time}с", True, theme.GRAY)
        surface.blit(turn_time_small, turn_time_small.get_rect(center=(x + w // 2, y + h + 12)))

    def _draw_turn_indicator(self, surface, t) -> None:
        cx = theme.SCREEN_W // 2
        if self.is_my_turn:
            text, color = "ВАШ ХОД!", theme.GREEN
        else:
            opponent = self._opponent_name()
            text, color = f"Ход: {opponent}", theme.ACCENT
        pulse = 1 + 0.08 * math.sin(t * 4) if self.is_my_turn else 1.0
        f = theme.font(int(36 * pulse), bold=True)
        surf = f.render(text, True, color)
        rect = surf.get_rect(center=(cx, 105))
        if self.is_my_turn:
            glow = pygame.Surface((rect.w + 30, rect.h + 20), pygame.SRCALPHA)
            glow.fill((*theme.GREEN, 20))
            surface.blit(glow, (rect.x - 15, rect.y - 10))
        surface.blit(surf, rect)

    def _draw_letter(self, surface, t) -> None:
        cx, cy = theme.SCREEN_W // 2, 190
        if not self.required_letter:
            label = theme.font(34).render("Первый ход — любой город!", True, theme.ACCENT)
            surface.blit(label, label.get_rect(center=(cx, cy)))
            return
        pulse = 1 + 0.05 * math.sin(t * 3)
        fs = int(80 * self.letter_scale * pulse)
        glow = pygame.Surface((200, 200), pygame.SRCALPHA)
        r = int(60 * self.letter_scale * pulse)
        pygame.draw.circle(glow, (*theme.ACCENT, 30), (100, 100), r)
        pygame.draw.circle(glow, (*theme.ACCENT, 15), (100, 100), r + 20)
        surface.blit(glow, (cx - 100, cy - 100))
        letter = theme.font(fs, bold=True).render(self.required_letter, True, theme.ACCENT)
        surface.blit(letter, letter.get_rect(center=(cx, cy)))
        label = theme.font(22).render("город на букву:", True, theme.GRAY)
        surface.blit(label, label.get_rect(center=(cx, cy - 52)))

    def _draw_scores(self, surface) -> None:
        x, y = theme.SCREEN_W - 300, 80
        rect = pygame.Rect(x, y, 280, 110)
        draw_panel(surface, rect, 180)
        title_surf = theme.font(26, bold=True).render("СЧЁТ", True, theme.GOLD)
        surface.blit(title_surf, title_surf.get_rect(center=(x + 140, y + 22)))
        draw_star(surface, x + 24, y + 22, 9)
        for i in range(2):
            name = self.player_names[i] if i < len(self.player_names) else f"Игрок {i + 1}"
            score = self.scores[i] if i < len(self.scores) else 0
            is_me = i == self.app.player_id
            color = theme.GREEN if is_me else theme.ACCENT
            marker = " (вы)" if is_me else ""
            text = theme.font(24).render(f"{name[:16]}{marker}: {score}", True, color)
            surface.blit(text, (x + 15, y + 48 + i * 28))

    def _draw_lives(self, surface) -> None:
        x, y = theme.SCREEN_W - 300, 200
        rect = pygame.Rect(x, y, 280, 96)
        draw_panel(surface, rect, 180)
        title_surf = theme.font(26, bold=True).render("ЖИЗНИ", True, theme.RED)
        surface.blit(title_surf, title_surf.get_rect(center=(x + 140, y + 22)))
        for i in range(2):
            name = self.player_names[i] if i < len(self.player_names) else f"Игрок {i + 1}"
            lives_count = self.lives[i] if i < len(self.lives) else 3
            is_me = i == self.app.player_id
            color = theme.GREEN if is_me else theme.ACCENT
            name_surf = theme.font(20).render(name[:14], True, color)
            surface.blit(name_surf, (x + 15, y + 52 + i * 34))
            draw_hearts(surface, x + 160, y + 60 + i * 34, max(0, lives_count), scale=0.9)

    def _draw_history(self, surface) -> None:
        x, y, w, h = 20, 120, 280, theme.SCREEN_H - 240
        rect = pygame.Rect(x, y, w, h)
        draw_panel(surface, rect, 160)
        title = theme.font(22).render("История городов", True, theme.GRAY)
        surface.blit(title, (x + 10, y + 8))

        clip = pygame.Rect(x + 5, y + 34, w - 10, h - 42)
        old_clip = surface.get_clip()
        surface.set_clip(clip)
        visible = (h - 42) // 26
        start = max(0, len(self.history) - visible)
        for idx, entry in enumerate(self.history[start:]):
            ey = y + 38 + idx * 26
            age = time.time() - entry.get("time", 0)
            alpha = min(255, int(age * 500))
            num = theme.font(20).render(f"{start + idx + 1}.", True, theme.DARK_GRAY)
            num.set_alpha(alpha)
            surface.blit(num, (x + 5, ey))
            text = f"{entry['player']}: {entry['city']}"
            if len(text) > 28:
                text = text[:25] + "..."
            ct = theme.font(20).render(text, True, entry["color"])
            ct.set_alpha(alpha)
            surface.blit(ct, (x + 30, ey))
        surface.set_clip(old_clip)

    def _draw_last_city(self, surface, t) -> None:
        if not self.last_city:
            return
        cx = theme.SCREEN_W // 2
        city_surf = theme.font(52, bold=True).render(self.last_city, True, theme.GOLD)
        scaled = pygame.transform.rotozoom(city_surf, 0, 1 + 0.02 * math.sin(t * 2))
        surface.blit(scaled, scaled.get_rect(center=(cx, 300)))
        label = theme.font(20).render("последний город", True, theme.GRAY)
        surface.blit(label, label.get_rect(center=(cx, 330)))

    def _draw_opponent_typing(self, surface) -> None:
        if not self.opponent_typing or self.is_my_turn:
            return
        dots = "." * (int(time.time() * 3) % 4)
        text = f"{self._opponent_name()}: {self.opponent_typing}{dots}"
        surf = theme.font(24).render(text, True, theme.ACCENT2)
        bg_rect = surf.get_rect(topleft=(320, theme.SCREEN_H - 145)).inflate(12, 10)
        bg = pygame.Surface((bg_rect.w, bg_rect.h), pygame.SRCALPHA)
        bg.fill((*theme.PANEL_BG, 180))
        surface.blit(bg, bg_rect.topleft)
        pygame.draw.rect(surface, theme.ACCENT2, bg_rect, 1, border_radius=5)
        surface.blit(surf, (320, theme.SCREEN_H - 145))

    def _draw_bottom_bar(self, surface) -> None:
        h = theme.SCREEN_H
        bar = pygame.Surface((theme.SCREEN_W, 100), pygame.SRCALPHA)
        bar.fill((15, 15, 40, 220))
        surface.blit(bar, (0, h - 100))

        if not self.is_my_turn:
            wait = theme.font(26).render("Ожидание хода соперника...", True, theme.GRAY)
            surface.blit(wait, wait.get_rect(center=(theme.SCREEN_W // 2, h - 75)))

        if self.error_timer > 0 and self.error_message:
            err = theme.font(24).render(self.error_message, True, theme.RED)
            err.set_alpha(int(255 * min(1, self.error_timer)))
            surface.blit(err, err.get_rect(center=(theme.SCREEN_W // 2, h - 130)))

    def _opponent_name(self) -> str:
        other = 1 - self.app.player_id if self.app.player_id in (0, 1) else 0
        if 0 <= other < len(self.player_names):
            return self.player_names[other]
        return "Соперник"
