"""Captura screenshots reais dos temas do app (executa no Windows/CI).

Gera ``docs/screenshot.png`` (tema padrão, usado no topo do README) e uma
imagem por tema em ``docs/themes/<tema>.png``, além de uma folha de contato
``docs/themes/overview.png``. Os dados são sintéticos e determinísticos para
que as imagens mostrem barras, valores e sparkline preenchidos.
"""

import ctypes
import math
import os
import sys
import time
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageFont, ImageGrab

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import monitorGPU
import system_info
import themes

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
GA_ROOT = 2

# Janela pequena e sem aceleração: o PrintWindow captura o conteúdo real.
CAPTURE_ORIGIN = (60, 60)
SCALE = 2

monitorGPU.SystemMonitorOverlay.get_total_vram_gb = lambda self: 8.0
# Nada de PowerShell no runner: temperatura e VRAM são fixadas pelo demo.
monitorGPU.SystemMonitorOverlay.poll_cpu_temp = lambda self: None
monitorGPU.SystemMonitorOverlay.poll_vram_total = lambda self: None
monitorGPU.SystemMonitorOverlay.poll_internet = lambda self: None
# O demo preenche todas as linhas por update_bar; o tick real não deve sobrescrevê-las.
monitorGPU.SystemMonitorOverlay.update_ui = lambda self: None

DEMO_DISKS = {"C:\\": "C:", "D:\\": "D:"}
monitorGPU.SystemMonitorOverlay.get_local_disks = lambda self: dict(DEMO_DISKS)

DISK_PERCENT = {"C:\\": 68.0, "D:\\": 41.0}


class FakeUsage:
    def __init__(self, percent):
        self.percent = percent
        self.used = int(percent / 100 * 512 * 1024**3)
        self.total = 512 * 1024**3


class FakeMemory:
    """RAM fixa e coerente com o texto "11.8/32G"."""

    percent = 36.9
    total = 32 * 1024**3
    used = 11.8 * 1024**3
    available = total - used


monitorGPU.psutil.disk_usage = lambda path: FakeUsage(DISK_PERCENT.get(path, 50.0))
monitorGPU.psutil.cpu_percent = lambda interval=None: 44.0
# Sem isso, o tick real do app regrava a RAM com os valores da máquina do runner.
monitorGPU.psutil.virtual_memory = lambda: FakeMemory()

CPU_PERCENT = 44.0
GPU_PERCENT = 52.0
VRAM_USED_GB = 6.2
VRAM_TOTAL_GB = 8.0
PING_MS = 12.4


def series(length, amplitude, phase, end):
    """Série que termina exatamente em ``end``, para barra e texto baterem."""
    values = []
    for index in range(length):
        weight = index / (length - 1)
        value = end + amplitude * math.sin(index / 6.5 + phase) * (1 - weight)
        values.append(max(3.0, min(97.0, value)))
    return values


DEMO_BARS = {
    "CPU": (series(60, 22, 0.0, CPU_PERCENT), f"{CPU_PERCENT:.0f}% · 57°C"),
    "RAM": (series(60, 6, 1.2, FakeMemory.percent), "11.8/32G"),
    "GPU": (series(60, 34, 2.0, GPU_PERCENT), f"{GPU_PERCENT:.0f}% | 61°C"),
    "VRAM": (
        series(60, 8, 0.6, VRAM_USED_GB / VRAM_TOTAL_GB * 100),
        f"{VRAM_USED_GB:.1f}/{VRAM_TOTAL_GB:.0f}G",
    ),
    "REDE": (series(60, 12, 0.4, 66.0), "↓5,2M/s ↑1,4M/s"),
    "PING": (series(60, 4, 1.7, 6.2), "Conectado · 12 ms"),
}


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def window_rect(hwnd):
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def print_window(hwnd):
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    _, _, width, height = window_rect(hwnd)
    window_dc = user32.GetWindowDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    gdi32.SelectObject(mem_dc, bitmap)

    if not user32.PrintWindow(hwnd, mem_dc, 2):  # PW_RENDERFULLCONTENT
        user32.PrintWindow(hwnd, mem_dc, 0)

    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0

    buffer = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer, ctypes.byref(info), 0)
    image = Image.frombuffer("RGB", (width, height), buffer, "raw", "BGRX", 0, 1)

    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, window_dc)
    return image


