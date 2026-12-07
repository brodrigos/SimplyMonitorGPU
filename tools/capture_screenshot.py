"""Captura um screenshot real da janela do app (executa no Windows/CI)."""

import ctypes
import os
import sys
import time
from ctypes import wintypes

from PIL import Image, ImageGrab

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import monitorGPU

monitorGPU.SystemMonitorOverlay.get_total_vram_gb = lambda self: 8.0

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
GA_ROOT = 2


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


def main():
    app = monitorGPU.SystemMonitorOverlay()

    # Deixa a janela opaca e sem estilo layered para a captura funcionar.
    app.root.attributes("-alpha", 1.0)
    app.window_pos = (80, 80)
    app.resize_window()

    hwnd = app.root.winfo_id()
    hwnd = ctypes.windll.user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    exstyle = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, exstyle & ~WS_EX_LAYERED)
    app.root.update()

    # Roda ~2 s de eventos para as métricas saírem do estado inicial.
    for _ in range(40):
        app.root.update()
        time.sleep(0.05)

    image = print_window(hwnd)
    if looks_blank(image):
        left, top, width, height = window_rect(hwnd)
        image = ImageGrab.grab(bbox=(left, top, left + width, top + height), all_screens=True)

    if looks_blank(image):
        raise SystemExit("captura saiu em branco")

    # 2x para ficar legível no README.
    image = image.resize((image.width * 2, image.height * 2), Image.LANCZOS)

    out = os.path.join(ROOT, "docs", "screenshot.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    image.save(out)
    app.quit_app()
    print(f"screenshot salvo em {out} ({image.width}x{image.height})")


if __name__ == "__main__":
    main()
