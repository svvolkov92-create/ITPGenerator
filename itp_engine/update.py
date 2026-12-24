"""Обновление программы: загрузка установщика с GitHub Releases и запуск. Новую версию ищет окно программы.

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
    ("0.11.0", ["Насос с введённой характеристикой, рабочая точка которого правее её конца, теперь получает "
                "предупреждение о регулировании."]),
    ("0.11.1", ["Расход, температура и DN элемента — по участку трубы, где он стоит, а не общие на модуль. У "
                "двухступенчатой схемы через I ступень ГВС в Р1 идёт вся обратная вода отопления: DN арматуры после "
                "неё и проверка патрубков могут вырасти, у остальных элементов Т2 изменится температура.",
                "Спуск подпитки на схеме идёт своей линией: раньше он ложился на обратный трубопровод первого "
                "контура. Схема стала шире на 8 мм."]),
    ("0.12.0", ["Когда длины труб известны (помещение задано или длины введены), потери в обвязке считаются по "
                "участкам вместо настройки: меняются напор насосов, авторитет и Kvs клапанов, уставка РДД.",
                "DN предохранительного клапана — по СП 510.1325800.2022, табл. 8.3: при мощности 300–400 кВт теперь "
                "DN 20 вместо 25, свыше 1500 кВт — DN 32 вместо 40. Добавлена требуемая пропускная способность.",
                "Подача подпиточного насоса — заполнение систем за 5 ч. По ней же DN труб подпитки: раньше он был "
                "по нормативной утечке и получался мал.",
                "В спецификации после оборудования появились трубы и изоляция. У веток подпитки с разным DN — свои "
                "позиции, поэтому номера позиций могут сдвинуться."]),
    ("0.13.0", ["Схема с раскладкой «Авто по формату» собирается компактно: лист меньше, ручные сдвиги подписей и "
                "модулей проверьте. Прежний вид — раскладка «В два ряда» или «В один ряд».",
                "В компактной раскладке подпитка отбирается из общего обратного трубопровода после всех контуров: "
                "температура воды у насоса подпитки может измениться."]),
    ("0.14.0", ["Линии автоматики на схеме — с разрывом под номерами (ГОСТ 21.408-2013), пересечения труб — разрывом. "
                "Прежний вид возвращает кнопка «Линии» над схемой. Расчёт и спецификация не изменились."]),
    ("0.17.1", ["Исправлена уставка РДД: раньше она получалась мала. У двухступенчатой ГВС учтены потери I ступени на "
                "обратной воде отопления и допуск изготовителю на каждую ступень, проверяется и летний режим. Клапан "
                "ГВС подбирается по наибольшему расходу — часто это лето, а не излом. Уставка, "
                "Kvs регулирующих клапанов и РДД могут измениться — проверьте подбор и задание АК.",
                "Потери расходомеров и арматуры меньшего диаметра, чем труба, считаются по скорости в них самих, "
                "поэтому потери узла учёта стали больше."]),
    ("0.18.0", ["Программа находит переходы диаметров там, где DN трубы и арматуры разный. Они добавлены в потери, в "
                "спецификацию и на схему: уставка РДД и напор насосов могут немного вырасти, номера позиций изоляции — "
                "сдвинуться. Значки на схеме отключаются: «Вид схемы» или шаг «Гидравлика».",
                "Потери обвязки считаются отдельно в каждом режиме: Р1, излом, лето. Kvs клапанов и уставка РДД при "
                "известных длинах труб — по ним."]),
    ("0.18.1", ["Страница «Расчёт» показывает числа того же расчёта, что схема и записка. У прямого присоединения "
                "там были занижены расход сети и Kvs, в режиме Р2 — авторитет клапанов. Чертёж, спецификация и подбор "
                "не изменились."]),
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
