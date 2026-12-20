"""Testes do script de release (funções puras, sem rede nem git de escrita)."""

import hashlib
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools import release

VERSION_PY = '''"""Fonte única da versão."""

APP_NAME = "SimplyMonitorGPU"
__version__ = "1.2.3"
'''

README = """# Projeto

Texto.

## Release v1.2.3

- Coisa antiga.

## Release v1.2.2

- Coisa mais antiga.
"""


class VersionTests(unittest.TestCase):
    def test_validate_accepts_semver(self):
        self.assertEqual(release.validate_version("1.0.3"), "1.0.3")

    def test_validate_rejects_bad_values(self):
        for value in ("1.0", "v1.0.3", "1.0.3-rc1", "", None):
            with self.assertRaises(release.ReleaseError):
                release.validate_version(value)

    def test_bump(self):
        self.assertEqual(release.bump_version("1.2.3", "patch"), "1.2.4")
        self.assertEqual(release.bump_version("1.2.3", "minor"), "1.3.0")
        self.assertEqual(release.bump_version("1.2.3", "major"), "2.0.0")

    def test_bump_rejects_unknown_part(self):
        with self.assertRaises(release.ReleaseError):
            release.bump_version("1.2.3", "build")

    def test_tag(self):
        self.assertEqual(release.release_tag("1.0.4"), "v1.0.4")


class VersionFileTests(unittest.TestCase):
    def test_replace_only_version_line(self):
        result = release.replace_version_line(VERSION_PY, "2.0.0")
        self.assertIn('__version__ = "2.0.0"', result)
        self.assertIn('APP_NAME = "SimplyMonitorGPU"', result)
        self.assertNotIn("1.2.3", result.splitlines()[-3:][0])

    def test_replace_keeps_other_numbers(self):
        text = '__version__ = "1.0.0"\nVERSION_TUPLE = _tuple(__version__)\n'
        self.assertEqual(
            release.replace_version_line(text, "1.0.1"),
            '__version__ = "1.0.1"\nVERSION_TUPLE = _tuple(__version__)\n',
        )

    def test_replace_without_version_line_fails(self):
        with self.assertRaises(release.ReleaseError):
            release.replace_version_line("APP_NAME = 'x'\n", "1.0.1")

    def test_read_version(self):
        self.assertEqual(release.read_version_from_text(VERSION_PY), "1.2.3")

    def test_read_version_missing_fails(self):
        with self.assertRaises(release.ReleaseError):
            release.read_version_from_text("APP_NAME = 'x'\n")


class InstallerFallbackTests(unittest.TestCase):
    ISS = '#ifndef AppVersion\n#  define AppVersion "1.0.3"\n#endif\n'

    def test_replaces_only_the_fallback(self):
        result = release.replace_installer_fallback(self.ISS, "1.0.4")
        self.assertIn('#  define AppVersion "1.0.4"', result)
        self.assertIn("#endif", result)
        self.assertNotIn("1.0.3", result)

    def test_missing_line_fails(self):
        with self.assertRaises(release.ReleaseError):
            release.replace_installer_fallback("[Setup]\n", "1.0.4")


class SlugTests(unittest.TestCase):
    def test_https_remote(self):
        self.assertEqual(
            release.parse_slug("https://github.com/brodrigos/SimplyMonitorGPU.git"),
            "brodrigos/SimplyMonitorGPU",
        )

    def test_https_without_git_suffix(self):
        self.assertEqual(
            release.parse_slug("https://github.com/brodrigos/SimplyMonitorGPU"),
            "brodrigos/SimplyMonitorGPU",
        )

    def test_ssh_remote(self):
        self.assertEqual(
            release.parse_slug("git@github.com:brodrigos/SimplyMonitorGPU.git"),
            "brodrigos/SimplyMonitorGPU",
        )

    def test_unknown_remote_fails(self):
        with self.assertRaises(release.ReleaseError):
            release.parse_slug("https://gitlab.com/a/b.git")


class AssetNameTests(unittest.TestCase):
    def test_assets_carry_the_version(self):
        self.assertEqual(
            release.expected_assets("1.0.3"),
            (
                "SimplyMonitorGPU-Setup-1.0.3.exe",
                "SimplyMonitorGPU-Portable-1.0.3.exe",
                "SimplyMonitorGPU-Linux-1.0.3",
                "SimplyMonitorGPU-1.0.3-x86_64.AppImage",
            ),
        )

    def test_invalid_version_is_refused(self):
        with self.assertRaises(release.ReleaseError):
            release.expected_assets("v1.0.3")


