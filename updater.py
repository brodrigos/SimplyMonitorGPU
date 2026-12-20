"""Atualização automática a partir das releases do GitHub.

Funções sem Tkinter (testadas em ``tests/test_updater.py``): leem a última
release, escolhem o asset da plataforma, baixam conferindo o ``sha256`` que o
GitHub informa e trocam o executável em uso. O Windows usa um script PowerShell
que espera o app fechar para trocar o exe; no Linux um script ``sh`` espera o
processo atual sair e abre o executável novo.

Quem roda pelo código-fonte (``python monitorGPU.py``) não se atualiza sozinho:
o app mostra o convite para abrir a página de releases.
"""

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.request

import system_info
import version

RELEASES_API = "https://api.github.com/repos/brodrigos/SimplyMonitorGPU/releases/latest"
APPIMAGE_ENV = "APPIMAGE"
CHUNK_SIZE = 256 * 1024
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class UpdateError(Exception):
    """Falha esperada da atualização: a mensagem vai direto para o usuário."""


def _user_agent():
    return f"{version.APP_NAME}/{version.__version__}"


def release_version(release):
    """Devolve ``x.y.z`` de ``tag_name`` (``vX.Y.Z``); recusa o resto."""
    tag = (release or {}).get("tag_name") or ""
    parsed = system_info.tag_version(tag)
    if not _VERSION_RE.match(parsed):
        raise UpdateError(f"release com tag inesperada: {tag!r}")
    return parsed


def find_asset(release, name):
    """Asset da release com o nome exato, ou ``None``."""
    for asset in (release or {}).get("assets") or []:
        if asset.get("name") == name:
            return asset
    return None


def asset_name_for(version_str, platform, appimage=False):
    """Nome anexado na release para cada forma de rodar o app."""
    if platform == "win32":
        return f"SimplyMonitorGPU-Portable-{version_str}.exe"
    if appimage:
        return f"SimplyMonitorGPU-{version_str}-x86_64.AppImage"
    return f"SimplyMonitorGPU-Linux-{version_str}"


def detect_target(platform=None, frozen=None, appimage=None, executable=None):
    """Como esta cópia do app pode ser atualizada.

    Devolve ``{"kind": "exe"|"appimage"|"binary", "path": ..., "appimage": bool}``
    ou ``None`` se o app roda pelo código-fonte. No AppImage vale o caminho de
    ``$APPIMAGE``, não o ``sys.executable`` temporário de dentro da montagem.
    """
    platform = sys.platform if platform is None else platform
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if appimage is None:
        appimage = os.environ.get(APPIMAGE_ENV, "")
    if executable is None:
        executable = sys.executable or ""

    if platform == "win32":
        if frozen and executable:
            return {"kind": "exe", "path": executable, "appimage": False}
        return None
    if appimage and os.path.isfile(appimage):
        return {"kind": "appimage", "path": appimage, "appimage": True}
    if frozen and executable:
        return {"kind": "binary", "path": executable, "appimage": False}
    return None


def expected_sha256(asset):
    """sha256 informado pelo GitHub (``digest``); sem ele não dá para conferir."""
    digest = str((asset or {}).get("digest") or "")
    algo, _, value = digest.partition(":")
    value = value.strip().lower()
    if algo != "sha256" or not _SHA256_RE.match(value):
        raise UpdateError("a release não traz o sha256 do arquivo; baixe manualmente")
    return value


def fetch_latest(opener=urllib.request.urlopen, timeout=8):
    """JSON da última release publicada no GitHub."""
    request = urllib.request.Request(RELEASES_API, headers={"User-Agent": _user_agent()})
    with opener(request, timeout=timeout) as response:
        return json.load(response)


def plan_update(release, current, target, platform=None):
    """Plano de atualização, ou ``None`` quando a versão atual já é a última."""
    latest = release_version(release)
    if not system_info.is_newer(latest, current):
        return None
    if not target:
        raise UpdateError("esta cópia roda pelo código-fonte; use git pull ou baixe a release")

    platform = sys.platform if platform is None else platform
    name = asset_name_for(latest, platform, appimage=target.get("appimage"))
    asset = find_asset(release, name)
    if asset is None or not asset.get("browser_download_url"):
        raise UpdateError(f"a release v{latest} não tem o arquivo {name}")

    return {
        "version": latest,
        "tag": (release or {}).get("tag_name") or f"v{latest}",
        "name": name,
        "url": asset["browser_download_url"],
        "sha256": expected_sha256(asset),
        "size": int(asset.get("size") or 0),
        "html_url": (release or {}).get("html_url") or f"{version.REPO_URL}/releases/latest",
        "notes": (release or {}).get("body") or "",
    }


def progress_percent(done, total):
    """Porcentagem inteira de 0 a 100, ou ``None`` se o total é desconhecido."""
    if not total or total <= 0:
        return None
    return max(0, min(100, int(done * 100 / total)))


def progress_text(done, total):
    """Texto curto do download em pt-BR: ``12,5 / 20,0 MB (62%)``."""
    def megabytes(value):
        return f"{value / (1024 * 1024):.1f}".replace(".", ",") + " MB"

    if total and total > 0:
        return f"{megabytes(done)} / {megabytes(total)} ({progress_percent(done, total)}%)"
    return f"{megabytes(done)} baixados"


