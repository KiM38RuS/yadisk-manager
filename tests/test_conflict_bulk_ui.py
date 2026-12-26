"""Массовое разрешение конфликтов (PLANS 3.16)."""

import os

import pytest


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _conflict(cloud_path, local_path, local_md5="local", cloud_md5="cloud"):
    return {
        "cloud_path": cloud_path,
        "local_path": local_path,
        "local_md5": local_md5,
        "cloud_md5": cloud_md5,
        "cloud_size": 10,
        "cloud_modified": "2026-12-01T00:00:00+00:00",
    }


def test_conflict_list_dialog_select_all_and_choice(qapp, tmp_path):
    from ui_dialogs import ConflictListDialog

    lp1 = tmp_path / "a.txt"
    lp1.write_bytes(b"a")
    lp2 = tmp_path / "b.txt"
    lp2.write_bytes(b"b")
    conflicts = [_conflict("/a.txt", str(lp1)),
                 _conflict("/b.txt", str(lp2))]
    dlg = ConflictListDialog(conflicts)
    assert dlg.table.rowCount() == 2

    dlg.table.selectAll()
    dlg._choose(ConflictListDialog.CHOICE_LOCAL)

    assert dlg.choice == "local"
    assert set(dlg.selected_paths) == {"/a.txt", "/b.txt"}


def test_conflict_list_dialog_requires_selection(qapp, tmp_path,
                                                monkeypatch):
    from ui_dialogs import ConflictListDialog

    lp = tmp_path / "a.txt"
    lp.write_bytes(b"a")
    dlg = ConflictListDialog([_conflict("/a.txt", str(lp))])
    calls = []
    monkeypatch.setattr(
        "ui_dialogs.QMessageBox.information",
        lambda *a, **kw: calls.append(a))
    dlg.table.clearSelection()
    dlg._choose(ConflictListDialog.CHOICE_CLOUD)
    assert calls
    assert dlg.choice is None


def test_label_click_opens_list_for_multiple_conflicts(qapp, tmp_path):
    from unittest.mock import MagicMock
    import ui as ui_mod

    lp1 = tmp_path / "a.txt"
    lp1.write_bytes(b"a")
    lp2 = tmp_path / "b.txt"
    lp2.write_bytes(b"b")
    mw = MagicMock()
    mw._pending_conflicts = [
        _conflict("/a.txt", str(lp1)),
        _conflict("/b.txt", str(lp2)),
    ]
    mw._tray_show = MagicMock()
    mw._show_conflicts_dialog = MagicMock()
    mw._show_conflict_dialog = MagicMock()

    ui_mod.MainWindow._on_conflict_label_clicked(mw)

    mw._tray_show.assert_called_once()
    mw._show_conflicts_dialog.assert_called_once()
    mw._show_conflict_dialog.assert_not_called()


def test_resolve_conflict_local_updates_history_and_upload(in_memory_db,
                                                           qapp):
    from unittest.mock import MagicMock
    import ui as ui_mod

    in_memory_db.upsert_file("/a.txt", "a.txt", "file", size=1,
                             md5="cloud")
    in_memory_db.set_downloaded("/a.txt", "/cache/a.txt",
                                last_sync_md5="old")
    mw = MagicMock()
    mw._db = in_memory_db
    mw._pending_conflicts = [_conflict("/a.txt", "/cache/a.txt")]
    mw._set_conflict_indicator = MagicMock()
    mw._refresh_app_status = MagicMock()
    mw._remove_pending_conflict = (
        lambda cp: ui_mod.MainWindow._remove_pending_conflict(mw, cp))
    mw._start_upload = MagicMock()
    mw._start_download = MagicMock()

    ui_mod.MainWindow._resolve_conflict(
        mw, mw._pending_conflicts[0], "local")

    mw._start_upload.assert_called_once_with(
        "/a.txt", "/cache/a.txt", "local")
    mw._start_download.assert_not_called()
    assert mw._pending_conflicts == []
    assert in_memory_db.get_file("/a.txt")["last_sync_md5"] == "local"


def test_resolve_conflict_cloud_updates_history_and_download(in_memory_db,
                                                             qapp):
    from unittest.mock import MagicMock
    import ui as ui_mod

    in_memory_db.upsert_file("/a.txt", "a.txt", "file", size=1,
                             md5="cloud")
    in_memory_db.set_downloaded("/a.txt", "/cache/a.txt",
                                last_sync_md5="local")
    mw = MagicMock()
    mw._db = in_memory_db
    mw._pending_conflicts = [_conflict("/a.txt", "/cache/a.txt")]
    mw._set_conflict_indicator = MagicMock()
    mw._refresh_app_status = MagicMock()
    mw._remove_pending_conflict = (
        lambda cp: ui_mod.MainWindow._remove_pending_conflict(mw, cp))
    mw._start_upload = MagicMock()
    mw._start_download = MagicMock()

    ui_mod.MainWindow._resolve_conflict(
        mw, mw._pending_conflicts[0], "cloud")

    mw._start_download.assert_called_once_with("/a.txt", "/cache/a.txt")
    mw._start_upload.assert_not_called()
    assert mw._pending_conflicts == []
    assert in_memory_db.get_file("/a.txt")["last_sync_md5"] == "cloud"


