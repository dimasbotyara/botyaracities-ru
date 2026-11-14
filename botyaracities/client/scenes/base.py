"""
Базовая сцена.

Сцена получает события, сетевые сообщения и рисует себя.
handle_message/handle_event возвращают True, если сообщение обработано
сценой; иначе его подхватывает App (см. app.handle_unconsumed).
"""


class Scene:
    name = "scene"

    def __init__(self, app):
        self.app = app

    def enter(self, **kwargs) -> None:
        pass

    def exit(self) -> None:
        pass

    def handle_event(self, event) -> bool:
        return False

    def handle_message(self, msg: dict) -> bool:
        return False

    def update(self, dt) -> None:
        pass

    def draw(self, surface, t) -> None:
        pass

    # помощники

    def play_sound(self, name: str) -> None:
        self.app.sound.play(name)

    def error(self, text: str, seconds: float = 3.0) -> None:
        self.app.show_banner(text, seconds)
