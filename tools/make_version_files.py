"""Gera o arquivo de versão lido pelo PyInstaller.

A versão vem de ``version.py`` (fonte única): o mesmo valor vira recurso PE do
executável, define do instalador e texto do menu **Sobre**.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import version

OUTPUT = os.path.join(ROOT, "build", "win_version_info.txt")

TEMPLATE = """VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={tuple4},
    prodvers={tuple4},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0),
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', 'brodrigos'),
          StringStruct('FileDescription', '{app_name}'),
          StringStruct('FileVersion', '{version4}'),
          StringStruct('InternalName', '{app_name}'),
          StringStruct('LegalCopyright', ''),
          StringStruct('OriginalFilename', 'monitorGPU.exe'),
          StringStruct('ProductName', '{app_name}'),
          StringStruct('ProductVersion', '{version4}'),
        ],
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])]),
  ],
)
"""


def file_version_tuple(value=None):
    """``"1.0.3"`` -> ``(1, 0, 3, 0)``, sempre com quatro números."""
    value = value or version.__version__
    numbers = [int(part) for part in re.findall(r"\d+", value)][:4]
    while len(numbers) < 4:
        numbers.append(0)
    return tuple(numbers)


def render(value=None, app_name=None):
    """Conteúdo do arquivo ``--version-file`` (é Python executado pelo PyInstaller)."""
    value = value or version.__version__
    return TEMPLATE.format(
        tuple4=file_version_tuple(value),
        version4=".".join(str(part) for part in file_version_tuple(value)),
        app_name=app_name or version.APP_NAME,
        version=value,
    )


def main():
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as handle:
        handle.write(render())
    print(f"{OUTPUT} -> {version.__version__} {file_version_tuple()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
