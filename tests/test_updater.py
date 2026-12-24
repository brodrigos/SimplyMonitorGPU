"""Testes do atualizador (funções sem Tkinter, sem rede nem troca real de exe)."""

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import updater
import version


def make_release(tag="v9.9.9", assets=None, body="- Notas.", html_url="https://example/release"):
    if assets is None:
        assets = [
            {
                "name": "SimplyMonitorGPU-Portable-9.9.9.exe",
                "browser_download_url": "https://example/portable.exe",
                "digest": "sha256:" + "a" * 64,
                "size": 123,
            },
            {
                "name": "SimplyMonitorGPU-Linux-9.9.9",
                "browser_download_url": "https://example/linux",
                "digest": "sha256:" + "b" * 64,
                "size": 456,
            },
            {
                "name": "SimplyMonitorGPU-9.9.9-x86_64.AppImage",
                "browser_download_url": "https://example/app.AppImage",
                "digest": "sha256:" + "c" * 64,
                "size": 789,
            },
        ]
    return {"tag_name": tag, "assets": assets, "body": body, "html_url": html_url}


class FakeResponse(io.BytesIO):
    def __init__(self, data, headers=None):
        super().__init__(data)
        self.headers = headers or {}


WEB_PAGE_TEMPLATE = '''
<li>
  <a href="/brodrigos/SimplyMonitorGPU/releases/download/{tag}/SimplyMonitorGPU-Portable-{version}.exe" rel="nofollow">
    <span class="text-bold">SimplyMonitorGPU-Portable-{version}.exe</span>
  </a>
  <clipboard-copy aria-label="Copy to clipboard digest for SimplyMonitorGPU-Portable-{version}.exe" type="button" value="sha256:{a}"></clipboard-copy>
</li>
<li>
  <a href="/brodrigos/SimplyMonitorGPU/releases/download/{tag}/SimplyMonitorGPU-{version}-x86_64.AppImage" rel="nofollow">
    <span class="text-bold">SimplyMonitorGPU-{version}-x86_64.AppImage</span>
  </a>
  <clipboard-copy aria-label="Copy to clipboard digest for SimplyMonitorGPU-{version}-x86_64.AppImage" type="button" value="sha256:{b}"></clipboard-copy>
</li>
'''


class WebResponse(FakeResponse):
    def __init__(self, data, url="", headers=None):
        super().__init__(data, headers=headers)
        self.url = url

    def geturl(self):
        return self.url


