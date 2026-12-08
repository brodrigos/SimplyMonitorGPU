"""Testes das partes puras do app (sem Tkinter, sem Windows).

Rodam em qualquer plataforma: ``python -m unittest discover -s tests``.
"""

import json
import os
import re
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import settings
import system_info
import themes
import version
from tools import make_version_files


class DiskTests(unittest.TestCase):
    def partitions(self):
        return [
            SimpleNamespace(mountpoint="C:\\", opts="rw,fixed", fstype="NTFS"),
            SimpleNamespace(mountpoint="D:\\", opts="rw,removable", fstype="exFAT"),
            SimpleNamespace(mountpoint="E:\\", opts="rw,cdrom", fstype="CDFS"),
            SimpleNamespace(mountpoint="F:\\", opts="rw,fixed", fstype=""),
            SimpleNamespace(mountpoint="G:\\", opts="rw,fixed", fstype="NTFS"),
        ]

    def test_filters_cdrom_empty_fstype_and_unreadable(self):
        disks = system_info.local_disks(
            self.partitions(), lambda path: path != "G:\\"
        )
        self.assertEqual(list(disks), ["C:\\", "D:\\"])
        self.assertEqual(disks["C:\\"], "C:")

    def test_usage_error_is_skipped(self):
        def usage(path):
            raise OSError("unidade removida")

        self.assertEqual(system_info.local_disks(self.partitions(), usage), {})

    def test_missing_mountpoint_is_skipped(self):
        disks = system_info.local_disks(
            [SimpleNamespace(opts="rw,fixed", fstype="NTFS")], lambda path: True
        )
        self.assertEqual(disks, {})

    def test_display_label(self):
        self.assertEqual(system_info.display_label("C:\\"), "C:")
        self.assertEqual(system_info.display_label("/home"), "/home")


class SizeFormatTests(unittest.TestCase):
    def test_gigabytes_and_terabytes(self):
        self.assertEqual(system_info.format_size(512 * 1024**3), "512 GB")
        self.assertEqual(system_info.format_size(int(1.5 * 1024**4)), "1.5 TB")
        self.assertEqual(system_info.format_size(2 * 1024**4), "2.0 TB")
        self.assertEqual(system_info.format_size(120 * 1024**3), "120 GB")

    def test_empty_values(self):
        for value in (None, 0, -1, ""):
            self.assertEqual(system_info.format_size(value), "")


class PositionTests(unittest.TestCase):
    bounds = (0, 0, 1920, 1080)

    def test_keeps_valid_position(self):
        self.assertEqual(
            system_info.clamp_position(100, 200, 230, 160, self.bounds), (100, 200)
        )

    def test_pulls_back_from_right_and_bottom(self):
        x, y = system_info.clamp_position(5000, 5000, 230, 160, self.bounds)
        self.assertLessEqual(x, 1920 - system_info.MIN_VISIBLE)
        self.assertLessEqual(y, 1080 - system_info.MIN_VISIBLE)

    def test_keeps_window_reachable_when_far_left(self):
        x, _y = system_info.clamp_position(-9000, 10, 230, 160, self.bounds)
        self.assertGreaterEqual(x + 230, system_info.MIN_VISIBLE)

    def test_multimonitor_negative_origin(self):
        bounds = (-1920, 0, 1920, 1080)
        self.assertEqual(
            system_info.clamp_position(-1500, 100, 230, 160, bounds), (-1500, 100)
        )

    def test_degenerate_bounds(self):
        self.assertEqual(system_info.clamp_position(5, 6, 100, 100, (0, 0, 0, 0)), (5, 6))

    def test_default_position_is_top_right(self):
        x, y = system_info.default_position(230, self.bounds)
        self.assertEqual(x, 1920 - 230 - 20)
        self.assertEqual(y, 20)


