"""
Простой JSON-протокол поверх TCP.
Каждое сообщение: 4 байта длины (big-endian) + JSON payload в UTF-8.
"""
import json
import struct

MAX_MESSAGE_SIZE = 1_000_000


def encode_message(data: dict) -> bytes:
    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return struct.pack("!I", len(payload)) + payload


def decode_header(header: bytes) -> int:
    return struct.unpack("!I", header)[0]


def send_message_sync(sock, data: dict) -> None:
    """Отправить сообщение (потокобезопасность обеспечивает вызывающий код)."""
    sock.sendall(encode_message(data))


def recv_message_sync(sock) -> dict | None:
    """Прочитать одно сообщение. None — соединение закрыто или битый кадр."""
    header = b""
    while len(header) < 4:
        chunk = sock.recv(4 - len(header))
        if not chunk:
            return None
        header += chunk
    length = decode_header(header)
    if length > MAX_MESSAGE_SIZE or length == 0:
        return None
    payload = b""
    while len(payload) < length:
        chunk = sock.recv(length - len(payload))
        if not chunk:
            return None
        payload += chunk
    try:
        return json.loads(payload.decode("utf-8"))
    except ValueError:
        return None
