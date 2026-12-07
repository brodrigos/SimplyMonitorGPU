"""Gera o ícone do SimplyMonitorGPU (tema escuro + barras do app)."""

import os
import tempfile

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

BG = "#18181b"
BORDER = "#3f3f46"
BAR_COLORS = ["#38bdf8", "#a78bfa", "#34d399", "#f472b6"]
BAR_WIDTHS = [0.50, 0.72, 0.38, 0.86]

MASTER = 1024
SCALE = 4


def rounded(draw, box, radius, **kwargs):
    draw.rounded_rectangle(
        [value * SCALE for value in box],
        radius=radius * SCALE,
        width=kwargs.pop("width", 1) * SCALE,
        **kwargs,
    )


def build_master():
    size = MASTER * SCALE
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    rounded(draw, (30, 30, 994, 994), 224, fill=BG, outline=BORDER, width=16)
    rounded(draw, (58, 58, 966, 966), 196, outline="#27272a", width=8)

    x = 228
    width = 568
    bar_height = 104
    gap = 48
    y = (MASTER - (4 * bar_height + 3 * gap)) // 2

    for color, fraction in zip(BAR_COLORS, BAR_WIDTHS):
        rounded(draw, (x, y, x + width * fraction, y + bar_height), bar_height // 2, fill=color)
        y += bar_height + gap

    return image.resize((MASTER, MASTER), Image.LANCZOS)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    icon = build_master()

    png_path = os.path.join(ASSETS, "icon.png")
    icon.save(png_path)

    ico_path = os.path.join(ASSETS, "icon.ico")
    icon.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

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

    print(f"gerado {png_path} e {ico_path}")


if __name__ == "__main__":
    main()
