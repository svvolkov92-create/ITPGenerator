"""Чтение манифеста библиотеки ITP_UGO. Генератор знает о блоках только то, что здесь."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .geometry import Placement, Point, Rect, rotate, same


@dataclass(frozen=True)
class PortDef:
    name: str
    pos: Point
    dir: Point
    kind: str


@dataclass(frozen=True)
class BlockDef:
    name: str
    title: str
    category: str
    ports: dict[str, PortDef]
    attributes: tuple[dict, ...]
    bbox: tuple[float, float, float, float]
    flow_dependent: bool
    symmetric: bool
    allowed_rotations: tuple[int, ...]
    mirror_allowed: bool
    spec: dict = field(default_factory=dict)
    leader_tip: Point | None = None   # точка выноски внутри контура, если центр габарита занят (кран шаровый)

    @property
    def tags(self) -> list[str]:
        return [a["tag"] for a in self.attributes]

    @property
    def counted(self) -> bool:
        return bool(self.spec.get("counted"))

    @property
    def pos_inside(self) -> bool:
        """Позиция показывается внутри обозначения (приборы по ГОСТ 21.208), выноска не нужна."""
        return any(a["tag"] == "POS" and a.get("visible") for a in self.attributes)

    @property
    def label_inside(self) -> bool:
        """В контуре есть видимая надпись (FE, ТВ, ЩА): точку выноски ставим ниже неё."""
        return any(a["tag"] != "POS" and a.get("visible") for a in self.attributes)

    def check_orientation(self, rotation: int, mirror: bool) -> None:
        if rotation % 360 not in self.allowed_rotations:
            raise ValueError(f"{self.name}: поворот {rotation}° не разрешён манифестом")
        if mirror and not self.mirror_allowed:
            raise ValueError(f"{self.name}: отражение не разрешено манифестом")

    def rotation_for(self, port: str, want_dir: Point, mirror: bool = False) -> int:
        """Поворот, при котором направление порта на листе равно want_dir."""
        p = self.ports[port]
        for rot in self.allowed_rotations:
            if same(rotate(p.dir, rot, mirror), want_dir):
                return rot
        raise ValueError(f"{self.name}.{port}: нет разрешённого поворота для направления {want_dir}")

    def insert_for(self, port: str, at: Point, rotation: int, mirror: bool = False) -> Placement:
        """Точка вставки, при которой порт port попадает в точку at."""
        self.check_orientation(rotation, mirror)
        px, py = rotate(self.ports[port].pos, rotation, mirror)
        return Placement((round(at[0] - px, 6), round(at[1] - py, 6)), rotation, mirror)

    def world_rect(self, pl: Placement) -> Rect:
        return pl.rect(self.bbox)


def find_font(name: str | None, own_dir: Path) -> Path | None:
    """Файл чертёжного шрифта: папка библиотеки, ITP_FONT_DIR, затем шрифты Windows
    (пользовательские и системные). Шрифт в репозиторий не кладётся — он не наш (© АСКОН)."""
    if not name:
        return None
    local = os.environ.get("LOCALAPPDATA")
    dirs = [own_dir, os.environ.get("ITP_FONT_DIR"),
            Path(local) / "Microsoft" / "Windows" / "Fonts" if local else None,
            Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"]
    for d in dirs:
        if d and (Path(d) / name).is_file():
            return Path(d) / name
    return None


class Manifest:
    def __init__(self, path: Path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.path = Path(path)
        self.version = data["library"]["version"]
        self.text = data["library"].get("text", {})
        self.font_path = find_font(self.text.get("font"), self.path.parent / self.text.get("font_dir", "fonts"))
        self.layers = {lay["name"]: lay for lay in data["layers"]}
        self.pipe_styles = {p["code"]: p for p in data["pipe_styles"]}
        self.blocks: dict[str, BlockDef] = {}
        for b in data["blocks"]:
            ports = {p["name"]: PortDef(p["name"], (float(p["x"]), float(p["y"])),
                                        (float(p["dir"][0]), float(p["dir"][1])), p["kind"])
                     for p in b["ports"]}
            self.blocks[b["name"]] = BlockDef(
                name=b["name"], title=b["title"], category=b["category"], ports=ports,
                attributes=tuple(b["attributes"]), bbox=tuple(b["bbox"]),
                flow_dependent=bool(b["flow_dependent"]), symmetric=bool(b["symmetric"]),
                allowed_rotations=tuple(int(r) for r in b["allowed_rotations"]),
                mirror_allowed=bool(b["mirror_allowed"]), spec=b.get("spec") or {},
                leader_tip=tuple(b["leader_tip"]) if b.get("leader_tip") else None)

    def block(self, name: str) -> BlockDef:
        try:
            return self.blocks[name]
        except KeyError as exc:
            raise KeyError(f"блока {name} нет в манифесте ITP_UGO {self.version}") from exc

    def pipe_layer(self, code: str) -> str | None:
        st = self.pipe_styles.get(code)
        return st["layer"] if st else None
