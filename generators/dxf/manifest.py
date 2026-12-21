"""Чтение манифеста библиотеки ITP_UGO. Генератор знает о блоках только то, что здесь."""
from __future__ import annotations

import json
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

    @property
    def tags(self) -> list[str]:
        return [a["tag"] for a in self.attributes]

    @property
    def counted(self) -> bool:
        return bool(self.spec.get("counted"))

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


class Manifest:
    def __init__(self, path: Path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.path = Path(path)
        self.version = data["library"]["version"]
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
                mirror_allowed=bool(b["mirror_allowed"]), spec=b.get("spec") or {})

    def block(self, name: str) -> BlockDef:
        try:
            return self.blocks[name]
        except KeyError as exc:
            raise KeyError(f"блока {name} нет в манифесте ITP_UGO {self.version}") from exc

    def pipe_layer(self, code: str) -> str | None:
        st = self.pipe_styles.get(code)
        return st["layer"] if st else None
