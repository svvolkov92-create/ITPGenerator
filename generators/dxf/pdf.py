"""Комплект листов в PDF: каждый лист — страница своего формата в масштабе 1:1, вектором.

Листы рисует та же отрисовка ezdxf, что и просмотр в программе, поэтому PDF и DXF совпадают. Сам файл
пишется здесь: страницы, линии, заливки и закладки — без сторонних библиотек. Текст — контурами букв чертёжного
шрифта: печатается одинаково на любом компьютере, шрифт в файл не вкладывается.
"""
from __future__ import annotations

import zlib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.backend import BackendInterface, BkPath2d, BkPoints2d
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, LineweightPolicy
from ezdxf.document import Drawing as DxfDocument
from ezdxf.math import Vec2
from ezdxf.path import Command

from .emit import build_doc, page_doc
from .svgview import use_font

MM = 72 / 25.4                             # пунктов в миллиметре
DOT = 0.05                                 # мм: наименьшая толщина линии


def _n(x: float) -> str:
    s = f"{x:.2f}".rstrip("0").rstrip(".")               # сотые миллиметра — точнее печати
    return "0" if s in ("", "-0") else s


class PageBackend(BackendInterface):
    """Команды содержимого страницы. Координаты чертежа — мм от левого нижнего угла листа, как и в PDF."""

    def __init__(self) -> None:
        self.out: list[str] = [f"{MM:.6f} 0 0 {MM:.6f} 0 0 cm 1 J 1 j"]
        self._pen: tuple[str, str] | None = None
        self._ink = ""

    def _rgb(self, color: str) -> str:
        return " ".join(_n(int(color[k:k + 2], 16) / 255) for k in (1, 3, 5))

    def _stroke(self, d: str, p: Any) -> None:
        if not d:
            return
        pen = (self._rgb(p.color), _n(max(DOT, p.lineweight)))
        if pen != self._pen:
            self._pen = pen
            self.out.append(f"{pen[0]} RG {pen[1]} w")
        self.out.append(f"{d} S")

    def _fill(self, d: str, p: Any) -> None:
        if not d:
            return
        ink = self._rgb(p.color)
        if ink != self._ink:
            self._ink = ink
            self.out.append(f"{ink} rg")
        self.out.append(f"{d} f*")

    @staticmethod
    def _polyline(points: Sequence[Vec2], close: bool = False) -> str:
        if len(points) < 2:
            return ""
        d = [f"{_n(p.x)} {_n(p.y)} {'l' if k else 'm'}" for k, p in enumerate(points)]
        return " ".join([*d, "h"] if close else d)

    @staticmethod
    def _path(path: BkPath2d, close: bool = False) -> str:
        if not len(path):
            return ""
        at = path.start
        d = [f"{_n(at.x)} {_n(at.y)} m"]
        for c in path.commands():
            if c.type == Command.MOVE_TO:
                d += ["h"] if close else []
                d.append(f"{_n(c.end.x)} {_n(c.end.y)} m")
            elif c.type == Command.LINE_TO:
                d.append(f"{_n(c.end.x)} {_n(c.end.y)} l")
            else:
                if c.type == Command.CURVE4_TO:
                    a, b = Vec2(c.ctrl1), Vec2(c.ctrl2)      # type: ignore[union-attr]
                else:                                        # квадратичная кривая — точной кубической
                    q = Vec2(c.ctrl)                         # type: ignore[union-attr]
                    a, b = at + (q - at) * (2 / 3), c.end + (q - c.end) * (2 / 3)
                d.append(f"{_n(a.x)} {_n(a.y)} {_n(b.x)} {_n(b.y)} {_n(c.end.x)} {_n(c.end.y)} c")
            at = c.end
        return " ".join([*d, "h"] if close else d)

    def draw_point(self, pos: Vec2, properties: Any) -> None:
        self._stroke(self._polyline([pos, pos]), properties)

    def draw_line(self, start: Vec2, end: Vec2, properties: Any) -> None:
        self._stroke(self._polyline([start, end]), properties)

    def draw_solid_lines(self, lines: Iterable[tuple[Vec2, Vec2]], properties: Any) -> None:
        self._stroke(" ".join(self._polyline(x) for x in lines), properties)

    def draw_path(self, path: BkPath2d, properties: Any) -> None:
        self._stroke(self._path(path), properties)

    def draw_filled_paths(self, paths: Iterable[BkPath2d], properties: Any) -> None:
        self._fill(" ".join(d for x in paths if (d := self._path(x, True))), properties)

    def draw_filled_polygon(self, points: BkPoints2d, properties: Any) -> None:
        self._fill(self._polyline(points.vertices(), True), properties)

    def draw_image(self, image_data: Any, properties: Any) -> None:
        raise NotImplementedError("рисунков в листах комплекта нет")

    def configure(self, config: Any) -> None:
        """Настройки применяет отрисовка."""

    def enter_entity(self, entity: Any, properties: Any) -> None:
        """Объекты чертежа в PDF не размечаются."""

    def exit_entity(self, entity: Any) -> None:
        """Объекты чертежа в PDF не размечаются."""

    def set_background(self, color: Any) -> None:
        """Лист белый и без заливки."""

    def clear(self) -> None:
        self.out.clear()

    def finalize(self) -> None:
        """Страница закрывается при записи файла."""


