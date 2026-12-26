# YaDisk Manager — Bootstrap (L0)

> Identity: Python developer, PySide6 GUI, REST API integrations.
> Language: user speaks Russian, code/replies in Russian or English.
> Knowledge base root: `D:\\YandexDisk\\Sync\\Coding\\AIWikiVault`
> Current version: **0.13.2** (see `Backup/` for history)
>
> ## 📦 Версии и бэкапы
>
> **Правила бэкапа:**
> - После значительных изменений кода → обновить версию
> - Сохранить: `.py` (все корневые, включая `ui_*.py`), `.txt` в `Backup/{version}/`
> - Не копировать: `.md`, `.ico`, `LICENSE`, SVG-иконки (`Assets/`), `tests/`, `wiki/`, `bookmarks_tests/`, `Test/`, `__pycache__`
> - В `Backup/{ver}/` хранить **только** `.py` и `requirements.txt` — никаких `.bat`, `.iss`, `.gitignore`, `test_*.py`, `*.md`. Если такие файлы попали туда по ошибке, их нужно удалить (`git rm`), а не коммитить
> - Перед обновлением версии убедиться, что бэкап предыдущей версии сохранён
> - Записать информацию в AGENTS.md
>
> **Правила для untracked-файлов (дополнение):**
> - **Временные/служебные** (`*.bak`, `_timed_*.py`, `opencode.json`, `node_modules/`, `__pycache__/`, `.venv/`, `dist/`, `build/`) — **не коммитить**, добавить в `.gitignore`
> - **Артефакты сборки** (`YaDiskManager.exe`, `*.spec`, `*.pyc`, `*.new.exe`, `apply_update.bat`) — **не коммитить**, `.gitignore` или удалять перед коммитом. EXE распространяется через GitHub Releases
> - **Документация и планы** (`docs/`, `Reference/`, `*.md` в корне, кроме `CHANGELOG.md`, `DESIGN.md`, `README.md`, `AGENTS.md`) — коммитить **не нужно**; это рабочие материалы, не уходят в публичный репозиторий
> - **Бэкап-исключения**: в `Backup/{ver}/` хранить **только** `.py` и `requirements.txt` — все прочие файлы (`*.bat`, `*.iss`, `.gitignore`, `*.md`, `test_*.py`) **должны удаляться** из бэкапа, а не игнорироваться
> 
> **Правило ведения CHANGELOG.md (критичное):**
> - **Все внесённые изменения — сразу в CHANGELOG.md.** При любом изменении кода/конфига/сборки, которое влияет на поведение, UX, стабильность, установку или обновление — **немедленно** добавить запись в `CHANGELOG.md` в секцию `[Unreleased]` (если её нет — создать в самом верху после заголовка `# Changelog`, перед последней версией). Не откладывать на момент релиза.
> - **Перед релизом** переместить все записи из `[Unreleased]` в новый раздел `## v{new_ver} (YYYY-MM-DD)`, удалить пустой `[Unreleased]`.
> - **Формат**: краткие пункты по категориям (`Исправлено`, `Новое`, `Улучшено`, `Изменено`). Критичные фиксы помечать `(критическое)`. Если правка меняет поведение установки/обновления — явно это отражать.
> - **Не ссылаться на `PLANS.md`**: не указывать в `CHANGELOG.md` номера и пункты планов (например, «PLANS 3.16») — описывать изменение по существу.
> - **Не писать о тестах**: не перечислять в `CHANGELOG.md` тестовые файлы, число тестов и сценарии — только изменения продукта.
> - **Цель**: ничего не потерять между версиями. Лог изменений должен быть полным к моменту подготовки релиза.
> - **История версий — только в `CHANGELOG.md`.** В `DESIGN.md`, `PLANS.md` и `AGENTS.md` не вести разделы «Изменения v…», списки релизов и хронологию правок: там фиксируется текущее/целевое состояние и статус задач.
>
> **Правило DESIGN.md (критичное):**
> - `DESIGN.md` описывает **целевое состояние** программы — как она должна выглядеть и как быть устроена. Если задание пользователя или `PLANS.md` расходится с этим документом или описывает то, чего в нём нет, — **нужно немедленно отредактировать `DESIGN.md` под задание/план**.
>
> **Процедура синхронизации с GitHub (когда локальный main отстал):**
> 1. `git fetch origin` — увидеть расхождение
> 2. `git status -sb` — оценить объём локальных правок
> 3. Если локально-уникальных правок нет → `git checkout -- .` для синхронизации с HEAD, потом `git pull --rebase`
> 4. Если локально-уникальное есть → `git stash push -u -m "pre-pull"`, затем `git pull --rebase`, затем `git stash pop` и разрешить конфликты
> 5. **Не делать `git push` без явного запроса** — только после подтверждения пользователя
> 6. После синхронизации — сверить `_version.py` с origin: если разошлись, выяснить, какая версия идёт дальше, и при необходимости сделать release-commit
>
> ## 📦 Проект

