#!/usr/bin/env python3
"""
Регрессии на найденные баги: экран конца матча, вежливый выход, отказ сервера,
скорость UDP-поллинга, границы таймера хода и живучесть статистики.

Запуск:  python -m unittest discover -s tests
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def pump(apps, seconds: float, stop=None) -> bool:
    """Прокрутить кадры одного или нескольких клиентов.

    stop(app) -> True досрочно останавливает (для одного приложения).
    """
    if not isinstance(apps, (list, tuple)):
        apps = [apps]
    deadline = time.time() + seconds
    while time.time() < deadline:
        for app in apps:
            app.step(1 / 60, time.time() % 100)
        if stop and stop(apps[0]):
            return True
        time.sleep(0.002)
    return bool(stop and stop(apps[0]))


class TestConnectionClient(unittest.TestCase):
    """Клиентское подключение: отказ полного лобби и вежливый выход."""

    def setUp(self):
        from botyaracities.server.lobby import LobbyServer
        self.logs: list[str] = []
        self.srv = LobbyServer("Регресс", lan_visible=False, turn_time=30,
                               on_event=self.logs.append)
        self.port = self.srv.start()

    def tearDown(self):
        self.srv.close()
        time.sleep(0.1)

    def _connect(self, name):
        from botyaracities.client.connection import NetClient
        return NetClient.connect("127.0.0.1", self.port, name)

    def test_connect_returns_player_id(self):
        client = self._connect("Аня")
        self.addCleanup(client.close)
        self.assertEqual(client.player_id, 0)

    def test_connect_raises_when_lobby_full(self):
        """Раньше connect() возвращал успех, а клиент ловил «соединение потеряно»."""
        a = self._connect("Аня")
        b = self._connect("Боря")
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        with self.assertRaises(OSError) as ctx:
            self._connect("Ваня")
        self.assertIn("Лобби заполнено", str(ctx.exception))

    def test_leave_frees_seat_promptly(self):
        """Без shutdown() сокет не закрывался: «призрак» держал место вечно."""
        a = self._connect("Аня")
        b = self._connect("Боря")
        self.addCleanup(a.close)
        deadline = time.time() + 3.0
        b.close()
        while time.time() < deadline and self.srv.players[1] is not None:
            time.sleep(0.02)
        self.assertIsNone(self.srv.players[1], "место не освободилось после выхода")
        self.assertIn("Боря вышел", self.logs)

    def test_reconnect_after_leave(self):
        a = self._connect("Аня")
        b = self._connect("Боря")
        b.close()
        self.assertTrue(pump_until(lambda: self.srv.players[1] is None, 3.0),
                        "сервер не отпустил ушедшего игрока")
        c = self._connect("Ваня")
        self.addCleanup(a.close)
        self.addCleanup(c.close)
        self.assertEqual(c.player_id, 1)


def pump_until(predicate, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


class TestLobbyBrowserPerformance(unittest.TestCase):
    def test_poll_does_not_block_the_frame_loop(self):
        """poll() дёргают каждый кадр: блокирующий recv превращал экран
        «Найти игру» в слайд-шоу (~2 кадра в секунду)."""
        from botyaracities.shared.discovery import LobbyAnnouncer, LobbyBrowser
        browser = LobbyBrowser()
        self.assertTrue(browser.start())
        announcers = [LobbyAnnouncer(f"reg-{i}", f"Лобби {i}", 5600 + i, status_fn=lambda: 1)
                      for i in range(3)]
        try:
            for ann in announcers:
                ann.start()
            time.sleep(0.9)
            worst = 0.0
            for _ in range(10):
                t0 = time.perf_counter()
                found = browser.poll()
                worst = max(worst, (time.perf_counter() - t0) * 1000)
                time.sleep(0.01)
            self.assertEqual(len(found), 3, f"лобби найдены не все: {found}")
            self.assertLess(worst, 50.0, f"poll() блокирует на {worst:.0f} мс")
        finally:
            for ann in announcers:
                ann.stop()
            browser.close()


class TestTurnTime(unittest.TestCase):
    def _match(self, base=30):
        from botyaracities.server.game import GameMatch

        class FakeServer:
            players = [None, None]
            bot_difficulty = "normal"
            phase = "lobby"
        return GameMatch(FakeServer(), turn_time=base)

    def test_halving_starts_after_ten_turns(self):
        """«После 10 ходов — вдвое меньше»: 11-й ход уже укороченный."""
        m = self._match(30)
        for turn_number in range(1, 11):
            m.turn_number = turn_number - 1        # вызов до инкремента
            self.assertEqual(m.get_turn_time(), 30, f"ход №{turn_number}")
        m.turn_number = 10
        self.assertEqual(m.get_turn_time(), 15, "ход №11 должен быть вдвое короче")

    def test_turn_time_floor(self):
        m = self._match(15)
        m.turn_number = 40
        self.assertEqual(m.get_turn_time(), 8)

    def test_player_name_handles_empty_seat(self):
        """Гонка: соперник отключился, а матч ещё читает его имя."""
        m = self._match()
        self.assertEqual(m.player_name(0), "Игрок")
        self.assertEqual(m.player_name(9), "Игрок")


class TestServerMessages(unittest.TestCase):
    def test_game_over_carries_cities_and_host(self):
        """App-обработчик game_over берёт cities_named из сообщения сервера."""
        from botyaracities.client.connection import NetClient
        from botyaracities.server.lobby import LobbyServer
        srv = LobbyServer("Месседжи", lan_visible=False, turn_time=30, on_event=lambda m: None)
        port = srv.start()
        try:
            a = NetClient.connect("127.0.0.1", port, "Аня")
            b = NetClient.connect("127.0.0.1", port, "Боря")
            a.send({"type": "start"})
            self.assertTrue(pump_until(lambda: srv.match is not None, 5.0), "матч не начался")
            srv.match.used_cities.update({"москва", "абакан"})
            srv.finish_match("тест", 0, [10, 5], [3, 2])
            over = _collect(a, "game_over", 3.0)
            self.assertIsNotNone(over, "нет game_over")
            self.assertIn("cities_named", over)
            self.assertEqual(over["cities_named"], 2)
            self.assertEqual(over["host_id"], 0)
            a.close()
            b.close()
        finally:
            srv.close()


def _collect(client, mtype: str, timeout: float) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        for msg in client.poll():
            if msg.get("type") == mtype:
                return msg
        time.sleep(0.02)
    return None


class TestGameOverScreen(unittest.TestCase):
    """Экран конца матча рисовался с NameError (не импортирован math)."""

    def _app(self):
        from botyaracities.client.app import GameApp
        app = GameApp()
        stats_file = Path(self.tmp.name) / "stats.json"
        import botyaracities.settings as settings
        self._old_stats_file = settings.STATS_FILE
        settings.STATS_FILE = stats_file
        app.stats._data = dict(settings.DEFAULT_STATS)
        return app

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        import botyaracities.settings as settings
        if getattr(self, "_old_stats_file", None) is not None:
            settings.STATS_FILE = self._old_stats_file
        self.tmp.cleanup()

    def test_scene_draws_without_crash(self):
        app = self._app()
        app.player_id = 0
        try:
            app.switch_scene("gameover", result={
                "winner": 0, "players": ["Аня", "Боря"], "scores": [42, 10],
                "lives": [3, 0], "reason": "тест", "host_id": 0, "cities_named": 7,
            }, cities_named=7)
            self.assertTrue(pump(app, 1.5, lambda a: a.scene.name == "gameover"))
            self.assertEqual(app.scene.name, "gameover")
            app.scene.draw(app.screen, 1.0)          # тут и падал NameError
            self.assertEqual(app.stats.get("games"), 1)
            self.assertEqual(app.stats.get("wins"), 1)
            self.assertEqual(app.stats.get("cities_named"), 7)
        finally:
            app.running = False
            app.close_net()
            app.close_server()

    def test_rematch_enabled_for_real_host(self):
        """После передачи хоста кнопка реванша включается у нового хоста."""
        app = self._app()
        try:
            app.player_id = 1
            app.host_id = 1          # хост вышел, место перешло к игроку 1
            app.switch_scene("gameover", result={"winner": 1, "players": ["А", "Б"],
                                                 "scores": [1, 2], "lives": [0, 3]},
                             cities_named=3)
            self.assertTrue(pump(app, 1.5, lambda a: a.scene.name == "gameover"))
            self.assertTrue(app.is_host)
            self.assertTrue(app.scene.rematch_btn.enabled)
            self.assertEqual(app.scene.rematch_btn.text, "РЕВАНШ")
        finally:
            app.running = False
            app.close_net()
            app.close_server()


class TestWinnerKeepsGameOverScreen(unittest.TestCase):
    """Соперник вышел — победитель должен увидеть итог, а не улететь в лобби."""

    def test_opponent_leave_records_match(self):
        from botyaracities.client.app import GameApp
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        import botyaracities.settings as settings
        old = settings.STATS_FILE
        settings.STATS_FILE = Path(tmp.name) / "stats.json"
        a = GameApp()
        b = GameApp()
        a.stats._data = dict(settings.DEFAULT_STATS)
        b.stats._data = dict(settings.DEFAULT_STATS)
        try:
            port = a.host_game("Регресс", lan_visible=False, turn_time=30)
            self.assertTrue(a.connect_to("127.0.0.1", port, "Аня"))
            self.assertTrue(b.connect_to("127.0.0.1", port, "Боря"))
            both_in = lambda name: (a.scene.name == name and b.scene.name == name)
            self.assertTrue(pump([a, b], 5.0, lambda _: both_in("lobby")),
                            "клиенты не попали в лобби")
            a.send({"type": "start"})
            self.assertTrue(pump([a, b], 6.0, lambda _: both_in("game")),
                            "матч не начался у обоих")

            b.leave_and_menu()
            pump([a, b], 3.0)
            self.assertEqual(a.scene.name, "gameover",
                             "экран победы перебили сообщением о лобби")
            self.assertEqual(a.stats.get("games"), 1, "матч не записан в статистику")
            self.assertEqual(a.stats.get("wins"), 1)
        finally:
            for app in (a, b):
                app.running = False
                app.close_net()
                app.close_server()
            settings.STATS_FILE = old


class TestSettingsPersistence(unittest.TestCase):
    def test_corrupt_stats_file_is_survivable(self):
        """Битые значения в stats.json не должны ронять запись результата."""
        import botyaracities.settings as settings
        with tempfile.TemporaryDirectory() as tmp:
            stats = Path(tmp) / "stats.json"
            stats.write_text('{"games": "много", "wins": null, "best_score": "3"}',
                             encoding="utf-8")
            old = settings.STATS_FILE
            settings.STATS_FILE = stats
            try:
                s = settings.Stats()
                s.record_match(won=True, cities=5, score=12)
                self.assertEqual(s.get("games"), 1)
                self.assertEqual(s.get("wins"), 1)
                self.assertEqual(s.get("cities_named"), 5)
                self.assertEqual(s.get("best_score"), 12)
            finally:
                settings.STATS_FILE = old

    def test_match_preferences_persist(self):
        import botyaracities.settings as settings
        with tempfile.TemporaryDirectory() as tmp:
            old = settings.SETTINGS_FILE
            settings.SETTINGS_FILE = Path(tmp) / "settings.json"
            try:
                st = settings.Settings()
                st.set_many(turn_time=45, bot_difficulty="hard", lan_visible=False)
                self.assertEqual(settings.Settings().get("turn_time"), 45)
                self.assertEqual(settings.Settings().get("bot_difficulty"), "hard")
                self.assertFalse(settings.Settings().get("lan_visible"))
            finally:
                settings.SETTINGS_FILE = old


class TestGradientCache(unittest.TestCase):
    def test_gradient_surface_is_reused(self):
        """Градиент пересобирался каждый кадр — ~6 мс из 16 мс бюджета кадра."""
        import pygame
        pygame.init()
        from botyaracities.client import theme
        surface = pygame.Surface((640, 480))
        key = (640, 480, tuple(theme.BG_GRADIENT_TOP), tuple(theme.BG_GRADIENT_BOT))
        theme.draw_gradient(surface)
        first = theme._gradient_cache[key]
        theme.draw_gradient(surface)
        theme.draw_gradient(surface)
        self.assertIs(theme._gradient_cache[key], first, "градиент не кэшируется")
        other = pygame.Surface((640, 480))
        theme.draw_gradient(other)
        self.assertIs(theme._gradient_cache[key], first)


if __name__ == "__main__":
    unittest.main(verbosity=2)
