#!/usr/bin/env python3
"""
Регрессии на найденные баги: экран конца матча, вежливый выход, отказ сервера,
скорость UDP-поллинга, границы таймера хода и живучесть статистики.

Тесты специально не завязаны на «поспать N секунд и проверить»: на нагруженном
CI-раннере потоки стартуют и переключаются медленнее, поэтому везде ждём
нужное состояние с запасом по времени И по числу кадров.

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

import pygame                        # после SDL-переменных!

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FRAME = 1 / 60


def wait_until(predicate, timeout: float = 5.0, pause: float = 0.02) -> bool:
    """Ждать состояние, а не фиксированный сон: дёшево и без гонок."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(pause)
    return bool(predicate())


def pump(apps, seconds: float, stop=None, min_frames: int = 0) -> bool:
    """Прокрутить кадры одного клиента или списка клиентов.

    Кадровый бюджет (`min_frames`) нужен потому, что fade-переход между сценами
    живёт на кадрах, а не на секундах: на медленной машине один шаг может стоить
    десятки миллисекунд, и «пять секунд» не гарантируют сорок нужных кадров.

    stop(app) -> True завершает раньше. Возвращает True, если дождались.
    """
    if not isinstance(apps, (list, tuple)):
        apps = [apps]
    soft_deadline = time.monotonic() + seconds
    hard_deadline = time.monotonic() + seconds * 5 + 3.0   # страховка от зависания
    frames = 0
    while True:
        for app in apps:
            app.step(FRAME, frames * FRAME)
        frames += 1
        if stop is None:
            if time.monotonic() >= soft_deadline and frames >= min_frames:
                return True
        elif stop(apps[0]):
            return True
        elif time.monotonic() >= soft_deadline and frames >= min_frames:
            return False
        if time.monotonic() >= hard_deadline:
            return True if stop is None else bool(stop(apps[0]))
        time.sleep(0.001)


class FakeClick:
    """Синтетический левый клик в центр виджета (без реального мышиного ввода)."""

    type = pygame.MOUSEBUTTONDOWN
    button = 1

    def __init__(self, widget):
        self.pos = widget.rect.center


class TestConnectionClient(unittest.TestCase):
    """Клиентское подключение: отказ полного лобби и вежливый выход."""

    def setUp(self):
        from botyaracities.server.lobby import LobbyServer
        self.logs: list[str] = []
        self.srv = LobbyServer("Регресс", lan_visible=False, turn_time=30,
                               on_event=self.logs.append)
        self.port = self.srv.start()
        self.clients = []

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.srv.close()      # close() сам дожидается потоков чтения

    def _connect(self, name):
        from botyaracities.client.connection import NetClient
        client = NetClient.connect("127.0.0.1", self.port, name)
        self.clients.append(client)
        return client

    def _seats(self):
        return [p.name if p else None for p in self.srv.players]

    def test_connect_returns_player_id(self):
        client = self._connect("Аня")
        self.assertEqual(client.player_id, 0)

    def test_connect_raises_with_server_reason_when_lobby_full(self):
        """Раньше connect() возвращал успех, а клиент ловил «соединение потеряно»."""
        self._connect("Аня")
        self._connect("Боря")
        with self.assertRaises(OSError) as ctx:
            self._connect("Ваня")
        self.assertIn("Лобби заполнено", str(ctx.exception),
                      "сервер отказал, но свою причину клиент не передал")
        self.assertEqual(self._seats(), ["Аня", "Боря"], "отказал — значит места целы")

    def test_leave_frees_seat_promptly(self):
        """Без shutdown() сокет не закрывался: «призрак» держал место вечно.

        Ждём ровно то, что обещаем: освобождённое место И запись в журнале —
        сервер чистит место чуть раньше, чем пишет лог.
        """
        self._connect("Аня")
        b = self._connect("Боря")
        self.assertEqual(self._seats(), ["Аня", "Боря"])

        b.close()
        self.assertTrue(
            wait_until(lambda: self.srv.players[1] is None and "Боря вышел" in self.logs,
                       timeout=5.0),
            f"сервер не отпустил ушедшего: места={self._seats()}, лог={self.logs}")

        # место реально свободно — можно брать нового игрока и играть
        c = self._connect("Вера")
        self.assertEqual(c.player_id, 1)

    def test_peer_without_goodbye_frees_seat(self):
        """Обрыв без `leave` (закрыли окно/убили процесс): место должно освободиться.

        Сырой сокет закрывается из того же потока, поэтому FIN уходит сразу —
        в отличие от NetClient, где сокет держит заблокированный поток приёма
        (именно ради этого у него есть shutdown в close()).
        """
        import socket as std_socket
        from botyaracities.shared.protocol import send_message_sync
        self._connect("Аня")
        raw = std_socket.create_connection(("127.0.0.1", self.port), timeout=5)
        send_message_sync(raw, {"type": "join", "name": "Гость"})
        self.addCleanup(raw.close)
        self.assertTrue(wait_until(lambda: self._seats() == ["Аня", "Гость"], timeout=5.0),
                        f"гость не появился в лобби: {self._seats()}")

        raw.close()                          # «вылетел в окно» — без leave
        self.assertTrue(wait_until(lambda: self.srv.players[1] is None, timeout=5.0),
                        f"сервер не заметил обрезанное соединение: {self._seats()}")
        c = self._connect("Вера")
        self.assertEqual(c.player_id, 1)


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

            # Ждём появления лобби, а не «поспи 0.9 с»: потоки на перегруженной
            # машине просыпаются позже, а точное число пакетов зависит ещё и от
            # SO_REUSEPORT — часть анонсов может уйти чужому слушающему сокету.
            seen: dict[str, dict] = {}
            worst_ms = 0.0
            deadline = time.monotonic() + 12.0
            while time.monotonic() < deadline:
                t0 = time.perf_counter()
                entries = browser.poll()
                worst_ms = max(worst_ms, (time.perf_counter() - t0) * 1000)
                for entry in entries:
                    seen[entry["id"]] = entry
                if len(seen) == 3:
                    break
                time.sleep(0.02)

            self.assertTrue(seen, "ни один UDP-анонс не дошёл до LobbyBrowser")
            self.assertLess(worst_ms, 50.0,
                            f"poll() заблокировал кадр на {worst_ms:.0f} мс")

            entry = next(iter(seen.values()))
            for field in ("id", "name", "host", "port", "players"):
                self.assertIn(field, entry)
            self.assertTrue(entry["name"].startswith("Лобби "))
            self.assertGreaterEqual(entry["port"], 5600)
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
            m.turn_number = turn_number - 1        # get_turn_time зовут до инкремента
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


