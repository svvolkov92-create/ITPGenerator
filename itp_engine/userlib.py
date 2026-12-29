"""Данные мастерской на этом компьютере: каталог оборудования и шаблоны проектов.

Лежат в папке пользователя (Windows: %APPDATA%\\ITP-Konstruktor), а не в файле проекта: общие для всех
проектов. Путь можно переопределить переменной ITP_USER_DIR (тесты, общая сетевая папка мастерской).
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import IO

CATALOG_KINDS = ("pump", "valve", "rdd", "hx", "tank", "safety", "meter", "auto", "generic")
CATALOG_FIELDS = ("MARKA", "ZAVOD", "F", "G", "H", "N", "KVS", "DN", "DP_SET", "V", "PSET", "MASSA", "PRIM", "QH", "Z",
                  "GAB")
TEMPLATE_FORMAT = "itp-constructor-template"
DRAFT_FORMAT = "itp-constructor-draft"


def user_dir() -> Path:
    env = os.environ.get("ITP_USER_DIR")
    if env:
        base = Path(env)
    elif os.name == "nt" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / "ITP-Konstruktor"
    else:
        base = Path.home() / ".config" / "itp-konstruktor"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _write(path: Path, data: object) -> None:
    """Через временный файл: сбой записи не портит прежний каталог."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------------- каталог
def catalog_path() -> Path:
    return user_dir() / "catalog.json"


def load_catalog() -> list[dict]:
    p = catalog_path()
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Каталог оборудования не читается ({p}): {exc}") from exc
    return [x for x in data.get("items", []) if isinstance(x, dict)]


def clean_item(x: dict, n: int) -> dict:
    kind = str(x.get("kind", ""))
    if kind not in CATALOG_KINDS:
        raise ValueError(f"Строка {n}: неизвестный тип оборудования «{kind}».")
    item = {"kind": kind, "id": str(x.get("id") or f"{kind}-{n}")}
    for k in CATALOG_FIELDS:
        v = x.get(k)
        if v not in (None, ""):
            item[k] = str(v).strip()[:200]
    if not item.get("MARKA"):
        raise ValueError(f"Строка {n}: нет марки.")
    return item


def save_catalog(items: list[dict]) -> list[dict]:
    if not isinstance(items, list):
        raise ValueError("Каталог — список позиций.")
    clean = [clean_item(x, i) for i, x in enumerate(items, 1)]
    _write(catalog_path(), {"format": "itp-constructor-catalog", "saved": datetime.now().isoformat(timespec="seconds"),
                            "items": clean})
    return clean


# ---------------------------------------------------------------------- настройки мастерской
SETTINGS_FORMAT = "itp-constructor-settings"
SETTINGS_GROUPS = {"cfg": (int, float), "sheet": (str, bool), "release": (str, bool), "pick": (str,)}


def settings_path() -> Path:
    return user_dir() / "settings.json"


def clean_settings(values: object) -> dict[str, dict]:
    """Только известные группы и простые значения: файл могут править руками или передать с другой машины."""
    if not isinstance(values, dict):
        raise ValueError("Настройки — набор групп со значениями.")
    out: dict[str, dict] = {}
    for group, types in SETTINGS_GROUPS.items():
        items = values.get(group) or {}
        if not isinstance(items, dict):
            raise ValueError(f"Настройки «{group}» не читаются.")
        out[group] = {}
        for k, v in items.items():
            if isinstance(v, bool) and bool not in types or not isinstance(v, types):
                raise ValueError(f"Настройка «{group}.{k}»: недопустимое значение {v!r}.")
            out[group][str(k)[:40]] = v[:300] if isinstance(v, str) else v
    return out


def load_settings() -> dict[str, dict]:
    p = settings_path()
    if not p.exists():
        return clean_settings({})
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Настройки мастерской не читаются ({p}): {exc}") from exc
    return clean_settings(data.get("values") if isinstance(data, dict) else None)


def save_settings(values: dict) -> dict[str, dict]:
    clean = clean_settings(values)
    _write(settings_path(), {"format": SETTINGS_FORMAT, "saved": datetime.now().isoformat(timespec="seconds"),
                             "values": clean})
    return clean


