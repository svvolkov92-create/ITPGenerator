"""Экран программы в браузере (сервер режима разработки + Chromium): всё открывается без ошибок, числа — из расчёта,
правки доходят до схемы.

Без playwright тесты пропускаются; в CI (ITP_UI_TESTS=1) его отсутствие — ошибка.
"""
import os
import socket
import subprocess
import sys
import time

import pytest
from conftest import ROOT

if not os.environ.get("ITP_UI_TESTS"):
    pytest.importorskip("playwright.sync_api")
from playwright.sync_api import Page, sync_playwright  # noqa: E402

READY = "() => S.gen.state === 'ok' && !genBusy && !genTimer"


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "ITP_USER_DIR": str(tmp_path_factory.mktemp("user"))}
    proc = subprocess.Popen([sys.executable, "-m", "itp_engine", "--http", str(port)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL)
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}/"
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


class App:
    """Открытая программа с проектом-примером."""

    def __init__(self, page: Page, url: str) -> None:
        self.p, self.errors = page, []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.goto(url)
        self.settle()

    def settle(self) -> None:
        self.p.wait_for_function(READY, timeout=60_000)

    def step(self, name: str) -> None:
        self.p.evaluate("s => go(s)", name)

    def js(self, code: str, arg=None):
        return self.p.evaluate(code, arg)

    def change(self, code: str) -> None:
        """Правка данных проекта и пересборка схемы."""
        self.p.evaluate("() => {" + code + "; touch(true); }")
        self.settle()


