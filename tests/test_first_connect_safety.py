"""Безопасность первого подключения существующей папки кеша.

Две угрозы (задание 2026-12-15):
  1. Новый локальный файл, которого нет в облаке, не должен удаляться —
     он регистрируется как 'modified' (без истории синхронизации) и
     ставится в очередь выгрузки.
  2. Свежая локальная версия не должна откатываться старой облачной:
     при отсутствии истории синхронизации (last_sync_md5) и разных MD5
     всегда создаётся отложенный конфликт. mtime не используется:
     локальная дата ненадёжна и не должна разрешать молчаливую
     перезапись облака.
"""

import hashlib
import os

import pytest


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _md5(b):
    return hashlib.md5(b).hexdigest()


def _cloud(path, md5, modified):
    return {"path": path, "name": path.rsplit("/", 1)[-1], "type": "file",
            "size": 1, "modified": modified, "md5": md5}


def test_new_local_file_not_deleted_by_full_sync(qapp, in_memory_db, mock_api,
                                                 tmp_path):
    # Test 1: пустая БД, локальный файл, которого нет в облаке
    lp = tmp_path / "new.txt"
    lp.write_bytes(b"new local")
    mock_api.set_cloud_files(
        [_cloud("/other.txt", "other", "2025-01-01T00:00:00+00:00")])
    from ui_threads import StartupScanThread
    queued = []
    t = StartupScanThread(None, in_memory_db, str(tmp_path))
    t.pending_upload.connect(queued.extend)
    t.run()
    assert "/new.txt" in queued
    rec = in_memory_db.get_file("/new.txt")
    assert rec["status"] != "downloaded" and not (rec["last_sync_md5"] or "")
    assert in_memory_db.get_local_files_not_in({"/other.txt"}) == []
    import sync
    result = sync.full_sync(mock_api, in_memory_db, str(tmp_path))
    assert lp.exists() and lp.read_bytes() == b"new local"
    assert result["deleted"] == 0 and result["uploaded"] >= 1
    assert mock_api._cloud["/new.txt"]["md5"] == _md5(b"new local")


def test_fresh_local_not_overwritten_by_stale_cloud(qapp, in_memory_db,
                                                    mock_api, tmp_path):
    # Test 2: свежий локальный MD5, старый облачный, истории нет.
    # Без истории даже «свежая» локальная версия не перезаписывает облако
    # молча — создаётся отложенный конфликт.
    content = b"fresh local"
    lp = tmp_path / "doc.txt"
    lp.write_bytes(content)
    local_md5 = _md5(content)
    cloud = _cloud("/doc.txt", "old_cloud", "2026-10-01T00:00:00+00:00")
    mock_api.set_cloud_files([cloud])
    from ui_threads import StartupScanThread
    from unittest.mock import MagicMock
    import ui as ui_mod
    t = StartupScanThread(None, in_memory_db, str(tmp_path))
    t.run()
    in_memory_db.upsert_files_batch([cloud])   # как AllFilesThread
    rec = in_memory_db.get_file("/doc.txt")
    assert rec["status"] != "downloaded"       # не выдаём желаемое за синхронизированное
    assert not (rec["last_sync_md5"] or "")
    assert in_memory_db.get_changed_downloaded_files() == []
    mw = MagicMock()
    mw._db = in_memory_db
    mw._active_meta_fetches = 1
    mw._meta_fetch_queue = []
    mw._reverse_meta_queue = []
    ui_mod.MainWindow._on_meta_fetched(
        mw, "/doc.txt", str(lp), rec.get("last_sync_md5") or "",
        {"cloud_md5": "old_cloud", "local_md5": local_md5,
         "cloud_modified": "2026-10-01T00:00:00+00:00", "cloud_size": 1,
         "cloud_exists": True})
    mw._start_download.assert_not_called()
    mw._start_upload.assert_not_called()
    mw._handle_conflict.assert_called_once()
    assert lp.read_bytes() == content
    assert in_memory_db.get_file("/doc.txt")["status"] == "modified"


def test_first_merge_cloud_newer_is_conflict(in_memory_db, mock_api, tmp_path):
    lp = tmp_path / "old.txt"
    lp.write_bytes(b"local old")
    os.utime(lp, (1_600_000_000, 1_600_000_000))
    mock_api.set_cloud_files(
        [_cloud("/old.txt", "cloud_new", "2026-12-01T00:00:00+00:00")])
    import sync
    result = sync.full_sync(mock_api, in_memory_db, str(tmp_path))
    assert result["downloaded"] == 0 and result["conflicts"] == 1
    assert lp.read_bytes() == b"local old"
    # Запись создана/обновлена как modified с local_path и без истории
    rec = in_memory_db.get_file("/old.txt")
    assert rec is not None
    assert rec["status"] == "modified"
    assert not (rec["last_sync_md5"] or "")
    assert rec["local_path"] == str(lp)


