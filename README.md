# 🏙️ botyaracities-ru

🇬🇧 **English** · [🇷🇺 Русский](README.ru.md)

> **A LAN multiplayer "Cities of Russia" word game — host a lobby in one click, friends find it automatically, or play offline against a bot.**

Two players take turns naming Russian cities. Each city must start with the last letter of the previous one. Miss the timer or repeat a city and you lose a life. Three lives, and you're out. Pure Pygame client with an embedded server, UDP lobby auto-discovery, a bot opponent with three difficulty levels, synthesized sound effects and persistent stats.

**⚠️ Linux / macOS / Windows. Uses raw TCP/UDP sockets — designed for LAN, not the public internet.**

---

## ✨ Features

### 🎮 Core Gameplay
- **Classic word-chain rules** — name a city starting with the last letter of the previous one
- **Auto-validated** against a bundled database of **1,200+ real Russian cities** (from Абакан to Яхрома)
- **Forbidden letters** (`ь`, `ъ`, `ы`, `й`, `ё`) auto-skipped — the game picks the previous real letter
- **No repeats** — once a city is named, it's off the board
- **Score** = number of letters in the city you name (Ялта = +4, Москва = +6, Санкт-Петербург = +15)

### 🌐 Play Your Way
- **Create game in one click** — the client spins up an embedded server in a background thread. No separate console process needed
- **LAN auto-discovery** — the lobby broadcasts itself over UDP; other players see it appear live in the "Find game" list, with player counts and freshness
- **Manual connect** — classic IP:port entry is still there, and the lobby screen shows your local IP and port to share
- **Dedicated headless server** — `python server.py` for the old-school "run it on one machine" setup; auto-starts and auto-restarts matches
- **Play with a bot** — add a bot to any lobby seat, or launch an instant offline match from the menu
- **Three bot difficulties** — easy picks random cities; normal (70%) and hard try to leave you letters with the fewest remaining options

### 💖 Lives, Timer & Hints
- **3 lives per player** — lose one on a timeout, keep playing
- **Configurable turn time** (15/30/45 s) chosen at lobby creation; after 10 turns it halves — the game gets spicy fast
- **Animated pulsing timer bar** — green → yellow → red, with ticking sound in the last 5 seconds
- **3 hints per game** — press the hint button and the server gives you a random valid city (no cheating against the rules!)

### 🔁 Rematch & Lobbies
- **Rematch in one click** — after the game over screen the host can instantly start a new match with the same players
- **Back to lobby** — opponent left mid-game? Return to the lobby, add a bot, keep playing
- **Lobby journal** — the embedded server streams its log right into the lobby screen
- **Fair host handover** — if the host leaves the lobby, the next player becomes the host

### 🔊 Sound & Juice
- **Bundled game font** — Balsamiq Sans (regular + bold, SIL OFL) ships in `assets/fonts/`, so the game looks identical everywhere; falls back to the pygame default if the files are removed
- **Synthesized sound effects** — clicks, accepts, rejects, timeouts, a win fanfare and a lose theme, all generated at runtime with zero audio files
- **Sound toggle** persisted between sessions
- **Animated aurora background** with drifting nebula circles and 150 twinkling stars
- **Particle system** — bursts on city accept, red explosion on reject, confetti on win
- **Floating text** animations for scores, hints, warnings, and life losses
- **Screen shake** on errors and timeouts
- **Glassmorphic panels**, animated wave title, big pulsing "next letter" indicator
- **Real-time opponent typing indicator** — see what they're typing as they type it (bots "type" too!)

### 📊 Stats That Stick
- Matches, wins, losses, draws, total cities named and best score — saved to `~/.config/botyaracities/stats.json`
- Win rate calculated on the stats screen
- Settings (name, lobby name, sound, last IP) persisted the same way

### 🧠 Smart Server Logic
- **Auto-relaxation**: if no city exists starting with the required letter, the server picks a random available letter and warns both players
- **Random first player** each match
- **Fair validation** — rejects invalid cities, repeats, and wrong first letters with specific reason messages
- **Graceful end-game** — clean shutdown on disconnect, win awarded to the remaining player
- **Thread-safe sends** — every socket write is lock-protected; submits are race-free against turn transitions