class WebFallbackTests(unittest.TestCase):
    def page(self, tag="v9.9.9", version_str="9.9.9"):
        return WEB_PAGE_TEMPLATE.format(
            tag=tag, version=version_str, a="a" * 64, b="b" * 64
        ).encode("utf-8")

    def test_parse_tag_from_url(self):
        self.assertEqual(
            updater.parse_tag_from_url("https://github.com/brodrigos/SimplyMonitorGPU/releases/tag/v1.0.12"),
            "v1.0.12",
        )
        with self.assertRaises(updater.UpdateError):
            updater.parse_tag_from_url("https://github.com/brodrigos/SimplyMonitorGPU/releases")

    def test_parse_web_release_reads_assets_and_digests(self):
        release = updater.parse_web_release("v9.9.9", self.page().decode("utf-8"))
        self.assertEqual(release["tag_name"], "v9.9.9")
        self.assertEqual(release["html_url"], version.REPO_URL + "/releases/tag/v9.9.9")
        assets = {asset["name"]: asset for asset in release["assets"]}
        self.assertEqual(
            set(assets),
            {"SimplyMonitorGPU-Portable-9.9.9.exe", "SimplyMonitorGPU-9.9.9-x86_64.AppImage"},
        )
        portable = assets["SimplyMonitorGPU-Portable-9.9.9.exe"]
        self.assertEqual(
            portable["browser_download_url"],
            "https://github.com/brodrigos/SimplyMonitorGPU/releases/download/v9.9.9/SimplyMonitorGPU-Portable-9.9.9.exe",
        )
        self.assertEqual(portable["digest"], "sha256:" + "a" * 64)

    def test_web_release_plans_an_update(self):
        release = updater.parse_web_release("v9.9.9", self.page().decode("utf-8"))
        plan = updater.plan_update(
            release,
            "1.0.0",
            {"kind": "exe", "appimage": False},
            platform="win32",
        )
        self.assertEqual(plan["version"], "9.9.9")
        self.assertEqual(plan["sha256"], "a" * 64)

    def test_fetch_latest_falls_back_to_web_when_api_fails(self):
        seen = []

        def opener(request, timeout=None):
            url = request.full_url
            seen.append(url)
            if url == updater.RELEASES_API:
                raise urllib.error.HTTPError(url, 403, "rate limit exceeded", {}, None)
            if url == updater.RELEASES_WEB:
                return WebResponse(
                    b"",
                    url="https://github.com/brodrigos/SimplyMonitorGPU/releases/tag/v9.9.9",
                )
            if url.endswith("/releases/expanded_assets/v9.9.9"):
                return WebResponse(self.page())
            raise AssertionError("URL inesperada: " + url)

        release = updater.fetch_latest(opener=opener, timeout=3)
        self.assertEqual(release["tag_name"], "v9.9.9")
        self.assertEqual(
            seen,
            [
                updater.RELEASES_API,
                updater.RELEASES_WEB,
                version.REPO_URL + "/releases/expanded_assets/v9.9.9",
            ],
        )

    def test_fetch_latest_reports_both_failures(self):
        def opener(request, timeout=None):
            if request.full_url == updater.RELEASES_API:
                raise urllib.error.HTTPError(request.full_url, 403, "rate limit exceeded", {}, None)
            raise urllib.error.URLError("sem rede")

        with self.assertRaises(updater.UpdateError) as caught:
            updater.fetch_latest(opener=opener, timeout=1)
        text = str(caught.exception)
        self.assertIn("API do GitHub: HTTP 403", text)
        self.assertIn("página de releases: sem rede", text)

    def test_describe_error_formats_common_failures(self):
        http = urllib.error.HTTPError("u", 403, "rate limit exceeded", {}, None)
        self.assertEqual(updater.describe_error(http), "HTTP 403 (rate limit exceeded)")
        self.assertEqual(
            updater.describe_error(urllib.error.URLError(TimeoutError("timed out"))),
            "TimeoutError: timed out",
        )
        self.assertEqual(updater.describe_error(OSError("sem rota")), "sem rota")


class PlanTests(unittest.TestCase):
    def test_release_version_reads_tag(self):
        self.assertEqual(updater.release_version({"tag_name": "v1.2.3"}), "1.2.3")

    def test_release_version_rejects_bad_tag(self):
        for tag in ("", "abc", "v1.2", "1.2.3-rc1"):
            with self.assertRaises(updater.UpdateError):
                updater.release_version({"tag_name": tag})

    def test_fetch_latest_sends_user_agent_and_parses_json(self):
        seen = {}

        def opener(request, timeout=None):
            seen["url"] = request.full_url
            seen["ua"] = request.get_header("User-agent")
            seen["timeout"] = timeout
            return FakeResponse(json.dumps({"tag_name": "v9.9.9"}).encode())

        data = updater.fetch_latest(opener=opener, timeout=3)
        self.assertEqual(data["tag_name"], "v9.9.9")
        self.assertEqual(seen["url"], updater.RELEASES_API)
        self.assertIn(version.APP_NAME, seen["ua"])
        self.assertEqual(seen["timeout"], 3)

    def test_plan_picks_the_asset_for_each_platform(self):
        release = make_release()
        cases = (
            ("win32", {"kind": "exe", "appimage": False}, "SimplyMonitorGPU-Portable-9.9.9.exe", "a" * 64, "https://example/portable.exe"),
            ("linux", {"kind": "binary", "appimage": False}, "SimplyMonitorGPU-Linux-9.9.9", "b" * 64, "https://example/linux"),
            ("linux", {"kind": "appimage", "appimage": True}, "SimplyMonitorGPU-9.9.9-x86_64.AppImage", "c" * 64, "https://example/app.AppImage"),
        )
        for platform, target, name, digest, url in cases:
            plan = updater.plan_update(release, "1.0.0", target, platform=platform)
            self.assertEqual(plan["version"], "9.9.9")
            self.assertEqual(plan["name"], name)
            self.assertEqual(plan["sha256"], digest)
            self.assertEqual(plan["url"], url)
            self.assertEqual(plan["html_url"], "https://example/release")

    def test_plan_is_none_when_current_is_up_to_date(self):
        target = {"kind": "binary", "appimage": False}
        self.assertIsNone(updater.plan_update(make_release(tag="v1.0.8"), "1.0.8", target, platform="linux"))
        self.assertIsNone(updater.plan_update(make_release(tag="v1.0.7"), "1.0.8", target, platform="linux"))

    def test_plan_refuses_source_runs(self):
        with self.assertRaises(updater.UpdateError) as caught:
            updater.plan_update(make_release(), "1.0.0", None, platform="linux")
        self.assertIn("código-fonte", str(caught.exception))

    def test_plan_requires_the_matching_asset(self):
        with self.assertRaises(updater.UpdateError) as caught:
            updater.plan_update(
                make_release(assets=[]),
                "1.0.0",
                {"kind": "exe", "appimage": False},
                platform="win32",
            )
        self.assertIn("SimplyMonitorGPU-Portable-9.9.9.exe", str(caught.exception))

    def test_plan_requires_the_sha256_digest(self):
        assets = [
            {
                "name": "SimplyMonitorGPU-Portable-9.9.9.exe",
                "browser_download_url": "https://example/portable.exe",
            }
        ]
        with self.assertRaises(updater.UpdateError) as caught:
            updater.plan_update(
                make_release(assets=assets),
                "1.0.0",
                {"kind": "exe", "appimage": False},
                platform="win32",
            )
        self.assertIn("sha256", str(caught.exception))


class TargetTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.file = os.path.join(self.directory, "SimplyMonitorGPU")
        with open(self.file, "wb") as handle:
            handle.write(b"x")

    def tearDown(self):
        shutil.rmtree(self.directory, ignore_errors=True)

    def test_windows_frozen_is_exe(self):
        target = updater.detect_target(
            platform="win32", frozen=True, appimage="", executable=r"C:\Apps\SimplyMonitorGPU.exe"
        )
        self.assertEqual(
            target, {"kind": "exe", "path": r"C:\Apps\SimplyMonitorGPU.exe", "appimage": False}
        )

    def test_linux_appimage_uses_the_appimage_path(self):
        target = updater.detect_target(
            platform="linux",
            frozen=True,
            appimage=self.file,
            executable="/tmp/.mount_abc/usr/bin/simplymonitorgpu",
        )
        self.assertEqual(target, {"kind": "appimage", "path": self.file, "appimage": True})

    def test_linux_frozen_binary(self):
        target = updater.detect_target(
            platform="linux", frozen=True, appimage="", executable=self.file
        )
        self.assertEqual(target, {"kind": "binary", "path": self.file, "appimage": False})

    def test_source_run_has_no_target(self):
        self.assertIsNone(
            updater.detect_target(
                platform="linux", frozen=False, appimage="", executable=sys.executable
            )
        )
        self.assertIsNone(
            updater.detect_target(
                platform="win32", frozen=False, appimage="", executable="python.exe"
            )
        )

    def test_missing_appimage_file_falls_back(self):
        target = updater.detect_target(
            platform="linux", frozen=True, appimage=self.file + "-nao-existe", executable=self.file
        )
        self.assertEqual(target["kind"], "binary")


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.path = os.path.join(self.directory, "asset")

    def tearDown(self):
        shutil.rmtree(self.directory, ignore_errors=True)

    def opener_for(self, payload, url="https://example/asset"):
        def opener(request, timeout=None):
            self.assertEqual(request.full_url, url)
            return FakeResponse(payload)

        return opener

    def test_download_verifies_sha256(self):
        payload = b"conteudo novo " * 5000  # maior que um chunk
        digest = hashlib.sha256(payload).hexdigest()
        updater.download(
            "https://example/asset", self.path, digest.upper(), opener=self.opener_for(payload)
        )
        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), payload)

    def test_wrong_sha256_fails_and_removes_partial_file(self):
        payload = b"conteudo adulterado"
        with self.assertRaises(updater.UpdateError) as caught:
            updater.download(
                "https://example/asset", self.path, "0" * 64, opener=self.opener_for(payload)
            )
        self.assertIn("sha256", str(caught.exception))
        self.assertFalse(os.path.exists(self.path))

    def test_network_error_removes_partial_file(self):
        def opener(request, timeout=None):
            raise OSError("sem rede")

        with self.assertRaises(OSError):
            updater.download("https://example/asset", self.path, "0" * 64, opener=opener)
        self.assertFalse(os.path.exists(self.path))

    def test_download_reports_progress_with_content_length(self):
        payload = b"x" * (updater.CHUNK_SIZE * 3 + 10)
        digest = hashlib.sha256(payload).hexdigest()
        size = len(payload)
        seen = []

        def opener(request, timeout=None):
            return FakeResponse(payload, headers={"Content-Length": str(size)})

        updater.download(
            "https://example/asset",
            self.path,
            digest,
            opener=opener,
            progress=lambda done, total: seen.append((done, total)),
        )
        chunk = updater.CHUNK_SIZE
        self.assertEqual(
            [done for done, _ in seen], [0, chunk, 2 * chunk, 3 * chunk, size]
        )
        self.assertTrue(all(total == size for _, total in seen), seen)

    def test_download_progress_total_is_zero_without_content_length(self):
        payload = b"abc"
        digest = hashlib.sha256(payload).hexdigest()
        seen = []
        updater.download(
            "https://example/asset",
            self.path,
            digest,
            opener=self.opener_for(payload),
            progress=lambda done, total: seen.append((done, total)),
        )
        self.assertEqual(seen, [(0, 0), (3, 0)])

    def test_progress_callback_error_does_not_break_download(self):
        payload = b"conteudo " * 100
        digest = hashlib.sha256(payload).hexdigest()

        def bad_progress(done, total):
            raise RuntimeError("janela sumiu")

        updater.download(
            "https://example/asset",
            self.path,
            digest,
            opener=self.opener_for(payload),
            progress=bad_progress,
        )
        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), payload)

    def test_progress_text_and_percent(self):
        mb = 1024 * 1024
        self.assertEqual(updater.progress_text(0, 20 * mb), "0,0 MB / 20,0 MB (0%)")
        self.assertEqual(updater.progress_text(13 * mb, 20 * mb), "13,0 MB / 20,0 MB (65%)")
        self.assertEqual(updater.progress_text(mb // 2, 0), "0,5 MB baixados")
        self.assertIsNone(updater.progress_percent(10, 0))
        self.assertEqual(updater.progress_percent(30, 10), 100)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.directory, ignore_errors=True)

    def test_install_linux_replaces_and_marks_executable(self):
        target = os.path.join(self.directory, "SimplyMonitorGPU-Linux-1.0.8")
        with open(target, "wb") as handle:
            handle.write(b"antigo")
        downloaded = os.path.join(self.directory, ".update")
        with open(downloaded, "wb") as handle:
            handle.write(b"novo")

        updater.install_linux(target, downloaded)

        with open(target, "rb") as handle:
            self.assertEqual(handle.read(), b"novo")
        self.assertFalse(os.path.exists(downloaded))
        if sys.platform != "win32":
            self.assertTrue(os.access(target, os.X_OK))

    def test_linux_helper_waits_for_pid_and_quotes_path(self):
        script = updater.linux_helper_script("/home/u/Meu App/SimplyMonitorGPU.AppImage", 1234)
        self.assertIn("kill -0 1234", script)
        self.assertIn("exec '/home/u/Meu App/SimplyMonitorGPU.AppImage'", script)
        self.assertTrue(script.startswith("#!/bin/sh\n"))

    def test_windows_helper_script_waits_and_swaps(self):
        script = updater.windows_helper_script(
            r"C:\Apps\Bob's\SimplyMonitorGPU.exe", r"C:\Temp\new.exe", 4321
        )
        self.assertIn("Wait-Process -Id 4321", script)
        self.assertIn("Bob''s", script)  # aspas simples dobradas para o PowerShell
        self.assertIn(".old", script)
        self.assertIn("Move-Item -Force -LiteralPath $new -Destination $target", script)
        self.assertIn("Start-Process -FilePath $target", script)

    def test_cleanup_leftover_removes_old_file(self):
        target = os.path.join(self.directory, "SimplyMonitorGPU.exe")
        old = target + ".old"
        with open(old, "wb") as handle:
            handle.write(b"velho")
        updater.cleanup_leftover(target)
        self.assertFalse(os.path.exists(old))
        updater.cleanup_leftover(target)  # sem .old não falha


if __name__ == "__main__":
    unittest.main()
