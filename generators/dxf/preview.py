"""Превью схемы в PDF для просмотра в программе (ТЗ 7.5, опционально)."""
from __future__ import annotations

from pathlib import Path

import ezdxf
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from ezdxf import bbox  # noqa: E402
from ezdxf.addons.drawing import Frontend, RenderContext  # noqa: E402
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, LineweightPolicy  # noqa: E402
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend  # noqa: E402


def render_pdf(dxf: Path, out: Path, title: str = "", png: Path | None = None, dpi: int = 110) -> None:
    doc = ezdxf.readfile(dxf)
    doc.layers.get("ITP_PORT").off()
    ext = bbox.extents(doc.modelspace(), fast=True)
    w, h = ext.size.x, ext.size.y
    scale = 1 / 25.4 * 1.15                      # дюймы на мм листа с полями
    fig = plt.figure(figsize=(max(w * scale, 8), max(h * scale, 6)))
    ax = fig.add_axes((0.01, 0.01, 0.98, 0.96))
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR,
                        lineweight_policy=LineweightPolicy.ABSOLUTE, lineweight_scaling=0.6)
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(doc.modelspace(), finalize=True)
    if title:
        fig.suptitle(title, fontsize=10)
    fig.savefig(out)
    if png:
        fig.savefig(png, dpi=dpi)
    plt.close(fig)
