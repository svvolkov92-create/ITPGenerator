"""Обновление программы: новая версия на GitHub Releases, загрузка установщика, запуск.

Установщик берётся только из выпусков репозитория программы и запускается только после сверки
контрольной суммы, которую публикует GitHub. Проекты и каталог при обновлении не затрагиваются.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from . import VERSION, userlib

REPO = "svvolkov92-create/ITPGenerator"
API = f"https://api.github.com/repos/{REPO}/releases"
MAX_SIZE = 300 * 1024 * 1024
_VERSION = re.compile(r"\d+\.\d+\.\d+")

# что изменилось в расчёте по версиям — показывается при открытии проекта, сохранённого раньше
CALC_CHANGES: list[tuple[str, list[str]]] = [
    ("0.10.0", ["Площадь теплообменников ГВС — по худшему из трёх режимов: точка излома, лето, Р1. Раньше считался "
                "только излом, поэтому у одноступенчатой схемы площадь может вырасти.",
                "Уставка РДД учитывает контуры с зависимым присоединением (потери самой системы).",
                "В проверки добавлены располагаемый напор по режимам, кавитация клапанов и РДД, рабочая точка насосов, "
                "диапазон расходомера — в старом проекте могут появиться новые замечания."]),
]


def parse(v: str) -> tuple[int, ...]:
    m = _VERSION.search(v or "")
    return tuple(int(x) for x in m.group(0).split(".")) if m else (0, 0, 0)


def calc_changes(since: str) -> list[dict]:
    """Изменения расчёта, появившиеся после версии since."""
    return [{"version": v, "items": items} for v, items in CALC_CHANGES if parse(since) < parse(v) <= parse(VERSION)]


def _get(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": f"ITP-Konstruktor/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)   # noqa: S310 — адреса только из констант и ответа API


def _asset(rel: dict) -> dict | None:
    v = ".".join(map(str, parse(str(rel.get("tag_name", "")))))
    name = f"ITP-Konstruktor-{v}-setup.exe"
    return next((a for a in rel.get("assets", []) if a.get("name") == name), None)


def check() -> dict:
    """Последний выпуск: новее ли он установленной версии и что в нём нового."""
    try:
        with _get(f"{API}/latest", 8) as r:
            rel = json.load(r)
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Не удалось проверить обновление: нет связи с GitHub ({exc}).") from exc
    asset = _asset(rel)
    v = ".".join(map(str, parse(str(rel.get("tag_name", "")))))
    return {"current": VERSION, "version": v, "newer": bool(asset) and parse(v) > parse(VERSION),
            "notes": str(rel.get("body") or "")[:6000], "size": (asset or {}).get("size", 0),
            "page": f"https://github.com/{REPO}/releases/tag/v{v}"}


def _folder() -> Path:
    p = userlib.user_dir() / "updates"
    p.mkdir(exist_ok=True)
    return p


def download(version: str) -> dict:
    """Установщик версии version в папку обновлений, со сверкой размера и SHA-256."""
    if not _VERSION.fullmatch(version):
        raise ValueError("Неверный номер версии.")
    try:
        with _get(f"{API}/tags/v{version}", 15) as r:
            rel = json.load(r)
        asset = _asset(rel)
        if not asset:
            raise ValueError(f"В выпуске {version} нет установщика.")
        url, size, digest = str(asset["browser_download_url"]), int(asset["size"]), str(asset.get("digest") or "")
        if not url.startswith(f"https://github.com/{REPO}/releases/download/") or size > MAX_SIZE:
            raise ValueError("Неожиданный адрес или размер установщика — обновление остановлено.")
        if not digest.startswith("sha256:"):
            raise ValueError("GitHub не сообщил контрольную сумму установщика — скачайте его со страницы выпуска.")
        target = _folder() / asset["name"]
        part = target.with_suffix(".part")
        h, n = hashlib.sha256(), 0
        with _get(url, 60) as r, part.open("wb") as out:
            while chunk := r.read(1 << 20):
                n += len(chunk)
                if n > size:
                    break
                h.update(chunk)
                out.write(chunk)
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Установщик не загружен: {exc}.") from exc
    if n != size or h.hexdigest() != digest.removeprefix("sha256:"):
        part.unlink(missing_ok=True)
        raise ValueError("Установщик загружен с ошибкой: контрольная сумма не сошлась. Повторите загрузку.")
    part.replace(target)
    for old in _folder().glob("ITP-Konstruktor-*-setup.exe"):
        if old != target:
            old.unlink(missing_ok=True)
    return {"path": str(target), "version": version}


def run(version: str) -> dict:
    """Запуск загруженного установщика. Программа после этого закрывается сама."""
    if not _VERSION.fullmatch(version):
        raise ValueError("Неверный номер версии.")
    path = _folder() / f"ITP-Konstruktor-{version}-setup.exe"
    if not path.is_file():
        raise ValueError("Установщик не загружен.")
    if os.name != "nt":
        raise ValueError("Установщик запускается только в Windows.")
    subprocess.Popen([str(path)], close_fds=True)
    return {"started": True}