### 🖥️ Bonus: CLI City Search Tool
A separate `search.py` gives you an **interactive fuzzy-search CLI** for the entire city database (prompt_toolkit). Perfect for cheating… er, "practicing".

### 🌐 Network Protocol
- **Simple JSON + 4-byte length prefix** over raw TCP (`botyaracities/shared/protocol.py`)
- **UDP discovery** (`botyaracities/shared/discovery.py`): broadcast + localhost unicast every 0.7 s, 4-second record TTL
- **Typing events streamed in real time**
- Lobby messages: `join`, `joined`, `lobby`, `start`, `add_bot`, `remove_bot`, `rematch`, `back_to_lobby`, `leave`
- Game messages: `game_start`, `turn_start`, `timer_tick`, `typing`, `submit`, `hint`, `city_accepted`, `city_rejected`, `timeout`, `game_over`
- `game_over` carries `winner`, `scores`, `lives`, `players`, plus `cities_named` and `host_id`, so the result screen (and the stats file) is complete even if it arrives before the next lobby update
- `joined` is the connection acknowledgement: a refused join (lobby full / match in progress) answers with `error` and the client surfaces that reason instead of a generic "connection lost"
- A client leaving always sends `leave` and shuts the socket down, so the peer learns about it immediately (no ghost seat)

---

## 🚀 Quick Start

### Prerequisites

- **Python 3.10+** (uses `str | None` unions)
- **pygame** (client)
- **prompt_toolkit** (CLI search tool, optional)

### Install

```bash
git clone https://github.com/dimasbotyara/botyaracities-ru.git
cd botyaracities-ru

python -m venv .venv
source .venv/bin/activate     # Linux/macOS
# .venv\Scripts\activate      # Windows

pip install pygame prompt_toolkit
```

### Run a Match

**The easy way — everything from one window:**

```bash
python main.py
```

1. Enter your name
2. **Создать игру** — pick a lobby name, LAN visibility, turn time and bot difficulty → you're in the lobby
3. Add a bot or wait for a friend: on their machine they run the game and hit **Найти игру** — your lobby appears in the list automatically
4. Press **НАЧАТЬ ИГРУ** when both seats are filled

**The classic way — dedicated server:**

```bash
python server.py        # terminal 1 (headless, auto-starts matches)
python main.py          # terminals 2 & 3 — both clients hit "Найти игру"
```

**Offline vs bot:**

```bash
python main.py          # → ИГРА С БОТОМ — instant match, no network at all
```

### Tests

```bash
python -m unittest discover -s tests
```

Runs the full suite: rules, bot AI, lobby/match flow over real sockets, UDP discovery, headless client sessions (SDL dummy driver), regression tests for the connection/leave/game-over paths, plus resource lookup, path hygiene and config-directory checks.

Waits in these tests are written as "poll until the state you expect" with both a time budget and a frame budget, never as a fixed `sleep()` — shared CI runners are too unpredictable for that. When the suite fails, CI uploads the raw `unittest.log` as a job artifact and publishes the names of the failed tests as check annotations (`gh api repos/<owner>/<repo>/check-runs/<job-id>/annotations`), so a red run can be diagnosed without GitHub sign-in to the log host.

### Bonus: CLI Search

```bash
python search.py
```

Type to search cities. Use `↑`/`↓` to navigate, `Enter` to insert, `Esc` to quit.

---

## 📦 Releases & Builds

