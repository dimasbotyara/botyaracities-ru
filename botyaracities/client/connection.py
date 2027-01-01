"""
Сетевой клиент: фоновый поток приёма сообщений + потокобезопасная отправка.

Два тонких места, о которых легко забыть:

1. `connect()` ждёт подтверждения `joined`. Сервер может отказать ещё до того,
   как соединение закроют (лобби заполнено / игра идёт) — без ожидания мы бы
   вернули «успех», а клиент уехал бы в лобби и получил запутанный
   «соединение потеряно» вместо настоящей причины отказа.

2. `close()` не может просто вызвать `sock.close()`: пока другой поток сидит в
   блокирующем `recv()`, CPython откладывает реальное закрытие дескриптора.
   Сокет остаётся открытым, сервер не получает FIN и держит место занятым
   («призрак» в лобби). Поэтому сначала шлём `leave`, затем
   `shutdown(SHUT_WR)` — он уходит в ядро сразу, — и только потом закрываем.
"""
import queue
import socket
import threading
import time

from botyaracities.shared.protocol import recv_message_sync, send_message_sync

JOIN_ACK_TIMEOUT = 8.0     # сколько секунд ждём ответ сервера на join
CLOSE_JOIN_TIMEOUT = 0.5   # сколько секунд ждём поток приёма при закрытии


class NetClient:
    def __init__(self, sock: socket.socket, host_player_name: str):
        self.sock = sock
        self.name = host_player_name
        self.messages: queue.Queue[dict] = queue.Queue()
        self.alive = True
        self.lock = threading.Lock()
        self.closing = False
        self.player_id: int | None = None
        self.thread = threading.Thread(target=self._recv_loop, daemon=True, name="net-recv")
        self.thread.start()

    @classmethod
    def connect(cls, host: str, port: int, name: str, timeout: float = JOIN_ACK_TIMEOUT) -> "NetClient":
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(timeout)
            sock.connect((host, int(port)))
            sock.settimeout(None)
        except OSError:
            sock.close()
            raise
        client = cls(sock, name)
        try:
            # Отправка может не уйти, если сервер отказал и закрыл соединение ещё
            # до нашего send() — настоящую причину достанем из очереди в _await_join.
            client.send({"type": "join", "name": name})
            client._await_join(timeout)
        except OSError:
            client.close()
            raise
        return client

    def _await_join(self, timeout: float) -> None:
        """Дождаться `joined` либо причины отказа — ещё до загрузки сцены.

        Сервер всегда отправляет `error` до закрытия сокета, поэтому перед
        тем как пожаловаться на «обрыв», очередь вычищаем до конца: поток
        приёма мог положить причину уже после того, как мы заглянули в пустую
        очередь, и иначе настоящая причина отказа терялась бы за абстрактным
        «соединение потеряно».
        """
        deferred: list[dict] = []

        def consume(msgs: list[dict]) -> bool:
            """True — подключение подтверждено; OSError — сервер отказал."""
            for msg in msgs:
                mtype = msg.get("type")
                if mtype == "joined":
                    self.player_id = msg.get("player_id")
                    return True             # ack сценам не нужен — он уже учтён
                if mtype == "error":
                    raise OSError(str(msg.get("message") or "Сервер отказал в подключении"))
                if mtype == "disconnected":
                    raise OSError("Сервер закрыл соединение при подключении")
                deferred.append(msg)        # не наше сообщение — вернём в очередь
            return False

        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    msg = self.messages.get(timeout=0.25)
                except queue.Empty:
                    if consume(self.poll()):
                        return
                    if not self.alive:
                        raise OSError("Сервер закрыл соединение при подключении")
                    if time.monotonic() >= deadline:
                        raise OSError("Сервер не ответил на запрос подключения")
                    continue
                if consume([msg]):
                    return
                if time.monotonic() >= deadline:   # сервер болтает, но молчит про join
                    raise OSError("Сервер не ответил на запрос подключения")
        finally:
            for msg in deferred:            # порядок сообщений сохраняем
                self.messages.put(msg)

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
        """Вежливый выход: сообщаем серверу и освобождаем сокет."""
        with self.lock:                       # lock гарантирует, что leave
            if self.closing:                  # не перемешается с другим sendall()
                return
            self.closing = True
            say_goodbye = self.alive
            self.alive = False
            if say_goodbye:
                try:
                    send_message_sync(self.sock, {"type": "leave"})
                except OSError:
                    pass
        try:
            self.sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        if threading.current_thread() is self.thread:
            return                      # поток приёма сам освободит сокет
        if self.thread.is_alive():
            threading.Thread(target=self._finish_close, daemon=True,
                             name="net-close").start()
        else:
            self._finish_close()

    def _finish_close(self) -> None:
        """Закрыть дескриптор можно только когда поток приёма вышел из recv()."""
        self.thread.join(CLOSE_JOIN_TIMEOUT)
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
        # выходим из блокирующего recv(), закрывая сокет из своего же потока
        try:
            self.sock.close()
        except OSError:
            pass
