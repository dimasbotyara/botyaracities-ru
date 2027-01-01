"""
Автообнаружение лобби в локальной сети (UDP).

Сервер каждые ~0.7 секунды рассылает широковещательный пакет с описанием лобби
(порт 5557). Клиент слушает этот порт и собирает живые лобби; записи протухают
через LOBBY_TTL секунд, если сервер перестал отвечать.

Дополнительно сервер шлёт unicast на 127.0.0.1 — так два клиента на одной
машине тоже видят друг друга (broadcast локально доставляется не всегда).
"""
import json
import socket
import threading
import time
import uuid

from botyaracities import DISCOVERY_PORT

MAGIC = "botyaracities-lobby"
LOBBY_TTL = 4.0          # секунд, сколько запись лобби считается живой
ANNOUNCE_INTERVAL = 0.7
MAX_PACKETS_PER_POLL = 64    # потолок пакетов за один кадр (защита от флуда)


def get_local_ip() -> str:
    """Локальный IP машины в LAN (для подсказки «как подключиться вручную»)."""
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


class LobbyAnnouncer:
    """Рассылает информацию о лобби по UDP. Запускается в фоне."""

    def __init__(self, lobby_id: str, name: str, port: int, status_fn):
        self.lobby_id = lobby_id or uuid.uuid4().hex[:12]
        self.name = name
        self.port = port
        self.status_fn = status_fn  # () -> int: сколько игроков сейчас в лобби
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="announcer")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _payload(self) -> bytes:
        msg = {
            "magic": MAGIC,
            "id": self.lobby_id,
            "name": self.name,
            "port": self.port,
            "players": self.status_fn(),
            "ts": time.time(),
        }
        return json.dumps(msg, ensure_ascii=False).encode("utf-8")

    def _run(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            return
        while not self._stop.is_set():
            payload = self._payload()
            for target in (("<broadcast>", DISCOVERY_PORT), ("127.0.0.1", DISCOVERY_PORT)):
                try:
                    sock.sendto(payload, target)
                except OSError:
                    pass
            self._stop.wait(ANNOUNCE_INTERVAL)
        sock.close()


class LobbyBrowser:
    """Слушает UDP и выдаёт список живых лобби."""

    def __init__(self, exclude_id: str | None = None):
        self.exclude_id = exclude_id
        self._entries: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None

    def start(self) -> bool:
        """Открыть слушающий сокет. False — порт занят (не критично)."""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.bind(("", DISCOVERY_PORT))
            # Неблокирующий сокет: poll() вызывается каждый кадр и не имеет
            # права останавливать игровой цикл ожиданием пакетов.
            sock.settimeout(0)
            self._sock = sock
            return True
        except OSError:
            self._sock = None
            return False

    def poll(self) -> list[dict]:
        """Забрать свежий список лобби (отсортирован по времени появления)."""
        if self._sock:
            for _ in range(MAX_PACKETS_PER_POLL):
                try:
                    data, addr = self._sock.recvfrom(4096)
                except OSError:      # BlockingIOError — пакетов больше нет
                    break
                try:
                    msg = json.loads(data.decode("utf-8"))
                except ValueError:
                    continue
                if msg.get("magic") != MAGIC or not msg.get("id"):
                    continue
                lobby_id = msg["id"]
                if lobby_id == self.exclude_id:
                    continue
                with self._lock:
                    entry = self._entries.get(lobby_id)
                    if entry is None:
                        self._entries[lobby_id] = {
                            "id": lobby_id,
                            "name": str(msg.get("name", "Лобби"))[:40],
                            "host": addr[0],
                            "port": int(msg.get("port", 5555)),
                            "players": int(msg.get("players", 1)),
                            "first_seen": time.time(),
                            "last_seen": time.time(),
                        }
                    else:
                        entry["name"] = str(msg.get("name", entry["name"]))[:40]
                        entry["players"] = int(msg.get("players", entry["players"]))
                        entry["last_seen"] = time.time()

        now = time.time()
        with self._lock:
            alive = {k: v for k, v in self._entries.items() if now - v["last_seen"] <= LOBBY_TTL}
            self._entries = alive
            return sorted(alive.values(), key=lambda e: e["first_seen"])

    def close(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
