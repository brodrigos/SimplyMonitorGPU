"""SimplyMonitorGPU - overlay flutuante de CPU, RAM, GPU, VRAM, rede e discos."""

import ctypes
import os
import sys
import tempfile
import threading
import time
import webbrowser
from collections import deque

import psutil

import settings
import system_info
import themes
import updater
import version


def _missing_tk_message(error):
    """Aviso com a biblioteca que falta e o comando pacman (ver system_info)."""
    return system_info.missing_x_libraries_message(
        error,
        sys.executable or (sys.argv[0] if sys.argv else "monitorGPU"),
        version.APP_NAME,
        version.__version__,
    )


def _wants_version(argv):
    """``True`` quando ``--version``/``-V`` foi pedido (não precisa de Tk)."""
    if "--version" in argv or "-V" in argv:
        print(f"{version.APP_NAME} {version.__version__}")
        return True
    return False


# Antes do Tk: a versão do binário tem de responder mesmo sem as bibliotecas X.
if _wants_version(sys.argv[1:]):
    raise SystemExit(0)

try:
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import messagebox, ttk
except ImportError as error:
    # O Tk carrega libxcb/libX11 do sistema: sem elas o import falha antes da
    # janela existir, então o aviso vai para o terminal em vez de um diálogo.
    try:
        print(_missing_tk_message(error), file=sys.stderr)
    except Exception:
        pass
    raise SystemExit(1) from None

# Segoe UI não existe no Linux; _configure_scale escolhe a melhor instalada.
FONT = "Segoe UI" if sys.platform == "win32" else "TkDefaultFont"
DISK_RESCAN_MS = 5000
UPDATE_INTERVAL_MS = 1000
AUTO_UPDATE_CHECK_MS = 3000
HISTORY_LEN = 60
CPU_TEMP_INTERVAL_S = 15
INTERNET_POLL_S = 5
NET_FULL_SCALE_BPS = 10 * 1024 * 1024  # barra cheia em 10 MB/s
PING_FULL_SCALE_MS = 200.0  # barra cheia em 200 ms
MUTEX_NAME = "Local\\SimplyMonitorGPU-single-instance"

BASE_METRICS = [(key, key) for key in themes.METRIC_KEYS]

# Inicialização segura da NVML da NVIDIA
NVML_AVAILABLE = False
NVML_HANDLE = None
_MUTEX_HANDLE = None
_LOCK_HANDLE = None


def asset_path(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


try:
    import pynvml

    pynvml.nvmlInit()
    NVML_HANDLE = pynvml.nvmlDeviceGetHandleByIndex(0)
    NVML_AVAILABLE = True
except Exception:
    NVML_AVAILABLE = False


def enable_dpi_awareness():
    """Declara consciência de DPI antes de criar o Tk.

    Sem isso o Windows estica a janela em telas com 125%/150% de escala e o
    texto do overlay sai borrado.
    """
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDpiAware(); return
    except Exception:
        pass


def single_instance_guard():
    """``False`` quando o app já está aberto em outra instância.

    Windows usa um mutex nomeado; no Linux um ``flock`` num arquivo do
    diretório temporário, que o sistema libera sozinho quando o processo morre.
    """
    global _MUTEX_HANDLE, _LOCK_HANDLE
    if sys.platform == "win32":
        try:
            kernel32 = ctypes.windll.kernel32
            _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, MUTEX_NAME)
            if not _MUTEX_HANDLE:
                return True
            if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
                return False
        except Exception:
            return True
        return True

    try:
        import fcntl
    except ImportError:
        return True

    path = os.path.join(tempfile.gettempdir(), f"{version.APP_NAME}-{os.getuid()}.lock")
    handle = None
    try:
        handle = open(path, "a+", encoding="utf-8")
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        if handle is not None:
            handle.close()
        return False
    _LOCK_HANDLE = handle
    return True


def _message_box(text, title, flags=0x40):
    """Aviso de instância única: MessageBox no Windows, Tk nas demais."""
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(None, text, title, flags)
            return
        except Exception:
            pass
    try:
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(title, text, parent=root)
        root.destroy()
        return
    except Exception:
        pass
    print(f"{title}: {text}")


