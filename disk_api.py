"""
Yandex Disk REST API client.
Документация: https://yandex.ru/dev/disk/rest/
"""

import os
import time
import logging
import threading
from typing import Optional
from collections import deque
from urllib.parse import quote

import requests

import net_heal

logger = logging.getLogger(__name__)

BASE_URL = "https://cloud-api.yandex.net/v1/disk"
MAX_RETRIES = 3
RETRY_DELAY = 1.0
OPERATION_POLL_INTERVAL = 1.0   # сек между опросами статуса операции
OPERATION_TIMEOUT = 300         # макс ждать завершения операции (5 мин)


class _RateLimiter:
    """Скользящее окно — не более max_per_second запросов в секунду."""

    def __init__(self, max_per_second: int = 40):
        self.max_per_second = max_per_second
        self._timestamps = deque()

    def wait(self) -> None:
        """При необходимости усыпить поток, чтобы не превысить лимит."""
        now = time.monotonic()
        # Удаляем метки старше 1 секунды
        while self._timestamps and self._timestamps[0] <= now - 1.0:
            self._timestamps.popleft()

        if len(self._timestamps) >= self.max_per_second:
            # Окно заполнено — спим до освобождения места
            sleep_for = 1.0 - (now - self._timestamps[0])
            if sleep_for > 0:
                time.sleep(sleep_for)
            now = time.monotonic()
            # После сна чистим окно заново
            while self._timestamps and self._timestamps[0] <= now - 1.0:
                self._timestamps.popleft()

        self._timestamps.append(now)


class YaDiskError(Exception):
    """Ошибка API Яндекс.Диска."""


class AuthError(YaDiskError):
    """Ошибка авторизации — токен недействителен."""


def _error_message(resp) -> str:
    """Извлечь текст ошибки; тело может быть не-JSON (HTML от прокси/CDN)."""
    try:
        return resp.json().get("message", resp.text)
    except ValueError:
        return resp.text


# Размер пула для ВСЕХ requests.Session в проекте.
# 30 — чтобы 35+ одновременных скачиваний не блокировались стандартным 1.
# См. PLANS.md 2.15: голые requests.get() в updater.py и net_heal.DoHResolver
# создавали дефолтную сессию с maxsize=1 — каждое обращение к GitHub/DoH
# лог-засоряло 'Connection pool is full, discarding connection'.
POOL_SIZE = 30

_shared_session: requests.Session | None = None
_shared_session_lock = threading.Lock()


def get_shared_session() -> requests.Session:
    """Общая requests.Session для модулей проекта (updater, net_heal и т.п.).

    Возвращает сессию с HTTPAdapter(pool_connections=POOL_SIZE,
    pool_maxsize=POOL_SIZE), смонтированным на http:// и https://. Это решает
    проблему 'Connection pool size: 1' для всех клиентов, которые раньше
    использовали голые requests.get() (каждый вызов = новая сессия
    с дефолтным пулом 1).

    Не использовать для обращений к cloud-api.yandex.net — YaDiskAPI держит
    собственную сессию (с HealedAdapter и заголовком Authorization), а эта
    сессия ходит в GitHub/DoH и НЕ должна носить OAuth-токен Яндекса;
    иначе токен утечёт на api.github.com (см. updater.fetch_latest_release).
    """
    global _shared_session
    if _shared_session is not None:
        return _shared_session
    with _shared_session_lock:
        if _shared_session is not None:
            return _shared_session
        session = requests.Session()
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=POOL_SIZE, pool_maxsize=POOL_SIZE)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        _shared_session = session
        return session