def test_keep_both_paths_are_unique(qapp, in_memory_db, tmp_path):
    from unittest.mock import MagicMock
    import ui as ui_mod

    lp = tmp_path / "doc.txt"
    lp.write_bytes(b"x")
    mw = MagicMock()
    mw._db = in_memory_db

    first_local, first_cloud = ui_mod.MainWindow._keep_both_paths(
        mw, "/doc.txt", str(lp))
    assert " (локальная копия " in first_local
    assert first_local.endswith(".txt")
    assert first_cloud.startswith("/doc (локальная копия ")
    assert first_cloud.endswith(".txt")

    open(first_local, "wb").write(b"copy")
    second_local, second_cloud = ui_mod.MainWindow._keep_both_paths(
        mw, "/doc.txt", str(lp))
    assert second_local != first_local
    assert second_cloud != first_cloud


def test_keep_both_copy_finished_queues_sibling_upload(qapp):
    from unittest.mock import MagicMock
    import ui as ui_mod

    mw = MagicMock()
    mw._keep_both_after_upload = {}
    mw._start_upload = MagicMock()
    conflict = _conflict("/a.txt", "/cache/a.txt")

    ui_mod.MainWindow._on_keep_both_copy_finished(
        mw, conflict, "/a (локальная копия).txt",
        "/cache/a (локальная копия).txt", "md5copy")

    mw._start_upload.assert_called_once_with(
        "/a (локальная копия).txt",
        "/cache/a (локальная копия).txt", "md5copy")
    assert mw._keep_both_after_upload["/a (локальная копия).txt"] == (
        "/a.txt", "/cache/a.txt")


def test_keep_both_upload_error_keeps_conflict(qapp, in_memory_db):
    """Ошибка выгрузки копии «Сохранить оба» оставляет конфликт в очереди."""
    from queue import Queue
    from unittest.mock import MagicMock, patch
    import ui as ui_mod

    mw = MagicMock()
    mw._db = in_memory_db
    mw._download_results = Queue()
    mw._syncing = set()
    mw._dirty_uploads = set()
    mw._recently_uploaded = set()
    mw._recently_downloaded = set()
    mw._upload_stamps = {}
    mw._dirty_uploads = set()
    mw._active_uploads = 0
    mw._upload_queue = []
    mw._active_downloads = 0
    mw._download_queue = []
    mw._current_path = "/"
    mw._uploads_refreshed = True
    mw._pending_conflicts = [_conflict("/a.txt", "/cache/a.txt")]
    mw._keep_both_in_progress = {"/a.txt"}
    sibling = "/a (локальная копия).txt"
    mw._keep_both_after_upload = {sibling: ("/a.txt", "/cache/a.txt")}

    mw._download_results.put(
        (sibling, "", "", "upload", True))
    with patch.object(ui_mod.MainWindow, "_refresh_folder_view"), \
         patch.object(ui_mod.MainWindow, "_update_tree_status"):
        ui_mod.MainWindow._process_result_queue(mw)

    assert mw._keep_both_after_upload == {}
    assert mw._keep_both_in_progress == set()
    assert [c["cloud_path"] for c in mw._pending_conflicts] == ["/a.txt"]
    mw._start_download.assert_not_called()
    mw._notify.assert_called()


def test_copy_file_thread_success_and_error(qapp, tmp_path):
    import hashlib
    from ui_threads import CopyFileThread

    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"copy me")
    t = CopyFileThread(str(src), str(dst))
    copied = []
    t.copied.connect(lambda d, m: copied.append((d, m)))
    t.start()
    assert t.wait(5000)
    qapp.processEvents()
    assert copied == [(str(dst),
                       hashlib.md5(b"copy me").hexdigest())]
    assert dst.read_bytes() == b"copy me"

    bad = CopyFileThread(str(tmp_path / "missing.txt"),
                         str(tmp_path / "bad.txt"))
    errors = []
    bad.copied.connect(lambda d, m: errors.append(("copied", d, m)))
    bad.error.connect(lambda msg: errors.append(("error", msg)))
    bad.start()
    assert bad.wait(5000)
    qapp.processEvents()
    assert errors and errors[0][0] == "error"
    assert bad.isFinished()
