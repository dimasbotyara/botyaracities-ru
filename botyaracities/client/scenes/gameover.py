"""
Экран конца матча: победа/поражение, счёт, сердца, реванш.
Статистика пишется один раз при входе на экран.
"""
import math
import random

import pygame

from botyaracities.client import theme
from botyaracities.client.effects import draw_background, FloatingText
from botyaracities.client.scenes.base import Scene
from botyaracities.client.widgets import Button, draw_hearts, draw_panel, draw_star


class GameOverScene(Scene):
    name = "gameover"

    def enter(self, result: dict | None = None, cities_named: int = 0, **kwargs) -> None:
        self.mouse = (0, 0)
        self._back_requested = False
        self.result = result or {}
        self.players: list[str] = self.result.get("players", ["Игрок 1", "Игрок 2"])
        self.scores: list[int] = self.result.get("scores", [0, 0])
        self.lives: list[int] = self.result.get("lives", [0, 0])
        self.winner: int = self.result.get("winner", -1)
        self.reason: str = self.result.get("reason", "Игра окончена!")
        self.cities_named = cities_named or int(self.result.get("cities_named") or 0)
        host_id = self.result.get("host_id")
        if host_id is not None:
            self.app.host_id = host_id

        cx = theme.SCREEN_W // 2
        self.rematch_btn = Button(cx - 390, 600, 240, 56, "", theme.GREEN, 26)
        self.lobby_btn = Button(cx - 120, 600, 240, 56, "В ЛОББИ", theme.ACCENT, 26)
        self.menu_btn = Button(cx + 150, 600, 240, 56, "В МЕНЮ", theme.DARK_GRAY, 26)
        self._refresh_host_ui()

        # Эффекты и запись статистики
        my_id = self.app.player_id
        if my_id in (0, 1):
            won = (self.winner == my_id) if self.winner != -1 else None
            self.app.stats.record_match(won=won, cities=self.cities_named,
                                        score=self.scores[my_id] if my_id < len(self.scores) else 0)

        if self.winner == -1:
            self.app.floating_texts.append(FloatingText(
                "НИЧЬЯ!", cx, 140, theme.GRAY, 64, 5.0))
        elif self.winner == self.app.player_id:
            self.app.floating_texts.append(FloatingText(
                "ПОБЕДА!", cx, 140, theme.GOLD, 72, 5.0))
            self.app.effects.emit_confetti(300)
            self.app.sound.play("win")
        else:
            self.app.floating_texts.append(FloatingText(
                "ПОРАЖЕНИЕ...", cx, 140, theme.RED, 64, 5.0))
            self.app.sound.play("lose")

    # ------------------------------------------------------------------

    def _refresh_host_ui(self) -> None:
        """Кнопка реванша доступна только хосту — а хост мог и смениться за матч."""
        is_host = self.app.is_host
        self.rematch_btn.text = "РЕВАНШ" if is_host else "ОЖИДАНИЕ ХОСТА..."
        self.rematch_btn.color = theme.GREEN if is_host else theme.DARK_GRAY
        self.rematch_btn.set_enabled(is_host)

    def handle_event(self, event) -> bool:
        if self.rematch_btn.is_clicked(event):
            self.play_sound("start")
            self.app.send({"type": "rematch"})
            return True
        if self.lobby_btn.is_clicked(event):
            self.play_sound("click")
            self._back_requested = True
            self.app.send({"type": "back_to_lobby"})
            return True
        if self.menu_btn.is_clicked(event):
            self.play_sound("click")
            self.app.leave_and_menu()
            return True
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.leave_and_menu()
            return True
        return True

    def handle_message(self, msg: dict) -> bool:
        if msg.get("type") != "lobby":
            return False                    # game_start обрабатывает App
        self.app.note_lobby(msg)
        self._refresh_host_ui()
        # На экран лобби уходим только по собственной просьбе: молча переключать
        # игрока со свежей победы нельзя — он не увидит итог матча.
        if self._back_requested:
            self._back_requested = False
            self.app.switch_scene("lobby")
        return True

    def update(self, dt) -> None:
        self.mouse = pygame.mouse.get_pos()
        if self.winner == self.app.player_id and random.random() < 0.15:
            self.app.effects.emit_confetti(4)

    def draw(self, surface, t) -> None:
        draw_background(surface, self.app.stars, t)
        cx = theme.SCREEN_W // 2

        title = theme.font(60, bold=True).render("ИГРА ОКОНЧЕНА", True, theme.GOLD)
        pulse = 1 + 0.04 * math.sin(t * 3)
        scaled = pygame.transform.rotozoom(title, 0, pulse)
        surface.blit(scaled, scaled.get_rect(center=(cx, 130)))

        reason = theme.font(28).render(self.reason, True, theme.WHITE)
        surface.blit(reason, reason.get_rect(center=(cx, 190)))

        # Карточки игроков
        for i in range(2):
            name = self.players[i] if i < len(self.players) else f"Игрок {i + 1}"
            score = self.scores[i] if i < len(self.scores) else 0
            lives_count = self.lives[i] if i < len(self.lives) else 0
            is_me = i == self.app.player_id
            is_winner = i == self.winner

            x = cx - 380 if i == 0 else cx + 20
            rect = pygame.Rect(x, 240, 360, 280)
            draw_panel(surface, rect, 200)
            border = theme.GOLD if is_winner else theme.DARK_GRAY
            pygame.draw.rect(surface, border, rect, 3, border_radius=8)

            name_surf = theme.font(30).render(name[:18], True,
                                              theme.GREEN if is_me else theme.ACCENT)
            surface.blit(name_surf, name_surf.get_rect(center=(rect.centerx, rect.y + 40)))
            if is_me:
                me = theme.font(20).render("(это вы)", True, theme.GRAY)
                surface.blit(me, me.get_rect(center=(rect.centerx, rect.y + 68)))

            score_surf = theme.font(56, bold=True).render(str(score), True,
                                                          theme.GOLD if is_winner else theme.WHITE)
            surface.blit(score_surf, score_surf.get_rect(center=(rect.centerx, rect.y + 125)))
            pts = theme.font(20).render("очков", True, theme.GRAY)
            surface.blit(pts, pts.get_rect(center=(rect.centerx, rect.y + 160)))

            draw_hearts(surface, rect.centerx - 36, rect.y + 200, max(0, lives_count), scale=1.0)

            if is_winner:
                draw_star(surface, rect.x + 30, rect.y + 30, 14)
                badge = theme.font(20).render("ПОБЕДИТЕЛЬ", True, theme.GOLD)
                surface.blit(badge, (rect.x + 48, rect.y + 20))

        summary = theme.font(26).render(
            f"Городов названо за матч: {self.cities_named}", True, theme.GRAY)
        surface.blit(summary, summary.get_rect(center=(cx, 550)))

        for btn in (self.rematch_btn, self.lobby_btn, self.menu_btn):
            btn.update(self.mouse, 1 / 60)
            btn.draw(surface)

        if self.winner == self.app.player_id:
            tip = theme.font(22).render("Нажмите «Реванш», чтобы сыграть ещё раз!",
                                        True, theme.GREEN)
            surface.blit(tip, tip.get_rect(center=(cx, 700)))
