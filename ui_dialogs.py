"""
AuthDialog, SettingsDialog — диалоги авторизации и настроек.
"""

import logging
import os
import time
from datetime import datetime

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextBrowser, QMessageBox, QCheckBox,
    QGroupBox, QFormLayout, QDialogButtonBox, QComboBox,
    QFileDialog, QProgressBar, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QHeaderView, QTabWidget, QWidget,
)
from PySide6.QtCore import Qt, QTimer

import db
import disk_api
import updater
from _version import VERSION
from ui_shared import (
    _cache_dir, _autorun_is_enabled, _autorun_set, _svg_icon, _human_size,
)

logger = logging.getLogger("ui.dialogs")

_UPDATE_AVAILABLE_STYLE = "color: #2e9d4f; font-weight: bold;"


def _plural_ru(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def format_relative_time(ts: float, now: float | None = None) -> str:
    """«5 минут назад», «вчера», дата для событий старше 7 дней."""
    if now is None:
        now = time.time()
    age = max(0.0, float(now) - float(ts))
    if age < 60:
        return "только что"
    minutes = int(age // 60)
    if minutes < 60:
        return f"{minutes} {_plural_ru(minutes, 'минуту', 'минуты', 'минут')} назад"
    hours = int(age // 3600)
    if hours < 24:
        return f"{hours} {_plural_ru(hours, 'час', 'часа', 'часов')} назад"
    days = int(age // 86400)
    if days == 1:
        return "вчера"
    if days <= 7:
        return f"{days} {_plural_ru(days, 'день', 'дня', 'дней')} назад"
    return datetime.fromtimestamp(float(ts)).strftime("%d.%m.%Y")


def format_last_update_check(record: dict | None,
                             now: float | None = None) -> str:
    """Текст последней проверки обновлений (успех/ошибка/не было)."""
    if not record:
        return "Проверка обновлений ещё не выполнялась"
    rel = format_relative_time(record["at"], now=now)
    if record.get("ok"):
        return f"Проверено {rel}"
    return f"Не удалось проверить {rel}"


class AuthDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Авторизация Яндекс.Диска")
        self.setMinimumSize(520, 420)
        self.token = None

        layout = QVBoxLayout(self)

        instructions = QTextBrowser(self)
        instructions.setOpenExternalLinks(True)
        instructions.setHtml("""
        <h2>Первый запуск</h2>
        <p>Создайте OAuth-токен для доступа к вашему Яндекс.Диску:</p>
        <ol>
          <li>Откройте <a href='https://oauth.yandex.ru/'>oauth.yandex.ru</a></li>
          <li>Нажмите <b>«Создать»</b> → выберите <b>«Для доступа к API или отладки»</b></li>
          <li>Заполните название сервиса (любое, например "MyDisk")</li>
          <li>В поле <b>«Название доступа»</b> выберите права:<br>
              <code>cloud_api:disk.info</code><br>
              <code>cloud_api:disk.read</code><br>
              <code>cloud_api:disk.write</code></li>
          <li>Нажмите <b>«Создать приложение»</b></li>
          <li>Скопируйте <b>ClientID</b> из карточки приложения</li>
          <li>Откройте в браузере:<br>
              <code>https://oauth.yandex.ru/authorize?response_type=token&amp;client_id=ВАШ_CLIENT_ID</code></li>
          <li>Нажмите <b>«Войти как ...»</b> — произойдёт редирект</li>
          <li>На открывшейся странице скопируйте токен и вставьте ниже</li>
        </ol>
        """)
        layout.addWidget(instructions)

        self.token_input = QLineEdit(self)
        self.token_input.setPlaceholderText("Вставьте OAuth-токен сюда")
        layout.addWidget(QLabel("OAuth-токен:"))
        layout.addWidget(self.token_input)

        btn_layout = QHBoxLayout()

        check_btn = QPushButton("Проверить и сохранить", self)
        check_btn.clicked.connect(self._verify)
        btn_layout.addWidget(check_btn)

        btn_layout.addStretch()

        cancel_btn = QPushButton("Отмена", self)
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        layout.addLayout(btn_layout)

    def _verify(self):
        token = self.token_input.text().strip()
        if not token:
            QMessageBox.warning(self, "Ошибка", "Введите токен")
            return
        try:
            api = disk_api.YaDiskAPI(token)
            info = api.get_disk_info()
            total = info.get("total_space", 0) / (1024**3)
            used = info.get("used_space", 0) / (1024**3)
            QMessageBox.information(
                self, "Успех!",
                f"✅ Токен работает!\n\n"
                f"Всего: {total:.1f} GB\nЗанято: {used:.1f} GB\n"
                f"Свободно: {total - used:.1f} GB",
            )
            self.token = token
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка",
                                 f"Не удалось подключиться:\n{e}")


class SettingsDialog(QDialog):
    def __init__(self, parent=None, on_cache_changed=None):
        super().__init__(parent)
        self._on_cache_changed = on_cache_changed
        self._old_cache = _cache_dir()
        self._closing = False
        self._update_check_thread = None
        self.update_requested_info = None
        pending = getattr(parent, "_pending_update", None) if parent is not None else None
        self._available_update = pending

        self.setWindowTitle("Настройки")
        self.setMinimumSize(520, 360)

        layout = QVBoxLayout(self)
        self._tabs = QTabWidget(self)
        layout.addWidget(self._tabs, 1)

        # ── Вкладка «Общие» ────────────────────────────────
        tab_general = QWidget(self)
        lay_general = QVBoxLayout(tab_general)

        grp_run = QGroupBox("Запуск", tab_general)
        frm_run = QFormLayout(grp_run)
        self._chk_autorun = QCheckBox("Автозапуск при старте Windows")
        self._chk_autorun.setChecked(_autorun_is_enabled())
        frm_run.addRow(self._chk_autorun)
        lay_general.addWidget(grp_run)

        grp_look = QGroupBox("Внешний вид", tab_general)
        frm_look = QFormLayout(grp_look)
        self._theme_combo = QComboBox()
        self._theme_combo.addItem("Системная", "system")
        self._theme_combo.addItem("Светлая", "light")
        self._theme_combo.addItem("Тёмная", "dark")
        current = db.get_theme()
        idx = self._theme_combo.findData(current)
        if idx >= 0:
            self._theme_combo.setCurrentIndex(idx)
        frm_look.addRow("Тема оформления:", self._theme_combo)
        # Live-переключение темы при выборе в комбобоксе
        self._theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self._chk_save_geo = QCheckBox("Сохранять положение окна")
        self._chk_save_geo.setChecked(db.get_save_window_geometry())
        frm_look.addRow(self._chk_save_geo)
        lay_general.addWidget(grp_look)
        lay_general.addStretch(1)
        self._tabs.addTab(tab_general, "Общие")

        # ── Вкладка «Файлы и кеш» ──────────────────────────
        tab_files = QWidget(self)
        lay_files = QVBoxLayout(tab_files)
        grp_files = QGroupBox("Расположение файлов", tab_files)
        frm_files = QFormLayout(grp_files)

        cache_layout = QHBoxLayout()
        self._cache_edit = QLineEdit(_cache_dir())
        browse_btn = QPushButton("Обзор…")
        cache_layout.addWidget(self._cache_edit, 1)
        cache_layout.addWidget(browse_btn)
        frm_files.addRow("Папка кеша:", cache_layout)

        self._chk_zip = QCheckBox(
            "Показывать «Скачать как ZIP» в контекстном меню папок")
        self._chk_zip.setChecked(db.get_zip_download_enabled())
        self._chk_zip.setToolTip(
            "Добавляет пункт «Скачать как ZIP» в контекстное меню папок.\n"
            "Архив скачивается в выбранную вами папку на ПК,\n"
            "не затрагивая кеш и базу данных.")
        frm_files.addRow(self._chk_zip)

        frm_files.addRow("База данных:", QLabel(db.DB_PATH))
        frm_files.addRow("Конфиг:", QLabel(db.CONFIG_PATH))
        lay_files.addWidget(grp_files)
        lay_files.addStretch(1)
        self._tabs.addTab(tab_files, "Файлы и кеш")

        # ── Вкладка «Обновления» ───────────────────────────
        tab_updates = QWidget(self)
        lay_updates = QVBoxLayout(tab_updates)

        version_row = QHBoxLayout()
        self._lbl_version = QLabel(f"Версия {VERSION}", tab_updates)
        ver_font = self._lbl_version.font()
        ver_font.setBold(True)
        self._lbl_version.setFont(ver_font)
        self._lbl_update_status = QLabel(tab_updates)
        self._lbl_update_status.setStyleSheet(_UPDATE_AVAILABLE_STYLE)
        self._lbl_update_status.setVisible(False)
        version_row.addWidget(self._lbl_version)
        version_row.addWidget(self._lbl_update_status)
        version_row.addStretch(1)
        lay_updates.addLayout(version_row)

        check_row = QHBoxLayout()
        self._lbl_last_check = QLabel(tab_updates)
        self._lbl_last_check.setWordWrap(True)
        check_row.addWidget(self._lbl_last_check, 1)
        self._btn_check_updates = QPushButton("Проверить обновления", tab_updates)
        self._btn_check_updates.clicked.connect(self._on_update_action_clicked)
        check_row.addWidget(self._btn_check_updates)
        lay_updates.addLayout(check_row)
        lay_updates.addSpacing(8)

        self._chk_updates = QCheckBox(
            "Проверять обновления автоматически", tab_updates)
        self._chk_updates.setChecked(db.get_check_updates_enabled())
        self._chk_updates.setToolTip(
            "При наличии новой версии на GitHub появится уведомление\n"
            "в трее — обновление займёт меньше минуты.\n"
            "Снятие отключает все фоновые проверки.")
        lay_updates.addWidget(self._chk_updates)

        self._chk_beta = QCheckBox("Обновляться до бета-версий", tab_updates)
        self._chk_beta.setChecked(db.get_update_beta_enabled())
        self._chk_beta.setToolTip(
            "Проверять и предлагать pre-release версии с GitHub.\n"
            "По умолчанию включено — все релизы выходят как pre-release.")
        lay_updates.addWidget(self._chk_beta)

        self._chk_auto = QCheckBox("Обновляться автоматически", tab_updates)
        self._chk_auto.setChecked(db.get_auto_update_enabled())
        self._chk_auto.setToolTip(
            "Обновления скачиваются и применяются в фоне, без вопросов,\n"
            "как в Яндекс Диск 3.0. Новое обновление применится\n"
            "при следующем перезапуске программы.")
        lay_updates.addWidget(self._chk_auto)
        lay_updates.addStretch(1)
        self._tabs.addTab(tab_updates, "Обновления")

        # ── Вкладка «Дополнительно» ────────────────────────
        tab_extra = QWidget(self)
        lay_extra = QVBoxLayout(tab_extra)
        grp_extra = QGroupBox("Дополнительные параметры", tab_extra)
        frm_extra = QFormLayout(grp_extra)
        self._chk_log_startup = QCheckBox(
            "Показывать окно лога при запуске")
        self._chk_log_startup.setChecked(db.get_show_log_on_startup())
        frm_extra.addRow(self._chk_log_startup)
        self._chk_net_heal = QCheckBox("Обход DNS-блокировок (DoH)")
        self._chk_net_heal.setChecked(bool(db.get_net_heal_enabled()))
        self._chk_net_heal.setToolTip(
            "Если DNS вашей сети блокирует Яндекс.Диск, имена будут\n"
            "резолвиться через DNS-over-HTTPS (Cloudflare/Google).\n"
            "Работает без админ-прав и не меняет системные настройки.")
        frm_extra.addRow(self._chk_net_heal)
        lay_extra.addWidget(grp_extra)
        lay_extra.addStretch(1)
        self._tabs.addTab(tab_extra, "Дополнительно")

        layout.addStretch()

        btn_box = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        btn_box.accepted.connect(self._save)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        # Сигнал для кнопки обзора
        browse_btn.clicked.connect(self._browse_cache)

        # Мастер-переключатель фоновых проверок
        self._chk_updates.toggled.connect(self._sync_update_dependents)
        self._sync_update_dependents()

        # Обновление относительного времени, пока окно открыто
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(60_000)
        self._refresh_timer.timeout.connect(self._refresh_last_check_label)

        self._refresh_last_check_label()
        self._refresh_update_available()

    def _sync_update_dependents(self):
        """Мастер-флажок гасит зависимые, но не сбрасывает их значения."""
        enabled = self._chk_updates.isChecked()
        self._chk_beta.setEnabled(enabled)
        self._chk_auto.setEnabled(enabled)

    def _refresh_last_check_label(self):
        if self._update_check_thread is not None:
            return
        self._lbl_last_check.setText(
            format_last_update_check(db.get_last_update_check()))

    def _refresh_update_available(self):
        """Показать известное обновление или «Обновлений нет»."""
        if self._available_update is not None:
            self._lbl_update_status.setText(
                f"Доступно обновление {self._available_update.version}")
            self._lbl_update_status.setStyleSheet(_UPDATE_AVAILABLE_STYLE)
            self._lbl_update_status.setVisible(True)
            self._btn_check_updates.setText("Обновить")
            return
        self._lbl_update_status.setStyleSheet("")
        rec = db.get_last_update_check()
        if rec and rec.get("ok"):
            self._lbl_update_status.setText("Обновлений нет")
            self._lbl_update_status.setVisible(True)
        else:
            self._lbl_update_status.setText("")
            self._lbl_update_status.setVisible(False)
        self._btn_check_updates.setText("Проверить обновления")

    def _on_update_action_clicked(self):
        if self._available_update is not None:
            # «Обновить»: сохраняем все настройки как OK и передаём сигнал
            # главному окну (оно откроет UpdateDialog и запустит скачивание).
            self.update_requested_info = self._available_update
            self._save()
            return
        self._start_update_check()

    def _start_update_check(self):
        if self._update_check_thread is not None:
            return
        if not updater.UPDATE_REPO:
            self._lbl_last_check.setText(
                "Проверка обновлений не настроена")
            return
        self._btn_check_updates.setEnabled(False)
        self._btn_check_updates.setText("Проверка…")
        self._lbl_last_check.setText("Проверка обновлений…")
        self._lbl_last_check.setToolTip("")
        thread_parent = self.parent()
        if thread_parent is None:
            thread_parent = self
        thread = updater.UpdateCheckThread(
            updater.UPDATE_REPO, VERSION,
            include_prerelease=self._chk_beta.isChecked(),
            parent=thread_parent)
        # Запись в config.json — даже если диалог закроют до окончания проверки
        thread.finished.connect(
            lambda _info, _err: db.set_last_update_check(
                time.time(), not bool(_err)))
        thread.finished.connect(self._on_check_finished)
        thread.finished.connect(thread.deleteLater)
        self._update_check_thread = thread
        thread.start()

    def _on_check_finished(self, info, error):
        self._update_check_thread = None
        db.set_last_update_check(time.time(), not bool(error))
        self._btn_check_updates.setEnabled(True)
        if error:
            logger.warning("Settings update check error: %s", error)
            self._lbl_last_check.setToolTip(str(error))
        else:
            self._lbl_last_check.setToolTip("")
            if info is not None:
                self._available_update = info
                # Запомнить найденное обновление в главном окне, чтобы при
                # повторном открытии настроек сразу показывались надпись и
                # «Обновить» (без уведомления трея).
                parent = self.parent()
                if parent is not None and hasattr(parent, "_pending_update"):
                    parent._pending_update = info
        self._refresh_update_available()
        self._refresh_last_check_label()

    def _browse_cache(self):
        chosen = QFileDialog.getExistingDirectory(
            self, 'Выберите папку для файлов',
            self._cache_edit.text(),
        )
        if chosen:
            self._cache_edit.setText(chosen)

    def _on_theme_changed(self):
        """Live-переключение темы — сразу при выборе в комбобоксе.

        Применение откладывается через singleShot(0): при клике по popup
        QComboBox сигнал currentIndexChanged эмитится ДО закрытия popup,
        а _apply_theme реполошит ВСЕ виджеты (app.allWidgets()) — включая
        открытый popup. Repolish открытого popup повреждает кучу Qt
        (STATUS_HEAP_CORRUPTION, 0xc0000374). singleShot(0) выполняется
        после обработки события клика — popup уже закрыт.
        """
        theme = self._theme_combo.currentData()
        logger.info("Theme selected in settings combo: %r (was %r)",
                    theme, db.get_theme())
        db.set_theme(theme)
        # Если диалог уже закрывается — НЕ запускаем live-apply. Иначе
        # _apply_theme выполняет app.setStyleSheet() во время уничтожения
        # комбобокса, что ломает кучу Qt (process завершается без traceback,
        # main.py «вылетает без ошибки»). Тема уже сохранена в БД выше —
        # применится при следующем запуске.
        if getattr(self, '_closing', False):
            return
        parent = self.parent()
        if parent and hasattr(parent, '_apply_theme'):
            QTimer.singleShot(0, parent._apply_theme)

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_last_check_label()
        self._refresh_timer.start()

    def hideEvent(self, event):
        self._refresh_timer.stop()
        super().hideEvent(event)

    def accept(self):
        """Помечаем диалог как закрывающийся ДО accept(), чтобы любой
        отложенный singleShot(0, _apply_theme) из _on_theme_changed
        не выполнился во время уничтожения виджетов диалога.
        """
        was_closing = self._closing
        self._closing = True
        try:
            self._refresh_timer.stop()
        except (AttributeError, RuntimeError):
            pass
        # Отключаем сигнал комбобокса, чтобы PaletteChange/SetStyleSheet
        # при apply не вызвал повторный currentIndexChanged на закрытом
        # диалоге (см. STATUS_HEAP_CORRUPTION в логе).
        if not was_closing:
            try:
                self._theme_combo.currentIndexChanged.disconnect()
            except (RuntimeError, TypeError):
                pass
        super().accept()

    def reject(self):
        was_closing = self._closing
        self._closing = True
        try:
            self._refresh_timer.stop()
        except (AttributeError, RuntimeError):
            pass
        if not was_closing:
            try:
                self._theme_combo.currentIndexChanged.disconnect()
            except (RuntimeError, TypeError):
                pass
        super().reject()

    def closeEvent(self, event):
        was_closing = self._closing
        self._closing = True
        try:
            self._refresh_timer.stop()
        except (AttributeError, RuntimeError):
            pass
        if not was_closing:
            try:
                self._theme_combo.currentIndexChanged.disconnect()
            except (RuntimeError, TypeError):
                pass
        super().closeEvent(event)

    def _save(self):
        _autorun_set(self._chk_autorun.isChecked())
        new_cache = self._cache_edit.text().strip()
        if new_cache and new_cache != self._old_cache:
            os.makedirs(new_cache, exist_ok=True)
            db.set_cache_dir(new_cache)
            if self._on_cache_changed:
                self._on_cache_changed(self._old_cache, new_cache)
        # Сохранить тему
        db.set_theme(self._theme_combo.currentData())
        # Сохранить настройку геометрии
        db.set_save_window_geometry(self._chk_save_geo.isChecked())
        # Сохранить настройку ZIP-скачивания
        db.set_zip_download_enabled(self._chk_zip.isChecked())
        # Сохранить настройку показа лога при запуске
        db.set_show_log_on_startup(self._chk_log_startup.isChecked())
        # Сохранить настройку авто-проверки обновлений
        db.set_check_updates_enabled(self._chk_updates.isChecked())
        # Сохранить настройку бета-версий (даже если флажок неактивен)
        db.set_update_beta_enabled(self._chk_beta.isChecked())
        # Сохранить настройку бесшумных обновлений
        db.set_auto_update_enabled(self._chk_auto.isChecked())
        # Сохранить настройку обхода DNS-блокировок
        db.set_net_heal_enabled(self._chk_net_heal.isChecked())
        # Тему НЕ переприменяем здесь: она уже применена вживую при выборе
        # в комбобоксе (_on_theme_changed). Повторный _apply_theme() при
        # закрытии диалога вызывает полный unpolish/polish всех виджетов,
        # что в PySide6 даёт STATUS_HEAP_CORRUPTION (0xc0000374).
        # Защита от крэша при клике OK сразу после live-apply: accept()
        # выставляет _closing=True и отключает сигнал комбобокса, чтобы
        # любой отложенный singleShot(0, _apply_theme) не выполнился
        # во время уничтожения виджетов диалога.
        self.accept()


class UpdateDialog(QDialog):
    """Окно обновления: предложение + скачивание с полосой прогресса.

    Жизненный цикл:
      1. Показывает версию и кнопки [Обновить] [Позже]
      2. [Обновить] → поток скачивания (UpdateDownloadThread), прогресс-бар
      3. Готово → apply_update() (frozen: скрытый bat, перезапуск) или
         сообщение с путём (dev: применить вручную).
    """

    def __init__(self, info: updater.UpdateInfo, parent=None):
        super().__init__(parent)
        self._info = info
        self._thread = None
        self._download_path = None
        self.setWindowTitle("Обновление YaDisk Manager")
        # WindowModal (не ApplicationModal): блокируется только окно
        # Менеджера; окно лога остаётся интерактивным во время обновления.
        self.setWindowModality(Qt.WindowModal)
        self.setFixedWidth(440)

        layout = QVBoxLayout(self)

        self._lbl_title = QLabel(
            f"Доступна новая версия <b>{info.version}</b>")
        self._lbl_title.setWordWrap(True)
        layout.addWidget(self._lbl_title)

        notes = (info.notes or "").strip()
        if notes:
            self._lbl_notes = QLabel(notes[:500])
            self._lbl_notes.setWordWrap(True)
            self._lbl_notes.setStyleSheet("color: #666; font-size: 11px;")
            layout.addWidget(self._lbl_notes)
        else:
            self._lbl_notes = None

        size_mb = info.size / 1048576 if info.size else 0
        self._lbl_status = QLabel(
            f"Размер: {size_mb:.1f} МБ. Скачивание займёт меньше минуты.")
        self._lbl_status.setWordWrap(True)
        layout.addWidget(self._lbl_status)

        self._bar = QProgressBar(self)
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setVisible(False)
        layout.addWidget(self._bar)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self._btn_update = QPushButton("Обновить")
        self._btn_update.setDefault(True)
        self._btn_update.clicked.connect(self._start_download)
        btns.addWidget(self._btn_update)
        self._btn_later = QPushButton("Позже")
        self._btn_later.clicked.connect(self.reject)
        btns.addWidget(self._btn_later)
        layout.addLayout(btns)

    def start_download(self):
        """Публичный запуск скачивания (например, из настроек сразу после OK)."""
        self._start_download()

    # ── Скачивание ────────────────────────────────────────

    def _start_download(self):
        self._btn_update.setEnabled(False)
        self._btn_later.setEnabled(False)
        self._bar.setVisible(True)
        self._lbl_status.setText("Скачивание обновления…")
        self._thread = updater.UpdateDownloadThread(self._info, parent=self)
        self._thread.progress.connect(self._on_progress)
        self._thread.finished.connect(self._on_downloaded)
        self._thread.start()

    def _on_progress(self, done: int, total: int):
        if total > 0:
            self._bar.setValue(int(done * 100 / total))
            self._lbl_status.setText(
                f"Скачивание: {done / 1048576:.1f} / {total / 1048576:.1f} МБ")
        else:
            self._bar.setRange(0, 0)  # неизвестный размер — индетерминант
            self._lbl_status.setText(f"Скачивание: {done / 1048576:.1f} МБ")

    def _on_downloaded(self, path, error):
        self._thread = None
        if error or not path:
            self._bar.setVisible(False)
            self._lbl_status.setText(f"Не удалось скачать обновление: {error}")
            self._btn_update.setText("Повторить")
            self._btn_update.setEnabled(True)
            self._btn_later.setEnabled(True)
            self._btn_update.clicked.disconnect()
            self._btn_update.clicked.connect(self._start_download)
            return
        self._download_path = path
        self._bar.setRange(0, 0)
        self._lbl_status.setText("Установка…")
        self._btn_later.setText("Закрыть")
        self._btn_later.setEnabled(True)
        ok = updater.apply_update(path)
        if ok:
            # apply_update.bat ждёт 3 сек, потом заменяет exe и запускает
            # новый. Закрываем приложение (и это окно).
            QTimer.singleShot(500, self._finish_and_quit)
        else:
            # dev-режим: только скачали
            self._lbl_status.setText(
                f"Скачано: {path}\nПримените вручную (dev-режим).")

    def _finish_and_quit(self):
        try:
            app = self.window().windowHandle()  # noqa: F841 — keep reference
        except Exception:
            pass
        self.accept()
        # Останавливаем Qt-приложение: bat переименует exe и запустит новый
        from PySide6.QtWidgets import QApplication
        QApplication.instance().quit()


class ConflictListDialog(QDialog):
    """Список отложенных конфликтов с массовым разрешением.

    Пользователь выделяет одну или несколько строк (Ctrl+A / «Выделить все»)
    и выбирает действие:
      * «Перезаписать облако» — оставить локальные версии;
      * «Скачать из облака» — заменить локальные версии облачными;
      * «Сохранить оба» — локальная версия копируется в облако под именем
        «<имя> (локальная копия <дата-время>)<ext>», а исходный путь
        получает облачную версию. Обе версии остаются и локально, и в облаке.
    """

    CHOICE_LOCAL = "local"
    CHOICE_CLOUD = "cloud"
    CHOICE_BOTH = "both"

    def __init__(self, conflicts: list[dict], parent=None):
        super().__init__(parent)
        self._conflicts = list(conflicts)
        self.choice = None
        self.selected_paths: list[str] = []

        self.setWindowTitle("Конфликты синхронизации")
        self.setMinimumSize(760, 320)
        self.setWindowModality(Qt.WindowModal)

        layout = QVBoxLayout(self)
        hint = QLabel(
            "Выберите конфликты (можно несколько) и действие для них. "
            "«Сохранить оба» оставит локальную копию в облаке рядом с "
            "исходным файлом, а исходный путь получит облачную версию.")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.table = QTableWidget(len(self._conflicts), 4, self)
        self.table.setHorizontalHeaderLabels(
            ["Файл", "Локально", "Облако", "MD5"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in (1, 2, 3):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self._fill_table()
        layout.addWidget(self.table, 1)

        select_row = QHBoxLayout()
        select_all = QPushButton("Выделить все", self)
        select_all.clicked.connect(self.table.selectAll)
        clear_sel = QPushButton("Снять выделение", self)
        clear_sel.clicked.connect(self.table.clearSelection)
        select_row.addWidget(select_all)
        select_row.addWidget(clear_sel)
        select_row.addStretch(1)
        layout.addLayout(select_row)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        btn_local = QPushButton("Перезаписать облако", self)
        btn_local.setToolTip("Оставить локальные версии и выгрузить их в облако")
        btn_local.clicked.connect(lambda: self._choose(self.CHOICE_LOCAL))
        btn_cloud = QPushButton("Скачать из облака", self)
        btn_cloud.setToolTip("Заменить локальные версии облачными")
        btn_cloud.clicked.connect(lambda: self._choose(self.CHOICE_CLOUD))
        btn_both = QPushButton("Сохранить оба", self)
        btn_both.setToolTip(
            "Локальную версию выгрузить рядом как «(локальная копия)», "
            "а исходный файл заменить облачной версией")
        btn_both.clicked.connect(lambda: self._choose(self.CHOICE_BOTH))
        btn_cancel = QPushButton("Отмена", self)
        btn_cancel.clicked.connect(self.reject)
        for btn in (btn_local, btn_cloud, btn_both, btn_cancel):
            buttons.addWidget(btn)
        layout.addLayout(buttons)

    def _fill_table(self) -> None:
        for row, conflict in enumerate(self._conflicts):
            cloud_path = conflict.get("cloud_path", "")
            local_path = conflict.get("local_path", "")
            try:
                st = os.stat(local_path)
                local_text = (f"{_human_size(st.st_size)}, "
                              f"{datetime.fromtimestamp(st.st_mtime):%d.%m.%Y %H:%M}")
            except OSError:
                local_text = "—"
            cloud_text = _human_size(conflict.get("cloud_size", 0))
            cloud_time = self._format_cloud_time(
                conflict.get("cloud_modified", ""))
            if cloud_time:
                cloud_text += f", {cloud_time}"
            local_md5 = (conflict.get("local_md5") or "")[:8] or "—"
            cloud_md5 = (conflict.get("cloud_md5") or "")[:8] or "—"
            values = [cloud_path, local_text, cloud_text,
                      f"{local_md5} / {cloud_md5}"]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(row, col, item)

    @staticmethod
    def _format_cloud_time(value: str) -> str:
        if not value:
            return ""
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt.strftime("%d.%m.%Y %H:%M")
        except Exception:
            return value[:19].replace("T", " ")

    def _choose(self, choice: str) -> None:
        rows = sorted({idx.row() for idx in
                       self.table.selectionModel().selectedRows()})
        if not rows:
            QMessageBox.information(
                self, "Конфликты",
                "Сначала выделите хотя бы один конфликт в списке.")
            return
        self.choice = choice
        self.selected_paths = [
            self._conflicts[row]["cloud_path"] for row in rows
            if 0 <= row < len(self._conflicts)]
        self.accept()
