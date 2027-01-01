"""Pieces of the tray app that need no window: putting the environment back
after a refresh, and the single-instance name. Needs PySide6 (app.py imports
it), but no display."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from _support import REPO

HAS_PYSIDE = importlib.util.find_spec("PySide6") is not None

if HAS_PYSIDE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, os.path.join(REPO, "hosts", "desktop"))
    import app

KEYS = ("TIDESI_TEST_ADDED", "TIDESI_TEST_CHANGED", "TIDESI_TEST_REMOVED")


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed")
class RestoreEnvironTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(lambda: [os.environ.pop(key, None) for key in KEYS])

    def test_puts_back_only_what_changed(self):
        os.environ["TIDESI_TEST_CHANGED"] = "old"
        os.environ["TIDESI_TEST_REMOVED"] = "kept"
        saved = dict(os.environ)
        # What a refresh does: the settings' keys exported, one cleared.
        os.environ["TIDESI_TEST_ADDED"] = "1"
        os.environ["TIDESI_TEST_CHANGED"] = "new"
        del os.environ["TIDESI_TEST_REMOVED"]

        deleted = []
        real_delitem = type(os.environ).__delitem__

        def spy(env, key):
            deleted.append(key)
            real_delitem(env, key)

        with mock.patch.object(type(os.environ), "__delitem__", spy):
            app._restore_environ(saved)

        self.assertEqual(dict(os.environ), saved)
        # PATH and the rest were never taken away, not even for a moment.
        self.assertEqual(deleted, ["TIDESI_TEST_ADDED"])


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed")
class CosmicPlatformTest(unittest.TestCase):
    def pick(self, layer_shell, **env):
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(app, "_has_layer_shell_qml", return_value=layer_shell),
        ):
            return app._cosmic_platform()

    def test_layer_shell_needs_wayland_and_the_module(self):
        both = {"WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"}
        self.assertEqual(self.pick(True, **both), "wayland")
        self.assertEqual(self.pick(False, **both), "xcb")
        self.assertEqual(self.pick(True, DISPLAY=":0"), "xcb")
        self.assertIsNone(self.pick(False, WAYLAND_DISPLAY="wayland-1"))

    def test_finds_the_module_on_the_import_path(self):
        with tempfile.TemporaryDirectory() as root:
            module = os.path.join(root, "org", "kde", "layershell")
            os.makedirs(module)
            env = {"QML_IMPORT_PATH": root, "QML2_IMPORT_PATH": ""}
            with mock.patch.dict(os.environ, env), mock.patch.object(app.QLibraryInfo, "path", return_value=""):
                self.assertFalse(app._has_layer_shell_qml())
                with open(os.path.join(module, "qmldir"), "w", encoding="utf-8"):
                    pass
                self.assertTrue(app._has_layer_shell_qml())


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed")
class CosmicPublishTest(unittest.TestCase):
    def test_writes_a_group_per_provider(self):
        state = {
            "icon": "file:///icons/kiro.svg",
            "slots": [{"pct": 9}],
            "groups": [
                {"icon": "file:///icons/kiro.svg", "slots": [{"pct": 9}]},
                {"icon": "", "slots": [{"pct": 10}]},
            ],
        }
        with tempfile.TemporaryDirectory() as root:
            target = os.path.join(root, "pill.json")
            with mock.patch.object(app, "COSMIC_STATE", target):
                app.CosmicHost._publish(app.CosmicHost.__new__(app.CosmicHost), json.dumps(state))
            with open(target, encoding="utf-8") as fh:
                written = json.load(fh)
        self.assertEqual(os.path.basename(written["icon"]), "kiro-symbolic.svg")
        self.assertEqual([s["pct"] for s in written["slots"]], [9])
        self.assertEqual(
            [(os.path.basename(g["icon"]), g["slots"][0]["pct"]) for g in written["groups"]],
            [("kiro-symbolic.svg", 9), (app.ICON_PATH.name, 10)],
        )


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed")
class ServerNameTest(unittest.TestCase):
    def test_one_per_user(self):
        self.assertRegex(app.SERVER_NAME, r"^tidesi-tray(-[A-Za-z0-9_.-]+)?$")
        with mock.patch("getpass.getuser", return_value="Jane Doe\\x"):
            self.assertEqual(app._server_name(), "tidesi-tray-Jane_Doe_x")

    def test_without_a_user_name(self):
        with mock.patch("getpass.getuser", side_effect=OSError):
            self.assertEqual(app._server_name(), "tidesi-tray")


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed")
class CatalogTest(unittest.TestCase):
    """Which translate/*.po Main.qml gets to parse."""

    def test_the_setting_wins_over_the_environment(self):
        with mock.patch.dict(os.environ, {"LANGUAGE": "en"}):
            self.assertIn('msgstr "Paramètres"', app.catalog_text("fr"))

    def test_follows_language_when_nothing_is_chosen(self):
        with mock.patch.dict(os.environ, {"LANGUAGE": "fr_FR:en"}):
            self.assertIn("Language: fr", app.catalog_text(""))

    def test_english_and_odd_names_have_no_catalog(self):
        self.assertEqual(app.catalog_text("en"), "")
        self.assertEqual(app.catalog_text("../fr"), "")

    def test_lists_the_catalogs_present(self):
        self.assertIn("fr", app.catalog_languages())


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed")
class NotifyTest(unittest.TestCase):
    def on(self, macos=False, windows=False, notify_send=None):
        for target, value in ((app.paths, {"IS_MACOS": macos, "IS_WINDOWS": windows}), (app.shutil, {"which": lambda name: notify_send})):
            patch = mock.patch.multiple(target, **value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_linux_escapes_the_body_and_never_reads_it_as_an_option(self):
        self.on(notify_send="/usr/bin/notify-send")
        command = app.notify_command("--title", "<b> & co")
        self.assertEqual(command[-3:], ["--", "--title", "&lt;b&gt; &amp; co"])

    def test_macos_passes_the_text_as_arguments_not_as_script(self):
        self.on(macos=True)
        command = app.notify_command('a" & do shell script "x', "body")
        self.assertEqual(command[0], "osascript")
        self.assertNotIn("shell", command[2])
        self.assertEqual(command[3:], ['a" & do shell script "x', "body"])

    def test_the_tray_icon_does_it_where_no_command_can(self):
        self.on(windows=True, notify_send="/usr/bin/notify-send")
        self.assertIsNone(app.notify_command("t", "b"))
        self.assertFalse(app.system_notify("t", "b"))


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed")
class LimitsTest(unittest.TestCase):
    def test_colours_follow_the_limits_from_the_settings(self):
        self.assertEqual([app._text_colour(v) for v in (69, 70, 90)], ["", app._WARNING, app._DANGER])
        self.assertEqual([app._text_colour(v, 50, 60) for v in (49, 50, 60)], ["", app._WARNING, app._DANGER])


if __name__ == "__main__":
    unittest.main()
