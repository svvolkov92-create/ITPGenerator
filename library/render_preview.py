# -*- coding: utf-8 -*-
"""Превью DXF в PDF/PNG: страница «как на печати» и страница с портами."""
import sys
from pathlib import Path

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from ezdxf.addons.drawing import RenderContext, Frontend
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf.addons.drawing.config import Configuration, BackgroundPolicy, ColorPolicy, LineweightPolicy


def render(doc, ax, ports, color):
    lay = doc.layers.get("ITP_PORT")
    lay.on() if ports else lay.off()
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE,
                        color_policy=ColorPolicy.COLOR if color else ColorPolicy.BLACK,
                        lineweight_policy=LineweightPolicy.ABSOLUTE,
                        lineweight_scaling=0.6)
    ctx = RenderContext(doc)
    Frontend(ctx, MatplotlibBackend(ax), config=cfg).draw_layout(doc.modelspace(), finalize=True)


def main(dxf, pdf, titles, png=None, size=(23.4, 16.5)):
    doc = ezdxf.readfile(dxf)
    with PdfPages(pdf) as pp:
        for i, (ports, color, title) in enumerate(titles):
            fig = plt.figure(figsize=size)
            ax = fig.add_axes([0.01, 0.01, 0.98, 0.95])
            render(doc, ax, ports, color)
            fig.suptitle(title, fontsize=14)
            pp.savefig(fig)
            if png and i == len(titles) - 1:
                fig.savefig(png, dpi=110)
            plt.close(fig)


if __name__ == "__main__":
    dxf, pdf = sys.argv[1], sys.argv[2]
    png = sys.argv[3] if len(sys.argv) > 3 else None
    main(dxf, pdf, [(False, False, "Как на печати"),
                    (True, True, "С портами (красные крестики — точки присоединения, слой ITP_PORT не печатается)")], png)
