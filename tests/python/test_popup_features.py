"""The popup's own features on the real QML, in one offscreen window: alerts
and the budget, used or left, the pace marker, the recap, projects, the update
dot, and everything of it without a mouse.

The desktop host is loaded with the demo envelope, so nothing is read from this
machine and nothing reaches the network."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

from _support import REPO, env_without_xdg

HAS_PYSIDE = importlib.util.find_spec("PySide6") is not None

SCRIPT = r"""
import importlib.util, json, sys, time

repo = sys.argv[1]
sys.path.insert(0, repo + "/hosts/desktop")
import app as host
from PySide6.QtCore import QMetaObject, QObject, Qt, QUrl
from PySide6.QtQml import QJSValue, QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

spec = importlib.util.spec_from_file_location("demo", repo + "/scripts/demo-envelope.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)
envelope = demo.envelope()
envelope["providers"][0]["quotaWindows"][1]["pct"] = 92
host._DEMO_ENVELOPE = json.dumps(envelope)
host.config.initialize_provider_defaults = lambda: {"providerDefaultsApplied": True, "providers": {"claude": True}}
sent = []
host.system_notify = lambda title, body: sent.append([title, body]) or True

app = QApplication([])
backend = host.Backend(False, offline=True)
engine = QQmlApplicationEngine()
warnings = []
engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
engine.rootContext().setContextProperty("backend", backend)
engine.load(QUrl.fromLocalFile(str(host.MAIN_QML)))
window = engine.rootObjects()[0]
window.setProperty("fixedHeight", 900)


def plain(value):
    return value.toVariant() if isinstance(value, QJSValue) else value


def wait(done, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if done():
            return True
        time.sleep(0.01)
    return False


def settle(ms=250):
    end = time.time() + ms / 1000
    wait(lambda: time.time() > end)


def tree(item):
    yield item
    for child in item.childItems():
        yield from tree(child)


def controls():
    # Every KeyFocus and native button on screen, by what it is called.
    found = {}
    for item in tree(window.contentItem()):
        if item.inherits("QQuickAbstractButton") and item.isVisible():
            found[item.property("text")] = item
        elif item.metaObject().indexOfProperty("rowLabel") >= 0 and item.isVisible():
            found[item.property("name") or item.property("rowLabel")] = item
    return found


def texts():
    shown = [i for i in tree(window.contentItem()) if i.isVisible() and i.metaObject().className().startswith("QQuickText")]
    return [i.property("text") for i in shown if i.property("text")]


def named(name):
    return [i for i in tree(window.contentItem()) if i.objectName() == name and i.isVisible()]


def stage(**settings):
    window.setProperty("settings", {**base, **settings})
    settle()


def press(name, key=Qt.Key_Return):
    controls()[name].forceActiveFocus(Qt.TabFocusReason)
    QTest.keyClick(window, key)
    settle()


out = {}
state = next(o for o in window.findChildren(QObject) if o.metaObject().indexOfProperty("alertOptions") >= 0)
window.show()
window.requestActivate()
wait(lambda: state.property("liveSnapshotSeen") and state.property("memoryLoaded"))
settle(500)
base = plain(window.property("settings"))
base = {**base, "overviewEnabled": True, "spendEnabled": True, "sessionsEnabled": True}

# As installed: nothing is sent, and percentages say what is used.
stage()
out["defaults"] = {
    "alerts": plain(state.property("alertOptions"))["enabled"],
    "showLeft": state.property("showLeft"),
    "budget": plain(state.property("budget")),
    "syncFolder": state.property("syncFolder"),
    "sent": list(sent),
}
window.setProperty("activeId", "claude")
settle()
out["used"] = [t for t in texts() if t.endswith("%") or t.endswith("% left")]
stage(showLeft=True)
out["left"] = [t for t in texts() if t.endswith("%") or t.endswith("% left")]
stage()

# Keys: a tab by number, then the controls themselves.
QTest.keyClick(window, Qt.Key_1)
settle()
out["key1"] = window.property("activeId")
out["recap"] = "Your week" in texts()
press("Dismiss")
out["recapDismissed"] = "Your week" not in texts()
QTest.keyClick(window, Qt.Key_2)
settle()
out["key2"] = window.property("activeId")
press("Projects", Qt.Key_Space)
out["projects"] = [t for t in texts() if t in ("tidesi", "homelab", "website", "No folder known")]

# Tab walks through more than one control and never gets stuck.
seen = []
for _ in range(8):
    QTest.keyClick(window, Qt.Key_Tab)
    app.processEvents()
    item = window.activeFocusItem()
    seen.append(item.property("name") if item else None)
out["tabbed"] = seen

press("Settings")
out["settingsOpen"] = window.property("showSettings")
# Digits belong to the settings now, not to the tabs.
QTest.keyClick(window, Qt.Key_1)
out["key1InSettings"] = window.property("activeId")
unnamed = {}
for section in host.SETTINGS_SECTIONS:
    window.setProperty("settingsSection", section)
    settle()
    unnamed[section] = "" in controls()
out["unnamed"] = [section for section, found in unnamed.items() if found]

window.setProperty("settingsSection", "alerts")
settle()
press("Quota alerts", Qt.Key_Space)
out["alertsOn"] = plain(window.property("settings")).get("alerts")
wait(lambda: False, 0.3)
out["firstAlerts"] = list(sent)
state.setProperty("nowTick", time.time() * 1000)
QMetaObject.invokeMethod(state, "checkAlerts")
settle()
out["repeated"] = len(sent) - len(out["firstAlerts"])
press("Red from", Qt.Key_Down)
out["critical"] = plain(window.property("settings"))["alerts"].get("critical")

window.setProperty("showSettings", False)
sent.clear()
stage(budget={"monthlyUSD": 0.01}, alerts={"enabled": True})
QMetaObject.invokeMethod(state, "checkAlerts")
settle()
out["budgetAlert"] = [title for title, _ in sent]

out["dotBefore"] = len(named("updateDot"))
state.setProperty("ownMemory", {"updateCheck": {"at": 1, "latest": "99.0.0"}})
settle()
out["dot"] = len(named("updateDot"))
stage(updateChecks=False)
out["dotOff"] = len(named("updateDot"))

out["warnings"] = sorted(set(warnings))
print(json.dumps(out))
sys.stdout.flush()
import os
os._exit(0)
"""


@unittest.skipUnless(HAS_PYSIDE, "PySide6 not installed")
class PopupFeaturesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as home:
            script = os.path.join(home, "popup.py")
            with open(script, "w", encoding="utf-8") as fh:
                fh.write(SCRIPT)
            env = env_without_xdg(
                HOME=home,
                USERPROFILE=home,
                APPDATA=os.path.join(home, "roaming"),
                LOCALAPPDATA=os.path.join(home, "local"),
                TIDESI_CONFIG=os.path.join(home, "settings.json"),
                QT_QPA_PLATFORM="offscreen",
                QT_QUICK_BACKEND="software",
                LC_ALL="C.UTF-8",
                LANGUAGE="en",
            )
            proc = subprocess.run([sys.executable, script, REPO], env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
        if proc.returncode != 0 or not proc.stdout.strip():
            raise AssertionError(proc.stdout + proc.stderr)
        cls.out = json.loads(proc.stdout.strip().splitlines()[-1])

    def test_no_qml_warnings(self):
        self.assertEqual(self.out["warnings"], [])

    def test_everything_optional_is_off_as_installed(self):
        self.assertEqual(self.out["defaults"], {"alerts": False, "showLeft": False, "budget": None, "syncFolder": "", "sent": []})

    def test_left_only_when_switched_on(self):
        self.assertIn("23%", self.out["used"])
        self.assertFalse([t for t in self.out["used"] if "left" in t])
        self.assertIn("77% left", self.out["left"])

    def test_number_keys_open_tabs_but_not_from_the_settings(self):
        self.assertEqual((self.out["key1"], self.out["key2"]), ("overview", "spend"))
        self.assertTrue(self.out["settingsOpen"])
        self.assertEqual(self.out["key1InSettings"], "spend")

    def test_recap_shows_until_dismissed(self):
        self.assertTrue(self.out["recap"])
        self.assertTrue(self.out["recapDismissed"])

    def test_projects_view(self):
        self.assertEqual(self.out["projects"], ["tidesi", "homelab", "website", "No folder known"])

    def test_tab_moves_on_through_named_controls(self):
        self.assertTrue(all(self.out["tabbed"]), self.out["tabbed"])
        self.assertGreater(len(set(self.out["tabbed"])), 5, self.out["tabbed"])

    def test_every_settings_control_has_a_name(self):
        self.assertEqual(self.out["unnamed"], [])

    def test_alerts_from_the_keyboard_and_only_once(self):
        self.assertEqual(self.out["alertsOn"], {"enabled": True})
        self.assertEqual([title for title, _ in self.out["firstAlerts"]], ["Claude · 7-day window at 92%"])
        self.assertEqual(self.out["repeated"], 0)

    def test_arrow_keys_move_a_limit(self):
        self.assertEqual(self.out["critical"], 85)

    def test_going_over_the_budget_is_an_alert(self):
        self.assertIn("Over your API budget", self.out["budgetAlert"])

    def test_update_dot(self):
        self.assertEqual((self.out["dotBefore"], self.out["dot"], self.out["dotOff"]), (0, 1, 0))


if __name__ == "__main__":
    unittest.main()