**YaDisk Manager** — бесплатный on-demand клиент Яндекс.Диска для Windows (альтернатива десктопному приложению Яндекса после введения платной подписки).

### Архитектура

```
main.py              → точка входа, QApplication, инициализация
├── ui.py            → MainWindow (окно, трей, навигация, очереди, ~3.4 K)
│   ├── ui_shared.py          → константы, _svg_icon, _cache_dir, is_file_locked_error, хелперы
│   ├── ui_braille_spinner.py → анимированный спиннер (Braille)
│   ├── ui_wave_spinner.py    → индикатор загрузки (QLabel + QTimer, 9 px)
│   ├── ui_breadcrumbs.py     → BreadcrumbBar (кликабельный путь, адресная строка)
│   ├── ui_log.py             → LogSignal, LogHandler, LogWindow
│   ├── ui_workers.py         → DownloadWorker, UploadWorker, ZipDownloadWorker
│   ├── ui_tree_model.py      → FolderTreeItem, FolderTreeModel
│   ├── ui_table_model.py     → RowHoverDelegate, FileTableModel, FileTableSortModel
│   ├── ui_dialogs.py         → AuthDialog, SettingsDialog
│   ├── ui_threads.py         → 10 классов QThread (Sync, ApiList, Search, AllFiles, …)
├── ui_search_edit.py     → SearchEdit (строка поиска с историей)
├── updater.py            → система обновлений (GitHub Releases, прогресс, apply+relaunch)
├── net_heal.py           → обход DNS/TCP-блокировок (DoH, TTL-кэш IP, HealedAdapter)
├── l10n.py               → локализация лога (LogTranslatingFormatter, ru/en)
├── ipc.py                → TCP 127.0.0.1:43210 (управление из терминала; IPC_ENABLED)
├── sync.py          → двусторонняя MD5-синхронизация (full_sync, migrate_cache)
├── db.py            → SQLite (статусы файлов) + JSON-конфиг (токен)
├── disk_api.py      → REST API Яндекс.Диска (get_shared_session, CRUD, публичные ссылки)
├── watcher.py       → watchdog (следит за изменениями локального кеша → авто-загрузка)
├── research.md      → исследование вариантов обратной синхронизации
└── requirements.txt → PySide6, requests, watchdog
```

### Хранение данных

