#!/usr/bin/env python3
"""Publica uma release do SimplyMonitorGPU de ponta a ponta.

O fluxo que antes era manual (subir ``version.py``, commitar, criar a tag,
publicar a release, esperar o CI e conferir os assets) em um comando:

    python tools/release.py --bump patch --notes-file NOTAS.md --readme

    python tools/release.py --version 1.0.4 --notes "Corrige X" --dry-run

Requisitos: ``git`` no PATH, ``gh`` autenticado (``gh auth login``) e, fora do
Windows, ``pefile`` instalado para ler a versão dos binários.

O script nunca força nada: se a tag já existir, se a árvore estiver suja ou se
o CI falhar, ele para e diz o que aconteceu, sem reescrever histórico.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_FILE = os.path.join(ROOT, "version.py")
README_FILE = os.path.join(ROOT, "README.md")
INSTALLER_FILE = os.path.join(ROOT, "installer", "SimplyMonitorGPU.iss")
DEFAULT_BRANCH = "main"
DEFAULT_TIMEOUT = 900
DEFAULT_INTERVAL = 10

# Workflows que rodam no evento 'release' e anexam assets à release.
RELEASE_WORKFLOWS = ("Build Windows release", "Build Linux release")

VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class ReleaseError(Exception):
    """Falha esperada: mensagem pronta para o usuário."""


# --- funções puras (testadas em tests/test_release.py) ---------------------


def validate_version(value):
    if not VERSION_RE.match(value or ""):
        raise ReleaseError(f"versão inválida: {value!r} (use MAJOR.MINOR.PATCH)")
    return value


def bump_version(current, part):
    """``bump_version("1.2.3", "minor")`` -> ``"1.3.0"``."""
    major, minor, patch = (int(chunk) for chunk in validate_version(current).split("."))
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ReleaseError(f"tipo de bump desconhecido: {part!r}")


def release_tag(version):
    return f"v{validate_version(version)}"


def expected_assets(version):
    """Nomes anexados na release: cada arquivo precisa trazer a versão."""
    validate_version(version)
    return (
        f"SimplyMonitorGPU-Setup-{version}.exe",
        f"SimplyMonitorGPU-Portable-{version}.exe",
        f"SimplyMonitorGPU-Linux-{version}",
        f"SimplyMonitorGPU-{version}-x86_64.AppImage",
    )


def replace_version_line(text, version):
    """Troca só a linha ``__version__``, preservando o resto do arquivo."""
    new_line = f'__version__ = "{validate_version(version)}"'
    pattern = re.compile(r"^__version__\s*=\s*.*$", re.MULTILINE)
    if not pattern.search(text):
        raise ReleaseError("version.py não tem uma linha __version__ = ...")
    return pattern.sub(new_line, text, count=1)


def replace_installer_fallback(text, version):
    """Atualiza o fallback do ``.iss``, que só vale em build local.

    ``tests/test_core.py`` exige que ele bata com ``version.py``; sem isso o
    build falha logo depois de subir a versão.
    """
    new_line = f'#  define AppVersion "{validate_version(version)}"'
    pattern = re.compile(r"^#\s*define\s+AppVersion\s+.*$", re.MULTILINE)
    if not pattern.search(text):
        raise ReleaseError("o instalador não tem uma linha '#  define AppVersion ...'")
    return pattern.sub(new_line, text, count=1)


def read_version_from_text(text):
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise ReleaseError("version.py não tem uma linha __version__ = ...")
    return match.group(1)


def parse_slug(remote_url):
    """``git@github.com:owner/repo.git`` -> ``owner/repo``."""
    url = (remote_url or "").strip()
    match = re.search(r"github\.com[:/]+([^/]+)/(.+?)(?:\.git)?/?$", url)
    if not match:
        raise ReleaseError(f"não entendi o remote: {remote_url!r}")
    return f"{match.group(1)}/{match.group(2)}"


def normalize_version_string(value):
    """``"1.0.3.0   "`` -> ``"1.0.3.0"``; Inno Setup preenche com espaços."""
    parts = str(value or "").strip().split(".")
    while len(parts) < 4:
        parts.append("0")
    return ".".join(parts[:4])


def version_matches(value, version):
    """Confere se o recurso do binário reporta ``version`` (x.y.z.0)."""
    return normalize_version_string(value) == normalize_version_string(f"{version}.0")


def readme_with_section(readme, version, notes):
    """Insere ``## Release vX.Y.Z`` antes da seção de release anterior."""
    heading = f"## Release v{validate_version(version)}"
    if heading in readme:
        raise ReleaseError(f"o README já tem a seção {heading!r}")

    section = f"{heading}\n\n{notes.strip()}\n\n"
    match = re.search(r"^## Release v", readme, re.MULTILINE)
    if match:
        return readme[: match.start()] + section + readme[match.start() :]

    return readme.rstrip("\n") + "\n\n" + section