@pytest.fixture
def app(server, browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    a = App(ctx.new_page(), server)
    yield a
    ctx.close()
    assert not a.errors, a.errors


STEPS = {"object": "Объект", "circuits": "Контуры", "gvs": "ГВС", "calc": "Расчёт", "pick": "Подбор",
         "pipes": "Гидравлика", "regimes": "Режимы", "room": "Помещение", "verify": "Проверки", "docs": "Выпуск",
         "eqdocs": "Документы"}
CELLS = "() => [...document.querySelectorAll('#calcT [data-tr]')].map(b => b.textContent)"
SHOWN = """rid => D().circuits.flatMap(c => {
  const x = S.gen.calc.regimes[rid][c.id];
  return ['q', 't1', 'tau2', 'g2', 'g1', 'lmtd', 'f', 'kvs', 'auth', 'h']
    .filter(k => x[k]).map(k => fmt(x[k].v, x[k].d));
})"""
ZONE2 = "D().gvs.zones = 2; D().gvs.z2 = Z2()"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_step_opens(app, theme):
    app.js("t => { document.documentElement.dataset.theme = t; }", theme)
    for step, title in STEPS.items():
        app.step(step)
        assert title in app.p.inner_text("#page h1"), step
        text = app.p.inner_text("#page")
        assert not any(bad in text for bad in ("undefined", "NaN", "[object")), step


@pytest.mark.parametrize("conn", ["independent", "dependent", "direct"])
def test_calc_page_shows_engine_numbers(app, conn):
    if conn != "independent":
        app.change(f"D().circuits[0].conn = Object.keys(MAP.conn).find(k => MAP.conn[k] === '{conn}')")
    app.step("calc")
    for regime in ("P1", "P2"):
        app.p.click(f"[data-reg={regime}]")
        assert app.js(CELLS) == app.js(SHOWN, regime)
    app.p.click("[data-reg=P3]")
    assert "не работает" in app.p.inner_text("#calcT")


def test_number_opens_its_formula(app):
    app.step("calc")
    n = app.p.locator("#calcT [data-tr]").count()
    for i in range(n):
        app.p.locator("#calcT [data-tr]").nth(i).click()
        body = app.p.inner_text("#dB")
        app.p.click("#dX")
        assert "undefined" not in body and "=" in body


def test_numbers_follow_edit_while_next_field_is_active(app):
    app.step("circuits")
    flow = app.p.locator("[data-cv='circuits.C1.g']")
    before = flow.inner_text()
    app.p.locator("[data-c='0.q']").fill("300")
    app.p.keyboard.press("Tab")
    app.p.wait_for_function("() => S.gen.calc.regimes.P1.C1.q.v === 300", timeout=60_000)
    app.settle()
    assert flow.inner_text() != before
    assert app.js("() => document.activeElement.dataset.c") == "0.t1"


def test_undo_returns_the_value(app):
    app.step("circuits")
    was = app.js("() => D().circuits[0].q")
    app.p.locator("[data-c='0.q']").fill("300")
    app.p.keyboard.press("Tab")
    app.settle()
    app.p.click("#bUndo")
    assert app.js("() => D().circuits[0].q") == was
    app.settle()


def test_two_zones(app):
    app.change(ZONE2)
    for step in STEPS:
        app.step(step)
    assert app.js("() => Object.keys(S.gen.calc.zones)") == ["GVS", "GVS2"]


def test_hydraulics_tabs(app):
    app.step("pipes")
    tabs = app.p.locator("[data-hytab]")
    keys = [tabs.nth(i).get_attribute("data-hytab") for i in range(tabs.count())]
    assert len(keys) >= 4
    for k in keys:
        app.p.click(f"[data-hytab='{k}']")
        assert app.p.get_attribute(f"[data-hytab='{k}']", "aria-selected") == "true"


def test_card_only_after_pick(app):
    app.step("scheme")
    assert app.p.locator("#card").is_hidden()
    app.js("""() => {
      const e = S.gen.pick.elements.find(x => x.key === 'C1.pump');
      SchemeView.focus(view, e.rect, () => S.zoom, setZoom);
    }""")
    app.p.wait_for_timeout(500)
    x, y = app.js("""() => {
      const [x0, y0, x1, y1] = S.gen.pick.elements.find(x => x.key === 'C1.pump').rect, v = S.gen.pick.view;
      const r = view.querySelector('svg').getBoundingClientRect();
      return [r.x + ((x0 + x1) / 2 - v.x0) / v.w * r.width, r.y + (v.y1 - (y0 + y1) / 2) / v.h * r.height];
    }""")
    app.p.mouse.click(x, y)
    card = app.p.inner_text("#card")
    assert "Напор" in card and "undefined" not in card
    app.p.keyboard.press("Escape")
    assert app.p.locator("#card").is_hidden()


def test_windows_and_search(app):
    for what, box in {"settings": "#modal", "log": "#drawer", "catalog": "#modal", "wizard": "#modal"}.items():
        app.js("w => FILE[w]()", what)
        app.p.wait_for_timeout(400)
        assert len(app.p.inner_text(box)) > 40, what
        app.p.keyboard.press("Escape")
        app.p.wait_for_timeout(200)
    app.p.keyboard.press("Control+k")
    app.p.keyboard.type("авторитет")
    app.p.wait_for_timeout(200)
    assert "вторитет" in app.js("() => document.body.innerText")


ROOM = "D().room = ROOM()"


def test_room_in_3d(app):
    app.change(ROOM)
    app.step("room")
    app.p.click("[data-rv3='1']")
    app.p.wait_for_selector("#v3host canvas")
    app.p.wait_for_function("() => V3.data === S.gen.scene")
    shown = app.js("() => V3.pick.length")
    assert shown == app.js("() => S.gen.scene.items.length + S.gen.scene.tubes.length")
    # щелчок по баку: карточка с габаритами и размерные линии
    x, y = app.js("""() => {
      const i = S.gen.scene.items.find(i => i.key === 'C2.exp_tank');
      v3Near(i);
      const p = v3p(i.x + i.l / 2, i.y + i.b / 2, i.h / 2).project(V3.cam), r = V3.r.domElement.getBoundingClientRect();
      return [r.x + (p.x + 1) / 2 * r.width, r.y + (1 - p.y) / 2 * r.height];
    }""")
    app.p.mouse.click(x, y)
    card = app.p.inner_text("#v3card")
    assert "Габариты" in card and "мм" in card and "undefined" not in card
    # вращение меняет ракурс, перерисовка страницы — нет
    app.p.mouse.move(x, y)
    before = app.js("() => V3.cam.position.toArray()")
    app.p.mouse.down()
    app.p.mouse.move(x + 90, y + 20, steps=5)
    app.p.mouse.up()
    turned = app.js("() => V3.cam.position.toArray()")
    assert turned != before
    app.change("D().circuits[0].q = 400")
    app.p.wait_for_function("() => V3.data === S.gen.scene")
    assert app.js("() => V3.cam.position.toArray()") == pytest.approx(turned)
    app.p.click("[data-rv3='0']")
    assert app.p.locator(".rsvg").is_visible()


def _pixel(app, point: str) -> list[float]:
    return app.js("""([x, y, z]) => {
      const p = v3p(x, y, z).project(V3.cam), r = V3.r.domElement.getBoundingClientRect();
      return [r.x + (p.x + 1) / 2 * r.width, r.y + (1 - p.y) / 2 * r.height];
    }""", point)


def _drag(app, a, b) -> None:
    app.p.mouse.move(*a)
    app.p.mouse.down()
    app.p.mouse.move(*b, steps=8)
    app.p.mouse.up()


def test_equipment_and_pipes_move_in_3d(app):
    app.change(ROOM)
    app.step("room")
    app.p.click("[data-rv3='1']")
    app.p.wait_for_function("() => V3.data === S.gen.scene")
    app.p.click("[data-mvon]")
    app.js("() => v3Look('top')")
    before = app.js("() => V3.cam.position.toArray()")
    # бак — на метр вправо
    tank = "S.gen.scene.items.find(i => i.key === 'C2.exp_tank')"
    x, y, z = app.js(f"() => {{ const i = {tank}; return [i.x + i.l * 0.8, i.y + i.b * 0.8, i.h * 0.6] }}")
    was = app.js(f"() => {tank}.x")
    holds = app.js("() => JSON.stringify(S.gen.scene.supports)")
    _drag(app, _pixel(app, [x, y, z]), _pixel(app, [x + 1, y, z]))
    app.settle()
    assert app.js(f"() => {tank}.x") == pytest.approx(was + 1, abs=0.06)
    assert app.js("() => V3.cam.position.toArray()") == pytest.approx(before)            # вид не повернулся
    # самая длинная верхняя труба — вбок
    app.p.wait_for_function("() => V3.data === S.gen.scene")
    seg = app.js("""() => {
      const L = S.gen.scene.tubes.filter(t => t.secs).flatMap(t => t.secs.flatMap(s => s.pts.slice(1).map((p, i) =>
        ({key: t.move, a: s.pts[i], b: p, top: p[2], len: Math.hypot(p[0] - s.pts[i][0], p[1] - s.pts[i][1])}))));
      const top = Math.max(...L.map(x => x.top));
      return L.filter(x => x.top === top && x.a[2] === x.b[2]).sort((p, q) => q.len - p.len)[0];
    }""")
    ax = 1 if seg["a"][0] != seg["b"][0] else 0
    mid = [p * 0.55 + q * 0.45 for p, q in zip(seg["a"], seg["b"], strict=True)]
    to = [*mid]
    to[ax] += 0.3 if mid[ax] < 3 else -0.3
    _drag(app, _pixel(app, mid), _pixel(app, to))
    app.settle()
    key = seg["key"]
    assert app.js("k => S.gen.scene.tubes.find(t => t.move === k).manual", key)
    assert app.js("k => k in D().room.pipes", key)
    assert app.js("() => JSON.stringify(S.gen.scene.supports)") != holds
    assert "undefined" not in app.js("() => $('#v3').innerText")
    # отмена и возврат к автоматической трассе
    app.p.click("[data-mvall]")
    app.settle()
    assert app.js("() => S.gen.scene.tubes.every(t => !t.manual)")


def test_pipe_card_sets_height_by_number(app):
    app.change(ROOM)
    app.step("room")
    app.p.click("[data-rv3='1']")
    app.p.wait_for_function("() => V3.data === S.gen.scene")
    app.js("""() => {
      const t = S.gen.scene.tubes.find(t => t.move === 'Т1|INLET.Т1|C1.Т1+MAINS.Т1'), s = t.secs.at(-1).pts;
      const i = s.findIndex((p, k) => k && p[2] === s[k - 1][2] && p[2] > 2 &&
        Math.hypot(p[0] - s[k - 1][0], p[1] - s[k - 1][1]) > 1);
      v3Select({tube: t, seg: mvFind(t, s[i].map((v, k) => (v + s[i - 1][k]) / 2))});
    }""")
    app.p.fill("#v3card [data-mv='2']", "2,1")
    app.p.keyboard.press("Tab")
    app.settle()
    zs = app.js("() => S.gen.scene.tubes.find(t => t.move === 'Т1|INLET.Т1|C1.Т1+MAINS.Т1').pts.map(p => p[2])")
    assert 2.1 in zs
    assert app.p.input_value("#v3card [data-mv='2']") == "2,1"                          # выбор сохранился


def test_pipe_moves_on_the_plan(app):
    app.change(ROOM)
    app.step("room")
    n = app.js("""() => {
      const L = [...document.querySelectorAll('.rseg')].map((e, i) => [i, e.getBoundingClientRect(), e])
        .filter(([, r, e]) => { const x = r.x + r.width / 2, y = r.y + r.height / 2;
          return document.elementFromPoint(x, y) === e; })
        .sort((a, b) => b[1].width + b[1].height - a[1].width - a[1].height);
      return L[0][0];
    }""")
    r = app.p.locator(".rseg").nth(n).bounding_box()
    flat = r["width"] > r["height"]
    x, y = r["x"] + r["width"] / 2, r["y"] + r["height"] / 2
    _drag(app, (x, y), (x, y + 30) if flat else (x + 30, y))
    app.settle()
    assert app.js("() => S.gen.scene.tubes.filter(t => t.manual).length") == 1
    assert app.p.locator(".rghost").count() == 0
    app.p.keyboard.press("Control+z")
    app.settle()
    assert app.js("() => S.gen.scene.tubes.filter(t => t.manual).length") == 0


def test_specification_is_saved_to_word_and_excel(app, tmp_path):
    app.change(ROOM)
    app.step("docs")
    for kind in ("docx", "xlsx"):
        app.js("p => { askPath = async (n, ext) => `${p}/${n}.${ext}` }", str(tmp_path))
        app.p.locator(f"[data-spf='{kind}']").first.click()
        app.p.wait_for_function("k => S.specRes && S.specRes.path.endsWith(k)", arg=kind)
    assert {p.suffix for p in tmp_path.iterdir()} == {".docx", ".xlsx"}


def test_pick_blocks_fold(app):
    app.change(ROOM)
    app.step("pick")
    app.p.wait_for_selector("[data-hxs]")
    app.p.click("[data-fold='hx']")
    assert app.p.locator("[data-hxs]").count() == 0 and app.p.locator("[data-hxall]").count() == 1
    app.p.click("[data-foldall='0']")
    assert app.p.locator("[data-fold][aria-expanded='true']").count() == 0
    app.p.click("[data-foldall='1']")
    app.p.wait_for_selector("[data-hxs]")
    assert app.p.locator("[data-fold][aria-expanded='false']").count() == 0


def test_parameters_are_marked_as_checked(app):
    app.change(ROOM)
    app.step("verify")
    app.p.wait_for_selector("[data-vf='cfg:hx_k']")
    left = app.js("() => vfAll().filter(x => x.st === 'check').length")
    app.p.click("[data-vf='cfg:hx_k']")
    app.settle()
    left_now = "vfAll().filter(x => x.st === 'check').length"
    app.p.wait_for_function(f"() => S.vf?.at === S.gen.at && {left_now} === {left - 1}")
    app.change("D().cfg.k = 4500")                    # значение изменилось — отметка снята
    app.p.wait_for_function("() => S.vf?.at === S.gen.at && vfAll().find(x => x.id === 'cfg:hx_k').st === 'check'")


def test_metering_project_is_saved(app, tmp_path):
    app.change(ROOM)
    app.step("docs")
    app.p.fill("[data-s='uute.contract']", "№ 15 от 01.12.2026")
    app.p.fill("[data-p='uute.boundaryM']", "12")
    app.p.keyboard.press("Tab")
    app.settle()
    app.p.fill("[data-p='uute.tCold']", "5")
    app.p.keyboard.press("Tab")
    app.settle()
    assert app.js("() => toModel().metering.boundary_m") == 12
    assert app.js("() => toModel().metering.t_cold") == 5
    app.step("docs")
    assert not app.p.locator("[data-rel='uute']").is_checked()
    assert "уточнить" in app.p.inner_text("[data-vfgo='Узел учёта']")
    for kind in ("docx", "dxf"):
        app.js("p => { askPath = async (n, ext) => `${p}/${n}.${ext}` }", str(tmp_path))
        app.p.locator(f"[data-uute='{kind}']").click()
        app.p.wait_for_function("k => S.uuteRes && S.uuteRes.path.endsWith(k)", arg=kind, timeout=60_000)
    assert {p.suffix for p in tmp_path.iterdir()} == {".docx", ".dxf"}


def test_hydraulics_offers_and_applies_a_fix(app):
    app.change(ROOM + "; D().tu.p1 = [0.32, 0.25, 0.4]; D().tu.p2 = [0.1, 0.1, 0.1]")
    app.step("pipes")
    app.p.click("[data-vfgo='Гидравлика']")
    app.p.wait_for_selector("[data-fxres]")
    app.p.wait_for_function("() => !document.body.innerText.includes('проверяется пересчётом')", timeout=60_000)
    errors = "() => S.gen.press.checks.filter(c => c.level === 'e').map(c => c.id)"
    was = app.js(errors)
    assert was
    box = app.p.locator(".fxr", has_text="замечание уходит").first
    fix = app.js("id => id", box.locator("[data-fxdo]").get_attribute("data-fxdo"))
    box.locator("[data-fxdo]").click()
    app.settle()
    assert fix.split("#")[0] not in app.js(errors)
    app.p.click("#bUndo")
    app.settle()
    assert app.js(errors) == was


def test_fix_leads_to_the_field(app):
    app.change(ROOM + "; D().tu.p1 = [0.32, 0.25, 0.4]; D().tu.p2 = [0.1, 0.1, 0.1]")
    app.step("pipes")
    app.p.click("[data-vfgo='Гидравлика']")
    app.p.wait_for_selector("[data-fxres]")
    app.p.click("[data-fxgo='tu.p1']")
    app.p.wait_for_timeout(300)
    assert app.js("() => S.step") == "object"
    assert app.js("() => document.activeElement.matches('input')")


def test_fittings_are_picked_and_reach_the_spec(app):
    app.step("pick")
    app.p.wait_for_function("() => S.fit?.at === S.gen.at")
    app.p.select_option("[data-fitv='meter']", "Взлёт")
    app.p.click("[data-fitall]")
    app.settle()
    app.p.wait_for_function("() => S.fit?.at === S.gen.at")
    left = app.js("() => S.fit.items.filter(x => !x.marka || x.stale).map(x => x.group)")
    assert set(left) <= {"gate", "flex"}                           # в каталоге нет задвижек DN 65 и вставок до DN 25
    spec = app.js("() => S.gen.spec.filter(r => r.status === 'ok').map(r => [r.block, r.vendor, r.marka])")
    assert any(b == "ITP_RASHODOMER" and v == "Взлёт" for b, v, _ in spec)
    assert app.js("() => S.gen.analysis.meter.ok")
    app.p.click("#bUndo")
    app.settle()
    assert app.js("() => S.gen.spec.filter(r => r.marka).length") == 0


def test_manufacturer_documents(app, tmp_path):
    app.change("const k = rowByKey('C1.pump').keys; setEquipment(k, 'MARKA', 'RV 65-160/2'); "
               "setEquipment(k, 'ZAVOD', 'Ридан')")
    app.step("pick")
    ready = "() => S.dc?.sig === dcSig() && S.dc.items.length"
    app.p.wait_for_function(ready)
    app.p.click("tr[data-pk='C1.pump']")
    app.p.wait_for_selector(".dcb")
    assert app.p.locator(".dcb a[data-url='https://ridan.ru/product/015P2019/docs']").count() == 1
    app.p.click("[data-dcadd]")
    app.p.fill("#dcN", "Протокол испытаний")
    app.p.fill("#dcU", "javascript:alert(1)")
    app.p.click("[data-dcsave]")
    assert app.js("() => D().docs") is None                     # не ссылка — не добавлена
    app.p.fill("#dcU", "https://example.com/p.pdf")
    app.p.click("[data-dcsave]")
    app.p.wait_for_selector(".dcb a[data-url='https://example.com/p.pdf']")
    app.settle()
    app.step("eqdocs")
    app.p.wait_for_function(ready)
    before = app.p.locator("[data-dcseen]").count()
    app.p.locator("[data-dcseen]").first.click()
    app.p.wait_for_function("() => S.dc?.groups.some(g => g.docs.some(d => d.state === 'seen'))")
    app.settle()
    app.p.wait_for_function(ready)
    assert app.p.locator("[data-dcseen]").count() == before and app.p.locator("[data-dcdel]").count() == 1
    app.p.fill("#dcQ", "нет такого")
    assert "Ничего не найдено" in app.p.inner_text("#dcB")
    app.p.fill("#dcQ", "015P2019")
    assert app.p.locator("#dcB tr").count() > 3
    path = str(tmp_path / "r.xlsx")
    app.js("p => { askPath = async () => p; return dcRegister(); }", path)
    assert "Реестр сохранён" in app.p.inner_text("#page") and (tmp_path / "r.xlsx").exists()


def test_station_without_hot_water(app, tmp_path):
    app.step("gvs")
    app.p.select_option("[data-b='gvs.on']", "")
    app.settle()
    assert app.js("() => toModel().gvs") is None and app.js("() => S.gen.template") == "IND_HEAT"
    app.change(ROOM + "; D().circuits.length = 1")
    for step, title in STEPS.items():
        app.step(step)
        text = app.p.inner_text("#page")
        assert title in text and not any(bad in text for bad in ("undefined", "NaN", "[object")), step
    assert app.js("() => stepProgress('gvs')") == 1
    app.p.click("#bUndo")
    app.p.click("#bUndo")
    app.settle()
    assert app.js("() => S.gen.template") != "IND_HEAT"        # нагрузки ГВС не потеряны
    app.js("() => wizard()")
    app.js("() => { WZ.i = 3; wzDraw(); }")
    app.p.select_option("[data-w='gvs.on']", "false")
    assert app.p.locator("#modal [data-w]").count() == 1
    app.js("() => closeModal()")


def test_one_list_of_remarks(app):
    """Замечания — одним списком: на «Проекте» и «Выпуске» только счётчик, повторы — одной строкой."""
    app.step("pick")
    for sel in ("[data-hxall]", "[data-pmpall='Ридан']", "[data-vlvall]"):
        app.p.click(sel + ":not([disabled])")
        app.settle()
    app.step("docs")
    app.p.wait_for_function("() => S.vf?.at === S.gen.at")
    assert "…" not in app.p.inner_text("#leftCard .lft")
    app.p.click("#leftCard [data-vfgo='check']")
    assert app.js("() => S.step + S.vfF") == "verifycheck"
    rows = app.js("() => vfAll().filter(x => x.st === 'check' && x.note).map(x => [x.group, x.name, x.note].join())")
    assert len(rows) == len(set(rows))
    assert app.js("() => vfAll().filter(x => /подбор предварительный/.test(x.note)).length") == 0
    was = app.js("() => S.gen.questionnaires")
    app.p.click("[data-confirm]")
    app.p.check("#cfAll")
    app.p.fill("#cfB", "письмо № 15")
    app.p.click("#cfOk")
    app.settle()
    app.p.wait_for_function("() => S.vf?.at === S.gen.at && vfAll().find(x => x.id === 'confirm').st === 'ok'")
    assert app.js("() => S.gen.questionnaires") < was
    app.change("setEquipment(rowByKey('C1.pump').keys, 'MARKA', 'другой насос')")
    assert app.js("() => D().equipment['C1.pump'].PODTV") is None          # подтверждали другую марку


def test_unsaved_work_is_kept_and_restored(app):
    app.change("D().project.code = 'КОПИЯ-1'")
    app.js("() => draftTick()")
    app.js("""async () => {                                   // прошлый запуск: копия есть, а окна уже нет
      await call('draft_put', {draft: 'old', project: D(), path: ''});
      window._call = call;
    }""")
    drafts = [{"id": "old", "at": time.time(), "path": "", "code": "КОПИЯ-1", "name": "", "newer": False}]
    app.js("L => { call = (c, a) => c === 'draft_list' ? Promise.resolve({items: L}) : window._call(c, a); }", drafts)
    app.js("() => { D().project.code = 'ДРУГОЙ'; }")
    app.js("() => draftOffer()")
    app.p.click("[data-dr='0']")
    app.p.wait_for_function("() => D().project.code === 'КОПИЯ-1' && S.dirty")
    app.settle()
    for how, left in (("[data-cd='drop']", True), ("[data-cd='']", False)):
        app.js("() => { window._ok = null; confirmDiscard().then(x => { window._ok = x; }); }")
        app.p.click(how)
        app.p.wait_for_function("x => window._ok === x", arg=left)
    app.js("() => { window._ok = null; confirmDiscard().then(x => { window._ok = x; }); }")
    app.p.keyboard.press("Escape")
    app.p.wait_for_function("() => window._ok === false")


def test_own_meter_is_accepted_in_selection(app):
    app.step("regimes")
    assert app.p.locator("[data-metset]").count() == 0
    app.step("pick")
    app.p.click("[data-fold='met']")
    app.p.select_option("#metDn", "40")
    app.p.click("[data-metset]")
    app.settle()
    assert app.js("() => D().equipment['INLET.fe2'].DN") == "40"


def test_own_regimes_and_regime_map(app, tmp_path):
    app.change(ROOM)
    app.step("regimes")
    app.p.click("[data-ownadd='cold']")
    app.settle()
    app.p.click("[data-ownadd='off']")
    app.settle()
    assert app.js("() => toModel().check_regimes.map(r => r.off)") == [[], ["C1"]]
    assert app.js("() => S.gen.own.map(r => r.rows.length)") == [3, 2]
    app.p.fill("[data-ownf='0.tau1']", "300")
    app.p.keyboard.press("Tab")
    assert app.js("() => D().ownReg[0].tau1") != 300                # вне пределов — не принимается
    app.p.fill("[data-ownf='0.tau1']", "80")
    app.p.keyboard.press("Tab")
    app.settle()
    assert app.js("() => S.gen.own[0].state") == "bad" and "нужной теплоты" in app.p.inner_text("#ownCard")
    app.p.click("[data-ownm='1.C1']")
    app.settle()
    assert app.js("() => S.gen.own[1].rows.length") == 3
    app.p.click("[data-owndel='1']")
    app.settle()
    assert app.js("() => D().ownReg.length") == 1
    app.step("verify")
    app.p.wait_for_function("() => document.querySelector('#page').innerText.includes('Свои режимы')", timeout=60_000)
    app.step("docs")
    assert app.p.locator("[data-rel='startup']").is_checked()
    app.js("p => { askPath = async (n, ext) => `${p}/${n}.${ext}` }", str(tmp_path))
    app.p.click("[data-startup]")
    app.p.wait_for_function("() => S.startRes", timeout=60_000)
    assert [p.suffix for p in tmp_path.iterdir()] == [".docx"]
    old = app.js("() => { const p = structuredClone(D()); delete p.ownReg; return fromFile(p).ownReg }")
    assert old == []                                                # файлы до 0.31 открываются


def test_fittings_are_edited_on_the_scheme(app):
    app.change(ROOM)
    app.step("scheme")
    app.js("() => setMode('split')")
    pick = """k => { const e = S.gen.pick.elements.find(x => x.slot === k || x.add === k);
      view._sel = {type: 'el', key: e.key, rect: e.rect, e}; renderCard(); }"""
    count = "() => S.gen.pick.elements.length"
    was = app.js(count)
    app.js(pick, "C1/ps/1/2:ps_filter")
    app.p.select_option("[data-edk]", "balance")
    app.p.click("[data-edadd='after']")
    app.settle()
    assert app.js(count) == was + 1 and app.p.locator("#edCard [data-edx]").count() == 2
    app.js(pick, "C1/ps/1/4:reg_valve")
    assert app.p.locator("[data-eddel]").count() == 0 and "Убрать нельзя" in app.p.inner_text("#card")
    app.js(pick, "GVS/link/1/0:link_valve")
    app.p.select_option("[data-edk]", "vent")
    app.p.click("[data-edadd='after']")
    app.p.wait_for_function("() => document.body.innerText.includes('Не применено')", timeout=60_000)
    app.settle()
    assert app.js("() => D().edits.length") == 1                    # не поместилось — снято само
    app.js("() => { D().equipment['C1.add1'] = {MARKA: 'X'}; touch(true) }")
    app.settle()
    app.js(pick, "add1")
    app.p.click("[data-eddel='add1']")
    app.settle()
    assert app.js(count) == was and app.js("() => D().equipment['C1.add1']") is None


def test_pressure_unit_and_pdf(app, tmp_path):
    app.change(ROOM)
    app.step("scheme")
    assert "Установка поддержания давления" in app.p.inner_text("#page")           # C1 — 48 м
    has = "() => S.gen.pick.elements.some(e => e.key === 'C1.upd')"
    assert app.js(has)
    app.p.click("[data-ov='hold.C1']")
    app.p.select_option("#ovV", "Мембранный бак")
    app.p.fill("#ovC", "по согласованию")
    app.p.click("[data-ovs='hold.C1']")
    app.settle()
    assert not app.js(has) and app.js("() => toModel().circuits[0].hold") == "tank"
    app.js("() => { delete D().dec['hold.C1']; touch(true) }")
    app.settle()
    app.step("pick")
    app.p.wait_for_function("() => S.fit?.items?.some(x => x.group === 'upd')", timeout=60_000)
    app.js("""() => { const x = S.fit.items.find(x => x.group === 'upd');
      applyFit(x, x.models.find(m => m.rec)); touch(true) }""")
    app.settle()
    assert app.js("() => D().equipment['C1.upd'].V") == "200"
    app.step("docs")
    app.js("p => { askPath = async (n, ext) => `${p}/${n}.${ext}` }", str(tmp_path))
    app.p.click("[data-pdf]")
    app.p.wait_for_function("() => S.pdfRes", timeout=120_000)
    assert app.js("() => S.pdfRes.count") > 5
    assert [p.suffix for p in tmp_path.iterdir()] == [".pdf"]
