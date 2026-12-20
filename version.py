"""Fonte única da versão do SimplyMonitorGPU.

O CI compara esta versão com a tag da release e injeta o mesmo valor no
instalador (``ISCC /DAppVersion=``) e nos recursos do executável
(``tools/make_version_files.py``), então tag, exe e instalador não podem
divergir sem o build falhar.
"""

APP_NAME = "SimplyMonitorGPU"
REPO_URL = "https://github.com/brodrigos/SimplyMonitorGPU"
__version__ = "1.0.11"


def _tuple(value: str):
    parts = []
    for chunk in value.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
        if len(parts) == 4:
            break
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts)


VERSION_TUPLE = _tuple(__version__)
