"""Документы изготовителей из интернета: проверка ссылок, скачивание файлов, список файлов со страницы артикула.

Обращается только по адресам, которые выбрал инженер. Сохраняются только документы и чертежи, не программы;
скачанное само не открывается.
"""
from __future__ import annotations

import http.client
import re
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlsplit

from generators.dxf.eqdocs import CATALOG, CERT, MANUAL, MODEL, NOTE, PASSPORT, documents

from . import VERSION

MAX_FILE = 150 * 1024 * 1024
MAX_PAGE = 5 * 1024 * 1024
TYPES = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "application/zip": "zip",
         "application/msword": "doc", "image/vnd.dwg": "dwg",
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx"}
HTTP_TEXT = {403: "сайт не отдаёт документ программам", 404: "документа по этому адресу больше нет",
             410: "документа по этому адресу больше нет", 429: "сайт просит подождать"}
ALLOWED = {"pdf", "dwg", "dxf", "doc", "docx", "xls", "xlsx", "jpg", "jpeg", "png", "zip", "rar", "step", "stp", "igs"}
# вид файла по имени на странице артикула; порядок важен
BY_NAME = (("паспорт", PASSPORT), ("руководство", MANUAL), ("еаэс", CERT), ("сертификат", CERT), ("декларац", CERT),
           ("отказн", CERT), ("техническое описание", NOTE), ("тех.описание", NOTE), ("то ", NOTE),
           ("каталог", CATALOG), ("rc.", CATALOG))


def _clean(url: str) -> str:
    """Адрес для запроса: только http(s), кириллица и пробелы — в процентах."""
    p = urlsplit(url.strip())
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("Ссылка должна начинаться с http:// или https://")
    try:
        host = p.hostname.encode("idna").decode() + (f":{p.port}" if p.port else "")
    except (UnicodeError, ValueError) as exc:
        raise ValueError("Неверный адрес ссылки.") from exc
    return f"{p.scheme}://{host}{quote(p.path, safe='/%:@!$&()*+,;=~-._')}" + \
        (f"?{quote(p.query, safe='/%:@!$&()*+,;=~-._?')}" if p.query else "")


def _open(url: str, timeout: float = 25) -> Any:
    req = urllib.request.Request(_clean(url), headers={
        "User-Agent": f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) ITP-Konstruktor/{VERSION}",
        "Accept": "*/*", "Accept-Language": "ru,en;q=0.5"})
    try:
        return urllib.request.urlopen(req, timeout=timeout)     # noqa: S310 — схема проверена в _clean
    except urllib.error.HTTPError as exc:
        exc.close()
        raise ValueError(f"{HTTP_TEXT.get(exc.code, 'сайт ответил ошибкой')} (код {exc.code})") from exc
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
        raise ValueError(f"нет связи с сайтом: {getattr(exc, 'reason', exc)}") from exc


def _read(r: Any, limit: int) -> bytes:
    try:
        data = r.read(limit + 1)
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError(f"загрузка прервалась: {exc}") from exc
    if len(data) > limit:
        raise ValueError(f"файл больше {limit // 1024 // 1024} МБ")
    return data


def check(url: str) -> dict:
    """Открывается ли ссылка. Тело не загружается."""
    try:
        with _open(url, 15) as r:
            return {"ok": True, "text": "файл" if _ext(r, url) else "страница"}
    except ValueError as exc:
        return {"ok": False, "text": str(exc)}


def _ext(r: Any, url: str) -> str:
    """Расширение файла; пусто — это страница или неизвестный вид."""
    kind = r.headers.get_content_type()
    if kind == "text/html":
        return ""
    if kind in TYPES:
        return TYPES[kind]
    names = [r.headers.get_filename() or "", unquote(urlsplit(r.geturl()).path), unquote(urlsplit(url).path)]
    return next((e for e in (n.rsplit(".", 1)[-1].lower() for n in names if "." in n) if e in ALLOWED), "")


def safe(name: str, limit: int = 90) -> str:
    """Имя файла или папки, допустимое в Windows."""
    clean = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name))
    return clean.strip(" .")[:limit].strip(" .") or "документ"


def download(url: str, folder: Path, name: str) -> Path:
    """Файл документа в папку folder под именем name; расширение — по самому файлу."""
    with _open(url) as r:
        ext = _ext(r, url)
        if not ext:
            raise ValueError("по ссылке страница, а не файл: откройте её в браузере")
        data = _read(r, MAX_FILE)
    if ext == "pdf" and b"%PDF" not in data[:1024]:
        raise ValueError("вместо PDF сайт прислал другое содержимое")
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{safe(name)}.{ext}"
    part = out.with_suffix(out.suffix + ".part")
    part.write_bytes(data)
    part.replace(out)
    return out


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.found += [v for k, v in attrs if k == "href" and v]


def _kind(name: str) -> str:
    low = name.lower()
    if low.rsplit(".", 1)[-1] in ("dwg", "dxf", "step", "stp", "igs", "zip"):
        return MODEL
    return next((k for word, k in BY_NAME if word in low), NOTE)


def parse_files(html: str, base: str) -> list[dict]:
    """Файлы со страницы артикула: вид, название, адрес. Только с того же сайта."""
    p = _Links()
    p.feed(html)
    out: dict[str, dict] = {}
    for href in p.found:
        url = urljoin(base, href)
        path = unquote(urlsplit(url).path)
        if urlsplit(url).hostname != urlsplit(base).hostname or path.rsplit(".", 1)[-1].lower() not in ALLOWED:
            continue
        name = re.sub(r"^\d{5,}-", "", path.rsplit("/", 1)[-1])
        out.setdefault(url, {"kind": _kind(name), "title": name.rsplit(".", 1)[0].replace("_", " "), "url": url})
    order = [PASSPORT, MANUAL, CERT, NOTE, CATALOG, MODEL]
    return sorted(out.values(), key=lambda x: order.index(x["kind"]))


def article_files(root: Path, code: str) -> list[dict]:
    """Паспорт, руководство, декларации, чертежи со страницы артикула изготовителя."""
    if not re.fullmatch(r"[0-9A-Za-z+]{5,20}", code):
        raise ValueError("неверный артикул")
    url = documents(root)["article"]["url"].format(code=code)
    with _open(url) as r:
        if r.headers.get_content_type() != "text/html":
            raise ValueError("сайт прислал не страницу")
        html = _read(r, MAX_PAGE).decode(r.headers.get_content_charset() or "utf-8", "replace")
    files = parse_files(html, url)
    if not files:
        raise ValueError("на странице артикула файлов не нашлось: откройте её в браузере")
    return files
