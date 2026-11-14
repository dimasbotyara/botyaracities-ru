"""Шим совместимости: протокол переехал в botyaracities.shared.protocol."""
from botyaracities.shared.protocol import (  # noqa: F401
    encode_message,
    recv_message_sync,
    send_message_sync,
)
