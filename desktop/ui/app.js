/* ИТП-Конструктор — интерфейс настольной программы.
   Схема живая: после каждой правки данных модуль схемы (Python) собирает её заново, ≈0,5 с. */
'use strict';
{
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (x, d = 1) => Number.isFinite(x) ? x.toLocaleString('ru-RU', {minimumFractionDigits: d, maximumFractionDigits: d}) : '—';
const CP = 4.19;
const TAURI = window.__TAURI__;

/* ---------- связь с модулем схемы ---------- */
let rid = 0;
async function call(cmd, args = {}) {
  const req = JSON.stringify({id: ++rid, cmd, args});
  let raw;
  if (TAURI) raw = await TAURI.core.invoke('engine', {req});
  else raw = await (await fetch('/rpc', {method: 'POST', body: req})).text();   // режим разработки в браузере
  const resp = JSON.parse(raw);
  if (!resp.ok) { const e = new Error(resp.error); e.kind = resp.kind; throw e; }
  return resp.result;
}

/* ---------- данные проекта ---------- */
const EXAMPLE = () => ({
  ver: 1, status: 'draft', approvedBy: '',
  project: {code: '00.00.00-ИТП', name: 'Жилой дом со встроенными помещениями', addr: 'г. Хабаровск', city: 'Хабаровск', tout: -29, stage: 'Р', customer: '', tso: 'АО «ДГК»', tuNo: 'ТУ-1234 от 02.12.2026'},
  tu: {p1: [.70, .65, .75], p2: [.35, .30, .40], pst: .45, tau1: 130, tau2: 70, cut: 110, brk: 70, brkT: 8,
    table: [[-29, 110, 59], [0, 82, 46], [8, 70, 41]], sumTau1: 70, sumP1: .60, sumP2: .40,
    reqHeat: 'independent', reqGvs: '', qHeat: 610, qGvs: 380, meter: 'электромагнитные, класс 1', rdd: true},
  circuits: [
    {id: 'C1', type: 'Отопление', name: 'Отопление жилой части', pipes: 'Т11/Т21', q: 450, t1: 80, t2: 60, conn: 'авто', dp: 25, h: 48, v: 4500, pa: 1.0, hx: '2×100 %', pump: '1 раб. + 1 рез.'},
    {id: 'C2', type: 'Отопление', name: 'Отопление встроенных помещений', pipes: 'Т12/Т22', q: 120, t1: 80, t2: 60, conn: 'авто', dp: 20, h: 6, v: 900, pa: 0.6, hx: '1×100 %', pump: '1 раб. + 1 рез.'}],
  gvs: {qmax: 380, qavg: 140, th: 60, tcw: 5, tcs: 15, circ: 30, hcw: 30, hreq: 42, zones: 1, dis: '1', circPump: '1 раб. + 1 рез.'},
  cfg: {k: 5000, z: 10, dmin: 5, auth: 0.5, pmarg: 10, dpHx: 20, dpItp: 15, tol: 5},
  dec: {},
  equipmentDefaults: {ITP_KRAN_SHAR: {PN: '16'}, ITP_ZADVIZHKA: {PN: '16'}, ITP_FILTR: {PN: '16'}, ITP_GRYAZEVIK: {PN: '16'},
    ITP_KLAPAN_OBR: {PN: '16'}, ITP_VSTAVKA: {PN: '16'}, ITP_KLAPAN_REG_M: {PN: '16'}, ITP_KLAPAN_EM: {PN: '16'},
    ITP_MANOMETR: {DIAP: '0–1,6 МПа'}, ITP_TERMOMETR: {DIAP: '0–160 °C'}},
  equipment: {},
  sheet: {format: 'авто', org: 'ООО ПМ «Тандем»', dev: '', chk: '', nk: '', gip: ''}
});
const FORMATS = ['авто', 'А3', 'А2', 'А1', 'А0', 'А3×3', 'А3×4', 'А2×3', 'А2×4', 'А1×3'];

const S = {
  d: EXAMPLE(), step: 'object', role: 'eng', regime: 'P1', path: null, dirty: false, editDec: null,
  inRev: 1, calcRev: 1,
  gen: {state: 'start', svg: '', msg: '', ms: 0, at: 0, checks: [], checksOk: true, spec: [], template: '', warnings: []},
  pane: {show: true, zoom: 1}, exportRes: null
};
const D = () => S.d;
const approved = () => D().status === 'ok';

const STEPS = [['g', 'Исходные данные'], ['object', 'Объект и ТУ'], ['circuits', 'Контуры'], ['gvs', 'ГВС и ХВС'], ['check', 'Проверки'],
  ['g', 'Решения и расчёт'], ['scheme', 'Схема'], ['calc', 'Расчёт'], ['g', 'Выпуск'], ['docs', 'Экспорт']];

/* ---------- модель для модуля схемы ---------- */
const MAP = {
  type: {'Отопление': 'heating', 'Вентиляция': 'ventilation', 'Тёплые полы': 'floor', 'Прочее': 'other'},
  conn: {'авто': 'auto', 'независимое': 'independent', 'зависимое': 'dependent'},
  hx: {'1×100 %': '1x100', '2×50 %': '2x50', '2×100 %': '2x100'},
  pump: {'1 раб. + 1 рез.': '1+1', 'сдвоенный': 'twin', '1 раб.': '1'}
};
function decisions() {
  const d = D(), sumQ = d.circuits.reduce((a, c) => a + c.q, 0) || 1, rho = d.gvs.qmax / sumQ;
  const gvsAuto = d.tu.reqGvs ? (d.tu.reqGvs === 'M21' ? 'Двухступенчатая смешанная (M21)' : 'Одноступенчатая (M20)')
    : (rho >= .2 && rho <= 1 ? 'Двухступенчатая смешанная (M21)' : 'Одноступенчатая (M20)');
  return [
    {k: 'scheme.heating', r: 'R-TU-01', n: 'Схема присоединения отопления', cond: `tu.required_scheme.heating = «${d.tu.reqHeat === 'independent' ? 'независимая' : d.tu.reqHeat === 'dependent' ? 'зависимая' : 'не задана'}»`,
      res: d.tu.reqHeat === 'dependent' ? 'Зависимая (M11)' : 'Независимая (M10) для всех контуров', b: d.tu.reqHeat ? 'Требование ТУ' : 'Правило норм, пункт — указывает заказчик', opts: ['Независимая (M10) для всех контуров', 'Зависимая (M11)']},
    {k: 'scheme.gvs', r: d.tu.reqGvs ? 'R-TU-02' : 'R-GVS-01', n: 'Схема ГВС', cond: d.tu.reqGvs ? 'Схема ГВС задана в ТУ' : `ρ = Qгвс.макс / Qот = ${fmt(d.gvs.qmax, 0)} / ${fmt(sumQ, 0)} = ${fmt(rho, 2)}; рекомендуемый диапазон M21: 0,20…1,00`,
      res: gvsAuto, b: d.tu.reqGvs ? 'Требование ТУ' : 'СП 41-101-95 (справочно), пункт — указывает заказчик', opts: ['Двухступенчатая смешанная (M21)', 'Одноступенчатая (M20)']},
    {k: 'redund', r: 'R-RES-01', n: 'Резервирование по настройкам контуров', cond: d.circuits.map(c => `${c.id}: ТО ${c.hx}, насосы ${c.pump}`).join('; '), res: 'По настройкам контуров', b: 'Настройки контура', opts: null}];
}
const decided = k => { const x = decisions().find(z => z.k === k); return D().dec[k]?.v || x.res; };
function templateId() {
  if (decided('scheme.heating').includes('M11') || D().circuits.some(c => c.conn === 'зависимое')) return null;
  return decided('scheme.gvs').includes('M21') ? 'IND_GVS2M' : 'IND_GVS1';
}
function toModel() {
  const d = D();
  return {
    project: {code: d.project.code || 'без шифра', object: d.project.name || 'объект', city: d.project.city, stage: d.project.stage, address: d.project.addr,
      organization: d.sheet.org || '', signatures: {'Разраб.': d.sheet.dev, 'Пров.': d.sheet.chk, 'Н.контр.': d.sheet.nk, 'ГИП': d.sheet.gip}},
    version: `версия ${d.ver}`,
    tech_conditions: {network_curve: {t_out_design: d.project.tout, tau1: d.tu.tau1, tau2: d.tu.tau2, cutoff: d.tu.cut, break_point: d.tu.brk, table: d.tu.table},
      required_scheme: {heating: d.tu.reqHeat || null, gvs: d.tu.reqGvs || null}, rdd: !!d.tu.rdd},
    circuits: d.circuits.map(c => ({id: c.id, type: MAP.type[c.type], name: c.name, pipes: String(c.pipes).split('/').map(s => s.trim()),
      q_kw: c.q, t_supply: c.t1, t_return: c.t2, connection: MAP.conn[c.conn], hx_redundancy: MAP.hx[c.hx], pump_redundancy: MAP.pump[c.pump]})),
    gvs: {q_max_kw: d.gvs.qmax, q_avg_kw: d.gvs.qavg, t_hot: d.gvs.th, t_cold_winter: d.gvs.tcw, t_cold_summer: d.gvs.tcs, circ_pump_redundancy: MAP.pump[d.gvs.circPump]},
    scheme: {template: templateId(), sheet_format: d.sheet.format === 'авто' ? 'auto' : d.sheet.format},
    equipment_defaults: d.equipmentDefaults, equipment: d.equipment, results: {}
  };
}

/* ---------- живая схема ---------- */
let genTimer = null, genBusy = false, genAgain = false;
function scheduleGen(delay = 350) { clearTimeout(genTimer); genTimer = setTimeout(runGen, delay); setPaneState('stale'); }
async function runGen() {
  if (genBusy) { genAgain = true; return; }
  const tid = templateId();
  if (!tid) {
    Object.assign(S.gen, {state: 'msg', svg: '', msg: 'Шаблоны зависимого присоединения (3 и 4 по ТЗ 4.2) пока не реализованы.|Схема появится для независимого присоединения.'});
    drawPane(); return;
  }
  genBusy = true; setPaneState('busy');
  try {
    const r = await call('generate', {model: toModel()});
    Object.assign(S.gen, {state: 'ok', svg: r.svg, msg: '', ms: r.ms, at: Date.now(), checks: r.checks, checksOk: r.checks_ok,
      spec: r.spec, template: r.template, warnings: r.warnings, counts: r.counts, pick: r.pick, format: r.format});
  } catch (e) {
    Object.assign(S.gen, {state: 'error', msg: (e.kind === 'layout' ? 'Схема не укладывается в шаблон|' : e.kind === 'model' ? 'Не хватает данных для схемы|' : 'Ошибка модуля схемы|') + e.message});
  }
  genBusy = false;
  drawPane();
  renderChrome();
  if (['check', 'docs', 'scheme'].includes(S.step)) renderPage();
  if (genAgain) { genAgain = false; runGen(); }
}
function setPaneState(st) {
  pushScheme({kind: 'status', status: st});
  const el = $('#pSt');
  el.className = 'st ' + ({busy: 'busy', stale: 'stale', error: 'err'}[st] || '');
  el.lastChild.textContent = {busy: 'собирается…', stale: 'изменения…', error: 'ошибка'}[st] || el.lastChild.textContent;
}
function svgInto(host, zoom) { SchemeView.draw(host, S.gen, zoom); }
const genStatusText = g => g.state === 'ok' ? `обновлена · ${fmt(g.ms / 1000, 1)} с` : g.state === 'error' ? 'ошибка' : g.state === 'msg' ? 'нет шаблона' : 'запуск…';
function drawPane() {
  const g = S.gen;
  const el = $('#pSt');
  el.className = 'st ' + (g.state === 'error' ? 'err' : g.state === 'msg' ? 'stale' : '');
  el.lastChild.textContent = genStatusText(g);
  pushScheme();
  svgInto($('#pView'), S.pane.zoom);
  const bad = g.checks.filter(c => !c.ok).length;
  $('#pFoot').innerHTML = g.state === 'ok'
    ? `<span>Шаблон <b style="color:var(--ink)">${esc(g.template)}</b></span><span>Формат ${esc(g.format || '—')}</span><span>Элементов ${g.counts?.elements ?? '—'} · позиций ${g.counts?.positions ?? '—'}</span>
       <span>Проверки 7.4: <a data-go="check">${bad ? `ошибок ${bad}` : 'пройдены'}</a></span>`
    : '';
  bindGo($('#pFoot'));
  const full = document.querySelector('.full .view');
  if (full) svgInto(full, S.fullZoom || 1);
}
const panZoom = SchemeView.panZoom;

/* ---------- схема в отдельном окне ----------
   Окно схемы только показывает: SVG собирает главное окно и пересылает после каждой сборки.
   В программе — события Tauri, в режиме разработки (браузер) — BroadcastChannel. */
const schemeCh = TAURI?.event ? null : new BroadcastChannel('itp-scheme');
let schemeWin = false;
function schemePayload() {
  const g = S.gen, d = D();
  return {kind: 'gen', gen: {state: g.state, svg: g.svg, msg: g.msg, at: g.at, pick: g.pick}, statusText: genStatusText(g),
    title: [d.project.code, d.project.name].filter(Boolean).join(' · '), template: g.template,
    elements: g.counts?.elements, positions: g.counts?.positions, bad: g.checks.filter(c => !c.ok).length, format: g.format};
}
function pushScheme(p) {
  if (!schemeWin) return;
  p = p || schemePayload();
  if (TAURI?.event) TAURI.event.emitTo('scheme', 'scheme:update', p).catch(() => {});
  else schemeCh.postMessage({type: 'update', payload: p});
}
function schemeOpened() {
  if (!schemeWin) { schemeWin = true; S.pane.beforeWin = S.pane.show; S.pane.show = false; renderChrome(); }
  pushScheme();
}
function schemeClosed() {
  if (!schemeWin) return;
  schemeWin = false; S.pane.show = S.pane.beforeWin ?? true; renderChrome(); drawPane();
}
async function openSchemeWindow() {
  if (!TAURI?.webviewWindow) { window.open('scheme.html', 'itp-scheme', 'width=1200,height=800'); return; }
  const W = TAURI.webviewWindow.WebviewWindow;
  const w = await W.getByLabel('scheme');
  if (w) { await w.unminimize(); await w.setFocus(); return; }
  const nw = new W('scheme', {url: 'scheme.html', title: 'Схема — ИТП-Конструктор', width: 1280, height: 820, minWidth: 600, minHeight: 400, center: true});
  nw.once('tauri://error', e => toast('Окно схемы не открылось: ' + (e.payload || ''), 6000));
}
if (TAURI?.event) {
  TAURI.event.listen('scheme:hello', schemeOpened);
  TAURI.event.listen('scheme:bye', schemeClosed);
} else {
  schemeCh.onmessage = e => { if (e.data.type === 'hello') schemeOpened(); if (e.data.type === 'bye') schemeClosed(); };
}
/* ---------- графики и расчёт (упрощённые формулы, до расчётного ядра) ---------- */
function netAt(tn) {
  const T = D().tu.table.slice().sort((a, b) => a[0] - b[0]);
  if (tn <= T[0][0]) return {t1: T[0][1], t2: T[0][2]};
  for (let i = 1; i < T.length; i++) { const [a, b] = [T[i - 1], T[i]]; if (tn <= b[0]) { const k = (tn - a[0]) / (b[0] - a[0]); return {t1: a[1] + k * (b[1] - a[1]), t2: a[2] + k * (b[2] - a[2])}; } }
  return {t1: T.at(-1)[1], t2: T.at(-1)[2]};
}
const REG = {P1: {n: 'Р1 · зимний расчётный', tn: () => D().project.tout}, P2: {n: 'Р2 · точка излома', tn: () => D().tu.brkT}, P3: {n: 'Р3 · летний', tn: () => null}};
const lmtd = (a, b) => Math.abs(a - b) < 1e-6 ? a : (a - b) / Math.log(a / b);
const KVS = [1, 1.6, 2.5, 4, 6.3, 10, 16, 25, 40, 63, 100];
function calc(rk) {
  const d = D(), tn = REG[rk].tn(), tv = 20, out = [];
  const net = rk === 'P3' ? {t1: d.tu.sumTau1, t2: null} : netAt(tn);
  for (const c of d.circuits) {
    if (rk === 'P3') { out.push({c, off: true}); continue; }
    const qb = (tv - tn) / (tv - d.project.tout), dtp = (c.t1 + c.t2) / 2 - tv, th = c.t1 - c.t2;
    const s1 = tv + dtp * qb ** 0.8 + 0.5 * th * qb, s2 = tv + dtp * qb ** 0.8 - 0.5 * th * qb;
    const Q = c.q * qb, tau2 = s2 + d.cfg.dmin, G2 = Q * 3.6 / (CP * (s1 - s2)), G1 = Q * 3.6 / (CP * (net.t1 - tau2));
    const db = net.t1 - s1, dm = tau2 - s2, L = lmtd(db, dm), n = c.hx.startsWith('2×50') ? 2 : 1, Qu = Q / n;
    const F = Qu * 1000 / (d.cfg.k * L) * (1 + d.cfg.z / 100), dkl = d.cfg.auth / (1 - d.cfg.auth) * (d.cfg.dpHx + 10);
    const Kv = (G1 / 0.97) / Math.sqrt(dkl / 100), Kvs = KVS.find(k => k >= Kv) || KVS.at(-1);
    const H = (c.dp + d.cfg.dpHx + d.cfg.dpItp) / 9.81 * (1 + d.cfg.pmarg / 100);
    out.push({c, qb, Q, s1, s2, tau1: net.t1, tau2, G1, G2, db, dm, L, F, Qu, dkl, Kv, Kvs, H, tn, tbl2: net.t2, dtp, th});
  }
  return out;
}
const TR = new Map(); let trN = 0;
function T(val, d, unit, info) { const id = 't' + (++trN); TR.set(id, {val, d, unit, ...info}); return `<button class="num-l" data-tr="${id}">${fmt(val, d)}</button>`; }
function openTrace(id) {
  const t = TR.get(id); if (!t) return;
  document.querySelectorAll('.num-l.on').forEach(b => b.classList.remove('on'));
  document.querySelector(`[data-tr="${id}"]`)?.classList.add('on');
  $('#dT').textContent = t.title;
  $('#dB').innerHTML = `<div class="big">${fmt(t.val, t.d)} <small>${esc(t.unit)}</small></div>
   <div class="fx"><span class="lb">Формула</span>${t.f}</div><div class="fx"><span class="lb">Подстановка</span>${t.s}</div>
   ${t.note ? `<div class="fx"><span class="lb">Примечание</span>${t.note}</div>` : ''}
   <h3 style="font-size:13px;margin:16px 0 4px">Исходные значения</h3>
   <ul class="srcl">${t.src.map(([n, v, s]) => `<li><span>${esc(n)}</span><b>${esc(v)}</b><span class="src ${s === 'ТУ' ? 'tu' : s === 'настройка' ? 'cfg' : ''}">${esc(s)}</span></li>`).join('')}</ul>
   <p class="muted" style="font-size:12.5px;margin-top:14px">Свойства воды — константа c = 4,19 кДж/(кг·К) до подключения расчётного ядра (IAPWS-IF97).</p>`;
  $('#drawer').classList.add('open');
}

/* ---------- проверки исходных данных ---------- */
function checks() {
  const d = D(), t = d.tu, r = [], sumQ = d.circuits.reduce((a, c) => a + c.q, 0), dq = t.qHeat ? Math.abs(sumQ - t.qHeat) / t.qHeat * 100 : 0, n1 = netAt(d.project.tout);
  const miss = [!d.project.code && 'шифр', !d.circuits.length && 'контуры', d.circuits.some(c => String(c.pipes).split('/').length !== 2) && 'обозначения труб контура (вида Т11/Т21)'].filter(Boolean);
  r.push([miss.length ? 'e' : 'o', 'Обязательные поля заполнены', miss.length ? 'Не заполнено: ' + miss.join(', ') + '.' : 'Все разделы исходных данных заполнены.']);
  r.push([t.p1[1] > t.p2[2] ? 'o' : 'e', 'Давление в подающем больше, чем в обратном, во всех режимах', `Мин. P1 = ${fmt(t.p1[1], 2)} МПа, макс. P2 = ${fmt(t.p2[2], 2)} МПа; лето ${fmt(t.sumP1, 2)} / ${fmt(t.sumP2, 2)} МПа.`]);
  for (const c of d.circuits) { const ok = c.t1 <= n1.t1 - d.cfg.dmin; r.push([ok ? 'o' : 'e', `${c.name}: температура подачи достижима`, `t11 = ${c.t1} °C, τ1 − δmin = ${fmt(n1.t1 - d.cfg.dmin, 0)} °C (Р1, с учётом срезки).`]); }
  r.push([dq > d.cfg.tol ? 'w' : 'o', 'Сумма нагрузок контуров совпадает с нагрузкой по ТУ', `Контуры ${fmt(sumQ, 0)} кВт, по ТУ ${fmt(t.qHeat, 0)} кВт — расхождение ${fmt(dq, 1)} % при допуске ${d.cfg.tol} %.`]);
  const gv = d.gvs.th + d.cfg.dmin;
  r.push([t.brk >= gv && t.sumTau1 >= gv ? 'o' : 'w', 'Температура сети в точке излома и летом достаточна для ГВС', `τ1 излом ${t.brk} °C, лето ${t.sumTau1} °C при требуемых ${gv} °C.`]);
  return r;
}
const cnt = r => ({e: r.filter(x => x[0] === 'e').length, w: r.filter(x => x[0] === 'w').length});

/* ---------- изменение данных ---------- */
function touch(redraw = false) {
  if (approved()) return;
  S.inRev++; S.dirty = true; S.exportRes = null;
  scheduleGen();
  if (redraw) renderPage();
  renderChrome();
}
const PK = {'МПа': 1, 'кгс/см²': 10.197, 'м вод. ст.': 101.97};
let punit = 'МПа';
const pv = v => fmt(v * PK[punit], punit === 'МПа' ? 2 : 1);
const srcCls = s => s === 'ТУ' ? 'tu' : s === 'настройка' ? 'cfg' : '';
const fld = (lbl, inner, src = 'ТУ', hint = '') => `<div class="f"><label>${lbl}${hint ? `<small>${hint}</small>` : ''}</label><div class="vin">${inner}<span class="src ${srcCls(src)}" title="Источник значения">${src}</span></div></div>`;
const num = (path, v, u = '') => `<input inputmode="decimal" data-p="${path}" value="${esc(v)}" aria-label="${esc(path)}"><span class="u">${u}</span>`;
const p3 = k => `<div class="triple">${D().tu[k].map((v, i) => `<input inputmode="decimal" data-pp="${k}.${i}" value="${pv(v)}" aria-label="${k} ${['расч.', 'мин.', 'макс.'][i]}">`).join('')}</div><span class="u">${esc(punit)}</span>`;
const opts = (list, cur) => list.map(o => `<option${o === cur ? ' selected' : ''}>${esc(o)}</option>`).join('');

/* ---------- страницы ---------- */
const P = {};
P.object = () => {
  const p = D().project, t = D().tu, sh = D().sheet;
  return `<div class="ph"><div><h1>Объект и технические условия</h1><p>Данные из ТУ теплоснабжающей организации. Схема внизу обновляется после каждой правки.</p></div>
  <div class="zoom"><span class="muted">Давление в</span><select class="inp" id="punit" style="width:auto">${opts(Object.keys(PK), punit)}</select></div></div>
  <div class="grid2">
  <section class="card"><h2>Объект</h2><div class="cb">
  ${fld('Шифр', `<input class="inp" data-s="project.code" value="${esc(p.code)}">`, 'ввод')}
  ${fld('Наименование', `<input class="inp" data-s="project.name" value="${esc(p.name)}">`, 'ввод')}
  ${fld('Адрес', `<input class="inp" data-s="project.addr" value="${esc(p.addr)}">`, 'ввод')}
  ${fld('Город', `<select class="inp" data-s="project.city">${opts(['Хабаровск', 'Владивосток', 'Комсомольск-на-Амуре', 'Благовещенск', 'Южно-Сахалинск'], p.city)}</select>`, 'справочник')}
  ${fld('Расчётная температура наружного воздуха', num('project.tout', p.tout, '°C'), 'СП 131', 'по справочнику городов, можно уточнить')}
  ${fld('Стадия', `<select class="inp" data-s="project.stage">${opts(['П', 'Р'], p.stage)}</select>`, 'ввод')}
  ${fld('ТСО', `<input class="inp" data-s="project.tso" value="${esc(p.tso)}">`, 'ввод')}
  ${fld('Номер и дата ТУ', `<input class="inp" data-s="project.tuNo" value="${esc(p.tuNo)}">`, 'ввод')}
  </div></section>
  <section class="card"><h2>Лист схемы <small>основная надпись, ГОСТ Р 21.101 форма 3</small></h2><div class="cb">
  ${fld('Формат', `<select class="inp" data-s="sheet.format">${opts(FORMATS, sh.format)}</select>`, 'ГОСТ 2.301', 'авто — наименьший, на который помещается схема')}
  ${fld('Организация', `<input class="inp" data-s="sheet.org" value="${esc(sh.org)}">`, 'ввод')}
  ${fld('Разработал', `<input class="inp" data-s="sheet.dev" value="${esc(sh.dev)}">`, 'ввод')}
  ${fld('Проверил', `<input class="inp" data-s="sheet.chk" value="${esc(sh.chk)}">`, 'ввод')}
  ${fld('Нормоконтроль', `<input class="inp" data-s="sheet.nk" value="${esc(sh.nk)}">`, 'ввод')}
  ${fld('ГИП', `<input class="inp" data-s="sheet.gip" value="${esc(sh.gip)}">`, 'ввод')}
  </div></section>
  <section class="card"><h2>Давления в точке подключения <small>расч. · мин. · макс.</small></h2><div class="cb">
  ${fld('Подающий трубопровод P1', p3('p1'))}${fld('Обратный трубопровод P2', p3('p2'))}
  ${fld('Статическое давление', `<input inputmode="decimal" data-pq="pst" value="${pv(t.pst)}"><span class="u">${esc(punit)}</span>`)}
  ${fld('Летний режим: P1 / P2', `<input inputmode="decimal" data-pq="sumP1" value="${pv(t.sumP1)}"><input inputmode="decimal" data-pq="sumP2" value="${pv(t.sumP2)}"><span class="u">${esc(punit)}</span>`)}
  ${fld('Регулятор перепада давления на вводе', `<select class="inp" data-b="tu.rdd"><option value="1"${t.rdd ? ' selected' : ''}>Есть (M03)</option><option value=""${t.rdd ? '' : ' selected'}>Нет</option></select>`)}
  </div></section>
  <section class="card"><h2>Температурный график сети</h2><div class="cb">
  ${fld('График τ1/τ2 при tн.р', `<input data-p="tu.tau1" value="${t.tau1}"><input data-p="tu.tau2" value="${t.tau2}"><span class="u">°C</span>`)}
  ${fld('Срезка / точка излома', `<input data-p="tu.cut" value="${t.cut}"><input data-p="tu.brk" value="${t.brk}"><span class="u">°C</span>`)}
  ${fld('Летом τ1', num('tu.sumTau1', t.sumTau1, '°C'))}
  <p class="muted" style="margin:12px 0 6px;font-size:12.5px">График таблицей ТСО — приоритетнее формулы, между точками линейная интерполяция</p>
  <div class="tw"><table><thead><tr><th class="r">tн, °C</th><th class="r">τ1, °C</th><th class="r">τ2, °C</th></tr></thead><tbody>
  ${t.table.map((r, i) => `<tr>${r.map((v, j) => `<td><input class="num" data-tb="${i}.${j}" value="${v}"></td>`).join('')}</tr>`).join('')}
  </tbody></table></div></div></section>
  <section class="card"><h2>Требования ТУ</h2><div class="cb">
  ${fld('Схема присоединения отопления', `<select class="inp" data-s="tu.reqHeat"><option value="independent"${t.reqHeat === 'independent' ? ' selected' : ''}>Независимая</option><option value="dependent"${t.reqHeat === 'dependent' ? ' selected' : ''}>Зависимая</option><option value=""${!t.reqHeat ? ' selected' : ''}>Не задана</option></select>`)}
  ${fld('Схема ГВС', `<select class="inp" data-s="tu.reqGvs"><option value=""${!t.reqGvs ? ' selected' : ''}>Не задана</option><option value="M20"${t.reqGvs === 'M20' ? ' selected' : ''}>Одноступенчатая</option><option value="M21"${t.reqGvs === 'M21' ? ' selected' : ''}>Двухступенчатая смешанная</option></select>`)}
  ${fld('Нагрузка по ТУ: отопление / ГВС макс.', `<input data-p="tu.qHeat" value="${t.qHeat}"><input data-p="tu.qGvs" value="${t.qGvs}"><span class="u">кВт</span>`, 'ТУ', 'для сверки с контурами')}
  ${fld('Требования к учёту', `<input class="inp" data-s="tu.meter" value="${esc(t.meter)}">`)}
  </div></section></div>`;
};
P.circuits = () => `<div class="ph"><div><h1>Контуры</h1><p>До 6 вторичных контуров. Добавьте контур или смените резервирование — схема перестроится.</p></div>
  <button class="btn" id="addC"${D().circuits.length >= 6 || approved() ? ' disabled' : ''}>Добавить контур</button></div>
  <section class="card"><div class="tw"><table><thead><tr><th>Тип</th><th>Наименование</th><th>Трубы</th><th class="r">Q, кВт</th><th class="r">t1, °C</th><th class="r">t2, °C</th><th>Присоединение</th><th class="r">Δp, кПа</th><th class="r">Отметка, м</th><th>Теплообменники</th><th>Насосы</th><th></th></tr></thead><tbody>
  ${D().circuits.map((c, i) => `<tr>
   <td><select data-c="${i}.type">${opts(Object.keys(MAP.type), c.type)}</select></td>
   <td style="min-width:200px"><input data-c="${i}.name" value="${esc(c.name)}"></td>
   <td><input data-c="${i}.pipes" value="${esc(c.pipes)}" style="width:84px"></td>
   ${['q', 't1', 't2'].map(k => `<td><input class="num" data-c="${i}.${k}" value="${c[k]}" style="width:64px"></td>`).join('')}
   <td><select data-c="${i}.conn">${opts(Object.keys(MAP.conn), c.conn)}</select></td>
   ${['dp', 'h'].map(k => `<td><input class="num" data-c="${i}.${k}" value="${c[k]}" style="width:60px"></td>`).join('')}
   <td><select data-c="${i}.hx">${opts(Object.keys(MAP.hx), c.hx)}</select></td>
   <td><select data-c="${i}.pump">${opts(Object.keys(MAP.pump), c.pump)}</select></td>
   <td><button class="btn link" data-del="${i}"${approved() ? ' disabled' : ''}>Удалить</button></td></tr>`).join('')}
  </tbody></table></div></section>`;
P.gvs = () => {
  const g = D().gvs;
  return `<div class="ph"><div><h1>ГВС и ХВС</h1><p>Закрытая система. Нагрузка ГВС вводится; расчёт по водопотреблению — во второй версии.</p></div></div>
  <div class="grid2"><section class="card"><h2>Нагрузки и температуры</h2><div class="cb">
  ${fld('Нагрузка ГВС максимальная', num('gvs.qmax', g.qmax, 'кВт'), 'ВК')}${fld('Нагрузка ГВС средняя', num('gvs.qavg', g.qavg, 'кВт'), 'ВК')}
  ${fld('Температура ГВС у теплообменника', num('gvs.th', g.th, '°C'), 'ВК')}
  ${fld('Холодная вода зимой / летом', `<input data-p="gvs.tcw" value="${g.tcw}"><input data-p="gvs.tcs" value="${g.tcs}"><span class="u">°C</span>`, 'ВК')}
  ${fld('Теплопотери циркуляции', num('gvs.circ', g.circ, 'кВт'), 'ВК')}
  </div></section><section class="card"><h2>Оборудование и напоры</h2><div class="cb">
  ${fld('Циркуляционные насосы ГВС', `<select class="inp" data-s="gvs.circPump">${opts(Object.keys(MAP.pump), g.circPump)}</select>`, 'ввод')}
  ${fld('Гарантированный напор ХВС на вводе', num('gvs.hcw', g.hcw, 'м'), 'ВК')}${fld('Требуемый напор ГВС', num('gvs.hreq', g.hreq, 'м'), 'ВК')}
  ${fld('Термическая дезинфекция', `<select class="inp" data-s="gvs.dis"><option value="1"${g.dis ? ' selected' : ''}>Требуется</option><option value=""${g.dis ? '' : ' selected'}>Не требуется</option></select>`, 'ВК')}
  </div></section></div>`;
};
const LVL = {e: 'Ошибка', w: 'Предупреждение', o: 'Выполнено', n: 'Не применяется'};
P.check = () => {
  const r = checks(), c = cnt(r), g = S.gen;
  return `<div class="ph"><div><h1>Проверки</h1><p>Исходные данные — по ТЗ 3.6, схема — по ТЗ 7.4. Всё пересчитывается само.</p></div></div>
  ${c.e ? `<div class="banner err"><b>${c.e} ош.</b><span>Исправьте исходные данные.</span></div>` : ''}
  <section class="card"><h2>Исходные данные</h2>${r.map(([l, t, p]) => `<div class="chk"><span class="lvl ${l}">${LVL[l]}</span><div><b style="font-weight:500">${esc(t)}</b><p>${esc(p)}</p></div><span></span></div>`).join('')}</section>
  <section class="card"><h2>Схема (ТЗ 7.4) <small>${g.state === 'ok' ? `${esc(g.template)} · ${fmt(g.ms / 1000, 1)} с` : ''}</small></h2>
  ${g.state !== 'ok' ? `<div class="chk"><span class="lvl n">Нет схемы</span><div>${esc((g.msg || 'Схема ещё собирается').replace('|', ': '))}</div><span></span></div>` :
    g.checks.map(x => `<div class="chk"><span class="lvl ${x.ok ? 'o' : 'e'}">${x.ok ? 'Выполнено' : 'Ошибка'}</span><div><b style="font-weight:500">${esc(x.check)}</b>${[...x.errors.slice(0, 6), ...x.warnings.slice(0, 4)].map(m => `<p>${esc(m)}</p>`).join('')}</div><span></span></div>`).join('')}
  </section>`;
};
P.scheme = () => {
  const d = decisions();
  return `<div class="ph"><div><h1>Схема ИТП</h1><p>Решения с основаниями. Переопределение требует комментария и сразу перестраивает схему.</p></div>
  <span class="zoom"><button class="btn sm" data-win>Отдельное окно</button><button class="btn sm" data-fz="-1">−</button><button class="btn sm" data-fz="0">Вписать</button><button class="btn sm" data-fz="1">+</button></span></div>
  <section class="card"><h2>Журнал решений</h2><div class="tw"><table><thead><tr><th>Правило</th><th>Решение</th><th>Условие и значения</th><th>Основание</th><th></th></tr></thead><tbody>
  ${d.map(x => { const o = D().dec[x.k]; return `<tr><td class="mono">${x.r}</td><td style="min-width:240px"><b style="font-weight:500">${esc(o ? o.v : x.res)}</b><div class="muted" style="font-size:12.5px">${esc(x.n)}</div>
   ${o ? `<div class="ovr-note">Переопределено — «${esc(o.c)}»</div>` : ''}
   ${S.editDec === x.k ? `<div class="ovr"><select class="inp" id="ovV">${opts(x.opts, o?.v || x.res)}</select><textarea id="ovC" placeholder="Комментарий — обязателен">${esc(o?.c || '')}</textarea><div style="display:flex;gap:8px"><button class="btn sm pri" data-ovs="${x.k}">Сохранить</button>${o ? `<button class="btn sm" data-ovr="${x.k}">Вернуть автоматическое</button>` : ''}<button class="btn sm" data-ovx>Отмена</button></div></div>` : ''}</td>
   <td style="min-width:220px;font-size:13px">${esc(x.cond)}</td><td style="font-size:13px;min-width:160px">${esc(x.b)}</td>
   <td>${x.opts && !approved() ? `<button class="btn sm" data-ov="${x.k}">${o ? 'Изменить' : 'Переопределить'}</button>` : ''}</td></tr>`; }).join('')}
  </tbody></table></div></section>
  <section class="card full"><h2>Схема <small>щелчок по элементу — параметры, колёсико с Ctrl — масштаб, мышью — перемещение</small></h2><div class="view" id="fView"></div></section>`;
};
P.calc = () => {
  TR.clear(); trN = 0;
  const R = calc(S.regime), cf = D().cfg;
  const row = x => {
    if (x.off) return `<tr><td>${esc(x.c.name)}</td><td colspan="9" class="muted">Отопление в летнем режиме не работает</td></tr>`;
    const c = x.c;
    return `<tr><td style="min-width:190px">${esc(c.name)}<div class="muted" style="font-size:12px">${esc(c.pipes)} · ТО ${esc(c.hx)}</div></td>
    <td class="r">${T(x.Q, 0, 'кВт', {title: 'Тепловая нагрузка в режиме', f: 'Q = Qр · (tв − tн) / (tв − tн.р)', s: `Q = ${fmt(c.q, 0)} · (20 − (${fmt(x.tn, 0)})) / (20 − (${D().project.tout})) = ${fmt(x.Q, 1)} кВт`, src: [['Расчётная нагрузка', `${fmt(c.q, 0)} кВт`, 'ОВ'], ['tн режима', `${fmt(x.tn, 0)} °C`, 'ТУ'], ['tв', '20 °C', 'допущение']]})}</td>
    <td class="r">${T(x.s1, 1, '°C', {title: 'Температура подачи вторичного контура', f: 't11 = tв + Δt′·Q̄<sup>0,8</sup> + 0,5·θ′·Q̄', s: `t11 = 20 + ${fmt(x.dtp, 1)}·${fmt(x.qb, 3)}<sup>0,8</sup> + 0,5·${fmt(x.th, 0)}·${fmt(x.qb, 3)} = ${fmt(x.s1, 1)} °C`, src: [['График контура', `${c.t1}/${c.t2} °C`, 'ОВ'], ['Q̄ режима', fmt(x.qb, 3), 'расчёт']]})} / ${fmt(x.s2, 1)}</td>
    <td class="r">${fmt(x.tau1, 0)} / ${T(x.tau2, 1, '°C', {title: 'Температура сетевой воды после ТО', f: 'τ2 = t21 + δmin', s: `τ2 = ${fmt(x.s2, 1)} + ${cf.dmin} = ${fmt(x.tau2, 1)} °C`, note: `По графику ТСО τ2 = ${fmt(x.tbl2, 1)} °C.`, src: [['t21', `${fmt(x.s2, 1)} °C`, 'расчёт'], ['δmin', `${cf.dmin} °C`, 'настройка']]})}</td>
    <td class="r">${T(x.G2, 2, 'т/ч', {title: 'Расход во вторичном контуре', f: 'G = 3,6 · Q / (c · (t11 − t21))', s: `G = 3,6 · ${fmt(x.Q, 1)} / (4,19 · (${fmt(x.s1, 1)} − ${fmt(x.s2, 1)})) = ${fmt(x.G2, 2)} т/ч`, src: [['Q режима', `${fmt(x.Q, 1)} кВт`, 'расчёт']]})}</td>
    <td class="r">${T(x.G1, 2, 'т/ч', {title: 'Расход сетевой воды через ТО', f: 'G = 3,6 · Q / (c · (τ1 − τ2))', s: `G = 3,6 · ${fmt(x.Q, 1)} / (4,19 · (${fmt(x.tau1, 0)} − ${fmt(x.tau2, 1)})) = ${fmt(x.G1, 2)} т/ч`, src: [['τ1 по графику', `${fmt(x.tau1, 0)} °C`, 'ТУ'], ['τ2', `${fmt(x.tau2, 1)} °C`, 'расчёт']]})}</td>
    <td class="r">${T(x.L, 1, '°C', {title: 'Среднелогарифмический температурный напор', f: 'Δtср = (Δtб − Δtм) / ln(Δtб / Δtм)', s: `Δtср = (${fmt(x.db, 1)} − ${fmt(x.dm, 1)}) / ln(${fmt(x.db, 1)} / ${fmt(x.dm, 1)}) = ${fmt(x.L, 2)} °C`, src: [['Δtб', `${fmt(x.db, 1)} °C`, 'расчёт'], ['Δtм', `${fmt(x.dm, 1)} °C`, 'расчёт']]})}</td>
    <td class="r">${T(x.F, 1, 'м²', {title: 'Площадь теплообменника (предварительная)', f: 'F = Q<sub>ед</sub> / (k · Δtср) · (1 + z)', s: `F = ${fmt(x.Qu * 1000, 0)} / (${cf.k} · ${fmt(x.L, 2)}) · (1 + ${fmt(cf.z / 100, 2)}) = ${fmt(x.F, 2)} м²`, note: 'Окончательная площадь — по расчёту производителя.', src: [['k', `${cf.k} Вт/(м²·К)`, 'настройка'], ['z', `${cf.z} %`, 'настройка']]})}</td>
    <td class="r">${T(x.Kv, 1, 'м³/ч', {title: 'Пропускная способность регулирующего клапана', f: 'Kv = G / √Δpкл', s: `Kv = ${fmt(x.G1 / 0.97, 2)} / √${fmt(x.dkl / 100, 2)} = ${fmt(x.Kv, 2)} → Kvs ${fmt(x.Kvs, 1)}`, src: [['Авторитет a', fmt(cf.auth, 2), 'настройка']]})}</td>
    <td class="r">${T(x.H, 1, 'м', {title: 'Напор циркуляционного насоса', f: 'H = (Δpсист + ΔpТО + ΔpИТП) / 9,81 · (1 + запас)', s: `H = (${c.dp} + ${cf.dpHx} + ${cf.dpItp}) / 9,81 · (1 + ${fmt(cf.pmarg / 100, 2)}) = ${fmt(x.H, 2)} м`, src: [['Сопротивление системы', `${c.dp} кПа`, 'ОВ']]})}</td></tr>`;
  };
  return `<div class="ph"><div><h1>Расчёт по режимам</h1><p>Нажмите подчёркнутое число — формула, подстановка и источники. Упрощённые формулы до подключения расчётного ядра.</p></div></div>
  <section class="card"><div class="tabs">${Object.entries(REG).map(([k, v]) => `<button class="${k === S.regime ? 'on' : ''}" data-reg="${k}">${v.n}</button>`).join('')}</div>
  <div class="tw"><table><thead><tr><th>Контур</th><th class="r">Q, кВт</th><th class="r">t11/t21, °C</th><th class="r">τ1/τ2, °C</th><th class="r">G втор., т/ч</th><th class="r">G сети, т/ч</th><th class="r">Δtср, °C</th><th class="r">F ТО, м²</th><th class="r">Kv</th><th class="r">H, м</th></tr></thead>
  <tbody>${R.map(row).join('')}</tbody></table></div></section>`;
};
P.docs = () => {
  const g = S.gen, blk = cnt(checks()).e > 0 || g.state !== 'ok';
  const er = S.exportRes;
  return `<div class="ph"><div><h1>Экспорт</h1><p>Схема DXF, спецификация XLSX по ГОСТ 21.110 и протокол проверок — одним действием, из текущих данных.</p></div>
  <button class="btn pri" id="bExport"${blk ? ' disabled' : ''}>Экспорт схемы и спецификации…</button></div>
  ${blk ? `<div class="banner wrn"><b>Экспорт недоступен</b><span>${g.state !== 'ok' ? 'Схема не собрана — см. панель схемы.' : 'Есть ошибки в исходных данных.'}</span></div>` : ''}
  ${er ? `<div class="banner ok"><b>Готово</b><span>Файлы сохранены${er.checks_ok ? ', проверки 7.4 пройдены' : ' — в протоколе есть ошибки'}.</span>${TAURI ? '<button class="btn sm" id="bReveal">Открыть папку</button>' : ''}</div>
  <div class="res"><code>${esc(er.dxf)}</code><code>${esc(er.xlsx)}</code><code>${esc(er.checks)}</code></div>` : ''}
  <section class="card" style="margin-top:16px"><h2>Спецификация <small>${g.state === 'ok' ? `${g.spec.length} поз. · обновляется вместе со схемой` : ''}</small></h2>
  <div class="tw"><table><thead><tr><th class="r">Поз.</th><th>Наименование и техническая характеристика</th><th>Раздел</th><th class="r">Кол.</th><th>Ед.</th></tr></thead><tbody>
  ${g.state === 'ok' ? g.spec.map(r => `<tr><td class="r">${r.pos}</td><td>${esc(r.name)}</td><td class="muted" style="font-size:12.5px">${esc(r.section)}</td><td class="r">${r.qty}</td><td>${esc(r.unit)}</td></tr>`).join('') : '<tr><td colspan="5" class="muted">Нет схемы</td></tr>'}
  </tbody></table></div></section>`;
};

/* ---------- отрисовка ---------- */
function renderChrome() {
  const r = checks(), c = cnt(r), g = S.gen, d = D();
  const bad7 = g.state === 'ok' ? g.checks.filter(x => !x.ok).length : 0;
  const badge = {check: c.e + bad7 ? `<span class="badge b-err">${c.e + bad7}</span>` : c.w ? `<span class="badge b-wrn">${c.w}</span>` : ''};
  let n = 0;
  $('#nav').innerHTML = STEPS.map(([k, t]) => { if (k === 'g') return `<div class="grp">${t}</div>`; n++; return `<a href="#${k}" class="${k === S.step ? 'on' : ''}"><span class="n">${n}</span><span>${t}</span>${badge[k] || ''}</a>`; }).join('');
  const st = {draft: ['draft', 'черновик'], rev: ['rev', 'на проверке'], ok: ['ok', 'утверждена']}[d.status];
  $('#hVer').className = 'chip ' + st[0]; $('#hVer').textContent = `Версия ${d.ver} · ${st[1]}`;
  const fname = S.path ? S.path.split(/[\\/]/).pop() : 'Новый проект';
  $('#hProj').textContent = `${d.project.code || 'без шифра'} · ${d.project.name || ''}`;
  $('#hSub').textContent = fname; $('#hSub').classList.toggle('dirty', S.dirty);
  document.title = `${S.dirty ? '• ' : ''}${fname} — ИТП-Конструктор`;
  const gip = S.role === 'gip';
  $('#bSend').textContent = gip ? (approved() ? `Создать версию ${d.ver + 1}` : 'Утвердить версию') : (d.status === 'rev' ? 'Отправлено ГИПу' : 'На проверку');
  $('#bSend').disabled = gip ? (!approved() && (c.e > 0 || g.state !== 'ok')) : d.status !== 'draft';
  $('#pane').hidden = !S.pane.show || S.step === 'scheme';
  $('#bPane').textContent = S.pane.show ? 'Скрыть схему' : 'Показать схему';
  $('#foot').innerHTML = `<span>Модуль схемы: <b>${g.state === 'ok' ? `готов · ${fmt(g.ms / 1000, 1)} с` : g.state === 'error' ? 'ошибка' : g.state === 'msg' ? 'нет шаблона' : 'запуск'}</b></span><span>Библиотека УГО: <b>ITP_UGO ${esc(S.libVersion || "—")}</b></span><span>Шаблон: <b>${esc(templateId() || '—')}</b></span><span>Файл: <b>${esc(S.path || 'не сохранён')}</b></span>`;
}
function renderPage() {
  const pg = $('#page');
  pg.innerHTML = (approved() ? `<div class="banner ok"><b>Версия ${D().ver} утверждена${D().approvedBy ? ' · ' + esc(D().approvedBy) : ''}</b><span>Данные заблокированы. Изменения — через новую версию.</span></div>` : '') + P[S.step]();
  if (approved()) pg.querySelectorAll('input,select,textarea').forEach(e => { e.disabled = true; });
  bindPage();
  if (S.step === 'scheme') { const fv = $('#fView'); svgInto(fv, S.fullZoom || 1); panZoom(fv, () => S.fullZoom || 1, z => { S.fullZoom = z; svgInto(fv, z); }); }
}
function render() { renderChrome(); renderPage(); }

function setPath(path, val) { const ks = path.split('.'); let o = D(); for (const k of ks.slice(0, -1)) o = o[k]; o[ks.at(-1)] = val; }
const toNum = v => { const x = parseFloat(String(v).replace(',', '.')); return Number.isFinite(x) ? x : null; };
function bindGo(root) { root.querySelectorAll('[data-go]').forEach(b => { b.onclick = () => go(b.dataset.go); }); }
function bindPage() {
  const pg = $('#page');
  pg.querySelectorAll('[data-p]').forEach(e => { e.onchange = () => { const v = toNum(e.value); if (v === null) { e.value = ''; return; } setPath(e.dataset.p, v); touch(); }; });
  pg.querySelectorAll('[data-s]').forEach(e => { e.onchange = () => { setPath(e.dataset.s, e.value); touch(); }; });
  pg.querySelectorAll('[data-b]').forEach(e => { e.onchange = () => { setPath(e.dataset.b, !!e.value); touch(); }; });
  pg.querySelectorAll('[data-pp]').forEach(e => { e.onchange = () => { const [k, i] = e.dataset.pp.split('.'), v = toNum(e.value); if (v !== null) { D().tu[k][+i] = v / PK[punit]; touch(); } }; });
  pg.querySelectorAll('[data-pq]').forEach(e => { e.onchange = () => { const v = toNum(e.value); if (v !== null) { D().tu[e.dataset.pq] = v / PK[punit]; touch(); } }; });
  pg.querySelectorAll('[data-tb]').forEach(e => { e.onchange = () => { const [i, j] = e.dataset.tb.split('.'), v = toNum(e.value); if (v !== null) { D().tu.table[+i][+j] = v; touch(); } }; });
  pg.querySelectorAll('[data-c]').forEach(e => { e.onchange = () => { const [i, k] = e.dataset.c.split('.'), c = D().circuits[+i]; if (typeof c[k] === 'number') { const v = toNum(e.value); if (v === null) { e.value = c[k]; return; } c[k] = v; } else c[k] = e.value; touch(); }; });
  pg.querySelectorAll('[data-del]').forEach(e => { e.onclick = () => { D().circuits.splice(+e.dataset.del, 1); touch(true); }; });
  const add = $('#addC'); if (add) add.onclick = () => {
    const ids = new Set(D().circuits.map(c => c.id)); let k = 1; while (ids.has('C' + k)) k++;
    D().circuits.push({id: 'C' + k, type: 'Вентиляция', name: 'Вентиляция', pipes: `Т1${k}/Т2${k}`, q: 100, t1: 80, t2: 60, conn: 'авто', dp: 20, h: 10, v: 500, pa: .6, hx: '1×100 %', pump: '1 раб. + 1 рез.'});
    touch(true);
  };
  const pu = $('#punit'); if (pu) pu.onchange = e => { punit = e.target.value; renderPage(); };
  pg.querySelectorAll('[data-tr]').forEach(b => { b.onclick = () => openTrace(b.dataset.tr); });
  pg.querySelectorAll('[data-reg]').forEach(b => { b.onclick = () => { S.regime = b.dataset.reg; $('#drawer').classList.remove('open'); renderPage(); }; });
  pg.querySelectorAll('[data-ov]').forEach(b => { b.onclick = () => { S.editDec = b.dataset.ov; renderPage(); }; });
  pg.querySelectorAll('[data-ovx]').forEach(b => { b.onclick = () => { S.editDec = null; renderPage(); }; });
  pg.querySelectorAll('[data-ovr]').forEach(b => { b.onclick = () => { delete D().dec[b.dataset.ovr]; S.editDec = null; touch(true); }; });
  pg.querySelectorAll('[data-ovs]').forEach(b => { b.onclick = () => {
    const c = $('#ovC').value.trim();
    if (!c) { $('#ovC').placeholder = 'Без комментария переопределение не сохраняется'; $('#ovC').style.borderColor = 'var(--err)'; $('#ovC').focus(); return; }
    D().dec[b.dataset.ovs] = {v: $('#ovV').value, c, at: new Date().toLocaleString('ru-RU')}; S.editDec = null; touch(true);
  }; });
  pg.querySelectorAll('[data-win]').forEach(b => { b.onclick = openSchemeWindow; });
  pg.querySelectorAll('[data-fz]').forEach(b => { b.onclick = () => { S.fullZoom = SchemeView.step(S.fullZoom || 1, +b.dataset.fz); svgInto($('#fView'), S.fullZoom); }; });
  const ex = $('#bExport'); if (ex) ex.onclick = doExport;
  const rv = $('#bReveal'); if (rv) rv.onclick = () => TAURI.opener.revealItemInDir(S.exportRes.dxf).catch(e => toast(String(e)));
  bindGo(pg);
}

/* ---------- файл проекта ---------- */
function toast(msg, ms = 3200) { const t = $('#toast'); t.textContent = msg; t.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, ms); }
const FILTER = [{name: 'Проект ИТП-Конструктора', extensions: ['itp']}];
async function confirmDiscard() {
  if (!S.dirty) return true;
  const msg = 'В проекте есть несохранённые изменения. Продолжить без сохранения?';
  return TAURI ? await TAURI.dialog.ask(msg, {title: 'ИТП-Конструктор', kind: 'warning', okLabel: 'Продолжить', cancelLabel: 'Отмена'}) : true;
}
async function saveProject(as = false) {
  let path = S.path;
  if (!path || as) {
    if (!TAURI) { toast('Сохранение файла работает в установленной программе'); return false; }
    path = await TAURI.dialog.save({defaultPath: `${(D().project.code || 'Проект').replace(/[\\/:*?"<>|]/g, '_')}.itp`, filters: FILTER});
    if (!path) return false;
  }
  try { await call('save', {path, project: D()}); S.path = path; S.dirty = false; renderChrome(); toast('Сохранено'); return true; }
  catch (e) { toast('Не удалось сохранить: ' + e.message, 6000); return false; }
}
async function openProject() {
  if (!TAURI) { toast('Открытие файла работает в установленной программе'); return; }
  if (!await confirmDiscard()) return;
  const path = await TAURI.dialog.open({multiple: false, filters: FILTER});
  if (!path) return;
  try { const r = await call('open', {path}); S.d = Object.assign(EXAMPLE(), r.project); S.path = path; S.dirty = false; S.exportRes = null; go('object'); scheduleGen(0); }
  catch (e) { toast(e.message, 6000); }
}
async function newProject() {
  if (!await confirmDiscard()) return;
  S.d = EXAMPLE(); S.d.project.code = ''; S.d.project.name = 'Новый объект'; S.d.circuits = S.d.circuits.slice(0, 1);
  S.path = null; S.dirty = false; S.exportRes = null; go('object'); scheduleGen(0);
}
async function doExport() {
  let path;
  const base = `${(D().project.code || 'Схема ИТП').replace(/[\\/:*?"<>|]/g, '_')} схема`;
  if (TAURI) {
    const dir = S.path ? S.path.replace(/[\\/][^\\/]*$/, '') : undefined;
    path = await TAURI.dialog.save({defaultPath: dir ? `${dir}\\${base}.dxf` : `${base}.dxf`, filters: [{name: 'Чертёж DXF', extensions: ['dxf']}]});
    if (!path) return;
  } else path = `out/${base}.dxf`;
  try { S.exportRes = await call('export', {model: toModel(), path}); renderPage(); toast('Экспорт выполнен'); }
  catch (e) { toast('Экспорт не выполнен: ' + e.message, 6000); }
}

