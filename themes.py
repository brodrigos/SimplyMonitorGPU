"""Temas de decoração do overlay.

Cada tema define a paleta, a transparência e também a decoração das linhas:
altura e espaçamento das barras, exibição dos rótulos e o mini-histórico
(sparkline) ao lado de cada métrica. As barras dos discos não têm sparkline e
usam uma faixa de cor pelo uso: verde abaixo de 50%, amarelo até 80% e
vermelho acima disso. Adicionar um tema é só acrescentar uma entrada em
``THEMES``.
"""

from dataclasses import dataclass, field

NETWORK_KEY = "REDE"
INTERNET_KEY = "PING"
METRIC_KEYS = ("CPU", "RAM", "GPU", "VRAM", NETWORK_KEY, INTERNET_KEY)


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
    # (verde, amarelo, vermelho) para as faixas de uso dos discos.
    level_colors: tuple = ("#22c55e", "#eab308", "#ef4444")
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

    def level_color(self, pct):
        """Cor do uso: <50% verde, 50-80% amarelo, >80% vermelho."""
        try:
            value = float(pct)
        except (TypeError, ValueError):
            value = 0.0
        green, yellow, red = self.level_colors
        if value > 80:
            return red
        if value >= 50:
            return yellow
        return green


THEMES = {
    "escuro": Theme(
        key="escuro",
        label="Escuro",
        bg="#18181b",
        bg_alt="#27272a",
        border="#3f3f46",
        text="#f4f4f5",
        muted="#a1a1aa",
        accents={"CPU": "#38bdf8", "RAM": "#a78bfa", "GPU": "#34d399", "VRAM": "#fb923c", "REDE": "#2dd4bf", "PING": "#f472b6"},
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
        accents={"CPU": "#22d3ee", "RAM": "#a855f7", "GPU": "#39ff14", "VRAM": "#fb923c", "REDE": "#fde047", "PING": "#ff4fd8"},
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
        accents={"CPU": "#7dd3fc", "RAM": "#c4b5fd", "GPU": "#6ee7b7", "VRAM": "#fdba74", "REDE": "#5eead4", "PING": "#f9a8d4"},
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
        accents={"CPU": "#0284c7", "RAM": "#7c3aed", "GPU": "#059669", "VRAM": "#ea580c", "REDE": "#0d9488", "PING": "#be185d"},
        # Fundo claro: a faixa precisa de tons mais escuros para contrastar.
        level_colors=("#16a34a", "#ca8a04", "#dc2626"),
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
        accents={"CPU": "#38bdf8", "RAM": "#a78bfa", "GPU": "#34d399", "VRAM": "#fb923c", "REDE": "#2dd4bf", "PING": "#f472b6"},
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
        accents={"CPU": "#60a5fa", "RAM": "#c084fc", "GPU": "#34d399", "VRAM": "#fb923c", "REDE": "#2dd4bf", "PING": "#f472b6"},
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
