"""
GameApp — окно, сцены, переходы, сеть, эффекты, звук. Точка входа клиента.
"""
import pygame

from botyaracities import GAME_TITLE
from botyaracities.client import theme
from botyaracities.client.connection import NetClient
from botyaracities.client.effects import FloatingText, ParticleSystem, Star
from botyaracities.client.scenes.game import GameScene
from botyaracities.client.scenes.gameover import GameOverScene
from botyaracities.client.scenes.join import JoinScene
from botyaracities.client.scenes.lobby import LobbyScene
from botyaracities.client.scenes.menu import MenuScene
from botyaracities.client.sound import SoundManager
from botyaracities.server.lobby import LobbyServer
from botyaracities.settings import Settings, Stats
from botyaracities.shared.discovery import LobbyBrowser

SCENE_CLASSES = {
    MenuScene.name: MenuScene,
    JoinScene.name: JoinScene,
    LobbyScene.name: LobbyScene,
    GameScene.name: GameScene,
    GameOverScene.name: GameOverScene,
}


class GameApp:
    def __init__(self):
        pygame.mixer.pre_init(22050, -16, 1, 512)
        pygame.init()
        self.screen = pygame.display.set_mode((theme.SCREEN_W, theme.SCREEN_H))
        pygame.display.set_caption(f"{GAME_TITLE} — Онлайн")
        try:
            icon_path = theme.FONTS_DIR.parent / "icon.png"
            if icon_path.is_file():
                pygame.display.set_icon(pygame.image.load(str(icon_path)))
        except pygame.error:
            pass
        self.clock = pygame.time.Clock()

        self.settings = Settings()
        self.stats = Stats()
        self.sound = SoundManager(enabled=bool(self.settings.get("sound")),
                                  volume=float(self.settings.get("volume")))

        self.effects = ParticleSystem()
        self.floating_texts: list[FloatingText] = []
        self.stars = [Star() for _ in range(150)]
        self.banner_text = ""
        self.banner_timer = 0.0

        # Сеть
        self.net: NetClient | None = None
        self.hosted_server: LobbyServer | None = None
        self.server_log: list[str] = []
        self.browser = LobbyBrowser()
        self.player_id = -1
        self.host_id: int | None = None      # хост может «переехать» на другое место
        self.latest_lobby: dict | None = None  # кэш последнего состояния лобби

        # Сцены и переходы
        self.scene = None
        self.transition_alpha = 0.0
        self.transition_dir = 0
        self._pending_scene = None
        self.running = True
        self._swap_scene("menu")

    # ------------------------------------------------------------------
    # Сцены

    def switch_scene(self, name: str, **kwargs) -> None:
        """Плавная смена сцены (fade out -> swap -> fade in)."""
        self._pending_scene = (name, kwargs)
        self.transition_dir = 1

    def pending_scene_is(self, *names: str) -> bool:
        """Идёт переход к одной из перечисленных сцен (она ещё не активна)."""
        return self._pending_scene is not None and self._pending_scene[0] in names

    def note_lobby(self, msg: dict) -> None:
        """Запомнить состояние лобби — оно могло прийти во время перехода."""
        self.latest_lobby = msg
        self.host_id = (msg.get("lobby") or {}).get("host_id")

    @property
    def is_host(self) -> bool:
        """Мы хост? Место хоста может перейти к другому игроку — сверяемся с сервером."""
        if self.player_id < 0:
            return False
        if self.host_id is not None:
            return self.player_id == self.host_id
        return self.player_id == 0

    def _swap_scene(self, name: str, **kwargs) -> None:
        if self.scene is not None:
            self.scene.exit()
        cls = SCENE_CLASSES[name]
        self.scene = cls(self)
        self.scene.enter(**kwargs)

    def _update_transition(self, dt) -> None:
        if self.transition_dir == 1:
            self.transition_alpha = min(255.0, self.transition_alpha + 700 * dt)
            if self.transition_alpha >= 255 and self._pending_scene:
                name, kwargs = self._pending_scene
                self._pending_scene = None
                self._swap_scene(name, **kwargs)
                self.transition_dir = -1
        elif self.transition_dir == -1:
            self.transition_alpha = max(0.0, self.transition_alpha - 700 * dt)
            if self.transition_alpha <= 0:
                self.transition_dir = 0

    # ------------------------------------------------------------------
    # Сеть / хостинг

    def host_game(self, lobby_name: str, lan_visible: bool = True, turn_time: int = 30,
                  bot_difficulty: str = "normal") -> int:
        """Поднять встроенный сервер и вернуть его порт."""
        self.close_server()
        self.server_log = []
        server = LobbyServer(
            lobby_name, lan_visible=lan_visible, turn_time=turn_time,
            bot_difficulty=bot_difficulty,
            on_event=lambda msg: self._server_event(msg))
        port = server.start()
        self.hosted_server = server
        return port

    def _server_event(self, msg: str) -> None:
        self.server_log.append(msg)
        if len(self.server_log) > 50:
            self.server_log = self.server_log[-50:]

    def close_server(self) -> None:
        if self.hosted_server:
            self.hosted_server.close()
            self.hosted_server = None

    def connect_to(self, host: str, port: int, name: str) -> bool:
        self.close_net()
        self.latest_lobby = None
        self.host_id = None
        try:
            self.net = NetClient.connect(host, int(port), name)
            # сервер сообщил наше место в ack на join — не ждём его вслепую
            self.player_id = self.net.player_id if self.net.player_id is not None else -1
            return True
        except OSError as e:
            self.show_banner(f"Ошибка подключения: {e}", 4.0)
            self.player_id = -1
            return False

    def close_net(self) -> None:
        if self.net:
            self.net.close()
            self.net = None

    def send(self, data: dict) -> bool:
        return self.net.send(data) if self.net else False

    def leave_and_menu(self) -> None:
        self.close_net()
        self.close_server()
        self.player_id = -1
        self.host_id = None
        self.latest_lobby = None
        self.switch_scene("menu")

    # ------------------------------------------------------------------
    # Сообщения

    def process_network(self) -> None:
        if not self.net:
            return
        for msg in self.net.poll():
            if not self.scene.handle_message(msg):
                self.handle_unconsumed(msg)

    def handle_unconsumed(self, msg: dict) -> None:
        mtype = msg.get("type")

        if mtype == "game_start":
            self.switch_scene("game", start_msg=msg)
        elif mtype == "game_over":
            self.switch_scene("gameover", result=msg,
                              cities_named=msg.get("cities_named", 0))
        elif mtype == "lobby":
            # Кэшируем состояние: сообщение могло прийти во время fade-перехода,
            # когда целевая сцена ещё не активна и не смогла его обработать.
            self.note_lobby(msg)
            # Не перезаписываем уже запланированный переход: в лобби (например,
            # с флагами auto_add_bot/auto_start быстрого матча) или в экран
            # конца матча — иначе победа «исчезает», а статистика не пишется.
            already = self.scene.name == "lobby" or self.pending_scene_is("lobby", "gameover")
            if not already:
                self.switch_scene("lobby")
        elif mtype == "joined":
            self.player_id = msg["player_id"]
        elif mtype == "error":
            self.show_banner(msg.get("message", "Ошибка"), 3.0)
            self.sound.play("reject")
        elif mtype == "disconnected":
            was_in_game = self.player_id >= 0
            self.close_net()
            self.close_server()
            self.player_id = -1
            self.host_id = None
            if self.scene.name != "menu":
                self.switch_scene("menu")
            if was_in_game:
                self.show_banner("Соединение с сервером потеряно!", 4.0)
                self.sound.play("lose")

    def show_banner(self, text: str, seconds: float = 3.0) -> None:
        self.banner_text = text
        self.banner_timer = seconds

    def draw_banner(self, surface) -> None:
        if self.banner_timer <= 0:
            return
        surf = theme.font(26).render(self.banner_text, True, theme.RED)
        alpha = int(255 * min(1, self.banner_timer))
        surf.set_alpha(alpha)
        rect = surf.get_rect(center=(theme.SCREEN_W // 2, 40)).inflate(24, 14)
        bg = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
        bg.fill((*theme.PANEL_BG, 220))
        surface.blit(bg, rect.topleft)
        pygame.draw.rect(surface, theme.RED, rect, 1, border_radius=6)
        surface.blit(surf, surf.get_rect(center=rect.center))

    def set_sound(self, value: bool) -> None:
        self.settings.set("sound", value)
        if value:
            if not self.sound.sounds:
                self.sound = SoundManager(enabled=True,
                                          volume=float(self.settings.get("volume")))
            else:
                self.sound.enabled = True
        else:
            self.sound.enabled = False

    # ------------------------------------------------------------------
    # Главный цикл

    def run(self) -> None:
        t = 0.0
        try:
            while self.running:
                dt = self.clock.tick(theme.FPS) / 1000
                t += dt
                self.step(dt, t)
        finally:
            self.close_net()
            self.close_server()
            pygame.quit()

    def step(self, dt, t) -> None:
        """Один кадр: события, сеть, апдейты, отрисовка."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                break
            self.scene.handle_event(event)
        if not self.running:
            return

        self.process_network()
        self.scene.update(dt)
        self.effects.update(dt)
        self.floating_texts = [ft for ft in self.floating_texts if ft.update(dt)]
        if self.banner_timer > 0:
            self.banner_timer -= dt
        self._update_transition(dt)

        self.screen.fill(theme.BG_DARK)
        self.scene.draw(self.screen, t)
        self.effects.draw(self.screen)
        for ft in self.floating_texts:
            ft.draw(self.screen)
        if self.transition_alpha > 0:
            overlay = pygame.Surface((theme.SCREEN_W, theme.SCREEN_H))
            overlay.fill(theme.BG_DARK)
            overlay.set_alpha(int(self.transition_alpha))
            self.screen.blit(overlay, (0, 0))
        pygame.display.flip()


def main() -> None:
    app = GameApp()
    app.run()


if __name__ == "__main__":
    main()
