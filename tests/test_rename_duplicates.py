
"""Regression: local rename initiated by app must not be re-handled by watcher as a new file."""
import os
import sys
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PySide6.QtWidgets import QApplication

import db, disk_api, ui


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _make_window(tmp_path, qapp):
    database = db.Database(":memory:")
    api = disk_api.YaDiskAPI.__new__(disk_api.YaDiskAPI)
    api._session = MagicMock()
    api.move = MagicMock()
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    patches = [
        patch.object(ui.MainWindow, "_initial_load"),
        patch.object(ui.MainWindow, "_init_updates"),
        patch.object(ui.MainWindow, "_init_watcher"),
        patch.object(ui.MainWindow, "_check_cache_dir"),
        patch.object(ui.MainWindow, "_check_connectivity"),
        patch.object(ui, "_cache_dir", return_value=str(cache)),
    ]
    for p in patches:
        p.start()
    win = ui.MainWindow(api, database)
    win._test_patches = patches
    win._test_cache = cache
    return win


def _cleanup(win):
    for p in win._test_patches:
        p.stop()
    win.deleteLater()


def test_rename_does_not_create_duplicate_from_watcher(qapp, tmp_path):
    win = _make_window(tmp_path, qapp)
    try:
        cache = win._test_cache
        old_local = cache / "old.txt"
        old_local.write_text("hello", encoding="utf-8")
        win._db.upsert_file("/old.txt", "old.txt", "file", size=5, md5="h")
        win._db.set_downloaded("/old.txt", str(old_local), last_sync_md5="h")

        # User confirms rename
        with patch.object(ui.QInputDialog, "getText", return_value=("new.txt", True)):
            win._rename_item("/old.txt", "old.txt", "file")

        # Watcher reports the local move caused by our own os.rename
        with patch.object(ui, "_cache_dir", return_value=str(cache)):
            win._handle_file_moved(str(old_local), str(cache / "new.txt"))

        rows = win._db.get_children("/")
        names = [r["name"] for r in rows]
        assert names.count("new.txt") == 1
        assert "old.txt" not in names
        # must not schedule re-upload of the renamed file
        assert "/new.txt" not in win._pend_upload
        assert "/old.txt" not in win._pend_upload
    finally:
        _cleanup(win)


def test_external_move_still_handled(qapp, tmp_path):
    """Real external rename/move (not initiated by app) should still be handled."""
    win = _make_window(tmp_path, qapp)
    try:
        cache = win._test_cache
        src = cache / "a.txt"
        dst = cache / "b.txt"
        src.write_text("hi", encoding="utf-8")
        # simulate file already moved on disk
        os.rename(str(src), str(dst))
        win._db.upsert_file("/a.txt", "a.txt", "file", size=2, md5="x")
        win._db.set_downloaded("/a.txt", str(src), last_sync_md5="x")

        with patch.object(ui, "_cache_dir", return_value=str(cache)):
            win._handle_file_moved(str(src), str(dst))

        rows = win._db.get_children("/")
        names = [r["name"] for r in rows]
        assert "b.txt" in names
        assert "a.txt" not in names
    finally:
        _cleanup(win)
