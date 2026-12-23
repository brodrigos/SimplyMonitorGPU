"""Smoke test da interface: altura, temas, menu e persistência.

Precisa de um display: roda no Windows (CI) e no Linux sob ``xvfb-run``.
Os pontos de montagem são escolhidos pela plataforma.
"""

import os
import sys
import tempfile
import time
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import monitorGPU
import themes
import version

WINDOWS = sys.platform == "win32"


def mount(letter):
    """Caminho de montagem por plataforma: ``C:\\`` no Windows, ``/mnt/c`` no Linux."""
    return f"{letter}:\\" if WINDOWS else f"/mnt/{letter.lower()}"


def label(letter):
    return f"{letter}:" if WINDOWS else letter.lower()


def disk_key(mountpoint):
    return f"DISK:{mountpoint}"


class FakeUsage:
    percent = 42.0
    used = 42 * 1024**3
    total = 100 * 1024**3


monitorGPU.psutil.disk_usage = lambda path: FakeUsage()
monitorGPU.SystemMonitorOverlay.get_total_vram_gb = lambda self: 8.0
# Evita abrir PowerShell/nvidia-smi no runner durante o teste.
monitorGPU.SystemMonitorOverlay.poll_cpu_temp = lambda self: None
monitorGPU.SystemMonitorOverlay.poll_vram_total = lambda self: None
monitorGPU.SystemMonitorOverlay.poll_gpu = lambda self: None
# Evita consultar o GitHub e a internet durante o teste.
monitorGPU.SystemMonitorOverlay.auto_check_update = lambda self: None
monitorGPU.SystemMonitorOverlay.poll_internet = lambda self: None

# Contadores fixos: o loopback fica de fora e as taxas vêm do delta de tempo.
fake_net = {
    "lo": SimpleNamespace(bytes_recv=10**12, bytes_sent=10**12),
    "Ethernet": SimpleNamespace(
        bytes_recv=5 * 1024 * 1024, bytes_sent=2 * 1024 * 1024
    ),
}
monitorGPU.psutil.net_io_counters = lambda pernic=True: dict(fake_net)

fake_disks = {}
monitorGPU.SystemMonitorOverlay.get_local_disks = lambda self: dict(fake_disks)

CONFIG_DIR = tempfile.mkdtemp()


def config_path(name="config.json"):
    return os.path.join(CONFIG_DIR, name)


def make_app(disks, **kwargs):
    fake_disks.clear()
    fake_disks.update(disks)
    kwargs.setdefault("config_path", config_path())
    app = monitorGPU.SystemMonitorOverlay(**kwargs)
    app.root.update()
    return app


def menu_labels(app):
    labels = []
    for index in range(app.menu.index("end") + 1):
        if app.menu.type(index) == "separator":
            continue
        labels.append(app.menu.entrycget(index, "label"))
    return labels