def test_first_merge_local_mtime_newer_is_still_conflict(in_memory_db,
                                                         mock_api, tmp_path):
    """Сбитый в будущее mtime не даёт молча перезаписать облако (PLANS 3.16)."""
    lp = tmp_path / "future.txt"
    lp.write_bytes(b"local old content")
    future = 4_000_000_000  # далеко в будущем
    os.utime(lp, (future, future))
    cloud = _cloud("/future.txt", "cloud_fresh", "2026-12-01T00:00:00+00:00")
    mock_api.set_cloud_files([cloud])
    import sync
    result = sync.full_sync(mock_api, in_memory_db, str(tmp_path))
    assert result["conflicts"] == 1
    assert result["uploaded"] == 0
    assert result["downloaded"] == 0
    assert lp.read_bytes() == b"local old content"
    assert mock_api._cloud["/future.txt"]["md5"] == "cloud_fresh"
    rec = in_memory_db.get_file("/future.txt")
    assert rec["status"] == "modified"
    assert not (rec["last_sync_md5"] or "")


def test_db_ignores_local_modified_without_history(in_memory_db, tmp_path):
    lp = tmp_path / "doc.txt"
    lp.write_bytes(b"x")
    in_memory_db.set_modified_local("/doc.txt", str(lp), 1, "", "local")
    assert in_memory_db.get_local_files_not_in(set()) == []
    assert in_memory_db.sync_children_from_api("/", []) == []


def test_folder_nav_does_not_fake_history(qapp, in_memory_db, tmp_path,
                                          monkeypatch):
    lp = tmp_path / "doc.txt"
    lp.write_bytes(b"fresh")
    local_md5 = _md5(b"fresh")
    in_memory_db.upsert_file("/doc.txt", "doc.txt", "file", md5="old")
    import ui_threads
    # FolderLoadThread ищет локальную копию через ui_threads._local_path
    # (реальный кеш пользователя) — подменяем на файл теста.
    monkeypatch.setattr(ui_threads, "_local_path", lambda cp: str(lp))
    out = []
    t = ui_threads.FolderLoadThread(None, in_memory_db, "/", use_api=False)
    t.finished.connect(lambda *a: out.append(a))
    t.run()
    fixed = out[0][2]
    rec = in_memory_db.get_file("/doc.txt")
    assert "/doc.txt" in fixed
    assert rec["status"] == "modified" and not (rec["last_sync_md5"] or "")
    # local_md5 намеренно не используется для «истории» — только как факт правки
    assert local_md5 != (rec["md5"] or "")


# ── Стражи от регрессий: «зависший syncing», перенос файла, offscreen ──


def test_stale_syncing_without_history_becomes_modified(in_memory_db, tmp_path):
    """Зависший syncing нового локального файла не должен стать downloaded.

    Иначе файл, который ещё ни разу не выгружался, считался бы сверенным
    с облаком и при первом подключении был бы удалён как «исчезнувший».
    """
    lp = tmp_path / "new.txt"
    lp.write_bytes(b"new")
    in_memory_db.set_syncing("/new.txt", str(lp))
    in_memory_db._reset_stale_syncing()

    rec = in_memory_db.get_file("/new.txt")
    assert rec["status"] == "modified"
    assert not (rec["last_sync_md5"] or "")
    assert in_memory_db.get_local_files_not_in(set()) == []
    assert in_memory_db.sync_children_from_api("/", []) == []


def test_stale_syncing_with_history_becomes_downloaded(in_memory_db, tmp_path):
    """Syncing-запись с подтверждённой историей возвращается в downloaded."""
    lp = tmp_path / "doc.txt"
    lp.write_bytes(b"data")
    in_memory_db.upsert_file("/doc.txt", "doc.txt", "file", size=4, md5="cloud")
    in_memory_db.set_downloaded("/doc.txt", str(lp), last_sync_md5="cloud")
    in_memory_db.set_status("/doc.txt", "syncing")
    in_memory_db._reset_stale_syncing()

    rec = in_memory_db.get_file("/doc.txt")
    assert rec["status"] == "downloaded"
    assert rec["last_sync_md5"] == "cloud"


