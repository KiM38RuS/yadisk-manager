
"""Tray icon must not appear during offscreen/test runs (PLANS inbox)."""
import os
import sys
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
import db, disk_api, ui


def _app():
    return QApplication.instance() or QApplication([])


def _make_window():
    _app()
    database = db.Database(":memory:")
    api = disk_api.YaDiskAPI.__new__(disk_api.YaDiskAPI)
    api._session = MagicMock()
    patches = [
        patch.object(ui.MainWindow, "_initial_load"),
        patch.object(ui.MainWindow, "_init_updates"),
        patch.object(ui.MainWindow, "_init_watcher"),
        patch.object(ui.MainWindow, "_check_cache_dir"),
        patch.object(ui.MainWindow, "_check_connectivity"),
    ]
    started = [p.start() for p in patches]
    try:
        win = ui.MainWindow(api, database)
    finally:
        for p in patches:
            p.stop()
    return win


def test_tray_not_shown_on_offscreen():
    with patch.object(ui.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True), \
         patch.object(ui.QSystemTrayIcon, "show") as show_mock:
        win = _make_window()
        try:
            assert show_mock.call_count == 0
            # tray exists but hidden
            assert hasattr(win, "_tray")
            assert win._tray.isVisible() is False
        finally:
            win.deleteLater()


def test_notify_noop_when_tray_hidden():
    with patch.object(ui.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True), \
         patch.object(ui.QSystemTrayIcon, "show"):
        win = _make_window()
        try:
            with patch.object(win._tray, "showMessage") as msg:
                win._tray.showMessage = msg
                win._notify("t", "m")
                msg.assert_not_called()
        finally:
            win.deleteLater()
