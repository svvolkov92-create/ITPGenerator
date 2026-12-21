/* ИТП-Конструктор — интерфейс настольной программы.
   Схема живая: после каждой правки данных модуль схемы (Python) собирает её заново, ≈0,5 с, и считает
   параметры каждого элемента (предварительный расчёт, источник и формула у каждого значения). */
'use strict';
{
const $ = s => document.querySelector(s);
const esc = SchemeView.esc;
const fmt = (x, d = 1) => Number.isFinite(x) ? x.toLocaleString('ru-RU', {minimumFractionDigits: d, maximumFractionDigits: d}) : '—';
const CP = 4.19;
const TAURI = window.__TAURI__;
const STATUS = SchemeView.STATUS, chip = SchemeView.srcChip;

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
/* вторая зона ГВС: повысительные насосы ХВС — в составе ИТП (подбираются) или в насосной водоснабжения (давление и расход — ИД) */
const Z2 = () => ({name: 'ГВС, 2-я зона', qmax: 180, qavg: 70, circ: 14, hreq: 62, pipes: 'Т3.2/Т4.2/В1.2', booster: 'itp',
  bstPump: '1 раб. + 1 рез.', circPump: '1 раб. + 1 рез.', extP: 0.7, extG: 3.5});
const CFG = () => ({k: 5000, z: 10, dmin: 5, auth: 0.5, pmarg: 10, dpHx: 20, dpItp: 15, tol: 5, v: 1.2, dpValve: 25, tGvsRet: 30});
const EXAMPLE = () => ({
  ver: 1, status: 'draft', approvedBy: '',
  project: {code: '00.00.00-ИТП', name: 'Жилой дом со встроенными помещениями', addr: 'г. Хабаровск', city: 'Хабаровск', tout: -29, stage: 'Р', customer: '', tso: 'АО «ДГК»', tuNo: 'ТУ-1234 от 02.12.2026'},
  tu: {p1: [.70, .65, .75], p2: [.35, .30, .40], pst: .45, tau1: 130, tau2: 70, cut: 110, brk: 70, brkT: 8,
    table: [[-29, 110, 59], [0, 82, 46], [8, 70, 41]], sumTau1: 70, sumP1: .60, sumP2: .40,
    reqHeat: 'independent', reqGvs: '', qHeat: 610, qGvs: 380, meter: 'электромагнитные, класс 1', rdd: true},
  circuits: [
    {id: 'C1', type: 'Отопление', name: 'Отопление жилой части', pipes: 'Т11/Т21', q: 450, t1: 80, t2: 60, conn: 'авто', dp: 25, h: 48, v: 4500, pa: 1.0, hx: '2×100 %', pump: '1 раб. + 1 рез.'},
    {id: 'C2', type: 'Отопление', name: 'Отопление встроенных помещений', pipes: 'Т12/Т22', q: 120, t1: 80, t2: 60, conn: 'авто', dp: 20, h: 6, v: 900, pa: 0.6, hx: '1×100 %', pump: '1 раб. + 1 рез.'}],
  gvs: {qmax: 380, qavg: 140, th: 60, tcw: 5, tcs: 15, circ: 30, inclCirc: '1', hcw: 35, hcwMax: 45, hreq: 28, zones: 1, dis: '1', circPump: '1 раб. + 1 рез.',
    z2: Z2()},
  cfg: CFG(),
  dec: {},
  equipmentDefaults: {ITP_KRAN_SHAR: {PN: '16'}, ITP_ZADVIZHKA: {PN: '16'}, ITP_FILTR: {PN: '16'}, ITP_GRYAZEVIK: {PN: '16'},
    ITP_KLAPAN_OBR: {PN: '16'}, ITP_VSTAVKA: {PN: '16'}, ITP_KLAPAN_REG_M: {PN: '16'}, ITP_KLAPAN_EM: {PN: '16'}},
  equipment: {},
  sheet: {format: 'авто', org: 'ООО ПМ «Тандем»', dev: '', chk: '', nk: '', gip: ''}
});
const FORMATS = ['авто', 'А3', 'А2', 'А1', 'А0', 'А3×3', 'А3×4', 'А2×3', 'А2×4', 'А1×3'];
/* у каждого шага свой режим окна по умолчанию; выбор инженера запоминается для шага */
const MODE_DEF = {object: 'split', circuits: 'split', gvs: 'split', check: 'data', scheme: 'split', calc: 'split', docs: 'data'};

const S = {
  d: EXAMPLE(), step: 'object', role: 'eng', regime: 'P1', path: null, dirty: false, editDec: null,
  mode: 'split', modeBy: {}, zoom: 1, circuit: null, specTab: 'spec', specFilter: 'all',
  gen: {state: 'start', svg: '', msg: '', ms: 0, at: 0, checks: [], checksOk: true, spec: [], template: '', warnings: [], questionnaires: 0},
  exportRes: null, olRes: null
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
  const d = D(), sumQ = d.circuits.reduce((a, c) => a + c.q, 0) || 1, rho = gvsQ() / sumQ;
  const gvsAuto = d.tu.reqGvs ? (d.tu.reqGvs === 'M21' ? 'Двухступенчатая смешанная (M21)' : 'Одноступенчатая (M20)')
    : (rho >= .2 && rho <= 1 ? 'Двухступенчатая смешанная (M21)' : 'Одноступенчатая (M20)');
  return [
    {k: 'scheme.heating', r: 'R-TU-01', n: 'Схема присоединения отопления', cond: `tu.required_scheme.heating = «${d.tu.reqHeat === 'independent' ? 'независимая' : d.tu.reqHeat === 'dependent' ? 'зависимая' : 'не задана'}»`,
      res: d.tu.reqHeat === 'dependent' ? 'Зависимая (M11)' : 'Независимая (M10) для всех контуров', b: d.tu.reqHeat ? 'Требование ТУ' : 'Правило норм, пункт — указывает заказчик', src: d.tu.reqHeat ? 'tu' : 'ref', opts: ['Независимая (M10) для всех контуров', 'Зависимая (M11)']},
    {k: 'scheme.gvs', r: d.tu.reqGvs ? 'R-TU-02' : 'R-GVS-01', n: 'Схема ГВС', cond: d.tu.reqGvs ? 'Схема ГВС задана в ТУ' : `ρ = Qгвс.макс / Qот = ${fmt(gvsQ(), 0)} / ${fmt(sumQ, 0)} = ${fmt(rho, 2)}; рекомендуемый диапазон M21: 0,20…1,00`,
      res: gvsAuto, b: d.tu.reqGvs ? 'Требование ТУ' : 'СП 41-101-95 (справочно), пункт — указывает заказчик', src: d.tu.reqGvs ? 'tu' : 'calc', opts: ['Двухступенчатая смешанная (M21)', 'Одноступенчатая (M20)']},
    {k: 'redund', r: 'R-RES-01', n: 'Резервирование по настройкам контуров', cond: d.circuits.map(c => `${c.id}: ТО ${c.hx}, насосы ${c.pump}`).join('; '), res: 'По настройкам контуров', b: 'Настройки контура', src: 'in', opts: null}];
}
const decided = k => { const x = decisions().find(z => z.k === k); return D().dec[k]?.v || x.res; };
function templateId() {
  if (decided('scheme.heating').includes('M11') || D().circuits.some(c => c.conn === 'зависимое')) return null;
  return decided('scheme.gvs').includes('M21') ? 'IND_GVS2M' : 'IND_GVS1';
}
function toModel() {
  const d = D(), cf = d.cfg;
  return {
    project: {code: d.project.code || 'без шифра', object: d.project.name || 'объект', city: d.project.city, stage: d.project.stage, address: d.project.addr,
      organization: d.sheet.org || '', signatures: {'Разраб.': d.sheet.dev, 'Пров.': d.sheet.chk, 'Н.контр.': d.sheet.nk, 'ГИП': d.sheet.gip}},
    version: `версия ${d.ver}`,
    tech_conditions: {network_curve: {t_out_design: d.project.tout, tau1: d.tu.tau1, tau2: d.tu.tau2, cutoff: d.tu.cut, break_point: d.tu.brk, break_t_out: d.tu.brkT, table: d.tu.table},
      required_scheme: {heating: d.tu.reqHeat || null, gvs: d.tu.reqGvs || null}, rdd: !!d.tu.rdd, p1: d.tu.p1[0], p2: d.tu.p2[0], pst: d.tu.pst,
      p1_min: d.tu.p1[1], p1_max: d.tu.p1[2], p2_min: d.tu.p2[1], p2_max: d.tu.p2[2]},
    circuits: d.circuits.map(c => ({id: c.id, type: MAP.type[c.type], name: c.name, pipes: String(c.pipes).split('/').map(s => s.trim()),
      q_kw: c.q, t_supply: c.t1, t_return: c.t2, connection: MAP.conn[c.conn], hx_redundancy: MAP.hx[c.hx], pump_redundancy: MAP.pump[c.pump],
      dp_system_kpa: c.dp, h_top_m: c.h, volume_l: c.v, p_allow_mpa: c.pa || null})),
    gvs: {q_max_kw: d.gvs.qmax, q_avg_kw: d.gvs.qavg, t_hot: d.gvs.th, t_cold_winter: d.gvs.tcw, t_cold_summer: d.gvs.tcs, circ_pump_redundancy: MAP.pump[d.gvs.circPump],
      q_circ_kw: d.gvs.circ, q_includes_circ: !!d.gvs.inclCirc, h_cold_m: d.gvs.hcw, h_cold_max_m: d.gvs.hcwMax || null, h_required_m: d.gvs.hreq,
      zone2: d.gvs.zones === 2 ? zone2Model(d.gvs.z2) : null},
    scheme: {template: templateId(), sheet_format: d.sheet.format === 'авто' ? 'auto' : d.sheet.format},
    calc: {v_max: cf.v, dp_valve_kpa: cf.dpValve, dp_hx_kpa: cf.dpHx, dp_itp_kpa: cf.dpItp, auth_min: cf.auth, hx_k: cf.k, hx_reserve_pct: cf.z,
      dt_min: cf.dmin, pump_margin_pct: cf.pmarg, t_gvs_return: cf.tGvsRet},
    equipment_defaults: d.equipmentDefaults, equipment: d.equipment, results: {}
  };
}

function zone2Model(z) {
  const [hot, circ, cold] = String(z.pipes).split('/').map(x => x.trim());
  return {name: z.name, q_max_kw: z.qmax, q_avg_kw: z.qavg, q_circ_kw: z.circ, h_required_m: z.hreq, pipes: {hot, circ, cold},
    circ_pump_redundancy: MAP.pump[z.circPump], booster: z.booster, booster_redundancy: MAP.pump[z.bstPump],
    ext_p_mpa: z.booster === 'external' ? z.extP : null, ext_g_m3h: z.booster === 'external' ? z.extG : null};
}
const gvsQ = () => D().gvs.qmax + (D().gvs.zones === 2 ? D().gvs.z2.qmax : 0);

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
      spec: r.spec, template: r.template, warnings: r.warnings, counts: r.counts, pick: r.pick, format: r.format, questionnaires: r.questionnaires, calcWarnings: r.calc_warnings || []});
  } catch (e) {
    Object.assign(S.gen, {state: 'error', msg: (e.kind === 'layout' ? 'Схема не укладывается в шаблон|' : e.kind === 'model' ? 'Не хватает данных для схемы|' : 'Ошибка модуля схемы|') + e.message});
  }
  genBusy = false;
  drawPane();
  renderChrome();
  if (['check', 'docs', 'scheme'].includes(S.step) || (S.step === 'gvs' && !$('#page').contains(document.activeElement))) renderPage();
  if (genAgain) { genAgain = false; runGen(); }
}
function setPaneState(st) {
  pushScheme({kind: 'status', status: st});
  const el = $('#pSt');
  el.className = 'st ' + ({busy: 'busy', stale: 'stale', error: 'err'}[st] || '');
  el.lastChild.textContent = {busy: 'собирается…', stale: 'изменения…', error: 'ошибка'}[st] || el.lastChild.textContent;
}
const genStatusText = g => g.state === 'ok' ? `обновлена · ${fmt(g.ms / 1000, 1)} с` : g.state === 'error' ? 'ошибка' : g.state === 'msg' ? 'нет шаблона' : 'запуск…';
const view = $('#pView');
view._onPick = sel => {
  const m = sel?.type === 'el' ? sel.e.module : null;
  if (m && D().circuits.some(c => c.id === m) && S.circuit !== m) { S.circuit = m; markCircuitRow(); }
  renderCard();
};
view._after = () => overlays();
function overlays() {
  const list = [];
  const c = D().circuits.find(x => x.id === S.circuit);
  if (c && ['circuits', 'calc'].includes(S.step) && S.gen.pick) {
    const els = S.gen.pick.elements.filter(e => e.module === c.id);
    if (els.length) list.push({rect: SchemeView.boxOf(els), cls: 'pk-mod', label: `${c.id} · ${c.name}`});
  }
  SchemeView.overlays(view, list);
}
const paneShown = () => !schemeWin && S.mode !== 'data';
function drawPane() {
  const g = S.gen;
  const el = $('#pSt');
  el.className = 'st ' + (g.state === 'error' ? 'err' : g.state === 'msg' ? 'stale' : '');
  el.lastChild.textContent = genStatusText(g);
  pushScheme();
  if (paneShown()) SchemeView.draw(view, g, S.zoom);
  renderCard();
  const bad = g.checks.filter(c => !c.ok).length;
  $('#pFoot').innerHTML = g.state === 'ok'
    ? `<span>Шаблон <b style="color:var(--ink)">${esc(g.template)}</b></span><span>Формат ${esc(g.format || '—')}</span><span>Элементов ${g.counts?.elements ?? '—'} · позиций ${g.counts?.positions ?? '—'}</span>
       <span>Проверки 7.4: <a data-go="check">${bad ? `ошибок ${bad}` : 'пройдены'}</a></span>${g.questionnaires ? `<span>Нет данных подбора: <a data-go="docs">${g.questionnaires} поз.</a></span>` : ''}`
    : '';
}
function renderCard() {
  const el = $('#card'), sel = view._sel;
  if (!sel) {
    el.innerHTML = `<div class="empty"><b>Параметры элемента</b><br>Щёлкните элемент на схеме — здесь появятся его расчётные и подобранные параметры с источниками. Расчётные подсвечены; наведите на значение — формула.<br><br>
      <span class="legend">${['calc', 'pre', 'tu', 'cfg', 'pick', 'none'].map(chip).join('')}</span></div>`;
    return;
  }
  const spec = sel.type === 'el' && sel.e.pos ? S.gen.spec.find(r => String(r.pos) === sel.e.pos) : null;
  el.innerHTML = SchemeView.cardHtml(sel, spec, true);
  el.querySelector('[data-pk-x]').onclick = () => { view._sel = null; renderCard(); overlays(); };
}
function focusModule(id) {
  const els = S.gen.pick?.elements.filter(e => e.module === id) || [];
  if (!els.length || !paneShown()) return;
  SchemeView.focus(view, SchemeView.boxOf(els), () => S.zoom, setZoom);
}

