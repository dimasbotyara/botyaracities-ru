"""
Экран «Найти игру»: живой список лобби из UDP-поиска + ручное подключение.
"""
import math

import pygame

from botyaracities.client import theme
from botyaracities.client.effects import draw_background
from botyaracities.client.scenes.base import Scene
from botyaracities.client.widgets import Button, InputBox, draw_panel


class JoinScene(Scene):
    name = "join"

    def enter(self, **kwargs) -> None:
        w, h = theme.SCREEN_W, theme.SCREEN_H
        self.lobbies: list[dict] = []
        self.connecting_name = ""
        self.time = 0.0
        self.mouse = (0, 0)
        self._connect_thread = None
        self._connect_result: bool | None = None

        exclude = self.app.hosted_server.lobby_id if self.app.hosted_server else None
        self.app.browser.exclude_id = exclude
        self.browser_ok = self.app.browser.start()
        self.browser_warn = "" if self.browser_ok else \
            "UDP-порт 5557 занят другим приложением — автопоиск недоступен, " \
            "подключайтесь по IP вручную"

        self.ip_input = InputBox(w // 2 - 340, 596, 380, 46, "IP сервера...")
        self.ip_input.text = str(self.app.settings.get("last_ip") or "localhost")
        self.ip_input.glow_color = theme.GREEN
        self.port_input = InputBox(w // 2 + 60, 596, 120, 46, "Порт")
        self.port_input.text = str(self.app.settings.get("last_port") or 5555)
        self.connect_btn = Button(w // 2 + 200, 596, 170, 46, "ПОДКЛЮЧИТЬСЯ", theme.GREEN, 24)
        self.back_btn = Button(20, 20, 150, 44, "НАЗАД", theme.DARK_GRAY, 24)

    def exit(self) -> None:
        self.app.browser.close()

    # ------------------------------------------------------------------

    def handle_event(self, event) -> bool:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE \
                or self.back_btn.is_clicked(event):
            self.play_sound("click")
            self.app.switch_scene("menu")
            return True

        self.ip_input.handle_event(event)
        self.port_input.handle_event(event)

        if self.connect_btn.is_clicked(event):
            self._manual_connect()
            return True

        # Клик по строке лобби
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i, entry in enumerate(self.lobbies[:6]):
                rect = self._row_rect(i)
                if rect.collidepoint(event.pos):
                    self._connect(entry["host"], entry["port"],
                                  f"Лобби «{entry['name']}»")
                    return True
        return True

    def _manual_connect(self) -> None:
        host = self.ip_input.text.strip() or "localhost"
        try:
            port = int(self.port_input.text.strip() or 5555)
        except ValueError:
            self.app.show_banner("Порт должен быть числом!", 3.0)
            self.port_input.shake()
            return
        self.app.settings.set("last_ip", host)
        self.app.settings.set("last_port", port)
        self._connect(host, port, f"{host}:{port}")

    def _connect(self, host, port, label) -> None:
        if self._connect_thread:
            return
        self.connecting_name = label
        name = self.app.settings.player_name()
        import threading
        self._connect_thread = threading.Thread(
            target=self._connect_worker, args=(host, port, name), daemon=True)
        self._connect_thread.start()

    def _connect_worker(self, host, port, name) -> None:
        ok = self.app.connect_to(host, port, name)
        self._connect_result = ok

    def _row_rect(self, i: int) -> pygame.Rect:
        return pygame.Rect(theme.SCREEN_W // 2 - 350, 200 + i * 56, 700, 52)

    # ------------------------------------------------------------------

    def handle_message(self, msg: dict) -> bool:
        if msg.get("type") == "error":
            self.app.show_banner(msg.get("message", ""), 3.0)
            return True
        return False

    def update(self, dt) -> None:
        self.time += dt
        self.mouse = pygame.mouse.get_pos()
        self.ip_input.update(dt)
        self.port_input.update(dt)
        self.lobbies = self.app.browser.poll()

        if self._connect_result is not None:
            ok = self._connect_result
            self._connect_result = None
            self._connect_thread = None
            if ok:
                self.play_sound("join")
                self.app.switch_scene("lobby")
            else:
                self.connecting_name = ""
                self.app.show_banner("Не удалось подключиться!", 3.5)
                self.play_sound("reject")

    def draw(self, surface, t) -> None:
        draw_background(surface, self.app.stars, t)
        cx = theme.SCREEN_W // 2

        title = theme.font(56, bold=True).render("НАЙТИ ИГРУ", True, theme.ACCENT)
        surface.blit(title, title.get_rect(center=(cx, 100)))

        if self.browser_warn:
            warn = theme.font(20).render(self.browser_warn, True, theme.RED)
            surface.blit(warn, warn.get_rect(center=(cx, 640)))

        # Спиннер поиска
        if self.lobbies:
            sub = theme.font(24).render(
                f"Найдено лобби: {len(self.lobbies)} — кликните, чтобы подключиться",
                True, theme.GREEN)
        else:
            sub = theme.font(24).render(
                "Поиск лобби в локальной сети...", True, theme.GRAY)
        surface.blit(sub, sub.get_rect(center=(cx, 155)))
        for i in range(10):
            angle = t * 3 + i * (2 * math.pi / 10)
            x = cx + math.cos(angle) * 60
            y = 155 + math.sin(angle) * 16
            alpha = int(200 * (i / 10))
            dot = pygame.Surface((6, 6), pygame.SRCALPHA)
            pygame.draw.circle(dot, (*theme.ACCENT, alpha), (3, 3), 3)
            surface.blit(dot, (x - 3, y - 3))

        # Список лобби
        panel = pygame.Rect(cx - 350, 185, 700, 390)
        draw_panel(surface, panel, 170)
        if not self.lobbies:
            lines = [
                ("Пока ничего не найдено.", theme.WHITE),
                ("", 0),
                ("Запустите игру на другом компьютере и создайте лобби —", theme.GRAY),
                ("оно появится здесь автоматически.", theme.GRAY),
                ("", 0),
                ("Или подключитесь вручную по IP ниже.", theme.GRAY),
            ]
            y = 300
            for text, color in lines:
                if text:
                    surf = theme.font(26).render(text, True, color)
                    surface.blit(surf, surf.get_rect(center=(cx, y)))
                y += 34
        else:
            for i, entry in enumerate(self.lobbies[:6]):
                rect = self._row_rect(i)
                hovered = rect.collidepoint(self.mouse)
                if hovered:
                    hl = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
                    hl.fill((*theme.ACCENT, 40))
                    surface.blit(hl, rect.topleft)
                pygame.draw.rect(surface, theme.ACCENT if hovered else theme.DARK_GRAY,
                                 rect, 1, border_radius=8)
                name_surf = theme.font(28).render(entry["name"], True, theme.WHITE)
                surface.blit(name_surf, (rect.x + 16, rect.y + 12))
                if entry["players"] >= 2:
                    full = theme.font(22).render("МЕСТО ЗАНЯТО", True, theme.RED)
                    surface.blit(full, full.get_rect(midright=(rect.right - 16, rect.centery)))
                else:
                    info = theme.font(22).render(
                        f"{entry['host']}  ·  игроков: {entry['players']}/2", True, theme.GRAY)
                    surface.blit(info, info.get_rect(midright=(rect.right - 16, rect.centery)))

        # Ручное подключение
        manual_label = theme.font(24).render("Или вручную:", True, theme.WHITE)
        surface.blit(manual_label, (cx - 350, 566))
        self.ip_input.draw(surface)
        self.port_input.draw(surface)
        self.connect_btn.draw(surface)

        for btn in (self.connect_btn, self.back_btn):
            btn.update(self.mouse, 1 / 60)
            btn.draw(surface)

        if self.connecting_name:
            conn = theme.font(22).render(f"Подключение к {self.connecting_name}...",
                                         True, theme.GOLD)
            surface.blit(conn, conn.get_rect(center=(cx, 700)))

        if self.app.banner_timer > 0:
            self.app.draw_banner(surface)
