#!/usr/bin/env python3
"""
Выделенный (headless) сервер игры — без окна pygame.

Запуск: python server.py [порт]
Игроки подключаются из игры через «Найти игру» (по LAN) или вручную по IP.
Матч стартует автоматически, когда оба места заняты, и перезапускается
через 8 секунд после конца матча.
"""
import sys
import time

from botyaracities import DEFAULT_TCP_PORT
from botyaracities.server.lobby import LobbyServer


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TCP_PORT
    server = LobbyServer("Выделенный сервер", port=port, lan_visible=True,
                         auto_start=True)
    server.start()
    print("Сервер запущен. Ctrl+C — остановить.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nОстановлено пользователем.")
    finally:
        server.close()


if __name__ == "__main__":
    main()