/* ---------- навигация и окно ---------- */
function go(step) {
  if (!P[step]) step = 'object';
  S.step = step; S.editDec = null; $('#drawer').classList.remove('open');
  render(); $('main').scrollTop = 0;
  if (location.hash !== '#' + step) history.replaceState(null, '', '#' + step);
}
window.addEventListener('hashchange', () => go(location.hash.slice(1)));
window.addEventListener('resize', () => drawPane());
$('#dX').onclick = () => { $('#drawer').classList.remove('open'); };
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') $('#dX').click();
  if (e.ctrlKey && !e.altKey) {
    const k = e.key.toLowerCase();
    if (k === 's' || k === 'ы') { e.preventDefault(); saveProject(e.shiftKey); }
    if (k === 'o' || k === 'щ') { e.preventDefault(); openProject(); }
    if (k === 'n' || k === 'т') { e.preventDefault(); newProject(); }
    if (e.shiftKey && (k === 'w' || k === 'ц')) { e.preventDefault(); openSchemeWindow(); }
  }
});
$('#bNew').onclick = newProject; $('#bOpen').onclick = openProject; $('#bSave').onclick = () => saveProject(false);
$('#bPane').onclick = () => { S.pane.show = !S.pane.show; renderChrome(); drawPane(); };
$('#bWin').onclick = openSchemeWindow;
$('#role').onchange = e => { S.role = e.target.value; renderChrome(); };
$('#bSend').onclick = () => {
  const d = D();
  if (S.role !== 'gip') d.status = 'rev';
  else if (!approved()) { d.status = 'ok'; d.approvedBy = `ГИП, ${new Date().toLocaleDateString('ru-RU')}`; }
  else { d.status = 'draft'; d.ver++; d.approvedBy = ''; }
  S.dirty = true; render();
};
document.querySelectorAll('[data-zoom]').forEach(b => { b.onclick = () => { S.pane.zoom = SchemeView.step(S.pane.zoom, +b.dataset.zoom); svgInto($('#pView'), S.pane.zoom); }; });
panZoom($('#pView'), () => S.pane.zoom, z => { S.pane.zoom = z; svgInto($('#pView'), z); });
{ // высота панели схемы: потянуть за верхний край, запоминается на этом компьютере
  const grip = $('#grip'), pane = $('#pane');
  try { const v = localStorage.getItem('itp.paneH'); if (v) pane.style.setProperty('--ph', v); } catch { /* без памяти */ }
  grip.onpointerdown = e => {
    grip.setPointerCapture(e.pointerId); grip.classList.add('on');
    const bottom = pane.getBoundingClientRect().bottom;
    grip.onpointermove = m => { pane.style.setProperty('--ph', Math.min(window.innerHeight * 0.78, Math.max(180, bottom - m.clientY)) + 'px'); };
    grip.onpointerup = () => { grip.onpointermove = null; grip.classList.remove('on'); try { localStorage.setItem('itp.paneH', pane.style.getPropertyValue('--ph')); } catch { /* */ } drawPane(); };
  };
}
if (TAURI?.window?.getCurrentWindow) {
  const w = TAURI.window.getCurrentWindow();
  w.onCloseRequested(async ev => {
    if (S.dirty && !await confirmDiscard()) { ev.preventDefault(); return; }
    const sw = await TAURI.webviewWindow.WebviewWindow.getByLabel('scheme');   // окно схемы без главного не нужно
    if (sw) await sw.destroy();
  });
}

async function boot() {
  go(location.hash.slice(1) || 'object');
  for (let i = 0; i < 40; i++) {   // первый запуск модуля схемы из установленной программы — несколько секунд
    try { S.libVersion = (await call('ping')).library; break; } catch (e) { if (i === 39) { Object.assign(S.gen, {state: 'error', msg: 'Модуль схемы не запустился|' + e.message}); drawPane(); return; } await new Promise(r => setTimeout(r, 500)); }
  }
  runGen();
}
boot();
}
