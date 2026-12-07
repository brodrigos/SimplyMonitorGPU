"""Persistência das preferências do overlay (tema e posição da janela).

O arquivo fica em ``%APPDATA%\\SimplyMonitorGPU\\config.json`` no Windows e em
``~/.config/SimplyMonitorGPU/config.json`` nas demais plataformas. Qualquer
falha de leitura devolve os padrões: um config corrompido nunca impede o app
de abrir.
"""

import json
import os
import tempfile

APP_DIR_NAME = "SimplyMonitorGPU"
CONFIG_FILE_NAME = "config.json"

DEFAULTS = {
    "theme": "escuro",
    "x": None,
    "y": None,
}


def default_path():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, APP_DIR_NAME, CONFIG_FILE_NAME)


def _clean(raw):
    data = dict(DEFAULTS)
    if not isinstance(raw, dict):
        return data

    for key in ("x", "y"):
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            data[key] = value

    theme = raw.get("theme")
    if isinstance(theme, str) and theme.strip():
        data["theme"] = theme.strip()

    return data


def load(path=None):
    path = path or default_path()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return _clean(json.load(handle))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(path=None, **values):
    """Grava as preferências; falhas de I/O são silenciosas de propósito."""
    path = path or default_path()
    data = load(path)
    data.update(values)

    try:
        directory = os.path.dirname(path) or "."
        os.makedirs(directory, exist_ok=True)
        handle, temp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2, ensure_ascii=False)
            os.replace(temp_path, path)
        except OSError:
            if os.path.exists(temp_path):
                os.unlink(temp_path)
            raise
    except OSError:
        return data

    return data
