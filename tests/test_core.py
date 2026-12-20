"""Testes das partes puras do app (sem Tkinter, sem Windows).

Rodam em qualquer plataforma: ``python -m unittest discover -s tests``.
"""

import json
import os
import re
import shutil
import struct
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
        self.assertEqual(system_info.display_label("/"), "/")
        self.assertEqual(system_info.display_label("/home"), "home")
        self.assertEqual(system_info.display_label("/run/media/bob/SSD"), "SSD")
        self.assertEqual(system_info.display_label(""), "")


class LinuxDiskTests(unittest.TestCase):
    """Montagens típicas de uma instalação Arch/CachyOS/EndeavourOS com btrfs."""

    def partitions(self):
        return [
            SimpleNamespace(mountpoint="/", device="/dev/nvme0n1p2", opts="rw,relatime", fstype="btrfs"),
            SimpleNamespace(mountpoint="/home", device="/dev/nvme0n1p2", opts="rw,subvol=/@home", fstype="btrfs"),
            SimpleNamespace(mountpoint="/boot/efi", device="/dev/nvme0n1p1", opts="rw", fstype="vfat"),
            SimpleNamespace(mountpoint="/snap/core/123", device="/dev/loop0", opts="ro", fstype="squashfs"),
            SimpleNamespace(mountpoint="/var/lib/docker/overlay2/x", device="overlay", opts="rw", fstype="overlay"),
            SimpleNamespace(mountpoint="/run/media/bob/SSD", device="/dev/sda1", opts="rw", fstype="exfat"),
        ]

    def test_keeps_real_units_and_drops_duplicates(self):
        disks = system_info.local_disks(self.partitions(), lambda path: True)
        self.assertEqual(list(disks), ["/", "/run/media/bob/SSD"])
        self.assertEqual(disks["/"], "/")
        self.assertEqual(disks["/run/media/bob/SSD"], "SSD")

    def test_removable_unit_is_skipped_when_unreadable(self):
        disks = system_info.local_disks(
            self.partitions(), lambda path: path != "/run/media/bob/SSD"
        )
        self.assertEqual(list(disks), ["/"])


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


class LinuxSensorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.directory, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.directory, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_percent_value(self):
        self.assertEqual(system_info.percent_value("42"), 42.0)
        self.assertEqual(system_info.percent_value("7,5"), 7.5)
        self.assertEqual(system_info.percent_value("100"), 100.0)
        self.assertIsNone(system_info.percent_value("101"))
        self.assertIsNone(system_info.percent_value(""))

    def test_millidegrees(self):
        self.assertEqual(system_info.celsius_from_millidegrees("45000\n"), 45.0)
        self.assertIsNone(system_info.celsius_from_millidegrees("0"))
        self.assertIsNone(system_info.celsius_from_millidegrees(""))

    def test_vram_from_sysfs_and_nvidia_smi(self):
        self.assertAlmostEqual(system_info.vram_gb_from_bytes_text("8589934592"), 8.0)
        self.assertAlmostEqual(system_info.vram_gb_from_mib("8192"), 8.0)
        self.assertAlmostEqual(system_info.linux_gpu_memory_gb(paths=[], smi_output="8192"), 8.0)
        self.assertIsNone(system_info.linux_gpu_memory_gb(paths=[], smi_output=""))

    def test_vram_prefers_sysfs_over_nvidia_smi(self):
        path = self.write("mem_info_vram_total", "17179869184")
        self.assertAlmostEqual(
            system_info.linux_gpu_memory_gb(paths=[path], smi_output="8192"), 16.0
        )

    @unittest.skipUnless(sys.platform == "linux", "lê arquivos do sysfs")
    def test_reads_usage_and_temperature_files(self):
        usage = [self.write("busy0", "37"), self.write("busy1", "64")]
        self.assertEqual(system_info.read_gpu_usage_percent(paths=usage), 64.0)
        self.assertIsNone(system_info.read_gpu_usage_percent(paths=[]))

        temps = [self.write("temp0", "52000"), self.write("temp1", "61000")]
        self.assertEqual(system_info.read_gpu_temperature(paths=temps), 61.0)
        self.assertIsNone(system_info.read_gpu_temperature(paths=[]))

    def test_pick_cpu_temperature_prefers_cpu_sensors(self):
        sensors = {
            "nvme": [SimpleNamespace(current=70.0)],
            "k10temp": [SimpleNamespace(current=45.0), SimpleNamespace(current=61.0)],
        }
        self.assertEqual(system_info.pick_cpu_temperature(sensors), 61.0)
        self.assertEqual(
            system_info.pick_cpu_temperature({"acpitz": [SimpleNamespace(current=38.0)]}),
            38.0,
        )
        self.assertIsNone(system_info.pick_cpu_temperature({}))
        self.assertIsNone(system_info.pick_cpu_temperature(None))

    def test_pick_font(self):
        self.assertEqual(system_info.pick_font(["Segoe UI", "Noto Sans"]), "Segoe UI")
        self.assertEqual(system_info.pick_font(["Noto Sans"]), "Noto Sans")
        self.assertEqual(system_info.pick_font([]), "TkDefaultFont")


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


