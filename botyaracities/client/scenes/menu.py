"""
Главное меню: имя, создание игры (встроенный сервер), поиск, игра с ботом,
правила и статистика — всё в одном экране с оверлеями.
"""
import random

import pygame

from botyaracities import GAME_TITLE, __version__
from botyaracities.client import theme
from botyaracities.client.effects import draw_background, draw_title_wave
from botyaracities.client.scenes.base import Scene
from botyaracities.client.widgets import Button, InputBox, Toggle, draw_panel


class MenuScene(Scene):
    name = "menu"

    def enter(self, **kwargs) -> None:
        w, h = theme.SCREEN_W, theme.SCREEN_H
        self.overlay: str | None = None
        self.mouse = (0, 0)

        self.name_input = InputBox(w // 2 - 175, 268, 350, 46, "Введите имя...")
        self.name_input.text = self.app.settings.get("player_name") or ""
        self.name_input.glow_color = theme.GOLD

        y = 350
        self.btn_create = Button(w // 2 - 210, y, 420, 58, "СОЗДАТЬ ИГРУ",
                                 theme.GREEN, 32, small_text="Поднять лобби в один клик")
        self.btn_join = Button(w // 2 - 210, y + 76, 420, 58, "НАЙТИ ИГРУ",
                               theme.ACCENT, 32, small_text="Автопоиск лобби по сети")
        self.btn_bot = Button(w // 2 - 210, y + 152, 420, 58, "ИГРА С БОТОМ",
                              theme.PURPLE, 32, small_text="Оффлайн, без ожидания")
        self.btn_help = Button(w // 2 - 210, y + 228, 420, 58, "КАК ИГРАТЬ", theme.ACCENT2, 30)
        self.btn_stats = Button(w // 2 - 210, y + 304, 420, 58, "СТАТИСТИКА", theme.GOLD, 30)

        self.sound_toggle = Toggle(w - 300, h - 66, "Звук", self.app.settings.get("sound"))

        # Оверлей «Создать игру»
        cx = w // 2
        self.create_input = InputBox(cx - 250, 222, 500, 46, "Название лобби...", max_len=32)
        self.create_input.text = self.app.settings.lobby_name()
        self.lan_toggle = Toggle(cx - 230, 312, "Показывать лобби в локальной сети",
                                 bool(self.app.settings.get("lan_visible")), width=460)
        stored_time = int(self.app.settings.get("turn_time") or 30)
        self.turn_time = stored_time if stored_time in (15, 30, 45) else 30
        stored_diff = str(self.app.settings.get("bot_difficulty") or "normal")
        self.difficulty = stored_diff if stored_diff in ("easy", "normal", "hard") else "normal"
        self.time_buttons = [
            Button(cx - 245, 368, 150, 44, "15 сек", theme.ACCENT, 24),
            Button(cx - 75, 368, 150, 44, "30 сек", theme.ACCENT, 24),
            Button(cx + 95, 368, 150, 44, "45 сек", theme.ACCENT, 24),
        ]
        self.diff_buttons = [
            Button(cx - 245, 436, 150, 44, "Бот: лёгкий", theme.PURPLE, 22),
            Button(cx - 75, 436, 150, 44, "Бот: обычный", theme.PURPLE, 22),
            Button(cx + 95, 436, 150, 44, "Бот: сложный", theme.PURPLE, 22),
        ]
        self.btn_do_create = Button(cx - 260, 510, 250, 54, "СОЗДАТЬ", theme.GREEN, 28)
        self.btn_cancel_create = Button(cx + 10, 510, 250, 54, "ОТМЕНА", theme.DARK_GRAY, 28)

        # Оверлей «Правила»
        self.btn_close_help = Button(cx - 120, 606, 240, 50, "ПОНЯТНО", theme.ACCENT, 26)

        # Оверлей «Статистика»
        self.btn_close_stats = Button(cx - 250, 570, 240, 50, "ЗАКРЫТЬ", theme.ACCENT, 26)
        self.btn_reset_stats = Button(cx + 10, 570, 240, 50, "СБРОСИТЬ", theme.DARK_GRAY, 24)

    # ------------------------------------------------------------------

    def handle_event(self, event) -> bool:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if self.overlay:
                self.overlay = None
                return True

        if self.overlay == "create":
            return self._handle_create_overlay(event)
        if self.overlay == "help":
            if self.btn_close_help.is_clicked(event):
                self.overlay = None
                self.play_sound("click")
            return True
        if self.overlay == "stats":
            if self.btn_close_stats.is_clicked(event):
                self.overlay = None
                self.play_sound("click")
            elif self.btn_reset_stats.is_clicked(event):
                self.app.stats.reset()
                self.play_sound("reject")
            return True

        # Основное меню
        self.name_input.handle_event(event)
        if self.sound_toggle.handle_event(event):
            self.app.set_sound(self.sound_toggle.value)
            self.play_sound("click")

        for btn, action in [
            (self.btn_create, lambda: self._open_create()),
            (self.btn_join, self._go_join),
            (self.btn_bot, self._quick_bot_game),
            (self.btn_help, lambda: self._set_overlay("help")),
            (self.btn_stats, lambda: self._set_overlay("stats")),
        ]:
            if btn.is_clicked(event):
                self.play_sound("click")
                action()
                return True
        return True

    def _handle_create_overlay(self, event) -> bool:
        self.create_input.handle_event(event)
        if self.lan_toggle.handle_event(event):
            self.play_sound("click")
        for i, btn in enumerate(self.time_buttons):
            if btn.is_clicked(event):
                self.turn_time = (15, 30, 45)[i]
                self.play_sound("click")
        for i, btn in enumerate(self.diff_buttons):
            if btn.is_clicked(event):
                self.difficulty = ("easy", "normal", "hard")[i]
                self.play_sound("click")
        if self.btn_do_create.is_clicked(event):
            self.play_sound("join")
            self._do_create()
        elif self.btn_cancel_create.is_clicked(event):
            self.overlay = None
            self.play_sound("click")
        return True

    # ------------------------------------------------------------------

    def _set_overlay(self, name: str) -> None:
        self.overlay = name

    def _open_create(self) -> None:
        self.create_input.text = self.app.settings.lobby_name()
        self.overlay = "create"

    def _save_prefs(self) -> None:
        name = self.name_input.text.strip()[:16] or "Игрок"
        # настройки матча тоже переживают запуск — иначе «ИГРА С БОТОМ» и окно
        # «Создать игру» каждый раз возвращаются к значениям по умолчанию
        self.app.settings.set_many(
            player_name=name,
            lobby_name=self.create_input.text.strip()[:32],
            lan_visible=bool(self.lan_toggle.value),
            turn_time=int(self.turn_time),
            bot_difficulty=self.difficulty,
        )

    def _go_join(self) -> None:
        self._save_prefs()
        self.app.switch_scene("join")

    def _do_create(self) -> None:
        self._save_prefs()
        name = self.app.settings.player_name()
        lobby_name = self.create_input.text.strip()[:32] or f"Игра {name}"
        port = self.app.host_game(lobby_name, lan_visible=bool(self.lan_toggle.value),
                                  turn_time=self.turn_time, bot_difficulty=self.difficulty)
        if self.app.connect_to("127.0.0.1", port, name):
            self.app.switch_scene("lobby")
        else:
            self.app.close_server()

    def _quick_bot_game(self) -> None:
        self._save_prefs()
        name = self.app.settings.player_name()
        port = self.app.host_game(f"Игра {name}", lan_visible=False,
                                  turn_time=int(self.app.settings.get("turn_time") or 30),
                                  bot_difficulty=self.difficulty)
        if self.app.connect_to("127.0.0.1", port, name):
            self.app.switch_scene("lobby", auto_add_bot=True, auto_start=True)
        else:
            self.app.close_server()

    # ------------------------------------------------------------------

    def handle_message(self, msg: dict) -> bool:
        return False

    def update(self, dt) -> None:
        self.mouse = pygame.mouse.get_pos()
        self.name_input.update(dt)
        if self.overlay == "create":
            self.create_input.update(dt)
        if random.random() < 0.08:
            self.app.effects.emit_trail(random.randint(0, theme.SCREEN_W),
                                        random.randint(0, theme.SCREEN_H),
                                        random.choice([theme.ACCENT, theme.ACCENT2]))

    def _button_list(self):
        btns = [self.btn_create, self.btn_join, self.btn_bot, self.btn_help, self.btn_stats]
        if self.overlay == "create":
            btns += self.time_buttons + self.diff_buttons + [
                self.btn_do_create, self.btn_cancel_create]
        elif self.overlay == "help":
            btns.append(self.btn_close_help)
        elif self.overlay == "stats":
            btns += [self.btn_close_stats, self.btn_reset_stats]
        return btns

    def draw(self, surface, t) -> None:
        draw_background(surface, self.app.stars, t)
        cx = theme.SCREEN_W // 2

        draw_title_wave(surface, GAME_TITLE, cx, 100, t, size=76)
        sub = theme.font(30).render("Локальная сетевая игра для двух игроков", True, theme.GRAY)
        surface.blit(sub, sub.get_rect(center=(cx, 195)))

        for btn in self._button_list():
            btn.update(self.mouse, 1 / 60)

        # Поля и кнопки
        label = theme.font(24).render("Ваше имя", True, theme.WHITE)
        surface.blit(label, (self.name_input.rect.x, 240))
        self.name_input.draw(surface)
        for btn in (self.btn_create, self.btn_join, self.btn_bot, self.btn_help, self.btn_stats):
            btn.draw(surface)
        self.sound_toggle.update(self.mouse)
        self.sound_toggle.draw(surface)
        ver = theme.font(20).render(f"v{__version__}", True, theme.DARK_GRAY)
        surface.blit(ver, (16, theme.SCREEN_H - 30))

        if self.app.banner_timer > 0:
            self.app.draw_banner(surface)

        if self.overlay:
            dim = pygame.Surface((theme.SCREEN_W, theme.SCREEN_H), pygame.SRCALPHA)
            dim.fill((0, 0, 0, 150))
            surface.blit(dim, (0, 0))
            if self.overlay == "create":
                self._draw_create_overlay(surface)
            elif self.overlay == "help":
                self._draw_help_overlay(surface)
            elif self.overlay == "stats":
                self._draw_stats_overlay(surface)

    # ------------------------------------------------------------------

    def _draw_create_overlay(self, surface) -> None:
        cx = theme.SCREEN_W // 2
        rect = pygame.Rect(cx - 310, 150, 620, 460)
        draw_panel(surface, rect, 220)
        title = theme.font(34, bold=True).render("Новая игра", True, theme.GOLD)
        surface.blit(title, title.get_rect(center=(cx, 180)))

        label = theme.font(24).render("Название лобби", True, theme.WHITE)
        surface.blit(label, (cx - 250, 200))
        self.create_input.draw(surface)

        self.lan_toggle.draw(surface)
        hint = theme.font(20).render(
            "Соперник найдёт вас автоматически в разделе «Найти игру»", True, theme.GRAY)
        surface.blit(hint, hint.get_rect(center=(cx, 352)))

        for i, btn in enumerate(self.time_buttons):
            btn.draw(surface)
            if (15, 30, 45)[i] == self.turn_time:
                pygame.draw.rect(surface, theme.GOLD, btn.rect, 3, border_radius=12)
        for i, btn in enumerate(self.diff_buttons):
            btn.draw(surface)
            if ("easy", "normal", "hard")[i] == self.difficulty:
                pygame.draw.rect(surface, theme.GOLD, btn.rect, 3, border_radius=12)

        self.btn_do_create.draw(surface)
        self.btn_cancel_create.draw(surface)

    def _draw_help_overlay(self, surface) -> None:
        cx = theme.SCREEN_W // 2
        rect = pygame.Rect(cx - 380, 120, 760, 560)
        draw_panel(surface, rect, 220)
        title = theme.font(40, bold=True).render("Как играть", True, theme.GOLD)
        surface.blit(title, title.get_rect(center=(cx, 160)))

        lines = [
            ("Два игрока по очереди называют города России.", theme.WHITE),
            ("Каждый следующий город начинается с последней буквы", theme.WHITE),
            ("предыдущего. Буквы Ь Ъ Ы Й Ё пропускаются.", theme.WHITE),
            ("", 0),
            ("На ход даётся 30 секунд — не успел, теряешь жизнь.", theme.WHITE),
            ("После 10 ходов время сокращается вдвое!", theme.WHITE),
            ("Три потерянные жизни — поражение.", theme.RED),
            ("", 0),
            ("Очки = длина названного города.", theme.GOLD),
            ("Города не повторяются. База — настоящие города России.", theme.WHITE),
            ("", 0),
            ("Подсказка: 3 раза за игру можно подсмотреть", theme.ACCENT),
            ("валидный город — кнопка в игровом экране.", theme.ACCENT),
            ("", 0),
            ("Маленький трюк: завершайте город буквой,", theme.GRAY),
            ("на которую у соперника мало вариантов!", theme.GRAY),
        ]
        y = 205
        for text, color in lines:
            if text:
                surf = theme.font(26).render(text, True, color)
                surface.blit(surf, surf.get_rect(center=(cx, y)))
            y += 25
        self.btn_close_help.draw(surface)

    def _draw_stats_overlay(self, surface) -> None:
        cx = theme.SCREEN_W // 2
        rect = pygame.Rect(cx - 280, 160, 560, 480)
        draw_panel(surface, rect, 220)
        title = theme.font(40, bold=True).render("Статистика", True, theme.GOLD)
        surface.blit(title, title.get_rect(center=(cx, 200)))

        s = self.app.stats
        rows = [
            ("Матчей сыграно", s.get("games")),
            ("Победы", s.get("wins")),
            ("Поражения", s.get("losses")),
            ("Ничьи", s.get("draws")),
            ("Городов названо", s.get("cities_named")),
            ("Лучший счёт за игру", s.get("best_score")),
        ]
        y = 250
        for label, value in rows:
            l_surf = theme.font(28).render(label, True, theme.GRAY)
            surface.blit(l_surf, (cx - 230, y))
            v_surf = theme.font(30).render(str(value), True, theme.WHITE)
            surface.blit(v_surf, v_surf.get_rect(midright=(cx + 230, y + 15)))
            y += 44

        if s.get("games"):
            winrate = 100 * s.get("wins") / max(1, s.get("games"))
            wr_surf = theme.font(26).render(f"Процент побед: {winrate:.0f}%",
                                            True, theme.ACCENT)
            surface.blit(wr_surf, wr_surf.get_rect(center=(cx, y + 6)))
        self.btn_close_stats.draw(surface)
        self.btn_reset_stats.draw(surface)