def test_local_move_of_modified_file_keeps_no_history(qapp, in_memory_db,
                                                      tmp_path, monkeypatch):
    """Перенос локально изменённого файла не выдумывает историю синхронизации."""
    from unittest.mock import MagicMock
    import ui as ui_mod

    src = tmp_path / "a.txt"
    dst = tmp_path / "b.txt"
    src.write_bytes(b"edited")
    os.rename(str(src), str(dst))
    in_memory_db.upsert_file("/a.txt", "a.txt", "file", size=6, md5="cloud")
    in_memory_db.set_downloaded("/a.txt", str(src), last_sync_md5="cloud")
    in_memory_db.set_status("/a.txt", "modified")
    in_memory_db.update_last_sync_md5("/a.txt", "")

    monkeypatch.setattr(ui_mod, "_cache_dir", lambda: str(tmp_path))
    mw = MagicMock()
    mw._db = in_memory_db
    mw._is_recent_local_rename = lambda *a: False
    ui_mod.MainWindow._handle_file_moved(mw, str(src), str(dst))

    assert in_memory_db.get_file("/a.txt") is None
    rec = in_memory_db.get_file("/b.txt")
    assert rec is not None
    assert rec["status"] == "modified"
    assert not (rec["last_sync_md5"] or "")
    assert rec["local_path"] == str(dst)


def test_local_move_of_downloaded_file_preserves_history(qapp, in_memory_db,
                                                         tmp_path, monkeypatch):
    """Перенос скачанного файла с историей сохраняет downloaded и last_sync."""
    from unittest.mock import MagicMock
    import ui as ui_mod

    src = tmp_path / "a.txt"
    dst = tmp_path / "b.txt"
    src.write_bytes(b"hi")
    os.rename(str(src), str(dst))
    in_memory_db.upsert_file("/a.txt", "a.txt", "file", size=2, md5="m")
    in_memory_db.set_downloaded("/a.txt", str(src), last_sync_md5="m")

    monkeypatch.setattr(ui_mod, "_cache_dir", lambda: str(tmp_path))
    mw = MagicMock()
    mw._db = in_memory_db
    mw._is_recent_local_rename = lambda *a: False
    ui_mod.MainWindow._handle_file_moved(mw, str(src), str(dst))

    rec = in_memory_db.get_file("/b.txt")
    assert rec is not None
    assert rec["status"] == "downloaded"
    assert rec["last_sync_md5"] == "m"
    assert rec["local_path"] == str(dst)


def test_offscreen_first_merge_conflict_keeps_no_history(qapp, in_memory_db,
                                                         tmp_path):
    """Offscreen-автоотмена конфликта не должна записывать облако в историю."""
    from unittest.mock import MagicMock
    import ui as ui_mod

    lp = tmp_path / "old.txt"
    lp.write_bytes(b"local old")
    os.utime(lp, (1_600_000_000, 1_600_000_000))
    in_memory_db.set_modified_local("/old.txt", str(lp), 9, "", "local")

    mw = MagicMock()
    mw._db = in_memory_db
    mw._active_meta_fetches = 1
    mw._meta_fetch_queue = []
    mw._reverse_meta_queue = []
    mw._syncing = set()
    mw._handle_conflict = (
        lambda *a, **kw: ui_mod.MainWindow._handle_conflict(mw, *a, **kw))
    ui_mod.MainWindow._on_meta_fetched(
        mw, "/old.txt", str(lp), "",
        {"cloud_md5": "cloud_new", "local_md5": "local",
         "cloud_modified": "2026-12-01T00:00:00+00:00", "cloud_size": 9})

    mw._start_download.assert_not_called()
    mw._start_upload.assert_not_called()
    rec = in_memory_db.get_file("/old.txt")
    assert rec["status"] == "modified"
    assert not (rec["last_sync_md5"] or "")
    # UI-статус обновляется, как и в остальных ветках
    mw.table_model.update_status.assert_called_once_with(
        "/old.txt", "modified")
    mw._update_tree_status.assert_called_once_with("/old.txt")


def test_resolve_first_merge_unit_cases():
    import sync

    assert sync.resolve_first_merge("m", "m") == "match"
    # Любое расхождение MD5 без истории — конфликт, mtime не участвует.
    assert sync.resolve_first_merge("local", "cloud") == "conflict"
    assert sync.resolve_first_merge("", "cloud") == "conflict"
    # Облачной копии нет — выгружаем новый локальный файл.
    assert sync.resolve_first_merge("local", "") == "upload"


