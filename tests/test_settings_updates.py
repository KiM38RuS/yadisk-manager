"""Редизайн настроек: 4 вкладки и вкладка «Обновления» (PLANS 8.1)."""

import json
import os
import time
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import pytest


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def fake_check_thread(monkeypatch):
    """Подменить QThread проверки обновлений управляемым сигналом."""
    from PySide6.QtCore import QObject, Signal
    import ui_dialogs

    class FakeCheckThread(QObject):
        finished = Signal(object, str)
        instances = []

        def __init__(self, repo, current_version, include_prerelease=False,
                     parent=None):
            super().__init__(parent)
            self.repo = repo
            self.current_version = current_version
            self.include_prerelease = include_prerelease
            self.started = False
            self.deleted = False
            FakeCheckThread.instances.append(self)

        def start(self):
            self.started = True

        def deleteLater(self):
            self.deleted = True

    FakeCheckThread.instances = []
    monkeypatch.setattr(ui_dialogs.updater, "UpdateCheckThread",
                        FakeCheckThread)
    return FakeCheckThread


@pytest.fixture
def settings_dialog(qapp, monkeypatch):
    """Фабрика SettingsDialog с отключённой записью в реестр автозапуска."""
    import ui_dialogs
    monkeypatch.setattr(ui_dialogs, "_autorun_set", lambda v: None)
    monkeypatch.setattr(ui_dialogs, "_autorun_is_enabled", lambda: False)
    created = []

    def _make(parent=None):
        dlg = ui_dialogs.SettingsDialog(parent)
        created.append(dlg)
        return dlg

    yield _make
    for dlg in created:
        try:
            dlg.close()
            dlg.deleteLater()
        except Exception:
            pass


def _info(version="9.9.9"):
    import updater
    return updater.UpdateInfo(
        version, f"https://example.test/{version}.exe", 1024, "notes", "u/r")


# ── Хранилище последней проверки ───────────────────────────


def test_last_update_check_roundtrip(tmp_path, monkeypatch):
    import db
    monkeypatch.setattr(db, "CONFIG_PATH", str(tmp_path / "config.json"))
    assert db.get_last_update_check() is None

    now = time.time()
    db.set_last_update_check(now, False)
    rec = db.get_last_update_check()
    assert rec is not None
    assert rec["ok"] is False
    assert abs(rec["at"] - now) < 0.01

    raw = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert raw["last_update_check"]["ok"] is False


def test_last_update_check_ignores_malformed(tmp_path, monkeypatch):
    import db
    monkeypatch.setattr(db, "CONFIG_PATH", str(tmp_path / "config.json"))
    db.update_config("last_update_check", "garbage")
    assert db.get_last_update_check() is None


# ── Относительное время ────────────────────────────────────


@pytest.mark.parametrize("ago,expected", [
    (10, "только что"),
    (60, "1 минуту назад"),
    (125, "2 минуты назад"),
    (5 * 60, "5 минут назад"),
    (3600, "1 час назад"),
    (2 * 3600, "2 часа назад"),
    (5 * 3600, "5 часов назад"),
    (24 * 3600, "вчера"),
    (2 * 24 * 3600, "2 дня назад"),
    (5 * 24 * 3600, "5 дней назад"),
])
def test_relative_time_format(ago, expected):
    import ui_dialogs
    now = 1_700_000_000.0
    assert ui_dialogs.format_relative_time(now - ago, now=now) == expected


def test_relative_time_older_than_week_is_date():
    import ui_dialogs
    now = 1_700_000_000.0
    ts = now - 8 * 24 * 3600
    expected = datetime.fromtimestamp(ts).strftime("%d.%m.%Y")
    assert ui_dialogs.format_relative_time(ts, now=now) == expected


def test_relative_time_seven_days_is_still_relative():
    import ui_dialogs
    now = 1_700_000_000.0
    assert ui_dialogs.format_relative_time(now - 7 * 24 * 3600, now=now) == \
        "7 дней назад"


