"""Графики режимов: одна картинка — и на экране программы (SVG), и в записке (PNG).

Рисунок собирается из простых фигур (Canvas) и выводится двумя способами, поэтому график в записке
всегда тот же, что инженер видел в программе. Цвета — токены темы программы.
"""
from __future__ import annotations

import math
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from .analysis import Analysis, MeterCheck, Piezo, PumpCheck, dp_allow_text
from .calcparams import Hydro, f

LIGHT = {"ink": "#1b1a18", "mut": "#68655f", "ln": "#dedcd7", "acc": "#e8731a", "ok": "#2d7a33", "err": "#b02a20",
         "pick": "#2f5fa8", "sf": "#ffffff", "ok-bg": "#dcefdd", "err-bg": "#fbdfdc", "sf2": "#ecebe7"}
# в чертёжном шрифте ГОСТ 2.304 (ТТФ библиотеки) этих знаков нет
NO_GLYPH = str.maketrans({"³": "3", "²": "2", "−": "-", "—": "-"})
FALLBACK_FONTS = ("arial.ttf", "Arial.ttf", "segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf")
CHAR_W = 0.56                 # средняя ширина знака в долях кегля


def chart_font(own: Path | None) -> str | None:
    """Шрифт подписей в PNG: чертёжный, а если его на компьютере нет — системный (Arial в Windows)."""
    from PIL import ImageFont
    for name in ([str(own)] if own else []) + list(FALLBACK_FONTS):
        try:
            ImageFont.truetype(name, 12)
            return name
        except OSError:
            continue
    return None


class Canvas:
    def __init__(self, w: float, h: float):
        self.w, self.h = w, h
        self.items: list[tuple] = []

    def line(self, pts: list[tuple[float, float]], color: str = "ink", width: float = 1.0, dash: bool = False) -> None:
        self.items.append(("line", pts, color, width, dash))

    def rect(self, x: float, y: float, w: float, h: float, fill: str) -> None:
        self.items.append(("rect", x, y, w, h, fill))

    def dot(self, x: float, y: float, r: float, fill: str, ring: str = "sf") -> None:
        self.items.append(("dot", x, y, r, fill, ring))

    def text(self, x: float, y: float, s: str, size: float = 12, color: str = "ink", anchor: str = "start",
             bold: bool = False) -> None:
        """y — базовая линия."""
        self.items.append(("text", x, y, s, size, color, anchor, bold))

    def svg(self, label: str) -> str:
        out = [f'<svg class="chart" viewBox="0 0 {self.w:g} {self.h:g}" role="img" aria-label="{escape(label)}" '
               'xmlns="http://www.w3.org/2000/svg">']

        def col(c: str) -> str:
            return f"var(--{c},{LIGHT[c]})"
        for it in self.items:
            if it[0] == "line":
                _, pts, c, w, dash = it
                p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
                out.append(f'<polyline points="{p}" style="fill:none;stroke:{col(c)};stroke-width:{w:g}'
                           f'{";stroke-dasharray:5 4" if dash else ""}"/>')
            elif it[0] == "rect":
                _, x, y, w, h, c = it
                out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{max(h, 0):.1f}" '
                           f'style="fill:{col(c)}"/>')
            elif it[0] == "dot":
                _, x, y, r, c, ring = it
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:g}" style="fill:{col(c)};stroke:{col(ring)};'
                           'stroke-width:2"/>')
            else:
                _, x, y, s, size, c, anchor, bold = it
                out.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" style="fill:{col(c)};font-size:'
                           f'{size:g}px{";font-weight:600" if bold else ""}">{escape(s)}</text>')
        return "".join(out) + "</svg>"

    def png(self, font: str, scale: float = 2.5) -> bytes:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGB", (round(self.w * scale), round(self.h * scale)), "white")
        d = ImageDraw.Draw(img)
        fonts: dict[int, ImageFont.FreeTypeFont] = {}

        def seg(a, b, c, w):
            d.line([a, b], fill=c, width=max(1, round(w * scale)))
        for it in self.items:
            if it[0] == "line":
                _, pts, c, w, dash = it
                sp = [(x * scale, y * scale) for x, y in pts]
                if not dash:
                    d.line(sp, fill=LIGHT[c], width=max(1, round(w * scale)), joint="curve")
                    continue
                for (x0, y0), (x1, y1) in zip(sp, sp[1:], strict=False):
                    n = math.hypot(x1 - x0, y1 - y0)
                    s = 0.0
                    while s < n:
                        e = min(n, s + 5 * scale)
                        seg((x0 + (x1 - x0) * s / n, y0 + (y1 - y0) * s / n),
                            (x0 + (x1 - x0) * e / n, y0 + (y1 - y0) * e / n), LIGHT[c], w)
                        s += 9 * scale
            elif it[0] == "rect":
                _, x, y, w, h, c = it
                if w > 0 and h > 0:
                    d.rectangle([x * scale, y * scale, (x + w) * scale, (y + h) * scale], fill=LIGHT[c])
            elif it[0] == "dot":
                _, x, y, r, c, ring = it
                R = (r + 1) * scale
                d.ellipse([x * scale - R, y * scale - R, x * scale + R, y * scale + R], fill=LIGHT[ring])
                R = r * scale
                d.ellipse([x * scale - R, y * scale - R, x * scale + R, y * scale + R], fill=LIGHT[c])
            else:
                _, x, y, s, size, c, anchor, _bold = it
                # чертёжный шрифт уже экранного — чуть крупнее, системный — чуть мельче
                px = round(size * scale * (1.12 if "GOST" in font else 0.95))
                ft = fonts.setdefault(px, ImageFont.truetype(font, px))
                d.text((x * scale, y * scale), s.translate(NO_GLYPH), fill=LIGHT[c], font=ft,
                       anchor={"start": "ls", "middle": "ms", "end": "rs"}[anchor])
        buf = BytesIO()
        img.save(buf, "PNG", optimize=True)
        return buf.getvalue()