def main():
    heights = {}
    letters = ("C", "D", "E")

    # Zero, um e vários discos: janela cresce e o menu mantém as ações.
    for count in (0, 1, 3):
        disks = {mount(letters[i]): label(letters[i]) for i in range(count)}
        app = make_app(disks)

        assert len(app.disks) == count, (count, app.disks)
        assert len(app.rows) == len(monitorGPU.BASE_METRICS) + count, (count, app.rows)
        assert menu_labels(app) == ["Tema", "Verificar atualizações", "Sobre", "Sair"], menu_labels(app)
        assert app.menu.entrycget(0, "label") == "Tema"
        assert app.menu.index("end") is not None
        assert app.menu.entrycget(app.menu.index("end"), "label") == "Sair"
        assert app.theme_menu.index("end") == len(themes.keys()) - 1
        assert app.root.title() == version.APP_NAME

        heights[count] = app.root.winfo_height()
        app.quit_app()

    assert heights[0] < heights[1] < heights[3], heights

    # Unidade conectada depois da abertura é reconhecida no rescan.
    app = make_app({})
    height_before = app.root.winfo_height()
    fake_disks[mount("D")] = label("D")
    app.rescan_disks()
    app.root.update()

    assert list(app.disks) == [mount("D")]
    assert len(app.rows) == len(monitorGPU.BASE_METRICS) + 1
    assert app.root.winfo_height() > height_before
    app.quit_app()

    # Unidade removida sai da interface.
    app = make_app({mount("C"): label("C"), mount("D"): label("D")})
    fake_disks.pop(mount("D"))
    app.rescan_disks()
    app.root.update()

    assert list(app.disks) == [mount("C")]
    assert len(app.rows) == len(monitorGPU.BASE_METRICS) + 1
    app.quit_app()

    # Disco: sem sparkline, total no texto e cor pela faixa de uso.
    app = make_app({mount("C"): label("C")}, theme_key="neon")  # Neon tem sparkline
    app.update_ui()
    key = disk_key(mount("C"))
    row = app.rows[key]
    assert row["spark"] is None, "disco não deve ter sparkline"
    assert row["value"].cget("text") == "42% · 100 GB", row["value"].cget("text")
    level_colors = themes.get("neon").level_colors
    assert row["color"] == level_colors[0], row["color"]
    app.update_bar(key, 50.0)
    assert row["color"] == level_colors[1], row["color"]
    app.update_bar(key, 80.0)
    assert row["color"] == level_colors[1], row["color"]
    app.update_bar(key, 81.0)
    assert row["color"] == level_colors[2], row["color"]
    app.quit_app()

    # Todos os temas trocam sem perder linhas e mudam a decoração.
    app = make_app({mount("C"): label("C"), mount("D"): label("D")})
    for theme_key in themes.keys():
        app.set_theme(theme_key)
        app.root.update()
        expected = len(monitorGPU.BASE_METRICS) + 2
        assert len(app.rows) == expected, (theme_key, app.rows.keys())
        assert app.theme.key == theme_key
        assert app.root.winfo_height() > 20, theme_key
        assert app.width == app.px(themes.get(theme_key).width), theme_key

    assert app.theme_var.get() == themes.keys()[-1]
    app.set_theme("escuro")
    app.quit_app()

    # Tema e posição ficam salvos no config.
    path = config_path("persist.json")
    app = make_app({mount("C"): label("C")}, config_path=path, theme_key="neon")
    app.window_pos = (120, 90)
    app.end_move(None)
    saved = monitorGPU.settings.load(path)
    assert saved["theme"] == "neon", saved
    assert (saved["x"], saved["y"]) == (120, 90), saved
    app.quit_app()

    # Posição fora da tela é corrigida na abertura.
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"theme": "papel", "x": 99999, "y": 99999}')
    app = make_app({mount("C"): label("C")}, config_path=path)
    assert app.window_pos[0] < 99999 and app.window_pos[1] < 99999, app.window_pos
    assert app.theme.key == "papel"
    app.quit_app()

    # Progresso do download: janela com barra e texto em MB.
    mb = 1024 * 1024
    app = make_app({})
    app._show_download_progress("9.9.9")
    app.root.update()
    assert app._progress_window is not None
    app._update_download_progress(5 * mb, 20 * mb)
    app.root.update()
    assert float(app._progress_bar["value"]) == 25.0, app._progress_bar["value"]
    assert app._progress_label.cget("text") == "5,0 MB / 20,0 MB (25%)", app._progress_label.cget("text")
    app._update_download_progress(mb, 0)  # sem Content-Length
    assert float(app._progress_bar["value"]) == 0.0
    assert app._progress_label.cget("text") == "1,0 MB baixados", app._progress_label.cget("text")
    app._close_download_progress()
    app.root.update()
    assert app._progress_window is None
    app._update_download_progress(mb, 20 * mb)  # atrasado: janela já fechou, não falha
    app.quit_app()

    # Rede e internet: texto, barra e cores por faixa.
    app = make_app({})
    app._net_last = (time.monotonic() - 1.0, 0, 0)
    app.internet_checked = True
    app.internet_ms = 12.4
    app.update_ui()
    app.root.update()
    net_row = app.rows[themes.NETWORK_KEY]
    ping_row = app.rows[themes.INTERNET_KEY]
    assert net_row["value"].cget("text") == "↓5,0M/s ↑2,0M/s", net_row["value"].cget("text")
    assert 69.0 < net_row["pct"] < 70.5, net_row["pct"]
    assert ping_row["levels"] is True
    assert ping_row["value"].cget("text") == "Conectado · 12 ms", ping_row["value"].cget("text")
    assert abs(ping_row["pct"] - 6.2) < 0.01, ping_row["pct"]
    assert ping_row["color"] == app.theme.level_colors[0], ping_row["color"]

    app.internet_ms = None  # offline: barra cheia em vermelho
    app.update_ui()
    assert ping_row["value"].cget("text") == "Sem internet"
    assert ping_row["pct"] == 100.0
    assert ping_row["color"] == app.theme.level_colors[2], ping_row["color"]

    app.internet_ms = 140.0  # 70%: amarelo
    app.update_ui()
    assert ping_row["value"].cget("text") == "Conectado · 140 ms"
    assert ping_row["color"] == app.theme.level_colors[1], ping_row["color"]

    app.internet_checked = False  # primeira checagem ainda em andamento
    app.update_ui()
    assert ping_row["value"].cget("text") == "Verificando..."
    assert ping_row["pct"] == 0.0
    app.quit_app()

    print(
        f"UI smoke test OK ({sys.platform}) - alturas: {heights}, "
        f"temas: {len(themes.keys())}"
    )


if __name__ == "__main__":
    main()