def release_payload(version, sha, name, body):
    return {
        "tag_name": release_tag(version),
        "target_commitish": sha,
        "name": name,
        "body": body,
        "draft": False,
        "prerelease": False,
        "make_latest": "true",
    }


# --- comandos --------------------------------------------------------------


def run_cmd(args, check=True, stdin=None, cwd=ROOT):
    completed = subprocess.run(
        args,
        cwd=cwd,
        input=stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise ReleaseError(f"falhou: {' '.join(args)}\n{detail}")
    return completed


def git(*args, check=True):
    return run_cmd(["git", *args], check=check).stdout.strip()


def gh_api(endpoint, payload=None, method=None):
    args = ["gh", "api"]
    if method:
        args += ["-X", method]
    if payload is not None:
        args += ["--input", "-"]  # corpo JSON vem do stdin
    args.append(endpoint)

    stdin = json.dumps(payload) if payload is not None else None
    completed = run_cmd(args, stdin=stdin)

    try:
        return json.loads(completed.stdout or "null")
    except ValueError as error:
        raise ReleaseError(f"resposta inesperada do gh api: {error}") from error


def repo_slug():
    return parse_slug(git("remote", "get-url", "origin"))


# --- leitura e escrita -----------------------------------------------------


def read_file(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def write_file(path, content):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def read_pe_versions(path):
    """Devolve ``{"FileVersion": ..., "ProductVersion": ...}`` do binário."""
    if sys.platform == "win32":
        script = (
            f"(Get-Item '{path}').VersionInfo | "
            "Select-Object FileVersion,ProductVersion | ConvertTo-Json -Compress"
        )
        completed = run_cmd(["powershell", "-NoProfile", "-Command", script])
        try:
            data = json.loads(completed.stdout)
        except ValueError as error:
            raise ReleaseError(f"não li a versão de {path}: {error}") from error
        return {
            "FileVersion": data.get("FileVersion"),
            "ProductVersion": data.get("ProductVersion"),
        }

    try:
        import pefile
    except ImportError as error:
        raise ReleaseError(
            "fora do Windows é preciso instalar pefile: python -m pip install pefile"
        ) from error

    pe = pefile.PE(path, fast_load=False)
    strings = {}
    for entry in getattr(pe, "FileInfo", []):
        for item in entry:
            if item.Key == b"StringFileInfo":
                for table in item.StringTable:
                    for key, value in table.entries.items():
                        strings[key.decode()] = value.decode()
    fixed = getattr(pe, "VS_FIXEDFILEINFO", []) or []
    if fixed:
        info = fixed[0]
        strings.setdefault(
            "FileVersion",
            f"{info.FileVersionMS >> 16}.{info.FileVersionMS & 0xFFFF}."
            f"{info.FileVersionLS >> 16}.{info.FileVersionLS & 0xFFFF}",
        )
        strings.setdefault(
            "ProductVersion",
            f"{info.ProductVersionMS >> 16}.{info.ProductVersionMS & 0xFFFF}."
            f"{info.ProductVersionLS >> 16}.{info.ProductVersionLS & 0xFFFF}",
        )
    return strings


def sha256_of(path):
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --- etapas ----------------------------------------------------------------


def check_preconditions(branch, version):
    if shutil.which("gh") is None:
        raise ReleaseError("gh (GitHub CLI) não encontrado no PATH")
    run_cmd(["gh", "auth", "status"])

    current_branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if current_branch != branch:
        raise ReleaseError(f"branch atual é {current_branch!r}, esperado {branch!r}")

    dirty = git("status", "--porcelain")
    if dirty:
        raise ReleaseError(f"há mudanças não commitadas:\n{dirty}")

    run_cmd(["git", "fetch", "--tags", "--quiet"])
    tag = release_tag(version)
    if git("ls-remote", "--tags", "origin", f"refs/tags/{tag}"):
        raise ReleaseError(f"a tag {tag} já existe no remoto; escolha outra versão")


def update_version_files(version, notes, sync_readme):
    version_text = read_file(VERSION_FILE)
    current = read_version_from_text(version_text)

    changed = []
    new_text = replace_version_line(version_text, version)
    if new_text != version_text:
        write_file(VERSION_FILE, new_text)
        changed.append("version.py")

    installer_text = read_file(INSTALLER_FILE)
    new_installer = replace_installer_fallback(installer_text, version)
    if new_installer != installer_text:
        write_file(INSTALLER_FILE, new_installer)
        changed.append(os.path.relpath(INSTALLER_FILE, ROOT))

    if sync_readme:
        readme = read_file(README_FILE)
        write_file(README_FILE, readme_with_section(readme, version, notes))
        changed.append("README.md")

    return current, changed


def wait_for_runs(slug, sha, timeout, interval):
    """Espera os runs do evento ``release`` para o commit.

    Existem dois workflows (Windows e Linux) e cada um anexa seus assets, então
    esperamos todos os runs do commit, não só o primeiro. Se algum workflow
    esperado não aparecer, é erro: a release ficaria sem parte dos assets.
    """
    deadline = time.monotonic() + timeout
    seen = {}
    names = set()

    while time.monotonic() < deadline:
        data = gh_api(f"repos/{slug}/actions/runs?event=release&head_sha={sha}&per_page=20")
        runs = (data or {}).get("workflow_runs") or []
        for run in runs:
            state = (run.get("status"), run.get("conclusion"))
            if seen.get(run["id"]) != state:
                print(
                    f"  {run.get('name') or run['id']}: {run['status']} / "
                    f"{run.get('conclusion') or '...'} (run {run['id']})"
                )
                seen[run["id"]] = state
        names = {run.get("name") for run in runs}
        # Os dois workflows não aparecem juntos: esperar só os que já existem
        # encerraria a espera antes do segundo anexar seus assets.
        missing = [name for name in RELEASE_WORKFLOWS if name not in names]
        if not missing and all(run.get("status") == "completed" for run in runs):
            return runs
        time.sleep(interval)

    missing = [name for name in RELEASE_WORKFLOWS if name not in names]
    if missing:
        raise ReleaseError(
            f"workflow(s) sem run no evento 'release' em {timeout}s: " + ", ".join(missing)
        )
    raise ReleaseError(f"o CI não terminou em {timeout}s")


def explain_failure(slug, run_id):
    data = gh_api(f"repos/{slug}/actions/runs/{run_id}/jobs")
    for job in (data or {}).get("jobs", []):
        if job.get("conclusion") == "success":
            continue
        print(f"  job {job['name']}: {job.get('conclusion')}")
        for step in job.get("steps", []):
            if step.get("conclusion") not in (None, "success", "skipped"):
                print(f"    passo {step['number']}: {step['name']} -> {step['conclusion']}")


def verify_assets(slug, version, timeout, interval):
    """Baixa os assets anexados e confere hash e versão embutida."""
    tag = release_tag(version)
    names = expected_assets(version)
    deadline = time.monotonic() + timeout

    while True:
        release = gh_api(f"repos/{slug}/releases/tags/{tag}")
        assets = {asset["name"]: asset for asset in (release or {}).get("assets", [])}
        if all(name in assets for name in names):
            break
        if time.monotonic() > deadline:
            found = ", ".join(sorted(assets)) or "nenhum"
            raise ReleaseError(f"assets não apareceram em {timeout}s (encontrados: {found})")
        time.sleep(interval)

    problems = []
    with tempfile.TemporaryDirectory() as directory:
        for name in names:
            asset = assets[name]
            target = os.path.join(directory, name)
            run_cmd(["gh", "release", "download", tag, "--pattern", name, "--dir", directory, "--clobber"])

            digest = sha256_of(target)
            expected = asset.get("digest") or ""
            digest_ok = (not expected) or expected == f"sha256:{digest}"

            if name.endswith(".exe"):
                versions = read_pe_versions(target)
                file_ok = version_matches(versions.get("FileVersion"), version)
                product_ok = version_matches(versions.get("ProductVersion"), version)
                print(
                    f"  {name}: {os.path.getsize(target)} B | FileVersion={versions.get('FileVersion')!r} "
                    f"ProductVersion={versions.get('ProductVersion')!r} | sha256 {'ok' if digest_ok else 'DIFERENTE'}"
                )
                if not file_ok:
                    problems.append(f"{name}: FileVersion {versions.get('FileVersion')!r} != {version}.0")
                if not product_ok:
                    problems.append(f"{name}: ProductVersion {versions.get('ProductVersion')!r} != {version}.0")
            else:
                # Binário Linux (ELF) e AppImage não têm recurso de versão; o
                # CI confere ``--version`` antes de anexar.
                print(f"  {name}: {os.path.getsize(target)} B | sha256 {'ok' if digest_ok else 'DIFERENTE'}")
            if not digest_ok:
                problems.append(f"{name}: sha256 {digest} != {expected}")

    return problems


# --- principal -------------------------------------------------------------


def build_parser():
    parser = argparse.ArgumentParser(
        description="Publica uma release do SimplyMonitorGPU de ponta a ponta.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--version", help="versão alvo, ex.: 1.0.4")
    group.add_argument("--bump", choices=("major", "minor", "patch"), help="incrementa a versão atual")

    parser.add_argument("--notes", default="", help="corpo da release (Markdown)")
    parser.add_argument("--notes-file", help="arquivo com o corpo da release")
    parser.add_argument("--readme", action="store_true", help="também insere a seção no README")
    parser.add_argument("--branch", default=DEFAULT_BRANCH)
    parser.add_argument("--name", help="título da release (padrão: 'vX.Y.Z')")
    parser.add_argument("--message", help="mensagem do commit (padrão: 'Publica a vX.Y.Z')")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL)
    parser.add_argument("--dry-run", action="store_true", help="mostra o plano e não altera nada")
    return parser


def configure_stdio():
    """Console do Windows pode estar em cp850 e não aceitar acentos."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def main(argv=None):
    configure_stdio()
    args = build_parser().parse_args(argv)

    try:
        notes = read_file(args.notes_file) if args.notes_file else args.notes
        current_text = read_file(VERSION_FILE)
        current = read_version_from_text(current_text)

        version = args.version or bump_version(current, args.bump)
        validate_version(version)
        # Versão igual à atual é permitida: serve para republicar depois de um
        # CI quebrado. Se a tag já existir, check_preconditions recusa.
        if version == current:
            print(f"version.py já está em {version}; a tag {release_tag(version)} seguirá o commit atual")

        slug = repo_slug()
        tag = release_tag(version)
        name = args.name or tag
        message = args.message or f"Publica a {tag}"
        if not notes.strip():
            notes = f"Release {tag}."
            print(f"aviso: sem --notes/--notes-file, o corpo será {notes!r}")

        print(f"repositório: {slug}")
        print(f"versão: {current} -> {version} | tag {tag} | branch {args.branch}")

        if args.dry_run:
            print("\nplano (dry-run, nada será alterado):")
            print(f"  1. version.py: 1 linha __version__ -> {version}")
            if args.readme:
                print(f"  2. README.md: seção '## Release v{version}'")
            print(f"  3. commit: {message!r}")
            print(f"  4. push para {args.branch} e release {tag} ({name})")
            print("  5. aguardar os dois workflows do evento 'release' (Windows e Linux)")
            print("  6. baixar os 4 assets e conferir hash + versão embutida")
            return 0

        check_preconditions(args.branch, version)

        previous, changed = update_version_files(version, notes, args.readme)
        if previous != version:
            print(f"version.py: {previous} -> {version}")
        if args.readme:
            print("README.md: seção de release inserida")

        if changed:
            run_cmd(["git", "add", *changed])
            run_cmd(["git", "commit", "-m", message])
        else:
            print("nada mudou nos arquivos de versão; seguindo com a tag do commit atual")

        sha = git("rev-parse", "HEAD")
        run_cmd(["git", "push", "origin", f"HEAD:{args.branch}"])
        print(f"push ok: {args.branch} em {sha[:7]}")

        payload = release_payload(version, sha, name, notes)
        release = gh_api(f"repos/{slug}/releases", payload=payload, method="POST")
        print(f"release criada: {release.get('html_url')}")

        print("aguardando o CI do evento 'release'...")
        runs = wait_for_runs(slug, sha, args.timeout, args.interval)
        failed = [run for run in runs if run.get("conclusion") != "success"]
        for run in failed:
            explain_failure(slug, run["id"])
        if failed:
            names = ", ".join(run.get("name") or str(run["id"]) for run in failed)
            raise ReleaseError(
                f"CI terminou com falha em {names}; a release {tag} ficou publicada sem assets confiáveis"
            )
        print(f"CI ok ({len(runs)} workflow(s))")

        print("conferindo os assets anexados...")
        problems = verify_assets(slug, version, min(args.timeout, 300), args.interval)
        if problems:
            raise ReleaseError("assets inconsistentes:\n  " + "\n  ".join(problems))

        print(f"\nrelease {tag} publicada e verificada: {release.get('html_url')}")
        return 0

    except ReleaseError as error:
        print(f"erro: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrompido", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
