"""
Сетевой клиент: фоновый поток приёма сообщений + потокобезопасная отправка.
"""
import queue
import socket
import threading

from botyaracities.shared.protocol import recv_message_sync, send_message_sync


class NetClient:
    def __init__(self, sock: socket.socket, host_player_name: str):
        self.sock = sock
        self.name = host_player_name
        self.messages: queue.Queue[dict] = queue.Queue()
        self.alive = True
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._recv_loop, daemon=True, name="net-recv")
        self.thread.start()

    @classmethod
    def connect(cls, host: str, port: int, name: str, timeout: float = 8.0) -> "NetClient":
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        sock.connect((host, int(port)))
        sock.settimeout(None)
        client = cls(sock, name)
        client.send({"type": "join", "name": name})
        return client

    def send(self, data: dict) -> bool:
        with self.lock:
            if not self.alive:
                return False
            try:
                send_message_sync(self.sock, data)
                return True
            except OSError:
                self.alive = False
                return False

    def poll(self) -> list[dict]:
        """Забрать все накопившиеся сообщения."""
        items = []
        try:
            while True:
                items.append(self.messages.get_nowait())
        except queue.Empty:
            pass
        return items

    def close(self) -> None:
        self.alive = False
        try:
            self.send({"type": "leave"})
        except Exception:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def _recv_loop(self) -> None:
        while self.alive:
            try:
                msg = recv_message_sync(self.sock)
            except OSError:
                msg = None
            if msg is None:
                self.messages.put({"type": "disconnected"})
                self.alive = False
                return
            self.messages.put(msg)
