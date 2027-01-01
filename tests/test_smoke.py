#!/usr/bin/env python3
"""
Смоук-тесты: правила, сервер (лобби/боты/подсказки/таймауты/выход),
LAN-discovery и headless-прогон клиента.

Запуск:  .venv/bin/python tests/test_smoke.py
"""
import os
import socket
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from botyaracities.shared.protocol import recv_message_sync, send_message_sync


def collect(sock, seconds: float) -> list[dict]:
    """Собрать все сообщения из сокета за указанное время."""
    old_timeout = sock.gettimeout()
    sock.settimeout(0.05)
    msgs, deadline = [], time.time() + seconds
    while time.time() < deadline:
        try:
            msg = recv_message_sync(sock)
            if msg:
                msgs.append(msg)
        except OSError:
            pass
    sock.settimeout(old_timeout)
    return msgs


class FakeClient:
    def __init__(self, port, name):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(8)
        self.sock.connect(("127.0.0.1", port))
        self.sock.settimeout(None)
        self.msgs: list[dict] = []
        self._cursor = 0
        send_message_sync(self.sock, {"type": "join", "name": name})
        self.msgs.extend(collect(self.sock, 0.4))

    def send(self, data):
        send_message_sync(self.sock, data)

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def _advance(self):
        """Просмотреть сообщения с курсора, вернуть (сообщения, обновлённый курсор)."""
        seen = []
        while self._cursor < len(self.msgs):
            m = self.msgs[self._cursor]
            self._cursor += 1
            seen.append(m)
        return seen

    def wait_until(self, predicate, timeout=15.0) -> dict | None:
        """Ждать следующее сообщение, удовлетворяющее условию.

        Просмотр идёт по одному сообщению, чтобы не потерять хвост очереди:
        сообщения, пришедшие сразу после найденного, остаются для следующих
        вызовов wait().
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            while self._cursor < len(self.msgs):
                m = self.msgs[self._cursor]
                self._cursor += 1
                if predicate(m):
                    return m
            self.msgs.extend(collect(self.sock, 0.15))
        return None

    def wait(self, mtype, timeout=15.0) -> dict | None:
        """Ждать СЛЕДУЮЩЕЕ сообщение типа mtype (уже просмотренные пропускаются)."""
        return self.wait_until(lambda m: m.get("type") == mtype, timeout)

    def wait_lobby(self, predicate, timeout=10.0) -> dict | None:
        """Ждать свежий 'lobby', удовлетворяющий условию."""
        deadline = time.time() + timeout
        latest = None
        while time.time() < deadline:
            for m in self._advance():
                if m.get("type") == "lobby":
                    latest = m
            if latest and predicate(latest["lobby"]):
                return latest
            self.msgs.extend(collect(self.sock, 0.15))
        return latest


class TestRules(unittest.TestCase):
    def test_validate(self):
        from botyaracities.server.rules import validate_city
        ok, _ = validate_city("Москва", set(), None)
        self.assertTrue(ok)
        ok, reason = validate_city("Москва", {"москва"}, None)
        self.assertFalse(ok)
        ok, reason = validate_city("Несуществоград", set(), None)
        self.assertFalse(ok)
        ok, reason = validate_city("Абакан", set(), "М")
        self.assertFalse(ok)
        ok, _ = validate_city("  москва ", set(), "М")
        self.assertTrue(ok)

    def test_bot(self):
        from botyaracities.server.rules import BotAI, normalize
        for diff in ("easy", "normal", "hard"):
            bot = BotAI(diff)
            for _ in range(20):
                city = bot.choose_city("М", set())
                self.assertIsNotNone(city)
                self.assertTrue(normalize(city).startswith("м"), (diff, city))
        hard = BotAI("hard")
        for _ in range(10):
            self.assertIsNone(hard.choose_city("Ъ", set()))

    def test_required_letter_skips_forbidden(self):
        from botyaracities.shared.cities_db import get_required_letter
        self.assertEqual(get_required_letter("Тверь"), "Р")
        self.assertEqual(get_required_letter("Йошкар-Ола"), "А")
        self.assertEqual(get_required_letter("Москва"), "А")

    def test_cities_db_is_healthy(self):
        """База городов: крупная, без дублей и мусора, покрывает все буквы."""
        from botyaracities.shared.cities_db import (
            CITIES_BY_LETTER,
            CITIES_SET,
            RUSSIAN_CITIES,
            normalize,
        )
        self.assertGreaterEqual(len(RUSSIAN_CITIES), 1000)
        # нет дублей с учётом нормализации (ё -> е)
        self.assertEqual(len(CITIES_SET), len(RUSSIAN_CITIES))
        # индекс по буквам согласован с основным списком
        indexed = [c for cities in CITIES_BY_LETTER.values() for c in cities]
        self.assertEqual(sorted(indexed), sorted(RUSSIAN_CITIES))
        # названия без лишних пробелов и с заглавной буквы
        for city in RUSSIAN_CITIES:
            self.assertEqual(city, city.strip())
            self.assertEqual(city[0], city[0].upper(), city)
            self.assertEqual(city, normalize(city)[0].upper() + city[1:], city)

    def test_newly_added_cities_validate(self):
        """Города, которых раньше не было в базе, теперь принимаются."""
        from botyaracities.server.rules import validate_city
        for city, letter in (
            ("Оха", "О"),
            ("Абаза", "А"),
            ("Севастополь", "С"),
            ("Советская Гавань", None),
            ("Юрьев-Польский", "Ю"),
            ("Тольятти", "Т"),
        ):
            ok, reason = validate_city(city, set(), letter)
            self.assertTrue(ok, (city, reason))


class TestServerFlow(unittest.TestCase):
    def setUp(self):
        from botyaracities.server.lobby import LobbyServer
        self.servers = []
        self.clients = []
        self.srv = LobbyServer("Тест-лобби", lan_visible=False, turn_time=12)
        self.port = self.srv.start()
        self.servers.append(self.srv)

    def client(self, name):
        """FakeClient, который будет закрыт в tearDown (иначе ResourceWarning)."""
        client = FakeClient(self.port, name)
        self.clients.append(client)
        return client

    def tearDown(self):
        for c in self.clients:
            c.close()
        for s in self.servers:
            s.close()
        time.sleep(0.2)

    def test_lobby_and_match(self):
        a = self.client("Аня")
        joined = a.wait("joined")
        self.assertIsNotNone(joined, "нет ответа joined")
        self.assertEqual(joined["player_id"], 0)

        b = self.client("Боря")
        self.assertEqual(b.wait("joined")["player_id"], 1)

        lobby = a.wait_lobby(lambda lb: all(p["name"] for p in lb["players"]))
        self.assertIsNotNone(lobby, "не дождались лобби с двумя игроками")
        names = [p["name"] for p in lobby["lobby"]["players"]]
        self.assertEqual(names, ["Аня", "Боря"])

        a.send({"type": "start"})
        self.assertIsNotNone(a.wait("game_start"))
        self.assertIsNotNone(b.wait("game_start"))

        # Первый ход — любой город, но ходит СЛУЧАЙНЫЙ игрок
        turn = a.wait("turn_start")
        self.assertIsNotNone(turn)
        first = a if turn["current_player"] == 0 else b
        second = b if turn["current_player"] == 0 else a

        first.send({"type": "submit", "city": "Москва"})
        acc = first.wait("city_accepted")
        self.assertIsNotNone(acc)
        self.assertEqual(acc["city"], "Москва")
        self.assertEqual(acc["next_letter"], "А")

        # Второй игрок — на букву А
        second.send({"type": "submit", "city": "Абакан"})
        acc2 = second.wait_until(
            lambda m: m.get("type") == "city_accepted" and m["city"] == "Абакан")
        self.assertIsNotNone(acc2)
        self.assertEqual(acc2["next_letter"], "Н")

        # Первый игрок — Норильск на букву Н
        first.send({"type": "submit", "city": "Норильск"})
        acc3 = first.wait_until(
            lambda m: m.get("type") == "city_accepted" and m["city"] == "Норильск")
        self.assertIsNotNone(acc3)
        self.assertEqual(acc3["next_letter"], "К")

        # Повтор города в свой ход второго — отказ с причиной
        second.send({"type": "submit", "city": "Норильск"})
        rej = second.wait("city_rejected")
        self.assertIsNotNone(rej)
        self.assertIn("уже был назван", rej["reason"])

        # Подсказка
        first.send({"type": "hint"})
        hint = first.wait("hint")
        self.assertIsNotNone(hint)
        self.assertTrue(hint["city"])
        self.assertEqual(hint["hints_left"], 2)

        # Чужой ход не принимается: после отказа ход всё ещё у второго
        first.send({"type": "submit", "city": "Нарьян-Мар"})
        err = first.wait("error")
        self.assertIsNotNone(err)
        self.assertIn("не ваш ход", err["message"])
        # Игра жива: ждём следующий turn_start (таймаут хода — до 12 секунд)
        self.assertIsNotNone(a.wait("turn_start", timeout=25))

    def test_bot_match(self):
        a = self.client("Хост")
        self.assertIsNotNone(a.wait("joined"))
        a.send({"type": "add_bot"})
        lobby = a.wait_lobby(lambda lb: lb["players"][1] and lb["players"][1]["is_bot"])
        self.assertIsNotNone(lobby, "бот не появился в лобби")
        self.assertTrue(lobby["lobby"]["players"][1]["is_bot"])
        a.send({"type": "start"})
        self.assertIsNotNone(a.wait("game_start"))

        used: set[str] = set()
        turn = a.wait("turn_start")
        self.assertIsNotNone(turn)
        if turn["current_player"] == 0:
            # Первым ходит человек
            letter = turn.get("required_letter")
            city = "Москва" if not letter else self._city_on(letter, used)
            a.send({"type": "submit", "city": city})
            human_acc = a.wait("city_accepted", timeout=10)
            self.assertIsNotNone(human_acc, f"ход человека не принят ({city})")
            self.assertEqual(human_acc["player"], 0)
            from botyaracities.shared.cities_db import normalize
            used.add(normalize(city))

        # Бот сам делает ход
        acc = a.wait("city_accepted", timeout=20)
        self.assertIsNotNone(acc, "бот не сделал ход")
        self.assertEqual(acc["player"], 1)
        used.add(acc["city"].lower().replace("ё", "е"))

        # Ответим валидным городом на нужную букву
        letter = acc["next_letter"]
        a.send({"type": "submit", "city": self._city_on(letter, used)})
        acc2 = a.wait("city_accepted", timeout=10)
        self.assertIsNotNone(acc2, f"ход человека не принят (буква {letter})")

    @staticmethod
    def _city_on(letter, used=frozenset()):
        from botyaracities.shared.cities_db import CITIES_BY_LETTER, normalize
        for c in CITIES_BY_LETTER.get(letter, []):
            if normalize(c) not in used:
                return c
        return ""

    def test_leave_during_game(self):
        a = self.client("Аня")
        b = self.client("Боря")
        a.wait("joined")
        b.wait("joined")
        a.send({"type": "start"})
        a.wait("game_start")
        b.wait("game_start")

        b.send({"type": "leave"})
        over = a.wait("game_over", timeout=10)
        self.assertIsNotNone(over, "нет game_over после выхода соперника")
        self.assertEqual(over["winner"], 0)
        # Аня возвращается в лобби, добавляет бота и играет заново
        self.assertIsNotNone(a.wait("lobby"))
        a.send({"type": "back_to_lobby"})
        self.assertIsNotNone(a.wait("lobby"))
        a.send({"type": "add_bot"})
        self.assertIsNotNone(a.wait_lobby(
            lambda lb: lb["players"][1] and lb["players"][1]["is_bot"]))
        a.send({"type": "start"})
        self.assertIsNotNone(a.wait("game_start"))

    def test_timeout_loses_life(self):
        a = self.client("Аня")
        b = self.client("Боря")
        a.wait("joined")
        b.wait("joined")
        a.send({"type": "start"})
        self.assertIsNotNone(a.wait("game_start"))
        # Ускорим ходы до 2 секунд
        self.srv.match.turn_time_base = 2
        timeout_msg = a.wait("timeout", timeout=20)
        self.assertIsNotNone(timeout_msg, "нет таймаута")
        self.assertEqual(timeout_msg["lives"][timeout_msg["player"]], 2)


class TestDiscovery(unittest.TestCase):
    def test_announce_and_browse(self):
        from botyaracities.shared.discovery import LobbyAnnouncer, LobbyBrowser
        ann = LobbyAnnouncer("test-lobby-1", "Тестовое лобби", 5555, status_fn=lambda: 1)
        browser = LobbyBrowser()
        ann.start()
        try:
            self.assertTrue(browser.start())
            found = None
            # Поток-анонсер на загруженном раннере просыпается не мгновенно,
            # поэтому ждём появление лобби, а не один фиксированный цикл.
            deadline = time.time() + 12
            while time.time() < deadline and not found:
                for e in browser.poll():
                    if e["id"] == "test-lobby-1":
                        found = e
                time.sleep(0.1)
            self.assertIsNotNone(found, "лобби не найдено через UDP")
            self.assertEqual(found["name"], "Тестовое лобби")
            self.assertEqual(found["port"], 5555)
        finally:
            ann.stop()
            browser.close()


def run_until(app, predicate, timeout: float = 15.0, min_frames: int = 120) -> bool:
    """Крутить кадры клиента, пока не дождёмся предиката.

    Одних «секунд» мало: fade-переход между сценами живёт на кадрах, а на
    перегруженном CI-раннере шаг может стоять десятки миллисекунд. Поэтому
    выходим по времени, только если отработали и минимальный кадровый бюджет.
    """
    deadline = time.time() + timeout
    frames = 0
    while True:
        app.step(1 / 60, time.time() % 100)
        frames += 1
        if predicate(app):
            return True
        if frames >= min_frames and time.time() > deadline:
            return False


class TestClientHeadless(unittest.TestCase):
    """Headless-прогон клиента (SDL dummy): хостинг, подключение, матч с ботом."""

    @classmethod
    def setUpClass(cls):
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

    def test_full_client_flow(self):
        import pygame
        from botyaracities.client.app import GameApp

        app = GameApp()
        try:
            self.assertEqual(app.scene.name, "menu")
            for _ in range(30):
                app.step(1 / 60, 0)

            # Хостинг + подключение
            port = app.host_game("Клиентский тест", lan_visible=False)
            self.assertTrue(app.connect_to("127.0.0.1", port, "Тестер"))
            self.assertTrue(run_until(app, lambda a: a.scene.name == "lobby", timeout=10),
                            f"клиент не попал в лобби: {app.scene.name}")
            self.assertEqual(app.player_id, 0, "сервер не сообщил наше место")

            # Быстрая игра с ботом: вернёмся в меню и запустим сценарий меню
            app.leave_and_menu()
            self.assertTrue(run_until(app, lambda a: a.scene.name == "menu", timeout=8),
                            f"выход не вернул в меню: {app.scene.name}")

            menu = app.scene
            menu.name_input.text = "Тестер"
            menu._quick_bot_game()
            self.assertTrue(run_until(app, lambda a: a.scene.name == "game", timeout=20),
                            f"матч с ботом не начался: {app.scene.name}")

            # Играем как человек, пока бот не назовёт свой город
            from botyaracities.shared.cities_db import CITIES_BY_LETTER, normalize
            deadline = time.time() + 30
            submitted = False
            while time.time() < deadline and not app.scene.history:
                scene = app.scene
                if scene.name == "game" and scene.is_my_turn and not submitted:
                    letter = scene.required_letter
                    used = {normalize(h["city"]) for h in scene.history}
                    if not letter:
                        city = "Москва"
                    else:
                        city = next((c for c in CITIES_BY_LETTER.get(letter, [])
                                     if normalize(c) not in used), None)
                    if city:
                        scene._submit(city)
                        submitted = True
                app.step(1 / 60, time.time() % 100)
            self.assertTrue(app.scene.history, "бот не назвал ни одного города")

            # Ход человека: отправим валидный город через сцену
            scene = app.scene
            deadline = time.time() + 20
            while time.time() < deadline and not scene.is_my_turn:
                app.step(1 / 60, time.time() % 100)
            if scene.is_my_turn:
                from botyaracities.shared.cities_db import CITIES_BY_LETTER, normalize
                letter = scene.required_letter
                city = None
                if letter:
                    used = {normalize(h["city"]) for h in scene.history}
                    for c in CITIES_BY_LETTER.get(letter, []):
                        if normalize(c) not in used:
                            city = c
                            break
                if city:
                    scene._submit(city)
                    deadline = time.time() + 10
                    while time.time() < deadline:
                        app.step(1 / 60, time.time() % 100)
                        if scene.history and scene.history[-1]["player"] == "Тестер":
                            break
                    self.assertTrue(scene.history
                                    and scene.history[-1]["player"] == "Тестер",
                                    "ход человека не принят")
        finally:
            app.running = False
            app.close_net()
            app.close_server()
            pygame.quit()


if __name__ == "__main__":
    unittest.main(verbosity=2)
