"""
LobbyServer — сетевой узел игры: принимает подключения, управляет лобби,
запускает матчи (GameMatch), рассылает UDP-анонсы для автообнаружения в LAN.

Может работать в двух режимах:
  * встроенный (из клиента): хост управляет лобби — старт, добавить/убрать бота;
  * выделенный (python server.py): auto_start=True — матч стартует сам,
    когда оба места заняты, и перезапускается через несколько секунд после конца.
"""
import socket
import threading
import time
import traceback
import uuid

from botyaracities import DEFAULT_TCP_PORT
from botyaracities.shared.discovery import LobbyAnnouncer
from botyaracities.shared.protocol import recv_message_sync, send_message_sync
from botyaracities.server.game import GameMatch


class Player:
    def __init__(self, seat: int, sock: socket.socket | None, name: str, is_bot: bool = False):
        self.seat = seat
        self.sock = sock
        self.name = name
        self.is_bot = is_bot
        self.send_lock = threading.Lock()

    def send(self, data: dict) -> bool:
        if self.sock is None:
            return False
        try:
            with self.send_lock:
                send_message_sync(self.sock, data)
            return True
        except OSError:
            return False


class LobbyServer:
    def __init__(self, lobby_name: str = "Лобби", *, port: int = DEFAULT_TCP_PORT,
                 lan_visible: bool = True, auto_start: bool = False,
                 bot_difficulty: str = "normal", turn_time: int = 30,
                 on_event=None):
        self.lobby_name = lobby_name[:40] or "Лобби"
        self.port = port
        self.lan_visible = lan_visible
        self.auto_start = auto_start
        self.bot_difficulty = bot_difficulty
        self.turn_time = turn_time
        self.on_event = on_event or (lambda msg: print(f"[СЕРВЕР] {msg}"))

        self.lobby_id = uuid.uuid4().hex[:12]
        self.players: list[Player | None] = [None, None]
        self.phase = "lobby"          # lobby | playing | gameover | closed
        self.lock = threading.RLock()
        self.match: GameMatch | None = None
        self._game_over_sent = False
        self._closed = threading.Event()
        self._server_sock: socket.socket | None = None
        self._announcer: LobbyAnnouncer | None = None
        self._threads: list[threading.Thread] = []

    # ------------------------------------------------------------------
    # Жизненный цикл
    # ------------------------------------------------------------------

    def start(self) -> int:
        """Открыть порт и запустить фоновые потоки. Возвращает реальный порт."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", self.port))
        except OSError:
            # Порт занят (например, второе лобби на той же машине) — берём любой.
            self.port = 0
            sock.bind(("0.0.0.0", 0))
        self.port = sock.getsockname()[1]
        sock.listen(4)
        sock.settimeout(0.5)
        self._server_sock = sock

        if self.lan_visible:
            self._announcer = LobbyAnnouncer(
                self.lobby_id, self.lobby_name, self.port,
                status_fn=lambda: self.human_count() + self.bot_count())
            self._announcer.start()

        t = threading.Thread(target=self._accept_loop, daemon=True, name="accept")
        t.start()
        self._threads.append(t)
        self.log(f"Лобби «{self.lobby_name}» открыто на порту {self.port}")
        return self.port

    def close(self) -> None:
        with self.lock:
            if self.phase == "closed":
                return
            self.phase = "closed"
            players = list(self.players)
            threads = [t for t in self._threads if t is not threading.current_thread()]
            self._threads = []
        self._closed.set()
        if self._announcer:
            self._announcer.stop()
        if self._server_sock:
            try:
                # shutdown будит поток, зависший в accept(), иначе close()
                # в CPython может быть отложен и поток останется висеть.
                self._server_sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._server_sock.close()
            except OSError:
                pass
        for p in players:
            if p and p.sock:
                try:
                    p.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    p.sock.close()
                except OSError:
                    pass
        for t in threads:
            t.join(0.5)
        self.log("Сервер остановлен")

    def log(self, msg: str) -> None:
        try:
            self.on_event(msg)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Состояние лобби
    # ------------------------------------------------------------------

    def occupied_seats(self) -> int:
        return sum(1 for p in self.players if p is not None)

    def human_count(self) -> int:
        return sum(1 for p in self.players if p is not None and not p.is_bot)

    def bot_count(self) -> int:
        return sum(1 for p in self.players if p is not None and p.is_bot)

    def host_seat(self) -> int | None:
        for p in self.players:
            if p is not None and not p.is_bot:
                return p.seat
        return None

    def lobby_state(self) -> dict:
        with self.lock:
            return {
                "type": "lobby",
                "lobby": {
                    "name": self.lobby_name,
                    "id": self.lobby_id,
                    "players": [{"name": p.name if p else None, "is_bot": bool(p and p.is_bot)}
                                for p in self.players],
                    "host_id": self.host_seat(),
                    "phase": self.phase,
                    "settings": {"turn_time": self.turn_time},
                },
            }

    def _broadcast_lobby(self) -> None:
        self.broadcast(self.lobby_state())

    def broadcast(self, data: dict, exclude: int = -1) -> None:
        with self.lock:
            targets = [p for p in self.players if p is not None and p.seat != exclude]
        for p in targets:
            p.send(data)

    def send_to(self, seat: int, data: dict) -> None:
        with self.lock:
            p = self.players[seat] if 0 <= seat < len(self.players) else None
        if p:
            p.send(data)

    # ------------------------------------------------------------------
    # Приём подключений
    # ------------------------------------------------------------------

    def _accept_loop(self) -> None:
        while not self._closed.is_set():
            try:
                conn, addr = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self.lock:
                free_seat = self._free_human_seat()
                can_join = free_seat is not None and self.phase != "playing"
            if not can_join:
                try:
                    conn.settimeout(3)
                    send_message_sync(conn, {"type": "error",
                                             "message": "Лобби заполнено или игра уже идёт!"})
                except OSError:
                    pass
                conn.close()
                continue
            conn.settimeout(5)
            try:
                msg = recv_message_sync(conn)
            except OSError:
                conn.close()
                continue
            if not msg or msg.get("type") != "join":
                conn.close()
                continue
            name = str(msg.get("name") or "").strip()[:16] or f"Игрок {free_seat + 1}"
            conn.settimeout(None)
            self._add_player(free_seat, Player(free_seat, conn, name))

    def _free_human_seat(self) -> int | None:
        for i, p in enumerate(self.players):
            if p is None:
                return i
        return None

    def _add_player(self, seat: int, player: Player) -> None:
        with self.lock:
            if self.players[seat] is not None or self.phase == "closed":
                player.sock.close()
                return
            self.players[seat] = player

        player.send({"type": "joined", "player_id": seat, "lobby_name": self.lobby_name})
        self._broadcast_lobby()
        self.log(f"Подключился {player.name} (место {seat + 1})")

        t = threading.Thread(target=self._reader_loop, args=(player,),
                             daemon=True, name=f"reader-{seat}")
        t.start()
        with self.lock:
            # выбрасываем уже завершившиеся: выделенный сервер живёт долго,
            # а игроки за это время подключаются не один раз
            self._threads = [th for th in self._threads if th.is_alive()]
            self._threads.append(t)

        # Выделенный сервер: стартуем, как только оба места заняты.
        if self.auto_start and self.occupied_seats() == len(self.players):
            self.start_game()

    # ------------------------------------------------------------------
    # Чтение сообщений игрока
    # ------------------------------------------------------------------

    def _reader_loop(self, player: Player) -> None:
        while not self._closed.is_set():
            try:
                msg = recv_message_sync(player.sock)
            except OSError:
                msg = None
            if msg is None:
                self._on_player_lost(player, "отключился")
                return
            try:
                self._handle_message(player, msg)
            except Exception:
                traceback.print_exc()

    def _handle_message(self, player: Player, msg: dict) -> None:
        mtype = msg.get("type")
        phase = self.phase

        if mtype in ("leave", "disconnect"):
            self._on_player_lost(player, "вышел")
            return

        if phase == "lobby":
            if mtype == "start":
                self._cmd_start(player)
            elif mtype == "add_bot":
                self._cmd_add_bot(player)
            elif mtype == "remove_bot":
                self._cmd_remove_bot(player)
        elif phase == "playing" and self.match:
            if mtype == "submit":
                self.match.submit(player.seat, str(msg.get("city", ""))[:64])
            elif mtype == "hint":
                self.match.give_hint(player.seat)
            elif mtype == "typing":
                other = 1 - player.seat
                self.send_to(other, {"type": "opponent_typing",
                                     "text": str(msg.get("text", ""))[:40]})
        elif phase == "gameover":
            if mtype == "rematch" and player.seat == self.host_seat():
                self.start_game()
            elif mtype == "back_to_lobby":
                with self.lock:
                    self.phase = "lobby"
                self._broadcast_lobby()
                self.log("Все вернулись в лобби")

    # ------------------------------------------------------------------
    # Команды хоста
    # ------------------------------------------------------------------

    def _cmd_start(self, player: Player) -> None:
        with self.lock:
            if player.seat != self.host_seat():
                player.send({"type": "error", "message": "Только хост может начать игру!"})
                return
            if self.occupied_seats() < len(self.players):
                player.send({"type": "error",
                             "message": "Нужно два игрока — позовите друга или добавьте бота!"})
                return
            self.start_game()

    def _cmd_add_bot(self, player: Player) -> None:
        with self.lock:
            if player.seat != self.host_seat():
                return
            seat = self._free_human_seat()
            if seat is None:
                player.send({"type": "error", "message": "Свободных мест нет!"})
                return
            self.players[seat] = Player(seat, None, "Бот", is_bot=True)
        self._broadcast_lobby()
        self.log(f"{player.name} добавил бота на место {seat + 1}")

    def _cmd_remove_bot(self, player: Player) -> None:
        with self.lock:
            if player.seat != self.host_seat():
                return
            for i, p in enumerate(self.players):
                if p is not None and p.is_bot:
                    self.players[i] = None
                    break
        self._broadcast_lobby()

    # ------------------------------------------------------------------
    # Старт / конец матча
    # ------------------------------------------------------------------

    def start_game(self) -> None:
        with self.lock:
            if self.phase == "closed" or self.occupied_seats() < len(self.players):
                return
            if self.phase == "playing":
                return
            self.phase = "playing"
            self.match = GameMatch(self, turn_time=self.turn_time)
            self._game_over_sent = False
            match = self.match
        self.log("Матч начинается!")
        threading.Thread(target=self._run_match, args=(match,), daemon=True,
                         name="match").start()

    def _run_match(self, match: GameMatch) -> None:
        match.run()
        with self.lock:
            if self.phase == "playing":      # матч завершился сам
                self.phase = "gameover"
        if self.auto_start:
            threading.Thread(target=self._auto_restart, daemon=True).start()

    def _auto_restart(self) -> None:
        """Выделенный сервер: перезапуск матча через 8 секунд после конца."""
        for _ in range(80):
            if self._closed.is_set() or self.phase == "playing":
                return
            time.sleep(0.1)
        with self.lock:
            if self.phase == "gameover" and self.occupied_seats() == len(self.players):
                self.start_game()

    def finish_match(self, reason: str, winner: int, scores, lives) -> None:
        """Вызывается матчем в конце игры (ровно один раз на матч)."""
        with self.lock:
            if self._game_over_sent:
                return
            self._game_over_sent = True
            self.phase = "gameover"
            names = [p.name if p else "—" for p in self.players]
            host_id = self.host_seat()
            cities_named = len(self.match.used_cities) if self.match else 0
        self.log(f"Игра завершена: {reason}")
        self.broadcast({
            "type": "game_over",
            "reason": reason,
            "winner": winner,
            "scores": list(scores),
            "lives": list(lives),
            "players": names,
            # клиент показывает экран конца матча, не дожидаясь нового «лобби»
            "host_id": host_id,
            "cities_named": cities_named,
        })

    # ------------------------------------------------------------------
    # Отключения
    # ------------------------------------------------------------------

    def _on_player_lost(self, player: Player, why: str) -> None:
        with self.lock:
            if self.players[player.seat] is not player:
                return                      # место уже занято кем-то другим
            self.players[player.seat] = None

        self.log(f"{player.name} {why}")

        if player.sock:
            try:
                player.sock.close()
            except OSError:
                pass

        with self.lock:
            phase = self.phase
            match = self.match

        if phase == "playing" and match and not match.aborted:
            other = 1 - player.seat
            with self.lock:
                other_p = self.players[other] if 0 <= other < len(self.players) else None
            if other_p is not None:
                match.aborted = True
                self.finish_match(f"{player.name} покинул игру. {other_p.name} победил!",
                                  other, match.scores, match.lives)
                self._broadcast_lobby()
            else:
                self.close()
            return

        if self.occupied_seats() == 0 and not self.auto_start:
            self.close()
            return

        with self.lock:
            if self.phase == "gameover":
                self.phase = "lobby"
        self._broadcast_lobby()

        if self.auto_start and self.occupied_seats() == 0:
            self.close()
