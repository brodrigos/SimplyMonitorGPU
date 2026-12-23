"""Funções auxiliares do overlay, sem Tkinter e sem estado global.

Tudo aqui é testável fora do Windows: as sondagens que dependem do sistema
(recebem ``psutil``, leem o registro, o sysfs ou chamam PowerShell/nvidia-smi)
são isoladas e devolvem ``None`` quando não conseguem medir, em vez de inventar
valores. No Linux os sensores vêm do sysfs (amdgpu) e do ``psutil``.
"""

import glob
import os
import re
import socket
import subprocess
import sys
import time

MIN_VISIBLE = 40
_BYTES_PER_GIB = 1024 ** 3

# Sistemas de arquivos que não são uma unidade do usuário no Linux.
PSEUDO_FSTYPES = frozenset({
    "autofs", "cgroup", "cgroup2", "configfs", "debugfs", "devpts",
    "devtmpfs", "efivarfs", "fusectl", "hugetlbfs", "iso9660", "mqueue",
    "overlay", "proc", "pstore", "ramfs", "securityfs", "squashfs",
    "sysfs", "tmpfs", "tracefs", "udf",
})
# Montagens que aparecem no Linux mas não interessam ao overlay.
HIDDEN_MOUNTS = (
    "/snap/",
    "/var/lib/snapd/",
    "/var/lib/docker/",
    "/var/lib/containers/",
    "/boot/efi",
    "/efi",
)
# Caminhos do amdgpu (``card0``, ``card1``, …).
DRM_CARD = "/sys/class/drm/card[0-9]*/device"


# --- discos ---------------------------------------------------------------


