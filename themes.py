"""Temas de decoração do overlay.

Cada tema define a paleta, a transparência e também a decoração das linhas:
altura e espaçamento das barras, exibição dos rótulos e o mini-histórico
(sparkline) ao lado de cada métrica. Adicionar um tema é só acrescentar uma
entrada em ``THEMES``.
"""

from dataclasses import dataclass, field

METRIC_KEYS = ("CPU", "RAM", "GPU", "VRAM")


@dataclass(frozen=True)
class Theme:
    key: str
    label: str
    bg: str
    bg_alt: str
    border: str
    text: str
    muted: str
    accents: dict = field(default_factory=dict)
    disk_colors: tuple = ()
    alpha: float = 0.88
    border_width: int = 1
    bar_height: int = 5
    sparkline: bool = False
    show_labels: bool = True
    width: int = 230
    font_size: int = 8
    pad_x: int = 12
    pad_y: int = 8
    row_gap: int = 2

    def accent(self, key):
        return self.accents.get(key, self.text)

    def disk_color(self, index):
        if not self.disk_colors:
            return self.accent("CPU")
        return self.disk_colors[index % len(self.disk_colors)]


THEMES = {
    "escuro": Theme(
        key="escuro",
        label="Escuro",
        bg="#18181b",
        bg_alt="#27272a",
        border="#3f3f46",
        text="#f4f4f5",
        muted="#a1a1aa",
        accents={"CPU": "#38bdf8", "RAM": "#a78bfa", "GPU": "#34d399", "VRAM": "#fb923c"},
        disk_colors=("#f472b6", "#fbbf24", "#22d3ee", "#c084fc", "#4ade80"),
        alpha=0.88,
    ),
    "neon": Theme(
        key="neon",
        label="Neon",
        bg="#05070d",
        bg_alt="#0f172a",
        border="#22d3ee",
        text="#e0f2fe",
        muted="#7dd3fc",
        accents={"CPU": "#22d3ee", "RAM": "#a855f7", "GPU": "#39ff14", "VRAM": "#fb923c"},
        disk_colors=("#f472b6", "#facc15", "#34d399", "#c084fc", "#38bdf8"),
        alpha=0.92,
        border_width=2,
        bar_height=7,
        sparkline=True,
        width=250,
        row_gap=3,
    ),
    "vidro": Theme(
        key="vidro",
        label="Vidro",
        bg="#1e293b",
        bg_alt="#334155",
        border="#94a3b8",
        text="#f8fafc",
        muted="#cbd5e1",
        accents={"CPU": "#7dd3fc", "RAM": "#c4b5fd", "GPU": "#6ee7b7", "VRAM": "#fdba74"},
        disk_colors=("#f9a8d4", "#fcd34d", "#67e8f9", "#d8b4fe", "#86efac"),
        alpha=0.72,
        bar_height=6,
        sparkline=True,
        width=240,
        pad_y=10,
    ),
    "papel": Theme(
        key="papel",
        label="Papel",
        bg="#f4f4f5",
        bg_alt="#e4e4e7",
        border="#d4d4d8",
        text="#18181b",
        muted="#52525b",
        accents={"CPU": "#0284c7", "RAM": "#7c3aed", "GPU": "#059669", "VRAM": "#ea580c"},
        disk_colors=("#db2777", "#d97706", "#0891b2", "#9333ea", "#16a34a"),
        alpha=0.97,
        width=235,
    ),
    "compacto": Theme(
        key="compacto",
        label="Compacto",
        bg="#111113",
        bg_alt="#1f1f23",
        border="#2a2a2e",
        text="#f4f4f5",
        muted="#71717a",
        accents={"CPU": "#38bdf8", "RAM": "#a78bfa", "GPU": "#34d399", "VRAM": "#fb923c"},
        disk_colors=("#f472b6", "#fbbf24", "#22d3ee", "#c084fc", "#4ade80"),
        alpha=0.95,
        bar_height=9,
        show_labels=False,
        width=190,
        pad_x=8,
        pad_y=6,
        row_gap=3,
    ),
    "detalhado": Theme(
        key="detalhado",
        label="Detalhado",
        bg="#1c1917",
        bg_alt="#292524",
        border="#44403c",
        text="#fafaf9",
        muted="#a8a29e",
        accents={"CPU": "#60a5fa", "RAM": "#c084fc", "GPU": "#34d399", "VRAM": "#fb923c"},
        disk_colors=("#f472b6", "#fbbf24", "#22d3ee", "#a78bfa", "#4ade80"),
        alpha=0.93,
        bar_height=6,
        sparkline=True,
        width=260,
        font_size=9,
        pad_x=14,
        pad_y=10,
        row_gap=4,
    ),
}

DEFAULT_THEME = "escuro"


def keys():
    return tuple(THEMES)


def get(key):
    return THEMES.get(key) or THEMES[DEFAULT_THEME]