class TestGameOverMessage(unittest.TestCase):
    def test_game_over_carries_cities_and_host(self):
        """App берёт cities_named и host_id из самого сообщения, не из лобби."""
        from botyaracities.client.connection import NetClient
        from botyaracities.server.lobby import LobbyServer
        srv = LobbyServer("Месседжи", lan_visible=False, turn_time=30,
                          on_event=lambda m: None)
        port = srv.start()
        clients = []
        try:
            a = NetClient.connect("127.0.0.1", port, "Аня")
            b = NetClient.connect("127.0.0.1", port, "Боря")
            clients += [a, b]
            a.send({"type": "start"})
            self.assertTrue(wait_until(lambda: srv.match is not None, timeout=8.0),
                            "матч не начался")
            srv.match.used_cities.update({"москва", "абакан"})
            srv.finish_match("тест", 0, [10, 5], [3, 2])

            got: dict = {}

            def collect():
                for msg in a.poll():
                    if msg.get("type") == "game_over":
                        got.update(msg)
                return bool(got)

            self.assertTrue(wait_until(collect, timeout=5.0), "нет сообщения game_over")
            self.assertEqual(got.get("cities_named"), 2)
            self.assertEqual(got.get("host_id"), 0)
            self.assertEqual(got.get("players"), ["Аня", "Боря"])
        finally:
            for client in clients:
                client.close()
            srv.close()

    def test_game_over_payload(self):
        """Отдельно — содержимое самого сообщения (без гонок с очередью)."""
        from botyaracities.server.lobby import LobbyServer
        received: list[dict] = []

        srv = LobbyServer("Паейлоад", lan_visible=False, turn_time=30, on_event=lambda m: None)
        srv.broadcast = lambda data, exclude=-1: received.append(data)   # без сокетов
        srv.match = type("M", (), {"used_cities": {"Москва", "Абаза", "Севастополь"}})()
        srv.players = [None, None]
        srv.start_game = lambda: None
        srv.phase = "playing"
        srv.finish_match("тест", 1, [3, 9], [2, 0])

        self.assertEqual(len(received), 1)
        msg = received[0]
        self.assertEqual(msg["type"], "game_over")
        self.assertEqual(msg["winner"], 1)
        self.assertEqual(msg["scores"], [3, 9])
        self.assertEqual(msg["lives"], [2, 0])
        self.assertEqual(msg["cities_named"], 3)
        self.assertIsNone(msg["host_id"])            # хост вышел — места пустые
        srv.close()