def test_format_last_update_check_texts():
    import ui_dialogs
    now = 1_700_000_000.0
    assert ui_dialogs.format_last_update_check(None, now=now) == \
        "Проверка обновлений ещё не выполнялась"
    assert ui_dialogs.format_last_update_check(
        {"at": now - 300, "ok": True}, now=now) == "Проверено 5 минут назад"
    assert ui_dialogs.format_last_update_check(
        {"at": now - 300, "ok": False}, now=now) == \
        "Не удалось проверить 5 минут назад"
    assert ui_dialogs.format_last_update_check(
        {"at": now - 5, "ok": True}, now=now) == "Проверено только что"


# ── Вкладки ────────────────────────────────────────────────


def test_settings_has_four_tabs_with_expected_widgets(settings_dialog):
    from PySide6.QtWidgets import QLabel
    import db
    from _version import VERSION

    dlg = settings_dialog()
    assert dlg._tabs.count() == 4
    assert [dlg._tabs.tabText(i) for i in range(4)] == [
        "Общие", "Файлы и кеш", "Обновления", "Дополнительно"]
    assert dlg._tabs.currentIndex() == 0

    t0 = dlg._tabs.widget(0)
    for w in (dlg._chk_autorun, dlg._theme_combo, dlg._chk_save_geo):
        assert t0.isAncestorOf(w)

    t1 = dlg._tabs.widget(1)
    for w in (dlg._cache_edit, dlg._chk_zip):
        assert t1.isAncestorOf(w)
    texts = [lbl.text() for lbl in t1.findChildren(QLabel)]
    assert db.DB_PATH in texts
    assert db.CONFIG_PATH in texts

    t2 = dlg._tabs.widget(2)
    for w in (dlg._lbl_version, dlg._lbl_last_check,
              dlg._btn_check_updates, dlg._chk_updates,
              dlg._chk_beta, dlg._chk_auto):
        assert t2.isAncestorOf(w)
    assert dlg._lbl_version.text() == f"Версия {VERSION}"

    t3 = dlg._tabs.widget(3)
    for w in (dlg._chk_net_heal, dlg._chk_log_startup):
        assert t3.isAncestorOf(w)


# ── Мастер-флажок ──────────────────────────────────────────


def test_master_toggle_disables_but_keeps_values(settings_dialog, monkeypatch):
    import db
    db.set_check_updates_enabled(True)
    db.set_update_beta_enabled(True)
    db.set_auto_update_enabled(True)
    dlg = settings_dialog()

    assert dlg._chk_updates.isChecked() is True
    assert dlg._chk_beta.isEnabled() and dlg._chk_auto.isEnabled()

    dlg._chk_updates.setChecked(False)
    assert not dlg._chk_beta.isEnabled()
    assert not dlg._chk_auto.isEnabled()
    assert dlg._chk_beta.isChecked() is True
    assert dlg._chk_auto.isChecked() is True

    dlg._save()
    assert db.get_check_updates_enabled() is False
    assert db.get_update_beta_enabled() is True
    assert db.get_auto_update_enabled() is True

    dlg2 = settings_dialog()
    assert dlg2._chk_updates.isChecked() is False
    assert dlg2._chk_beta.isChecked() is True
    assert dlg2._chk_auto.isChecked() is True
    assert not dlg2._chk_beta.isEnabled()
    dlg2._chk_updates.setChecked(True)
    assert dlg2._chk_beta.isEnabled() and dlg2._chk_auto.isEnabled()


# ── Кнопка проверки во вкладке ─────────────────────────────


def test_check_uses_unsaved_beta_and_shows_update_without_autodownload(
        qapp, fake_check_thread, settings_dialog, monkeypatch):
    import db
    db.set_update_beta_enabled(True)
    db.set_auto_update_enabled(True)
    db.set_check_updates_enabled(True)
    monkeypatch.setattr("ui_dialogs.updater.UPDATE_REPO", "u/r")
    dlg = settings_dialog()
    # Пользователь снял бету, но ещё не нажал OK.
    dlg._chk_beta.setChecked(False)
    dlg._btn_check_updates.click()

    assert len(fake_check_thread.instances) == 1
    thread = fake_check_thread.instances[0]
    assert thread.started
    assert thread.repo == "u/r"
    assert thread.include_prerelease is False
    assert not dlg._btn_check_updates.isEnabled()
    assert dlg._btn_check_updates.text() == "Проверка…"
    # авто-флажок включён, но проверка из настроек не качает сама
    assert db.get_auto_update_enabled() is True

    info = _info()
    thread.finished.emit(info, "")

    assert dlg._btn_check_updates.isEnabled()
    assert dlg._btn_check_updates.text() == "Обновить"
    assert not dlg._lbl_update_status.isHidden()
    assert dlg._lbl_update_status.text() == "Доступно обновление 9.9.9"
    assert "2e9d4f" in dlg._lbl_update_status.styleSheet().lower()
    assert dlg._lbl_last_check.text() == "Проверено только что"
    rec = db.get_last_update_check()
    assert rec is not None and rec["ok"] is True


