"""Smoke test da interface: altura da janela e menu com 0, 1 e vários discos.

Roda no Windows (CI) porque o Tkinter precisa de um display/desktop.
"""

import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import monitorGPU


class FakeUsage:
    percent = 42.0
    used = 42 * 1024**3
    total = 100 * 1024**3


monitorGPU.psutil.disk_usage = lambda path: FakeUsage()
monitorGPU.SystemMonitorOverlay.get_total_vram_gb = lambda self: 8.0

fake_disks = {}
monitorGPU.SystemMonitorOverlay.get_local_disks = lambda self: dict(fake_disks)


def make_app(disks):
    fake_disks.clear()
    fake_disks.update(disks)
    app = monitorGPU.SystemMonitorOverlay()
    app.root.update()
    return app


def main():
    heights = {}

    # Zero, um e vários discos: janela cresce e o menu continua com "Sair".
    for count in (0, 1, 3):
        disks = {f"{chr(ord('C') + i)}:\\": f"{chr(ord('C') + i)}:" for i in range(count)}
        app = make_app(disks)

        assert len(app.disks) == count, (count, app.disks)
        assert len(app.rows) == len(monitorGPU.BASE_METRICS) + count, (count, app.rows)
        assert app.menu.entrycget(0, "label") == "Sair"
        assert app.menu.index("end") == 0, "o menu deve ter apenas a opção Sair"

        heights[count] = app.root.winfo_height()
        app.quit_app()

    assert heights[0] < heights[1] < heights[3], heights

    # Unidade conectada depois da abertura é reconhecida no rescan.
    app = make_app({})
    height_before = app.root.winfo_height()
    fake_disks["D:\\"] = "D:"
    app.rescan_disks()
    app.root.update()

    assert list(app.disks) == ["D:\\"]
    assert len(app.rows) == len(monitorGPU.BASE_METRICS) + 1
    assert app.root.winfo_height() > height_before
    app.quit_app()

    # Unidade removida sai da interface.
    app = make_app({"C:\\": "C:", "D:\\": "D:"})
    fake_disks.pop("D:\\")
    app.rescan_disks()
    app.root.update()

    assert list(app.disks) == ["C:\\"]
    assert len(app.rows) == len(monitorGPU.BASE_METRICS) + 1
    app.quit_app()

    print(f"UI smoke test OK - alturas: {heights}")


if __name__ == "__main__":
    main()