class YaDiskAPI:
    """Тонкая обёртка над REST API Яндекс.Диска.

    Держит СВОЮ requests.Session с пулом соединений POOL_SIZE=30 — общая
    сессия (get_shared_session) исключена, иначе заголовок
    'Authorization: OAuth <token>' уезжал бы вместе с ней на api.github.com
    (updater) и в DoH-резолвер. Свой пул избавляет от предупреждений
    'Connection pool is full, discarding connection:
    cloud-api.yandex.net. Connection pool size: 1' при высокой нагрузке.
    Документация: https://yandex.ru/dev/disk/rest/
    """

    def __init__(self, token: str, net_heal_enabled_fn=None):
        self.token = token
        # Приватная сессия: OAuth-токен Яндекса НЕ должен попадать в
        # get_shared_session() (её использует updater для api.github.com).
        self._session = requests.Session()
        # Пул POOL_SIZE, а не дефолтный maxsize=1: 35+ одновременных
        # скачиваний иначе лог-засоряют "Connection pool is full, discarding
        # connection: cloud-api.yandex.net. Connection pool size: 1".
        if net_heal_enabled_fn is not None:
            # Обход DNS/TCP-блокировок: системный DNS первый, при сбое —
            # кэш IP / DNS-over-HTTPS (см. net_heal.py).
            adapter = net_heal.HealedAdapter(
                pool_connections=POOL_SIZE, pool_maxsize=POOL_SIZE,
                enabled_fn=net_heal_enabled_fn)
        else:
            adapter = requests.adapters.HTTPAdapter(
                pool_connections=POOL_SIZE, pool_maxsize=POOL_SIZE)
        self._session.mount("https://", adapter)
        self._rate_limiter = _RateLimiter()
        self._session.headers.update({
            "Authorization": f"OAuth {token}",
            "Content-Type": "application/json",
        })

    # ── helpers ──────────────────────────────────────────

    @staticmethod
    def _normalize_item_paths(items: list[dict]) -> list[dict]:
        """Нормализовать пути: убрать 'disk:' + гарантировать ведущий '/'.

        API Яндекс.Диска может вернуть path как:
          'disk:/foo/bar'  → '/foo/bar'
          '/foo/bar'       → '/foo/bar'
          'foo/bar'        → '/foo/bar'
        В БД и локальной навигации используем '/foo/bar'.
        """
        for item in items:
            p = item.get("path", "")
            # Убираем префикс disk:
            if p.startswith("disk:"):
                p = p[5:]
            # Гарантируем ведущий /
            if not p.startswith("/"):
                p = "/" + p
            item["path"] = p
        return items

    @staticmethod
    def _normalize_item_path(item: dict) -> dict:
        """Нормализовать путь одного элемента."""
        p = item.get("path", "")
        if p.startswith("disk:"):
            p = p[5:]
        if not p.startswith("/"):
            p = "/" + p
        item["path"] = p
        return item

    def _request(self, method: str, path: str, **kwargs) -> dict:
        """Выполнить запрос к API с повторными попытками."""
        self._rate_limiter.wait()
        url = f"{BASE_URL}{path}"
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = self._session.request(method, url, timeout=30, **kwargs)
            except requests.RequestException as e:
                if attempt == MAX_RETRIES:
                    raise YaDiskError(f"Network error: {e}") from e
                time.sleep(RETRY_DELAY * attempt)
                continue

            if resp.status_code in (429, 503):
                time.sleep(RETRY_DELAY * attempt)
                continue

            if resp.status_code == 401:
                raise AuthError(f"HTTP {resp.status_code}: {_error_message(resp)}")

            if resp.status_code >= 400:
                raise YaDiskError(f"HTTP {resp.status_code}: {_error_message(resp)}")

            # 204 No Content — нет тела
            if resp.status_code == 204:
                return {}

            try:
                return resp.json()
            except ValueError as e:
                raise YaDiskError(f"Invalid JSON response: {e}") from e

        raise YaDiskError("Max retries exceeded")

    def _get_download_href(self, path: str) -> str:
        """Получить временную ссылку на скачивание."""
        data = self._request(
            "GET",
            f"/resources/download?path={quote(path, safe='')}",
        )
        href = data.get("href")
        if not href:
            raise YaDiskError(f"No download href for {path}")
        return href

    def _get_upload_href(self, path: str) -> str:
        """Получить временную ссылку на загрузку."""
        data = self._request(
            "GET",
            f"/resources/upload?path={quote(path, safe='')}&overwrite=true",
        )
        href = data.get("href")
        if not href:
            raise YaDiskError(f"No upload href for {path}")
        return href

    # ── информация ───────────────────────────────────────

    def get_disk_info(self) -> dict:
        """Общая информация о диске (размер, место, etc.)."""
        return self._request("GET", "/")

    # ── навигация ────────────────────────────────────────

    def list_folder(self, path: str = "/", limit: int = 200,
                    offset: int = 0) -> list[dict]:
        """Список файлов и папок в указанной директории."""
        data = self._request(
            "GET",
            f"/resources?path={quote(path, safe='')}"
            f"&limit={limit}&offset={offset}",
        )
        embedded = data.get("_embedded") or {}
        items = embedded.get("items", [])
        # докачка, если превышен лимит
        total = embedded.get("total", 0)
        while len(items) < total:
            offset += limit
            data = self._request(
                "GET",
                f"/resources?path={quote(path, safe='')}"
                f"&limit={limit}&offset={offset}",
            )
            items.extend(data.get("_embedded", {}).get("items", []))
        return self._normalize_item_paths(items)

    def get_meta(self, path: str) -> dict:
        """Мета-информация о конкретном файле/папке."""
        result = self._request(
            "GET",
            f"/resources?path={quote(path, safe='')}",
        )
        return self._normalize_item_path(result)

    def get_all_files_page(self, limit: int = 200,
                           offset: int = 0) -> list[dict]:
        """Одна страница /resources/files.

        Возвращает список элементов (пустой = конец списка).
        Вынесено из get_all_files для постраничной обработки
        с сохранением прогресса между запросами.
        """
        data = self._request(
            "GET",
            f"/resources/files?limit={limit}&offset={offset}",
        )
        page = data.get("items", [])
        return self._normalize_item_paths(page)

    def get_all_files(self, limit: int = 200, offset: int = 0) -> list[dict]:
        """Плоский список всех файлов на диске с пагинацией по страницам.

        API /resources/files НЕ возвращает поле total, в отличие от /resources.
        Пагинация: пока страница содержит ровно limit элементов — запрашиваем следующую.
        """
        items: list[dict] = []
        while True:
            page = self.get_all_files_page(limit, offset)
            if not page:
                break
            items.extend(page)
            # Последняя страница: вернулось меньше элементов, чем запрашивали
            if len(page) < limit:
                break
            offset += limit
        return items

    # ── загрузка / скачивание ────────────────────────────

    def get_download_url(self, path: str) -> str:
        """Временная ссылка на скачивание файла."""
        return self._get_download_href(path)

    def download_file(self, path: str, local_path: str) -> None:
        """Скачать файл с Диска в локальный файл."""
        href = self.get_download_url(path)
        try:
            with self._session.get(href, stream=True, timeout=60) as resp:
                resp.raise_for_status()
                with open(local_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
        except Exception:
            # Не оставляем недокачанный файл
            try:
                if os.path.exists(local_path):
                    os.remove(local_path)
            except OSError:
                pass
            raise

    def get_upload_url(self, path: str) -> str:
        """Временная ссылка для загрузки файла."""
        return self._get_upload_href(path)

    def ensure_folder_path(self, path: str) -> None:
        """Создать все родительские папки для указанного пути, если их нет.
        Например, ensure_folder_path('/Sync/Coding/main.py') создаст
        /Sync, /Sync/Coding и /Sync/Coding/ (если путь заканчивается на / — папка).
        """
        path = path.strip()
        if not path.startswith("/"):
            path = "/" + path
        parts = path.strip("/").split("/")[:-1]  # все, кроме имени файла
        acc = ""
        for part in parts:
            acc += "/" + part
            try:
                self.create_folder(acc)
            except YaDiskError as e:
                if "409" in str(e) or "already exists" in str(e).lower():
                    pass  # папка уже существует — ок
                elif "404" in str(e):
                    pass  # корень не создаётся
                else:
                    logger.debug("ensure_folder_path: %s — %s", acc, e)

    def upload_file(self, local_path: str, cloud_path: str) -> int:
        """Загрузить локальный файл на Диск. Возвращает HTTP-статус."""
        href = self.get_upload_url(cloud_path)
        total = os.path.getsize(local_path)
        with open(local_path, "rb") as f:
            resp = self._session.put(href, data=f, timeout=120)
        resp.raise_for_status()
        return resp.status_code

    # ── операция с асинхронным завершением ────────────────

    def _wait_operation(self, operation_id: str) -> None:
        """Дождаться завершения асинхронной операции по operation_id."""
        deadline = time.monotonic() + OPERATION_TIMEOUT
        while time.monotonic() < deadline:
            time.sleep(OPERATION_POLL_INTERVAL)
            try:
                data = self._request("GET", f"/operations/{quote(operation_id, safe='')}")
            except YaDiskError as e:
                # 404 = операция уже завершена и удалена
                if "404" in str(e) or "Not Found" in str(e):
                    logger.debug("Operation %s not found (likely completed)", operation_id)
                    return
                raise
            status = data.get("status", "")
            if status == "success":
                logger.debug("Operation %s completed", operation_id)
                return
            if status == "failure":
                desc = data.get("description", "Unknown error")
                raise YaDiskError(f"Operation failed: {desc}")
            # status == "in-progress" — продолжаем ждать
        raise YaDiskError(f"Operation {operation_id} timed out after {OPERATION_TIMEOUT}s")

    # ── операции с файлами ───────────────────────────────

    def delete(self, path: str, permanently: bool = True) -> None:
        """Удалить файл или папку (по умолчанию — навсегда, без Корзины)."""
        self._request(
            "DELETE",
            f"/resources?path={quote(path, safe='')}"
            f"&permanently={'true' if permanently else 'false'}",
        )

    def create_folder(self, path: str) -> None:
        """Создать папку."""
        self._request("PUT", f"/resources?path={quote(path, safe='')}")

    def move(self, src: str, dst: str, overwrite: bool = False) -> None:
        """Переместить/переименовать. Дожидается завершения async-операции."""
        data = self._request(
            "POST",
            f"/resources/move?from={quote(src, safe='')}"
            f"&path={quote(dst, safe='')}"
            f"&overwrite={'true' if overwrite else 'false'}",
        )
        self._wait_operation_link(data)

    def copy(self, src: str, dst: str, overwrite: bool = False) -> None:
        """Скопировать. Дожидается завершения async-операции."""
        data = self._request(
            "POST",
            f"/resources/copy?from={quote(src, safe='')}"
            f"&path={quote(dst, safe='')}"
            f"&overwrite={'true' if overwrite else 'false'}",
        )
        self._wait_operation_link(data)

    @staticmethod
    def _operation_id_from_link(data: Optional[dict]) -> Optional[str]:
        """Достать operation_id из 202-ответа.

        API возвращает Link-объект {"href": ".../operations/<id>"} без
        отдельного поля operation_id — id берём из хвоста href.
        """
        if not data:
            return None
        op_id = data.get("operation_id")
        if op_id:
            return str(op_id)
        href = data.get("href") or ""
        if "/operations/" in href:
            return href.rstrip("/").rsplit("/", 1)[-1] or None
        return None

    def _wait_operation_link(self, data: Optional[dict]) -> None:
        """Если ответ содержит ссылку на операцию — дождаться её завершения."""
        op_id = self._operation_id_from_link(data)
        if op_id:
            self._wait_operation(op_id)

    # ── публичная ссылка ─────────────────────────────────

    def publish(self, path: str) -> str:
        """Сделать файл публичным и вернуть ссылку.

        PUT /publish отвечает 202 с Link-объектом операции — сам public_url
        появляется в метаданных ресурса, поэтому дочитываем его через GET.
        """
        self._request(
            "PUT",
            f"/resources/publish?path={quote(path, safe='')}",
        )
        data = self._request(
            "GET",
            f"/resources?path={quote(path, safe='')}&fields=public_url",
        )
        return data.get("public_url", "")

    def unpublish(self, path: str) -> None:
        """Убрать публичный доступ."""
        self._request(
            "PUT",
            f"/resources/unpublish?path={quote(path, safe='')}",
        )

    # ── recent ───────────────────────────────────────────

    def get_recent_uploaded(self, limit: int = 50) -> list[dict]:
        """Недавно загруженные файлы."""
        data = self._request("GET", f"/resources/last-uploaded?limit={limit}")
        items = data.get("items", [])
        return self._normalize_item_paths(items)