class TestGameOverSceneLogic(unittest.TestCase):
    """Чистая логика сцены конца матча: без сети и без отрисовки."""

    def setUp(self):
        import pygame
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        import botyaracities.settings as settings
        self.settings = settings
        self._old_stats = settings.STATS_FILE
        settings.STATS_FILE = Path(self.tmp.name) / "stats.json"

    def tearDown(self):
        self.settings.STATS_FILE = self._old_stats
        self.tmp.cleanup()

    def _scene(self, result, player_id=0, host_id=None, cities_named=0):
        """Сцена конца матча без сети: проверяем отрисовку, статистику и права хоста."""
        from botyaracities.client.app import GameApp
        from botyaracities.client.scenes.gameover import GameOverScene
        app = GameApp()
        app.stats._data = dict(self.settings.DEFAULT_STATS)
        app.player_id = player_id
        app.host_id = host_id
        scene = GameOverScene(app)
        scene.enter(result=result, cities_named=cities_named)
        return app, scene

    def test_draw_after_match_does_not_crash(self):
        """Без `import math` draw() падал с NameError после КАЖДОЙ игры."""
        app, scene = self._scene(
            {"winner": 0, "players": ["Аня", "Боря"], "scores": [42, 10],
             "lives": [3, 0], "reason": "тест", "host_id": 0, "cities_named": 7},
            player_id=0)
        try:
            surface = app.screen
            scene.draw(surface, 1.0)
            scene.draw(surface, 2.5)
            self.assertEqual(app.stats.get("games"), 1)
            self.assertEqual(app.stats.get("wins"), 1)
            self.assertEqual(app.stats.get("cities_named"), 7)
        finally:
            app.running = False
            app.close_net()
            app.close_server()

    def test_cities_named_falls_back_to_the_message(self):
        """GameScene передаёт свою историю; если её нет — берём данные сервера."""
        app, scene = self._scene(
            {"winner": -1, "players": ["А", "Б"], "scores": [5, 5], "lives": [1, 1],
             "reason": "ничья", "cities_named": 11},
            player_id=1, host_id=0)
        try:
            self.assertEqual(scene.cities_named, 11)
            self.assertEqual(app.stats.get("draws"), 1)
            self.assertEqual(app.stats.get("cities_named"), 11)
        finally:
            app.running = False
            app.close_net()
            app.close_server()

    def test_rematch_follows_the_real_host(self):
        """README обещает передачу хоста: кнопка реванша — у настоящего хоста."""
        result = {"winner": 1, "players": ["А", "Б"], "scores": [1, 7], "lives": [0, 3],
                  "reason": "тест", "host_id": 1, "cities_named": 4}
        host_app, host_scene = self._scene(result, player_id=1, host_id=1)
        guest_app, guest_scene = self._scene(result, player_id=0, host_id=1)
        try:
            self.assertTrue(host_scene.rematch_btn.enabled,
                            "новый хост не может дать реванш")
            self.assertEqual(host_scene.rematch_btn.text, "РЕВАНШ")
            self.assertFalse(guest_scene.rematch_btn.enabled)
            self.assertEqual(guest_scene.rematch_btn.text, "ОЖИДАНИЕ ХОСТА...")

            # гость остаётся гостем и после обновления лобби
            guest_scene.handle_message({"type": "lobby", "lobby": {"host_id": 1}})
            self.assertFalse(guest_scene.rematch_btn.enabled)
        finally:
            for app in (host_app, guest_app):
                app.running = False
                app.close_net()
                app.close_server()