def _content(doc: DxfDocument) -> bytes:
    doc.layers.get("ITP_PORT").off()
    backend = PageBackend()
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR,
                        lineweight_policy=LineweightPolicy.ABSOLUTE)
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(doc.modelspace())
    return "\n".join(backend.out).encode("ascii")


def _text(s: str) -> str:
    """Строка PDF: UTF-16 с меткой порядка байтов."""
    return f"<FEFF{s.encode('utf-16-be').hex().upper()}>"


def _file(pages: list[tuple[str, float, float, bytes]], title: str) -> bytes:
    """pages — (название, ширина и высота в мм, содержимое)."""
    objs: list[bytes] = [b""] * (4 + 3 * len(pages))
    kids = [5 + 3 * k for k in range(len(pages))]            # номера объектов страниц
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R /Outlines 3 0 R /PageMode /UseOutlines >>"
    objs[1] = f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>".encode()
    objs[2] = f"<< /Type /Outlines /First 7 0 R /Last {kids[-1] + 2} 0 R /Count {len(pages)} >>".encode()
    objs[3] = f"<< /Title {_text(title)} /Producer {_text('ИТП-Конструктор')} >>".encode()
    for n, ((name, w, h, content), k) in enumerate(zip(pages, kids, strict=True)):
        data = zlib.compress(content, 9)
        objs[k - 1] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w * MM:.3f} {h * MM:.3f}] /Resources << >> "
                       f"/Contents {k + 1} 0 R >>").encode()
        objs[k] = f"<< /Length {len(data)} /Filter /FlateDecode >>\nstream\n".encode() + data + b"\nendstream"
        near = (f" /Prev {k - 1} 0 R" if n else "") + (f" /Next {k + 5} 0 R" if n < len(pages) - 1 else "")
        objs[k + 1] = f"<< /Title {_text(name)} /Parent 3 0 R{near} /Dest [{k} 0 R /Fit] >>".encode()
    out, at = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for n, body in enumerate(objs, 1):
        at.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{x:010d} 00000 n \n".encode() for x in at)
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 4 0 R >>\nstartxref\n{start}\n%%EOF\n").encode()
    return bytes(out)


def write(sheet: Any, lib_dxf: Path, path: Path) -> tuple[Path, int]:
    """Все листы комплекта одним файлом; если комплект выключен — одна схема. Возвращает путь и число страниц."""
    use_font(sheet.man.font_path)
    pages = []
    if sheet.pages:
        for n, p in enumerate(sheet.pages):
            doc = build_doc(sheet, lib_dxf) if p.scheme else page_doc(sheet, lib_dxf, n)
            pages.append((f"{n + 1}. {p.title}", p.fmt.w, p.fmt.h, _content(doc)))
    else:
        pages.append(("Принципиальная схема", sheet.format.w, sheet.format.h, _content(build_doc(sheet, lib_dxf))))
    out = path if path.suffix.lower() == ".pdf" else path.with_name(path.name + ".pdf")
    out.parent.mkdir(parents=True, exist_ok=True)
    m = sheet.model.project
    out.write_bytes(_file(pages, f"{m.code} {m.object}"))
    return out, len(pages)