| Что | Путь |
|---|---|
| Кеш скачанных файлов | `%USERPROFILE%\.yadisk-cache\` (пользователь может указать другой путь) |
| База данных (SQLite) | `%APPDATA%\yadisk-client\yadisk.db` |
| Конфиг (токен) | `%APPDATA%\yadisk-client\config.json` |

### Запуск (без установки зависимостей в систему)

| Способ | Когда | Команда |
|---|---|---|
| **`YaDiskManager.exe`** | повседневный запуск (двойной клик) | — (собран PyInstaller'ом, Python не нужен) |
| **`run.bat`** | запуск из исходников | двойной клик → `.venv\Scripts\pythonw.exe main.py` |
| **dev-режим** | разработка/тесты | `.venv\Scripts\python main.py` (логи в консоль) |

Подготовка окружения (один раз, вместо `pip install` в систему):

```cmd
cd D:\Program_files\YaDiskManager
uv venv .venv --python "C:\Program Files\Python312\python.exe"
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
```

Логи (в т.ч. из exe без консоли): `%APPDATA%\yadisk-client\yadisk.log` (ротация: 1 МБ × 3 бэкапа, всего ≤4 МБ)

### 🔧 Релиз

**IPC (управление из терминала)** — `ipc.py` слушает TCP 127.0.0.1:43210.

| Что | Команда |
|---|---|
| Флаг вкл/выкл | `IPC_ENABLED = True` / `False` в `ipc.py:22` |
| Перезапуск | `python -c "from ipc import send_ipc_command; send_ipc_command('restart')"` |
| Показать окно | `python -c "from ipc import send_ipc_command; send_ipc_command('raise')"` |
| Завершить (чисто) | `python -c "from ipc import send_ipc_command; send_ipc_command('shutdown')"` |

**Правило:** перед компиляцией `.exe` или перед релизом (`.py`-дистрибутив) **обязательно** выставить `IPC_ENABLED = False` в `ipc.py`. В разработке держать `True`.

**Сборка exe:** `build_exe.bat` — автоматизирует правило: копирует исходники во временную папку, выставляет `IPC_ENABLED = False` только там (исходники в корне не трогает), собирает `YaDiskManager.exe` (onefile, иконка `icon-main.ico`) и кладёт в корень проекта. Требует `uv pip install --python .venv\Scripts\python.exe pyinstaller`.

### 📦 Инсталлер (Inno Setup)

- Скрипт: `installer.iss` (корень проекта). Сборка:
  `"D:\Program_files\InnoSetup\ISCC.exe" installer.iss` → `dist\Setup_YaDiskManager_v<ver>.exe`
- Inno Setup установлен портабельно в `D:\Program_files\InnoSetup` (не в систему).
- Инсталлер ставит в `%ProgramFiles%\YaDiskManager` (или в AppData при отказе от админ-прав), ярлык в меню «Пуск», опционально на рабочий стол, деинсталлятор. При удалении чистит артефакты апдейтера (`apply_update.bat`, `*.old`, `*.new.exe`).
- Версия в инсталлере — из `_version.py` (передавать через `/DMyAppVersion=` при сборке, по умолчанию в .iss).

### 🔄 Обновления (updater.py)

- **Заполнено**: `UPDATE_REPO = "KiM38RuS/yadisk-manager"` в `updater.py` — проверка обновлений включена.
- Релиз на GitHub: тег `v{ver}` + ассеты по правилу имён (см. «📦 Имена ассетов релиза»): `YaDiskManager_v{ver}_portable.exe` (обязательно) и `YaDiskManager_v{ver}_setup.exe` (инсталлер, опционально). Апдейтер ищет первый ассет, оканчивающийся на `.exe` и **не содержащий** `setup`.
- Обновление применяется только в frozen-режиме (exe): скачивание в `YaDiskManager.new.exe` рядом с текущим, скрытый `apply_update.bat` ждёт выхода приложения, переименовывает и запускает новый exe. В dev-режиме — только скачивание в temp.
- Авто-проверка: через 20 сек после старта и каждые 4 часа; уведомление в трее; настройка в Настройках (бесшумное автообновление по умолчанию вкл.).
- **Все релизы выпускаются как pre-release** (пользователь не хочет «сырые» версии под видом обычного релиза).
- **Галочка «Обновляться до бета-версий» включена по умолчанию** (`db.py: get_update_beta_enabled()` → `load_config().get("update_beta_enabled", True)`): GitHub `/releases/latest` НЕ отдаёт pre-release (404, если нет обычных релизов), поэтому апдейтер должен всегда ходить в `/releases?per_page=10` и брать свежую не-draft запись.
- **Перед релизом с pre-release** проверить, что `update_beta_enabled` по умолчанию `True` (иначе пользователи без галочки не увидят обновление). При выпуске обычного (stable) релиза — вернуть дефолт `False`.

### 📦 Имена ассетов релиза

Единый формат для **всех** релизов и pre-release — имя содержит версию и тип сборки:

| Тип | Шаблон имени | Пример (v0.12.2) | Обязателен |
|---|---|---|---|
| Портативная версия (onefile exe) | `YaDiskManager_v{ver}_portable.exe` | `YaDiskManager_v0.12.2_portable.exe` | **Да** |
| Установщик (Inno Setup) | `YaDiskManager_v{ver}_setup.exe` | `YaDiskManager_v0.12.2_setup.exe` | Опционально |

Правила:
- `{ver}` — версия **без** префикса `v`, совпадает с `_version.py` (например, `0.12.2`).
- **Версии на GitHub должны идти строго по порядку**: следующая версия = предыдущая + одно микро/минорное приращение. Нельзя пропускать номера (например, выпустить `0.12.4` после `0.12.2`). Всегда выпускать **следующую** по порядку версию.
- **Портативный** ассет обязателен и **не должен содержать `setup`** в имени: апдейтер берёт первый ассет, оканчивающийся на `.exe` и не содержащий `setup` (`updater.py: find_update`).
- **Установщик** обязан содержать `setup` в имени — иначе апдейтер по ошибке скачает инсталлер вместо портативного exe и «обновит» им приложение.
- Эти шаблоны нельзя менять без правки `updater.find_update()` — от них зависит авто-обновление.
- Чтобы Inno Setup выдавал нужное имя, в `installer.iss` задать `OutputBaseFilename=YaDiskManager_v{#MyAppVersion}_setup` (по умолчанию сейчас `Setup_YaDiskManager_v{#MyAppVersion}`).

### 📋 Цикл релиза (чек-лист)

Полный порядок действий при выпуске новой версии:

| # | Шаг | Команда / Действие |
|---|-----|-------------------|
| 1 | **Остановить приложение** (если запущено) | `python -c "from ipc import send_ipc_command; send_ipc_command('shutdown')"` |
| 2 | **Обновить CHANGELOG.md** | Вручную: описать все изменения с момента прошлой версии |
| 3 | **Обновить PLANS.md** | Убрать исправленные баги и выполненные пункты в секцию `[Unreleased]` в CHANGELOG.md, очистить инбокс от закрытых пунктов. Список выполненного не дублировать — история только в CHANGELOG.md |
| 4 | **Обновить DESIGN.md** | Отразить архитектурные изменения (новые методы, компоненты, связи) |
| 5 | **Скопировать бэкап** | `Backup/{old_ver}/` → `Backup/{new_ver}/` (все `.py` + `requirements.txt`); после правок кода — обновить бэкап повторно |
| 6 | **Собрать exe** | `build_exe.bat` (IPC выставится автоматически) |
| 7 | **Собрать инсталлер** | `"D:\Program_files\InnoSetup\ISCC.exe" installer.iss /DMyAppVersion={ver}` → `dist\YaDiskManager_v{ver}_setup.exe` (при заданном `OutputBaseFilename`, см. «📦 Имена ассетов релиза») |
| 8 | **Git commit + push** | `git add` (`.py`, `.md`, `Backup/`), `git commit`, `git push origin main` |
| 9 | **Git tag** | `git tag v{ver}`, `git push origin v{ver}` |
| 10 | **Создать релиз на GitHub** | `gh release create v{ver} YaDiskManager_v{ver}_portable.exe --prerelease --notes-file release-notes.md` (описание — только текущая версия, на русском; см. ниже) |
| 11 | **Переименовать сессию** | Переименовать текущую сессию в формат `YaDiskManager v{ver} [описание]`, если среда это поддерживает (см. «🏷️ Именование сессий») |

### 🖥️ Окружение агента (shell)

**Shell в OpenCode — PowerShell, а не bash.** Часть привычных приёмов не работает:

| Не работает | Симптом |
|---|---|
| `команда \| tail -N` / `\| grep` / `\| findstr` | `CommandNotFoundException: "tail" не является ...`; падает вся цепочка |
| `команда1 && команда2` | `ParserError: "&&" не является допустимым разделителем` |
| `Get-Content file.md` для русских файлов | кириллица в выводе превращается в `�?�?`; файл при этом цел — читать через `read`, а не через shell |

**Рабочие приёмы:**
- один вызов = одна команда, без пайпов и `&&`; несколько действий — несколько отдельных вызовов
- нужен полный вывод → перенаправить в файл и прочитать его: `python script.py > out.txt 2>&1`
- сложная логика/многострочный текст → записать `.py` через write в `C:\Users\KiM38RuS\AppData\Local\Temp\opencode\` и запустить `python script.py`
- `gh` при прямом вызове (без пайпов) работает; при проблемах — полный путь: `"C:\Program Files\GitHub CLI\gh.exe"`

**`git` и `.git/index.lock`:** если `git commit` падает с `Unable to create '.../.git/index.lock': File exists` — предыдущий git-процесс упал. Убедиться, что git не запущен, удалить `.git/index.lock`, повторить команду.

### 🌐 Создание релиза на GitHub (если `gh` CLI не найден)

**Проблема:** `gh` установлен и авторизован, но команды вида `gh ... | tail -N` падают в PowerShell (см. «🖥️ Окружение агента (shell)») — создаётся впечатление, что `gh` «не найден».

**Проверка:**
```cmd
where.exe gh            # показывает путь, если установлен: C:\Program Files\GitHub CLI\gh.exe
gh --version
gh auth status          # аккаунт KiM38RuS, scope repo
```

**Нюансы `gh` (проверено на v0.12.7):**
- Тег должен быть на origin **до** создания релиза: `git push origin v{ver}`. Иначе `gh release create` падает с `tag v{ver} exists locally but has not been pushed`.
- Флаг pre-release в JSON называется `isPrerelease` (не `prerelease`): `gh release view v{ver} --json isPrerelease,assets`.
- Проверка ассетов: `gh release view v{ver} --json assets --jq '.assets[].name'`.
- Правка только описания: подготовить файл заметок и выполнить `gh release edit v{ver} --notes-file release-notes.md`.

**Оформление описания релиза (важно):**
- Тело релиза — **только изменения текущей версии** (не весь `CHANGELOG.md`, без заголовка `# Changelog` и без секций предыдущих версий).
- Текст — **на русском**. Первый заголовок — `## v{ver} — краткое описание` (как в релизе v0.11.7), далее пункты изменений этой версии из `CHANGELOG.md`.
- Подготовить файл заметок (например `release-notes.md`) и передать его в `--notes-file`.

**Если `gh` установлен, но не в PATH:** использовать полный путь:
```cmd
"C:\Program Files\GitHub CLI\gh.exe" release create v{ver} \
    YaDiskManager_v{ver}_portable.exe \
    --title "v{ver}" \
    --notes-file release-notes.md \
    --prerelease
"C:\Program Files\GitHub CLI\gh.exe" release upload v{ver} dist\YaDiskManager_v{ver}_setup.exe
```

**Если `gh` НЕ установлен:** создать релиз вручную через браузер:
1. Открыть https://github.com/KiM38RuS/yadisk-manager/releases/new?tag=v{ver}
2. Выбрать существующий тег `v{ver}` (или создать из списка)
3. Включить **This is a pre-release**
4. Заголовок: `v{ver}`; тело — секция текущей версии из `CHANGELOG.md` (без `# Changelog`, только `## v{ver} — ...` и пункты этой версии, на русском)
5. Загрузить ассеты: `YaDiskManager_v{ver}_portable.exe` и `YaDiskManager_v{ver}_setup.exe`
6. Опубликовать релиз

**Авто-обновление:** убедиться, что `UPDATE_REPO = "KiM38RuS/yadisk-manager"` в `updater.py` и галочка беты (`update_beta_enabled`) по умолчанию `True`.

### 🏷️ Именование сессий

При изменении версии проекта (bump в `_version.py`) агент переименовывает текущую сессию в формат:
```
YaDiskManager v0.X.Y [краткое описание изменений]
```
Если среда не предоставляет средств переименования — шаг просто пропускается. Это позволяет легко находить в списке сессий, с какой версией велась работа.

### 🧪 Тестирование файловых операций (агентное)

Агент может самостоятельно тестировать файловые операции без GUI:

1. **Запустить программу** в фоне:
   ```bash
   cd D:\Program_files\YaDiskManager && python main.py
   ```
   (требуется OAuth-токен, иначе вылетит диалог — тестирование только после первой авторизации)

2. **Дождаться старта** (IPC-сервер поднимается на 127.0.0.1:43210):
   ```python
   from ipc import send_ipc_command
   resp = send_ipc_command('raise')  # проверить, что отвечает
   ```

3. **Выполнить операции** через API напрямую (не через GUI):
   ```python
   import db, disk_api
   api = disk_api.YaDiskAPI(db.get_token())
   # например: api.copy("/path/a", "/path/b", overwrite=False)
   ```
   **Проверить побочные эффекты** в БД:
   ```python
   database = db.Database()
   rec = database.get_file("/path/b")
   assert rec is not None
   ```

4. **Перезагрузить** (если менялись файлы, которые подхватываются при старте):
   ```python
   send_ipc_command('restart')
   ```

5. **Завершить чисто** (не оставляет мёртвый значок в трее):
   ```python
   send_ipc_command('shutdown')
   ```

6. **Проверить статус** `pending_ops`:
   ```python
   database = db.Database()
   ops = database.get_pending_ops()
   assert len(ops) == 0  # все операции должны быть завершены
   ```

**Ограничения:** 
- Без GUI нельзя кликнуть по кнопке «Скачать», «Удалить» и т.д. — только прямые API-вызовы.
- Drag-and-drop из Проводника не воспроизвести без GUI.
- Для тестов, где нужен UI (кнопки, двойной клик), требуется `computer_use` или ручной запуск пользователем.

## 🧠 Knowledge Layers

| Layer | Что | Когда грузить |
|-------|-----|---------------|
| **L0** | Этот файл (Bootstrap) | Всегда в контексте |
| **L1** | `wiki/_routing.md` + `wiki/_index.md` | Если тема не покрыта Quick Triggers |
| **L2** | `wiki/rules/*`, `wiki/references/*`, `wiki/architecture/*`, `wiki/workflows/*` | По триггеру из Quick Triggers |
| **L3** | `memory/inbox.md` + `memory/_protocol.md` | Проверить inbox при старте каждой сессии |

## ⚡ Quick Triggers (L2 — загружать по теме)

```yaml
triggers:
  - id: python-pyqt
    keywords: [python, pyside6, qt, qwidget, qapplication, qtreewidget, qtablewidget, qthread, qprogressbar]
    load:
      - wiki/references/uv-package-manager.md
      - wiki/rules/uv-install-best-practices.md
      # PySide6 специфика дописывается через self-learning

  - id: yandex-api
    keywords: [яндекс, yandex, disk, api, rest, oauth, token, upload, download, delete, публичная ссылка]
    load:
      - wiki/architecture/yandex-disk-api.md       # если есть
      - wiki/references/yandex-disk-rest-api.md    # если есть

  - id: sqlite
    keywords: [sqlite, database, db, таблица, запрос, sql, миграция]
    load:
      - wiki/references/python-sqlite-patterns.md  # если есть

  - id: watchdog
    keywords: [watchdog, watcher, observer, file system, файловый наблюдатель, авто-загрузка]
    load:
      - wiki/references/watchdog-usage.md          # если есть

  - id: windows-integration
    keywords: [windows, tray, трей, автозапуск, реестр, notification, уведомление, startup, shell]
    load:
      - wiki/rules/sound-notification.md

  - id: versioning
    keywords: [changelog, version, версионирование, bump, релиз]
    load:
      - wiki/rules/changelog-versioning.md

  - id: hooks
    keywords: [hook, хук, session-start, session-end, pre-compact, context injection]
    load:
      - wiki/references/claude-code-hooks.md
      - wiki/architecture/session-context-injection.md
```

Если ни один триггер не подошёл — читай `wiki/_routing.md` (полная YAML-таблица) или `wiki/_index.md` (оглавление).

## 📐 Проектные нюансы

### PySide6
- **Единственный QApplication** — создаётся один раз в `main.py`, живёт всё время программы.
- `app.setQuitOnLastWindowClosed(False)` — окно скрывается, трей остаётся.
- Воркеры через `QThread` / `QRunnable` — UI не блокировать.
- Сигналы/слоты — стандартный Qt-механизм (`Signal`, `Slot`).
- **Тесты GUI**: ловушки (реальное окно vs `MagicMock`, `cache_dir=""` → реальный кеш, адресат клавиш в `eventFilter`, проверка проводки сигналов, коды завершения `0xC0000005`/`0xC0000409`) — `AIWikiVault/wiki/references/pyside6-testing-traps.md`. Полный набор должен давать `exit 0`; падение подмножества с реальными окнами на финализации — известный дефект среды, не регрессия.

### REST API Яндекс.Диска
- OAuth-токен с правами на Яндекс.Диск (все галочки).
- API-лимит: 40 запросов/сек.
- Базовый URL: `https://cloud-api.yandex.net/v1/disk/`.
- Загрузка по частям (multipart) если файл большой — не реализовано, но имей в виду.

### SQLite (db.py)
- Статусы файлов: `cloud_only` (только в облаке), `downloaded` (скачан локально), `modified` (изменён локально), `syncing` (в процессе синхронизации), `deleting` (удаляется), `unknown` (неизвестный статус).
- Конфиг отдельно: `config.json` (токен, настройки).

### Watchdog (watcher.py)
- Следит за `%USERPROFILE%\.yadisk-cache\`.
- На события `modified`, `created`, `deleted` → авто-загрузка/синхронизация.
- Debounce изменений (не загружать 10 раз за секунду).

### Обратная синхронизация (облако → локальный кеш)
Реализована 3-слойным гибридом:
1. **Poll** (`_on_poll_result`, каждые 60с) — `GET /resources/last-uploaded?limit=50`, сравнивает `md5` с `last_sync_md5` для существующих downloaded файлов
2. **Bulk** (`_AllFilesThread`, каждые 15 мин) — полный обход всех файлов с пагинацией, `get_changed_downloaded_files()` находит расхождения
3. **Lazy nav** (`_load_folder_local`) — при открытии папки проверяет каждый downloaded файл
Все три слоя используют `_queue_reverse_meta_fetch()` → `MetaFetchThread` → `_on_reverse_meta_fetched()`:
- Если изменилось только облако → авто-скачивание
- Если изменилось и локально, и в облаке → конфликт (`_handle_conflict`)

### Синхронизация удалений и перемещений (v0.13.0)
- `VanishedResolveThread` (`ui_threads.py`) — файл скачан локально, но исчез из облака: локальная копия не менялась → `delete`; рядом есть облачный файл с тем же MD5 (`db.find_file_by_md5`) → `move` (перенос локальной копии, без повторной выгрузки); локально изменён → `conflict` (диалог).
- `_recently_uploaded` (30 с) и `_recently_downloaded` (5 с) (`ui.py`) — наборы-«глушилки» ложных событий: только что выгруженный файл не считается «исчезнувшим» при устаревшем листинге, а только что скачанный — локально изменённым.
- `_dirty_uploads` / `_upload_stamps` — `UploadWorker` отдаёт MD5 реально отправленных байтов; если файл изменился во время upload (`(size, mtime_ns)` в `_upload_stamps`), он помечается dirty и выгружается повторно без диалога.
- `UPLOAD_FLUSH_DELAY_MS = 250` + `UPLOAD_FLUSH_MAX_WAIT_MS = 1000` — debounce авто-выгрузки; потолок не даёт непрерывным событиям откладывать flush бесконечно.
- Офлайн-старт: дерево строится из SQLite (`_populate_tree_from_db` → `populate_children_from_db(..., status_override="unknown")`); при восстановлении связи `_on_reconnect_tree_loaded` обновляет только дерево, не сбивая таблицу и текущую папку, и запускается фоновая полная сверка `_start_bulk_sync()`.

### run.bat
- Путь в `run.bat` может отличаться от актуального — поправь при необходимости.

## 📝 Self-Learning (L3)

Агент пишет в `memory/inbox.md` при 4 триггерах:
1. **Неожиданное поведение системы** — ошибка, которой не ждал
2. **Workaround** — пришлось сделать что-то неочевидное
3. **Недокументированное API** — поведение не из документации
4. **Явная поправка от пользователя** — «нет, делай вот так»

### Жизненный цикл знания

```
draft (inbox, пишет агент)
  ↓ авто-промоут при повторе (2+ раза)
validated (wiki/rules/, подтверждено практикой)
  ↓ только с разрешения пользователя
core (этот файл, Critical Rules — конституция)
```

### Формат записи в inbox
```
[{TAG}] Краткое наблюдение
Почему это важно
Когда применять
```

## 🔧 SEK-команды

| Команда | Что делает |
|---------|------------|
| `ingest <path>` | Добавить внешний источник в wiki |
| `/inbox` | Показать текущие наблюдения агента |
| `/revoke [TAG]` | Удалить правило из wiki |
| `/promote` | Предложить продвинуть inbox → rules |
| `что в wiki про [тема]?` | Найти информацию (авто-роутинг) |
| `lint wiki` | Проверить здоровье wiki |

## ⚠️ Critical Rules

> Агент никогда не редактирует эту секцию. Только пользователь промоутит правила сюда.

- **Токен** — никогда не выводить токен в лог, чат, консоль. Только `db.get_token()` / `db.set_token()`.
- **Не блокировать UI** — все сетевые запросы и файловые операции через `QThread`.

## 📁 Структура вики (AIWikiVault)

```
AIWikiVault/
├── AGENTS.md              ← L0 Bootstrap (этот файл)
├── memory/                ← L3 Самообучение
│   ├── inbox.md           ← Конвейер новых знаний (≤20 записей)
│   └── _protocol.md       ← Инструкция по самообучению
├── wiki/                  ← L1+L2 База знаний
│   ├── _routing.md        ← YAML-маршрутизация (keywords → files)
│   ├── _index.md          ← Оглавление
│   ├── rules/             ← Правила с тегами [XXX-001]
│   ├── references/        ← Справочные материалы (API, синтаксис)
│   ├── architecture/      ← Архитектурные описания
│   ├── workflows/         ← Многошаговые процедуры
│   ├── concepts/          ← Концептуальные страницы
│   ├── entities/          ← Страницы сущностей
│   └── sources/           ← Саммари источников
├── raw/                   ← Сырые источники (ручное добавление)
│   └── projects/yandex-disk-manager/ ← источники этого проекта
├── daily/                 ← Архив сессий
├── hooks/                 ← Хуки Claude Code
└── scripts/               ← Python-скрипты (flush, compile, lint, query)
```

## 🔗 Полезные ссылки

- [API Яндекс.Диска REST](https://yandex.ru/dev/disk-api/doc/ru/)
- [PySide6 Documentation](https://doc.qt.io/qtfor6/)
- [Watchdog on PyPI](https://pypi.org/project/watchdog/)

## 📋 История версий

Полный лог изменений — в [`CHANGELOG.md`](CHANGELOG.md).