class VersionTests(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(system_info.parse_version("v1.0.10"), (1, 0, 10))
        self.assertEqual(system_info.parse_version("1.0.2-beta"), (1, 0, 2))
        self.assertEqual(system_info.parse_version(""), ())

    def test_is_newer_compares_numerically(self):
        self.assertTrue(system_info.is_newer("1.0.10", "1.0.9"))
        self.assertFalse(system_info.is_newer("1.0.2", "1.0.2"))
        self.assertFalse(system_info.is_newer("1.0.2", "1.0.3"))
        self.assertTrue(system_info.is_newer("1.1", "1.0.9"))
        self.assertFalse(system_info.is_newer("", "1.0.3"))

    def test_tag_version(self):
        self.assertEqual(system_info.tag_version("v1.0.3"), "1.0.3")
        self.assertEqual(system_info.tag_version(" 1.0.3 "), "1.0.3")

    def test_version_tuple_has_four_parts(self):
        self.assertEqual(len(version.VERSION_TUPLE), 4)
        self.assertEqual(version.VERSION_TUPLE[0], 1)


class VramTests(unittest.TestCase):
    def test_no_value(self):
        self.assertIsNone(system_info.vram_gb_from_registry(""))
        self.assertIsNone(system_info.vram_gb_from_registry("abc"))
        self.assertIsNone(system_info.gib_from_bytes(0))

    def test_gigabytes_from_registry(self):
        self.assertAlmostEqual(
            system_info.vram_gb_from_registry("17179869184"), 16.0
        )


class ThemeTests(unittest.TestCase):
    def test_every_theme_is_complete(self):
        for key in themes.keys():
            theme = themes.get(key)
            self.assertEqual(theme.key, key)
            self.assertTrue(theme.label)
            for field in ("bg", "bg_alt", "border", "text", "muted"):
                value = getattr(theme, field)
                self.assertRegex(value, r"^#[0-9a-fA-F]{6}$", f"{key}.{field}")
            self.assertTrue(0 < theme.alpha <= 1.0, key)
            self.assertGreater(theme.width, 100, key)
            self.assertGreater(theme.bar_height, 0, key)
            self.assertGreaterEqual(theme.font_size, 6, key)
            self.assertEqual(len(theme.level_colors), 3, key)

    def test_accents_cover_every_metric(self):
        for key in themes.keys():
            theme = themes.get(key)
            self.assertEqual(set(theme.accents), set(themes.METRIC_KEYS), key)

    def test_theme_has_decorative_variation(self):
        layouts = {
            (theme.bar_height, theme.sparkline, theme.show_labels)
            for theme in (themes.get(key) for key in themes.keys())
        }
        self.assertGreaterEqual(len(layouts), 4)

    def test_unknown_theme_falls_back(self):
        self.assertEqual(themes.get("nao-existe").key, themes.DEFAULT_THEME)
        self.assertEqual(themes.get(None).key, themes.DEFAULT_THEME)

    def test_disk_levels_are_green_yellow_red(self):
        for key in themes.keys():
            theme = themes.get(key)
            green, yellow, red = theme.level_colors
            self.assertEqual(theme.level_color(0), green, key)
            self.assertEqual(theme.level_color(49.9), green, key)
            self.assertEqual(theme.level_color(50), yellow, key)
            self.assertEqual(theme.level_color(80), yellow, key)
            self.assertEqual(theme.level_color(80.1), red, key)
            self.assertEqual(theme.level_color(100), red, key)
            self.assertEqual(len({green, yellow, red}), 3, key)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.path = os.path.join(self.directory, "config.json")

    def tearDown(self):
        for name in os.listdir(self.directory):
            os.unlink(os.path.join(self.directory, name))
        os.rmdir(self.directory)

    def test_defaults_when_file_is_missing(self):
        self.assertEqual(settings.load(self.path), settings.DEFAULTS)

    def test_roundtrip(self):
        settings.save(self.path, theme="neon", x=10, y=-20)
        self.assertEqual(settings.load(self.path), {"theme": "neon", "x": 10, "y": -20})

    def test_save_keeps_previous_values(self):
        settings.save(self.path, theme="vidro", x=1, y=2)
        settings.save(self.path, x=7)
        data = settings.load(self.path)
        self.assertEqual((data["theme"], data["x"], data["y"]), ("vidro", 7, 2))

    def test_corrupt_file_falls_back_to_defaults(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{nao é json")
        self.assertEqual(settings.load(self.path), settings.DEFAULTS)

    def test_invalid_types_are_discarded(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"theme": 3, "x": "10", "y": True}, handle)
        self.assertEqual(settings.load(self.path), settings.DEFAULTS)

    def test_unwritable_path_does_not_raise(self):
        blocker = os.path.join(self.directory, "arquivo")
        with open(blocker, "w", encoding="utf-8") as handle:
            handle.write("x")
        settings.save(os.path.join(blocker, "config.json"), theme="neon")


class ReleaseConsistencyTests(unittest.TestCase):
    """Impede que a versão do instalador volte a divergir da tag."""

    def iss_path(self):
        return os.path.join(ROOT, "installer", "SimplyMonitorGPU.iss")

    def test_installer_fallback_matches_version_module(self):
        with open(self.iss_path(), encoding="utf-8") as handle:
            content = handle.read()
        fallback = re.search(r'#\s*define AppVersion\s+"([^"]+)"', content)
        self.assertIsNotNone(fallback)
        self.assertEqual(fallback.group(1), version.__version__)

    def test_installer_output_has_the_version_in_the_name(self):
        with open(self.iss_path(), encoding="utf-8") as handle:
            content = handle.read()
        self.assertIn("OutputBaseFilename=SimplyMonitorGPU-Setup-{#AppVersion}", content)

    def test_installer_has_no_hardcoded_version_info(self):
        with open(self.iss_path(), encoding="utf-8") as handle:
            content = handle.read()
        self.assertIn("VersionInfoVersion={#AppVersion}.0", content)
        self.assertNotRegex(content, r"VersionInfoVersion=\d")

    def test_version_file_generation(self):
        rendered = make_version_files.render()
        self.assertIn(str(version.VERSION_TUPLE), rendered)
        four = ".".join(str(part) for part in make_version_files.file_version_tuple())
        # PyInstaller e Inno Setup precisam reportar a mesma string (x.y.z.0).
        self.assertEqual(rendered.count(f"'{four}'"), 2, rendered)
        self.assertIn("VSVersionInfo", rendered)

    def test_version_file_is_valid_python(self):
        compile(make_version_files.render(), "<version-file>", "exec")


if __name__ == "__main__":
    unittest.main()