/* ---------- схема в отдельном окне ----------
   Окно схемы только показывает: SVG собирает главное окно и пересылает после каждой сборки.
   В программе — события Tauri, в режиме разработки (браузер) — BroadcastChannel. */
const schemeCh = TAURI?.event ? null : new BroadcastChannel('itp-scheme');
let schemeWin = false;
function schemePayload() {
  const g = S.gen, d = D();
  return {kind: 'gen', gen: {state: g.state, svg: g.svg, msg: g.msg, at: g.at, pick: g.pick, spec: g.spec}, statusText: genStatusText(g),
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
  if (!schemeWin) { schemeWin = true; renderChrome(); }
  pushScheme();
}
function schemeClosed() {
  if (!schemeWin) return;
  schemeWin = false; renderChrome(); requestAnimationFrame(drawPane);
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

/* ---------- расчёт (упрощённые формулы, до расчётного ядра; те же, что у модуля схемы) ---------- */
const KVS = [0.4, 0.63, 1, 1.6, 2.5, 4, 6.3, 10, 16, 25, 40, 63, 100, 160, 250];
const DNS = [15, 20, 25, 32, 40, 50, 65, 80, 100, 125, 150, 200, 250, 300, 350, 400];
/* внутренний диаметр стальных труб, мм: до DN 40 — ГОСТ 3262, далее — ГОСТ 10704 (как в модуле схемы) */
const PIPE_ID = {15: 15.7, 20: 21.2, 25: 27.1, 32: 35.9, 40: 41, 50: 50, 65: 69, 80: 82, 100: 100, 125: 125, 150: 150, 200: 207, 250: 259, 300: 309, 350: 359, 400: 408};
const rho = t => 1000 - 0.0178 * Math.abs(t - 4) ** 1.7;          // плотность воды, кг/м³
const m3h = (g, t) => g * 1000 / rho(t);                          // т/ч → м³/ч
const flow = (q, dt) => q > 0 && dt > 0 ? 3.6 * q / (CP * dt) : NaN;
const dnFor = (g, t = 60) => { if (!Number.isFinite(g)) return NaN; const d = Math.sqrt(4 * m3h(g, t) / 3600 / (Math.PI * D().cfg.v)) * 1000; return DNS.find(x => PIPE_ID[x] >= d) || DNS.at(-1); };
const vel = (g, dn, t = 60) => m3h(g, t) / 3600 / (Math.PI * (PIPE_ID[dn] / 1000) ** 2 / 4);
function hyd(c) { const g = flow(c.q, c.t1 - c.t2), dn = dnFor(g, c.t1); return {g, dn, v: vel(g, dn, c.t1)}; }
function netAt(tn) {
  const T = D().tu.table.slice().sort((a, b) => a[0] - b[0]);
  if (tn <= T[0][0]) return {t1: T[0][1], t2: T[0][2]};
  for (let i = 1; i < T.length; i++) { const [a, b] = [T[i - 1], T[i]]; if (tn <= b[0]) { const k = (tn - a[0]) / (b[0] - a[0]); return {t1: a[1] + k * (b[1] - a[1]), t2: a[2] + k * (b[2] - a[2])}; } }
  return {t1: T.at(-1)[1], t2: T.at(-1)[2]};
}
const REG = {P1: {n: 'Р1 · зимний расчётный', tn: () => D().project.tout}, P2: {n: 'Р2 · точка излома', tn: () => D().tu.brkT}, P3: {n: 'Р3 · летний', tn: () => null}};
const lmtd = (a, b) => a <= 0 || b <= 0 ? NaN : Math.abs(a - b) < 1e-6 ? a : (a - b) / Math.log(a / b);
/** Kvs подбирается в Р1: наибольший из ряда, при котором потери не меньше заданных и авторитет не ниже
    минимального. В других режимах — тот же клапан: потери и авторитет при этом Kvs. */
function valve(Q1) {
  const cf = D().cfg, rest = cf.dpHx + cf.dpItp, dpReq = Math.max(cf.dpValve, cf.auth / (1 - cf.auth) * rest);
  const kvMax = Q1 / Math.sqrt(dpReq / 100), Kvs = [...KVS].reverse().find(k => k <= kvMax + 1e-9) || KVS[0];
  return {dpReq, kvMax, Kvs};
}
function regime(c, tn, net) {   // контур в режиме: график контура по формуле Соколова, ТО — противоток
  const d = D(), cf = d.cfg, tv = 20;
  const qb = (tv - tn) / (tv - d.project.tout), dtp = (c.t1 + c.t2) / 2 - tv, th = c.t1 - c.t2;
  const s1 = tv + dtp * qb ** 0.8 + 0.5 * th * qb, s2 = tv + dtp * qb ** 0.8 - 0.5 * th * qb;
  const Q = c.q * qb, tau2 = s2 + cf.dmin, G2 = Q * 3.6 / (CP * (s1 - s2)), G1 = Q * 3.6 / (CP * (net.t1 - tau2));
  const db = net.t1 - s1, dm = tau2 - s2, L = lmtd(db, dm), n = c.hx.startsWith('2×50') ? 2 : 1, Qu = Q / n;
  return {qb, Q, s1, s2, tau1: net.t1, tau2, G1, G2, db, dm, L, Qu, F: Qu * 1000 / (cf.k * L) * (1 + cf.z / 100), tn, tbl2: net.t2, dtp, th};
}
function calc(rk) {
  const d = D(), cf = d.cfg, out = [];
  for (const c of d.circuits) {
    if (rk === 'P3') { out.push({c, off: true}); continue; }
    const p1 = regime(c, d.project.tout, netAt(d.project.tout)), r = rk === 'P1' ? p1 : regime(c, REG[rk].tn(), netAt(REG[rk].tn()));
    const vv = valve(m3h(p1.G1, p1.tau1)), Q1 = m3h(r.G1, r.tau1), dpv = 100 * (Q1 / vv.Kvs) ** 2;
    const H = (c.dp + cf.dpHx + cf.dpItp) / 9.81 * (1 + cf.pmarg / 100);
    out.push({c, ...r, H, ...vv, Q1, dpv, a: dpv / (dpv + cf.dpHx + cf.dpItp), retBad: Number.isFinite(r.tbl2) && r.tau2 > r.tbl2 + 0.5});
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
   <ul class="srcl">${t.src.map(([n, v, s]) => `<li><span>${esc(n)}</span><b>${esc(v)}</b>${{'ТУ': chip('tu'), 'настройка': chip('cfg'), 'расчёт': chip('calc'), 'допущение': chip('pre')}[s] || `<span class="muted">${esc(s)}</span>`}</li>`).join('')}</ul>
   <p class="muted" style="font-size:12.5px;margin-top:14px">Свойства воды — константа c = 4,19 кДж/(кг·К) до подключения расчётного ядра (IAPWS-IF97).</p>`;
  $('#drawer').classList.add('open');
}

/* ---------- проверки ---------- */
function checks() {
  const d = D(), t = d.tu, r = [], sumQ = d.circuits.reduce((a, c) => a + c.q, 0), dq = t.qHeat ? Math.abs(sumQ - t.qHeat) / t.qHeat * 100 : 0, n1 = netAt(d.project.tout);
  const miss = [!d.project.code && 'шифр', !d.circuits.length && 'контуры', d.circuits.some(c => String(c.pipes).split('/').length !== 2) && 'обозначения труб контура (вида Т11/Т21)'].filter(Boolean);
  r.push([miss.length ? 'e' : 'o', 'Обязательные поля заполнены', miss.length ? 'Не заполнено: ' + miss.join(', ') + '.' : 'Все разделы исходных данных заполнены.', miss.length ? 'object' : '']);
  r.push([t.p1[1] > t.p2[2] ? 'o' : 'e', 'Давление в подающем больше, чем в обратном, во всех режимах', `Мин. P1 = ${fmt(t.p1[1], 2)} МПа, макс. P2 = ${fmt(t.p2[2], 2)} МПа; лето ${fmt(t.sumP1, 2)} / ${fmt(t.sumP2, 2)} МПа.`, t.p1[1] > t.p2[2] ? '' : 'object']);
  for (const c of d.circuits) { const ok = c.t1 <= n1.t1 - d.cfg.dmin; r.push([ok ? 'o' : 'e', `${c.name}: температура подачи достижима`, `t11 = ${c.t1} °C, τ1 − δmin = ${fmt(n1.t1 - d.cfg.dmin, 0)} °C (Р1, с учётом срезки).`, ok ? '' : 'circuits']); }
  r.push([dq > d.cfg.tol ? 'w' : 'o', 'Сумма нагрузок контуров совпадает с нагрузкой по ТУ', `Контуры ${fmt(sumQ, 0)} кВт, по ТУ ${fmt(t.qHeat, 0)} кВт — расхождение ${fmt(dq, 1)} % при допуске ${d.cfg.tol} %.`, dq > d.cfg.tol ? 'circuits' : '']);
  const dqg = t.qGvs ? Math.abs(gvsQ() - t.qGvs) / t.qGvs * 100 : 0;
  r.push([dqg > d.cfg.tol ? 'w' : 'o', 'Нагрузка ГВС совпадает с ТУ', `Зоны ГВС ${fmt(gvsQ(), 0)} кВт, по ТУ ${fmt(t.qGvs, 0)} кВт — расхождение ${fmt(dqg, 1)} %.`, dqg > d.cfg.tol ? 'gvs' : '']);
  const gv = d.gvs.th + d.cfg.dmin;
  r.push([t.brk >= gv && t.sumTau1 >= gv ? 'o' : 'w', 'Температура сети в точке излома и летом достаточна для ГВС', `τ1 излом ${t.brk} °C, лето ${t.sumTau1} °C при требуемых ${gv} °C.`, '']);
  return r;
}
/** Замечания расчёта по элементам схемы (авторитет клапана, шкала прибора …) и позиции без данных подбора. */
function calcNotes() {
  const g = S.gen, out = [];
  if (g.state !== 'ok' || !g.pick) return out;
  const seen = new Set();
  for (const e of g.pick.elements) for (const w of e.calc?.warnings || []) {
    const k = `${e.kontur}|${w}`; if (seen.has(k)) continue; seen.add(k);
    out.push(['w', `${e.kontur || e.title}: ${e.title.toLowerCase()}${e.pos ? ', поз. ' + e.pos : ''}`, w, 'calc']);
  }
  for (const w of g.calcWarnings || []) if (!out.some(x => x[2] === w)) {
    const [head, ...rest] = w.split(': ');
    out.push(['w', head, rest.join(': ') || w, /^ГВС|зон/.test(w) ? 'gvs' : /^Контур/.test(w) ? 'circuits' : 'calc']);
  }
  if (g.questionnaires) out.push(['n', `Нет данных подбора: ${g.questionnaires} поз.`, 'Теплообменники, учёт, автоматика и позиции без расчётных данных — по опросным листам производителям (шаг «Экспорт»).', 'docs']);
  return out;
}
const cnt = r => ({e: r.filter(x => x[0] === 'e').length, w: r.filter(x => x[0] === 'w').length});

/* ---------- изменение данных ---------- */
function touch(redraw = false) {
  if (approved()) return;
  S.dirty = true; S.exportRes = null; S.olRes = null;
  scheduleGen();
  if (redraw) renderPage();
  renderChrome();
}
const PK = {'МПа': 1, 'кгс/см²': 10.197, 'м вод. ст.': 101.97};
let punit = 'МПа';
const pv = v => fmt(v * PK[punit], punit === 'МПа' ? 2 : 1);
const fld = (lbl, inner, src = 'in', hint = '') => `<div class="f"><label>${lbl}${hint ? `<small>${hint}</small>` : ''}</label><div class="vin">${inner}</div>${chip(src)}</div>`;
const num = (path, v, u = '') => `<input inputmode="decimal" data-p="${path}" value="${esc(v)}" aria-label="${esc(path)}"><span class="u">${u}</span>`;
const txt = (path, v) => `<input class="t" data-s="${path}" value="${esc(v)}">`;
const p3 = k => `<div class="triple">${D().tu[k].map((v, i) => `<input inputmode="decimal" data-pp="${k}.${i}" value="${pv(v)}" aria-label="${k} ${['расч.', 'мин.', 'макс.'][i]}">`).join('')}</div><span class="u">${esc(punit)}</span>`;
const opts = (list, cur) => list.map(o => `<option${o === cur ? ' selected' : ''}>${esc(o)}</option>`).join('');
const calcOut = (v, u) => `<span class="calcv">${v}</span><span class="u">${u}</span>`;
const legend = `<span class="legend">${['calc', 'pre', 'tu', 'ref', 'cfg', 'pick'].map(chip).join('')}</span>`;

/* ---------- страницы ---------- */
const P = {};
P.object = () => {
  const p = D().project, t = D().tu, sh = D().sheet;
  return `<div class="ph"><div><h1>Объект и технические условия</h1><p>Метка стоит только у значений не из ручного ввода: ${legend}</p></div>
  <div class="vin" style="width:auto"><span class="muted nw">Давление в</span><select class="inp" id="punit" style="width:auto">${opts(Object.keys(PK), punit)}</select></div></div>
  <div class="grid2">
  <section class="card"><h2>Объект</h2><div class="cb">
  ${fld('Шифр', txt('project.code', p.code))}
  ${fld('Наименование', txt('project.name', p.name))}
  ${fld('Адрес', txt('project.addr', p.addr))}
  ${fld('Город', `<select data-s="project.city">${opts(['Хабаровск', 'Владивосток', 'Комсомольск-на-Амуре', 'Благовещенск', 'Южно-Сахалинск'], p.city)}</select>`, 'ref')}
  ${fld('Расчётная температура наружного воздуха', num('project.tout', p.tout, '°C'), 'ref', 'СП 131, по городу; можно уточнить')}
  ${fld('Стадия', `<select data-s="project.stage">${opts(['П', 'Р'], p.stage)}</select>`)}
  ${fld('ТСО', txt('project.tso', p.tso))}
  ${fld('Номер и дата ТУ', txt('project.tuNo', p.tuNo))}
  </div></section>
  <section class="card"><h2>Давления в точке подключения <small>расч. · мин. · макс.</small></h2><div class="cb">
  ${fld('Подающий трубопровод P1', p3('p1'), 'tu')}${fld('Обратный трубопровод P2', p3('p2'), 'tu')}
  ${fld('Располагаемый напор', calcOut(fmt((t.p1[0] - t.p2[0]) * 1000, 0), 'кПа'), 'calc', 'P1 − P2, расчётные')}
  ${fld('Статическое давление', `<input inputmode="decimal" data-pq="pst" value="${pv(t.pst)}"><span class="u">${esc(punit)}</span>`, 'tu')}
  ${fld('Летний режим: P1 / P2', `<input inputmode="decimal" data-pq="sumP1" value="${pv(t.sumP1)}"><input inputmode="decimal" data-pq="sumP2" value="${pv(t.sumP2)}"><span class="u">${esc(punit)}</span>`, 'tu')}
  ${fld('Регулятор перепада давления на вводе', `<select data-b="tu.rdd"><option value="1"${t.rdd ? ' selected' : ''}>Есть (M03)</option><option value=""${t.rdd ? '' : ' selected'}>Нет</option></select>`)}
  </div></section>
  <section class="card"><h2>Температурный график сети</h2><div class="cb">
  ${fld('График τ1 / τ2 при tн.р', `<input data-p="tu.tau1" value="${t.tau1}"><input data-p="tu.tau2" value="${t.tau2}"><span class="u">°C</span>`, 'tu')}
  ${fld('Срезка / точка излома', `<input data-p="tu.cut" value="${t.cut}"><input data-p="tu.brk" value="${t.brk}"><span class="u">°C</span>`, 'tu')}
  ${fld('Летом τ1', num('tu.sumTau1', t.sumTau1, '°C'), 'tu')}
  <p class="sub" style="margin:12px 0 6px">График таблицей ТСО — приоритетнее формулы, между точками линейная интерполяция</p>
  <div class="tw"><table><thead><tr><th class="r">tн, °C</th><th class="r">τ1, °C</th><th class="r">τ2, °C</th></tr></thead><tbody>
  ${t.table.map((r, i) => `<tr>${r.map((v, j) => `<td><input class="num" data-tb="${i}.${j}" value="${v}"></td>`).join('')}</tr>`).join('')}
  </tbody></table></div></div></section>
  <section class="card"><h2>Требования ТУ</h2><div class="cb">
  ${fld('Схема присоединения отопления', `<select data-s="tu.reqHeat"><option value="independent"${t.reqHeat === 'independent' ? ' selected' : ''}>Независимая</option><option value="dependent"${t.reqHeat === 'dependent' ? ' selected' : ''}>Зависимая</option><option value=""${!t.reqHeat ? ' selected' : ''}>Не задана</option></select>`, 'tu')}
  ${fld('Схема ГВС', `<select data-s="tu.reqGvs"><option value=""${!t.reqGvs ? ' selected' : ''}>Не задана</option><option value="M20"${t.reqGvs === 'M20' ? ' selected' : ''}>Одноступенчатая</option><option value="M21"${t.reqGvs === 'M21' ? ' selected' : ''}>Двухступенчатая смешанная</option></select>`, 'tu')}
  ${fld('Нагрузка по ТУ: отопление / ГВС макс.', `<input data-p="tu.qHeat" value="${t.qHeat}"><input data-p="tu.qGvs" value="${t.qGvs}"><span class="u">кВт</span>`, 'tu', 'для сверки с контурами')}
  ${fld('Требования к учёту', txt('tu.meter', t.meter), 'tu')}
  </div></section>
  <section class="card"><h2>Лист схемы <small>основная надпись, ГОСТ Р 21.101 форма 3</small></h2><div class="cb">
  ${fld('Формат', `<select data-s="sheet.format">${opts(FORMATS, sh.format)}</select>`, 'in', 'авто — наименьший по ГОСТ 2.301, куда помещается схема')}
  ${fld('Организация', txt('sheet.org', sh.org))}
  ${fld('Разработал', txt('sheet.dev', sh.dev))}
  ${fld('Проверил', txt('sheet.chk', sh.chk))}
  ${fld('Нормоконтроль', txt('sheet.nk', sh.nk))}
  ${fld('ГИП', txt('sheet.gip', sh.gip))}
  </div></section></div>`;
};
const sel2 = (i, k, list, v) => `<select class="ci" data-c="${i}.${k}">${opts(list, v)}</select>`;
P.circuits = () => {
  const cf = D().cfg;
  const rows = D().circuits.map((c, i) => { const k = hyd(c); return `<tr class="${S.circuit === c.id ? 'on' : ''}" data-circ="${c.id}">
    <td class="stick" style="min-width:250px"><input class="ci w" style="width:100%;font-weight:600" data-c="${i}.name" value="${esc(c.name)}"><div class="sub" style="padding-left:6px">${c.id} · ${sel2(i, 'type', Object.keys(MAP.type), c.type)}</div></td>
    <td class="r bl"><input class="ci" data-c="${i}.q" value="${c.q}"></td>
    <td class="r"><input class="ci" style="width:44px" data-c="${i}.t1" value="${c.t1}">/<input class="ci" style="width:44px" data-c="${i}.t2" value="${c.t2}"></td>
    <td class="r calcv" title="G = 3,6 · Q / (c · Δt) = 3,6 · ${c.q} / (4,19 · ${c.t1 - c.t2})">${fmt(k.g, 2)}</td>
    <td><input class="ci w" style="width:84px" data-c="${i}.pipes" value="${esc(c.pipes)}"></td>
    <td class="r bl"><input class="ci" data-c="${i}.dp" value="${c.dp}"></td>
    <td class="r"><input class="ci" data-c="${i}.h" value="${c.h}"></td>
    <td class="r"><input class="ci" data-c="${i}.v" value="${c.v}"></td>
    <td class="r"><input class="ci" style="width:52px" data-c="${i}.pa" value="${c.pa ?? ''}" title="Допустимое рабочее давление системы: по нему — давление настройки предохранительного клапана и бак"></td>
    <td class="r" title="по скорости воды ≤ ${fmt(cf.v)} м/с">${k.dn}<span class="pre">предв.</span></td>
    <td class="r calcv" title="v = G / (ρ · π · DN² / 4)">${fmt(k.v, 2)}</td>
    <td class="bl">${sel2(i, 'conn', Object.keys(MAP.conn), c.conn)}</td>
    <td>${sel2(i, 'hx', Object.keys(MAP.hx), c.hx)}</td>
    <td>${sel2(i, 'pump', Object.keys(MAP.pump), c.pump)}</td>
    <td><button class="link" data-del="${i}"${approved() ? ' disabled' : ''}>Удалить</button></td></tr>`; }).join('');
  return `<div class="ph"><div><h1>Контуры</h1><p>До 6 вторичных контуров. Щелчок по строке — схема приближается к модулю контура.</p></div>
    <button class="btn" id="addC"${D().circuits.length >= 6 || approved() ? ' disabled' : ''}>Добавить контур</button></div>
  <div class="card tw"><table style="min-width:1180px">
    <thead><tr class="grp"><th class="stick"></th><th colspan="4" class="bl">Нагрузка и график</th><th colspan="6" class="bl">Система и гидравлика</th><th colspan="3" class="bl">Схема и оборудование</th><th></th></tr>
    <tr><th class="stick">Контур</th><th class="r bl">Q, кВт</th><th class="r">t1/t2, °C</th><th class="r">G, т/ч</th><th>Трубы</th>
    <th class="r bl">Δp сист., кПа</th><th class="r">Отметка, м</th><th class="r">Объём, л</th><th class="r" title="Допустимое рабочее давление системы">Pдоп, МПа</th><th class="r">DN</th><th class="r">v, м/с</th><th class="bl">Присоединение</th><th>Теплообменники</th><th>Насосы</th><th></th></tr></thead>
    <tbody>${rows}</tbody></table></div>
  <div class="note">Оранжевым — расчётные значения (наведите — формула). DN предварительный, по скорости воды не более ${fmt(cf.v)} м/с (настройка на шаге «Расчёт»). Отметка — верх системы над ИТП: от неё статическое давление. Pдоп — допустимое давление системы (приборы, ТО): по нему давление настройки предохранительного клапана и объём бака.</div>`;
};
/** Расчётное значение из параметров элемента схемы (модуль схемы): строка row элемента key. */
function elValue(key, row) {
  const e = S.gen.pick?.elements.find(x => x.key === key);
  for (const g of e?.calc?.groups || []) for (const r of g.rows) if (r.name === row) return r;
  return null;
}
const PUMPS = Object.keys(MAP.pump);
P.gvs = () => {
  const g = D().gvs, z = g.z2, two = g.zones === 2, gg = flow(g.qmax, g.th - g.tcw), gc = flow(g.circ, 10);
  const zsel = `<select data-n="gvs.zones"><option value="1"${two ? '' : ' selected'}>Одна зона</option><option value="2"${two ? ' selected' : ''}>Две зоны</option></select>`;
  const calcRow = (lbl, key, row, hint = '') => { const v = elValue(key, row); return fld(lbl, v ? calcOut(esc(v.value.replace(/ [^ ]+$/, '')), esc(v.value.split(' ').at(-1))) : '<span class="muted" style="margin-left:auto">—</span>', v ? v.src : 'none', hint || (v?.formula || '')); };
  const zone2 = !two ? '' : `<section class="card"><h2>${esc(z.name)} <small>свой теплообменник, циркуляция и подача холодной воды</small></h2><div class="cb">
  ${fld('Наименование зоны', txt('gvs.z2.name', z.name))}
  ${fld('Нагрузка максимальная / средняя', `<input data-p="gvs.z2.qmax" value="${z.qmax}"><input data-p="gvs.z2.qavg" value="${z.qavg}"><span class="u">кВт</span>`, 'in', 'по разделу ВК')}
  ${fld('Теплопотери циркуляции', num('gvs.z2.circ', z.circ, 'кВт'))}
  ${fld('Требуемый напор ГВС зоны', num('gvs.z2.hreq', z.hreq, 'м'), 'in', 'на выходе из ИТП, по разделу ВК')}
  ${fld('Трубопроводы: подающий / циркуляционный / ХВС', txt('gvs.z2.pipes', z.pipes), 'in', 'обозначения на схеме')}
  ${fld('Циркуляционные насосы', `<select data-s="gvs.z2.circPump">${opts(PUMPS, z.circPump)}</select>`)}
  ${fld('Повысительные насосы ХВС зоны', `<select data-s="gvs.z2.booster"><option value="itp"${z.booster === 'itp' ? ' selected' : ''}>В составе ИТП</option><option value="external"${z.booster === 'external' ? ' selected' : ''}>В насосной водоснабжения</option></select>`, 'in', 'в ИТП — подбираются здесь; в насосной — давление и расход вводятся как ИД')}
  ${z.booster === 'itp' ? `${fld('Резервирование насосов', `<select data-s="gvs.z2.bstPump">${opts(PUMPS, z.bstPump)}</select>`)}
  ${calcRow('Подача повысительных насосов', 'GVS2.bst_pump', 'Подача Q')}
  ${calcRow('Напор повысительных насосов', 'GVS2.bst_pump', 'Напор H')}`
    : `${fld('Давление ХВС зоны на вводе в ИТП', num('gvs.z2.extP', z.extP, 'МПа'), 'in', 'от насосной водоснабжения (раздел ВК)')}
  ${fld('Расход от насосной', num('gvs.z2.extG', z.extG, 'м³/ч'), 'in', 'не меньше наибольшего часового расхода зоны')}
  ${fld('Расход горячей воды зоны', calcOut(fmt(m3h(flow(z.qmax, g.th - g.tcw), g.tcw), 2), 'м³/ч'), 'calc', '3,6 · Qмакс / (c · (tг − tх)) / ρ')}`}
  </div></section>`;
  return `<div class="ph"><div><h1>ГВС и ХВС</h1><p>Закрытая система, одна или две зоны. Нагрузка ГВС вводится; расчёт по водопотреблению — во второй версии.</p></div>
  <div class="vin" style="width:auto"><span class="muted nw">Зоны ГВС</span>${zsel}</div></div>
  <div class="grid2"><section class="card"><h2>${two ? 'ГВС, 1-я зона' : 'Нагрузки и температуры'}</h2><div class="cb">
  ${fld('Нагрузка ГВС максимальная', num('gvs.qmax', g.qmax, 'кВт'), 'in', 'по разделу ВК')}${fld('Нагрузка ГВС средняя', num('gvs.qavg', g.qavg, 'кВт'))}
  ${fld('Теплопотери циркуляции', num('gvs.circ', g.circ, 'кВт'))}
  ${fld('Нагрузка Qмакс включает теплопотери циркуляции', `<select data-s="gvs.inclCirc"><option value="1"${g.inclCirc ? ' selected' : ''}>Да (СП 30)</option><option value=""${g.inclCirc ? '' : ' selected'}>Нет — добавить к ТО</option></select>`)}
  ${fld('Требуемый напор ГВС', num('gvs.hreq', g.hreq, 'м'), 'in', 'на выходе из ИТП, по разделу ВК')}
  ${fld('Расход горячей воды', calcOut(fmt(gg, 2), 'т/ч'), 'calc', '3,6 · Qмакс / (c · (tг − tх))')}
  ${fld('Расход циркуляции', calcOut(fmt(gc, 2), 'т/ч'), 'calc', '3,6 · Qц / (c · 10 °C)')}
  ${fld('Циркуляционные насосы ГВС', `<select data-s="gvs.circPump">${opts(PUMPS, g.circPump)}</select>`)}
  </div></section>
  ${zone2}
  <section class="card"><h2>Холодная вода и температуры</h2><div class="cb">
  ${fld('Температура ГВС у теплообменника', num('gvs.th', g.th, '°C'), 'ref', 'СанПиН 1.2.3685-21')}
  ${fld('Холодная вода зимой / летом', `<input data-p="gvs.tcw" value="${g.tcw}"><input data-p="gvs.tcs" value="${g.tcs}"><span class="u">°C</span>`, 'ref')}
  ${fld('Напор ХВС на вводе: гарантированный / наибольший', `<input data-p="gvs.hcw" value="${g.hcw}"><input data-p="gvs.hcwMax" value="${g.hcwMax ?? ''}"><span class="u">м</span>`, 'tu', 'наибольший — для Pнастр предохранительных клапанов и шкал')}
  ${fld('Термическая дезинфекция', `<select data-s="gvs.dis"><option value="1"${g.dis ? ' selected' : ''}>Требуется</option><option value=""${g.dis ? '' : ' selected'}>Не требуется</option></select>`)}
  ${fld('Принятая схема ГВС', `<span style="margin-left:auto">${esc(decided('scheme.gvs'))}</span>`, D().dec['scheme.gvs'] ? 'in' : 'calc', 'можно переопределить на шаге «Схема»')}
  </div></section></div>`;
};
const LVL = {e: 'Ошибка', w: 'Внимание', o: 'Выполнено', n: 'Сведения'};
const chkRow = ([l, t, p, go]) => `<div class="chk"><span class="lvl ${l}">${LVL[l]}</span><div><b style="font-weight:500">${esc(t)}</b><p>${esc(p)}</p></div>${go ? `<button class="link" data-go="${go}">Перейти</button>` : '<span></span>'}</div>`;
P.check = () => {
  const r = checks(), c = cnt(r), g = S.gen, cn = calcNotes(), cc = cnt(cn);
  return `<div class="ph"><div><h1>Проверки</h1><p>Исходные данные (ТЗ 3.6), предварительный расчёт и схема (ТЗ 7.4). Всё пересчитывается само; «Перейти» — к месту, где исправить.</p></div></div>
  ${c.e ? `<div class="banner e"><b>${c.e} ош.</b><span>Исправьте исходные данные перед выпуском.</span></div>` : c.w + cc.w ? `<div class="banner w"><b>${c.w + cc.w} предупр.</b><span>Выпуск возможен, но проверьте.</span></div>` : '<div class="banner o"><b>Замечаний нет</b></div>'}
  <section class="card"><h2>Исходные данные</h2>${r.map(chkRow).join('')}</section>
  <section class="card"><h2>Расчёт и подбор <small>по параметрам элементов схемы</small></h2>${cn.length ? cn.map(chkRow).join('') : `<div class="chk"><span class="lvl ${g.state === 'ok' ? 'o' : 'n'}">${g.state === 'ok' ? 'Выполнено' : 'Нет схемы'}</span><div>${g.state === 'ok' ? 'Замечаний к расчётным параметрам нет.' : 'Расчёт по элементам появится после сборки схемы.'}</div><span></span></div>`}</section>
  <section class="card"><h2>Схема (ТЗ 7.4) <small>${g.state === 'ok' ? `${esc(g.template)} · ${fmt(g.ms / 1000, 1)} с` : ''}</small></h2>
  ${g.state !== 'ok' ? `<div class="chk"><span class="lvl n">Нет схемы</span><div>${esc((g.msg || 'Схема ещё собирается').replace('|', ': '))}</div><span></span></div>` :
    g.checks.map(x => `<div class="chk"><span class="lvl ${x.ok ? 'o' : 'e'}">${x.ok ? 'Выполнено' : 'Ошибка'}</span><div><b style="font-weight:500">${esc(x.check)}</b>${[...x.errors.slice(0, 6), ...x.warnings.slice(0, 4)].map(m => `<p>${esc(m)}</p>`).join('')}</div><span></span></div>`).join('')}
  </section>`;
};
P.scheme = () => {
  const d = decisions();
  return `<div class="ph"><div><h1>Схема ИТП</h1><p>Решения с основаниями. Переопределение требует комментария и сразу перестраивает схему.</p></div>
  <button class="btn" data-mode="scheme">Схема на весь экран</button><button class="btn" data-win>Отдельное окно</button></div>
  <section class="card tw"><table><thead><tr><th>Правило</th><th>Решение</th><th>Условие и значения</th><th>Основание</th><th></th></tr></thead><tbody>
  ${d.map(x => { const o = D().dec[x.k]; return `<tr><td class="mono">${x.r}</td><td style="min-width:240px"><b style="font-weight:500">${esc(o ? o.v : x.res)}</b><div class="sub">${esc(x.n)}</div>
   ${o ? `<div class="ovr-note">Переопределено — «${esc(o.c)}»</div>` : ''}
   ${S.editDec === x.k ? `<div class="ovr"><select class="inp" id="ovV">${opts(x.opts, o?.v || x.res)}</select><textarea id="ovC" placeholder="Комментарий — обязателен">${esc(o?.c || '')}</textarea><div style="display:flex;gap:8px"><button class="btn sm pri" data-ovs="${x.k}">Сохранить</button>${o ? `<button class="btn sm" data-ovr="${x.k}">Вернуть автоматическое</button>` : ''}<button class="btn sm" data-ovx>Отмена</button></div></div>` : ''}</td>
   <td style="min-width:220px;font-size:13px">${esc(x.cond)}</td><td style="font-size:13px;min-width:160px">${esc(x.b)} ${o ? '' : chip(x.src)}</td>
   <td>${x.opts && !approved() ? `<button class="btn sm" data-ov="${x.k}">${o ? 'Изменить' : 'Переопределить'}</button>` : ''}</td></tr>`; }).join('')}
  </tbody></table></section>`;
};
P.calc = () => {
  TR.clear(); trN = 0;
  const R = calc(S.regime), cf = D().cfg;
  const row = x => {
    if (x.off) return `<tr><td>${esc(x.c.name)}</td><td colspan="10" class="muted">Отопление в летнем режиме не работает</td></tr>`;
    const c = x.c, bad = x.a < cf.auth;
    return `<tr data-circ="${c.id}" class="${S.circuit === c.id ? 'on' : ''}"><td style="min-width:190px"><b style="font-weight:500">${esc(c.name)}</b><div class="sub">${esc(c.pipes)} · ТО ${esc(c.hx)}</div></td>
    <td class="r">${T(x.Q, 0, 'кВт', {title: 'Тепловая нагрузка в режиме', f: 'Q = Qр · (tв − tн) / (tв − tн.р)', s: `Q = ${fmt(c.q, 0)} · (20 − (${fmt(x.tn, 0)})) / (20 − (${D().project.tout})) = ${fmt(x.Q, 1)} кВт`, src: [['Расчётная нагрузка', `${fmt(c.q, 0)} кВт`, 'ОВ'], ['tн режима', `${fmt(x.tn, 0)} °C`, 'ТУ'], ['tв', '20 °C', 'допущение']]})}</td>
    <td class="r">${T(x.s1, 1, '°C', {title: 'Температура подачи вторичного контура', f: 't11 = tв + Δt′·Q̄<sup>0,8</sup> + 0,5·θ′·Q̄', s: `t11 = 20 + ${fmt(x.dtp, 1)}·${fmt(x.qb, 3)}<sup>0,8</sup> + 0,5·${fmt(x.th, 0)}·${fmt(x.qb, 3)} = ${fmt(x.s1, 1)} °C`, src: [['График контура', `${c.t1}/${c.t2} °C`, 'ОВ'], ['Q̄ режима', fmt(x.qb, 3), 'расчёт']]})} / ${fmt(x.s2, 1)}</td>
    <td class="r ${x.retBad ? 'bad' : ''}" title="${x.retBad ? 'Возврат в сеть выше графика ТСО' : ''}">${fmt(x.tau1, 0)} / ${T(x.tau2, 1, '°C', {title: 'Температура сетевой воды после ТО', f: 'τ2 = t21 + δmin', s: `τ2 = ${fmt(x.s2, 1)} + ${cf.dmin} = ${fmt(x.tau2, 1)} °C`, note: `По графику ТСО τ2 = ${fmt(x.tbl2, 1)} °C.${x.retBad ? ' Возврат в сеть выше графика — согласуйте с ТСО или снизьте t2 контура.' : ''}`, src: [['t21', `${fmt(x.s2, 1)} °C`, 'расчёт'], ['δmin', `${cf.dmin} °C`, 'настройка']]})}</td>
    <td class="r">${T(x.G2, 2, 'т/ч', {title: 'Расход во вторичном контуре', f: 'G = 3,6 · Q / (c · (t11 − t21))', s: `G = 3,6 · ${fmt(x.Q, 1)} / (4,19 · (${fmt(x.s1, 1)} − ${fmt(x.s2, 1)})) = ${fmt(x.G2, 2)} т/ч`, src: [['Q режима', `${fmt(x.Q, 1)} кВт`, 'расчёт']]})}</td>
    <td class="r bl">${T(x.G1, 2, 'т/ч', {title: 'Расход сетевой воды через ТО', f: 'G = 3,6 · Q / (c · (τ1 − τ2))', s: `G = 3,6 · ${fmt(x.Q, 1)} / (4,19 · (${fmt(x.tau1, 0)} − ${fmt(x.tau2, 1)})) = ${fmt(x.G1, 2)} т/ч`, src: [['τ1 по графику', `${fmt(x.tau1, 0)} °C`, 'ТУ'], ['τ2', `${fmt(x.tau2, 1)} °C`, 'расчёт']]})}</td>
    <td class="r">${T(x.L, 1, '°C', {title: 'Среднелогарифмический температурный напор', f: 'Δtср = (Δtб − Δtм) / ln(Δtб / Δtм)', s: `Δtср = (${fmt(x.db, 1)} − ${fmt(x.dm, 1)}) / ln(${fmt(x.db, 1)} / ${fmt(x.dm, 1)}) = ${fmt(x.L, 2)} °C`, src: [['Δtб', `${fmt(x.db, 1)} °C`, 'расчёт'], ['Δtм', `${fmt(x.dm, 1)} °C`, 'расчёт']]})}</td>
    <td class="r">${T(x.F, 1, 'м²', {title: 'Площадь теплообменника (оценка)', f: 'F = Q<sub>ед</sub> / (k · Δtср) · (1 + z)', s: `F = ${fmt(x.Qu * 1000, 0)} / (${cf.k} · ${fmt(x.L, 2)}) · (1 + ${fmt(cf.z / 100, 2)}) = ${fmt(x.F, 2)} м²`, note: 'Окончательная площадь — по расчёту производителя (опросный лист).', src: [['k', `${cf.k} Вт/(м²·К)`, 'настройка'], ['z', `${cf.z} %`, 'настройка']]})}<span class="pre">предв.</span></td>
    <td class="r bl">${T(x.Kvs, 1, 'м³/ч', {title: 'Kvs регулирующего клапана (подбор в Р1)', f: 'Kv ≤ Q / √(Δp/100), Q = G/ρ; Δp ≥ max(Δpкл.мин, a/(1 − a) · (ΔpТО + ΔpИТП)); Kvs — ближайший меньший из ряда. В других режимах — тот же Kvs', s: `Kv ≤ ${fmt(x.kvMax, 2)} → Kvs ${fmt(x.Kvs, 1)}; в режиме Q = ${fmt(x.Q1, 2)} м³/ч, Δp = 100 · (Q/Kvs)² = ${fmt(x.dpv, 1)} кПа`, src: [['Потери на клапане, не менее', `${cf.dpValve} кПа`, 'настройка'], ['Авторитет, не менее', fmt(cf.auth, 2), 'настройка']]})}</td>
    <td class="r ${bad ? 'bad' : ''}">${T(x.a, 2, '', {title: 'Авторитет регулирующего клапана', f: 'a = Δpкл / (Δpкл + ΔpТО + ΔpИТП)', s: `a = ${fmt(x.dpv, 1)} / (${fmt(x.dpv, 1)} + ${cf.dpHx} + ${cf.dpItp}) = ${fmt(x.a, 2)}`, note: bad ? `Меньше ${fmt(cf.auth, 2)}: уменьшите Kvs или увеличьте потери на клапане.` : '', src: [['ΔpТО', `${cf.dpHx} кПа`, 'настройка'], ['ΔpИТП', `${cf.dpItp} кПа`, 'настройка']]})}</td>
    <td class="r bl">${T(x.H, 1, 'м', {title: 'Напор циркуляционного насоса', f: 'H = (Δpсист + ΔpТО + ΔpИТП) / 9,81 · (1 + запас)', s: `H = (${c.dp} + ${cf.dpHx} + ${cf.dpItp}) / 9,81 · (1 + ${fmt(cf.pmarg / 100, 2)}) = ${fmt(x.H, 2)} м`, src: [['Сопротивление системы', `${c.dp} кПа`, 'ОВ']]})}<span class="pre">предв.</span></td></tr>`;
  };
  const cfgNum = (k, lbl, u, hint = '') => fld(lbl, num('cfg.' + k, cf[k], u), 'cfg', hint);
  return `<div class="ph"><div><h1>Расчёт</h1><p>Нажмите подчёркнутое число — формула, подстановка и источники. Упрощённые формулы до подключения расчётного ядра; те же формулы дают параметры элементов схемы.</p></div></div>
  <section class="card"><div class="bar"><div class="tabs">${Object.entries(REG).map(([k, v]) => `<button class="${k === S.regime ? 'on' : ''}" data-reg="${k}">${v.n}</button>`).join('')}</div></div>
  <div class="tw"><table style="min-width:1100px"><thead>
  <tr class="grp"><th></th><th colspan="4">Нагреваемая сторона</th><th colspan="3" class="bl">Теплообменник</th><th colspan="2" class="bl">Регулирующий клапан</th><th class="bl">Насос</th></tr>
  <tr><th>Контур</th><th class="r">Q, кВт</th><th class="r">t11/t21, °C</th><th class="r">τ1/τ2, °C</th><th class="r">G втор., т/ч</th><th class="r bl">G сети, т/ч</th><th class="r">Δtср, °C</th><th class="r">F, м²</th><th class="r bl">Kvs</th><th class="r">Авторитет</th><th class="r bl">H, м</th></tr></thead>
  <tbody>${R.map(row).join('')}</tbody></table></div></section>
  <section class="card" style="max-width:720px"><h2>Настройки расчёта <small>общие для расчёта и параметров элементов схемы</small></h2><div class="cb">
  ${cfgNum('v', 'Скорость воды для выбора DN, не более', 'м/с')}
  ${cfgNum('dpValve', 'Потери на регулирующем клапане, не менее', 'кПа')}
  ${cfgNum('auth', 'Авторитет клапана, не менее', '')}
  ${cfgNum('dpHx', 'Потери в теплообменнике по стороне', 'кПа', 'допуск для опросного листа')}
  ${cfgNum('dpItp', 'Потери в обвязке ИТП', 'кПа')}
  ${cfgNum('k', 'Коэффициент теплопередачи для оценки F', 'Вт/(м²·К)')}
  ${cfgNum('z', 'Запас поверхности теплообмена', '%')}
  ${cfgNum('dmin', 'Недогрев на теплообменнике δmin', '°C')}
  ${cfgNum('pmarg', 'Запас напора насоса', '%')}
  ${cfgNum('tGvsRet', 'Греющая вода после ТО ГВС в точке излома', '°C')}
  ${cfgNum('tol', 'Допуск сверки нагрузок с ТУ', '%')}
  </div></section>`;
};
P.docs = () => {
  const g = S.gen, blk = cnt(checks()).e > 0 || g.state !== 'ok';
  const rows = g.state === 'ok' ? g.spec : [], n = k => rows.filter(r => r.status === k).length;
  const show = rows.filter(r => S.specFilter === 'all' || r.status === S.specFilter);
  let body = '', last = '';
  if (!rows.length) body = '<p class="muted" style="padding:14px">Спецификация появится после сборки схемы.</p>';
  else if (S.specTab === 'spec') {
    for (const r of show) {
      if (r.section !== last) { body += `<tr class="sec"><td colspan="6">${esc(r.section)}</td></tr>`; last = r.section; }
      const st = STATUS[r.status] || STATUS.pre;
      body += `<tr><td class="r" style="font-weight:600">${r.pos}</td><td><div>${esc(r.name)}</div>${r.summary ? `<div class="sub">${esc(r.summary)}</div>` : ''}</td><td>${esc(r.marka || '—')}</td>
        <td class="r">${r.qty}</td><td>${esc(r.unit)}</td><td><span class="pill ${st[1]}">${st[0]}</span></td></tr>`;
    }
    body = `<table style="min-width:900px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Наименование и техническая характеристика</th><th>Тип, марка</th><th class="r">Кол.</th><th>Ед.</th><th style="width:140px">Подбор</th></tr></thead><tbody>${body}</tbody></table>`;
  } else {
    for (const r of show) {
      const all = (r.calc?.groups || []).flatMap(gr => gr.rows.map(x => ({...x, gr: gr.name})));
      all.forEach((x, i) => { body += `<tr>${i ? '<td></td>' : `<td class="r" style="font-weight:600">${r.pos}</td>`}<td class="sub">${i && all[i - 1].gr === x.gr ? '' : esc(x.gr)}</td><td>${esc(x.name)}</td><td class="r ${x.bad ? 'bad' : ''}" style="font-weight:600">${esc(x.value)}</td><td>${x.src === 'in' ? '<span class="muted">ввод</span>' : chip(x.src)}</td><td class="sub">${esc(x.formula)}</td></tr>`; });
    }
    body = `<table style="min-width:1000px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Группа</th><th>Параметр</th><th class="r">Значение</th><th>Источник</th><th>Как получено</th></tr></thead><tbody>${body}</tbody></table>`;
  }
  const er = S.exportRes, ol = S.olRes, F = [['all', 'Все'], ['none', 'Нет данных'], ['pre', 'Предварительно'], ['ok', 'Подобрано']];
  return `<div class="ph"><div><h1>Экспорт</h1><p>Схема DXF${g.format ? ` (${esc(g.format)})` : ''}, спецификация XLSX по ГОСТ 21.110 с листом «Расчётные параметры», протокол проверок. Опросные листы — по позициям без данных подбора.</p></div>
    <button class="btn" id="bOl"${blk || !g.questionnaires ? ' disabled' : ''} title="XLSX: перечень и по листу на каждую позицию без данных">Опросные листы (${g.questionnaires || 0})…</button>
    <button class="btn pri" id="bExport"${blk ? ' disabled' : ''}>Экспорт схемы и спецификации…</button></div>
  ${blk ? `<div class="banner w"><b>Экспорт недоступен</b><span>${g.state !== 'ok' ? 'Схема не собрана — см. панель схемы.' : 'Есть ошибки в исходных данных — см. «Проверки».'}</span></div>` : ''}
  ${er ? `<div class="banner o"><b>Готово</b><span>Файлы сохранены${er.checks_ok ? ', проверки 7.4 пройдены' : ' — в протоколе есть ошибки'}.</span>${TAURI ? '<button class="btn sm" data-reveal="exp">Открыть папку</button>' : ''}</div>
  <div class="res"><code>${esc(er.dxf)}</code><code>${esc(er.xlsx)}</code><code>${esc(er.checks)}</code></div>` : ''}
  ${ol ? `<div class="banner o"><b>Опросные листы: ${ol.count}</b><span>${esc(ol.path)}</span>${TAURI ? '<button class="btn sm" data-reveal="ol">Открыть папку</button>' : ''}</div>` : ''}
  <div class="stats"><div class="stat"><div class="sub">Позиций</div><div>${rows.length}</div><div class="sub">по ${new Set(rows.map(r => r.section)).size} разделам</div></div>
    <div class="stat"><div class="sub">Подобрано</div><div style="color:var(--ok)">${n('ok')}</div><div class="sub">марка задана</div></div>
    <div class="stat"><div class="sub">Предварительно</div><div style="color:var(--wrn)">${n('pre')}</div><div class="sub">характеристика по расчёту</div></div>
    <div class="stat"><div class="sub">Нет данных</div><div style="color:var(--err)">${n('none')}</div><div class="sub">нужен подбор производителя</div></div></div>
  <section class="card"><div class="bar">
    <div class="tabs" role="tablist"><button role="tab" data-tab="spec" class="${S.specTab === 'spec' ? 'on' : ''}">Спецификация</button><button role="tab" data-tab="calc" class="${S.specTab === 'calc' ? 'on' : ''}">Расчётные параметры</button></div>
    <span style="flex:1"></span><div class="chips">${F.map(([k, l]) => `<button class="chip ${S.specFilter === k ? 'on' : ''}" data-f="${k}">${l}</button>`).join('')}</div></div>
    <div class="tw">${body}</div>
    <div class="note" style="padding:0 14px 12px">Серая строка под наименованием — расчётные параметры позиции; полностью — на вкладке «Расчётные параметры» и в XLSX на одноимённом листе.</div></section>`;
};

/* ---------- отрисовка ---------- */
function renderChrome() {
  const r = checks(), c = cnt(r), g = S.gen, d = D(), cn = cnt(calcNotes());
  const bad7 = g.state === 'ok' ? g.checks.filter(x => !x.ok).length : 0;
  const badge = {check: c.e + bad7 ? ['e', c.e + bad7] : c.w + cn.w ? ['w', c.w + cn.w] : null,
    docs: g.state === 'ok' && g.questionnaires ? ['i', g.questionnaires] : null};
  let n = 0;
  $('#nav').innerHTML = STEPS.map(([k, t]) => {
    if (k === 'g') return `<div class="grp">${t}</div>`;
    n++;
    const b = badge[k];
    return `<a href="#${k}" class="${k === S.step ? 'on' : ''}"${k === 'docs' && b ? ' title="Позиций без данных подбора"' : ''}><span class="d">${n}</span><span>${t}</span>${b ? `<span class="b ${b[0]}">${b[1]}</span>` : ''}</a>`;
  }).join('');
  const st = {draft: ['draft', 'черновик'], rev: ['rev', 'на проверке'], ok: ['ok', 'утверждена']}[d.status];
  $('#hVer').className = 'chip ' + st[0]; $('#hVer').textContent = `Версия ${d.ver} · ${st[1]}`;
  const fname = S.path ? S.path.split(/[\\/]/).pop() : 'Новый проект';
  $('#hProj').textContent = `${d.project.code || 'без шифра'} · ${d.project.name || ''}${d.project.addr ? ', ' + d.project.addr : ''}`;
  $('#hSub').textContent = fname; $('#hSub').classList.toggle('dirty', S.dirty);
  document.title = `${S.dirty ? '• ' : ''}${fname} — ИТП-Конструктор`;
  const gip = S.role === 'gip';
  $('#bSend').textContent = gip ? (approved() ? `Создать версию ${d.ver + 1}` : 'Утвердить версию') : (d.status === 'rev' ? 'Отправлено ГИПу' : 'На проверку ГИПу');
  $('#bSend').disabled = gip ? (!approved() && (c.e > 0 || g.state !== 'ok')) : d.status !== 'draft';
  // режим окна: если схема открыта в отдельном окне, здесь только данные
  const mode = schemeWin ? 'data' : S.mode;
  $('#work').className = 'work ' + {split: 'split', data: 'data-only', scheme: 'scheme-only'}[mode];
  document.querySelectorAll('#modes button').forEach(b => { b.classList.toggle('on', b.dataset.mode === mode); b.disabled = schemeWin && b.dataset.mode !== 'data'; });
  $('#modes').title = schemeWin ? 'Схема открыта в отдельном окне' : '';
  $('#foot').innerHTML = `<span>Модуль схемы: <b>${g.state === 'ok' ? `готов · ${fmt(g.ms / 1000, 1)} с` : g.state === 'error' ? 'ошибка' : g.state === 'msg' ? 'нет шаблона' : 'запуск'}</b></span><span>Библиотека УГО: <b>ITP_UGO ${esc(S.libVersion || '—')}</b></span><span>Шаблон: <b>${esc(templateId() || '—')}</b></span><span>Формат: <b>${esc(g.format || '—')}</b></span><span>Файл: <b>${esc(S.path || 'не сохранён')}</b></span><span>Программа: <b>${esc(S.appVersion || '—')}</b></span>`;
}
function renderPage() {
  const pg = $('#page');
  pg.innerHTML = (approved() ? `<div class="banner o"><b>Версия ${D().ver} утверждена${D().approvedBy ? ' · ' + esc(D().approvedBy) : ''}</b><span>Данные заблокированы. Изменения — через новую версию.</span></div>` : '') + P[S.step]();
  if (approved()) pg.querySelectorAll('input,select,textarea').forEach(e => { e.disabled = true; });
  bindPage();
}
function render() { renderChrome(); renderPage(); requestAnimationFrame(drawPane); }

function setPath(path, val) { const ks = path.split('.'); let o = D(); for (const k of ks.slice(0, -1)) o = o[k]; o[ks.at(-1)] = val; }
const toNum = v => { const x = parseFloat(String(v).replace(/\s/g, '').replace(',', '.')); return Number.isFinite(x) ? x : null; };
const OPTIONAL = new Set(['gvs.hcwMax']);    // поле можно очистить: значение не задано
function markCircuitRow() { $('#page').querySelectorAll('tr[data-circ]').forEach(t => t.classList.toggle('on', t.dataset.circ === S.circuit)); }
function bindPage() {
  const pg = $('#page');
  pg.querySelectorAll('[data-p]').forEach(e => { e.onchange = () => { const v = toNum(e.value); if (v === null && OPTIONAL.has(e.dataset.p)) { setPath(e.dataset.p, null); touch(); return; } if (v === null) { e.value = ''; return; } setPath(e.dataset.p, v); touch(/^(cfg|gvs)\./.test(e.dataset.p)); }; });
  pg.querySelectorAll('[data-s]').forEach(e => { e.onchange = () => { setPath(e.dataset.s, e.value); touch(e.dataset.s.startsWith('gvs.')); }; });
  pg.querySelectorAll('[data-b]').forEach(e => { e.onchange = () => { setPath(e.dataset.b, !!e.value); touch(); }; });
  pg.querySelectorAll('[data-n]').forEach(e => { e.onchange = () => { setPath(e.dataset.n, +e.value); touch(true); }; });
  pg.querySelectorAll('[data-pp]').forEach(e => { e.onchange = () => { const [k, i] = e.dataset.pp.split('.'), v = toNum(e.value); if (v !== null) { D().tu[k][+i] = v / PK[punit]; touch(true); } }; });
  pg.querySelectorAll('[data-pq]').forEach(e => { e.onchange = () => { const v = toNum(e.value); if (v !== null) { D().tu[e.dataset.pq] = v / PK[punit]; touch(); } }; });
  pg.querySelectorAll('[data-tb]').forEach(e => { e.onchange = () => { const [i, j] = e.dataset.tb.split('.'), v = toNum(e.value); if (v !== null) { D().tu.table[+i][+j] = v; touch(); } }; });
  pg.querySelectorAll('[data-c]').forEach(e => { e.onchange = () => { const [i, k] = e.dataset.c.split('.'), c = D().circuits[+i]; if (k === 'pa' && !e.value.trim()) c.pa = null; else if (typeof c[k] === 'number' || k === 'pa') { const v = toNum(e.value); if (v === null) { e.value = c[k]; return; } c[k] = v; } else c[k] = e.value; touch(true); }; });
  pg.querySelectorAll('tr[data-circ]').forEach(tr => { tr.onclick = e => { if (e.target.closest('input,select,button')) return; S.circuit = tr.dataset.circ; markCircuitRow(); overlays(); focusModule(S.circuit); }; });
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
  pg.querySelectorAll('[data-f]').forEach(b => { b.onclick = () => { S.specFilter = b.dataset.f; renderPage(); }; });
  pg.querySelectorAll('[data-tab]').forEach(b => { b.onclick = () => { S.specTab = b.dataset.tab; renderPage(); }; });
  const ex = $('#bExport'); if (ex) ex.onclick = doExport;
  const ol = $('#bOl'); if (ol) ol.onclick = doQuestionnaires;
  pg.querySelectorAll('[data-reveal]').forEach(b => { b.onclick = () => TAURI.opener.revealItemInDir(b.dataset.reveal === 'ol' ? S.olRes.path : S.exportRes.dxf).catch(e => toast(String(e))); });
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
/** Проект из файла: недостающие поля (файлы прежних версий программы) — из значений по умолчанию. */
function fromFile(p) {
  const d = Object.assign(EXAMPLE(), p);
  d.cfg = {...CFG(), ...(p.cfg || {})};
  d.gvs = {...EXAMPLE().gvs, ...(p.gvs || {})};
  d.gvs.z2 = {...Z2(), ...(p.gvs?.z2 || {})};
  return d;
}
function resetView() { view._sel = null; S.circuit = null; S.zoom = 1; }
async function openProject() {
  if (!TAURI) { toast('Открытие файла работает в установленной программе'); return; }
  if (!await confirmDiscard()) return;
  const path = await TAURI.dialog.open({multiple: false, filters: FILTER});
  if (!path) return;
  try { const r = await call('open', {path}); S.d = fromFile(r.project); S.path = path; S.dirty = false; S.exportRes = S.olRes = null; resetView(); go('object'); scheduleGen(0); }
  catch (e) { toast(e.message, 6000); }
}
async function newProject() {
  if (!await confirmDiscard()) return;
  S.d = EXAMPLE(); S.d.project.code = ''; S.d.project.name = 'Новый объект'; S.d.circuits = S.d.circuits.slice(0, 1);
  S.path = null; S.dirty = false; S.exportRes = S.olRes = null; resetView(); go('object'); scheduleGen(0);
}
const baseName = s => `${(D().project.code || 'Схема ИТП').replace(/[\\/:*?"<>|]/g, '_')} ${s}`;
async function askPath(name, ext, label) {
  if (!TAURI) return `out/${name}.${ext}`;
  const dir = S.path ? S.path.replace(/[\\/][^\\/]*$/, '') : undefined;
  return TAURI.dialog.save({defaultPath: dir ? `${dir}\\${name}.${ext}` : `${name}.${ext}`, filters: [{name: label, extensions: [ext]}]});
}
async function doExport() {
  const path = await askPath(baseName('схема'), 'dxf', 'Чертёж DXF');
  if (!path) return;
  try { S.exportRes = await call('export', {model: toModel(), path}); renderPage(); toast('Экспорт выполнен'); }
  catch (e) { toast('Экспорт не выполнен: ' + e.message, 6000); }
}
async function doQuestionnaires() {
  const path = await askPath(baseName('опросные листы'), 'xlsx', 'Книга Excel');
  if (!path) return;
  try { S.olRes = await call('questionnaires', {model: toModel(), path}); renderPage(); toast(`Опросные листы: ${S.olRes.count}`); }
  catch (e) { toast('Опросные листы не сформированы: ' + e.message, 6000); }
}

/* ---------- навигация и окно ---------- */
function go(step) {
  if (!P[step]) step = 'object';
  S.step = step; S.editDec = null; $('#drawer').classList.remove('open');
  S.mode = S.modeBy[step] || MODE_DEF[step] || 'split';
  if (!D().circuits.some(c => c.id === S.circuit)) S.circuit = D().circuits[0]?.id || null;
  render(); $('main').scrollTop = 0;
  if (location.hash !== '#' + step) history.replaceState(null, '', '#' + step);
}
function setMode(m) {
  if (schemeWin) return;
  S.mode = S.modeBy[S.step] = m;
  renderChrome(); requestAnimationFrame(drawPane);
}
function setZoom(z) { S.zoom = z; SchemeView.draw(view, S.gen, z); }
window.addEventListener('hashchange', () => go(location.hash.slice(1)));
window.addEventListener('resize', () => drawPane());
$('#dX').onclick = () => { $('#drawer').classList.remove('open'); };
const menu = $('#fileMenu');
const closeMenu = () => { menu.classList.remove('open'); $('#bFile').setAttribute('aria-expanded', 'false'); };
const FILE = {new: newProject, open: openProject, save: () => saveProject(false), saveas: () => saveProject(true), export: () => go('docs'), window: openSchemeWindow};
document.addEventListener('click', e => {
  const f = e.target.closest('[data-file]'); if (f) { closeMenu(); FILE[f.dataset.file](); return; }
  if (e.target.closest('#bFile')) { const o = !menu.classList.contains('open'); menu.classList.toggle('open', o); $('#bFile').setAttribute('aria-expanded', String(o)); return; }
  if (!e.target.closest('#fileMenu')) closeMenu();
  const m = e.target.closest('[data-mode]'); if (m && !m.disabled) { setMode(m.dataset.mode); return; }
  const g = e.target.closest('[data-go]'); if (g) go(g.dataset.go);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') { $('#dX').click(); closeMenu(); }
  if (e.ctrlKey && !e.altKey) {
    const k = e.key.toLowerCase();
    if (k === 's' || k === 'ы') { e.preventDefault(); saveProject(e.shiftKey); }
    if (k === 'o' || k === 'щ') { e.preventDefault(); openProject(); }
    if (k === 'n' || k === 'т') { e.preventDefault(); newProject(); }
    if (e.shiftKey && (k === 'w' || k === 'ц')) { e.preventDefault(); openSchemeWindow(); }
  }
});
$('#bWin').onclick = openSchemeWindow;
$('#role').onchange = e => { S.role = e.target.value; renderChrome(); };
$('#bSend').onclick = () => {
  const d = D();
  if (S.role !== 'gip') d.status = 'rev';
  else if (!approved()) { d.status = 'ok'; d.approvedBy = `ГИП, ${new Date().toLocaleDateString('ru-RU')}`; }
  else { d.status = 'draft'; d.ver++; d.approvedBy = ''; }
  S.dirty = true; render();
};
document.querySelectorAll('[data-zoom]').forEach(b => { b.onclick = () => setZoom(SchemeView.step(S.zoom, +b.dataset.zoom)); });
SchemeView.panZoom(view, () => S.zoom, setZoom);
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
    try { const p = await call('ping'); S.libVersion = p.library; S.appVersion = p.version; break; } catch (e) { if (i === 39) { Object.assign(S.gen, {state: 'error', msg: 'Модуль схемы не запустился|' + e.message}); drawPane(); return; } await new Promise(r => setTimeout(r, 500)); }
  }
  runGen();
}
boot();
}