def _response_total(response):
    """Tamanho anunciado em ``Content-Length``, ou 0 se não vier."""
    headers = getattr(response, "headers", None)
    try:
        value = int(headers.get("Content-Length") or 0) if headers is not None else 0
    except (TypeError, ValueError):
        value = 0
    return value if value > 0 else 0


def _report_progress(progress, done, total):
    """Avisa o progresso; um erro no aviso (interface) não derruba o download."""
    if progress is None:
        return
    try:
        progress(done, total)
    except Exception:
        pass


def download(url, destination, sha256, opener=urllib.request.urlopen, timeout=60, progress=None):
    """Baixa ``url`` para ``destination`` e confere o sha256.

    Em qualquer falha (rede, escrita ou hash diferente) o arquivo parcial é
    apagado e a exceção sobe: nunca sobra um binário não conferido no lugar.
    ``progress(done, total)`` é chamado a cada bloco; ``total`` é 0 quando o
    servidor não informa o tamanho.
    """
    request = urllib.request.Request(url, headers={"User-Agent": _user_agent()})
    digest = hashlib.sha256()
    done = 0
    try:
        with opener(request, timeout=timeout) as response, open(destination, "wb") as out:
            total = _response_total(response)
            _report_progress(progress, done, total)
            while True:
                chunk = response.read(CHUNK_SIZE)
                if not chunk:
                    break
                digest.update(chunk)
                out.write(chunk)
                done += len(chunk)
                _report_progress(progress, done, total)
        got = digest.hexdigest()
        if got != str(sha256).lower():
            raise UpdateError(
                "o arquivo baixado não confere com o sha256 da release "
                f"({got} != {sha256}); atualização cancelada"
            )
    except Exception:
        try:
            os.unlink(destination)
        except OSError:
            pass
        raise
    return destination


def install_linux(target_path, downloaded):
    """Troca o executável/AppImage em uso pelo arquivo já baixado.

    No Linux dá para renomear por cima de um executável em uso; o processo
    atual continua no inode antigo até ser fechado.
    """
    os.chmod(downloaded, 0o755)
    os.replace(downloaded, target_path)
    return target_path


def linux_helper_script(target_path, pid):
    """Script sh que espera o PID atual sair e executa o executável novo."""
    return (
        "#!/bin/sh\n"
        f"while kill -0 {int(pid)} 2>/dev/null; do sleep 0.2; done\n"
        'rm -f "$0" 2>/dev/null\n'
        f"exec {shlex.quote(str(target_path))}\n"
    )


def launch_linux_restart(target_path, pid=None, runner=subprocess.Popen):
    """Dispara o script de reinício destacado (Linux/AppImage)."""
    pid = os.getpid() if pid is None else pid
    helper_dir = tempfile.mkdtemp(prefix="SimplyMonitorGPU-update-")
    script_path = os.path.join(helper_dir, "restart.sh")
    with open(script_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(linux_helper_script(target_path, pid))
    runner(
        ["/bin/sh", script_path],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    return script_path


def windows_helper_script(target_path, downloaded, pid):
    """Script PowerShell que espera o app fechar, troca o exe e abre o novo."""
    def quote(value):
        return str(value).replace("'", "''")

    target = quote(target_path)
    new = quote(downloaded)
    old = quote(str(target_path) + ".old")
    return (
        "$ErrorActionPreference = 'Stop'\n"
        f"Wait-Process -Id {int(pid)} -ErrorAction SilentlyContinue\n"
        f"$target = '{target}'\n"
        f"$new = '{new}'\n"
        f"$old = '{old}'\n"
        "if (Test-Path -LiteralPath $old) { Remove-Item -Force -LiteralPath $old -ErrorAction SilentlyContinue }\n"
        "$done = $false\n"
        "for ($i = 0; $i -lt 40 -and -not $done; $i++) {\n"
        "  try {\n"
        "    Move-Item -Force -LiteralPath $target -Destination $old\n"
        "    Move-Item -Force -LiteralPath $new -Destination $target\n"
        "    $done = $true\n"
        "  } catch {\n"
        "    Start-Sleep -Milliseconds 500\n"
        "  }\n"
        "}\n"
        "if ($done) { Start-Process -FilePath $target }\n"
        "Remove-Item -Force -LiteralPath $PSCommandPath -ErrorAction SilentlyContinue\n"
    )


def launch_windows_update(target_path, downloaded, pid=None, runner=subprocess.Popen):
    """Dispara o script PowerShell destacado; o app atual precisa fechar depois."""
    pid = os.getpid() if pid is None else pid
    helper_dir = tempfile.mkdtemp(prefix="SimplyMonitorGPU-update-")
    script_path = os.path.join(helper_dir, "apply-update.ps1")
    with open(script_path, "w", encoding="utf-8-sig") as handle:
        handle.write(windows_helper_script(target_path, downloaded, pid))
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NO_WINDOW", 0
    )
    runner(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script_path],
        creationflags=flags,
        close_fds=True,
    )
    return script_path


def cleanup_leftover(target_path):
    """Remove o ``.old`` deixado pela última atualização no Windows."""
    try:
        os.remove(str(target_path) + ".old")
    except OSError:
        pass