class SystemMonitorOverlay:
    def __init__(self, config_path=None, theme_key=None, enable_tray=False):
        enable_dpi_awareness()

        self.config_path = config_path
        self.config = settings.load(config_path)
        self.theme = themes.get(theme_key or self.config.get("theme"))
        self.running = True
        self.cpu_temp = None
        self.gpu_usage = 0.0
        self.gpu_temp = 0.0
        self.vram_used_gb = 0.0
        self.net_down = 0.0
        self.net_up = 0.0
        self._net_last = None
        self.internet_ms = None
        self.internet_checked = False
        self.tray = None
        self._updating = False
        self._progress_window = None
        self._progress_bar = None
        self._progress_label = None

        self.root = tk.Tk()
        self.font_family = FONT
        self._configure_scale()
        self.width = self.px(self.theme.width)
        self.window_pos = system_info.default_position(
            self.width, self._screen_bounds()
        )
        self.theme_var = tk.StringVar(master=self.root, value=self.theme.key)

        # 0.0 = total desconhecido: a VRAM aparece só como "X.X GB".
        self.vram_total_gb = 0.0

        self.disks = {}
        self.rows = {}

        self._setup_window()
        self.setup_ui()
        self.restore_position()

        if enable_tray:
            self.tray = self.start_tray()
        self.build_menu()

        if NVML_AVAILABLE:
            self.vram_total_gb = self._nvml_total_vram_gb()
            threading.Thread(target=self.poll_nvidia, daemon=True, name="nvml").start()
        else:
            if sys.platform != "win32":
                # AMD/Intel no Linux: uso e temperatura vêm do sysfs.
                threading.Thread(target=self.poll_gpu, daemon=True, name="gpu-sysfs").start()
            # A sondagem sem NVML chama o PowerShell (Windows) ou o nvidia-smi:
            # não bloqueia a abertura.
            threading.Thread(target=self.poll_vram_total, daemon=True, name="vram").start()
        threading.Thread(target=self.poll_cpu_temp, daemon=True, name="cpu-temp").start()
        threading.Thread(target=self.poll_internet, daemon=True, name="internet").start()

        self.update_ui()
        self.root.after(DISK_RESCAN_MS, self.rescan_disks)
        self.root.after(AUTO_UPDATE_CHECK_MS, self.auto_check_update)

    # --- janela -----------------------------------------------------------

    def _configure_scale(self):
        try:
            dpi = self.root.winfo_fpixels("1i")
        except tk.TclError:
            dpi = 96.0
        self.ui_scale = max(1.0, dpi / 96.0)
        try:
            self.root.tk.call("tk", "scaling", dpi / 72.0)
        except tk.TclError:
            pass
        try:
            self.font_family = system_info.pick_font(tkfont.families(self.root))
        except tk.TclError:
            self.font_family = FONT

    def px(self, value):
        return max(1, int(round(value * self.ui_scale)))

    @property
    def font_size(self):
        return max(6, int(round(self.theme.font_size * self.ui_scale)))

    def _screen_bounds(self):
        return system_info.virtual_screen_bounds(
            self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        )

    def _setup_window(self):
        theme = self.theme
        self.root.title(version.APP_NAME)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", theme.alpha)
        except tk.TclError:
            pass
        self.root.configure(bg=theme.bg)
        try:
            if sys.platform == "win32":
                self.root.iconbitmap(asset_path("assets", "icon.ico"))
            else:
                self._icon_image = tk.PhotoImage(file=asset_path("assets", "icon.png"))
                self.root.iconphoto(True, self._icon_image)
        except Exception:
            pass

        # Wayland: o Tk é um cliente X11 e roda via XWayland. ``-topmost`` e o
        # arrasto continuam valendo, mas o compositor pode reposicionar a
        # janela ao trocar de área de trabalho.

        self.root.bind("<Button-1>", self.start_move)
        self.root.bind("<B1-Motion>", self.do_move)
        self.root.bind("<ButtonRelease-1>", self.end_move)

    def restore_position(self):
        """Retoma a última posição, sempre dentro dos monitores atuais."""
        x = self.config.get("x")
        y = self.config.get("y")
        if x is None or y is None:
            x, y = system_info.default_position(self.width, self._screen_bounds())
        self.window_pos = system_info.clamp_position(
            x, y, self.width, self.root.winfo_reqheight(), self._screen_bounds()
        )
        self.resize_window()

    def resize_window(self):
        """Ajusta largura/altura ao tema e ao número de discos."""
        self.root.update_idletasks()
        height = max(1, self.root.winfo_reqheight())
        x, y = system_info.clamp_position(
            self.window_pos[0], self.window_pos[1], self.width, height, self._screen_bounds()
        )
        self.window_pos = (x, y)
        self.root.geometry(f"{self.width}x{height}+{x}+{y}")

    def save_state(self):
        settings.save(
            self.config_path,
            theme=self.theme.key,
            x=int(self.window_pos[0]),
            y=int(self.window_pos[1]),
        )

    # --- menu -------------------------------------------------------------

    def build_menu(self):
        theme = self.theme
        options = dict(
            tearoff=0,
            bg=theme.bg_alt,
            fg=theme.text,
            activebackground=theme.border,
            activeforeground=theme.text,
            bd=0,
        )
        self.menu = tk.Menu(self.root, **options)
        self.theme_var.set(theme.key)

        if self.tray is not None:
            self.menu.add_command(label="Ocultar", command=self.hide_window)
            self.menu.add_separator()

        self.theme_menu = tk.Menu(self.menu, **options)
        for key in themes.keys():
            self.theme_menu.add_radiobutton(
                label=themes.get(key).label,
                variable=self.theme_var,
                value=key,
                command=lambda chosen=key: self.set_theme(chosen),
            )
        self.menu.add_cascade(label="Tema", menu=self.theme_menu)
        self.menu.add_separator()
        self.menu.add_command(label="Verificar atualizações", command=self.check_for_update)
        self.menu.add_command(label="Sobre", command=self.about)
        self.menu.add_separator()
        self.menu.add_command(label="Sair", command=self.quit_app)

        self.root.bind("<Button-3>", self.show_menu)

    def show_menu(self, event):
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def set_theme(self, key, persist=True):
        theme = themes.get(key)
        self.theme = theme
        self.theme_var.set(theme.key)

        self.root.configure(bg=theme.bg)
        try:
            self.root.attributes("-alpha", theme.alpha)
        except tk.TclError:
            pass
        self.frame.configure(
            bg=theme.bg,
            highlightbackground=theme.border,
            highlightthickness=self.px(theme.border_width),
            padx=self.px(theme.pad_x),
            pady=self.px(theme.pad_y),
        )
        for menu in (self.menu, self.theme_menu):
            menu.configure(
                bg=theme.bg_alt,
                fg=theme.text,
                activebackground=theme.border,
                activeforeground=theme.text,
            )

        self.width = self.px(theme.width)
        self.populate_rows()
        self.resize_window()
        if persist:
            self.save_state()

    # --- construção da interface -----------------------------------------

    def setup_ui(self):
        theme = self.theme
        self.frame = tk.Frame(
            self.root,
            bg=theme.bg,
            highlightbackground=theme.border,
            highlightthickness=self.px(theme.border_width),
            padx=self.px(theme.pad_x),
            pady=self.px(theme.pad_y),
        )
        self.frame.pack(fill="both", expand=True)
        self.populate_rows()
        self.resize_window()

    def populate_rows(self):
        """(Re)cria as linhas conforme o tema atual."""
        for child in self.frame.winfo_children():
            child.destroy()
        self.rows.clear()
        self.disks.clear()

        for key in themes.METRIC_KEYS:
            if key == themes.INTERNET_KEY:
                self.create_row(key, key, self.theme.level_color(0), levels=True)
            else:
                self.create_row(key, key, self.theme.accent(key))

        for mountpoint, label in self.get_local_disks().items():
            self.add_disk_row(mountpoint, label)

    def create_row(self, key, label, color, sparkline=None, levels=False):
        """Cria uma linha; ``levels`` pinta a barra pela faixa de uso (discos).

        Os discos passam ``sparkline=False``: o mini-histórico é útil para
        métricas instantâneas, não para a ocupação de uma unidade.
        """
        theme = self.theme
        show_spark = theme.sparkline if sparkline is None else sparkline
        row = tk.Frame(self.frame, bg=theme.bg)
        row.pack(fill="x", pady=(0, self.px(theme.row_gap)))

        if theme.show_labels:
            tk.Label(
                row,
                text=label,
                font=(self.font_family, self.font_size, "bold"),
                fg=theme.muted,
                bg=theme.bg,
                width=5,
                anchor="w",
            ).pack(side="left")

        value = tk.Label(
            row,
            text="0%",
            font=(self.font_family, self.font_size, "bold"),
            fg=theme.text,
            bg=theme.bg,
            anchor="e",
        )
        value.pack(side="right")

        bar_height = self.px(theme.bar_height)
        spark_height = self.px(14) if show_spark else 0
        canvas = tk.Canvas(
            row,
            height=bar_height + spark_height,
            bg=theme.bg,
            highlightthickness=0,
            bd=0,
        )
        canvas.pack(side="left", fill="x", expand=True, padx=(self.px(4), self.px(6)))

        track = canvas.create_rectangle(0, 0, 0, 1, fill=theme.bg_alt, width=0)
        bar = canvas.create_rectangle(0, 0, 0, 1, fill=color, width=0)
        spark = None
        if show_spark:
            spark = canvas.create_line(0, 0, 0, 0, fill=color, width=1, smooth=True)

        self.rows[key] = {
            "canvas": canvas,
            "track": track,
            "bar": bar,
            "spark": spark,
            "value": value,
            "bar_height": bar_height,
            "spark_height": spark_height,
            "history": deque(maxlen=HISTORY_LEN),
            "pct": 0.0,
            "color": color,
            "levels": levels,
        }
        canvas.bind("<Configure>", lambda event, row_key=key: self.redraw_row(row_key))

    def add_disk_row(self, mountpoint, label):
        key = f"DISK:{mountpoint}"
        color = self.theme.level_color(0)
        self.create_row(key, label, color, sparkline=False, levels=True)
        self.disks[mountpoint] = {"key": key, "label": label, "color": color}

    def remove_disk_row(self, mountpoint):
        disk = self.disks.pop(mountpoint, None)
        if not disk:
            return
        row = self.rows.pop(disk["key"], None)
        if row:
            row["canvas"].master.destroy()

    def rescan_disks(self):
        """Reconhece unidades conectadas/removidas depois da abertura do app."""
        found = self.get_local_disks()
        changed = False

        for mountpoint in list(self.disks):
            if mountpoint not in found:
                self.remove_disk_row(mountpoint)
                changed = True

        for mountpoint, label in found.items():
            if mountpoint not in self.disks:
                self.add_disk_row(mountpoint, label)
                changed = True

        if changed:
            self.resize_window()

        if self.running:
            self.root.after(DISK_RESCAN_MS, self.rescan_disks)

    # --- métricas ---------------------------------------------------------

    def _nvml_total_vram_gb(self):
        try:
            return pynvml.nvmlDeviceGetMemoryInfo(NVML_HANDLE).total / (1024 ** 3)
        except Exception:
            return 0.0

    def get_total_vram_gb(self):
        """Total de VRAM, ou ``0.0`` quando não há como medir."""
        if NVML_AVAILABLE and NVML_HANDLE:
            total = self._nvml_total_vram_gb()
            if total > 0:
                return total

        total = system_info.read_gpu_memory_gb()
        return total if total else 0.0

    def poll_vram_total(self):
        """Busca o total real de VRAM (AMD/Intel) sem travar a interface."""
        total = system_info.read_gpu_memory_gb()
        if total:
            self.vram_total_gb = total

    def get_local_disks(self):
        """Retorna {mountpoint: rótulo} das unidades locais disponíveis."""
        try:
            partitions = psutil.disk_partitions(all=False)
        except Exception:
            return {}
        return system_info.local_disks(partitions, lambda path: psutil.disk_usage(path))

    def poll_nvidia(self):
        while self.running:
            try:
                util = pynvml.nvmlDeviceGetUtilizationRates(NVML_HANDLE)
                self.gpu_usage = float(util.gpu)

                mem_info = pynvml.nvmlDeviceGetMemoryInfo(NVML_HANDLE)
                self.vram_used_gb = mem_info.used / (1024 ** 3)

                self.gpu_temp = float(
                    pynvml.nvmlDeviceGetTemperature(NVML_HANDLE, pynvml.NVML_TEMPERATURE_GPU)
                )
            except Exception:
                pass
            time.sleep(1)

    def poll_gpu(self):
        """Uso e temperatura da GPU no Linux sem NVML (amdgpu via sysfs)."""
        while self.running:
            usage = system_info.read_gpu_usage_percent()
            if usage is not None:
                self.gpu_usage = usage
            temperature = system_info.read_gpu_temperature()
            if temperature:
                self.gpu_temp = temperature
            time.sleep(1)

    def poll_cpu_temp(self):
        """Temperatura de CPU é opcional: sem sensor, desiste após 3 tentativas."""
        failures = 0
        while self.running:
            value = system_info.read_cpu_temperature()
            if value is None:
                failures += 1
                if failures >= 3:
                    self.cpu_temp = None
                    return
            else:
                failures = 0
                self.cpu_temp = value
            time.sleep(CPU_TEMP_INTERVAL_S)

    def poll_internet(self):
        """Latência até a internet numa thread: offline, pode demorar alguns segundos."""
        while self.running:
            self.internet_ms = system_info.measure_internet_latency()
            self.internet_checked = True
            time.sleep(INTERNET_POLL_S)

    def _update_network_rates(self):
        """Mede download/upload entre dois ticks da interface (sem bloquear)."""
        now = time.monotonic()
        try:
            received, sent = system_info.network_totals(
                psutil.net_io_counters(pernic=True)
            )
        except Exception:
            return self.net_down, self.net_up
        down, up = system_info.network_rates(self._net_last, received, sent, now)
        self._net_last = (now, received, sent)
        self.net_down, self.net_up = down, up
        return down, up

    def _update_internet_row(self):
        key = themes.INTERNET_KEY
        if not self.internet_checked:
            self.update_bar(key, 0, "Verificando...")
        elif self.internet_ms is None:
            # Sem conexão: barra cheia em vermelho, como a pior latência.
            self.update_bar(key, 100.0, system_info.format_latency(None))
        else:
            pct = (self.internet_ms / PING_FULL_SCALE_MS) * 100.0
            self.update_bar(key, pct, system_info.format_latency(self.internet_ms))

    def redraw_row(self, key):
        row = self.rows.get(key)
        if row is None:
            return

        canvas = row["canvas"]
        width = canvas.winfo_width()
        if width <= 1:
            width = self.px(120)
        height = canvas.winfo_height()
        if height <= 1:
            height = row["bar_height"] + row["spark_height"]

        bar_height = row["bar_height"]
        top = height - bar_height
        canvas.coords(row["track"], 0, top, width, height)
        canvas.coords(row["bar"], 0, top, (row["pct"] / 100.0) * width, height)

        if row["spark"] is not None:
            history = list(row["history"])
            if len(history) >= 2:
                bottom = max(2, top - self.px(2))
                usable = max(1, bottom - self.px(1))
                span = max(1, width)
                offset = HISTORY_LEN - len(history)
                points = []
                for index, value in enumerate(history):
                    x = ((offset + index) / (HISTORY_LEN - 1)) * span
                    y = bottom - (max(0.0, min(100.0, value)) / 100.0) * usable
                    points.extend((x, y))
                canvas.coords(row["spark"], *points)
            else:
                canvas.coords(row["spark"], 0, 0, 0, 0)

    def update_bar(self, key, pct, text=None):
        row = self.rows.get(key)
        if row is None:
            return
        pct = max(0.0, min(100.0, pct))
        row["pct"] = pct
        row["history"].append(pct)
        if text is not None:
            row["value"].config(text=text)
        if row["levels"]:
            color = self.theme.level_color(pct)
            if color != row["color"]:
                row["color"] = color
                row["canvas"].itemconfig(row["bar"], fill=color)
        self.redraw_row(key)

    def update_ui(self):
        cpu_pct = psutil.cpu_percent(interval=None)

        ram = psutil.virtual_memory()
        ram_pct = ram.percent
        ram_used_gb = ram.used / (1024 ** 3)
        ram_total_gb = ram.total / (1024 ** 3)

        cpu_text = f"{cpu_pct:.0f}%"
        if self.cpu_temp:
            cpu_text = f"{cpu_text} · {self.cpu_temp:.0f}°C"

        gpu_text = (
            f"{self.gpu_usage:.0f}% | {self.gpu_temp:.0f}°C"
            if self.gpu_temp > 0
            else f"{self.gpu_usage:.0f}%"
        )

        self.update_bar("CPU", cpu_pct, cpu_text)
        self.update_bar("RAM", ram_pct, f"{ram_used_gb:.1f}/{ram_total_gb:.0f}G")
        self.update_bar("GPU", self.gpu_usage, gpu_text)

        if self.vram_total_gb > 0:
            vram_pct = (self.vram_used_gb / self.vram_total_gb) * 100
            self.update_bar("VRAM", vram_pct, f"{self.vram_used_gb:.1f}/{self.vram_total_gb:.0f}G")
        else:
            # Sem total confiável não há porcentagem: mostra só o usado.
            self.update_bar("VRAM", 0, f"{self.vram_used_gb:.1f} GB")

        down, up = self._update_network_rates()
        self.update_bar(
            themes.NETWORK_KEY,
            ((down + up) / NET_FULL_SCALE_BPS) * 100.0,
            system_info.format_network_speed(down, up),
        )
        self._update_internet_row()

        for mountpoint, disk in self.disks.items():
            try:
                usage = psutil.disk_usage(mountpoint)
            except Exception:
                continue
            total = system_info.format_size(usage.total)
            label = f"{usage.percent:.0f}%"
            if total:
                label = f"{label} · {total}"
            self.update_bar(disk["key"], usage.percent, label)

        if self.running:
            self.root.after(UPDATE_INTERVAL_MS, self.update_ui)

    # --- ações ------------------------------------------------------------

    def hide_window(self):
        if self.tray is None:
            return  # sem bandeja não haveria como reabrir
        self.root.withdraw()

    def show_window(self):
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.lift()
        self.resize_window()

    def start_tray(self):
        try:
            import pystray
            from PIL import Image
        except Exception:
            return None

        try:
            image = Image.open(asset_path("assets", "icon.png"))
        except Exception:
            return None

        menu = pystray.Menu(
            pystray.MenuItem("Mostrar", lambda icon, item: self.root.after(0, self.show_window), default=True),
            pystray.MenuItem("Ocultar", lambda icon, item: self.root.after(0, self.hide_window)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Sair", lambda icon, item: self.root.after(0, self.quit_app)),
        )
        try:
            icon = pystray.Icon(
                "SimplyMonitorGPU", image, self._tray_default_title(), menu
            )
            threading.Thread(target=icon.run, daemon=True, name="tray").start()
        except Exception:
            return None
        return icon

    # --- atualização ------------------------------------------------------

    def _ui(self, callback):
        """Agenda ``callback`` na thread do Tk (o worker só usa a rede)."""
        try:
            self.root.after(0, callback)
        except tk.TclError:
            pass

    def auto_check_update(self):
        """Consulta a última release ao abrir, sem incomodar se não houver novidade."""
        if self.running:
            self.check_for_update(silent=True)

    def check_for_update(self, silent=False):
        if self._updating:
            return
        current = version.__version__

        def worker():
            try:
                release = updater.fetch_latest()
                latest = updater.release_version(release)
            except Exception as error:
                if not silent:
                    detail = updater.describe_error(error)
                    self._ui(lambda: messagebox.showinfo(
                        "Verificar atualizações",
                        "Não foi possível consultar o GitHub agora.\n"
                        f"Detalhe: {detail}\n\n"
                        f"Você está na versão {current}.\n"
                        f"Baixe manualmente em {version.REPO_URL}/releases/latest",
                        parent=self.root,
                    ))
                return

            if not system_info.is_newer(latest, current):
                if not silent:
                    self._ui(lambda: messagebox.showinfo(
                        "Verificar atualizações",
                        f"Você está na versão mais recente ({current}).",
                        parent=self.root,
                    ))
                return

            self._ui(lambda: self._prompt_update(release, latest, current))

        threading.Thread(target=worker, daemon=True, name="update-check").start()

    def _prompt_update(self, release, latest, current):
        target = updater.detect_target()
        if target is None:
            if messagebox.askyesno(
                "Verificar atualizações",
                f"Nova versão disponível: {latest}\n"
                f"Você está na {current}.\n\n"
                "Esta cópia roda pelo código-fonte; use git pull ou baixe a release.\n\n"
                "Abrir a página de releases?",
                parent=self.root,
            ):
                webbrowser.open(f"{version.REPO_URL}/releases/latest")
            return

        try:
            plan = updater.plan_update(release, current, target)
        except updater.UpdateError as error:
            messagebox.showinfo("Verificar atualizações", str(error), parent=self.root)
            return
        if plan is None:
            return

        if not messagebox.askyesno(
            "Atualização disponível",
            f"Nova versão {plan['version']} disponível (você está na {current}).\n\n"
            "Baixar e atualizar agora? O app vai reiniciar no fim.",
            parent=self.root,
        ):
            return

        self._updating = True
        threading.Thread(
            target=self._download_update,
            args=(plan, target),
            daemon=True,
            name="update-download",
        ).start()

    def _tray_default_title(self):
        return f"{version.APP_NAME} {version.__version__}"

    def _set_tray_title(self, text):
        if self.tray is None:
            return
        try:
            self.tray.title = text
        except Exception:
            pass

    def _show_download_progress(self, plan_version):
        """Janela pequena com barra de progresso: o download tem ~20 MB."""
        self._close_download_progress()
        theme = self.theme
        window = tk.Toplevel(self.root)
        window.title(f"Atualização {version.APP_NAME}")
        window.resizable(False, False)
        window.configure(bg=theme.bg)
        try:
            window.attributes("-topmost", True)
        except tk.TclError:
            pass
        # Fechar a janela não cancela o download: ignora o botão de fechar.
        window.protocol("WM_DELETE_WINDOW", lambda: None)

        tk.Label(
            window,
            text=f"Baixando a versão {plan_version}...",
            font=(self.font_family, self.font_size + 1, "bold"),
            fg=theme.text,
            bg=theme.bg,
        ).pack(padx=self.px(18), pady=(self.px(14), self.px(6)))

        bar = ttk.Progressbar(
            window, mode="determinate", maximum=100, length=self.px(280)
        )
        bar.pack(padx=self.px(18), pady=self.px(6))

        label = tk.Label(
            window,
            text=updater.progress_text(0, 0),
            font=(self.font_family, self.font_size),
            fg=theme.muted,
            bg=theme.bg,
        )
        label.pack(padx=self.px(18), pady=(0, self.px(14)))

        window.update_idletasks()
        x = max(0, (window.winfo_screenwidth() - window.winfo_reqwidth()) // 2)
        y = max(0, (window.winfo_screenheight() - window.winfo_reqheight()) // 2)
        window.geometry(f"+{x}+{y}")

        self._progress_window = window
        self._progress_bar = bar
        self._progress_label = label
        self._update_download_progress(0, 0)

    def _update_download_progress(self, done, total):
        if self._progress_window is None:
            return
        percent = updater.progress_percent(done, total)
        try:
            self._progress_bar["value"] = percent if percent is not None else 0
            self._progress_label.config(text=updater.progress_text(done, total))
        except tk.TclError:
            return
        if percent is None:
            text = f"{self._tray_default_title()} — baixando atualização"
        else:
            text = f"{self._tray_default_title()} — baixando atualização {percent}%"
        self._set_tray_title(text)

    def _close_download_progress(self):
        window = self._progress_window
        self._progress_window = None
        self._progress_bar = None
        self._progress_label = None
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass
        self._set_tray_title(self._tray_default_title())

    def _download_progress(self, done, total):
        """Chamado pela thread do download; a interface só muda na thread do Tk."""
        self._ui(lambda: self._update_download_progress(done, total))

    def _download_update(self, plan, target):
        directory = os.path.dirname(os.path.abspath(target["path"])) or "."
        downloaded = None
        self._ui(lambda: self._show_download_progress(plan["version"]))
        try:
            handle, downloaded = tempfile.mkstemp(
                prefix=".SimplyMonitorGPU-update-", dir=directory
            )
            os.close(handle)
            updater.download(
                plan["url"],
                downloaded,
                plan["sha256"],
                progress=self._download_progress,
            )
            if target["kind"] == "exe":
                updater.launch_windows_update(target["path"], downloaded)
            else:
                updater.install_linux(target["path"], downloaded)
                downloaded = None  # já está no lugar do executável em uso
                updater.launch_linux_restart(target["path"])
        except Exception as error:
            if downloaded:
                try:
                    os.unlink(downloaded)
                except OSError:
                    pass
            self._updating = False
            detail = str(error)

            def failed():
                self._close_download_progress()
                messagebox.showinfo(
                    "Atualização falhou",
                    f"Não foi possível atualizar para a {plan['version']}:\n{detail}\n\n"
                    f"Baixe manualmente em {plan['html_url']}",
                    parent=self.root,
                )

            self._ui(failed)
            return

        # O helper (PowerShell no Windows, sh no Linux) espera este processo
        # sair para abrir o executável novo.
        self._ui(self.quit_app)

    def about(self):
        messagebox.showinfo(
            "Sobre",
            f"{version.APP_NAME} {version.__version__}\n"
            "by Brodrigos\n\n"
            "Overlay de CPU, RAM, GPU, VRAM, rede, internet e discos locais.\n"
            f"{version.REPO_URL}",
            parent=self.root,
        )

    def quit_app(self):
        self.running = False
        self.save_state()
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def start_move(self, event):
        self._drag_origin = (event.x, event.y)

    def do_move(self, event):
        x = self.root.winfo_x() + (event.x - self._drag_origin[0])
        y = self.root.winfo_y() + (event.y - self._drag_origin[1])
        self.window_pos = (x, y)
        self.root.geometry(f"+{x}+{y}")

    def end_move(self, event):
        self.resize_window()
        self.save_state()


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if _wants_version(args):
        # Permite conferir a versão do binário sem abrir o overlay.
        return 0

    if not single_instance_guard():
        _message_box(
            "O SimplyMonitorGPU já está em execução.\n"
            "Use o ícone na bandeja do sistema ou o overlay aberto.",
            f"{version.APP_NAME} {version.__version__}",
        )
        return 0

    if getattr(sys, "frozen", False):
        # Sobra da atualização anterior no Windows: o exe antigo vira .old.
        updater.cleanup_leftover(sys.executable)

    try:
        app = SystemMonitorOverlay(enable_tray=True)
    except tk.TclError as error:
        # Wayland sem XWayland (ou sessão sem display) não abre o Tk.
        print(
            "Não foi possível abrir o overlay: o Tk precisa de uma sessão gráfica.",
            "No Wayland o app roda pelo XWayland: instale xorg-xwayland.",
            f"DISPLAY atual: {os.environ.get('DISPLAY') or 'vazio'}",
            f"Detalhe: {error}",
            sep="\n",
        )
        return 1
    app.root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
