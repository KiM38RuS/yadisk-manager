"""Регрессы по сверке DESIGN.md с кодом (удаление, watcher, автообновление)."""
from unittest import mock


def test_auto_update_enabled_by_default(tmp_path, monkeypatch):
    """Новый пользователь получает автообновление включённым."""
    import db

    monkeypatch.setattr(db, "CONFIG_PATH", str(tmp_path / "config.json"))
    assert db.get_auto_update_enabled() is True


def test_delete_is_permanent_by_default():
    """Удаление из приложения минует Корзину Яндекс.Диска."""
    import disk_api

    api = disk_api.YaDiskAPI("token")
    calls = []
    with mock.patch.object(api, "_request", side_effect=lambda m, p, **kw: calls.append((m, p))):
        api.delete("/old.txt")

    assert calls == [("DELETE", "/resources?path=%2Fold.txt&permanently=true")]


def test_watcher_ignores_trailing_tilde_backup():
    """Копия вида `filename~` не должна считаться изменением файла."""
    from watcher import _DebouncedHandler

    handler = _DebouncedHandler(lambda *a, **kw: None)
    assert handler._is_temp("C:\\cache\\report.txt~")