class WaitForRunsTests(unittest.TestCase):
    """Dois workflows rodam no evento 'release'; os dois precisam terminar."""

    WINDOWS = {"id": 1, "name": "Build Windows release", "status": "completed", "conclusion": "success"}
    LINUX = {"id": 2, "name": "Build Linux release", "status": "completed", "conclusion": "success"}

    def run_with(self, payloads, timeout=1, interval=0):
        """Devolve cada payload em sequência e repete o último."""
        original = release.gh_api
        queue = [list(payload) for payload in payloads]

        def fake(*args, **kwargs):
            return {"workflow_runs": queue.pop(0) if len(queue) > 1 else queue[0]}

        release.gh_api = fake
        try:
            return release.wait_for_runs("a/b", "sha", timeout, interval)
        finally:
            release.gh_api = original

    def test_waits_for_both_workflows(self):
        self.assertEqual(len(self.run_with([[self.WINDOWS, self.LINUX]])), 2)

    def test_waits_for_the_second_workflow_to_appear(self):
        # Corrida: o Windows termina antes de o Linux aparecer na listagem.
        runs = self.run_with([[self.WINDOWS], [self.WINDOWS, self.LINUX]])
        self.assertEqual(len(runs), 2)

    def test_failed_run_is_returned_to_the_caller(self):
        linux = dict(self.LINUX, conclusion="failure")
        runs = self.run_with([[self.WINDOWS, linux]])
        self.assertEqual([run["id"] for run in runs if run["conclusion"] != "success"], [2])

    def test_missing_workflow_times_out(self):
        with self.assertRaises(release.ReleaseError) as caught:
            self.run_with([[self.WINDOWS]], timeout=0.05)
        self.assertIn("Build Linux release", str(caught.exception))

    def test_timeout_while_still_running(self):
        running = [
            dict(self.WINDOWS, status="in_progress", conclusion=None),
            dict(self.LINUX, status="in_progress", conclusion=None),
        ]
        with self.assertRaises(release.ReleaseError):
            self.run_with([running], timeout=0.05)


class EmbeddedVersionTests(unittest.TestCase):
    def test_inno_padding_is_trimmed(self):
        self.assertTrue(release.version_matches("1.0.3.0             ", "1.0.3"))

    def test_three_part_value_is_padded(self):
        self.assertTrue(release.version_matches("1.0.3", "1.0.3"))
        self.assertTrue(release.version_matches("1.0.3.0", "1.0.3"))

    def test_wrong_version_is_caught(self):
        # O bug da v1.0.1: instalador reportando 1.0.0.
        self.assertFalse(release.version_matches("1.0.0.0", "1.0.3"))

    def test_missing_value_is_caught(self):
        self.assertFalse(release.version_matches(None, "1.0.3"))
        self.assertFalse(release.version_matches("", "1.0.3"))

    def test_normalize(self):
        self.assertEqual(release.normalize_version_string(" 1.0.3.0 "), "1.0.3.0")
        self.assertEqual(release.normalize_version_string("1.0"), "1.0.0.0")


class ReadmeTests(unittest.TestCase):
    def test_inserts_before_previous_release(self):
        result = release.readme_with_section(README, "1.2.4", "- Coisa nova.")
        self.assertIn("## Release v1.2.4\n\n- Coisa nova.", result)
        self.assertLess(result.index("## Release v1.2.4"), result.index("## Release v1.2.3"))
        self.assertIn("## Release v1.2.2", result)

    def test_existing_section_is_refused(self):
        with self.assertRaises(release.ReleaseError):
            release.readme_with_section(README, "1.2.3", "- duplicado")

    def test_appends_when_there_is_no_section(self):
        result = release.readme_with_section("# Projeto\n", "1.0.0", "- primeira")
        self.assertTrue(result.startswith("# Projeto\n"))
        self.assertIn("## Release v1.0.0", result)


class PayloadTests(unittest.TestCase):
    def test_payload_shape(self):
        payload = release.release_payload("1.0.4", "abc123", "v1.0.4", "corpo")
        self.assertEqual(payload["tag_name"], "v1.0.4")
        self.assertEqual(payload["target_commitish"], "abc123")
        self.assertEqual(payload["name"], "v1.0.4")
        self.assertEqual(payload["body"], "corpo")
        self.assertFalse(payload["draft"])
        self.assertFalse(payload["prerelease"])
        self.assertEqual(payload["make_latest"], "true")


class DryRunTests(unittest.TestCase):
    """O dry-run não pode tocar em nenhum arquivo."""

    def setUp(self):
        self.version_path = os.path.join(ROOT, "version.py")
        with open(self.version_path, "rb") as handle:
            self.before = hashlib.sha256(handle.read()).hexdigest()

    def run_script(self, *args):
        # Sem isto, o console do Windows escreve em cp850 e o acento quebra.
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "release.py"), *args],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            env=env,
        )

    def test_dry_run_keeps_files_untouched(self):
        if shutil.which("git") is None:
            self.skipTest("git não disponível")

        completed = self.run_script("--version", "9.9.9", "--dry-run")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("dry-run", completed.stdout)
        self.assertIn("v9.9.9", completed.stdout)

        with open(self.version_path, "rb") as handle:
            self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), self.before)

    def test_dry_run_accepts_the_current_version(self):
        # Republicar depois de um CI quebrado: a tag ainda não existe.
        with open(os.path.join(ROOT, "version.py"), encoding="utf-8") as handle:
            current = release.read_version_from_text(handle.read())
        completed = self.run_script("--version", current, "--dry-run")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("seguirá o commit atual", completed.stdout)

    def test_bad_version_exits_with_error(self):
        completed = self.run_script("--version", "1.0", "--dry-run")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("versão inválida", completed.stderr)

    def test_output_survives_a_legacy_console_encoding(self):
        # Console em cp850 não suporta acentos; o script força utf-8.
        env = dict(os.environ, PYTHONIOENCODING="cp850")
        completed = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "release.py"), "--version", "9.9.9", "--dry-run"],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("repositório", completed.stdout)


if __name__ == "__main__":
    unittest.main()