# ---------------------------------------------------------------------- шаблоны
def _tdir() -> Path:
    d = user_dir() / "templates"
    d.mkdir(exist_ok=True)
    return d


def _safe(name: str) -> str:
    s = re.sub(r"[^\w\s.\-«»()×]", "_", name.strip())[:80].strip()
    if not s:
        raise ValueError("Пустое название шаблона.")
    return s


def list_templates() -> list[dict]:
    out = []
    for p in sorted(_tdir().glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("format") == TEMPLATE_FORMAT:
            out.append({"name": data.get("name", p.stem), "saved": data.get("saved", ""), "note": data.get("note", "")})
    return out


def save_template(name: str, project: dict, note: str = "") -> dict:
    if not isinstance(project, dict):
        raise ValueError("Нет данных проекта.")
    _write(_tdir() / f"{_safe(name)}.json", {"format": TEMPLATE_FORMAT, "name": name.strip(), "note": note,
                                             "saved": datetime.now().isoformat(timespec="seconds"), "project": project})
    return {"name": name.strip()}


def load_template(name: str) -> dict:
    p = _tdir() / f"{_safe(name)}.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Шаблон «{name}» не читается: {exc}") from exc
    return {"name": data.get("name", name), "project": data["project"]}


def delete_template(name: str) -> dict:
    p = _tdir() / f"{_safe(name)}.json"
    if p.exists():
        p.unlink()
    return {"name": name}


# ---------------------------------------------------------------------- копии несохранённой работы
_DRAFTS: dict[str, IO[str]] = {}        # копии этого запуска: файл-замок открыт, пока программа работает


def _drafts() -> Path:
    d = user_dir() / "autosave"
    d.mkdir(exist_ok=True)
    return d


def _lock(path: Path) -> IO[str] | None:
    """Занять файл-замок. None — занят другим окном программы. После сбоя замок снимает система."""
    f = path.open("a+", encoding="utf-8")
    try:
        if sys.platform == "win32":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def draft_put(draft: str, project: dict, path: str = "") -> dict:
    """Копия открытого проекта. Файл инженера не трогаем: копия лежит отдельно, в папке пользователя."""
    name = _safe(draft)
    if name not in _DRAFTS:
        lock = _lock(_drafts() / f"{name}.lock")
        if lock is None:
            raise ValueError("Копия проекта занята другим окном программы.")
        _DRAFTS[name] = lock
    at = datetime.now().timestamp()
    _write(_drafts() / f"{name}.json", {"format": DRAFT_FORMAT, "at": at, "path": path, "project": project})
    return {"at": at}


def draft_list() -> dict:
    """Копии, которые остались от прерванных запусков, новые — первыми."""
    out = []
    for p in _drafts().glob("*.json"):
        name = p.stem
        if name in _DRAFTS:
            continue
        lock = _lock(p.with_suffix(".lock"))
        if lock is None:                # второе окно программы работает
            continue
        lock.close()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            pr, src = data["project"]["project"], Path(data["path"]) if data["path"] else None
            out.append({"id": name, "at": data["at"], "path": data["path"], "code": pr.get("code") or "",
                        "name": pr.get("name") or "",
                        "newer": bool(src and src.exists() and src.stat().st_mtime > data["at"])})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue                    # повреждённая копия: предложить нечего, но и не удаляем
    return {"items": sorted(out, key=lambda x: -x["at"])}


def draft_load(draft: str) -> dict:
    p = _drafts() / f"{_safe(draft)}.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return {"project": data["project"], "path": data["path"]}
    except (OSError, ValueError, KeyError) as exc:
        raise ValueError(f"Копия проекта не читается: {exc}") from exc


def draft_drop(draft: str) -> dict:
    name = _safe(draft)
    (_drafts() / f"{name}.json").unlink(missing_ok=True)
    lock = _DRAFTS.pop(name, None)
    if lock:
        lock.close()
    (_drafts() / f"{name}.lock").unlink(missing_ok=True)
    return {"id": name}
