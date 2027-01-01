"""
Лобби (комнат ожидания): слоты игроков, боты, старт игры, журнал сервера.
"""
import pygame

from botyaracities.client import theme
from botyaracities.client.effects import draw_background
from botyaracities.client.scenes.base import Scene
from botyaracities.client.widgets import Button, draw_hearts, draw_panel
from botyaracities.shared.discovery import get_local_ip


class LobbyScene(Scene):
    name = "lobby"

    def enter(self, **kwargs) -> None:
        self.auto_add_bot = bool(kwargs.get("auto_add_bot"))
        self.auto_start = bool(kwargs.get("auto_start"))
        self.lobby: dict | None = None
        self.error_text = ""
        self.error_timer = 0.0
        self.mouse = (0, 0)
        self._auto_bot_sent = False
        self._auto_start_sent = False

        w = theme.SCREEN_W
        cx = w // 2
        self.add_bot_btn = Button(cx - 330, 470, 240, 52, "ДОБАВИТЬ БОТА", theme.PURPLE, 26)
        self.remove_bot_btn = Button(cx - 60, 470, 240, 52, "УБРАТЬ БОТА", theme.DARK_GRAY, 26)
        self.start_btn = Button(cx - 180, 545, 360, 62, "НАЧАТЬ ИГРУ", theme.GREEN, 32)
        self.leave_btn = Button(cx - 140, 635, 280, 50, "ПОКИНУТЬ ЛОББИ", theme.DARK_GRAY, 26)

        # Сообщение могло прийти во время перехода между сценами —
        # забираем закэшированное состояние лобби.
        cached = self.app.latest_lobby
        if cached:
            self.app.latest_lobby = None
            self.handle_message(cached)

    def exit(self) -> None:
        self.app.latest_lobby = None

    # ------------------------------------------------------------------

    @property
    def my_id(self) -> int:
        return self.app.player_id

    def _is_host(self) -> bool:
        if not self.lobby:
            return self.my_id == 0
        return self.lobby.get("host_id") == self.my_id

    def _send(self, mtype: str, **fields) -> None:
        self.app.send({**{"type": mtype}, **fields})

    def _slots(self) -> list[dict | None]:
        """Нормализованный список из двух мест (dict или None)."""
        players = (self.lobby or {}).get("players") or []
        return [players[i] if i < len(players) else None for i in range(2)]

    def handle_event(self, event) -> bool:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE \
                or self.leave_btn.is_clicked(event):
            self.play_sound("click")
            self.app.leave_and_menu()
            return True

        if not self.lobby:
            return True
        host = self._is_host()
        players = [p for p in self._slots() if p]
        free_seat = any((p or {}).get("name") is None for p in players)
        has_bot = any((p or {}).get("is_bot") for p in players)
        full = len(players) == 2 and all((p or {}).get("name") is not None for p in players)

        if host and self.add_bot_btn.is_clicked(event):
            self.play_sound("click")
            self._send("add_bot")
        if host and has_bot and self.remove_bot_btn.is_clicked(event):
            self.play_sound("click")
            self._send("remove_bot")
        if host and full and self.start_btn.is_clicked(event):
            self.play_sound("start")
            self._send("start")
        return True

    def handle_message(self, msg: dict) -> bool:
        mtype = msg.get("type")
        if mtype == "lobby":
            self.lobby = msg["lobby"]
            self.app.note_lobby(msg)
            self._maybe_auto_setup()
            self._announce_players()
            return True
        if mtype == "error":
            self.error_text = msg.get("message", "")
            self.error_timer = 4.0
            self.play_sound("reject")
            return True
        if mtype == "joined":
            self.app.player_id = msg["player_id"]
            return True
        return False

    def _maybe_auto_setup(self) -> None:
        if not self.lobby or not (self.auto_add_bot or self.auto_start):
            return
        if not self._is_host():
            return
        players = [p for p in self._slots() if p]
        if self.auto_add_bot and not self._auto_bot_sent and \
                any((p or {}).get("name") is None for p in players):
            self._auto_bot_sent = True
            self._send("add_bot")
            return
        if self.auto_start and len(players) == 2 \
                and all((p or {}).get("name") is not None for p in players) \
                and not self._auto_start_sent:
            self._auto_start_sent = True
            self._send("start")

    def _announce_players(self) -> None:
        """Звук, когда в лобби появился новый человек."""
        players = (self.lobby or {}).get("players", [])
        names = {p["name"] for p in players if p["name"] and not p["is_bot"]}
        prev = getattr(self, "_prev_names", None)
        if prev is not None and len(names) > len(prev):
            self.play_sound("join")
        self._prev_names = names

    # ------------------------------------------------------------------

    def update(self, dt) -> None:
        self.mouse = pygame.mouse.get_pos()
        if self.error_timer > 0:
            self.error_timer -= dt

    def draw(self, surface, t) -> None:
        draw_background(surface, self.app.stars, t)
        w, h = theme.SCREEN_W, theme.SCREEN_H
        cx = w // 2

        title = theme.font(52, bold=True).render("ЛОББИ", True, theme.ACCENT)
        surface.blit(title, title.get_rect(center=(cx, 90)))

        lobby_name = (self.lobby or {}).get("name", "...")
        name_surf = theme.font(30).render(f"«{lobby_name}»", True, theme.GOLD)
        surface.blit(name_surf, name_surf.get_rect(center=(cx, 140)))

        players = self._slots()
        host_id = (self.lobby or {}).get("host_id", 0)

        # Карточки игроков
        card_w, card_h = 340, 200
        for i in range(2):
            x = cx - card_w - 20 if i == 0 else cx + 20
            rect = pygame.Rect(x, 210, card_w, card_h)
            p = players[i]
            draw_panel(surface, rect, 190)

            if p is None or p["name"] is None:
                txt = theme.font(34).render("СВОБОДНО", True, theme.DARK_GRAY)
                surface.blit(txt, txt.get_rect(center=(rect.centerx, rect.centery - 20)))
                sub = theme.font(22).render("ждём игрока...", True, theme.DARK_GRAY)
                surface.blit(sub, sub.get_rect(center=(rect.centerx, rect.centery + 25)))
                color = theme.DARK_GRAY
            elif p["is_bot"]:
                txt = theme.font(34).render(p["name"], True, theme.PURPLE)
                surface.blit(txt, txt.get_rect(center=(rect.centerx, rect.centery - 20)))
                sub = theme.font(22).render("компьютерный соперник", True, theme.GRAY)
                surface.blit(sub, sub.get_rect(center=(rect.centerx, rect.centery + 25)))
                color = theme.PURPLE
            else:
                color = theme.GREEN if i == self.my_id else theme.ACCENT
                txt = theme.font(34).render(p["name"], True, color)
                surface.blit(txt, txt.get_rect(center=(rect.centerx, rect.centery - 20)))
                roles = []
                if i == self.my_id:
                    roles.append("это вы")
                if i == host_id:
                    roles.append("хост")
                sub = theme.font(22).render(", ".join(roles) or "игрок", True, theme.GRAY)
                surface.blit(sub, sub.get_rect(center=(rect.centerx, rect.centery + 25)))
            pygame.draw.rect(surface, color, rect, 2, border_radius=8)
            draw_hearts(surface, rect.centerx - 32, rect.centery + 62, 3, scale=0.8)

        if not self.lobby:
            wait = theme.font(26).render("Подключение к лобби...", True, theme.GRAY)
            surface.blit(wait, wait.get_rect(center=(cx, 440)))

        # Кнопки
        host = self._is_host() and self.lobby is not None
        filled = [p for p in players if p and p.get("name")]
        free_seat = len(filled) < 2
        has_bot = any(p.get("is_bot") for p in filled)
        full = len(filled) == 2

        self.add_bot_btn.visible = host and not has_bot and free_seat
        self.remove_bot_btn.visible = host and has_bot
        self.start_btn.visible = host
        self.start_btn.set_enabled(full)
        self.start_btn.text = "НАЧАТЬ ИГРУ" if full else "ЖДЁМ ИГРОКА..."

        for btn in (self.add_bot_btn, self.remove_bot_btn, self.start_btn, self.leave_btn):
            btn.update(self.mouse, 1 / 60)
            btn.draw(surface)

        if not host and self.lobby:
            info = theme.font(24).render("Ожидание, пока хост начнёт игру...", True, theme.GRAY)
            surface.blit(info, info.get_rect(center=(cx, 452)))

        turn_time = ((self.lobby or {}).get("settings") or {}).get("turn_time", 30)
        settings_txt = theme.font(22).render(
            f"Ход: {turn_time} сек (после 10 ходов — вдвое меньше)", True, theme.GRAY)
        surface.blit(settings_txt, settings_txt.get_rect(center=(cx, 430)))

        # Подсказка, как подключиться вручную (для встроенного сервера)
        if self.app.hosted_server:
            port = self.app.hosted_server.port
            ip = get_local_ip()
            conn_txt = theme.font(20).render(
                f"Друг может подключиться вручную: {ip} : {port}", True, theme.DARK_GRAY)
            surface.blit(conn_txt, conn_txt.get_rect(center=(cx, 618)))

        # Журнал встроенного сервера
        if self.app.hosted_server and self.app.server_log:
            log_rect = pygame.Rect(cx - 300, 695, 600, 90)
            draw_panel(surface, log_rect, 150)
            clip = pygame.Rect(log_rect.x + 8, log_rect.y + 6, log_rect.w - 16, log_rect.h - 12)
            old_clip = surface.get_clip()
            surface.set_clip(clip)
            lines = self.app.server_log[-4:]
            for i, line in enumerate(lines):
                surf = theme.font(20).render(line, True, theme.GRAY)
                surface.blit(surf, (log_rect.x + 14, log_rect.y + 10 + i * 20))
            surface.set_clip(old_clip)

        if self.error_timer > 0 and self.error_text:
            err = theme.font(24).render(self.error_text, True, theme.RED)
            err.set_alpha(int(255 * min(1, self.error_timer)))
            surface.blit(err, err.get_rect(center=(cx, 770)))

        if self.app.banner_timer > 0:
            self.app.draw_banner(surface)