def test_check_found_update_remembered_by_parent(qapp, fake_check_thread,
                                                  settings_dialog, monkeypatch):
    from PySide6.QtWidgets import QWidget
    import db
    db.set_check_updates_enabled(True)
    monkeypatch.setattr("ui_dialogs.updater.UPDATE_REPO", "u/r")
    parent = QWidget()
    parent._pending_update = None
    try:
        dlg = settings_dialog(parent)
        dlg._btn_check_updates.click()
        info = _info("0.99.0")
        fake_check_thread.instances[0].finished.emit(info, "")
        assert parent._pending_update is info
    finally:
        parent.deleteLater()


def test_check_error_shows_failure(qapp, fake_check_thread,
                                   settings_dialog, monkeypatch):
    import db
    db.set_check_updates_enabled(True)
    monkeypatch.setattr("ui_dialogs.updater.UPDATE_REPO", "u/r")
    dlg = settings_dialog()
    dlg._btn_check_updates.click()
    fake_check_thread.instances[0].finished.emit(None, "GitHub HTTP 500")

    rec = db.get_last_update_check()
    assert rec is not None and rec["ok"] is False
    assert "Не удалось проверить" in dlg._lbl_last_check.text()
    assert dlg._lbl_update_status.isHidden()
    assert dlg._btn_check_updates.isEnabled()
    assert dlg._btn_check_updates.text() == "Проверить обновления"


def test_check_no_update_shows_success(qapp, fake_check_thread,
                                       settings_dialog, monkeypatch):
    import db
    db.set_check_updates_enabled(True)
    monkeypatch.setattr("ui_dialogs.updater.UPDATE_REPO", "u/r")
    dlg = settings_dialog()
    dlg._btn_check_updates.click()
    fake_check_thread.instances[0].finished.emit(None, "")

    rec = db.get_last_update_check()
    assert rec is not None and rec["ok"] is True
    assert dlg._lbl_last_check.text() == "Проверено только что"
    assert not dlg._lbl_update_status.isHidden()
    assert dlg._lbl_update_status.text() == "Обновлений нет"
    assert dlg._btn_check_updates.text() == "Проверить обновления"


def test_pending_update_shown_on_reopen(qapp, settings_dialog):
    from PySide6.QtWidgets import QWidget
    parent = QWidget()
    parent._pending_update = _info("8.8.8")
    try:
        dlg = settings_dialog(parent)
        assert not dlg._lbl_update_status.isHidden()
        assert dlg._lbl_update_status.text() == "Доступно обновление 8.8.8"
        assert dlg._btn_check_updates.text() == "Обновить"
    finally:
        parent.deleteLater()


def test_click_update_saves_all_settings_and_requests_update(
        qapp, settings_dialog):
    import db
    from PySide6.QtWidgets import QDialog, QWidget
    db.set_zip_download_enabled(False)
    db.set_auto_update_enabled(True)
    parent = QWidget()
    info = _info("7.7.7")
    parent._pending_update = info
    try:
        dlg = settings_dialog(parent)
        dlg._chk_zip.setChecked(True)
        dlg._chk_auto.setChecked(False)
        dlg._btn_check_updates.click()
        assert dlg.update_requested_info is info
        assert dlg.result() == QDialog.Accepted
        assert db.get_zip_download_enabled() is True
        assert db.get_auto_update_enabled() is False
    finally:
        parent.deleteLater()


def test_refresh_timer_runs_only_while_dialog_visible(qapp, settings_dialog):
    dlg = settings_dialog()
    assert not dlg._refresh_timer.isActive()
    dlg.show()
    qapp.processEvents()
    assert dlg._refresh_timer.isActive()
    assert dlg._refresh_timer.interval() == 60_000
    dlg.hide()
    qapp.processEvents()
    assert not dlg._refresh_timer.isActive()