Standalone builds (Python and pygame bundled — nothing to install) are published on [GitHub Releases](https://github.com/dimasbotyara/botyaracities-ru/releases):

| Platform | Artifact |
|----------|----------|
| Windows | `botyaracities-<version>-windows-x86_64.zip` → `botyaracities.exe` |
| macOS | `botyaracities-<version>-macos-arm64.zip` → `botyaracities.app` |
| Linux | `botyaracities-<version>-linux-x86_64.tar.gz` (binary) and `botyaracities_<version>_amd64.deb` (package) |

Releases are automated: pushing a `vX.Y.Z` tag triggers GitHub Actions (`.github/workflows/release.yml`) — tests, builds on all three OSes via PyInstaller, and a published release with artifacts and SHA256 checksums.

```bash
git tag v2.0.0
git push origin v2.0.0   # → CI builds and publishes the release
```

Build locally for the current OS:

```bash
pip install -r requirements.txt -r requirements-build.txt
python scripts/build_release.py   # artifacts land in dist/
```

Config and stats (`settings.json`, `stats.json`) live in the OS config directory, not the project root:

| OS | Path |
|----|------|
| Windows | `%APPDATA%\botyaracities\` |
| macOS | `~/Library/Application Support/botyaracities/` |
| Linux | `$XDG_CONFIG_HOME/botyaracities/` or `~/.config/botyaracities/` |

Override with the `BOTYARACITIES_CONFIG_DIR` environment variable.

---

## 🎮 Controls

| Screen | Key / Action |
|--------|--------------|
| **Menu** | Type your name; click a mode button |
| **Create overlay** | Set lobby name / LAN visibility / turn time / bot difficulty |
| **Find game** | Click a discovered lobby to join, or enter IP:port manually |
| **Lobby** | Host: add/remove bot, start. Guest: wait. Esc or button to leave |
| **Playing** | Type the city, `Enter` to submit or click **ОТПРАВИТЬ** |
| **Playing** | **ПОДСКАЗКА** — reveal a valid city (3 per game) |
| **Game over** | РЕВАНШ (host) / В ЛОББИ / В МЕНЮ |
| **Any** | `Esc` — back/leave, close window to quit |

---

## 📂 Project Structure

```
botyaracities-ru/
├── main.py                        # 🎯 entry point — python main.py
├── server.py                      # 🖥️ dedicated headless server CLI
├── client.py                      # ↩️ legacy shim → main.py
├── cities_db.py, protocol.py      # ↩️ legacy shims (search.py compatibility)
├── botyaracities/
│   ├── settings.py                # ⚙️ persisted settings + stats (JSON)
│   ├── shared/
│   │   ├── protocol.py            # 🔌 JSON-over-TCP: length prefix + UTF-8 payload
│   │   ├── cities_db.py           # 📚 1,200+ Russian cities + letter rules
│   │   └── discovery.py           # 📡 UDP lobby announcer / browser
│   ├── server/
│   │   ├── rules.py               # 🧠 pure validation + BotAI (3 difficulties)
│   │   ├── game.py                # ♻️ match loop: timer, hints, timeouts, bot moves
│   │   └── lobby.py               # 🌐 LobbyServer: TCP accept, lobby, embedded hosting
│   └── client/
│       ├── app.py                 # 🪟 GameApp: window, scene switching, transitions
│       ├── theme.py               # 🎨 palette + font cache
│       ├── widgets.py             # 🔘 Button, InputBox, Toggle, panels, hearts
│       ├── effects.py             # ✨ particles, floating text, stars, aurora
│       ├── sound.py               # 🔊 synthesized SFX (no audio files)
│       ├── connection.py          # 🧵 background client socket thread
│       └── scenes/
│           ├── menu.py            # 🏠 menu + create/help/stats overlays
│           ├── join.py            # 🔍 live LAN lobby list + manual connect
│           ├── lobby.py           # 🛋️ waiting room with slots & server journal
│           ├── game.py            # 🎮 the match screen
│           └── gameover.py        # 🏆 results, rematch, stats recording
└── tests/test_smoke.py            # ✅ rules + server + discovery + headless client
```

No dependencies beyond `pygame` (client) and `prompt_toolkit` (CLI tool).

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| **Client UI** | Pygame + scene system |
| **Font** | Balsamiq Sans (SIL OFL), bundled in `botyaracities/client/assets/fonts/` |
| **Server** | Python `socket` + `threading`, embeddable in the client process |
| **LAN discovery** | UDP broadcast + localhost unicast, TTL-based lobbies |
| **Client networking** | Background thread + message queue |
| **Protocol** | JSON + struct-packed length prefix over TCP |
| **Sound** | Runtime-synthesized sine/square/triangle tones via `pygame.mixer` |
| **City database** | Bundled Python list + normalized set + per-letter index |
| **Persistence** | JSON in `~/.config/botyaracities/` (settings + stats) |
| **Tests** | unittest suite with real-socket server flow + SDL dummy client |

---

## 🧠 How the City Validation Works

Every city goes through three checks in `rules.py`:

1. **Is it in the database?** — normalized lookup in `CITIES_SET`
2. **Has it been used?** — checked against `used_cities`
3. **Does it start with the required letter?** — first char compared to `required_letter`

If it passes → city is added to `used_cities`, its last valid letter becomes the next required letter, and the player scores `len(city)` points.

If the *next* required letter has **zero available cities** left, the server picks a random available letter and warns both players. Smart, friendly, and prevents the game from deadlocking.

---

## 🔧 Customization

### Adding more cities
Edit `botyaracities/shared/cities_db.py` — just append to `RUSSIAN_CITIES`. The `CITIES_SET` and `CITIES_BY_LETTER` indexes are rebuilt automatically at import time.

### Changing turn time / lives / hints
`botyaracities/server/game.py`: `START_LIVES`, `DEFAULT_HINTS`, and the turn-time halving logic in `get_turn_time()`. The base time is a lobby setting (15/30/45 s).

### Making the bot smarter
`botyaracities/server/rules.py`, class `BotAI` — the scoring loop evaluates every candidate by how many cities the opponent would have left on the resulting letter.

### Changing colors / theme
All palette constants live in `botyaracities/client/theme.py`.

### Swapping the font
Drop your own `.ttf` files into `botyaracities/client/assets/fonts/` and update `FONT_REGULAR_FILE` / `FONT_BOLD_FILE` in `theme.py`. If the files are missing, the game silently falls back to pygame's built-in font.

---

## 🐛 Troubleshooting

**Lobby doesn't appear in the other player's list**
- UDP port **5557** must be free on the client machine and reachable on your LAN (some routers/APs block broadcast between clients — "client isolation")
- You can always connect manually: the lobby screen shows the host's IP and port

**Can't connect between two machines**
- The embedded server listens on `0.0.0.0`; check your firewall for TCP **5555** (or the port shown in the lobby screen)
- Use the host's **LAN IP**, not `localhost`

**Second lobby on the same machine won't bind port 5555**
- It automatically falls back to an ephemeral port — discovery still works, and the lobby screen shows the actual port

**"Это не город из базы!" on a real city**
- The database has 1,200+ cities. Uncommon ones might be missing — add them to `botyaracities/shared/cities_db.py`

**No sound**
- Check the sound toggle in the menu corner; make sure your audio device works with SDL

**Search tool crashes on import**
- `pip install prompt_toolkit` — the search tool is a separate optional dependency.

---

## 🚧 Roadmap

- ⬜ Support for 3+ players
- ⬜ Reconnect support if a player drops
- ⬜ World cities mode (not just Russia)
- ⬜ Per-player stats profiles
- ✅ ~~In-game lobby creation~~
- ✅ ~~LAN auto-discovery~~
- ✅ ~~Bot opponent~~
- ✅ ~~Sound effects~~
- ✅ ~~Persistent stats/leaderboard~~

---

## ⚠️ Disclaimer

This is a hobby project. It uses **unencrypted TCP/UDP sockets** and is intended **for trusted LANs only**. Do not expose the server to the public internet without adding TLS and rate limiting.

---

## 📜 License

MIT — see [LICENSE](LICENSE).

---

## 👤 Author

**dimasbotyara** — [@dimasbotyara](https://github.com/dimasbotyara)

Made with 🏙️, ☕, and a surprising amount of aurora shaders in pure Pygame.

---

<div align="center">

**If you out-clicked your friend with a 12-letter city, drop a ⭐**

</div>