def test_first_merge_equal_md5_links_history(qapp, in_memory_db, tmp_path):
    """Совпадающие MD5 без истории — match: файл становится downloaded."""
    from unittest.mock import MagicMock
    import ui as ui_mod

    lp = tmp_path / "same.txt"
    lp.write_bytes(b"same")
    md5 = _md5(b"same")
    in_memory_db.set_modified_local("/same.txt", str(lp), 4, "", md5)

    mw = MagicMock()
    mw._db = in_memory_db
    mw._syncing = {"/same.txt"}
    mw._active_meta_fetches = 1
    mw.table_model = MagicMock()
    ui_mod.MainWindow._on_meta_fetched(
        mw, "/same.txt", str(lp), "",
        {"cloud_md5": md5, "local_md5": md5,
         "cloud_modified": "2026-12-01T00:00:00+00:00", "cloud_size": 4,
         "cloud_exists": True})

    rec = in_memory_db.get_file("/same.txt")
    assert rec["status"] == "downloaded"
    assert rec["last_sync_md5"] == md5
    mw._start_upload.assert_not_called()
    mw._start_download.assert_not_called()
    mw._handle_conflict.assert_not_called()


def test_first_merge_cloud_without_md5_is_conflict(qapp, in_memory_db,
                                                    tmp_path):
    """Облачный путь есть, но MD5 не вернулся — молча не выгружаем."""
    from unittest.mock import MagicMock
    import ui as ui_mod

    lp = tmp_path / "nomd5.txt"
    lp.write_bytes(b"local")
    local_md5 = _md5(b"local")
    in_memory_db.set_modified_local("/nomd5.txt", str(lp), 5, "", local_md5)

    mw = MagicMock()
    mw._db = in_memory_db
    mw._syncing = {"/nomd5.txt"}
    mw._active_meta_fetches = 1
    mw.table_model = MagicMock()
    ui_mod.MainWindow._on_meta_fetched(
        mw, "/nomd5.txt", str(lp), "",
        {"cloud_md5": "", "local_md5": local_md5,
         "cloud_modified": "2026-12-01T00:00:00+00:00", "cloud_size": 5,
         "cloud_exists": True})

    rec = in_memory_db.get_file("/nomd5.txt")
    assert rec["status"] == "modified"
    assert not (rec["last_sync_md5"] or "")
    mw._handle_conflict.assert_called_once()
    mw._start_upload.assert_not_called()
    mw._start_download.assert_not_called()


def test_first_merge_local_only_file_uploads(qapp, in_memory_db, tmp_path):
    """Облачной копии нет (cloud_exists=False) — новый локальный файл грузим."""
    from unittest.mock import MagicMock
    import ui as ui_mod

    lp = tmp_path / "newonly.txt"
    lp.write_bytes(b"new")
    local_md5 = _md5(b"new")
    in_memory_db.set_modified_local("/newonly.txt", str(lp), 3, "", local_md5)

    mw = MagicMock()
    mw._db = in_memory_db
    mw._syncing = {"/newonly.txt"}
    mw._active_meta_fetches = 1
    mw.table_model = MagicMock()
    ui_mod.MainWindow._on_meta_fetched(
        mw, "/newonly.txt", str(lp), "",
        {"cloud_md5": "", "local_md5": local_md5,
         "cloud_modified": "", "cloud_size": 0,
         "cloud_exists": False})

    mw._start_upload.assert_called_once_with(
        "/newonly.txt", str(lp), local_md5)
    mw._handle_conflict.assert_not_called()
    mw._start_download.assert_not_called()


def test_folder_nav_md5_match_links_without_upload(qapp, in_memory_db,
                                                    tmp_path, monkeypatch):
    """Nav-fix при совпадении MD5 связывает downloaded и не ставит в upload."""
    content = b"same"
    lp = tmp_path / "doc.txt"
    lp.write_bytes(content)
    md5 = _md5(content)
    in_memory_db.upsert_file("/doc.txt", "doc.txt", "file", size=len(content),
                             md5=md5)
    import ui_threads
    monkeypatch.setattr(ui_threads, "_local_path", lambda cp: str(lp))
    out = []
    t = ui_threads.FolderLoadThread(None, in_memory_db, "/", use_api=False)
    t.finished.connect(lambda *a: out.append(a))
    t.run()

    rec = in_memory_db.get_file("/doc.txt")
    assert out[0][2] == []  # fixed_paths пуст — выгрузка не нужна
    assert rec["status"] == "downloaded"
    assert rec["last_sync_md5"] == md5
