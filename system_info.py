"""Funções auxiliares do overlay, sem Tkinter e sem estado global.

Tudo aqui é testável fora do Windows: as sondagens que dependem do sistema
(recebem ``psutil``, leem o registro ou chamam PowerShell) são isoladas e
devolvem ``None`` quando não conseguem medir, em vez de inventar valores.
"""

import re
import subprocess
import sys

MIN_VISIBLE = 40
_BYTES_PER_GIB = 1024 ** 3


# --- discos ---------------------------------------------------------------


def display_label(mountpoint):
    """Rótulo curto para uma unidade: ``C:\\`` -> ``C:``."""
    return mountpoint.rstrip("\\/") or mountpoint


def format_size(size_bytes):
    """Tamanho legível em GB/TB: ``512110190592`` -> ``"477 GB"``."""
    try:
        value = float(size_bytes)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""

    gib = value / _BYTES_PER_GIB
    if gib >= 1024:
        tib = gib / 1024
        return f"{tib:.1f} TB" if tib < 10 else f"{tib:.0f} TB"
    if gib >= 100:
        return f"{gib:.0f} GB"
    return f"{gib:.1f} GB"


def local_disks(partitions, usage_ok):
    """Monta ``{mountpoint: rótulo}`` a partir de ``psutil.disk_partitions()``.

    ``usage_ok`` recebe o mountpoint e devolve ``True`` quando a unidade pode
    ser lida; unidades de CD-ROM, sem sistema de arquivos ou inacessíveis
    (pendrive removido no meio do scan) ficam de fora.
    """
    disks = {}

    for part in partitions:
        mountpoint = getattr(part, "mountpoint", "") or ""
        if not mountpoint:
            continue

        opts = (getattr(part, "opts", "") or "").lower()
        fstype = getattr(part, "fstype", "") or ""
        if "cdrom" in opts or not fstype:
            continue

        try:
            readable = bool(usage_ok(mountpoint))
        except Exception:
            readable = False
        if not readable:
            continue

        disks[mountpoint] = display_label(mountpoint)

    return disks


# --- janela ---------------------------------------------------------------


def clamp_position(x, y, width, height, bounds):
    """Mantém a janela dentro do desktop virtual.

    ``bounds`` é ``(left, top, right, bottom)``; em multi-monitor ``left`` e
    ``top`` podem ser negativos. Garante que pelo menos ``MIN_VISIBLE`` pixels
    da janela continuem clicáveis em cada eixo — sem isso, desconectar um
    monitor secundário deixa o overlay fora da tela, e como ele não tem barra
    de título não há como trazê-lo de volta.
    """
    left, top, right, bottom = bounds
    if right <= left or bottom <= top:
        return (x, y)

    min_x = left - width + MIN_VISIBLE
    max_x = max(min_x, right - MIN_VISIBLE)
    x = max(min_x, min(max_x, x))

    min_y = top
    max_y = max(min_y, bottom - MIN_VISIBLE)
    y = max(min_y, min(max_y, y))

    return (int(x), int(y))


def default_position(width, bounds, margin=20):
    """Canto superior direito da área disponível."""
    left, top, right, _bottom = bounds
    return (int(right - width - margin), int(top + margin))


# --- versões --------------------------------------------------------------


def parse_version(text):
    """``"v1.0.10"`` -> ``(1, 0, 10)``; partes não numéricas são ignoradas."""
    if not text:
        return ()
    numbers = re.findall(r"\d+", str(text))
    if not numbers:
        return ()
    return tuple(int(number) for number in numbers)


def is_newer(candidate, current):
    """``True`` quando ``candidate`` é uma versão mais recente que ``current``."""
    candidate_parts = parse_version(candidate)
    current_parts = parse_version(current)
    if not candidate_parts or not current_parts:
        return False

    size = max(len(candidate_parts), len(current_parts))
    candidate_parts = candidate_parts + (0,) * (size - len(candidate_parts))
    current_parts = current_parts + (0,) * (size - len(current_parts))

    return candidate_parts > current_parts


def tag_version(tag):
    """``"v1.0.3"`` -> ``"1.0.3"``."""
    return str(tag).strip().lstrip("vV")


# --- memória de vídeo -----------------------------------------------------


def gib_from_bytes(value):
    if not value or value <= 0:
        return None
    return value / _BYTES_PER_GIB


def vram_gb_from_registry(output):
    """Lê o ``qwMemorySize`` devolvido pelo PowerShell.

    ``Win32_VideoController.AdapterRAM`` é um inteiro de 32 bits e satura
    acima de 4 GiB; o ``qwMemorySize`` do registro é 64 bits e informa o total
    real de placas AMD/Intel. Devolve ``None`` quando o valor não é confiável.
    """
    if not output:
        return None

    match = re.search(r"(\d+)", str(output))
    if not match:
        return None

    return gib_from_bytes(int(match.group(1)))


# --- sondagens específicas do Windows -------------------------------------


def _no_window():
    if sys.platform == "win32":
        return subprocess.CREATE_NO_WINDOW
    return 0


def _powershell(script, timeout=8):
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=_no_window(),
        timeout=timeout,
    )
    return completed.stdout.decode(errors="ignore").strip()


def read_gpu_memory_gb():
    """Total de VRAM via registro (funciona sem NVML, inclusive AMD/Intel)."""
    if sys.platform != "win32":
        return None

    script = (
        "Get-CimInstance Win32_VideoController | "
        "ForEach-Object { "
        "$k = Get-ItemProperty -Path \"HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Video\\$($_.PNPDeviceID)\\0000\" "
        "-ErrorAction SilentlyContinue; "
        "if ($k.HardwareInformation.qwMemorySize) { $k.HardwareInformation.qwMemorySize } } | "
        "Sort-Object -Descending | Select-Object -First 1"
    )
    try:
        return vram_gb_from_registry(_powershell(script))
    except Exception:
        return None


def read_cpu_temperature():
    """Temperatura da CPU via LibreHardwareMonitor/OpenHardwareMonitor.

    Sem um desses drivers não há como ler sensores no Windows; devolve
    ``None`` e o app segue mostrando apenas o uso.
    """
    if sys.platform != "win32":
        return None

    for namespace in ("LibreHardwareMonitor", "OpenHardwareMonitor"):
        script = (
            f"(Get-CimInstance -Namespace root/{namespace} -ClassName Sensor "
            "-ErrorAction Stop | Where-Object { $_.SensorType -eq 'Temperature' -and "
            "$_.Name -match 'CPU|Core|Package' } | "
            "Measure-Object -Property Value -Maximum).Maximum"
        )
        try:
            output = _powershell(script, timeout=6)
        except Exception:
            continue
        try:
            value = float(output.replace(",", "."))
        except ValueError:
            continue
        if value > 0:
            return value

    return None


def virtual_screen_bounds(fallback_width=1920, fallback_height=1080):
    """``(left, top, right, bottom)`` do desktop virtual (soma dos monitores)."""
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            left = user32.GetSystemMetrics(76)   # SM_XVIRTUALSCREEN
            top = user32.GetSystemMetrics(77)    # SM_YVIRTUALSCREEN
            width = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
            height = user32.GetSystemMetrics(79) # SM_CYVIRTUALSCREEN
            if width > 0 and height > 0:
                return (left, top, left + width, top + height)
        except Exception:
            pass

    return (0, 0, fallback_width, fallback_height)


def is_installed_build(frozen=None):
    """``True`` quando rodando a partir do executável gerado pelo PyInstaller."""
    if frozen is None:
        frozen = getattr(sys, "frozen", False)
    return bool(frozen)