def display_label(mountpoint):
    """Rótulo curto para uma unidade: ``C:\\`` -> ``C:``, ``/home`` -> ``home``."""
    text = (mountpoint or "").strip()
    if not text:
        return ""
    if text.startswith("/"):
        # Linux: a raiz fica "/"; as demais montagens usam o último diretório.
        return os.path.basename(text.rstrip("/")) or "/"
    return text.rstrip("\\/") or text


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
    (pendrive removido no meio do scan) ficam de fora. No Linux também saem os
    sistemas de arquivos virtuais (squashfs de snap, tmpfs, containers), a
    partição EFI e as montagens repetidas do mesmo dispositivo (subvolumes
    btrfs), que apareceriam como discos idênticos.
    """
    disks = {}
    devices = set()

    for part in partitions:
        mountpoint = getattr(part, "mountpoint", "") or ""
        if not mountpoint:
            continue

        opts = (getattr(part, "opts", "") or "").lower()
        fstype = (getattr(part, "fstype", "") or "").lower()
        if "cdrom" in opts or not fstype or fstype in PSEUDO_FSTYPES:
            continue
        if any(mountpoint.startswith(prefix) for prefix in HIDDEN_MOUNTS):
            continue

        device = getattr(part, "device", "") or ""
        if device and device in devices:
            continue

        try:
            readable = bool(usage_ok(mountpoint))
        except Exception:
            readable = False
        if not readable:
            continue

        if device:
            devices.add(device)
        disks[mountpoint] = display_label(mountpoint)

    return disks


# --- rede e internet ------------------------------------------------------

# Destinos da checagem de internet: IPs públicos, sem depender de DNS.
INTERNET_TARGETS = (("1.1.1.1", 443), ("8.8.8.8", 53), ("9.9.9.9", 443))
INTERNET_TIMEOUT_S = 1.5
_RATE_UNITS = ("B/s", "K/s", "M/s", "G/s")


def is_loopback(name):
    """``True`` para interfaces de loopback (``lo``, ``lo0``, Loopback…)."""
    lower = str(name or "").strip().lower()
    return lower in ("lo", "lo0") or lower.startswith("loopback")


def network_totals(pernic):
    """Soma ``(bytes_recebidos, bytes_enviados)`` das interfaces, sem loopback.

    O tráfego local (``lo``) não é internet e inflaria a velocidade mostrada.
    """
    received = sent = 0
    for name, counters in (pernic or {}).items():
        if is_loopback(name):
            continue
        try:
            received += max(0, int(getattr(counters, "bytes_recv", 0) or 0))
            sent += max(0, int(getattr(counters, "bytes_sent", 0) or 0))
        except (TypeError, ValueError):
            continue
    return received, sent


def network_rates(previous, received, sent, now):
    """Taxas ``(download, upload)`` em bytes/s desde a amostra anterior.

    ``previous`` é ``(instante, bytes_recebidos, bytes_enviados)`` ou ``None``.
    Contador que diminui (interface reiniciada) vira taxa zero em vez de
    negativo, e o primeiro tick ainda não tem taxa.
    """
    if not previous:
        return (0.0, 0.0)
    last_time, last_received, last_sent = previous
    elapsed = now - last_time
    if elapsed <= 0:
        return (0.0, 0.0)
    return (
        max(0, received - last_received) / elapsed,
        max(0, sent - last_sent) / elapsed,
    )


def format_rate(bytes_per_second):
    """Taxa compacta para o overlay: ``1.5 MiB/s`` -> ``"1,5M/s"``."""
    try:
        value = float(bytes_per_second)
    except (TypeError, ValueError):
        return "0B/s"
    if value != value or value <= 0:  # NaN ou zero
        return "0B/s"
    unit = 0
    while value >= 1024 and unit < len(_RATE_UNITS) - 1:
        value /= 1024.0
        unit += 1
    if unit == 0 or value >= 9.95:
        text = f"{value:.0f}"
    else:
        text = f"{value:.1f}".replace(".", ",")
    return f"{text}{_RATE_UNITS[unit]}"


def format_network_speed(down, up):
    """Texto da linha REDE: ``"↓1,2M/s ↑0,3M/s"``."""
    return f"↓{format_rate(down)} ↑{format_rate(up)}"


def tcp_latency_ms(connect, targets=INTERNET_TARGETS, timeout=INTERNET_TIMEOUT_S, timer=None):
    """Latência em ms da primeira conexão TCP bem-sucedida, ou ``None``.

    ``connect`` recebe ``(endereço, timeout)`` e devolve algo com ``close()``
    (como ``socket.create_connection``); ``timer`` permite testar sem rede.
    """
    timer = timer or time.perf_counter
    for host, port in targets:
        start = timer()
        try:
            handle = connect((host, port), timeout)
        except Exception:
            continue
        elapsed_ms = (timer() - start) * 1000.0
        try:
            if handle is not None:
                handle.close()
        except Exception:
            pass
        return max(0.0, elapsed_ms)
    return None


def measure_internet_latency(timeout=INTERNET_TIMEOUT_S):
    """Testa a internet com uma conexão TCP curta a um IP público."""
    return tcp_latency_ms(socket.create_connection, timeout=timeout)


def format_latency(ms):
    """Texto da linha PING: ``"Conectado · 12 ms"`` ou ``"Sem internet"``."""
    if ms is None:
        return "Sem internet"
    try:
        value = float(ms)
    except (TypeError, ValueError):
        return "Sem internet"
    if value < 1:
        return "Conectado · <1 ms"
    return f"Conectado · {value:.0f} ms"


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


def percent_value(text):
    """``"42"`` -> ``42.0``; devolve ``None`` fora de 0-100."""
    match = re.search(r"\d+(?:[.,]\d+)?", str(text or ""))
    if not match:
        return None
    value = float(match.group(0).replace(",", "."))
    if 0.0 <= value <= 100.0:
        return value
    return None


def celsius_from_millidegrees(text):
    """``"45000"`` -> ``45.0``; ``None`` quando o sensor lê 0 ou lixo."""
    match = re.search(r"-?\d+(?:\.\d+)?", str(text or ""))
    if not match:
        return None
    value = float(match.group(0)) / 1000.0
    return value if value > 0 else None


def vram_gb_from_bytes_text(text):
    """VRAM a partir do ``mem_info_vram_total`` do amdgpu (bytes)."""
    match = re.search(r"\d+", str(text or ""))
    if not match:
        return None
    return gib_from_bytes(int(match.group(0)))


def vram_gb_from_mib(text):
    """VRAM a partir do ``nvidia-smi --query-gpu=memory.total`` (MiB)."""
    match = re.search(r"\d+(?:\.\d+)?", str(text or ""))
    if not match:
        return None
    return gib_from_bytes(int(float(match.group(0)) * 1024 * 1024))


def pick_font(families, preferred=("Segoe UI", "Noto Sans", "DejaVu Sans", "Cantarell", "Liberation Sans", "Ubuntu")):
    """Primeira fonte da lista instalada no sistema.

    ``FONT`` fixo no Windows não existe em todas as distros; o Tk aceita o
    nome mesmo sem a fonte e cai num padrão feio, então escolhemos pelo
    ``tkinter.font.families()``.
    """
    available = {str(name).strip() for name in families or ()}
    for name in preferred:
        if name in available:
            return name
    return "TkDefaultFont"


def _read_text(paths):
    """Primeira leitura não vazia entre ``paths`` (``""`` se nenhuma abrir)."""
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read().strip()
        except OSError:
            continue
        if text:
            return text
    return ""


def read_gpu_usage_percent(paths=None):
    """Uso da GPU no Linux pelo ``gpu_busy_percent`` do amdgpu."""
    if sys.platform != "linux":
        return None
    if paths is None:
        paths = sorted(glob.glob(os.path.join(DRM_CARD, "gpu_busy_percent")))
    values = [percent_value(_read_text([path])) for path in paths]
    values = [value for value in values if value is not None]
    return max(values) if values else None


def read_gpu_temperature(paths=None):
    """Temperatura da GPU no Linux pelo hwmon do amdgpu (mili-graus)."""
    if sys.platform != "linux":
        return None
    if paths is None:
        paths = sorted(
            glob.glob(os.path.join(DRM_CARD, "hwmon", "hwmon[0-9]*", "temp1_input"))
        )
    values = [celsius_from_millidegrees(_read_text([path])) for path in paths]
    values = [value for value in values if value is not None]
    return max(values) if values else None


def linux_gpu_memory_gb(paths=None, smi_output=None):
    """VRAM total no Linux: sysfs do amdgpu ou ``nvidia-smi``."""
    if paths is None:
        paths = sorted(glob.glob(os.path.join(DRM_CARD, "mem_info_vram_total")))
    for path in paths:
        total = vram_gb_from_bytes_text(_read_text([path]))
        if total:
            return total
    if smi_output is None:
        smi_output = _run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"])
    return vram_gb_from_mib(smi_output)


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


def _run(command, timeout=6):
    """Roda um comando curto e devolve a saída (``""`` em qualquer erro)."""
    try:
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=_no_window(),
            timeout=timeout,
        )
    except Exception:
        return ""
    return completed.stdout.decode(errors="ignore").strip()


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
    """Total de VRAM sem NVML: registro (Windows) ou sysfs/nvidia-smi (Linux)."""
    if sys.platform == "linux":
        return linux_gpu_memory_gb()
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


CPU_SENSOR_HINTS = (
    "coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal",
    "soc_thermal", "acpitz",
)


def pick_cpu_temperature(sensors):
    """Maior leitura entre os sensores da CPU (``psutil.sensors_temperatures()``)."""
    preferred, others = [], []
    for name, entries in (sensors or {}).items():
        target = preferred if any(
            hint in (name or "").lower() for hint in CPU_SENSOR_HINTS
        ) else others
        for entry in entries or ():
            try:
                value = float(getattr(entry, "current", None))
            except (TypeError, ValueError):
                continue
            if value > 0:
                target.append(value)
    values = preferred or others
    return max(values) if values else None


def read_cpu_temperature():
    """Temperatura da CPU.

    No Windows exige LibreHardwareMonitor/OpenHardwareMonitor. No Linux vem do
    ``psutil.sensors_temperatures()`` (coretemp/k10temp/zenpower). Sem sensor
    devolve ``None`` e o app segue mostrando apenas o uso.
    """
    if sys.platform == "linux":
        try:
            import psutil

            return pick_cpu_temperature(psutil.sensors_temperatures())
        except Exception:
            return None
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


# --- bibliotecas X do Tk ------------------------------------------------

# O executável Linux é um arquivo só, mas o Tk é um cliente X11 e abre
# libxcb/libX11 em tempo de execução. Nome da biblioteca -> pacote pacman.
X_LIBRARY_PACKAGES = {
    "libxcb": "libxcb",
    "libx11": "libx11",
    "libxext": "libxext",
    "libxrender": "libxrender",
    "libxft": "libxft",
    "libxss": "libxss",
    "libxau": "libxau",
    "libxdmcp": "libxdmcp",
    "libtcl": "tcl",
    "libtk": "tk",
}
# Cobre o caso em que falta mais de uma biblioteca.
X_LIBRARIES_COMMAND = "sudo pacman -S tk libxcb libx11 libxext libxrender libxft libxss"


def missing_x_libraries(error):
    """Pacotes pacman das bibliotecas citadas no erro do ``import tkinter``.

    ``libxcb.so.1: cannot open shared object file`` -> ``["libxcb"]``. Devolve
    lista vazia quando o erro não cita uma biblioteca conhecida.
    """
    packages = []
    for name in re.findall(r"lib\w+\.so(?:\.\d+)*", str(error)):
        package = X_LIBRARY_PACKAGES.get(name.split(".")[0].lower())
        if package and package not in packages:
            packages.append(package)
    return packages


def missing_x_libraries_message(error, binary, app_name, app_version):
    """Aviso para o terminal quando o Tk não carrega por falta de lib do sistema."""
    packages = missing_x_libraries(error)
    lines = [f"{app_name} {app_version}", ""]
    if packages:
        lines.append(
            "A janela não abriu: falta a biblioteca do sistema "
            + ", ".join(packages)
            + "."
        )
        lines.append("")
        lines.append("Instale no CachyOS, EndeavourOS ou Arch:")
        lines.append(f"    sudo pacman -S {' '.join(packages)}")
    elif "tkinter" in str(error):
        lines.append("A janela não abriu: o Tk do Python não está instalado.")
        lines.append("")
        lines.append("Instale no CachyOS, EndeavourOS ou Arch:")
        lines.append("    sudo pacman -S tk")
    else:
        lines.append("A janela não abriu: o Tk não achou as bibliotecas X do sistema.")
        lines.append("")
        lines.append("Instale no CachyOS, EndeavourOS ou Arch:")
        lines.append(f"    {X_LIBRARIES_COMMAND}")
    lines += [
        "",
        "Para resolver tudo de uma vez:",
        f"    {X_LIBRARIES_COMMAND}",
        "",
        "Para ver o que falta na sua instalação:",
        f'    ldd "{binary}" | grep "not found"',
        "",
        "No Wayland o app também precisa do XWayland:  sudo pacman -S xorg-xwayland",
        f"Detalhe: {error}",
    ]
    return "\n".join(lines)
