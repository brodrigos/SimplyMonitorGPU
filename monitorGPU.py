import os
import subprocess
import sys
import threading
import time
import tkinter as tk

import psutil

BG = "#18181b"
BG_ALT = "#27272a"
BORDER = "#3f3f46"
TEXT = "#f4f4f5"
TEXT_MUTED = "#a1a1aa"

WIDTH = 230
DISK_RESCAN_MS = 5000
DISK_COLORS = ["#f472b6", "#fbbf24", "#22d3ee", "#c084fc", "#4ade80"]
BASE_METRICS = [
    ("CPU", "CPU", "#38bdf8"),
    ("RAM", "RAM", "#a78bfa"),
    ("GPU", "GPU", "#34d399"),
    ("VRAM", "VRAM", "#fb923c"),
]

# Inicialização segura da NVML da NVIDIA
NVML_AVAILABLE = False
NVML_HANDLE = None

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


class SystemMonitorOverlay:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("SysMonitor Pro")

        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.88)
        self.root.configure(bg=BG)
        try:
            self.root.iconbitmap(asset_path("assets", "icon.ico"))
        except Exception:
            pass

        self.screen_w = self.root.winfo_screenwidth()
        self.window_pos = (self.screen_w - WIDTH - 20, 20)

        self.root.bind("<Button-1>", self.start_move)
        self.root.bind("<B1-Motion>", self.do_move)

        self.gpu_usage = 0.0
        self.gpu_temp = 0.0
        self.vram_used_gb = 0.0
        self.vram_total_gb = self.get_total_vram_gb()
        self.running = True

        self.disks = {}
        self.rows = {}

        self.menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=BG_ALT,
            fg=TEXT,
            activebackground=BORDER,
            activeforeground=TEXT,
            bd=0,
        )
        self.menu.add_command(label="Sair", command=self.quit_app)
        self.root.bind("<Button-3>", self.show_menu)

        self.setup_ui()

        if NVML_AVAILABLE:
            threading.Thread(target=self.poll_nvidia, daemon=True).start()

        self.update_ui()
        self.root.after(DISK_RESCAN_MS, self.rescan_disks)

    def get_total_vram_gb(self):
        if NVML_AVAILABLE and NVML_HANDLE:
            try:
                mem_info = pynvml.nvmlDeviceGetMemoryInfo(NVML_HANDLE)
                return mem_info.total / (1024**3)
            except Exception:
                pass
        try:
            cmd = 'powershell -NoProfile -Command "(Get-CimInstance Win32_VideoController | Measure-Object -Property AdapterRAM -Maximum).Maximum"'
            out = subprocess.check_output(cmd, shell=True, creationflags=subprocess.CREATE_NO_WINDOW).decode().strip()
            return int(out) / (1024**3)
        except Exception:
            return 8.0

    def get_local_disks(self):
        """Retorna {mountpoint: rótulo} das unidades locais disponíveis."""
        disks = {}
        try:
            partitions = psutil.disk_partitions(all=False)
        except Exception:
            return disks

        for part in partitions:
            if "cdrom" in part.opts or not part.fstype:
                continue
            try:
                psutil.disk_usage(part.mountpoint)
            except Exception:
                continue
            disks[part.mountpoint] = part.mountpoint.rstrip("\\/") or part.mountpoint
        return disks

    def poll_nvidia(self):
        while self.running:
            try:
                util = pynvml.nvmlDeviceGetUtilizationRates(NVML_HANDLE)
                self.gpu_usage = float(util.gpu)

                mem_info = pynvml.nvmlDeviceGetMemoryInfo(NVML_HANDLE)
                self.vram_used_gb = mem_info.used / (1024**3)

                self.gpu_temp = float(pynvml.nvmlDeviceGetTemperature(NVML_HANDLE, pynvml.NVML_TEMPERATURE_GPU))
            except Exception:
                pass
            time.sleep(1)

    def setup_ui(self):
        self.frame = tk.Frame(self.root, bg=BG, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=8)
        self.frame.pack(fill="both", expand=True)

        for key, label, color in BASE_METRICS:
            self.create_row(key, label, color)

        for mountpoint, label in self.get_local_disks().items():
            self.add_disk_row(mountpoint, label)

        self.resize_window()

    def create_row(self, key, label, color):
        row = tk.Frame(self.frame, bg=BG)
        row.pack(fill="x", pady=2)

        tk.Label(row, text=label, font=("Segoe UI", 8, "bold"), fg=TEXT_MUTED, bg=BG, width=5, anchor="w").pack(side="left")

        value = tk.Label(row, text="0%", font=("Segoe UI", 8, "bold"), fg=TEXT, bg=BG, anchor="e")
        value.pack(side="right")

        canvas = tk.Canvas(row, height=5, bg=BG_ALT, highlightthickness=0)
        canvas.pack(side="left", fill="x", expand=True, padx=(4, 6))
        bar = canvas.create_rectangle(0, 0, 0, 5, fill=color, width=0)

        self.rows[key] = {"frame": row, "canvas": canvas, "bar": bar, "value": value}

    def add_disk_row(self, mountpoint, label):
        key = f"DISK:{mountpoint}"
        color = DISK_COLORS[len(self.disks) % len(DISK_COLORS)]
        self.create_row(key, label, color)
        self.disks[mountpoint] = {"key": key, "label": label, "color": color}

    def remove_disk_row(self, mountpoint):
        disk = self.disks.pop(mountpoint, None)
        if not disk:
            return
        row = self.rows.pop(disk["key"], None)
        if row:
            row["frame"].destroy()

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

        self.root.after(DISK_RESCAN_MS, self.rescan_disks)

    def resize_window(self):
        """Ajusta a altura da janela ao conteúdo (0, 1 ou vários discos)."""
        self.root.update_idletasks()
        height = self.root.winfo_reqheight()
        x, y = self.window_pos
        self.root.geometry(f"{WIDTH}x{height}+{x}+{y}")

    def update_bar(self, key, pct, text=None):
        row = self.rows.get(key)
        if row is None:
            return
        pct = max(0.0, min(100.0, pct))
        width = row["canvas"].winfo_width()
        if width <= 1:
            width = 100
        row["canvas"].coords(row["bar"], 0, 0, (pct / 100.0) * width, 5)
        row["value"].config(text=text if text is not None else f"{pct:.0f}%")

    def update_ui(self):
        cpu_pct = psutil.cpu_percent(interval=None)

        ram = psutil.virtual_memory()
        ram_pct = ram.percent
        ram_used_gb = ram.used / (1024**3)
        ram_total_gb = ram.total / (1024**3)

        gpu_text = f"{self.gpu_usage:.0f}% | {self.gpu_temp:.0f}°C" if self.gpu_temp > 0 else f"{self.gpu_usage:.0f}%"

        self.update_bar("CPU", cpu_pct, f"{cpu_pct:.0f}%")
        self.update_bar("RAM", ram_pct, f"{ram_used_gb:.1f}/{ram_total_gb:.0f}G")
        self.update_bar("GPU", self.gpu_usage, gpu_text)

        if self.vram_total_gb > 0:
            vram_pct = (self.vram_used_gb / self.vram_total_gb) * 100
            self.update_bar("VRAM", vram_pct, f"{self.vram_used_gb:.1f}/{self.vram_total_gb:.0f}G")
        else:
            self.update_bar("VRAM", 0, f"{self.vram_used_gb:.1f} GB")

        for mountpoint, disk in self.disks.items():
            try:
                usage = psutil.disk_usage(mountpoint)
            except Exception:
                continue
            self.update_bar(disk["key"], usage.percent, f"{usage.percent:.0f}%")

        self.root.after(1000, self.update_ui)

    def show_menu(self, event):
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def quit_app(self):
        self.running = False
        self.root.destroy()

    def start_move(self, event):
        self.x = event.x
        self.y = event.y

    def do_move(self, event):
        x = self.root.winfo_x() + (event.x - self.x)
        y = self.root.winfo_y() + (event.y - self.y)
        self.window_pos = (x, y)
        self.root.geometry(f"+{x}+{y}")


if __name__ == "__main__":
    app = SystemMonitorOverlay()
    app.root.mainloop()