def looks_blank(image):
    colors = image.convert("RGB").getcolors(maxcolors=20000)
    return colors is None or max(max(rgb) for _, rgb in colors) < 40


def capture(app, hwnd):
    """Captura a janela com fundo opaco, caindo para ImageGrab se sair vazia."""
    app.root.attributes("-alpha", 1.0)
    exstyle = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, exstyle & ~WS_EX_LAYERED)
    app.root.update()
    time.sleep(0.15)
    app.root.update()

    image = print_window(hwnd)
    if looks_blank(image):
        left, top, width, height = window_rect(hwnd)
        image = ImageGrab.grab(bbox=(left, top, left + width, top + height), all_screens=True)
    if looks_blank(image):
        raise SystemExit("captura saiu em branco")

    return image.resize((image.width * SCALE, image.height * SCALE), Image.LANCZOS)


def apply_demo_data(app):
    """Preenche histórico e rótulos das métricas e dos discos.

    Usa ``update_bar`` de propósito: o mesmo caminho do app real, então a
    barra, o texto e o sparkline ficam coerentes entre si.
    """
    app.cpu_temp = 57.0
    app.gpu_usage = GPU_PERCENT
    app.gpu_temp = 61.0
    app.vram_used_gb = VRAM_USED_GB
    app.vram_total_gb = VRAM_TOTAL_GB
    app.internet_ms = PING_MS
    app.internet_checked = True

    for key, (values, text) in DEMO_BARS.items():
        row = app.rows.get(key)
        if row is None:
            continue
        row["history"].clear()
        for value in values[:-1]:
            row["history"].append(value)
        app.update_bar(key, values[-1], text)

    total = system_info.format_size(FakeUsage(0).total)
    for mountpoint, percent in DISK_PERCENT.items():
        key = f"DISK:{mountpoint}"
        if key not in app.rows:
            continue
        app.update_bar(key, percent, f"{percent:.0f}% · {total}")


def load_label_font(size=26):
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def contact_sheet(images, labels, columns=3, padding=20, label_height=40):
    """Monta uma grade com os temas, alinhados pelo topo."""
    cell_width = max(image.width for image in images) + padding
    cell_height = max(image.height for image in images) + padding + label_height
    rows = (len(images) + columns - 1) // columns

    sheet = Image.new(
        "RGB",
        (cell_width * columns + padding, cell_height * rows + padding),
        "#0b0b0e",
    )
    draw = ImageDraw.Draw(sheet)
    font = load_label_font()

    for index, (image, label) in enumerate(zip(images, labels)):
        column = index % columns
        row = index // columns
        x = padding + column * cell_width
        y = padding + row * cell_height
        draw.text((x, y), label, fill="#d4d4d8", font=font)
        sheet.paste(image, (x, y + label_height))

    return sheet


def main():
    app = monitorGPU.SystemMonitorOverlay(theme_key=themes.DEFAULT_THEME)
    app.root.update()
    app.window_pos = CAPTURE_ORIGIN
    app.resize_window()
    app.root.update()

    hwnd = app.root.winfo_id()
    hwnd = ctypes.windll.user32.GetAncestor(hwnd, GA_ROOT) or hwnd

    themes_dir = os.path.join(ROOT, "docs", "themes")
    os.makedirs(themes_dir, exist_ok=True)

    captured = []
    for key in themes.keys():
        app.set_theme(key)
        app.root.update()
        app.window_pos = CAPTURE_ORIGIN
        app.resize_window()
        app.root.update()
        apply_demo_data(app)
        app.root.update_idletasks()
        app.root.update()

        image = capture(app, hwnd)
        path = os.path.join(themes_dir, f"{key}.png")
        image.save(path)
        captured.append((key, image))
        print(f"{themes.get(key).label}: {image.width}x{image.height} -> {path}")

    overview = contact_sheet(
        [image for _key, image in captured],
        [themes.get(key).label for key, _image in captured],
    )
    overview_path = os.path.join(themes_dir, "overview.png")
    overview.save(overview_path)
    print(f"folha de contato: {overview.width}x{overview.height} -> {overview_path}")

    # Screenshot do topo do README: tema padrão.
    default_image = next(image for key, image in captured if key == themes.DEFAULT_THEME)
    default_path = os.path.join(ROOT, "docs", "screenshot.png")
    default_image.save(default_path)
    print(f"screenshot do README: {default_image.width}x{default_image.height} -> {default_path}")

    app.quit_app()


if __name__ == "__main__":
    main()
