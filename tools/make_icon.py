"""Gera o ícone do SimplyMonitorGPU (monitor com as barras do app).

Saídas:
  assets/icon.png           1024x1024, usado no Linux (janela, bandeja, AppImage)
  assets/icon.ico           multi-tamanho (16 a 256), embutido no exe e no instalador
  assets/icons/icon-N.png   tamanhos padrão do hicolor (16 a 512) para o menu Linux
"""

import os
import tempfile

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
ICONS_DIR = os.path.join(ASSETS, "icons")

TOP = "#26262e"
BOTTOM = "#101014"
BORDER = "#52525b"
INNER = "#34343c"
SCREEN = "#0a0a0d"
SCREEN_BORDER = "#3f3f46"
STAND = "#3f3f46"
FOOT = "#52525b"
BAR_COLORS = ["#38bdf8", "#a78bfa", "#34d399"]
BAR_WIDTHS = [0.55, 0.92, 0.72]

ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
HICOLOR_SIZES = [16, 24, 32, 48, 64, 128, 256, 512]

MASTER = 1024
SCALE = 4


def rounded(draw, box, radius, **kwargs):
    draw.rounded_rectangle(
        [value * SCALE for value in box],
        radius=radius * SCALE,
        width=kwargs.pop("width", 1) * SCALE,
        **kwargs,
    )


def hex_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def build_master():
    size = MASTER * SCALE
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # Fundo: quadrado arredondado com gradiente vertical.
    gradient = Image.new("RGBA", (size, size))
    top = hex_rgb(TOP)
    bottom = hex_rgb(BOTTOM)
    pixels = gradient.load()
    for y in range(size):
        t = y / (size - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,)
        for x in range(size):
            pixels[x, y] = color
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [30 * SCALE, 30 * SCALE, 994 * SCALE, 994 * SCALE], radius=224 * SCALE, fill=255
    )
    image.paste(gradient, (0, 0), mask)

    draw = ImageDraw.Draw(image)
    rounded(draw, (30, 30, 994, 994), 224, outline=BORDER, width=18)
    rounded(draw, (62, 62, 962, 962), 194, outline=INNER, width=8)

    # Monitor: tela, pescoço e base.
    rounded(draw, (180, 150, 844, 692), 76, fill=SCREEN, outline=SCREEN_BORDER, width=16)
    rounded(draw, (462, 692, 562, 780), 20, fill=STAND)
    rounded(draw, (318, 780, 706, 868), 44, fill=FOOT)

    # Barras de uso centralizadas dentro da tela (180..844 x 150..692).
    x = 252
    width = 524
    bar_height = 88
    gap = 40
    total = len(BAR_COLORS) * bar_height + (len(BAR_COLORS) - 1) * gap
    y = (150 + 692 - total) // 2
    for color, fraction in zip(BAR_COLORS, BAR_WIDTHS):
        rounded(draw, (x, y, x + width * fraction, y + bar_height), bar_height // 2, fill=color)
        y += bar_height + gap

    return image.resize((MASTER, MASTER), Image.LANCZOS)


def write_sizes(icon):
    os.makedirs(ICONS_DIR, exist_ok=True)
    for name in os.listdir(ICONS_DIR):
        if name.startswith("icon-") and name.endswith(".png"):
            os.remove(os.path.join(ICONS_DIR, name))
    written = []
    for dimension in HICOLOR_SIZES:
        path = os.path.join(ICONS_DIR, f"icon-{dimension}.png")
        icon.resize((dimension, dimension), Image.LANCZOS).save(path, optimize=True)
        written.append(path)
    return written


def main():
    os.makedirs(ASSETS, exist_ok=True)
    icon = build_master()

    png_path = os.path.join(ASSETS, "icon.png")
    icon.save(png_path, optimize=True)

    ico_path = os.path.join(ASSETS, "icon.ico")
    icon.save(
        ico_path,
        format="ICO",
        sizes=[(dimension, dimension) for dimension in ICO_SIZES],
    )

    write_sizes(icon)

    # Folha de contato para inspecionar os tamanhos pequenos.
    preview = Image.new("RGBA", (900, 300), "#e4e4e7")
    draw = ImageDraw.Draw(preview)
    draw.rectangle((0, 150, 900, 300), fill="#18181b")
    x = 20
    for dimension in (256, 128, 64, 48, 32, 24, 16):
        thumb = icon.resize((dimension, dimension), Image.LANCZOS)
        preview.paste(thumb, (x, 20), thumb)
        preview.paste(thumb, (x, 170), thumb)
        x += dimension + 18
    preview.save(os.path.join(tempfile.gettempdir(), "icon-preview.png"))

    print(f"gerado {png_path}, {ico_path} e {len(HICOLOR_SIZES)} PNGs em {ICONS_DIR}")


if __name__ == "__main__":
    main()