class IconTests(unittest.TestCase):
    """O ícone precisa existir em todos os formatos usados no Windows e no Linux."""

    def read(self, relative):
        with open(os.path.join(ROOT, relative), "rb") as handle:
            return handle.read()

    def test_png_is_1024_square(self):
        data = self.read(os.path.join("assets", "icon.png"))
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack(">II", data[16:24])
        self.assertEqual((width, height), (1024, 1024))

    def test_ico_has_all_windows_sizes(self):
        data = self.read(os.path.join("assets", "icon.ico"))
        reserved, kind, count = struct.unpack("<HHH", data[:6])
        self.assertEqual((reserved, kind), (0, 1))
        sizes = []
        for index in range(count):
            entry = data[6 + index * 16 : 6 + (index + 1) * 16]
            width, height = entry[0] or 256, entry[1] or 256
            sizes.append((width, height))
            self.assertEqual(width, height)
        self.assertEqual(
            sorted(sizes),
            [(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)],
        )

    def test_hicolor_pngs_match_their_names(self):
        for size in (16, 24, 32, 48, 64, 128, 256, 512):
            data = self.read(os.path.join("assets", "icons", f"icon-{size}.png"))
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", data[16:24])
            self.assertEqual((width, height), (size, size), size)

    def test_installer_and_builds_use_the_icons(self):
        iss = self.read(os.path.join("installer", "SimplyMonitorGPU.iss")).decode("utf-8")
        build = self.read(os.path.join(".github", "workflows", "build.yml")).decode("utf-8")
        linux = self.read(os.path.join(".github", "workflows", "linux.yml")).decode("utf-8")
        appimage = self.read(os.path.join("packaging", "linux", "build_appimage.sh")).decode("utf-8")
        install = self.read(os.path.join("packaging", "linux", "install.sh")).decode("utf-8")
        self.assertIn("SetupIconFile=..\\assets\\icon.ico", iss)
        self.assertIn("--icon assets/icon.ico", build)
        self.assertIn('--add-data "assets/icon.png:assets"', linux)
        self.assertIn("--collect-submodules pystray", linux)
        self.assertIn("assets/icons/icon-*.png", appimage)
        self.assertIn("assets/icons/icon-*.png", install)
        self.assertIn("Icon=simplymonitorgpu", appimage)
        self.assertIn("Icon=simplymonitorgpu", install)

    def test_linux_install_copies_every_module_it_imports(self):
        install = self.read(os.path.join("packaging", "linux", "install.sh")).decode("utf-8")
        for module in ("monitorGPU", "themes", "settings", "system_info", "updater", "version"):
            self.assertIn(f'"$ROOT"/{module}.py', install)


class MissingXLibraryTests(unittest.TestCase):
    """O aviso precisa dizer a biblioteca que falta e o comando pacman."""

    def message(self, error):
        return system_info.missing_x_libraries_message(
            error, "/home/u/SimplyMonitorGPU-Linux-1.0.5", "SimplyMonitorGPU", "1.0.5"
        )

    def test_finds_package_for_libxcb(self):
        error = ImportError(
            "libxcb.so.1: cannot open shared object file: No such file or directory"
        )
        self.assertEqual(system_info.missing_x_libraries(error), ["libxcb"])

    def test_maps_several_libraries_without_repeating(self):
        error = ImportError("libX11.so.6: missing, then libxcb.so.1: missing, libX11.so.6")
        self.assertEqual(system_info.missing_x_libraries(error), ["libx11", "libxcb"])

    def test_unknown_error_has_no_package(self):
        self.assertEqual(system_info.missing_x_libraries(ImportError("boom")), [])

    def test_message_points_to_the_missing_library_and_ldd(self):
        text = self.message(ImportError("libxcb.so.1: cannot open shared object file"))
        self.assertIn("sudo pacman -S libxcb\n", text)
        self.assertIn('/home/u/SimplyMonitorGPU-Linux-1.0.5', text)
        self.assertIn("grep \"not found\"", text)
        self.assertIn("xorg-xwayland", text)
        self.assertNotIn("Traceback", text)

    def test_message_for_missing_tkinter_module(self):
        text = self.message(ImportError("No module named 'tkinter'"))
        self.assertIn("sudo pacman -S tk\n", text)

    def test_message_for_unknown_library_lists_all_packages(self):
        text = self.message(ImportError("libxpms.so.9: cannot open shared object file"))
        self.assertIn(system_info.X_LIBRARIES_COMMAND, text)


if __name__ == "__main__":
    unittest.main()
