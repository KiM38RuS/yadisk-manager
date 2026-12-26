"""Клик по иконке трея должен разворачивать свёрнутое окно Менеджера."""

import os

import pytest


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _tray_window():
    from PySide6.QtWidgets import QWidget
    import ui

    class TrayWindow(QWidget):
        def _restore_log_with_manager(self):
            pass

        def _tray_show(self):
            ui.MainWindow._tray_show(self)

    return TrayWindow()


def test_tray_show_restores_minimized_window(qapp):
    from PySide6.QtWidgets import QSystemTrayIcon
    import ui

    w = _tray_window()
    try:
        w.show()
        qapp.processEvents()
        w.showMinimized()
        qapp.processEvents()
        assert w.isMinimized()

        ui.MainWindow._tray_activated(
            w, QSystemTrayIcon.ActivationReason.Trigger)
        qapp.processEvents()

        assert not w.isMinimized()
        assert w.isVisible()
    finally:
        w.close()


def test_tray_show_keeps_maximized_state(qapp):
    w = _tray_window()
    try:
        w.showMaximized()
        qapp.processEvents()
        w.showMinimized()
        qapp.processEvents()
        assert w.isMinimized()

        w._tray_show()
        qapp.processEvents()

        assert not w.isMinimized()
        assert w.isMaximized()
        assert w.isVisible()
    finally:
        w.close()


def test_tray_show_opens_hidden_window(qapp):
    w = _tray_window()
    try:
        assert not w.isVisible()

        w._tray_show()
        qapp.processEvents()

        assert w.isVisible()
        assert not w.isMinimized()
    finally:
        w.close()