class TestWinnerKeepsGameOverScreen(unittest.TestCase):
    """Соперник вышел — победитель должен увидеть итог, а не улететь в лобби."""

    def test_opponent_leave_records_match(self):
        from botyaracities.client.app import GameApp
        from botyaracities.shared.cities_db import CITIES_BY_LETTER, normalize
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        import botyaracities.settings as settings
        old_stats, old_settings = settings.STATS_FILE, settings.SETTINGS_FILE
        settings.STATS_FILE = Path(tmp.name) / "stats.json"
        settings.SETTINGS_FILE = Path(tmp.name) / "settings.json"
        a, b = GameApp(), GameApp()
        a.stats._data = dict(settings.DEFAULT_STATS)
        b.stats._data = dict(settings.DEFAULT_STATS)
        try:
            port = a.host_game("Регресс", lan_visible=False, turn_time=30)
            self.assertTrue(a.connect_to("127.0.0.1", port, "Аня"))
            self.assertTrue(b.connect_to("127.0.0.1", port, "Боря"))

            def both_in(name):
                return a.scene.name == name and b.scene.name == name

            self.assertTrue(pump([a, b], 8.0, lambda _: both_in("lobby"), min_frames=90),
                            f"клиенты не попали в лобби: {a.scene.name}, {b.scene.name}")
            self.assertEqual((a.player_id, b.player_id), (0, 1))
            self.assertEqual(a.host_id, 0)

            a.send({"type": "start"})
            self.assertTrue(pump([a, b], 10.0, lambda _: both_in("game"), min_frames=90),
                            f"матч не начался: {a.scene.name}, {b.scene.name}")

            # несколько принятых городов — чтобы история и статистика были настоящими
            used: set[str] = set()

            def play(app):
                scene = app.scene
                if scene.name != "game" or not scene.is_my_turn:
                    return
                letter = scene.required_letter
                if letter:
                    city = next((c for c in CITIES_BY_LETTER.get(letter, [])
                                 if normalize(c) not in used), None)
                else:
                    city = "Москва"
                if city:
                    used.add(normalize(city))
                    scene._submit(city)

            deadline = time.monotonic() + 40
            while time.monotonic() < deadline and len(a.scene.history) < 3:
                pump([a, b], 2.0, min_frames=60)
                play(a)
                play(b)
            self.assertGreaterEqual(len(a.scene.history), 3,
                                    "сервер не принимает города игроков")

            b.leave_and_menu()
            self.assertTrue(
                pump(a, 12.0, lambda app: app.scene.name == "gameover", min_frames=90),
                f"победитель не увидел экран итога: {a.scene.name}")
            self.assertEqual(a.scene.winner, 0)
            self.assertGreaterEqual(a.scene.cities_named, 3,
                                    "число городов должно приехать с сервера")
            self.assertEqual(a.stats.get("games"), 1, "матч не записан в статистику")
            self.assertEqual(a.stats.get("wins"), 1)
            self.assertEqual(a.stats.get("cities_named"), a.scene.cities_named)
            self.assertTrue(wait_until(lambda: a.hosted_server.players[1] is None,
                                       timeout=5.0),
                            "ушедший соперник остался местом в лобби")

            # «В ЛОББИ» с экрана итога работает
            a.scene.handle_event(FakeClick(a.scene.lobby_btn))
            self.assertTrue(pump(a, 8.0, lambda app: app.scene.name == "lobby",
                                 min_frames=90),
                            f"кнопка «В ЛОББИ» не привела в лобби: {a.scene.name}")
            self.assertEqual([p["name"] for p in a.scene.lobby["players"]], ["Аня", None])
        finally:
            for app in (a, b):
                app.running = False
                app.close_net()
                app.close_server()
            settings.STATS_FILE, settings.SETTINGS_FILE = old_stats, old_settings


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
                settings.Settings().set_many(turn_time=45, bot_difficulty="hard",
                                             lan_visible=False)
                reloaded = settings.Settings()
                self.assertEqual(reloaded.get("turn_time"), 45)
                self.assertEqual(reloaded.get("bot_difficulty"), "hard")
                self.assertFalse(reloaded.get("lan_visible"))
            finally:
                settings.SETTINGS_FILE = old


class TestThemeCaches(unittest.TestCase):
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
        theme.draw_gradient(pygame.Surface((640, 480)))
        self.assertIs(theme._gradient_cache[key], first, "градиент не кэшируется")
        self.assertEqual(len([k for k in theme._gradient_cache if k[0] == 640]), 1)

    def test_caches_are_dropped_on_pygame_quit(self):
        """После pygame.quit() объекты SDL мертвы — render() ловил SegmentationFault."""
        import pygame
        from botyaracities.client import theme
        pygame.init()
        theme.font(24)
        theme.draw_gradient(pygame.Surface((320, 200)))
        self.assertTrue(theme._font_cache)
        self.assertTrue(theme._gradient_cache)
        pygame.quit()
        self.assertEqual(theme._font_cache, {})
        self.assertEqual(theme._gradient_cache, {})
        pygame.init()                                  # пересоздаём кэш заново
        theme.font(24).render("ок", True, (255, 255, 255))


if __name__ == "__main__":
    unittest.main(verbosity=2)