def _step(span: float, n: int = 5) -> float:
    """Шаг шкалы 1–2–5."""
    raw = span / n if span > 0 else 1.0
    k = 10 ** math.floor(math.log10(raw))
    return next(m * k for m in (1, 2, 5, 10) if m * k >= raw - 1e-12)


def _ticks(lo: float, hi: float, step: float) -> list[float]:
    i0 = math.ceil(lo / step - 1e-9)
    return [i * step for i in range(i0, int(math.floor(hi / step + 1e-9)) + 1)]


def _dec(step: float) -> int:
    return max(0, -math.floor(math.log10(step) + 1e-9))


def pump_chart(p: PumpCheck) -> Canvas | None:
    if not p.q0 or p.h_net is None or p.h0 is None:
        return None
    W, H, L, R, T, B = 560.0, 300.0, 46.0, 16.0, 30.0, 40.0
    extra = [p.nominal] if p.nominal else []
    q_max = max([p.q0 * 1.35, *(q for q, _ in [*p.curve, *extra])]) * 1.04
    h_max = max([p.h0 * 1.35, *(h for _, h in [*p.curve, *extra])]) * 1.08
    c = Canvas(W, H)

    def X(q: float) -> float:
        return L + (W - L - R) * q / q_max

    def Y(h: float) -> float:
        return H - B - (H - T - B) * h / h_max
    sx, sy = _step(q_max), _step(h_max, 4)
    for t in _ticks(0, q_max, sx):
        c.line([(X(t), T), (X(t), H - B)], "ln")
        c.text(X(t), H - B + 16, f(t, _dec(sx)), 11.5, "mut", "middle")
    for t in _ticks(0, h_max, sy):
        c.line([(L, Y(t)), (W - R, Y(t))], "ln")
        c.text(L - 6, Y(t) + 4, f(t, _dec(sy)), 11.5, "mut", "end")
    c.text(L, 16, "H, м", 11.5, "mut")
    c.text(W - R, H - 6, "Q, м³/ч", 11.5, "mut", "end")
    net = [(q_max * i / 60, p.net(q_max * i / 60) or 0) for i in range(61)]
    net = [(X(q), Y(h)) for q, h in net if h <= h_max]
    c.line(net, "pick", 2)
    xn, yn = net[len(net) * 9 // 10]
    c.text(min(xn + 9, W - R), yn + 14, "сеть", 12, "pick", "start" if xn < W - 60 else "end", True)
    if p.curve:
        c.line([(X(q), Y(h)) for q, h in p.curve], "acc", 2.5)
        for q, h in p.curve:
            c.dot(X(q), Y(h), 2.5, "acc")
        c.text(X(p.curve[0][0]) + 8, Y(p.curve[0][1]) - 8, "насос", 12, "acc", "start", True)
    if p.nominal:
        xn, yn = X(p.nominal[0]), Y(p.nominal[1])
        c.dot(xn, yn, 5.5, "acc")
        c.text(W - R, 16, f"номинал насоса {f(p.nominal[0], 1)} м³/ч, {f(p.nominal[1], 1)} м", 12.5, "acc", "end", True)
    x0, y0 = X(p.q0), Y(p.h0)
    c.line([(x0, H - B), (x0, y0), (L, y0)], "mut", 1, True)
    c.dot(x0, y0, 4.5, "ink")
    left = x0 > W * 0.55
    c.text(x0 + (-9 if left else 9), y0 + 16, f"нужно {f(p.q0, 1)} м³/ч, {f(p.h0, 1)} м", 12, "ink",
           "end" if left else "start")
    if p.qw is not None and p.hw is not None:
        xw, yw = X(p.qw), Y(p.hw)
        col = {"ok": "ok", "warn": "acc"}.get(p.status, "err")
        c.dot(xw, yw, 5.5, col)
        head = f"рабочая точка {f(p.qw, 1)} м³/ч, {f(p.hw, 1)} м"
        c.text(W - R, 16, head, 12.5, "ink", "end", True)
        c.dot(W - R - len(head) * 12.5 * CHAR_W - 14, 12, 4.5, col)
    return c


def piezo_chart(p: Piezo) -> Canvas:
    n = len(p.points)
    W, H, L, R, T, B = max(620.0, 40 + 96.0 * n), 320.0, 50.0, 60.0, 30.0, 56.0
    kpa = [x.p * 1000 for x in p.points]
    lo, hi = min(kpa), max(kpa)
    pad = max((hi - lo) * 0.15, 20)
    step = _step(hi - lo + 2 * pad, 5)
    y0, y1 = math.floor((lo - pad) / step) * step, math.ceil((hi + pad * 0.6) / step) * step
    c = Canvas(W, H)

    def Y(v: float) -> float:
        return H - B - (H - T - B) * (v - y0) / (y1 - y0)
    for t in _ticks(y0, y1, step):
        c.line([(L, Y(t)), (W - 10, Y(t))], "ln")
        c.text(L - 6, Y(t) + 4, f(t, 0), 11.5, "mut", "end")
    c.text(L, 16, "P, кПа", 11.5, "mut")
    dx = (W - L - R) / (n - 1)
    xs = [L + dx * i for i in range(n)]
    pts: list[tuple[float, float]] = []
    for i in range(n):       # падение давления — на второй половине промежутка, под названием элемента
        if i:
            pts.append((xs[i] - dx * 0.35, Y(kpa[i - 1])))
        pts.append((xs[i], Y(kpa[i])))
    pts.append((W - 12, Y(kpa[-1])))
    c.line(pts, "err" if p.warnings else "acc", 2.5)
    for i, x in enumerate(p.points):
        c.dot(xs[i], Y(kpa[i]), 3.5, "ink")
        c.text(xs[i] + 6, Y(kpa[i]) - 8, f(kpa[i], 0), 12.5, "ink", "start", True)
        words, lines = x.name.split(), [""]
        for w in words:
            cand = (lines[-1] + " " + w).strip()
            if len(cand) * 11.5 * CHAR_W <= dx - 6 or not lines[-1]:
                lines[-1] = cand
            else:
                lines.append(w)
        for k, ln in enumerate(lines[:2]):
            c.text(xs[i], H - B + 16 + 13 * k, ln, 11.5, "ink", "start" if i == 0 else "middle")
        if x.dp:
            c.text(xs[i], H - B + 16 + 13 * min(len(lines), 2), f"−{f(x.dp, 0)}" if x.dp >= 0 else f"+{f(-x.dp, 0)}",
                   11.5, "mut", "middle")
    return c


def meter_chart(m: MeterCheck) -> Canvas:
    lo, hi = min(q for _, q in m.flows), max(q for _, q in m.flows)
    rows = [x for x in m.meters if x.gmax >= lo * 0.8 and x.gmin <= hi * 1.2 and (x.ok or 0.15 <= x.v <= 8)]
    rows = rows or m.meters[:6]
    W, L, R, T, rh = 640.0, 104.0, 16.0, 26.0 + 15.0 * len(m.flows), 24.0
    H = T + rh * len(rows) + 34
    a = math.log10(min([lo * 0.7, *(x.gmin for x in rows)]))
    b = math.log10(max([hi * 1.4, *(x.gmax for x in rows)]))
    c = Canvas(W, H)

    def X(q: float) -> float:
        return L + (W - L - R) * (math.log10(q) - a) / (b - a)
    yb = T + rh * len(rows)
    c.rect(X(lo), T - 4, max(X(hi) - X(lo), 1), yb - T + 4, "sf2")
    for e in range(math.floor(a), math.ceil(b) + 1):
        for k in (1, 2, 5):
            q = k * 10.0 ** e
            if a - 1e-9 <= math.log10(q) <= b + 1e-9:
                c.line([(X(q), yb), (X(q), yb + 4)], "mut")
                c.text(X(q), yb + 17, f(q, 2), 11, "mut", "middle")
    c.text(W - R, H - 3, "расход, м³/ч (логарифмическая шкала)", 11, "mut", "end")
    for i, x in enumerate(rows):
        y = T + rh * i + rh / 2
        pick = x.dn == m.pick
        c.rect(X(x.gmin), y - 6, X(x.gmax) - X(x.gmin), 12, "ok" if pick else "ok-bg" if x.ok else "err-bg")
        c.text(L - 10, y + 4, f"DN {x.dn}", 12, "ink" if x.ok else "mut", "end", pick)
    for i, (name, q) in enumerate(sorted(m.flows, key=lambda x: x[1])):
        y = 12 + 15 * i
        c.line([(X(q), y + 3), (X(q), yb)], "ink", 1.2, True)
        right = X(q) > W - 190
        c.text(X(q) + (-4 if right else 4), y, f"{name} — {f(q, 2)}", 11.5, "ink", "end" if right else "start")
    return c


def view(a: Analysis, h: Hydro) -> dict:
    """Проверки режимов для программы: числа и готовые графики."""
    pumps = []
    for p in a.pumps:
        ch = pump_chart(p)
        pumps.append({"key": p.key, "title": p.title, "q0": p.q0, "h0": p.h0, "h_net": p.h_net, "qw": p.qw,
                      "hw": p.hw, "reserve": p.reserve, "status": p.status, "text": p.text,
                      "has_curve": bool(p.curve or p.nominal),
                      "svg": ch.svg(f"Характеристики насоса и сети: {p.title}") if ch else ""})
    gvs = [{"id": z.id, "name": z.name, "two": "hx_stage1" in z.hx, "note": next(iter(z.hx.values())).f_note,
            "f": sum(x.f_est or 0 for x in z.hx.values()),
            "rows": [{"id": r.id, "name": r.name, "tau1": r.tau1, "tau2": r.tau2, "tc": r.tc, "q": r.q, "g": r.g_net,
                      "f1": r.f1, "f2": r.f2, "f": r.f_sum, "note": r.note} for r in z.regimes]}
           for z in h.zones.values()]
    piezo = [{"id": p.id, "title": p.title, "regime": p.regime, "regime_name": p.regime_name, "p1": p.p1, "p2": p.p2,
              "g": p.g, "points": [{"name": x.name, "p": x.p * 1000, "dp": x.dp} for x in p.points],
              "warnings": p.warnings, "svg": piezo_chart(p).svg(f"Пьезометрический график: {p.title}, {p.regime_name}")}
             for p in a.piezo]
    cav = [{"key": c.key, "title": c.title, "regime": c.regime, "t": c.t, "p1": c.p1 * 1000, "ps": c.ps, "z": c.z,
            "z_src": c.z_src, "dp": c.dp, "allow": c.dp_allow, "ok": c.ok, "formula": dp_allow_text(c)}
           for c in a.cavitation]
    m = a.meter
    meter = {"flows": [{"name": n, "q": q} for n, q in m.flows], "pick": m.pick, "dn_speed": m.dn_speed, "ok": m.ok,
             "text": m.text, "notes": m.notes, "svg": meter_chart(m).svg("Диапазоны расходомеров и расходы по режимам"),
             "meters": [{"dn": x.dn, "gmin": x.gmin, "gmax": x.gmax, "v": x.v, "ok": x.ok, "src": x.src,
                         "name": x.name} for x in m.meters]}
    return {"pumps": pumps, "gvs": gvs, "piezo": piezo, "cavitation": cav, "meter": meter,
            "rdd_set": h.rdd_set, "stage1": round(h.stage1_dp("P1"), 2), "rdd": h.m.tech_conditions.rdd}