# ── Интеграция с MainWindow ────────────────────────────────


def test_auto_check_respects_master_toggle(monkeypatch):
    import db
    import ui as ui_mod
    calls = []
    dummy = SimpleNamespace(
        _update_thread=None, _update_dialog=None, _update_download=None,
        _start_update_check=lambda auto: calls.append(auto),
    )
    db.set_check_updates_enabled(False)
    db.set_auto_update_enabled(True)
    ui_mod.MainWindow._check_updates_auto(dummy)
    assert calls == []

    db.set_check_updates_enabled(True)
    ui_mod.MainWindow._check_updates_auto(dummy)
    assert calls == [True]


def test_auto_result_ignored_if_master_disabled_in_flight(monkeypatch):
    import db
    import ui as ui_mod
    db.set_check_updates_enabled(False)
    db.set_auto_update_enabled(True)
    calls = []
    dummy = SimpleNamespace(
        _update_thread=None, _update_dialog=None, _update_download=None,
        _pending_update=None, _update_offered=False,
        _auto_install_update=lambda info: calls.append("install"),
        _notify=lambda *a, **kw: calls.append("notify"),
    )
    ui_mod.MainWindow._on_update_checked(dummy, _info("3.3.3"), "", auto=True)
    assert calls == []
    assert dummy._pending_update is None
    rec = db.get_last_update_check()
    assert rec is not None and rec["ok"] is True


def test_any_completed_check_records_timestamp(monkeypatch):
    import db
    import ui as ui_mod
    dummy = SimpleNamespace(
        _update_thread=None, _update_dialog=None, _update_download=None,
        _pending_update=None, _update_offered=False,
        _update_offered_count=0,
        _notify=lambda *a, **kw: None,
    )
    ui_mod.MainWindow._on_update_checked(dummy, None, "network error",
                                         auto=True)
    rec = db.get_last_update_check()
    assert rec is not None and rec["ok"] is False

    ui_mod.MainWindow._on_update_checked(dummy, None, "", auto=True)
    rec = db.get_last_update_check()
    assert rec is not None and rec["ok"] is True


def test_show_update_dialog_can_start_download_immediately(monkeypatch):
    import ui as ui_mod
    info = _info("6.6.6")
    started = []
    shown = []

    class FakeDialog:
        def __init__(self, info, parent=None):
            self.info = info
            self.finished = SimpleNamespace(connect=lambda cb: None)

        def show(self):
            shown.append(True)

        def start_download(self):
            started.append(True)

    monkeypatch.setattr(ui_mod, "UpdateDialog", FakeDialog)
    dummy = SimpleNamespace(
        _update_dialog=None,
        _update_download=None,
        _pending_update=info,
        _tray_show=lambda: None,
        _on_update_dialog_closed=lambda _r: None,
    )
    ui_mod.MainWindow._show_update_dialog(dummy, start_download=True)
    assert shown == [True]
    assert started == [True]
    assert isinstance(dummy._update_dialog, FakeDialog)


def test_show_settings_launches_update_from_dialog(monkeypatch):
    import ui as ui_mod
    info = _info("5.5.5")
    calls = []

    class FakeSettings:
        update_requested_info = info

        def __init__(self, parent, on_cache_changed=None):
            pass

        def setWindowModality(self, _mode):
            pass

        def exec(self):
            return 1

    monkeypatch.setattr(ui_mod, "SettingsDialog", FakeSettings)
    dummy = SimpleNamespace(
        _on_cache_changed=lambda *a: None,
        _pending_update=None,
        _show_update_dialog=lambda start_download=False:
            calls.append(start_download),
    )
    ui_mod.MainWindow._show_settings(dummy)
    assert dummy._pending_update is info
    assert calls == [True]


def test_update_dialog_public_start_download(qapp):
    from ui_dialogs import UpdateDialog
    dlg = UpdateDialog(_info("4.4.4"))
    called = []
    dlg._start_download = lambda: called.append(True)
    try:
        dlg.start_download()
        assert called == [True]
    finally:
        dlg.deleteLater()
