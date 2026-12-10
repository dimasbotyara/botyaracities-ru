#!/usr/bin/env python3
"""
Рисует иконку приложения кодом (Pillow) — без генераторов картинок.

Запуск:  python scripts/make_icon.py        (нужен pillow: pip install pillow)
Выход:   botyaracities/client/assets/icon.png  (1024×1024)

Композиция (чистая геометрия, всё нарисовано фигурами Pillow):
  * скруглённый квадрат с диагональным градиентом «бирюза → синий»;
  * белый речевой пузырь с тремя точками (намёк на переписку/слова);
  * белый силуэт города: церковь с луковичными куполами, колокольня
    со шпилем, современные высотки с окнами, полоса земли внизу.

Все размеры заданы долями от S (длина стороны), поэтому композиция
масштабируется без изменений. Прорисовка идёт в 4× разрешении
(4096 px) с финальным даунсемплингом LANCZOS — края получаются
гладкими без сглаживания вручную.
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "botyaracities" / "client" / "assets" / "icon.png"

S = 4096          # сторона холста до даунсемплинга
FINAL = 1024      # итоговый размер иконки

TEAL = (23, 163, 152)   # верхний левый угол градиента
BLUE = (41, 108, 231)   # нижний правый угол градиента
WHITE = (255, 255, 255)


def lerp(a, b, t):
    return a + (b - a) * t


def grad_color(x, y):
    """Цвет диагонального градиента в точке (x, y) — как в make_gradient."""
    t = (x / S + y / S) / 2
    return tuple(round(lerp(a, b, t)) for a, b in zip(TEAL, BLUE))


def make_gradient(size):
    """Диагональный градиент: строим маленький, растягиваем BICUBIC."""
    small = 256
    g = Image.new("RGB", (small, small))
    px = g.load()
    for y in range(small):
        for x in range(small):
            t = (x + y) / (2 * (small - 1))
            px[x, y] = tuple(round(lerp(a, b, t)) for a, b in zip(TEAL, BLUE))
    return g.resize((size, size), Image.BICUBIC)


def draw_cross(draw, cx, cy, w, h, color):
    """Крестик на куполе: две тонкие палочки."""
    t = max(int(w * 0.22), 2)
    draw.rectangle([cx - t / 2, cy - h, cx + t / 2, cy + h * 0.15], fill=color)
    draw.rectangle([cx - w / 2, cy - h * 0.45, cx + w / 2, cy - h * 0.45 + t], fill=color)


def draw_onion_dome(draw, cx, base_y, w, h, color):
    """Луковичный купол: эллипс-основание + заострённый верх + барабан."""
    # тело купола (чуть сплюснутый эллипс, низ плоский — его накроет барабан)
    draw.ellipse([cx - w / 2, base_y - h * 0.72, cx + w / 2, base_y + h * 0.10], fill=color)
    # заострённый верх
    draw.polygon(
        [
            (cx - w * 0.30, base_y - h * 0.58),
            (cx, base_y - h),
            (cx + w * 0.30, base_y - h * 0.58),
        ],
        fill=color,
    )
    # барабан под куполом
    draw.rectangle([cx - w * 0.26, base_y - h * 0.05, cx + w * 0.26, base_y + h * 0.22], fill=color)
    draw_cross(draw, cx, base_y - h, w * 0.30, h * 0.16, color)


def draw_block(draw, x0, y0, x1, y1):
    """Современная высотка: белый корпус + сетка окон в цвет градиента."""
    draw.rectangle([x0, y0, x1, y1], fill=WHITE)
    cols, rows = 3, max(3, round((y1 - y0) / ((x1 - x0) / 2.6)))
    cw = (x1 - x0) / (cols * 2 + 1)
    ch = (y1 - y0) / (rows * 2 + 1)
    win = min(cw, ch) * 1.15
    for r in range(rows):
        for c in range(cols):
            wx = x0 + cw * (1 + 2 * c) + cw / 2
            wy = y0 + ch * (1 + 2 * r) + ch / 2
            draw.rectangle(
                [wx - win / 2, wy - win / 2, wx + win / 2, wy + win / 2],
                fill=grad_color(wx, wy),
            )


def main():
    img = make_gradient(S)
    draw = ImageDraw.Draw(img)

    # --- речевой пузырь с тремя точками (верх центра) ---
    bx0, by0, bx1, by1 = 0.275 * S, 0.125 * S, 0.725 * S, 0.455 * S
    draw.ellipse([bx0, by0, bx1, by1], fill=WHITE)
    # хвостик вниз-влево, к городу
    draw.polygon(
        [(0.360 * S, 0.405 * S), (0.305 * S, 0.535 * S), (0.435 * S, 0.435 * S)],
        fill=WHITE,
    )
    # три точки внутри пузыря
    for fx in (0.415, 0.500, 0.585):
        cx, cy, r = fx * S, 0.290 * S, 0.031 * S
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=grad_color(cx, cy))

    # --- город: церковь слева ---
    ground = 0.882 * S  # верх полосы земли
    draw.rectangle([0.125 * S, 0.745 * S, 0.360 * S, ground], fill=WHITE)  # основной корпус
    draw.rectangle([0.175 * S, 0.700 * S, 0.310 * S, 0.760 * S], fill=WHITE)  # четверик
    draw_onion_dome(draw, 0.242 * S, 0.712 * S, 0.115 * S, 0.150 * S, WHITE)   # центральный купол
    draw_onion_dome(draw, 0.140 * S, 0.760 * S, 0.072 * S, 0.098 * S, WHITE)   # левый купол
    draw_onion_dome(draw, 0.345 * S, 0.760 * S, 0.072 * S, 0.098 * S, WHITE)   # правый купол

    # --- колокольня со шпилем (центр) ---
    cx = 0.505 * S
    draw.rectangle([cx - 0.052 * S, 0.615 * S, cx + 0.052 * S, ground], fill=WHITE)  # основание
    draw.rectangle([cx - 0.040 * S, 0.545 * S, cx + 0.040 * S, 0.625 * S], fill=WHITE)  # ярус
    draw.polygon(  # шпиль
        [(cx - 0.031 * S, 0.552 * S), (cx, 0.442 * S), (cx + 0.031 * S, 0.552 * S)],
        fill=WHITE,
    )
    r = 0.012 * S  # навершие
    draw.ellipse([cx - r, 0.424 * S - r, cx + r, 0.424 * S + r], fill=WHITE)

    # --- высотки справа ---
    draw_block(draw, 0.605 * S, 0.640 * S, 0.705 * S, ground)
    draw_block(draw, 0.725 * S, 0.565 * S, 0.815 * S, ground)
    draw_block(draw, 0.835 * S, 0.700 * S, 0.905 * S, ground)

    # --- полоса земли ---
    draw.rounded_rectangle(
        [0.085 * S, ground, 0.915 * S, 0.932 * S], radius=0.024 * S, fill=WHITE
    )

    # скруглённые углы иконки
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.205), fill=255)
    img.putalpha(mask)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.resize((FINAL, FINAL), Image.LANCZOS).save(OUT)
    print(f"Иконка сохранена: {OUT}")


if __name__ == "__main__":
    main()
