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
const CFG = () => ({k: 5000, z: 10, dmin: 5, auth: 0.5, pmarg: 10, dpHx: 20, dpItp: 15, tol: 5, v: 1.2, dpValve: 25, tGvsRet: 30, portV: 3, cavZ: 0.5, metV: 10, metD: 150,
  fillH: 5, ke: 0.5, pipeRes: 5, isoL: 0.045, isoK: 0.96});
const EXAMPLE = () => ({
  ver: 1, status: 'draft', approvedBy: '',
  project: {code: '00.00.00-ИТП', name: 'Жилой дом со встроенными помещениями', addr: 'г. Хабаровск', city: 'Хабаровск', tout: -29, stage: 'Р', customer: '', tso: 'АО «ДГК»', tuNo: 'ТУ-1234 от 02.12.2026'},
  tu: {p1: [.70, .65, .75], p2: [.35, .30, .40], pst: .45, tau1: 130, tau2: 70, cut: 110, brk: 70, brkT: 8,
    table: [[-29, 110, 59], [0, 82, 46], [8, 70, 41]], sumTau1: 70, sumP1: .60, sumP2: .40,
    reqHeat: 'independent', reqGvs: '', qHeat: 610, qGvs: 380, meter: 'электромагнитные, класс 1', rdd: true, rddPlace: 'return'},
  circuits: [
    {id: 'C1', type: 'Отопление', name: 'Отопление жилой части', pipes: 'Т11/Т21', q: 450, t1: 80, t2: 60, conn: 'авто', dp: 25, h: 48, v: 4500, pa: 1.0, hx: '2×100 %', pump: '1 раб. + 1 рез.'},
    {id: 'C2', type: 'Отопление', name: 'Отопление встроенных помещений', pipes: 'Т12/Т22', q: 120, t1: 80, t2: 60, conn: 'авто', dp: 20, h: 6, v: 900, pa: 0.6, hx: '1×100 %', pump: '1 раб. + 1 рез.'}],
  gvs: {qmax: 380, qavg: 140, th: 60, tcw: 5, tcs: 15, circ: 30, inclCirc: '1', hcw: 35, hcwMax: 45, hreq: 28, dpCirc: null, zones: 1, dis: '1', circPump: '1 раб. + 1 рез.',
    z2: Z2()},
  cfg: CFG(),
  dec: {},
  equipmentDefaults: {ITP_KRAN_SHAR: {PN: '16'}, ITP_ZADVIZHKA: {PN: '16'}, ITP_FILTR: {PN: '16'}, ITP_GRYAZEVIK: {PN: '16'},
    ITP_KLAPAN_OBR: {PN: '16'}, ITP_VSTAVKA: {PN: '16'}, ITP_KLAPAN_REG_M: {PN: '16'}, ITP_KLAPAN_EM: {PN: '16'}},
  equipment: {},
  meters: [],       // расходомеры по паспортам: {dn, gmin, gmax, name}
  shifts: {},       // ручная правка положения на схеме, мм
  pipeLen: {},      // длины участков труб, заданные вручную, м: имя участка → длина
  room: null,       // помещение ИТП: размеры, двери, ввод, препятствия, правка расстановки
  revisions: [],    // изменения после выпуска: облака на схеме и графы основной надписи
  tasks: {},        // выданные задания смежникам: раздел → {no, at, rows}
  sheet: {format: 'авто', rows: 'auto', album: true, signals: 'numbers', crossings: 'gap', reducers: 'show', org: 'ООО ПМ «Тандем»', dev: '', chk: '', nk: '', gip: ''},
  review: [],   // замечания ГИП: к полю или элементу схемы, статусы open / fixed / accepted
  log: [],      // журнал правок версии
  versions: []  // утверждённые версии: данные на момент утверждения — для сравнения
});
const ROWS = {auto: 'Авто по формату', compact: 'Компактная', 1: 'В один ряд', 2: 'В два ряда (ГВС снизу)'};
// оформление линий схемы: ключ модели → заголовок и варианты
const LINE_STYLES = {
  signals: ['Линии автоматики', {numbers: 'С разрывом, по номерам (ГОСТ 21.408)', lines: 'Сплошные до щита'}],
  crossings: ['Пересечения труб', {gap: 'Разрыв', arc: 'Дуга', cross: 'Крест, без изменений'}],
  reducers: ['Переходы диаметров', {show: 'Показывать', hide: 'Не показывать'}]};
const lineStyle = (k, sh = D().sheet) => LINE_STYLES[k][1][sh[k]] ? sh[k] : Object.keys(LINE_STYLES[k][1])[0];
const rowsKey = r => r === 3 ? 'compact' : String(r || 1);          // раскладка собранного листа → ключ ROWS
const rowsName = r => ({compact: 'компактная раскладка', 1: 'в один ряд', 2: 'в два ряда'})[rowsKey(r)];
const FORMATS = ['авто', 'А3', 'А2', 'А1', 'А0', 'А3×3', 'А3×4', 'А2×3', 'А2×4', 'А1×3'];
/* у каждого шага свой режим окна по умолчанию; выбор инженера запоминается для шага */
const MODE_DEF = {home: 'data', object: 'split', circuits: 'split', gvs: 'split', check: 'data', scheme: 'split', calc: 'split', regimes: 'data', pick: 'split', room: 'data', pipes: 'split', docs: 'data'};

const S = {
  d: EXAMPLE(), step: 'object', role: 'eng', regime: 'P1', path: null, dirty: false, editDec: null,
  mode: 'split', modeBy: {}, zoom: 1, circuit: null, specTab: 'spec', specFilter: 'all',
  gen: {state: 'start', svg: '', msg: '', ms: 0, at: 0, checks: [], checksOk: true, spec: [], template: '', warnings: [], questionnaires: 0},
  exportRes: null, olRes: null, pickFilter: 'all', pickOpen: null, statusMap: false, modOn: null, flash: null, cmp: null,
  undo: [], redo: [], cur: null, prevGen: null, fi: {},
  hidden: [], spot: false, hx: null, hxRes: null, catM: null, relRes: null, repRes: null, docStale: false, chg: null,
  nav: {}, help: {}, doneOpen: false, relSel: null
};
const D = () => S.d;
const approved = () => D().status === 'ok';

const STEPS = [['home', 'Проект'], ['g', 'Исходные данные'], ['object', 'Объект и ТУ'], ['circuits', 'Контуры'], ['gvs', 'ГВС и ХВС'], ['check', 'Проверки'],
  ['g', 'Решения и расчёт'], ['scheme', 'Схема'], ['calc', 'Расчёт'], ['regimes', 'Режимы'], ['pick', 'Подбор'], ['room', 'Помещение'], ['pipes', 'Гидравлика'], ['g', 'Выпуск'], ['docs', 'Выпуск']];

/* ---------- модель для модуля схемы ---------- */
const MAP = {
  type: {'Отопление': 'heating', 'Вентиляция': 'ventilation', 'Тёплые полы': 'floor', 'Прочее': 'other'},
  conn: {'авто': 'auto', 'независимое': 'independent', 'насос смешения': 'dependent', 'прямое': 'direct'},
  hx: {'1×100 %': '1x100', '2×50 %': '2x50', '2×100 %': '2x100'},
  pump: {'1 раб. + 1 рез.': '1+1', 'сдвоенный': 'twin', '1 раб.': '1'}
};
function decisions() {
  const d = D(), sumQ = d.circuits.reduce((a, c) => a + c.q, 0) || 1, rho = gvsQ() / sumQ;
  const gvsAuto = d.tu.reqGvs ? (d.tu.reqGvs === 'M21' ? 'Двухступенчатая смешанная (M21)' : 'Одноступенчатая (M20)')
    : (rho >= .2 && rho <= 1 ? 'Двухступенчатая смешанная (M21)' : 'Одноступенчатая (M20)');
  return [
    {k: 'scheme.heating', r: 'R-TU-01', n: 'Схема присоединения отопления', cond: `tu.required_scheme.heating = «${d.tu.reqHeat === 'independent' ? 'независимая' : d.tu.reqHeat === 'dependent' ? 'зависимая' : 'не задана'}»`,
      res: d.tu.reqHeat === 'dependent' ? 'Зависимая, насос смешения (M11)' : 'Независимая (M10) для всех контуров', b: d.tu.reqHeat ? 'Требование ТУ' : 'Правило норм, пункт — указывает заказчик', src: d.tu.reqHeat ? 'tu' : 'ref', opts: ['Независимая (M10) для всех контуров', 'Зависимая, насос смешения (M11)', 'Зависимая, прямое присоединение (M12)']},
    {k: 'scheme.gvs', r: d.tu.reqGvs ? 'R-TU-02' : 'R-GVS-01', n: 'Схема ГВС', cond: d.tu.reqGvs ? 'Схема ГВС задана в ТУ' : `ρ = Qгвс.макс / Qот = ${fmt(gvsQ(), 0)} / ${fmt(sumQ, 0)} = ${fmt(rho, 2)}; рекомендуемый диапазон M21: 0,20…1,00`,
      res: gvsAuto, b: d.tu.reqGvs ? 'Требование ТУ' : 'СП 41-101-95 (справочно), пункт — указывает заказчик', src: d.tu.reqGvs ? 'tu' : 'calc', opts: ['Двухступенчатая смешанная (M21)', 'Одноступенчатая (M20)']},
    {k: 'redund', r: 'R-RES-01', n: 'Резервирование по настройкам контуров', cond: d.circuits.map(c => `${c.id}: ТО ${c.hx}, насосы ${c.pump}`).join('; '), res: 'По настройкам контуров', b: 'Настройки контура', src: 'in', opts: null}];
}
const decided = k => { const x = decisions().find(z => z.k === k); return D().dec[k]?.v || x.res; };
/** Присоединение контура: своё или, при «авто», по решению о схеме отопления. */
function connOf(c) {
  if (c.conn !== 'авто') return MAP.conn[c.conn] || 'independent';
  const v = decided('scheme.heating');
  return v.includes('M11') ? 'dependent' : v.includes('M12') ? 'direct' : 'independent';
}
function templateId() {
  return decided('scheme.gvs').includes('M21') ? 'IND_GVS2M' : 'IND_GVS1';
}
function toModel() {
  const d = D(), cf = d.cfg;
  return {
    project: {code: d.project.code || 'без шифра', object: d.project.name || 'объект', city: d.project.city, stage: d.project.stage, address: d.project.addr, tu_no: d.project.tuNo || '', tso: d.project.tso || '',
      organization: d.sheet.org || '', signatures: {'Разраб.': d.sheet.dev, 'Пров.': d.sheet.chk, 'Н.контр.': d.sheet.nk, 'ГИП': d.sheet.gip}},
    version: `версия ${d.ver}`,
    tech_conditions: {network_curve: {t_out_design: d.project.tout, tau1: d.tu.tau1, tau2: d.tu.tau2, cutoff: d.tu.cut, break_point: d.tu.brk, break_t_out: d.tu.brkT, table: d.tu.table},
      required_scheme: {heating: d.tu.reqHeat || null, gvs: d.tu.reqGvs || null}, rdd: !!d.tu.rdd, p1: d.tu.p1[0], p2: d.tu.p2[0], pst: d.tu.pst,
      p1_min: d.tu.p1[1], p1_max: d.tu.p1[2], p2_min: d.tu.p2[1], p2_max: d.tu.p2[2],
      rdd_place: d.tu.rddPlace || 'return', tau1_summer: d.tu.sumTau1 || null, p1_summer: d.tu.sumP1 || null, p2_summer: d.tu.sumP2 || null},
    circuits: d.circuits.map(c => ({id: c.id, type: MAP.type[c.type], name: c.name, pipes: String(c.pipes).split('/').map(s => s.trim()),
      q_kw: c.q, t_supply: c.t1, t_return: c.t2, connection: connOf(c), hx_redundancy: MAP.hx[c.hx], pump_redundancy: MAP.pump[c.pump],
      dp_system_kpa: c.dp, h_top_m: c.h, volume_l: c.v, p_allow_mpa: c.pa || null})),
    gvs: {q_max_kw: d.gvs.qmax, q_avg_kw: d.gvs.qavg, t_hot: d.gvs.th, t_cold_winter: d.gvs.tcw, t_cold_summer: d.gvs.tcs, circ_pump_redundancy: MAP.pump[d.gvs.circPump],
      q_circ_kw: d.gvs.circ, q_includes_circ: !!d.gvs.inclCirc, h_cold_m: d.gvs.hcw, h_cold_max_m: d.gvs.hcwMax || null, h_required_m: d.gvs.hreq, dp_circ_kpa: d.gvs.dpCirc ?? null,
      zone2: d.gvs.zones === 2 ? zone2Model(d.gvs.z2) : null},
    scheme: {template: templateId(), sheet_format: d.sheet.format === 'авто' ? 'auto' : d.sheet.format, rows: d.sheet.rows || 'auto',
      signals: lineStyle('signals', d.sheet), crossings: lineStyle('crossings', d.sheet), reducers: lineStyle('reducers', d.sheet), album: d.sheet.album !== false, shifts: d.shifts || {}},
    meters: d.meters || [], room: d.room || null, pipe_len: d.pipeLen || {},
    revisions: (d.revisions || []).map(({no, doc, date, keys, text}) => ({no, doc: doc || '', date: date || '', keys: keys || [], text: text || ''})),
    calc: {v_max: cf.v, dp_valve_kpa: cf.dpValve, dp_hx_kpa: cf.dpHx, dp_itp_kpa: cf.dpItp, auth_min: cf.auth, hx_k: cf.k, hx_reserve_pct: cf.z, hx_port_v: cf.portV,
      dt_min: cf.dmin, pump_margin_pct: cf.pmarg, t_gvs_return: cf.tGvsRet, cav_z: cf.cavZ, meter_v_max: cf.metV, meter_range: cf.metD,
      fill_h: cf.fillH, pipe_ke: cf.ke, pipe_reserve_pct: cf.pipeRes, iso_lambda: cf.isoL, iso_k: cf.isoK},
    equipment_defaults: d.equipmentDefaults, equipment: d.equipment, results: {}
  };
}

function zone2Model(z) {
  const [hot, circ, cold] = String(z.pipes).split('/').map(x => x.trim());
  return {name: z.name, q_max_kw: z.qmax, q_avg_kw: z.qavg, q_circ_kw: z.circ, h_required_m: z.hreq, dp_circ_kpa: z.dpCirc ?? null, pipes: {hot, circ, cold},
    circ_pump_redundancy: MAP.pump[z.circPump], booster: z.booster, booster_redundancy: MAP.pump[z.bstPump],
    ext_p_mpa: z.booster === 'external' ? z.extP : null, ext_g_m3h: z.booster === 'external' ? z.extG : null};
}
const gvsQ = () => D().gvs.qmax + (D().gvs.zones === 2 ? D().gvs.z2.qmax : 0);

/* ---------- живая схема ---------- */
let genTimer = null, genBusy = false, genAgain = false;
function scheduleGen(delay = 350) { clearTimeout(genTimer); genTimer = setTimeout(runGen, delay); setPaneState('stale'); }
async function runGen() {
  genTimer = null;
  if (genBusy) { genAgain = true; return; }
  let lossNew = false;                 // потери обвязки по участкам считает модуль — страница «Расчёт» берёт их отсюда
  genBusy = true; setPaneState('busy');
  try {
    const r = await call('generate', {model: toModel(), hidden: S.hidden});
    const prev = S.prevGen;
    S.prevGen = {pick: r.pick, spec: r.spec}; S.docStale = false;
    if (prev?.pick) { const df = diffGen(prev, S.prevGen); showChanges(df, r.ms); S.chg = df.keys; }
    Object.assign(S.gen, {state: 'ok', summary: r.summary, svg: r.svg, msg: '', ms: r.ms, at: Date.now(), checks: r.checks, checksOk: r.checks_ok,
      spec: r.spec, template: r.template, rows: r.rows, warnings: r.warnings, counts: r.counts, pick: r.pick, format: r.format, questionnaires: r.questionnaires, calcWarnings: r.calc_warnings || [],
      analysis: r.analysis, movable: r.movable || [], room: r.room, press: r.press, pages: r.pages || []});
    const loss = JSON.stringify([r.pipes?.losses || {}, r.analysis?.stage1 || 0]); lossNew = loss !== S.gen.lossKey; S.gen.lossKey = loss; S.gen.pipes = r.pipes;
    afterGen();
  } catch (e) {
    Object.assign(S.gen, {state: 'error', msg: (e.kind === 'layout' ? 'Схема не укладывается в шаблон|' : e.kind === 'model' ? 'Не хватает данных для схемы|' : 'Ошибка модуля схемы|') + e.message});
  }
  genBusy = false;
  drawPane();
  renderChrome();
  const typing = $('#page').contains(document.activeElement) && document.activeElement.matches('input,select,textarea');
  if (!typing && (S.step !== 'calc' || lossNew)) renderPage();
  flashChanged();
  if (genAgain) { genAgain = false; runGen(); }
}
function setPaneState(st) {
  pushScheme({kind: 'status', status: st});
  $('#pBar').hidden = !(st === 'busy' || st === 'stale');
  document.body.classList.toggle('genstale', st === 'busy' || st === 'stale');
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
view._after = () => { overlays(); drawMove(); };
function overlays() {
  const list = [], pk = S.gen.pick;
  const c = D().circuits.find(x => x.id === S.circuit);
  const mid = S.modOn || (c && ['circuits', 'calc'].includes(S.step) ? c.id : null);
  if (mid && pk) {
    const els = pk.elements.filter(e => e.module === mid), cc = D().circuits.find(x => x.id === mid);
    const name = cc ? `${cc.id} · ${cc.name}` : MOD_NAME[mid] || mid;
    if (els.length) list.push({rect: SchemeView.boxOf(els), cls: 'pk-mod' + (S.spot ? ' spot' : ''), label: S.spot ? `${name} · Esc — весь лист` : name});
  }
  view.classList.toggle('dim', !!(S.statusMap && pk));
  if (S.statusMap && pk) {
    const st = new Map(S.gen.spec.map(r => [String(r.pos), r.status]));
    for (const e of pk.elements) if (e.pos && st.has(e.pos)) list.push({rect: e.rect, cls: `pk-st st-${st.get(e.pos)}`, pad: 1.2});
  }
  if (S.flash && pk) for (const e of pk.elements) if (S.flash.includes(e.key)) list.push({rect: e.rect, cls: 'pk-chg', pad: 2});
  if (pk) D().review.forEach((r, i) => {
    if (r.status === 'accepted' || r.target.type !== 'el') return;
    const e = pk.elements.find(x => x.key === r.target.key); if (!e) return;
    list.push({rect: [e.rect[2], e.rect[3], e.rect[2], e.rect[3]], cls: `pk-pin rv-${r.status}`, pad: 0, label: String(i + 1), data: {rv: r.id}, title: r.text});
  });
  hydOverlay(list);
  SchemeView.overlays(view, list);
}
view.addEventListener('click', e => { const p = e.target.closest('.pk-pin'); if (p) { S.hlRv = p.dataset.rv; go('check'); } });
const paneShown = () => !schemeWin && S.mode !== 'data';
function drawPane() {
  const g = S.gen;
  if (!genBusy && !genTimer) { $('#pBar').hidden = true; document.body.classList.remove('genstale'); }
  const el = $('#pSt');
  el.className = 'st ' + (g.state === 'error' ? 'err' : g.state === 'msg' ? 'stale' : '');
  el.lastChild.textContent = genStatusText(g);
  pushScheme();
  if (paneShown()) SchemeView.draw(view, g, S.zoom);
  renderCard();
  const bad = g.checks.filter(c => !c.ok).length;
  drawMods();
  const sc = k => g.spec.filter(r => r.status === k).length;
  $('#pFoot').innerHTML = g.state === 'ok' && S.statusMap
    ? `<span class="pill p-ok">подобрано ${sc('ok')}</span><span class="pill p-pre">предварительно ${sc('pre')}</span><span class="pill p-none">нет данных ${sc('none')}</span><a data-go="pick">Подбор</a>`
    : g.state === 'ok'
    ? `<span>Шаблон <b style="color:var(--ink)">${esc(g.template)}</b></span><span>Формат ${esc(g.format || '—')}${g.rows > 1 ? `, ${rowsName(g.rows)}` : ''}</span><span>Элементов ${g.counts?.elements ?? '—'} · позиций ${g.counts?.positions ?? '—'}</span>
       <span>Проверки 7.4: <a data-go="check">${bad ? `ошибок ${bad}` : 'пройдены'}</a></span>${g.questionnaires ? `<span>Нужны опросные листы: <a data-go="pick">${g.questionnaires} поз.</a></span>` : ''}`
    : '';
}
function renderCard() {
  const el = $('#card'), sel = view._sel;
  if (el.contains(document.activeElement) && document.activeElement.matches('input') && el._sel === sel?.key) return;   // правка подбора в карточке
  el._sel = sel?.key;
  const was = !el.hidden;
  el.hidden = !sel; $('.pane').classList.toggle('carded', !!sel);
  if (!sel) {
    el.innerHTML = '';
    if (was) { if (S.zoom < 1) setZoom(1); else updMini(); }
    return;
  }
  const spec = sel.type === 'el' && sel.e.pos ? S.gen.spec.find(r => String(r.pos) === sel.e.pos) : null;
  el.innerHTML = SchemeView.cardHtml(sel, spec, true) + quickEdit(spec) + cardActions(sel, spec);
  el.querySelector('[data-pk-x]').onclick = () => { view._sel = null; renderCard(); overlays(); };
  if (sel.type === 'pipe' && S.gen.press) el.querySelector('.kg')?.insertAdjacentHTML('beforebegin', runPressure(sel.run?.id));
  bindQuickEdit(el, spec);
  el.querySelectorAll('[data-act]').forEach(b => { b.onclick = () => cardAct(b.dataset.act, sel, spec); });
  if (!was) { revealSel(sel); updMini(); }
}
/** Карточка сужает окно схемы, но не лист: масштаб от щелчка не прыгает. */
view._baseW = () => view.clientWidth + $('#card').offsetWidth;
const fitZoom = () => view.clientWidth / view._baseW();
/** Выбранное не должно оказаться под открывшейся карточкой. */
function revealSel(sel) {
  const svg = view.querySelector('svg'), v = S.gen.pick?.view;
  if (!svg || !v) return;
  const right = ((sel.type === 'el' ? sel.rect[2] : sel.x) - v.x0) / v.w * svg.getBoundingClientRect().width + 24;
  if (right > view.scrollLeft + view.clientWidth) view.scrollLeft = right - view.clientWidth;
}
/** Переходы из карточки: строка спецификации, контур, подбор, опросные листы, замечание. */
function cardActions(sel, spec) {
  if (sel.type !== 'el') return '';
  const m = sel.e.module, a = [];
  if (spec) a.push(['spec', 'К спецификации'], ['pick', 'Изменить подбор']);
  if (D().circuits.some(c => c.id === m)) a.push(['circ', `Контур ${m}`]);
  if (/^GVS/.test(m)) a.push(['gvs', m === 'GVS2' ? 'ГВС, 2-я зона' : 'ГВС']);
  if (spec?.status === 'none') a.push(['ol', 'Опросные листы…']);
  if (!approved()) a.push(['rv', S.role === 'gip' ? '⚑ Замечание' : '⚑ Отметить']);
  return `<div class="kacts">${a.map(([k, t]) => `<button class="btn sm${k === 'ol' ? ' pri' : ''}" data-act="${k}">${t}</button>`).join('')}</div>`;
}
function cardAct(k, sel, spec) {
  const m = sel.e.module;
  if (k === 'spec') { S.hlPos = spec.pos; S.specFilter = 'all'; S.specTab = 'spec'; go('docs'); }
  if (k === 'pick') { S.pickOpen = spec.keys[0]; S.pickFilter = 'all'; go('pick'); }
  if (k === 'circ') { S.circuit = m; go('circuits'); }
  if (k === 'gvs') go('gvs');
  if (k === 'ol') { go('docs'); doQuestionnaires(); }
  if (k === 'rv') addReview({type: 'el', key: sel.e.key, pos: sel.e.pos, label: `Элемент: ${[sel.e.pos && 'поз. ' + sel.e.pos, sel.e.tag, sel.e.title, sel.e.kontur].filter(Boolean).join(' · ')}`});
}
function focusModule(id) {
  const els = S.gen.pick?.elements.filter(e => e.module === id) || [];
  if (!els.length || !paneShown()) return;
  S.spot = true; overlays();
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
  if (!T.length) {   // без таблицы ТСО — линейный график по τ1/τ2 со срезкой, как у модуля схемы
    const d = D(), k = (20 - tn) / (20 - d.project.tout), t1 = 20 + (d.tu.tau1 - 20) * k;
    return {t1: d.tu.cut ? Math.min(t1, d.tu.cut) : t1, t2: 20 + (d.tu.tau2 - 20) * k};
  }
  if (tn <= T[0][0]) return {t1: T[0][1], t2: T[0][2]};
  for (let i = 1; i < T.length; i++) { const [a, b] = [T[i - 1], T[i]]; if (tn <= b[0]) { const k = (tn - a[0]) / (b[0] - a[0]); return {t1: a[1] + k * (b[1] - a[1]), t2: a[2] + k * (b[2] - a[2])}; } }
  return {t1: T.at(-1)[1], t2: T.at(-1)[2]};
}
const REG = {P1: {n: 'Р1 · зимний расчётный', tn: () => D().project.tout}, P2: {n: 'Р2 · точка излома', tn: () => D().tu.brkT}, P3: {n: 'Р3 · летний', tn: () => null}};
const lmtd = (a, b) => a <= 0 || b <= 0 ? NaN : Math.abs(a - b) < 1e-6 ? a : (a - b) / Math.log(a / b);
/** Kvs подбирается в Р1: наибольший из ряда, при котором потери не меньше заданных и авторитет не ниже
    минимального. В других режимах — тот же клапан: потери и авторитет при этом Kvs. */
function valve(Q1, rest) {
  const cf = D().cfg, dpReq = Math.max(cf.dpValve, cf.auth / (1 - cf.auth) * rest);
  const kvMax = Q1 / Math.sqrt(dpReq / 100), Kvs = [...KVS].reverse().find(k => k <= kvMax + 1e-9) || KVS[0];
  return {dpReq, kvMax, Kvs};
}
function regime(c, tn, net) {   // контур в режиме: график контура по формуле Соколова, ТО — противоток
  const d = D(), cf = d.cfg, tv = 20;
  const qb = (tv - tn) / (tv - d.project.tout), dtp = (c.t1 + c.t2) / 2 - tv, th = c.t1 - c.t2;
  const s1 = tv + dtp * qb ** 0.8 + 0.5 * th * qb, s2 = tv + dtp * qb ** 0.8 - 0.5 * th * qb;
  const dep = connOf(c) !== 'independent';
  const Q = c.q * qb, tau2 = s2 + (dep ? 0 : cf.dmin), G2 = Q * 3.6 / (CP * (s1 - s2)), G1 = Q * 3.6 / (CP * (net.t1 - tau2));
  const db = net.t1 - s1, dm = tau2 - s2, L = lmtd(db, dm), n = c.hx.startsWith('2×50') ? 2 : 1, Qu = Q / n;
  return {qb, Q, s1, s2, tau1: net.t1, tau2, G1, G2, db, dm, L, Qu, F: Qu * 1000 / (cf.k * L) * (1 + cf.z / 100), tn, tbl2: net.t2, dtp, th, dep};
}
/** Потери обвязки ИТП, кПа: по участкам, когда известны длины, иначе из настроек. */
const itpLoss = (id, side) => S.gen.pipes?.losses?.[id]?.[side] ?? D().cfg.dpItp;
const itpSrc = (id, side) => S.gen.pipes?.losses?.[id]?.[side] === undefined ? 'настройка' : 'по участкам';
function calc(rk) {
  const d = D(), cf = d.cfg, out = [];
  for (const c of d.circuits) {
    const itp = itpLoss(c.id, 'net'), itpS = itpLoss(c.id, 'sec');
    if (rk === 'P3') { out.push({c, off: true}); continue; }
    const p1 = regime(c, d.project.tout, netAt(d.project.tout)), r = rk === 'P1' ? p1 : regime(c, REG[rk].tn(), netAt(REG[rk].tn()));
    const con = connOf(c), st1 = S.gen.analysis?.stage1 || 0, rest = (con === 'independent' ? cf.dpHx : c.dp || 0) + itp + st1, kEq = parseQty(String(d.equipment[`${c.id}.reg_valve`]?.KVS || ''), 'м³/ч'), vv = {...valve(m3h(p1.G1, p1.tau1), rest), ...(kEq ? {Kvs: kEq, kPick: true} : {})}, Q1 = m3h(r.G1, r.tau1), dpv = 100 * (Q1 / vv.Kvs) ** 2;
    const H = con === 'direct' ? NaN : con === 'dependent' ? c.dp / 9.81 + 3 : (c.dp + cf.dpHx + itpS) / 9.81 * (1 + cf.pmarg / 100);
    out.push({c, itp, itpS, st1, ...r, con, rest, H, ...vv, Q1, dpv, a: dpv / (dpv + rest), retBad: Number.isFinite(r.tbl2) && r.tau2 > r.tbl2 + 0.5});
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
  const missPath = !d.project.code ? 'project.code' : d.circuits.findIndex(c => String(c.pipes).split('/').length !== 2) >= 0 ? `circuits.${d.circuits.findIndex(c => String(c.pipes).split('/').length !== 2)}.pipes` : '';
  r.push([miss.length ? 'e' : 'o', 'Обязательные поля заполнены', miss.length ? 'Не заполнено: ' + miss.join(', ') + '.' : 'Все разделы исходных данных заполнены.', miss.length ? 'object' : '', missPath]);
  r.push([t.p1[1] > t.p2[2] ? 'o' : 'e', 'Давление в подающем больше, чем в обратном, во всех режимах', `Мин. P1 = ${fmt(t.p1[1], 2)} МПа, макс. P2 = ${fmt(t.p2[2], 2)} МПа; лето ${fmt(t.sumP1, 2)} / ${fmt(t.sumP2, 2)} МПа.`, t.p1[1] > t.p2[2] ? '' : 'object', 'tu.p1']);
  d.circuits.forEach((c, i) => { const dm = connOf(c) === 'independent' ? d.cfg.dmin : 0, ok = c.t1 <= n1.t1 - dm; r.push([ok ? 'o' : 'e', `${c.name}: температура подачи достижима`, `t11 = ${c.t1} °C, τ1${dm ? ' − δmin' : ''} = ${fmt(n1.t1 - dm, 0)} °C (Р1, с учётом срезки).`, ok ? '' : 'circuits', `circuits.${i}.t1`]); });
  r.push([dq > d.cfg.tol ? 'w' : 'o', 'Сумма нагрузок контуров совпадает с нагрузкой по ТУ', `Контуры ${fmt(sumQ, 0)} кВт, по ТУ ${fmt(t.qHeat, 0)} кВт — расхождение ${fmt(dq, 1)} % при допуске ${d.cfg.tol} %.`, dq > d.cfg.tol ? 'circuits' : '', 'tu.qHeat']);
  const dqg = t.qGvs ? Math.abs(gvsQ() - t.qGvs) / t.qGvs * 100 : 0;
  r.push([dqg > d.cfg.tol ? 'w' : 'o', 'Нагрузка ГВС совпадает с ТУ', `Зоны ГВС ${fmt(gvsQ(), 0)} кВт, по ТУ ${fmt(t.qGvs, 0)} кВт — расхождение ${fmt(dqg, 1)} %.`, dqg > d.cfg.tol ? 'gvs' : '', 'tu.qGvs']);
  const gv = d.gvs.th + d.cfg.dmin;
  r.push([t.brk >= gv && t.sumTau1 >= gv ? 'o' : 'w', 'Температура сети в точке излома и летом достаточна для ГВС', `τ1 излом ${t.brk} °C, лето ${t.sumTau1} °C при требуемых ${gv} °C.`, '', 'tu.brk']);
  return r;
}
/** Замечания расчёта по элементам схемы (авторитет клапана, шкала прибора …) и позиции без данных подбора. */
function calcNotes() {
  const g = S.gen, out = [];
  if (g.state !== 'ok' || !g.pick) return out;
  const seen = new Set();
  for (const e of g.pick.elements) for (const w of e.calc?.warnings || []) {
    const k = `${e.kontur}|${w}`; if (seen.has(k)) continue; seen.add(k);
    out.push(['w', `${e.kontur || e.title}: ${e.title.toLowerCase()}${e.pos ? ', поз. ' + e.pos : ''}`, w, 'calc', warnPath(w, e.module) || '']);
  }
  for (const [l, t, d] of g.press?.checks || []) if (l === 'e') out.push(['e', `Гидравлика: ${t}`, d, 'pipes', '']);
  for (const w of g.calcWarnings || []) if (!out.some(x => x[2] === w)) {
    const [head, ...rest] = w.split(': ');
    out.push(['w', head, rest.join(': ') || w, /^ГВС|зон/.test(w) ? 'gvs' : /^Контур/.test(w) ? 'circuits' : 'calc', warnPath(w) || '']);
  }
  if (g.questionnaires) out.push(['n', `Нужны опросные листы: ${g.questionnaires} поз.`, 'Теплообменники, учёт, автоматика и позиции без расчётных данных — по опросным листам производителям; ответы загружаются на шаге «Подбор».', 'pick']);
  return out;
}
const cnt = r => ({e: r.filter(x => x[0] === 'e').length, w: r.filter(x => x[0] === 'w').length});

/* ---------- изменение данных ---------- */
function touch(redraw = false, why = '') {
  if (approved()) return;
  const now = snap();
  if (S.cur !== null && now !== S.cur) {
    S.undo.push(S.cur); if (S.undo.length > 100) S.undo.shift(); S.redo = [];
    logDiff(JSON.parse(S.cur), JSON.parse(now), why);
  }
  S.cur = now;
  S.dirty = true; S.exportRes = null; S.olRes = null;
  scheduleGen();
  if (redraw) renderPage();
  renderChrome();
}
const PK = {'МПа': 1, 'кгс/см²': 10.197, 'м вод. ст.': 101.97};
let punit = 'МПа';
const pv = v => v == null || v === '' ? '' : fmt(v * PK[punit], punit === 'МПа' ? 2 : 1);
function fld(lbl, inner, src = 'in', hint = '') {
  const path = pathOf(inner), iss = (path && S.fi[path]) || [], lv = iss.some(x => x[0] === 'e') ? 'e' : iss.some(x => x[0] === 'w') ? 'w' : iss.length ? 'r' : '';
  const ch = path && src !== 'in' ? chip(src).replace('<span class="src', `<span data-refp="${path}" data-refs="${src}" class="src`) : chip(src);
  const flag = path && S.role === 'gip' && !approved() ? `<button class="rvf" data-rvf="${path}" title="Замечание к полю" aria-label="Замечание к полю">⚑</button>` : '';
  const val = path ? getPath(path) : undefined, empty = path && HINTS[path] && !filled(Array.isArray(val) ? val[0] : val);
  return `<div class="f${lv ? ' has-' + lv : ''}${empty ? ' empty-f' : ''}"><label>${lbl}${hint ? `<small>${hint}</small>` : ''}</label><div class="vin">${inner}</div>${ch}${flag}${empty ? `<div class="fh">Откуда взять: ${HINTS[path]}</div>` : ''}${iss.map(([l, t]) => `<div class="fi ${l}">${esc(t)}</div>`).join('')}</div>`;
}
const num = (path, v, u = '') => `<input inputmode="decimal" data-p="${path}" value="${esc(v)}" aria-label="${esc(path)}"><span class="u">${u}</span>`;
const txt = (path, v) => `<input class="t" data-s="${path}" value="${esc(v)}">`;
const p3 = k => `<div class="triple">${D().tu[k].map((v, i) => `<input inputmode="decimal" data-pp="${k}.${i}" value="${pv(v)}" aria-label="${k} ${['расч.', 'мин.', 'макс.'][i]}">`).join('')}</div><span class="u">${esc(punit)}</span>`;
const vv = v => v ?? '';
const opts = (list, cur) => list.map(o => `<option${o === cur ? ' selected' : ''}>${esc(o)}</option>`).join('');
const calcOut = (v, u) => `<span class="calcv">${v}</span><span class="u">${u}</span>`;
const legend = `<span class="legend">${['calc', 'pre', 'tu', 'ref', 'cfg', 'pick'].map(chip).join('')}</span>`;

/* ---------- страницы ---------- */
const P = {};
P.object = () => {
  const p = D().project, t = D().tu, sh = D().sheet;
  return `${!p.code ? '<div class="banner n"><b>С чего начать</b><span>Технические условия на этой странице → «Контуры» → «ГВС и ХВС». Схема собирается сама после каждой правки; Ctrl+K — поиск по проекту.</span></div>' : ''}<div class="ph"><div><h1>Объект и технические условия</h1><p>Метка стоит только у значений не из ручного ввода: ${legend}</p></div>
  <button class="btn" data-tupdf${approved() ? ' disabled' : ''} title="Номер ТУ, давления, график, нагрузки — из текстового PDF; каждое значение со страницей и фрагментом для проверки. Можно перетащить файл в окно.">ТУ из PDF…</button>
  <div class="vin" style="width:auto"><span class="muted nw">Давление в</span><select class="inp" id="punit" style="width:auto">${opts(Object.keys(PK), punit)}</select></div></div>
  <div class="grid2">
  <section class="card"><h2>Объект</h2><div class="cb">
  ${fld('Шифр', txt('project.code', p.code))}
  ${fld('Наименование', txt('project.name', p.name))}
  ${fld('Адрес', txt('project.addr', p.addr))}
  ${fld('Город', `<select data-s="project.city">${opts(CITIES, p.city)}</select>`, 'ref')}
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
  ${t.rdd ? fld('Место регулятора', `<select data-s="tu.rddPlace"><option value="return"${t.rddPlace === 'supply' ? '' : ' selected'}>На обратном трубопроводе</option><option value="supply"${t.rddPlace === 'supply' ? ' selected' : ''}>На подающем трубопроводе</option></select>`, 'in', 'на подающем — ниже давление в системах с зависимым присоединением') : ''}
  </div></section>
  <section class="card"><h2>Температурный график сети</h2><div class="cb">
  ${fld('График τ1 / τ2 при tн.р', `<input data-p="tu.tau1" value="${vv(t.tau1)}"><input data-p="tu.tau2" value="${vv(t.tau2)}"><span class="u">°C</span>`, 'tu')}
  ${fld('Срезка / точка излома', `<input data-p="tu.cut" value="${vv(t.cut)}"><input data-p="tu.brk" value="${vv(t.brk)}"><span class="u">°C</span>`, 'tu')}
  ${fld('Летом τ1', num('tu.sumTau1', t.sumTau1, '°C'), 'tu')}
  <p class="sub" style="margin:12px 0 6px">График таблицей ТСО — приоритетнее формулы, между точками линейная интерполяция</p>
  <div class="tw"><table><thead><tr><th class="r">tн, °C</th><th class="r">τ1, °C</th><th class="r">τ2, °C</th></tr></thead><tbody>
  ${t.table.map((r, i) => `<tr>${r.map((v, j) => `<td><input class="num" data-tb="${i}.${j}" value="${v}"></td>`).join('')}</tr>`).join('')}
  </tbody></table></div></div></section>
  <section class="card"><h2>Требования ТУ</h2><div class="cb">
  ${fld('Схема присоединения отопления', `<select data-s="tu.reqHeat"><option value="independent"${t.reqHeat === 'independent' ? ' selected' : ''}>Независимая</option><option value="dependent"${t.reqHeat === 'dependent' ? ' selected' : ''}>Зависимая</option><option value=""${!t.reqHeat ? ' selected' : ''}>Не задана</option></select>`, 'tu')}
  ${fld('Схема ГВС', `<select data-s="tu.reqGvs"><option value=""${!t.reqGvs ? ' selected' : ''}>Не задана</option><option value="M20"${t.reqGvs === 'M20' ? ' selected' : ''}>Одноступенчатая</option><option value="M21"${t.reqGvs === 'M21' ? ' selected' : ''}>Двухступенчатая смешанная</option></select>`, 'tu')}
  ${fld('Нагрузка по ТУ: отопление / ГВС макс.', `<input data-p="tu.qHeat" value="${vv(t.qHeat)}"><input data-p="tu.qGvs" value="${vv(t.qGvs)}"><span class="u">кВт</span>`, 'tu', 'для сверки с контурами')}
  ${fld('Требования к учёту', txt('tu.meter', t.meter), 'tu')}
  </div></section>
  <section class="card"><h2>Лист схемы <small>основная надпись, ГОСТ Р 21.101 форма 3</small></h2><div class="cb">
  ${fld('Формат', `<select data-s="sheet.format">${opts(FORMATS, sh.format)}</select>`, 'in', 'авто — наименьший по ГОСТ 2.301, куда помещается схема')}
  ${fld('Раскладка', `<select data-s="sheet.rows">${['auto', 'compact', '1', '2'].map(v => [v, ROWS[v]]).map(([v, l]) => `<option value="${v}"${(sh.rows || 'auto') === v ? ' selected' : ''}>${l}</option>`).join('')}</select>`, 'in', 'компактная — ввод в одну линию с первым контуром, остальные ряды под ним; авто — компактная, если схема ложится на обычный для ИТП лист (А2, А1), иначе лучшая из трёх')}
  ${Object.entries(LINE_STYLES).map(([k, [t, vs]]) => fld(t, `<select data-s="sheet.${k}">${Object.entries(vs).map(([v, l]) => `<option value="${v}"${lineStyle(k) === v ? ' selected' : ''}>${l}</option>`).join('')}</select>`, 'in')).join('')}
  ${fld('Организация', txt('sheet.org', sh.org))}
  ${fld('Разработал', txt('sheet.dev', sh.dev))}
  ${fld('Проверил', txt('sheet.chk', sh.chk))}
  ${fld('Нормоконтроль', txt('sheet.nk', sh.nk))}
  ${fld('ГИП', txt('sheet.gip', sh.gip))}
  </div></section></div>`;
};
const CITIES = ['Хабаровск', 'Владивосток', 'Комсомольск-на-Амуре', 'Благовещенск', 'Южно-Сахалинск'];
const sel2 = (i, k, list, v) => `<select class="ci" data-c="${i}.${k}">${opts(list, v)}</select>`;
P.circuits = () => {
  const cf = D().cfg;
  const rows = D().circuits.map((c, i) => { const k = hyd(c); return `<tr class="${S.circuit === c.id ? 'on' : ''}" data-circ="${c.id}">
    <td class="stick" style="min-width:250px"><input class="ci w" style="width:100%;font-weight:600" data-c="${i}.name" value="${esc(c.name)}"><div class="sub" style="padding-left:6px">${c.id} · ${sel2(i, 'type', Object.keys(MAP.type), c.type)}</div></td>
    <td class="r bl"><input class="ci" data-c="${i}.q" value="${plain(c.q, 1)}"></td>
    <td class="r"><input class="ci" style="width:44px" data-c="${i}.t1" value="${c.t1}">/<input class="ci" style="width:44px" data-c="${i}.t2" value="${c.t2}"></td>
    <td class="r calcv" title="G = 3,6 · Q / (c · Δt) = 3,6 · ${c.q} / (4,19 · ${c.t1 - c.t2})">${fmt(k.g, 2)}</td>
    <td><div class="pcell">${pipeSw(c.pipes)}<input class="ci w" style="width:84px" data-c="${i}.pipes" value="${esc(c.pipes)}"></div></td>
    <td class="r bl"><input class="ci" data-c="${i}.dp" value="${plain(c.dp, 1)}"></td>
    <td class="r"><input class="ci" data-c="${i}.h" value="${plain(c.h, 1)}"></td>
    <td class="r"><input class="ci" data-c="${i}.v" value="${plain(c.v, 0)}"></td>
    <td class="r"><input class="ci" style="width:52px" data-c="${i}.pa" value="${c.pa == null ? '' : plain(c.pa, 2)}" title="Допустимое рабочее давление системы: по нему — давление настройки предохранительного клапана и бак"></td>
    <td class="r" title="по скорости воды ≤ ${fmt(cf.v)} м/с">${Number.isFinite(k.dn) ? k.dn : '—'}<span class="pre">предв.</span></td>
    <td class="r calcv" title="v = G / (ρ · π · DN² / 4)">${fmt(k.v, 2)}</td>
    <td class="bl">${sel2(i, 'conn', Object.keys(MAP.conn), c.conn)}</td>
    <td>${sel2(i, 'hx', Object.keys(MAP.hx), c.hx)}</td>
    <td>${sel2(i, 'pump', Object.keys(MAP.pump), c.pump)}</td>
    <td class="nw"><button class="ib" data-mv="${i}:-1" title="Выше: порядок контуров на схеме"${!i || approved() ? ' disabled' : ''}>↑</button><button class="ib" data-mv="${i}:1" title="Ниже"${i === D().circuits.length - 1 || approved() ? ' disabled' : ''}>↓</button><button class="ib" data-cp="${i}" title="Копировать контур"${D().circuits.length >= 6 || approved() ? ' disabled' : ''}>⧉</button> <button class="link" data-del="${i}"${approved() ? ' disabled' : ''}>Удалить</button></td></tr>`; }).join('');
  return `<div class="ph"><div><h1>Контуры</h1><p>До 6 вторичных контуров. Щелчок по строке — схема приближается к модулю контура, остальное гаснет (Esc — весь лист). ↑↓ — порядок на схеме, ⧉ — копия. Ctrl+V таблицы из Excel — вставка контуров.</p></div>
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
  const calcRow = (lbl, key, row, hint = '') => { const v = elValue(key, row); return fld(lbl, v ? `<span class="ev" style="margin-left:auto">${calcOut(esc(v.value.replace(/ [^ ]+$/, '')), esc(v.value.split(' ').at(-1)))}</span>` : '<span class="muted" style="margin-left:auto">—</span>', v ? v.src : 'none', hint || (v?.formula || '')); };
  const zone2 = !two ? '' : `<section class="card"><h2>${esc(z.name)} <small>свой теплообменник, циркуляция и подача холодной воды</small></h2><div class="cb">
  ${fld('Наименование зоны', txt('gvs.z2.name', z.name))}
  ${fld('Нагрузка максимальная / средняя', `<input data-p="gvs.z2.qmax" value="${vv(z.qmax)}"><input data-p="gvs.z2.qavg" value="${vv(z.qavg)}"><span class="u">кВт</span>`, 'in', 'по разделу ВК')}
  ${fld('Теплопотери циркуляции', num('gvs.z2.circ', z.circ, 'кВт'))}
  ${fld('Потери циркуляции в системе', num('gvs.z2.dpCirc', vv(z.dpCirc), 'кПа'), 'in', 'по разделу ВК — для напора насоса циркуляции')}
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
  ${fld('Потери циркуляции в системе', num('gvs.dpCirc', vv(g.dpCirc), 'кПа'), 'in', 'по разделу ВК — для напора насоса циркуляции')}
  ${fld('Нагрузка Qмакс включает теплопотери циркуляции', `<select data-s="gvs.inclCirc"><option value="1"${g.inclCirc ? ' selected' : ''}>Да (СП 30)</option><option value=""${g.inclCirc ? '' : ' selected'}>Нет — добавить к ТО</option></select>`)}
  ${fld('Требуемый напор ГВС', num('gvs.hreq', g.hreq, 'м'), 'in', 'на выходе из ИТП, по разделу ВК')}
  ${fld('Расход горячей воды', calcOut(fmt(gg, 2), 'т/ч'), 'calc', '3,6 · Qмакс / (c · (tг − tх))')}
  ${fld('Расход циркуляции', calcOut(fmt(gc, 2), 'т/ч'), 'calc', '3,6 · Qц / (c · 10 °C)')}
  ${fld('Циркуляционные насосы ГВС', `<select data-s="gvs.circPump">${opts(PUMPS, g.circPump)}</select>`)}
  </div></section>
  ${zone2}
  <section class="card"><h2>Холодная вода и температуры</h2><div class="cb">
  ${fld('Температура ГВС у теплообменника', num('gvs.th', g.th, '°C'), 'ref', 'СанПиН 1.2.3685-21')}
  ${fld('Холодная вода зимой / летом', `<input data-p="gvs.tcw" value="${vv(g.tcw)}"><input data-p="gvs.tcs" value="${vv(g.tcs)}"><span class="u">°C</span>`, 'ref')}
  ${fld('Напор ХВС на вводе: гарантированный / наибольший', `<input data-p="gvs.hcw" value="${vv(g.hcw)}"><input data-p="gvs.hcwMax" value="${g.hcwMax ?? ''}"><span class="u">м</span>`, 'tu', 'наибольший — для Pнастр предохранительных клапанов и шкал')}
  ${fld('Термическая дезинфекция', `<select data-s="gvs.dis"><option value="1"${g.dis ? ' selected' : ''}>Требуется</option><option value=""${g.dis ? '' : ' selected'}>Не требуется</option></select>`)}
  ${fld('Принятая схема ГВС', `<span style="margin-left:auto">${esc(decided('scheme.gvs'))}</span>`, D().dec['scheme.gvs'] ? 'in' : 'calc', 'можно переопределить на шаге «Схема»')}
  </div></section></div>`;
};
const LVL = {e: 'Ошибка', w: 'Внимание', o: 'Выполнено', n: 'Сведения'};
const chkRow = ([l, t, p, go, path]) => `<div class="chk"><span class="lvl ${l}">${LVL[l]}</span><div><b style="font-weight:500">${esc(t)}</b><p>${esc(p)}</p></div>${go ? (path ? `<button class="link" data-gof="${path}">Перейти</button>` : `<button class="link" data-go="${go}">Перейти</button>`) : '<span></span>'}</div>`;
P.check = () => {
  const g = S.gen, all = [...checks(), ...calcNotes()].map(x => [x[0], chkRow(x)]);
  if (g.state === 'ok') all.push(...g.checks.map(x => [x.ok ? 'o' : 'e', `<div class="chk"><span class="lvl ${x.ok ? 'o' : 'e'}">${x.ok ? 'Выполнено' : 'Ошибка'}</span><div><b style="font-weight:500">${esc(x.check)}</b>${[...x.errors.slice(0, 6), ...x.warnings.slice(0, 4)].map(m => `<p>${esc(m)}</p>`).join('')}</div><span></span></div>`]));
  else all.push([g.state === 'error' ? 'e' : 'n', `<div class="chk"><span class="lvl ${g.state === 'error' ? 'e' : 'n'}">Нет схемы</span><div>${esc((g.msg || 'Схема ещё собирается').replace('|', ': '))}</div><span></span></div>`]);
  const of = l => all.filter(x => x[0] === l).map(x => x[1]), sec = (t, L) => L.length ? `<section class="card"><h2>${t} <small>${L.length}</small></h2>${L.join('')}</section>` : '';
  const e = of('e'), w = of('w'), o = of('o');
  return `<div class="ph"><div><h1>Проверки</h1><p>Исходные данные (ТЗ 3.6), предварительный расчёт и схема (ТЗ 7.4). Всё пересчитывается само; «Перейти» — к месту, где исправить.</p></div></div>
  ${sec('Нужно исправить', e)}${D().review.length || S.role === 'gip' ? reviewSection() : ''}${sec('Нужно проверить', w)}
  ${e.length || w.length ? '' : '<div class="banner o"><b>Замечаний нет</b></div>'}${sec('К сведению', of('n'))}
  <details class="card dn"${S.doneOpen ? ' open' : ''}><summary>Выполнено: ${o.length}</summary>${o.join('')}</details>`;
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
  </tbody></table></section>${cmpSection()}`;
};
P.calc = () => {
  TR.clear(); trN = 0;
  const R = calc(S.regime), cf = D().cfg;
  const row = x => {
    if (x.off) return `<tr><td>${esc(x.c.name)}</td><td colspan="10" class="muted">Отопление в летнем режиме не работает</td></tr>`;
    const c = x.c, bad = x.a < cf.auth;
    return `<tr data-circ="${c.id}" class="${S.circuit === c.id ? 'on' : ''}"><td style="min-width:190px"><b style="font-weight:500">${esc(c.name)}</b><div class="sub">${esc(c.pipes)} · ${x.dep ? (x.con === 'direct' ? 'прямое присоединение' : 'насос смешения') : `ТО ${esc(c.hx)}`}</div></td>
    <td class="r">${T(x.Q, 0, 'кВт', {title: 'Тепловая нагрузка в режиме', f: 'Q = Qр · (tв − tн) / (tв − tн.р)', s: `Q = ${fmt(c.q, 0)} · (20 − (${fmt(x.tn, 0)})) / (20 − (${D().project.tout})) = ${fmt(x.Q, 1)} кВт`, src: [['Расчётная нагрузка', `${fmt(c.q, 0)} кВт`, 'ОВ'], ['tн режима', `${fmt(x.tn, 0)} °C`, 'ТУ'], ['tв', '20 °C', 'допущение']]})}</td>
    <td class="r">${T(x.s1, 1, '°C', {title: 'Температура подачи вторичного контура', f: 't11 = tв + Δt′·Q̄<sup>0,8</sup> + 0,5·θ′·Q̄', s: `t11 = 20 + ${fmt(x.dtp, 1)}·${fmt(x.qb, 3)}<sup>0,8</sup> + 0,5·${fmt(x.th, 0)}·${fmt(x.qb, 3)} = ${fmt(x.s1, 1)} °C`, src: [['График контура', `${c.t1}/${c.t2} °C`, 'ОВ'], ['Q̄ режима', fmt(x.qb, 3), 'расчёт']]})} / ${fmt(x.s2, 1)}</td>
    <td class="r ${x.retBad ? 'bad' : ''}" title="${x.retBad ? 'Возврат в сеть выше графика ТСО' : ''}">${fmt(x.tau1, 0)} / ${T(x.tau2, 1, '°C', {title: 'Температура сетевой воды после ТО', f: x.dep ? 'τ2 = t21: в сеть уходит вода системы' : 'τ2 = t21 + δmin', s: x.dep ? `τ2 = ${fmt(x.tau2, 1)} °C` : `τ2 = ${fmt(x.s2, 1)} + ${cf.dmin} = ${fmt(x.tau2, 1)} °C`, note: `По графику ТСО τ2 = ${fmt(x.tbl2, 1)} °C.${x.retBad ? ' Возврат в сеть выше графика — согласуйте с ТСО или снизьте t2 контура.' : ''}`, src: [['t21', `${fmt(x.s2, 1)} °C`, 'расчёт'], ['δmin', `${cf.dmin} °C`, 'настройка']]})}</td>
    <td class="r">${T(x.G2, 2, 'т/ч', {title: 'Расход во вторичном контуре', f: 'G = 3,6 · Q / (c · (t11 − t21))', s: `G = 3,6 · ${fmt(x.Q, 1)} / (4,19 · (${fmt(x.s1, 1)} − ${fmt(x.s2, 1)})) = ${fmt(x.G2, 2)} т/ч`, src: [['Q режима', `${fmt(x.Q, 1)} кВт`, 'расчёт']]})}</td>
    <td class="r bl">${T(x.G1, 2, 'т/ч', {title: 'Расход сетевой воды через ТО', f: 'G = 3,6 · Q / (c · (τ1 − τ2))', s: `G = 3,6 · ${fmt(x.Q, 1)} / (4,19 · (${fmt(x.tau1, 0)} − ${fmt(x.tau2, 1)})) = ${fmt(x.G1, 2)} т/ч`, src: [['τ1 по графику', `${fmt(x.tau1, 0)} °C`, 'ТУ'], ['τ2', `${fmt(x.tau2, 1)} °C`, 'расчёт']]})}</td>
    ${x.dep ? '<td class="r muted" colspan="2">без теплообменника</td>' : `<td class="r">${T(x.L, 1, '°C', {title: 'Среднелогарифмический температурный напор', f: 'Δtср = (Δtб − Δtм) / ln(Δtб / Δtм)', s: `Δtср = (${fmt(x.db, 1)} − ${fmt(x.dm, 1)}) / ln(${fmt(x.db, 1)} / ${fmt(x.dm, 1)}) = ${fmt(x.L, 2)} °C`, src: [['Δtб', `${fmt(x.db, 1)} °C`, 'расчёт'], ['Δtм', `${fmt(x.dm, 1)} °C`, 'расчёт']]})}</td>
    <td class="r">${T(x.F, 1, 'м²', {title: 'Площадь теплообменника (оценка)', f: 'F = Q<sub>ед</sub> / (k · Δtср) · (1 + z)', s: `F = ${fmt(x.Qu * 1000, 0)} / (${cf.k} · ${fmt(x.L, 2)}) · (1 + ${fmt(cf.z / 100, 2)}) = ${fmt(x.F, 2)} м²`, note: 'Окончательная площадь — по расчёту производителя (опросный лист).', src: [['k', `${cf.k} Вт/(м²·К)`, 'настройка'], ['z', `${cf.z} %`, 'настройка']]})}<span class="pre">предв.</span></td>`}
    <td class="r bl">${T(x.Kvs, 1, 'м³/ч', {title: 'Kvs регулирующего клапана (подбор в Р1)', f: 'Kv ≤ Q / √(Δp/100), Q = G/ρ; Δp ≥ max(Δpкл.мин, a/(1 − a) · Δpпрочие); Kvs — ближайший меньший из ряда. В других режимах — тот же Kvs', s: `Kv ≤ ${fmt(x.kvMax, 2)} → Kvs ${fmt(x.Kvs, 1)}${x.kPick ? ' (принят в подборе)' : ''}; в режиме Q = ${fmt(x.Q1, 2)} м³/ч, Δp = 100 · (Q/Kvs)² = ${fmt(x.dpv, 1)} кПа`, src: [['Потери на клапане, не менее', `${cf.dpValve} кПа`, 'настройка'], ['Авторитет, не менее', fmt(cf.auth, 2), 'настройка']]})}</td>
    <td class="r ${bad ? 'bad' : ''}">${T(x.a, 2, '', {title: 'Авторитет регулирующего клапана', f: x.dep ? `a = Δpкл / (Δpкл + Δpсист + ΔpИТП${x.st1 ? ' + ΔpI ст.' : ''})` : `a = Δpкл / (Δpкл + ΔpТО + ΔpИТП${x.st1 ? ' + ΔpI ст.' : ''})`, s: `a = ${fmt(x.dpv, 1)} / (${fmt(x.dpv, 1)} + ${fmt(x.rest - x.itp - x.st1, 0)} + ${fmt(x.itp, 1)}${x.st1 ? ` + ${fmt(x.st1, 1)}` : ''}) = ${fmt(x.a, 2)}`, note: bad ? `Меньше ${fmt(cf.auth, 2)}: уменьшите Kvs или увеличьте потери на клапане.` : '', src: [x.dep ? ['Δpсист', `${fmt(c.dp, 0)} кПа`, 'ОВ'] : ['ΔpТО', `${cf.dpHx} кПа`, 'настройка'], ['ΔpИТП', `${fmt(x.itp, 1)} кПа`, itpSrc(c.id, 'net')], ...(x.st1 ? [['I ступень ГВС на обратной воде', `${fmt(x.st1, 1)} кПа`, 'расчёт']] : [])]})}</td>
    <td class="r bl">${x.con === 'direct' ? '<span class="muted">без насоса</span></td></tr>' : `${T(x.H, 1, 'м', {title: x.dep ? 'Напор насоса смешения' : 'Напор циркуляционного насоса', f: x.dep ? 'H = Δpсист / 9,81 + 3 м (СП 510.1325800, п. 8.3.4)' : 'H = (Δpсист + ΔpТО + ΔpИТП) / 9,81 · (1 + запас)', s: x.dep ? `H = ${c.dp} / 9,81 + 3 = ${fmt(x.H, 2)} м` : `H = (${c.dp} + ${cf.dpHx} + ${fmt(x.itpS, 1)}) / 9,81 · (1 + ${fmt(cf.pmarg / 100, 2)}) = ${fmt(x.H, 2)} м`, src: [['Сопротивление системы', `${c.dp} кПа`, 'ОВ'], ...(x.dep ? [] : [['ΔpИТП', `${fmt(x.itpS, 1)} кПа`, itpSrc(c.id, 'sec')]])]})}<span class="pre">предв.</span></td></tr>`}`;
  };
  const cfgNum = (k, lbl, u, hint = '') => fld(lbl, num('cfg.' + k, cf[k], u), 'cfg', hint);
  const cfgAll = () => CFG_FIELDS.map(([k, l, u, h]) => cfgNum(k, l, u, h)).join('');
  return `<div class="ph"><div><h1>Расчёт</h1><p>Нажмите подчёркнутое число — формула, подстановка и источники. Упрощённые формулы до подключения расчётного ядра; те же формулы дают параметры элементов схемы.</p></div></div>
  <section class="card"><div class="bar"><div class="tabs">${Object.entries(REG).map(([k, v]) => `<button class="${k === S.regime ? 'on' : ''}" data-reg="${k}">${v.n}</button>`).join('')}</div></div>
  <div class="tw"><table style="min-width:1100px"><thead>
  <tr class="grp"><th></th><th colspan="4">Нагреваемая сторона</th><th colspan="3" class="bl">Теплообменник</th><th colspan="2" class="bl">Регулирующий клапан</th><th class="bl">Насос</th></tr>
  <tr><th>Контур</th><th class="r">Q, кВт</th><th class="r">t11/t21, °C</th><th class="r">τ1/τ2, °C</th><th class="r">G втор., т/ч</th><th class="r bl">G сети, т/ч</th><th class="r">Δtср, °C</th><th class="r">F, м²</th><th class="r bl">Kvs</th><th class="r">Авторитет</th><th class="r bl">H, м</th></tr></thead>
  <tbody>${R.map(row).join('')}</tbody></table></div></section>
  <section class="card" style="max-width:720px"><h2>Настройки расчёта <small>общие для расчёта и параметров элементов схемы</small></h2><div class="cb">
  ${cfgAll()}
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
      body += `<tr data-pos="${esc(r.pos)}"${S.hlPos === r.pos ? ' class="on" id="hlRow"' : ''}><td class="r" style="font-weight:600">${r.pos}</td><td><div>${esc(r.name)}</div>${r.summary ? `<div class="sub">${esc(r.summary)}</div>` : ''}</td><td>${esc(r.marka || '—')}</td>
        <td class="r">${r.qty}</td><td>${esc(r.unit)}</td><td><span class="pill ${st[1]}">${st[0]}</span></td></tr>`;
    }
    body = `<table style="min-width:900px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Наименование и техническая характеристика</th><th>Тип, марка</th><th class="r">Кол.</th><th>Ед.</th><th style="width:140px">Подбор</th></tr></thead><tbody>${body}</tbody></table>`;
  } else {
    for (const r of show) {
      const all = (r.calc?.groups || []).flatMap(gr => gr.rows.map(x => ({...x, gr: gr.name})));
      all.forEach((x, i) => { body += `<tr data-pos="${esc(r.pos)}">${i ? '<td></td>' : `<td class="r" style="font-weight:600">${r.pos}</td>`}<td class="sub">${i && all[i - 1].gr === x.gr ? '' : esc(x.gr)}</td><td>${esc(x.name)}</td><td class="r ${x.bad ? 'bad' : ''}" style="font-weight:600">${SchemeView.numUnit(x.value)}</td><td>${x.src === 'in' ? '<span class="muted">ввод</span>' : chip(x.src)}</td><td class="sub">${esc(x.formula)}</td></tr>`; });
    }
    body = `<table style="min-width:1000px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Группа</th><th>Параметр</th><th class="r">Значение</th><th>Источник</th><th>Как получено</th></tr></thead><tbody>${body}</tbody></table>`;
  }
  const er = S.exportRes, ol = S.olRes, F = [['all', 'Все'], ['none', 'Нет данных'], ['pre', 'Предварительно'], ['ok', 'Подобрано']];
  const it = readiness(), left = it.filter(x => x[0] !== 'o'), stop = left.filter(x => x[0] === 'e').length, ready = it.filter(x => x[0] === 'o');
  const cnt1 = [...REL, ...TASK].filter(([k]) => relOn(k)).length;
  return `<div class="ph"><div><h1>Выпуск</h1><p class="keep">Отмеченное попадёт в одну папку: шифр, версия, дата.</p></div>
    <button class="btn" data-ans${approved() ? ' disabled' : ''} title="Заполненный производителями файл опросных листов — со сверкой с расчётом">Загрузить ответы…</button>
    <button class="btn pri" data-release${stop || !cnt1 ? ' disabled' : ''} title="${stop ? 'Сначала устраните пункты «Блокирует»' : 'Собрать отмеченные документы в одну папку'}">Выпустить отмеченное: ${cnt1}…</button></div>
  ${relBanner()}
  <div class="vg"><section class="card"><h2>Документы</h2>${relList(blk)}</section>
    <div><section class="card"><h2>${left.length ? 'Обратите внимание' : 'Всё готово'} <small>${ready.length} из ${it.length} готово</small></h2>${left.map(rdRow).join('')}
      <details class="dn"${S.doneOpen ? ' open' : ''}><summary>Готово: ${ready.length}</summary>${ready.map(rdRow).join('')}</details></section></div></div>
  ${repBanner()}
  ${docs10()}
  ${blk ? `<div class="banner w"><b>Документы пока не собрать</b><span>${g.state !== 'ok' ? 'Схема не собрана — см. панель схемы.' : 'Есть ошибки в исходных данных — см. «Проверки».'}</span></div>` : ''}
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
    <div class="tw" data-eng>${body}</div>
    <div class="note" style="padding:0 14px 12px">Серая строка под наименованием — расчётные параметры позиции; полностью — на вкладке «Расчётные параметры» и в XLSX на одноимённом листе.</div></section>`;
};

/* ---------- ввод чисел: выражения и единицы (7 кгс/см², 2×180+40, 0,33 Гкал/ч) ---------- */
const UCONV = {   // целевая единица → множители единиц ввода (ключи — без пробелов и точек, в нижнем регистре)
  'мпа': {'мпа': 1, 'кгс/см²': 0.0980665, 'кгс': 0.0980665, 'ат': 0.0980665, 'атм': 0.101325, 'бар': 0.1, 'bar': 0.1, 'кпа': 0.001, 'мводст': 0.00980665, 'мвс': 0.00980665, 'м': 0.00980665},
  'кпа': {'кпа': 1, 'мпа': 1000, 'бар': 100, 'bar': 100, 'кгс/см²': 98.0665, 'мводст': 9.80665, 'мвс': 9.80665, 'м': 9.80665, 'па': 0.001},
  'м': {'м': 1, 'мводст': 1, 'мвс': 1, 'кпа': 1 / 9.80665, 'мпа': 101.972, 'бар': 10.1972, 'кгс/см²': 10},
  'квт': {'квт': 1, 'мвт': 1000, 'вт': 0.001, 'гкал/ч': 1163, 'гкал/час': 1163, 'ккал/ч': 0.001163, 'ккал/час': 0.001163, 'мкал/ч': 1.163},
  'л': {'л': 1, 'м³': 1000},
  'м³/ч': {'м³/ч': 1, 'л/с': 3.6, 'л/ч': 0.001, 'т/ч': 1},
  'т/ч': {'т/ч': 1, 'м³/ч': 1, 'кг/ч': 0.001, 'кг/с': 3.6},
  'кгс/см²': {'кгс/см²': 1, 'кгс': 1, 'ат': 1, 'мпа': 10.1972, 'бар': 1.01972, 'кпа': 0.0101972, 'мводст': 0.1, 'м': 0.1},
  'мводст': {'мводст': 1, 'м': 1, 'мвс': 1, 'мпа': 101.972, 'кгс/см²': 10, 'бар': 10.1972, 'кпа': 0.101972}
};
const unorm = u => String(u || '').toLowerCase().replace(/[\s.]/g, '').replace(/2/g, '²').replace(/3/g, '³').replace('м²/ч', 'м³/ч');
function evalExpr(src) {
  const s = src.replace(/\s/g, ''), t = s.match(/\d+(?:\.\d+)?|[-+*/()]/g);
  if (!t || t.join('') !== s) return null;
  let i = 0;
  const peek = () => t[i], next = () => t[i++];
  const prim = () => { const x = next(); if (x === '(') { const v = sum(); if (next() !== ')') throw 0; return v; } if (x === '-') return -prim(); if (x === '+') return prim(); const v = parseFloat(x); if (!Number.isFinite(v)) throw 0; return v; };
  const prod = () => { let v = prim(); while (peek() === '*' || peek() === '/') { const op = next(), r = prim(); v = op === '*' ? v * r : v / r; } return v; };
  const sum = () => { let v = prod(); while (peek() === '+' || peek() === '-') { const op = next(), r = prod(); v = op === '+' ? v + r : v - r; } return v; };
  try { const v = sum(); return i === t.length && Number.isFinite(v) ? v : null; } catch { return null; }
}
/** Число из ввода: выражение и, если указана, единица — переводится в единицу поля (target). */
function parseQty(text, target = '') {
  let s = String(text ?? '').trim().replace(/\u00a0/g, ' ');
  if (!s) return null;
  let k = 1;
  const m = /^(.*?[\d)])\s*([a-zа-яё°][^\d()+*×·]*[23²³]?)$/i.exec(s);
  if (m) {
    const u = unorm(m[2]), tg = unorm(target);
    if (u !== tg) { const f = UCONV[tg]?.[u]; if (f === undefined) return null; k = f; }
    s = m[1];
  }
  const v = evalExpr(s.replace(/(\d) (?=\d{3}\b)/g, '$1').replace(/,/g, '.').replace(/[×·]/g, '*').replace(/[−–]/g, '-'));
  return v === null ? null : v * k;
}
const plain = (x, d = 6) => x == null || !Number.isFinite(+x) ? '' : String(+(+x).toFixed(d)).replace('.', ',');
const COLU = {q: 'кВт', dp: 'кПа', h: 'м', v: 'л', pa: 'МПа', t1: '°C', t2: '°C'};
const unitOf = e => e.dataset.c ? COLU[e.dataset.c.split('.')[1]] || '' : e.dataset.tb ? '°C' : e.closest('.vin')?.querySelector('.u')?.textContent.trim() || '';
const isNumIn = e => e?.matches?.('input[data-p],input[data-pp],input[data-pq],input[data-tb],input[data-eqn]') || (e?.matches?.('input[data-c]') && e.dataset.c.split('.')[1] in COLU);
const focusKey = el => { for (const a of ['p', 's', 'pp', 'pq', 'c', 'tb', 'n', 'b', 'eq']) if (el?.dataset?.[a] !== undefined) return `[data-${a}="${CSS.escape(el.dataset[a])}"]`; return null; };
const pageInputs = () => [...$('#page').querySelectorAll('input:not([type=checkbox]):not(:disabled),select:not(:disabled)')];
function showTip(anchor, html, below = true) {
  const t = $('#tip'); t.innerHTML = html; t.hidden = false;
  const r = anchor.getBoundingClientRect(), w = t.offsetWidth;
  t.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + 'px';
  t.style.top = (below ? r.bottom + 6 : r.top - t.offsetHeight - 6) + 'px';
}
const hideTip = () => { $('#tip').hidden = true; };
function bindSmartInputs(pg) {
  pg.addEventListener('focusin', e => { if (e.target.matches('input')) e.target._orig = e.target.value; });
  pg.addEventListener('focusout', e => { if (isNumIn(e.target)) hideTip(); });
  pg.addEventListener('input', e => {
    const el = e.target; if (!isNumIn(el)) return;
    const s = el.value.trim();
    if (!s || /^[−-]?\d+(?:[.,]\d+)?$/.test(s)) { hideTip(); el.classList.remove('inv'); return; }
    const u = unitOf(el), v = parseQty(s, u);
    el.classList.toggle('inv', v === null);
    showTip(el, v === null ? 'Не понял значение: выражение или единица не распознаны' : `= <b>${plain(v, 3)}</b> ${esc(u)}`);
  });
  pg.addEventListener('keydown', e => {
    const el = e.target;
    if (!el.matches('input,select') || e.ctrlKey || e.altKey) return;
    if (e.key === 'Escape' && el._orig !== undefined && el.matches('input')) { el.value = el._orig; el.classList.remove('inv'); hideTip(); e.stopPropagation(); el.blur(); return; }
    if (e.key === 'Enter' && !el.matches('textarea')) {
      e.preventDefault();
      const list = pageInputs(), nk = focusKey(list[list.indexOf(el) + 1]);
      el.blur();
      if (nk) { const n = $('#page').querySelector(nk); n?.focus(); n?.select?.(); }
      return;
    }
    if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && isNumIn(el)) {
      const v = parseQty(el.value, unitOf(el)); if (v === null) return;
      e.preventDefault();
      const d = (String(el.value).split(/[.,]/)[1] || '').replace(/\D.*$/, '').length, step = 10 ** -d * (e.shiftKey ? 10 : 1);
      el.value = plain(v + (e.key === 'ArrowUp' ? step : -step), d);
      el.dispatchEvent(new Event('change'));
      const n = $('#page').querySelector(focusKey(el)); if (n && n !== document.activeElement) n.focus();
    }
  });
}

/* ---------- отмена, повтор и журнал правок ---------- */
const snap = () => { const {log, review, versions, tasks, calcSnap, ...rest} = D(); return JSON.stringify(rest); };
function flat(o, pre = '', out = {}) {
  if (o && typeof o === 'object') { for (const [k, v] of Object.entries(o)) flat(v, pre ? `${pre}.${k}` : k, out); }
  else out[pre] = o;
  return out;
}
const CIRC_COL = {name: 'наименование', q: 'нагрузка, кВт', t1: 't подачи', t2: 't обратки', dp: 'Δp системы, кПа', h: 'отметка, м', v: 'объём, л', pa: 'Pдоп, МПа', pipes: 'трубы', conn: 'присоединение', hx: 'теплообменники', pump: 'насосы', type: 'тип', id: 'обозначение'};
const EQ_NAME = {MARKA: 'марка', ZAVOD: 'изготовитель', MASSA: 'масса', PRIM: 'примечание', INFO: 'сведения', F: 'F', G: 'Q', H: 'H', N: 'N', KVS: 'Kvs', DN: 'DN', DP_SET: 'уставка', PSET: 'Pнастр', V: 'V', DIAP: 'шкала', PREDV: 'предварительный подбор', NOM: 'номинал Q:H', QH: 'характеристика', Z: 'z', GAB: 'габариты'};
function pathLabel(p, d, idx) {
  const ks = p.split('.');
  if (ks[0] === 'circuits') return `${d.circuits[+ks[1]]?.id || 'Контур'} · ${CIRC_COL[ks[2]] || ks[2]}`;
  if (ks[0] === 'equipment') return `Подбор ${ks[1]}.${ks[2]} · ${EQ_NAME[ks[3]] || ks[3]}`;
  if (ks[0] === 'dec') return `Решение ${ks[1]}.${ks[2]}`;
  if (ks[0] === 'shifts') return 'Положение на схеме';
  if (ks[0] === 'room') return 'Помещение ИТП';
  if (ks[0] === 'pipeLen') return `Длина трубы ${p.split('.').slice(1).join('.').split('|')[0]}`;
  if (ks[0] === 'meters') return 'Диапазон расходомера';
  if (ks[0] === 'revisions') return 'Изменение после выпуска';
  if (ks[0] === 'tu' && ks[1] === 'table') return `График ТСО, строка ${+ks[2] + 1}`;
  const f = (idx || fieldIndex()).find(x => x.path === p || p.startsWith(x.path + '.'));
  if (f) return f.label + (/\.\d$/.test(p) && f.path !== p ? ` (${['расч.', 'мин.', 'макс.'][+ks.at(-1)]})` : '');
  return p;
}
const show = v => v === null || v === undefined || v === '' ? '—' : typeof v === 'number' ? plain(v, 3) : typeof v === 'boolean' ? (v ? 'да' : 'нет') : String(v);
function logDiff(a, b, why) {
  const out = [];
  if (a.circuits.length !== b.circuits.length) {
    const ia = new Set(a.circuits.map(c => c.id)), ib = new Set(b.circuits.map(c => c.id));
    for (const c of b.circuits) if (!ia.has(c.id)) out.push({w: `Контур ${c.id} «${c.name}»`, a: '—', b: 'добавлен'});
    for (const c of a.circuits) if (!ib.has(c.id)) out.push({w: `Контур ${c.id} «${c.name}»`, a: 'был', b: 'удалён'});
  }
  const fa = flat(a), fb = flat(b), keys = new Set([...Object.keys(fa), ...Object.keys(fb)]), idx = fieldIndex(), skipC = out.length > 0;
  for (const k of keys) {
    if (fa[k] === fb[k] || (skipC && k.startsWith('circuits.'))) continue;
    out.push({w: pathLabel(k, fa[k] === undefined ? b : a, idx), a: show(fa[k]), b: show(fb[k])});
  }
  if (!out.length) return;
  const t = Date.now(), r = S.role === 'gip' ? 'ГИП' : 'Инженер', log = D().log;
  if (out.length > 6) log.push({t, r, w: why || 'Изменения', a: '', b: `${out.length} знач.: ${out.slice(0, 4).map(x => x.w).join('; ')}…`});
  else for (const x of out) log.push({t, r, ...x, ...(why ? {y: why} : {})});
  if (log.length > 500) log.splice(0, log.length - 500);
}
function resetHistory() { S.undo = []; S.redo = []; S.cur = snap(); S.prevGen = null; }
function travel(from, to, label) {
  if (approved() || !from.length) return;
  const prev = from.pop(); to.push(S.cur);
  const {log, review, versions, tasks, calcSnap} = D(), was = JSON.parse(S.cur);
  S.d = {...JSON.parse(prev), log, review, versions, tasks, calcSnap};
  logDiff(was, JSON.parse(prev), label);
  S.cur = prev; S.dirty = true; S.exportRes = S.olRes = null;
  scheduleGen(); render(); toast(label);
}
const undo = () => travel(S.undo, S.redo, 'Отменено');
const redo = () => travel(S.redo, S.undo, 'Повторено');
function openLog() {
  const L = D().log.slice().reverse();
  let day = '';
  $('#dT').textContent = 'Журнал правок';
  $('#dB').innerHTML = `<p class="sub" style="margin-top:0">Версия ${D().ver}. Хранится в файле проекта, последние 500 правок. Ctrl+Z — отменить, Ctrl+Y — повторить.</p>` + (L.length ? L.map(x => {
    const dt = new Date(x.t), d = dt.toLocaleDateString('ru-RU'), h = dt.toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit'});
    const head = d !== day ? `<div class="lgd">${d}</div>` : ''; day = d;
    return `${head}<div class="lg"><span class="sub">${h}</span><div><div>${esc(x.w)}</div><div class="sub">${esc(x.r)}${x.y ? ' · ' + esc(x.y) : ''}</div></div><span class="lv">${x.a ? `${esc(x.a)} → ` : ''}<b>${esc(x.b)}</b></span></div>`;
  }).join('') : '<p class="muted">Правок пока нет.</p>');
  $('#drawer').classList.add('open');
}

/* ---------- предупреждения у поля ---------- */
const pathOf = html => { const m = /data-(p|s|n|b|pp|pq)="([^"]+)"/.exec(html); if (!m) return ''; return m[1] === 'pp' ? 'tu.' + m[2].split('.')[0] : m[1] === 'pq' ? 'tu.' + m[2] : m[2]; };
function warnPath(w, module) {
  const ci = id => D().circuits.findIndex(c => c.id === id);
  const cid = /^Контур (C\d+)/.exec(w)?.[1] || (module && /^C\d+$/.test(module) ? module : null);
  if (cid && ci(cid) >= 0) { const i = ci(cid); if (/возврат/i.test(w)) return `circuits.${i}.t2`; if (/предохранительн|Бак|выше допустимого/.test(w)) return `circuits.${i}.pa`; if (/ниже статики/.test(w)) return `circuits.${i}.h`; if (/сопротивления системы/.test(w)) return `circuits.${i}.dp`; if (/рисоединен/.test(w)) return `circuits.${i}.conn`; }
  const z2 = module === 'GVS2' || w.startsWith(D().gvs.z2.name);
  if (/напора ХВС/.test(w)) return z2 ? 'gvs.z2.hreq' : 'gvs.hcw';
  if (/давления от насосной/.test(w)) return 'gvs.z2.extP';
  if (/расход от насосной/.test(w)) return 'gvs.z2.extG';
  if (/обратн\S* вод\S* отопления|I ступень/.test(w)) return 'cfg.tGvsRet';
  if (/располагаемого напора/.test(w)) return 'tu.p1';
  return null;
}
function fieldIssues() {
  const m = {}, add = (p, l, t) => { const a = (m[p] ||= []); if (!a.some(x => x[1] === t)) a.push([l, t]); };
  for (const [l, , p, , path] of checks()) if (path && (l === 'e' || l === 'w')) add(path, l, p);
  const g = S.gen;
  if (g.state === 'ok') {
    for (const e of g.pick?.elements || []) for (const w of e.calc?.warnings || []) { const p = warnPath(w, e.module); if (p) add(p, 'w', w); }
    for (const w of g.calcWarnings || []) { const p = warnPath(w); if (p) add(p, 'w', w); }
  }
  for (const r of D().review) if (r.target.type === 'field' && r.status !== 'accepted') add(r.target.path, 'r', `Замечание ГИП: ${r.text}`);
  return m;
}

/* ---------- источник значения: сноска с пунктом нормы ---------- */
function refText(path, src) {
  const d = D();
  const R = {
    'project.tout': `<b>СП 131.13330.2020</b>, табл. 3.1 — температура воздуха наиболее холодной пятидневки обеспеченностью 0,92, г. ${esc(d.project.city)}. Можно уточнить вручную.`,
    'project.city': 'Город задаёт расчётную температуру наружного воздуха по <b>СП 131.13330.2020</b>, табл. 3.1.',
    'gvs.th': '<b>СанПиН 1.2.3685-21</b>: температура горячей воды в местах водоразбора — не ниже 60 °C и не выше 75 °C.',
    'gvs.tcw': 'Принято по умолчанию: 5 °C зимой и 15 °C летом, если нет данных водоканала. Уточните по ТУ водоканала.'
  };
  if (R[path]) return R[path];
  if (src === 'tu') return `<b>Технические условия</b> ${esc(d.project.tuNo || '— номер не указан')}${d.project.tso ? `, ${esc(d.project.tso)}` : ''}. Номер и дата ТУ — на шаге «Объект и ТУ».`;
  if (src === 'cfg') return '<b>Настройка расчёта</b> — общая для проекта, меняется на шаге «Расчёт». Щелчок по метке — перейти.';
  if (src === 'calc') return 'Расчёт по исходным данным проекта. Формула — в подписи поля и в подсказке к значению.';
  if (src === 'pre') return 'Предварительная оценка: уточняется при подборе оборудования.';
  if (src === 'ref') return 'Справочное значение; можно уточнить вручную.';
  if (src === 'pick') return 'Данные подобранного оборудования — шаг «Подбор».';
  return '';
}
document.addEventListener('mouseover', e => {
  const c = e.target.closest?.('[data-refs]');
  if (c) { const t = refText(c.dataset.refp, c.dataset.refs); if (t) showTip(c, t); }
  else if (!e.target.closest?.('#tip') && !isNumIn(document.activeElement)) hideTip();
});

/* ---------- прогресс шагов ---------- */
const filled = v => v !== '' && v !== null && v !== undefined && v !== false && !(typeof v === 'number' && !Number.isFinite(v));
function stepProgress(k) {
  const d = D(), g = d.gvs, z = g.z2;
  const req = {
    object: [d.project.code, d.project.name, d.project.addr, d.project.tout, d.tu.p1[0], d.tu.p2[0], d.tu.tau1, d.tu.tau2, d.tu.qHeat, d.tu.qGvs, d.tu.brk],
    circuits: d.circuits.length ? d.circuits.flatMap(c => [c.name, c.q, c.t1, c.t2, c.dp, c.h, c.v, String(c.pipes).split('/').length === 2]) : [false],
    gvs: [g.qmax, g.qavg, g.th, g.tcw, g.hcw, g.hreq, ...(g.zones === 2 ? [z.qmax, z.hreq, ...(z.booster === 'external' ? [z.extP, z.extG] : [])] : [])]
  }[k];
  if (req) return req.filter(filled).length / req.length;
  if (k === 'pick') { const sp = S.gen.state === 'ok' ? S.gen.spec.filter(r => r.block) : []; return sp.length ? sp.filter(r => r.status === 'ok').length / sp.length : 0; }
  return null;
}
function ring(n, p, done) {
  if (done) return '<span class="d ok" aria-label="готово">✓</span>';
  if (p === null) return `<span class="d">${n}</span>`;
  return `<span class="d rg" title="Заполнено ${Math.round(p * 100)} %"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10.25"/><circle cx="12" cy="12" r="10.25" class="fg" stroke-dasharray="${(p * 64.4).toFixed(1)} 64.4"/></svg><i>${n}</i></span>`;
}

/* ---------- палитра команд Ctrl+K ---------- */
const CFG_FIELDS = [['v', 'Скорость воды для выбора DN, не более', 'м/с'], ['dpValve', 'Потери на регулирующем клапане, не менее', 'кПа'], ['auth', 'Авторитет клапана, не менее', ''],
  ['dpHx', 'Потери в теплообменнике по стороне', 'кПа', 'допуск для опросного листа'], ['dpItp', 'Потери в обвязке ИТП, пока нет длин труб', 'кПа', 'с длинами считаются по участкам — шаг «Трубы»'], ['k', 'Коэффициент теплопередачи для оценки F', 'Вт/(м²·К)'],
  ['z', 'Запас поверхности теплообмена', '%'], ['portV', 'Скорость в патрубках ТО при подборе по каталогу, не более', 'м/с', 'допущение, не предел изготовителя'], ['dmin', 'Недогрев на теплообменнике δmin', '°C'], ['pmarg', 'Запас напора насоса', '%'],
  ['cavZ', 'Коэффициент кавитации z до подбора клапана', '', 'допущение; паспортное значение — в подборе клапана'], ['metV', 'Расходомер: скорость при Gmax', 'м/с', 'допущение до паспорта прибора'], ['metD', 'Расходомер: Gmax / Gmin', '', 'допущение до паспорта прибора'],
  ['tGvsRet', 'Греющая вода после ТО ГВС в точке излома', '°C'], ['tol', 'Допуск сверки нагрузок с ТУ', '%'],
  ['fillH', 'Время заполнения систем подпиткой, не более 5', 'ч', 'СП 510.1325800, п. 8.3.7'], ['ke', 'Эквивалентная шероховатость труб', 'мм'], ['pipeRes', 'Запас труб и изоляции в спецификации', '%'],
  ['isoL', 'Теплопроводность изоляции λ', 'Вт/(м·К)', 'допущение до выбора марки'], ['isoK', 'Коэффициент района строительства K', '', 'СП 61.13330.2012, табл. 13: Дальний Восток — 0,96']];
function fieldIndex() {
  const out = [], tmp = document.createElement('div'), fi = S.fi;
  S.fi = {};
  for (const step of ['object', 'gvs']) {
    tmp.innerHTML = P[step]();
    tmp.querySelectorAll('.f').forEach(f => {
      const lab = f.querySelector('label')?.firstChild?.textContent?.trim(), inp = f.querySelector('[data-p],[data-s],[data-pp],[data-pq],[data-n],[data-b]');
      if (lab && inp) out.push({step, label: lab, sel: focusKey(inp), path: pathOf(inp.outerHTML)});
    });
  }
  S.fi = fi;
  for (const [k, l] of CFG_FIELDS) out.push({step: 'calc', label: l, sel: `[data-p="cfg.${k}"]`, path: 'cfg.' + k});
  return out;
}
const STEP_NAME = Object.fromEntries(STEPS.filter(x => x[0] !== 'g'));
function focusField(f) {
  go(f.step);
  requestAnimationFrame(() => {
    const el = $('#page').querySelector(f.sel); if (!el) return;
    el.scrollIntoView({block: 'center', behavior: 'smooth'}); el.focus({preventScroll: true});
    const row = el.closest('.f,td'); row?.classList.add('flash'); setTimeout(() => row?.classList.remove('flash'), 1600);
  });
}
function goPath(path) {
  const m = /^circuits\.(\d+)\.(\w+)/.exec(path);
  if (m) { S.circuit = D().circuits[+m[1]]?.id; return focusField({step: 'circuits', sel: `[data-c="${m[1]}.${m[2]}"]`}); }
  const f = fieldIndex().find(x => x.path === path); if (f) focusField(f);
}
function selectPos(pos) {
  const els = S.gen.pick?.elements.filter(e => e.pos === String(pos)) || [];
  if (!els.length) return;
  if (S.mode === 'data' && !schemeWin) setMode('split');
  requestAnimationFrame(() => {
    view._sel = {type: 'el', key: els[0].key, rect: els[0].rect, e: els[0]};
    renderCard(); overlays();
    SchemeView.focus(view, SchemeView.boxOf(els), () => S.zoom, setZoom);
  });
}
const ACTIONS = () => [
  ['Сохранить', 'Ctrl+S', () => saveProject(false)], ['Открыть проект…', 'Ctrl+O', openProject], ['Новый проект', 'Ctrl+N', newProject],
  ['Экспорт схемы и спецификации…', '', () => { go('docs'); doExport(); }], [`Опросные листы (${S.gen.questionnaires || 0})…`, '', doQuestionnaires],
  ['Загрузить ответы производителей…', '', importAnswers], ['Схема в отдельном окне', 'Ctrl+Shift+W', openSchemeWindow],
  ['Журнал правок', 'Ctrl+H', openLog], ['Отменить', 'Ctrl+Z', undo], ['Повторить', 'Ctrl+Y', redo],
  [S.statusMap ? 'Скрыть статус подбора на схеме' : 'Показать статус подбора на схеме', '', toggleStatus],
  ['Сравнить варианты решения', '', () => go('scheme')], [UI.compact ? 'Обычная плотность' : 'Компактный режим', '', () => setUi({compact: !UI.compact})],
  ['Мастер нового проекта', '', FILE.wizard], ['ТУ из PDF…', '', () => tuFromPdf()], ['Сохранить как шаблон…', '', saveTemplate],
  ['Каталог оборудования мастерской…', '', openCatalog], ['Расчётная записка…', '', doReport], ['Протокол подбора теплообменников…', '', doHxProtocol], ['Протокол подбора насосов…', '', doPmpProtocol], ['Выпустить комплект…', '', doRelease],
  ['Задания смежникам', '', () => go('docs')], ['Правка положения на схеме', '', toggleMove], ['Проверить обновление программы', '', () => updCheck(true)],
  ['Настройки', 'Ctrl+,', () => openSettings()], ['Темы и оформление', '', () => openSettings('Темы и оформление')], ['О программе', '', () => openSettings('О программе')],
  ['Выпуск: готовность и документы', '', () => go('docs')], [orient() === 'right' ? 'Схема снизу' : 'Схема справа', '', toggleOrient],
  ...LAYERS.map(([k, l]) => [`${S.hidden.includes(k) ? 'Показать' : 'Скрыть'} на схеме: ${l}`, '', () => toggleLayer(k)])];
function paletteItems() {
  const it = [];
  for (const [k, t] of STEPS) if (k !== 'g') it.push({kind: 'Шаг', title: t, run: () => go(k)});
  for (const [t, kb, run] of ACTIONS()) it.push({kind: 'Действие', title: t, sub: kb, run});
  for (const c of D().circuits) it.push({kind: 'Контур', title: `${c.id} · ${c.name}`, sub: `${c.q} кВт · ${c.t1}/${c.t2} °C`, run: () => { S.circuit = c.id; go('circuits'); requestAnimationFrame(() => { overlays(); focusModule(c.id); }); }});
  if (S.gen.state === 'ok') {
    for (const r of S.gen.spec.filter(x => x.block)) it.push({kind: `Поз. ${r.pos}`, title: r.name, sub: [r.marka, STATUS[r.status]?.[0]].filter(Boolean).join(' · '), run: () => selectPos(r.pos)});
    const tags = new Set();
    for (const e of S.gen.pick.elements) if (e.tag && !tags.has(e.tag)) { tags.add(e.tag); it.push({kind: 'Прибор', title: `${e.tag} · ${e.title}`, sub: e.kontur, run: () => selectPos(e.pos)}); }
  }
  for (const x of SET_ALL) if (!x.about) it.push({kind: 'Настройка', title: x.n, sub: x.s, run: () => openSettings(x.s, x.n)});
  for (const f of fieldIndex()) if (!f.path?.startsWith('cfg.') && !f.path?.startsWith('sheet.')) it.push({kind: 'Поле', title: f.label, sub: STEP_NAME[f.step], run: () => focusField(f)});
  return it;
}
const cmd = {items: [], shown: [], i: 0};
const normq = s => s.toLowerCase().replace(/ё/g, 'е').replace(/[.,«»"()]/g, ' ').replace(/\s+/g, ' ').trim();
function cmdFilter() {
  const q = normq($('#cmdIn').value), toks = q.split(' ').filter(Boolean);
  const scored = [];
  for (const x of cmd.items) {
    if (!toks.length) { if (x.kind === 'Шаг' || x.kind === 'Действие') scored.push([0, x]); continue; }
    const t = normq(x.title), h = normq(`${x.kind} ${x.title} ${x.sub || ''}`);
    if (!toks.every(k => h.includes(k))) continue;
    scored.push([(t.startsWith(q) ? 4 : 0) + (normq(x.kind).startsWith(q) ? 3 : 0) + toks.filter(k => h.includes(' ' + k) || h.startsWith(k)).length, x]);
  }
  cmd.shown = scored.sort((a, b) => b[0] - a[0]).slice(0, 40).map(x => x[1]);
  cmd.i = 0; cmdDraw();
}
function cmdDraw() {
  $('#cmdList').innerHTML = cmd.shown.length ? cmd.shown.map((x, i) => `<div class="ci2${i === cmd.i ? ' on' : ''}" role="option" data-ci="${i}"><span class="ck">${esc(x.kind)}</span><span class="ct">${esc(x.title)}</span><span class="cs">${esc(x.sub || '')}</span></div>`).join('')
    : '<div class="cnone">Ничего не найдено</div>';
  $('#cmdList').querySelector('.on')?.scrollIntoView({block: 'nearest'});
}
function openCmd() { cmd.items = paletteItems(); $('#cmdk').hidden = false; $('#cmdIn').value = ''; cmdFilter(); $('#cmdIn').focus(); }
const closeCmd = () => { $('#cmdk').hidden = true; };
function runCmd(i) { const x = cmd.shown[i]; closeCmd(); x?.run(); }
$('#cmdIn').oninput = cmdFilter;
$('#cmdIn').onkeydown = e => {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); cmd.i = (cmd.i + (e.key === 'ArrowDown' ? 1 : -1) + cmd.shown.length) % Math.max(1, cmd.shown.length); cmdDraw(); }
  if (e.key === 'Enter') { e.preventDefault(); runCmd(cmd.i); }
  if (e.key === 'Escape') { e.stopPropagation(); closeCmd(); }
};
$('#cmdList').onclick = e => { const o = e.target.closest('[data-ci]'); if (o) runCmd(+o.dataset.ci); };
$('#cmdk').onclick = e => { if (e.target.id === 'cmdk') closeCmd(); };
$('#bCmd').onclick = openCmd;
$('#nav').addEventListener('toggle', e => { const t = e.target.dataset?.stg; if (t) S.nav[t] = e.target.open; }, true);

/* ---------- окно поверх программы ---------- */
function modal(html, wide = false) {
  const m = $('#modal'), b = m.querySelector('.mbox');
  b.className = 'mbox' + (wide ? ' wide' : ''); b.innerHTML = html; m.hidden = false;
  b.onchange = b.onkeydown = b.oninput = b.onclick = null;     // обработчики прежнего окна
  b.querySelectorAll('[data-mx]').forEach(x => { x.onclick = closeModal; });
  return b;
}
const closeModal = () => { $('#modal').hidden = true; $('#modal .mbox').innerHTML = ''; };
$('#modal').onclick = e => { if (e.target.id === 'modal') closeModal(); };

/* ---------- подбор оборудования: ввод вручную и ответы производителей ---------- */
const EQ_UNIT = {F: 'м²', G: 'м³/ч', H: 'м', N: 'кВт', KVS: 'м³/ч', V: 'л', MASSA: 'кг', PSET: 'МПа', DP_SET: 'кПа'};
const EQ_DEC = {F: 1, G: 2, H: 1, N: 2, KVS: 2, DN: 0, V: 0, MASSA: 1, PSET: 2, DP_SET: 0};
/** Значение поля подбора, как его хранит проект; null — не понял. */
function eqValue(code, raw) {
  const s = String(raw ?? '').trim();
  if (!s || !(code in EQ_DEC)) return s;
  const x = parseQty(s.replace(/^DN\s*/i, ''), EQ_UNIT[code] || '');
  if (x === null || x <= 0) return null;
  const v = plain(x, EQ_DEC[code]);
  return code === 'PSET' ? `${v} МПа` : code === 'DP_SET' ? `${v} кПа` : v;
}
const PMP_MARK = 'каталог насосов', VLV_MARK = 'каталог клапанов';
function setEquipment(keys, code, value) {
  for (const k of keys) {
    const eq = (D().equipment[k] ||= {});
    if (value) eq[code] = value; else delete eq[code];
    if (code === 'MARKA' && eq.PREDV === VLV_MARK) for (const c of ['KVS', 'DN', 'PN', 'Z', 'MASSA', 'INFO']) delete eq[c];   // данные прежнего клапана
    if (code === 'MARKA' && eq.PREDV === PMP_MARK) for (const c of ['QH', 'NOM', 'INFO']) delete eq[c];   // характеристика прежнего насоса
    if (['MARKA', 'ZAVOD', 'F'].includes(code)) delete eq.PREDV;     // изменили вручную или по ответу — уже не предварительный подбор
    if (!Object.keys(eq).length) delete D().equipment[k];
  }
}
const rowByKey = k => S.gen.spec.find(r => r.keys.includes(k));
const PICK_F = [['all', 'Все'], ['none', 'Нет данных'], ['pre', 'Предварительно'], ['ok', 'Подобрано']];
P.pick = () => {
  const g = S.gen, rows = g.state === 'ok' ? g.spec.filter(r => r.block) : [], n = k => rows.filter(r => r.status === k).length;
  const list = rows.filter(r => S.pickFilter === 'all' || r.status === S.pickFilter);
  const editor = r => {
    const k0 = r.keys[0], w = r.calc?.warnings || [];
    return `<tr class="pe"><td></td><td colspan="6"><div class="peg">${r.fields.map(f => `<label class="pf2"><span>${esc(f.label)}</span>
      <span class="vin"><input class="${f.code in EQ_DEC ? '' : 't'}" data-eq="${f.code}|${esc(k0)}"${f.code in EQ_DEC ? ` data-eqn="1"` : ''} value="${esc(f.value)}" placeholder="${esc(f.calc ? 'расчёт ' + f.calc : '')}"><span class="u">${esc(f.unit)}</span></span></label>`).join('')}</div>
      ${r.info ? `<div class="sub" style="margin-top:6px"><b>Сведения производителя:</b> ${esc(r.info)}</div>` : ''}
      ${w.map(x => `<div class="kw">${esc(x)}</div>`).join('')}
      ${pumpGraph(r)}
      ${catBlock(r)}
      <div class="pea"><span class="sub">Элементы схемы: ${r.keys.map(esc).join(', ')}</span><span style="flex:1"></span>
      <button class="btn sm" data-pkshow="${r.pos}">Показать на схеме</button><button class="btn sm" data-pkclr="${esc(k0)}"${approved() ? ' disabled' : ''}>Очистить подбор</button></div></td></tr>`;
  };
  let body = '', last = '';
  for (const r of list) {
    if (r.section !== last) { body += `<tr class="sec"><td colspan="7">${esc(r.section)}</td></tr>`; last = r.section; }
    const st = STATUS[r.status] || STATUS.pre, open = S.pickOpen && r.keys.includes(S.pickOpen);
    body += `<tr class="pk${open ? ' on' : ''}" data-pos="${esc(r.pos)}" data-pk="${esc(r.keys[0] || '')}"><td class="r" style="font-weight:600">${r.pos}</td><td><div>${esc(r.name)}</div>${r.summary ? `<div class="sub">${esc(r.summary)}</div>` : ''}</td>
      <td>${esc(r.marka || '—')}</td><td>${esc(r.vendor || '—')}</td><td class="r">${r.qty}</td><td><span class="pill ${st[1]}">${st[0]}</span></td><td class="r"><span class="chev">${open ? '▾' : '▸'}</span></td></tr>${open ? editor(r) : ''}`;
  }
  return `<div class="ph"><div><h1>Подбор оборудования</h1><p>Марка, изготовитель и параметры принятого оборудования. Пустое поле — по расчёту (серым). В поле можно писать с единицами: «6 бар», «DN 25».</p></div>
    <button class="btn" id="bOl2"${!g.questionnaires ? ' disabled' : ''}>Опросные листы (${g.questionnaires || 0})…</button>
    <button class="btn pri" data-ans${approved() ? ' disabled' : ''}>Загрузить ответы производителей…</button></div>
  ${rows.length ? `<div class="prog"><div style="width:${(n('ok') / rows.length * 100).toFixed(1)}%"></div></div><p class="sub" style="margin:-6px 0 12px">Подобрано ${n('ok')} из ${rows.length} позиций</p>` : ''}
  <div id="hxCard">${hxCard()}</div>
  <div id="pmpCard">${pmpCard()}</div>
  <div id="vlvCard">${vlvCard()}</div>
  <section class="card"><div class="bar"><b style="font-weight:600">Позиции спецификации</b><span style="flex:1"></span>
    <div class="chips">${PICK_F.map(([k, l]) => `<button class="chip ${S.pickFilter === k ? 'on' : ''}" data-pkf="${k}">${l}${k === 'all' ? '' : ` · ${n(k)}`}</button>`).join('')}</div></div>
    <div class="tw" data-eng>${rows.length ? `<table style="min-width:900px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Наименование и техническая характеристика</th><th>Тип, марка</th><th>Изготовитель</th><th class="r">Кол.</th><th style="width:130px">Подбор</th><th style="width:30px"></th></tr></thead><tbody>${body}</tbody></table>`
      : '<p class="muted" style="padding:14px">Позиции появятся после сборки схемы.</p>'}</div>
    <div class="note" style="padding:0 14px 12px">Щелчок по строке — поля подбора. Значение записывается всем элементам позиции. Подобранное оборудование важнее расчёта: схема и спецификация пересобираются по нему.</div></section>`;
};
async function importAnswers() {
  if (approved()) { toast('Версия утверждена — подбор не меняется'); return; }
  let path;
  if (TAURI) path = await TAURI.dialog.open({multiple: false, filters: [{name: 'Книга Excel', extensions: ['xlsx']}]});
  else path = prompt('Путь к заполненному файлу опросных листов (XLSX)', 'out/');
  if (!path) return;
  try { showImport(await call('import_questionnaires', {model: toModel(), path})); }
  catch (e) { toast('Ответы не загружены: ' + e.message, 6000); }
}
const IST = {ok: ['сходится', 'p-ok'], warn: ['проверить', 'p-pre'], bad: ['не сходится', 'p-none'], empty: ['без ответа', ''], missing: ['нет в схеме', 'p-none']};
function showImport(r) {
  const act = r.positions.filter(p => p.fields.length), idle = r.positions.filter(p => !p.fields.length);
  const blk = (p, i) => `<section class="ipos"><div class="iph"><b>Поз. ${p.pos ?? '—'}</b><span>${esc(p.name || p.sheet)}</span><span class="pill ${IST[p.status][1]}">${IST[p.status][0]}</span></div>
    ${p.checks.map(c => `<div class="ic ${c.level}">${esc(c.text)}</div>`).join('')}
    ${p.fields.length ? `<table class="itab"><thead><tr><th></th><th>Параметр</th><th>Было</th><th>Расчёт</th><th>Станет</th></tr></thead><tbody>${p.fields.map((f, j) => `<tr><td><input type="checkbox" data-ia="${i}.${j}"${f.apply ? ' checked' : ''}></td><td>${esc(f.label)}</td><td class="muted">${esc(f.old || '—')}</td><td class="muted">${esc(f.calc || '')}</td><td><b>${esc(f.new)}</b> <span class="sub">${esc(f.unit)}</span></td></tr>`).join('')}</tbody></table>` : ''}</section>`;
  const b = modal(`<div class="mh"><h2>Ответы производителей</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 8px">${esc(r.path)} · листов ${r.positions.length}, с ответами ${act.length}${r.legacy ? ' · файл сформирован до версии 0.7: позиции сопоставлены по номеру — проверьте' : ''}. Отметьте, что внести в подбор; значения записываются всем элементам позиции.</p>
    <div class="mb">${act.map(blk).join('') || '<p class="muted">В файле нет заполненных ответов.</p>'}
    ${idle.length ? `<details class="idle"><summary>Без ответа или без элементов в схеме: ${idle.length}</summary>${idle.map(p => `<div class="sub">Поз. ${p.pos ?? '—'} · ${esc(p.name || p.sheet)} — ${IST[p.status][0]}</div>`).join('')}</details>` : ''}</div>
    <div class="mf"><span class="sub" id="iaN"></span><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="bApply"${act.length ? '' : ' disabled'}>Внести в подбор</button></div>`, true);
  const cntN = () => { b.querySelector('#iaN').textContent = `Отмечено значений: ${b.querySelectorAll('[data-ia]:checked').length}`; };
  b.onchange = cntN; cntN();
  b.querySelector('#bApply').onclick = () => {
    let n = 0; const pos = new Set();
    b.querySelectorAll('[data-ia]:checked').forEach(x => { const [i, j] = x.dataset.ia.split('.').map(Number), p = act[i], f = p.fields[j]; setEquipment(p.keys, f.code, f.new); n++; pos.add(p.pos); });
    closeModal();
    if (!n) return;
    touch(true, `Ответы производителей: ${pos.size} поз.`);
    toast(`Внесено значений: ${n}, позиций: ${pos.size}`);
  };
}

/* ---------- вставка таблицы контуров из Excel ---------- */
const PASTE_TO = [['', '—'], ['name', 'Наименование'], ['q:1', 'Нагрузка, кВт'], ['q:1163', 'Нагрузка, Гкал/ч → кВт'], ['q:0.001163', 'Нагрузка, ккал/ч → кВт'], ['q:1000', 'Нагрузка, МВт → кВт'],
  ['t12', 'График t1/t2'], ['t1', 't подачи, °C'], ['t2', 't обратки, °C'], ['dp:1', 'Δp системы, кПа'], ['dp:9.80665', 'Δp системы, м → кПа'], ['dp:1000', 'Δp системы, МПа → кПа'],
  ['h', 'Отметка верха системы, м'], ['v:1', 'Объём, л'], ['v:1000', 'Объём, м³ → л'], ['pa:1', 'Pдоп, МПа'], ['pa:0.0980665', 'Pдоп, кгс/см² → МПа'], ['pa:0.1', 'Pдоп, бар → МПа'], ['pipes', 'Трубы (Т11/Т21)']];
function guessCol(h, vals) {
  const s = h.toLowerCase();
  if (/гкал/.test(s)) return 'q:1163';
  if (/ккал/.test(s)) return 'q:0.001163';
  if (/мвт/.test(s)) return 'q:1000';
  if (/нагруз|мощн|квт|^q\b/.test(s)) return 'q:1';
  if (/граф|\/|под.*обр/.test(s) || vals.every(v => /^\d+\s*[/-]\s*\d+$/.test(v))) return 't12';
  if (/потер|сопрот|δp|dp|перепад/.test(s)) return /мпа/.test(s) ? 'dp:1000' : /кпа/.test(s) ? 'dp:1' : /\bм\b|м\s*вод|мвс/.test(s) ? 'dp:9.80665' : 'dp:1';
  if (/t1|т1|подач|прям/.test(s)) return 't1';
  if (/t2|т2|обрат/.test(s)) return 't2';
  if (/отмет|высот|^h\b/.test(s)) return 'h';
  if (/объ[её]м|вмест|^v\b/.test(s)) return /м3|м³/.test(s) ? 'v:1000' : 'v:1';
  if (/допуст|рдоп|pдоп|давлен/.test(s)) return /кгс/.test(s) ? 'pa:0.0980665' : /бар/.test(s) ? 'pa:0.1' : 'pa:1';
  if (/труб|обознач/.test(s)) return 'pipes';
  if (/наимен|контур|систем|назнач|потреб/.test(s) || vals.some(v => /[а-яa-z]{3}/i.test(v))) return 'name';
  return '';
}
function onPaste(e) {
  if (S.step !== 'circuits' || approved()) return;
  const text = e.clipboardData?.getData('text/plain') || '';
  if (!text.includes('\t')) return;
  e.preventDefault();
  const rows = text.replace(/\r/g, '').split('\n').filter(l => l.trim()).map(l => l.split('\t').map(c => c.trim()));
  const head = rows.length > 1 && rows[0].some(c => /[а-яa-z]/i.test(c) && parseQty(c) === null) && rows[1].some(c => parseQty(c) !== null);
  const data = head ? rows.slice(1) : rows, ncol = Math.max(...rows.map(r => r.length));
  const heads = Array.from({length: ncol}, (_, j) => head ? rows[0][j] || '' : `Столбец ${j + 1}`);
  const map = heads.map((h, j) => guessCol(head ? h : '', data.map(r => r[j] || '')));
  pastePreview({data, heads, map});
}
function pasteBuild(st) {
  const ids = new Set(D().circuits.map(c => c.id)), out = [];
  for (const r of st.data) {
    let k = 1; while (ids.has('C' + k)) k++;
    const c = {id: 'C' + k, type: 'Отопление', name: '', pipes: `Т1${k}/Т2${k}`, q: NaN, t1: 80, t2: 60, conn: 'авто', dp: 20, h: 10, v: 500, pa: .6, hx: '1×100 %', pump: '1 раб. + 1 рез.'};
    st.map.forEach((m, j) => {
      const cell = r[j] || ''; if (!m || !cell) return;
      const [to, f] = m.split(':'), x = parseQty(cell);
      if (to === 'name' || to === 'pipes') c[to] = cell;
      else if (to === 't12') { const [a, b] = cell.split(/\s*[/-]\s*/).map(v => parseQty(v)); if (a !== null && b !== null) { c.t1 = a; c.t2 = b; } }
      else if (x !== null) c[to] = +(x * (+f || 1)).toFixed(4);
    });
    if (!c.name) c.name = `Контур ${c.id}`;
    c.type = /вент|калор|п[ву]-?\d/i.test(c.name) ? 'Вентиляция' : /пол/i.test(c.name) ? 'Тёплые полы' : /отоп/i.test(c.name) ? 'Отопление' : 'Прочее';
    if (!Number.isFinite(c.q)) continue;
    ids.add(c.id); out.push(c);
  }
  return out;
}
function pastePreview(st) {
  const res = pasteBuild(st), room = 6 - D().circuits.length;
  const b = modal(`<div class="mh"><h2>Вставка контуров из таблицы</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 8px">Строк в буфере: ${st.data.length}. Проверьте, что куда попадёт; единицы переводятся при вставке.</p>
    <div class="mb"><div class="tw"><table class="itab"><thead><tr>${st.heads.map(h => `<th>${esc(h)}</th>`).join('')}</tr><tr>${st.map.map((m, j) => `<th><select class="inp" data-pm="${j}">${PASTE_TO.map(([v, l]) => `<option value="${v}"${v === m ? ' selected' : ''}>${l}</option>`).join('')}</select></th>`).join('')}</tr></thead>
    <tbody>${st.data.slice(0, 8).map(r => `<tr>${st.heads.map((_, j) => `<td>${esc(r[j] || '')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    <h3 style="font-size:13.5px;margin:14px 0 6px">Получится</h3>
    <div class="tw"><table class="itab"><thead><tr><th>Контур</th><th class="r">Q, кВт</th><th class="r">t1/t2, °C</th><th class="r">Δp, кПа</th><th class="r">Отметка, м</th><th class="r">Объём, л</th><th class="r">Pдоп, МПа</th></tr></thead>
    <tbody>${res.map(c => `<tr><td>${c.id} · ${esc(c.name)}</td><td class="r">${fmt(c.q, 0)}</td><td class="r">${fmt(c.t1, 0)}/${fmt(c.t2, 0)}</td><td class="r">${fmt(c.dp, 1)}</td><td class="r">${fmt(c.h, 1)}</td><td class="r">${fmt(c.v, 0)}</td><td class="r">${fmt(c.pa, 2)}</td></tr>`).join('') || '<tr><td colspan="7" class="muted">Нет строк с нагрузкой — укажите столбец нагрузки.</td></tr>'}</tbody></table></div></div>
    <div class="mf"><span class="sub">До 6 контуров в проекте${res.length > room ? `: добавятся первые ${Math.max(0, room)}` : ''}.</span><span style="flex:1"></span><button class="btn" data-mx>Отмена</button>
    <button class="btn" id="pRep"${res.length ? '' : ' disabled'}>Заменить контуры (${Math.min(res.length, 6)})</button><button class="btn pri" id="pAdd"${res.length && room > 0 ? '' : ' disabled'}>Добавить ${Math.min(res.length, Math.max(0, room))}</button></div>`, true);
  b.querySelectorAll('[data-pm]').forEach(s => { s.onchange = () => { st.map[+s.dataset.pm] = s.value; pastePreview(st); }; });
  b.querySelector('#pAdd').onclick = () => { D().circuits.push(...res.slice(0, room)); closeModal(); touch(true, 'Вставка контуров из таблицы'); };
  b.querySelector('#pRep').onclick = () => {
    const keep = D().circuits; D().circuits = [];
    const again = pasteBuild(st).slice(0, 6); if (!again.length) { D().circuits = keep; return; }
    D().circuits = again; closeModal(); touch(true, 'Контуры заменены из таблицы');
  };
}

/* ---------- схема: статус подбора, модули, мини-карта, что изменилось ---------- */
const MOD_NAME = {INLET: 'Ввод', GVS: 'ГВС', GVS2: 'ГВС-2', MU: 'Подпитка', AUTO: 'Автоматика', METER: 'Учёт'};
function toggleStatus() { S.statusMap = !S.statusMap; $('#bStat').setAttribute('aria-pressed', String(S.statusMap)); drawPane(); }
$('#bStat').onclick = toggleStatus;
function modules() {
  const m = new Map();
  for (const e of S.gen.pick?.elements || []) if (e.module) { const b = m.get(e.module); m.set(e.module, b ? [Math.min(b[0], e.rect[0]), Math.min(b[1], e.rect[1]), Math.max(b[2], e.rect[2]), Math.max(b[3], e.rect[3])] : [...e.rect]); }
  return [...m.entries()].sort((a, b) => a[1][0] - b[1][0]);
}
function drawMods() {
  const el = $('#pMods'), ok = S.gen.state === 'ok' && paneShown(), mods = ok ? modules() : [];
  el.hidden = !mods.length;
  el.innerHTML = '<option value="">Весь лист</option>' + mods.map(([id]) => { const c = D().circuits.find(x => x.id === id); return `<option value="${esc(id)}"${S.modOn === id ? ' selected' : ''}>${esc(c ? `${id} · ${c.name}` : MOD_NAME[id] || id)}</option>`; }).join('');
  updMini();
}
$('#pMods').onchange = e => {
  S.modOn = e.target.value || null;
  if (!S.modOn) { S.spot = false; setZoom(1); } else focusModule(S.modOn);
  drawMods();
};
function updMini() {
  const mini = $('#mini'), svg = view.querySelector('svg'), v = S.gen.pick?.view;
  if (!svg || !v || S.zoom <= 1.05 || !paneShown()) { mini.hidden = true; return; }
  mini.hidden = false;
  mini.style.right = ($('#card').offsetWidth + 12) + 'px';
  const W = 190, H = Math.min(150, W * v.h / v.w), w = H < 150 ? W : 150 * v.w / v.h;
  mini.style.width = w + 'px'; mini.style.height = H + 'px';
  const sr = svg.getBoundingClientRect(), hr = view.getBoundingClientRect();
  const fx = (hr.left - sr.left) / sr.width, fy = (hr.top - sr.top) / sr.height, fw = view.clientWidth / sr.width, fh = view.clientHeight / sr.height;
  const box = r => `left:${(r[0] - v.x0) / v.w * w}px;top:${(v.y1 - r[3]) / v.h * H}px;width:${(r[2] - r[0]) / v.w * w}px;height:${(r[3] - r[1]) / v.h * H}px`;
  mini.innerHTML = modules().map(([, r]) => `<i style="${box(r)}"></i>`).join('') + `<b style="left:${fx * w}px;top:${fy * H}px;width:${fw * w}px;height:${fh * H}px"></b>`;
  mini._wh = [w, H];
}
view.addEventListener('scroll', () => requestAnimationFrame(updMini));
$('#mini').onpointerdown = e => {
  e.stopPropagation();
  const [w, H] = $('#mini')._wh, r = $('#mini').getBoundingClientRect(), svg = view.querySelector('svg');
  const sr = svg.getBoundingClientRect(), hr = view.getBoundingClientRect();
  const px = (e.clientX - r.left) / w * sr.width, py = (e.clientY - r.top) / H * sr.height;
  view.scrollTo({left: px - view.clientWidth / 2 + (sr.left - hr.left + view.scrollLeft), top: py - view.clientHeight / 2 + (sr.top - hr.top + view.scrollTop), behavior: 'smooth'});
};
const WATCH = {'Условный проход DN': 'DN', 'Kvs, м³/ч': 'Kvs', 'Подача, м³/ч': 'G', 'Напор, м': 'H', 'Объём, л': 'V', 'Площадь поверхности, м²': 'F',
  'Давление настройки, МПа': 'Pнастр', 'Уставка перепада, кПа': 'уставка', 'Тепловая мощность, кВт': 'Q', 'Диапазон измерений': 'шкала', 'Тип, марка': 'марка'};
function diffGen(a, b) {
  const out = [], keys = new Set();
  const pa = new Map(a.pick.pipes.map(p => [p.code, p.dn]));
  for (const p of b.pick.pipes) if (pa.has(p.code) && (pa.get(p.code) || '') !== (p.dn || '')) out.push([`${p.code}`, pa.get(p.code) || '—', p.dn || '—']);
  const attrs = e => Object.fromEntries(e.params.map(p => [p.name, p.value]));
  const ea = new Map(); for (const e of a.pick.elements) if (e.key && !ea.has(e.key)) ea.set(e.key, e);
  const seen = new Set(); let added = 0;
  for (const e of b.pick.elements) {
    if (!e.key || seen.has(e.key)) continue; seen.add(e.key);
    const o = ea.get(e.key); if (!o) { added++; keys.add(e.key); continue; }
    const x = attrs(o), y = attrs(e);
    for (const [n, sh] of Object.entries(WATCH)) if ((x[n] || '') !== (y[n] || '')) {
      const row = [`${sh} ${e.pos ? 'поз. ' + e.pos : e.tag || e.key}`, x[n] || '—', y[n] || '—'];
      if (!out.some(o => o.join('|') === row.join('|'))) out.push(row);
      keys.add(e.key);
    }
  }
  const removed = [...ea.keys()].filter(k => !seen.has(k)).length;
  if (added || removed) out.push(['Элементов', `${added ? '+' + added : ''}${added && removed ? ' / ' : ''}${removed ? '−' + removed : ''}`, '']);
  if (a.spec.length !== b.spec.length) out.push(['Позиций', String(a.spec.length), String(b.spec.length)]);
  return {items: out, keys: [...keys]};
}
function showChanges(df, ms) {
  const el = $('#chg');
  clearTimeout(showChanges.t);
  if (!df.items.length) { el.hidden = true; return; }
  el.innerHTML = `<div class="cgh"><b>Пересобрано · ${fmt(ms / 1000, 1)} с</b><button class="x" data-cgx aria-label="Закрыть">×</button></div>
    ${df.items.slice(0, 6).map(([n, a, b]) => `<div class="cgr"><span>${esc(n)}</span><span>${b === '' ? `<b>${esc(a)}</b>` : `${esc(a)} → <b>${esc(b)}</b>`}</span></div>`).join('')}
    ${df.items.length > 6 ? `<div class="sub">и ещё ${df.items.length - 6}</div>` : ''}
    ${df.keys.length && paneShown() ? '<button class="btn sm pri" data-cgs>Показать на схеме</button>' : ''}`;
  el.hidden = false;
  el.querySelector('[data-cgx]').onclick = () => { el.hidden = true; };
  const sb = el.querySelector('[data-cgs]'); if (sb) sb.onclick = () => { S.flash = df.keys; overlays(); clearTimeout(S.flashT); S.flashT = setTimeout(() => { S.flash = null; overlays(); }, 3000); };
  const arm = () => { showChanges.t = setTimeout(() => { el.hidden = true; }, 9000); };
  el.onmouseenter = () => clearTimeout(showChanges.t); el.onmouseleave = arm; arm();
}

/* ---------- замечания ГИП ---------- */
const RV_ST = {open: ['открыто', 'p-none'], fixed: ['исправлено', 'p-pre'], accepted: ['принято', 'p-ok']};
const rvOpen = () => D().review.filter(r => r.status !== 'accepted');
function addReview(target) {
  const b = modal(`<div class="mh"><h2>Замечание</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">${esc(target.label)}</p><textarea id="rvT" rows="4" placeholder="Что исправить"></textarea></div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="rvOk">Добавить</button></div>`);
  const t = b.querySelector('#rvT'); t.focus();
  b.querySelector('#rvOk').onclick = () => {
    const text = t.value.trim(); if (!text) { t.focus(); return; }
    D().review.push({id: Date.now().toString(36), at: new Date().toLocaleString('ru-RU'), by: S.role === 'gip' ? 'ГИП' : 'Инженер', target, text, status: 'open'});
    S.dirty = true; closeModal(); render();
  };
}
function setReview(id, status) {
  const r = D().review.find(x => x.id === id); if (!r) return;
  if (status === 'del') D().review.splice(D().review.indexOf(r), 1); else { r.status = status; r.atS = new Date().toLocaleString('ru-RU'); }
  S.dirty = true; render();
}
function goReview(r) {
  if (r.target.type === 'field') return goPath(r.target.path);
  const e = S.gen.pick?.elements.find(x => x.key === r.target.key);
  if (e) { if (S.mode === 'data' && !schemeWin) setMode('split'); requestAnimationFrame(() => { view._sel = {type: 'el', key: e.key, rect: e.rect, e}; renderCard(); overlays(); SchemeView.focus(view, e.rect, () => S.zoom, setZoom); }); }
}
function reviewSection() {
  const L = D().review, gip = S.role === 'gip';
  const item = (r, i) => `<div class="chk rv"><span class="pill ${RV_ST[r.status][1]}">${RV_ST[r.status][0]}</span><div><b style="font-weight:500">${i + 1}. ${esc(r.text)}</b><p>${esc(r.target.label)} · ${esc(r.by)}, ${esc(r.at)}</p></div>
    <div class="rva"><button class="link" data-rvgo="${r.id}">Показать</button>
    ${!gip && r.status === 'open' ? `<button class="btn sm" data-rvs="${r.id}:fixed">Исправлено</button>` : ''}
    ${gip && r.status !== 'accepted' ? `<button class="btn sm" data-rvs="${r.id}:accepted">Принять</button>` : ''}
    ${gip && r.status === 'fixed' ? `<button class="btn sm" data-rvs="${r.id}:open">Вернуть</button>` : ''}
    ${gip ? `<button class="link" data-rvs="${r.id}:del">Удалить</button>` : ''}</div></div>`;
  return `<section class="card"><h2>Замечания ГИП <small>${L.length ? `открыто ${L.filter(r => r.status === 'open').length} · исправлено ${L.filter(r => r.status === 'fixed').length} · принято ${L.filter(r => r.status === 'accepted').length}` : ''}</small></h2>
    ${L.length ? L.map(item).join('') : `<div class="chk"><span class="lvl n">Нет</span><div>${gip ? 'Флажок ⚑ у поля или «Замечание» в карточке элемента — замечание инженеру. «Утвердить» доступно, когда все замечания приняты.' : 'Замечаний ГИП нет.'}</div><span></span></div>`}</section>`;
}

/* ---------- сравнение вариантов ---------- */
const CMP_ROWS = [['Расход сетевой воды', 'т/ч', 'g_net', 2], ['Площадь теплообменников (оценка)', 'м²', 'f_total', 1], ['Теплообменников', 'шт.', 'hx', 0], ['Насосов', 'шт.', 'pumps', 0],
  ['Позиций спецификации', '', 'positions', 0], ['Элементов на схеме', '', 'elements', 0], ['Формат листа', '', 'format'], ['Замечаний расчёта', '', 'warnings', 0],
  ['Ошибок проверок схемы', '', 'checks_failed', 0], ['Опросных листов', '', 'questionnaires', 0]];
function cmpOptions() {
  const o = [['rows', 'Раскладка листа: компактная, один или два ряда'], ['gvs', 'Схема ГВС: одноступенчатая или двухступенчатая']];
  for (const c of D().circuits) o.push([`hx:${c.id}`, `Резервирование теплообменников ${c.id}`], [`pump:${c.id}`, `Насосы ${c.id}`]);
  return o;
}
function cmpVariants(what) {
  if (what === 'rows') {
    const cur = rowsKey(S.gen.rows);
    return ['compact', '1', '2'].map(v => [v, ROWS[v]]).map(([v, l]) => ({label: l, current: v === cur,
      apply: d => { d.sheet.rows = v; }, accept: () => { D().sheet.rows = v; }}));
  }
  if (what === 'gvs') {
    const cur = decided('scheme.gvs');
    return ['Одноступенчатая (M20)', 'Двухступенчатая смешанная (M21)'].map(v => ({label: v, current: v === cur,
      apply: d => { d.dec['scheme.gvs'] = {v, c: 'вариант'}; },
      accept: () => { D().dec['scheme.gvs'] = {v, c: `Принято по сравнению вариантов, ${new Date().toLocaleDateString('ru-RU')}`, at: new Date().toLocaleString('ru-RU')}; }}));
  }
  const [k, id] = what.split(':'), list = Object.keys(k === 'hx' ? MAP.hx : MAP.pump);
  return list.map(v => ({label: v, current: D().circuits.find(c => c.id === id)?.[k] === v,
    apply: d => { const c = d.circuits.find(x => x.id === id); if (c) c[k] = v; },
    accept: () => { const c = D().circuits.find(x => x.id === id); if (c) c[k] = v; }}));
}
async function runCompare() {
  const what = $('#cmpWhat').value, vs = cmpVariants(what);
  S.cmp = {what, vs, res: vs.map(() => null), busy: true}; renderPage();
  for (let i = 0; i < vs.length; i++) {
    const saved = S.d, copy = structuredClone(saved);
    vs[i].apply(copy); S.d = copy;
    let model; try { model = toModel(); } finally { S.d = saved; }
    try { S.cmp.res[i] = (await call('generate', {model})).summary; } catch (e) { S.cmp.res[i] = {error: e.message}; }
    S.docStale = true;
    if (S.step === 'scheme') renderPage();
  }
  S.cmp.busy = false; if (S.step === 'scheme') renderPage();
}
function cmpSection() {
  const c = S.cmp, opts2 = cmpOptions();
  let table = '';
  if (c) {
    const max = k => Math.max(...c.res.map(r => +r?.[k] || 0), 1e-9);
    table = `<div class="tw"><table class="cmpt"><thead><tr><th></th>${c.vs.map(v => `<th>${esc(v.label)}${v.current ? ' <span class="pill p-ok">текущий</span>' : ''}</th>`).join('')}</tr></thead><tbody>
    ${CMP_ROWS.map(([n, u, k, d]) => `<tr><td>${n}${u ? `<span class="un">${u}</span>` : ''}</td>${c.res.map(r => !r ? '<td class="muted">…</td>' : r.error ? `<td class="bad">${k === 'g_net' ? esc(r.error) : ''}</td>`
      : `<td class="r">${d === undefined ? esc(r[k] || '—') : `<div class="cbar"><i style="width:${(+r[k] || 0) / max(k) * 100}%"></i><span>${fmt(+r[k], d)}</span></div>`}</td>`).join('')}</tr>`).join('')}
    <tr><td></td>${c.vs.map((v, i) => `<td>${v.current ? '' : `<button class="btn sm" data-cmpok="${i}"${c.busy || approved() || !c.res[i] || c.res[i].error ? ' disabled' : ''}>Принять вариант</button>`}</td>`).join('')}</tr></tbody></table></div>`;
  }
  return `<section class="card"><h2>Сравнение вариантов <small>каждый вариант собирается полностью, как основной</small></h2><div class="bar">
    <select class="inp" id="cmpWhat" style="width:auto">${opts2.map(([v, l]) => `<option value="${v}"${c?.what === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>
    <button class="btn" id="bCmp"${c?.busy ? ' disabled' : ''}>${c?.busy ? 'Сравниваю…' : 'Сравнить'}</button></div>${table}</section>`;
}

/* ---------- плотность и масштаб интерфейса ---------- */
const UI = (() => { try { return {zoom: 1, compact: false, card: 350, ...JSON.parse(localStorage.getItem('itp-ui') || '{}')}; } catch { return {zoom: 1, compact: false, card: 350}; } })();
function applyUi() {
  document.body.classList.toggle('compact', !!UI.compact);
  for (const k of ['theme', 'accent']) if (UI[k]) document.documentElement.dataset[k] = UI[k]; else delete document.documentElement.dataset[k];
  for (const s of ['header', 'nav', 'main.data', 'footer']) { const el = $(s); if (el) el.style.zoom = UI.zoom === 1 ? '' : String(UI.zoom); }
  $('#card').style.width = UI.card + 'px';
}
function setUi(p) {
  Object.assign(UI, p); UI.zoom = Math.min(1.6, Math.max(0.7, Math.round(UI.zoom * 10) / 10));
  try { localStorage.setItem('itp-ui', JSON.stringify(UI)); } catch { /* без сохранения: настройка на сеанс */ }
  applyUi(); renderChrome(); requestAnimationFrame(drawPane);
}
(() => {   // ширина карточки элемента — перетаскиванием левого края
  const h = document.createElement('div'); h.className = 'cres'; h.title = 'Ширина карточки'; $('#card').before(h);
  h.onpointerdown = e => {
    const x0 = e.clientX, w0 = $('#card').offsetWidth; h.setPointerCapture(e.pointerId);
    h.onpointermove = ev => { UI.card = Math.min(640, Math.max(260, w0 - (ev.clientX - x0))); $('#card').style.width = UI.card + 'px'; };
    h.onpointerup = () => { h.onpointermove = null; setUi({}); };
  };
})();

/* ---------- отрисовка ---------- */
function renderChrome() {
  const r = checks(), c = cnt(r), g = S.gen, d = D(), cn = cnt(calcNotes());
  const bad7 = g.state === 'ok' ? g.checks.filter(x => !x.ok).length : 0;
  const rvN = rvOpen().length;
  const badge = {check: c.e + bad7 ? ['e', c.e + bad7] : c.w + cn.w ? ['w', c.w + cn.w] : rvN ? ['w', rvN] : null,
    pick: g.state === 'ok' && g.questionnaires ? ['i', g.questionnaires] : null};
  const fi = S.fi = fieldIssues(), stepErr = k => Object.keys(fi).some(p => fi[p].some(x => x[0] === 'e') && (k === 'circuits' ? p.startsWith('circuits.') : k === 'gvs' ? p.startsWith('gvs.') : /^(project|tu|sheet)\./.test(p)));
  const done = {object: stepProgress('object') === 1 && !stepErr('object'), circuits: stepProgress('circuits') === 1 && !stepErr('circuits'), gvs: stepProgress('gvs') === 1 && !stepErr('gvs'),
    check: !(c.e + bad7 + c.w + cn.w + rvN) && g.state === 'ok', scheme: g.state === 'ok', calc: g.state === 'ok' && !cn.w, pick: stepProgress('pick') === 1, docs: !!S.exportRes || !!S.relRes};
  const rd = readiness(), rdE = rd.filter(x => x[0] === 'e').length;
  if (rdE) badge.docs = ['e', rdE];
  done.room = !!d.room; done.pipes = !!g.pipes?.rows?.length && g.pipes.rows.every(x => x.len !== null);
  let n = 0;
  const link = ([k, t]) => {
    if (k === 'home') return `<a href="#home" class="${k === S.step ? 'on' : ''}"><span class="d hm" aria-hidden="true">⌂</span><span>${t}</span></a>`;
    n++;
    const b = badge[k];
    return `<a href="#${k}" class="${k === S.step ? 'on' : ''}"${k === 'pick' && b ? ' title="Нужны опросные листы"' : ''}>${ring(n, stepProgress(k), done[k])}<span>${t}</span>${b ? `<span class="b ${b[0]}">${b[1]}</span>` : ''}</a>`;
  };
  const stages = [];
  for (const x of STEPS) if (x[0] === 'g') stages.push([x[1], []]); else if (stages.length) stages.at(-1)[1].push(x);
  const cur = stages.find(([, L]) => L.some(x => x[0] === S.step)) || stages.find(([, L]) => L.some(x => x[0] in done && !done[x[0]])) || stages[0];
  $('#nav').innerHTML = link(STEPS[0]) + stages.map(st => {
    const [t, L] = st, open = S.nav[t] ?? st === cur, html = L.map(link).join('');
    if (L.length === 1) return `<div class="stg one">${html}</div>`;
    const m = L.filter(x => x[0] in done), ok = m.filter(x => done[x[0]]).length, bs = L.map(x => badge[x[0]]).filter(Boolean);
    const lv = ['e', 'w', 'i'].find(l => bs.some(b => b[0] === l)), sum = bs.filter(b => b[0] === lv).reduce((a, b) => a + b[1], 0);
    return `<details class="stg" data-stg="${t}"${open ? ' open' : ''}><summary title="Готово шагов: ${ok} из ${m.length}${m.length < L.length ? '. «Режимы» — справочный шаг, в счёт не входит' : ''}"><span>${t}</span>${lv ? `<span class="b ${lv}">${sum}</span>` : ''}<small>${ok}/${m.length}</small><i><u style="width:${(ok / m.length * 100).toFixed(0)}%"></u></i></summary>${html}</details>`;
  }).join('');
  $('#hRv').hidden = !rvN; $('#hRv').textContent = `Замечания ГИП: ${rvN}`;
  $('#bUndo').disabled = !S.undo.length || approved(); $('#bRedo').disabled = !S.redo.length || approved();
  const st = {draft: ['draft', 'черновик'], rev: ['rev', 'на проверке'], ok: ['ok', 'утверждена']}[d.status];
  const fname = S.path ? S.path.split(/[\\/]/).pop() : 'Новый проект';
  $('#hProj').textContent = `${d.project.code || 'без шифра'} · ${d.project.name || ''}${d.project.addr ? ', ' + d.project.addr : ''}`;
  $('#hSub').textContent = `Версия ${d.ver} · ${st[1]} · ${fname}`; $('#hSub').classList.toggle('dirty', S.dirty);
  document.title = `${S.dirty ? '• ' : ''}${fname} — ИТП-Конструктор`;
  const gip = S.role === 'gip';
  $('#bSend').textContent = gip ? (approved() ? `Создать версию ${d.ver + 1}` : 'Утвердить версию') : (d.status === 'rev' ? 'Отправлено ГИПу' : 'На проверку ГИПу');
  $('#bSend').disabled = gip ? (!approved() && (c.e > 0 || g.state !== 'ok' || rvN > 0)) : d.status !== 'draft';
  $('#bSend').title = gip && !approved() && rvN ? `Не приняты замечания: ${rvN}` : '';
  // режим окна: если схема открыта в отдельном окне, здесь только данные
  const mode = schemeWin ? 'data' : S.mode;
  $('#work').className = 'work ' + {split: 'split', data: 'data-only', scheme: 'scheme-only'}[mode] + (mode === 'split' && orient() === 'right' ? ' right' : '');
  applySplit(mode);
  document.querySelectorAll('#modes button').forEach(b => { b.classList.toggle('on', b.dataset.mode === mode); b.disabled = schemeWin && b.dataset.mode !== 'data'; });
  $('#modes').title = schemeWin ? 'Схема открыта в отдельном окне' : '';
  $('#foot').innerHTML = `<span>Модуль схемы: <b>${g.state === 'ok' ? `готов · ${fmt(g.ms / 1000, 1)} с` : g.state === 'error' ? 'ошибка' : g.state === 'msg' ? 'нет шаблона' : 'запуск'}</b></span><span>Библиотека УГО: <b>ITP_UGO ${esc(S.libVersion || '—')}</b></span><span>Шаблон: <b>${esc(templateId() || '—')}</b></span><span>Формат: <b>${esc(g.format || '—')}</b></span><span>Файл: <b>${esc(S.path || 'не сохранён')}</b></span><span>Программа: <b>${esc(S.appVersion || '—')}</b></span>
    <span class="uictl"><button data-ui="compact" title="Плотность строк">${UI.compact ? 'Компактно' : 'Удобно'}</button><button data-ui="-" title="Мельче (Ctrl −)">−</button><b>${Math.round(UI.zoom * 100)} %</b><button data-ui="+" title="Крупнее (Ctrl +)">+</button></span>`;
}
/** Пояснение шага — под «?» у заголовка: нужно один раз, а место занимает всегда. */
function foldHelp(pg) {
  for (const p of pg.querySelectorAll('.ph>div>p:not(.keep)')) {
    const h = p.previousElementSibling, b = document.createElement('button');
    if (!h) continue;
    const set = on => { p.hidden = !on; b.setAttribute('aria-expanded', String(on)); };
    Object.assign(b, {className: 'hq', type: 'button', textContent: '?', title: p.textContent.trim(), onclick: () => { S.help[S.step] = p.hidden; set(p.hidden); }});
    b.setAttribute('aria-label', 'Пояснение к шагу'); h.append(b); set(!!S.help[S.step]);
  }
}
function renderPage() {
  const pg = $('#page'), fk = pg.contains(document.activeElement) ? focusKey(document.activeElement) : null;
  S.fi = fieldIssues();
  pg.innerHTML = (approved() ? `<div class="banner o"><b>Версия ${D().ver} утверждена${D().approvedBy ? ' · ' + esc(D().approvedBy) : ''}</b><span>Данные заблокированы. Изменения — через новую версию.</span></div>` : '') + P[S.step]();
  if (approved()) pg.querySelectorAll('input,select,textarea').forEach(e => { e.disabled = true; });
  foldHelp(pg);
  bindPage();
  if (fk) pg.querySelector(fk)?.focus({preventScroll: true});
  if (S.step === 'docs' && S.hlPos) { $('#hlRow')?.scrollIntoView({block: 'center'}); S.hlPos = null; }
  if (S.step === 'check' && S.hlRv) { pg.querySelector(`[data-rvgo="${S.hlRv}"]`)?.closest('.chk')?.classList.add('flash'); S.hlRv = null; }
}
function render() { renderChrome(); renderPage(); requestAnimationFrame(drawPane); }

function setPath(path, val) { const ks = path.split('.'); let o = D(); for (const k of ks.slice(0, -1)) o = o[k]; o[ks.at(-1)] = val; }
const toNum = (v, unit = '') => parseQty(v, unit);
const OPTIONAL = new Set(['gvs.hcwMax']);    // поле можно очистить: значение не задано
function bad(e) { e.classList.add('inv'); toast(`Не понял значение «${e.value}». Можно число, выражение (2×180+40) или число с единицей (7 кгс/см²).`, 5000); e.value = e._orig ?? ''; setTimeout(() => e.classList.remove('inv'), 1500); }
function markCircuitRow() { $('#page').querySelectorAll('tr[data-circ]').forEach(t => t.classList.toggle('on', t.dataset.circ === S.circuit)); }
function bindPage() {
  const pg = $('#page');
  pg.querySelectorAll('[data-p]').forEach(e => { e.onchange = () => { const v = toNum(e.value, unitOf(e)); if (v === null && !e.value.trim() && OPTIONAL.has(e.dataset.p)) { setPath(e.dataset.p, null); touch(); return; } if (v === null) { bad(e); return; } setPath(e.dataset.p, v); e.value = plain(v); touch(true); }; });
  pg.querySelectorAll('[data-s]').forEach(e => { e.onchange = () => { setPath(e.dataset.s, e.value); touch(e.dataset.s.startsWith('gvs.')); }; });
  pg.querySelectorAll('[data-b]').forEach(e => { e.onchange = () => { setPath(e.dataset.b, !!e.value); touch(); }; });
  pg.querySelectorAll('[data-n]').forEach(e => { e.onchange = () => { setPath(e.dataset.n, +e.value); touch(true); }; });
  pg.querySelectorAll('[data-pp]').forEach(e => { e.onchange = () => { const [k, i] = e.dataset.pp.split('.'), v = toNum(e.value, punit); if (v === null) { bad(e); return; } D().tu[k][+i] = v / PK[punit]; touch(true); }; });
  pg.querySelectorAll('[data-pq]').forEach(e => { e.onchange = () => { const v = toNum(e.value, punit); if (v === null) { bad(e); return; } D().tu[e.dataset.pq] = v / PK[punit]; touch(true); }; });
  pg.querySelectorAll('[data-tb]').forEach(e => { e.onchange = () => { const [i, j] = e.dataset.tb.split('.'), v = toNum(e.value, '°C'); if (v === null) { bad(e); return; } D().tu.table[+i][+j] = v; touch(); }; });
  pg.querySelectorAll('[data-c]').forEach(e => { e.onchange = () => { const [i, k] = e.dataset.c.split('.'), c = D().circuits[+i]; if (k === 'pa' && !e.value.trim()) c.pa = null; else if (typeof c[k] === 'number' || k === 'pa') { const v = toNum(e.value, unitOf(e)); if (v === null) { bad(e); return; } c[k] = v; } else c[k] = e.value; touch(true); }; });
  for (const [p, iss] of Object.entries(S.fi)) { const m = /^circuits\.(\d+)\.(\w+)$/.exec(p); const el = m && pg.querySelector(`[data-c="${m[1]}.${m[2]}"]`); if (el) { el.classList.add(iss.some(x => x[0] === 'e') ? 'ie' : 'iw'); el.title = iss.map(x => x[1]).join('\n'); } }
  pg.querySelectorAll('[data-eq]').forEach(e => { e.onchange = () => {
    const [code, k0] = e.dataset.eq.split('|'), r = rowByKey(k0); if (!r) return;
    const v = eqValue(code, e.value); if (v === null) { bad(e); return; }
    setEquipment(r.keys, code, v); S.pickOpen = k0; touch(true, `Подбор поз. ${r.pos}`);
  }; });
  pg.querySelectorAll('tr[data-pk]').forEach(tr => { tr.onclick = () => { const k = tr.dataset.pk; S.pickOpen = S.pickOpen && rowByKey(k)?.keys.includes(S.pickOpen) ? null : k; renderPage(); if (S.pickOpen) { $('#page').querySelector('tr.pe')?.scrollIntoView({block: 'nearest', behavior: 'smooth'}); selectPos(rowByKey(k)?.pos); } }; });
  pg.querySelectorAll('[data-pkf]').forEach(b => { b.onclick = () => { S.pickFilter = b.dataset.pkf; renderPage(); }; });
  pg.querySelectorAll('[data-pkshow]').forEach(b => { b.onclick = () => selectPos(b.dataset.pkshow); });
  pg.querySelectorAll('[data-pkclr]').forEach(b => { b.onclick = () => { const r = rowByKey(b.dataset.pkclr); if (!r) return; for (const k of r.keys) delete D().equipment[k]; touch(true, `Подбор поз. ${r.pos} очищен`); }; });
  pg.querySelectorAll('[data-ans]').forEach(b => { b.onclick = importAnswers; });
  const ol2 = $('#bOl2'); if (ol2) ol2.onclick = doQuestionnaires;
  pg.querySelectorAll('[data-gof]').forEach(b => { b.onclick = () => goPath(b.dataset.gof); });
  pg.querySelectorAll('[data-rvf]').forEach(b => { b.onclick = () => { const f = b.closest('.f'); addReview({type: 'field', path: b.dataset.rvf, label: `Поле: ${f.querySelector('label').firstChild.textContent.trim()} · ${STEP_NAME[S.step]}`}); }; });
  pg.querySelectorAll('[data-rvs]').forEach(b => { b.onclick = () => { const [id, st] = b.dataset.rvs.split(':'); setReview(id, st); }; });
  pg.querySelectorAll('[data-rvgo]').forEach(b => { b.onclick = () => { const r = D().review.find(x => x.id === b.dataset.rvgo); if (r) goReview(r); }; });
  pg.querySelectorAll('[data-cmpok]').forEach(b => { b.onclick = () => { const v = S.cmp.vs[+b.dataset.cmpok]; v.accept(); S.cmp = null; touch(true, `Принят вариант: ${v.label}`); }; });
  const cb = $('#bCmp'); if (cb) cb.onclick = runCompare;
  const cw = $('#cmpWhat'); if (cw) cw.onchange = () => { S.cmp = null; renderPage(); };
  pg.querySelectorAll('tr[data-circ]').forEach(tr => { tr.onclick = e => { if (e.target.closest('input,select,button')) return; S.circuit = tr.dataset.circ; markCircuitRow(); overlays(); focusModule(S.circuit); }; });
  pg.querySelectorAll('[data-del]').forEach(e => { e.onclick = () => { D().circuits.splice(+e.dataset.del, 1); touch(true); }; });
  pg.querySelectorAll('[data-mv]').forEach(e => { e.onclick = () => { const [i, dir] = e.dataset.mv.split(':').map(Number), L = D().circuits, j = i + dir; if (j < 0 || j >= L.length) return; [L[i], L[j]] = [L[j], L[i]]; touch(true, `Порядок контуров: ${L[j].id} ${dir < 0 ? 'выше' : 'ниже'}`); }; });
  pg.querySelectorAll('[data-cp]').forEach(e => { e.onclick = () => copyCircuit(+e.dataset.cp); });
  bindPage08(pg);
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
  D().calcSnap = calcSnapshot();
  try { await call('save', {path, project: D()}); S.path = path; S.dirty = false; addRecent(path); renderChrome(); if (S.step === 'home' || S.step === 'docs') renderPage(); toast('Сохранено'); return true; }
  catch (e) { toast('Не удалось сохранить: ' + e.message, 6000); return false; }
}
/** Проект из файла: недостающие поля (файлы прежних версий программы) — из значений по умолчанию. */
function fromFile(p) {
  const d = Object.assign(EXAMPLE(), p);
  d.cfg = {...CFG(), ...(p.cfg || {})};
  d.gvs = {...EXAMPLE().gvs, ...(p.gvs || {})};
  d.gvs.z2 = {...Z2(), ...(p.gvs?.z2 || {})};
  for (const c of d.circuits) if (c.conn === 'зависимое') c.conn = 'насос смешения';      // до 0.10 — без вида схемы
  if (!d.tu.rddPlace) d.tu.rddPlace = 'return';
  d.sheet = {...EXAMPLE().sheet, ...(p.sheet || {})};
  for (const k of ['meters', 'revisions']) d[k] = Array.isArray(p[k]) ? p[k] : [];
  for (const k of ['shifts', 'tasks', 'pipeLen']) d[k] = p[k] && typeof p[k] === 'object' ? p[k] : {};
  d.room = p.room || null;
  d.review = Array.isArray(p.review) ? p.review : [];
  d.log = Array.isArray(p.log) ? p.log : [];
  d.versions = Array.isArray(p.versions) ? p.versions : [];
  return d;
}
function resetView() { view._sel = null; S.circuit = null; S.zoom = 1; S.cmp = null; S.pickOpen = null; S.modOn = null; $('#chg').hidden = true; resetHistory(); }
async function openProject() {
  if (!TAURI) { toast('Открытие файла работает в установленной программе'); return; }
  if (!await confirmDiscard()) return;
  const path = await TAURI.dialog.open({multiple: false, filters: FILTER});
  if (path) openPath(path);
}
async function openPath(path) {
  try { const r = await call('open', {path}); S.d = fromFile(r.project); S.path = path; S.dirty = false; S.exportRes = S.olRes = S.relRes = S.repRes = S.hxRes = S.hx = S.pmpRes = S.pmp = S.vlvRes = S.vlv = S.relSel = S.taskRes = S.taskDiff = null; addRecent(path); resetView(); S.opened = r.calc_changes ? {ver: r.app_version, changes: r.calc_changes, snap: r.project.calcSnap || null} : null; go('home'); scheduleGen(0); }
  catch (e) { toast(e.message, 6000); }
}
function startProject(d, dirty = false, step = 'object') {
  S.d = fromFile(d); S.path = null; S.dirty = dirty; S.exportRes = S.olRes = S.relRes = S.repRes = S.hxRes = S.hx = S.pmpRes = S.pmp = S.vlvRes = S.vlv = S.relSel = S.taskRes = S.taskDiff = null; resetView(); go(step); scheduleGen(0);
}
async function newProject() {
  let tpl = [];
  try { tpl = (await call('templates')).items; } catch { /* шаблонов нет — только мастер и пустой проект */ }
  const b = modal(`<div class="mh"><h2>Новый проект</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><div class="np">
      <button class="npc pri" data-np="wizard"><b>Мастер — 4 шага</b><span>Объект → ТУ → контуры → ГВС. Только обязательные поля, проверка перед «Дальше».</span></button>
      <button class="npc" data-np="blank"><b>Пустой проект</b><span>Все разделы сразу; под пустыми полями — откуда взять значение.</span></button>
      <button class="npc" data-np="example"><b>Пример</b><span>Жилой дом, два контура отопления, ГВС по двухступенчатой схеме.</span></button></div>
    <h3 class="h3">Шаблоны мастерской</h3>
    ${tpl.length ? `<div class="tpl">${tpl.map((t, i) => `<div class="tpr"><div><b>${esc(t.name)}</b><div class="sub">${esc(t.note || '')}${t.saved ? ` · ${esc(new Date(t.saved).toLocaleDateString('ru-RU'))}` : ''}</div></div>
      <button class="btn sm pri" data-npt="${i}">Создать</button><button class="link" data-npd="${i}">Удалить</button></div>`).join('')}</div>`
      : '<p class="sub">Шаблонов пока нет. Откройте типовой проект и «Файл → Сохранить как шаблон…» — контуры, настройки расчёта, подписи и подбор войдут в шаблон.</p>'}</div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button></div>`, true);
  const go2 = async f => { if (!await confirmDiscard()) return; closeModal(); f(); };
  b.querySelector('[data-np="wizard"]').onclick = () => go2(() => wizard());
  b.querySelector('[data-np="blank"]').onclick = () => go2(() => startProject(blankProject()));
  b.querySelector('[data-np="example"]').onclick = () => go2(() => startProject(EXAMPLE()));
  b.querySelectorAll('[data-npt]').forEach(x => { x.onclick = () => go2(async () => {
    try { const r = await call('template_load', {name: tpl[+x.dataset.npt].name}); startProject(fromTemplate(r.project), true); toast(`Проект по шаблону «${r.name}»: укажите шифр, объект и ТУ`, 5000); }
    catch (e) { toast('Шаблон не открылся: ' + e.message, 6000); }
  }); });
  b.querySelectorAll('[data-npd]').forEach(x => { x.onclick = async () => {
    const t = tpl[+x.dataset.npd];
    if (TAURI && !await TAURI.dialog.ask(`Удалить шаблон «${t.name}»?`, {title: 'ИТП-Конструктор', kind: 'warning', okLabel: 'Удалить', cancelLabel: 'Отмена'})) return;
    try { await call('template_delete', {name: t.name}); newProject(); } catch (e) { toast(e.message, 6000); }
  }; });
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
  if (step === 'ready') step = 'docs';          // до 0.16 готовность была отдельным шагом: адреса и ссылки прежние
  if (step !== S.step) S.nav = {};               // раскрытые вручную этапы меню — до перехода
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
function setZoom(z) { S.zoom = z; SchemeView.draw(view, S.gen, z); updMini(); }
window.addEventListener('hashchange', () => go(location.hash.slice(1)));
window.addEventListener('resize', () => drawPane());
$('#dX').onclick = () => { $('#drawer').classList.remove('open'); };
const menu = $('#fileMenu');
const closeMenu = () => { menu.classList.remove('open'); $('#bFile').setAttribute('aria-expanded', 'false'); };
const FILE = {new: newProject, open: openProject, save: () => saveProject(false), saveas: () => saveProject(true), export: () => go('docs'), window: openSchemeWindow, answers: importAnswers, log: openLog,
  tasks: () => go('docs'), update: () => updCheck(true), wizard: () => confirmDiscard().then(ok => ok && wizard()), tpl: saveTemplate, tu: () => tuFromPdf(), catalog: openCatalog, report: doReport, release: doRelease, settings: () => openSettings(), hxprot: doHxProtocol, pmpprot: doPmpProtocol};
document.addEventListener('click', e => {
  const f = e.target.closest('[data-file]'); if (f) { closeMenu(); FILE[f.dataset.file](); return; }
  if (e.target.closest('#bFile')) { const o = !menu.classList.contains('open'); menu.classList.toggle('open', o); $('#bFile').setAttribute('aria-expanded', String(o)); return; }
  if (!e.target.closest('#fileMenu')) closeMenu();
  const m = e.target.closest('[data-mode]'); if (m && !m.disabled) { setMode(m.dataset.mode); return; }
  const g = e.target.closest('[data-go]'); if (g) go(g.dataset.go);
  const u = e.target.closest('[data-ui]'); if (u) { const k = u.dataset.ui; setUi(k === 'compact' ? {compact: !UI.compact} : {zoom: UI.zoom + (k === '+' ? 0.1 : -0.1)}); }
  if (e.target.closest('[data-refs="cfg"]') && S.step !== 'calc') { hideTip(); go('calc'); }
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') { $('#dX').click(); closeMenu(); closeCmd(); closeModal(); hideTip(); $('#layMenu').classList.remove('open'); if (S.spot) { S.spot = false; S.modOn = null; drawMods(); overlays(); } }
  if (e.ctrlKey && !e.altKey) {
    const k = e.key.toLowerCase(), inText = e.target.matches?.('input:not([type=checkbox]),textarea');
    if (e.code === 'Comma') { e.preventDefault(); openSettings(); return; }
    if (k === 'k' || k === 'л') { e.preventDefault(); openCmd(); return; }
    if ((k === 'z' || k === 'я') && !inText) { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
    if ((k === 'y' || k === 'н') && !inText) { e.preventDefault(); redo(); return; }
    if (k === 'h' || k === 'р') { e.preventDefault(); openLog(); return; }
    if (k === '=' || k === '+') { e.preventDefault(); setUi({zoom: UI.zoom + 0.1}); return; }
    if (k === '-') { e.preventDefault(); setUi({zoom: UI.zoom - 0.1}); return; }
    if (k === '0') { e.preventDefault(); setUi({zoom: 1}); return; }
    if (k === 's' || k === 'ы') { e.preventDefault(); saveProject(e.shiftKey); }
    if (k === 'o' || k === 'щ') { e.preventDefault(); openProject(); }
    if (k === 'n' || k === 'т') { e.preventDefault(); newProject(); }
    if (e.shiftKey && (k === 'w' || k === 'ц')) { e.preventDefault(); openSchemeWindow(); }
  }
});
$('#bWin').onclick = openSchemeWindow;
$('#bUndo').onclick = undo; $('#bRedo').onclick = redo;
$('#hRv').onclick = () => go('check');
$('#page').addEventListener('paste', onPaste);
bindSmartInputs($('#page'));
applyUi();
$('#role').onchange = e => { S.role = e.target.value; render(); };
$('#bSend').onclick = () => {
  const d = D();
  const was = d.status;
  if (S.role !== 'gip') d.status = 'rev';
  else if (!approved()) {
    d.status = 'ok'; d.approvedBy = `ГИП, ${new Date().toLocaleDateString('ru-RU')}`;
    d.versions = [...(d.versions || []).filter(v => v.ver !== d.ver), {ver: d.ver, at: Date.now(), by: d.approvedBy, data: versionData()}].slice(-20);
  }
  else { d.status = 'draft'; d.ver++; d.approvedBy = ''; d.review = []; }
  const nm = {draft: 'черновик', rev: 'на проверке', ok: 'утверждена'};
  d.log.push({t: Date.now(), r: S.role === 'gip' ? 'ГИП' : 'Инженер', w: `Версия ${d.ver}`, a: nm[was], b: nm[d.status]});
  S.cur = snap();
  S.dirty = true; render();
};
document.querySelectorAll('[data-zoom]').forEach(b => { b.onclick = () => { const k = +b.dataset.zoom; setZoom(!k || k < 0 && S.zoom <= 1 ? fitZoom() : SchemeView.step(S.zoom, k)); }; });
SchemeView.panZoom(view, () => S.zoom, setZoom);
if (TAURI?.window?.getCurrentWindow) {
  const w = TAURI.window.getCurrentWindow();
  w.onCloseRequested(async ev => {
    if (S.dirty && !await confirmDiscard()) { ev.preventDefault(); return; }
    const sw = await TAURI.webviewWindow.WebviewWindow.getByLabel('scheme');   // окно схемы без главного не нужно
    if (sw) await sw.destroy();
  });
}

/* ====================== 0.8: удобство и выпуск ====================== */

/* ---------- подсказки «откуда взять» под пустыми полями ---------- */
const HINTS = {
  'project.code': 'договор или задание на проектирование',
  'project.name': 'задание на проектирование',
  'project.addr': 'строительный адрес — ГПЗУ или задание',
  'project.tuNo': 'первая страница ТУ; «ТУ из PDF…» заполнит сам',
  'project.tso': 'организация, выдавшая ТУ',
  'tu.p1': 'ТУ: «давление в подающем трубопроводе в точке подключения»',
  'tu.p2': 'ТУ: «давление в обратном трубопроводе в точке подключения»',
  'tu.pst': 'ТУ: статическое давление (напор при остановке сети)',
  'tu.sumP1': 'ТУ: давления в летний (межотопительный) период',
  'tu.tau1': 'ТУ: «температурный график» — например 130/70',
  'tu.cut': 'ТУ: срезка графика и температура в точке излома',
  'tu.sumTau1': 'ТУ: температура подачи летом',
  'tu.qHeat': 'ТУ: «разрешённая тепловая нагрузка»; Гкал/ч переводятся сами',
  'tu.meter': 'ТУ: раздел «требования к узлу учёта»',
  'gvs.qmax': 'раздел ВК: максимальный часовой расход теплоты на ГВС',
  'gvs.qavg': 'раздел ВК: средний часовой расход теплоты на ГВС',
  'gvs.circ': 'раздел ВК: теплопотери циркуляционных трубопроводов',
  'gvs.dpCirc': 'раздел ВК: потери давления в циркуляционном кольце', 'gvs.z2.dpCirc': 'раздел ВК, вторая зона: потери в циркуляционном кольце',
  'gvs.hreq': 'раздел ВК: требуемый напор на выходе из ИТП',
  'gvs.hcw': 'ТУ водоканала: гарантированный напор в точке подключения',
  'gvs.z2.qmax': 'раздел ВК, вторая зона',
  'gvs.z2.hreq': 'раздел ВК, вторая зона: требуемый напор',
  'sheet.dev': 'фамилия для основной надписи'
};
const getPath = (path, o = D()) => path.split('.').reduce((a, k) => a?.[k], o);
function setPathOn(o, path, val) { const ks = path.split('.'); for (const k of ks.slice(0, -1)) o = o[k]; o[ks.at(-1)] = val; }
function saveUi() { try { localStorage.setItem('itp-ui', JSON.stringify(UI)); } catch { /* настройка на сеанс */ } }

/* ---------- цвет трубопровода в таблицах — как на схеме ---------- */
const pipeColor = code => S.gen.pick?.pipes.find(p => p.code === code)?.color;
const pipeSw = s => String(s || '').split('/').map(x => x.trim()).filter(Boolean)
  .map(c => { const col = pipeColor(c); return col ? `<i class="sw" style="background:${esc(col)}" title="${esc(c)} — цвет на схеме"></i>` : ''; }).join('');

/* ---------- быстрая правка подбора в карточке элемента ---------- */
function quickEdit(spec) {
  if (!spec?.fields?.length || approved()) return '';
  return `<div class="kg">Подбор<span class="kgs">Enter — сохранить и к следующей позиции без подбора</span></div><div class="qe">${spec.fields.map(f =>
    `<label><span>${esc(f.label)}</span><span class="vin"><input class="${f.code in EQ_DEC ? '' : 't'}" data-qe="${f.code}" value="${esc(f.value)}" placeholder="${esc(f.calc ? 'расчёт ' + f.calc : '')}"><span class="u">${esc(f.unit)}</span></span></label>`).join('')}</div>`;
}
function bindQuickEdit(el, spec) {
  el.querySelectorAll('[data-qe]').forEach(inp => {
    inp.onfocus = () => { inp._orig = inp.value; };
    inp.onchange = () => {
      const v = eqValue(inp.dataset.qe, inp.value);
      if (v === null) { bad(inp); return; }
      setEquipment(spec.keys, inp.dataset.qe, v); touch(S.step === 'pick', `Подбор поз. ${spec.pos}`);
    };
    inp.onkeydown = e => {
      if (e.key === 'Escape') { inp.value = inp._orig ?? inp.value; e.stopPropagation(); inp.blur(); return; }
      if (e.key !== 'Enter') return;
      e.preventDefault(); inp.blur();
      nextUnpicked(spec.pos);
    };
  });
}
function nextUnpicked(pos) {
  const sp = S.gen.spec, i = sp.findIndex(r => String(r.pos) === String(pos));
  for (let k = 1; k < sp.length; k++) {
    const r = sp[(i + k) % sp.length];
    if (r.status === 'ok' || !r.fields?.length) continue;
    selectPos(r.pos);
    requestAnimationFrame(() => requestAnimationFrame(() => { const f = $('#card [data-qe]'); f?.focus(); f?.select(); }));
    return;
  }
  toast('Других позиций без подбора нет');
}
/** После пересборки — мигнуть строками и карточкой, у которых поменялись значения. */
function flashChanged() {
  const keys = S.chg; S.chg = null;
  if (!keys?.length || !S.gen.pick) return;
  const pos = new Set(S.gen.pick.elements.filter(e => e.pos && keys.includes(e.key)).map(e => e.pos));
  const blink = n => { n.classList.remove('flash'); void n.offsetWidth; n.classList.add('flash'); };
  for (const p of pos) $('#page').querySelectorAll(`tr[data-pos="${CSS.escape(p)}"]`).forEach(blink);
  if (view._sel?.key && keys.includes(view._sel.key)) blink($('#card'));
}

/* ---------- слои схемы: только просмотр, DXF не меняется ---------- */
const LAYERS = [['kip', 'КИП'], ['auto', 'Автоматика и сигналы'], ['leaders', 'Выноски'], ['dn', 'Подписи DN']];
function drawLayers() {
  $('#layList').innerHTML = '<div class="sub lyn">Слои</div>' + LAYERS.map(([k, l]) => `<label class="lyr"><input type="checkbox" data-lay="${k}"${S.hidden.includes(k) ? '' : ' checked'}> ${l}</label>`).join('')
    + '<div class="sub lyn">Слои — только просмотр: в DXF и на печати всё на месте.</div>';
  const b = $('#bLay'); b.classList.toggle('on', S.hidden.length > 0); b.title = `Вид схемы: линии автоматики, пересечения труб, слои${S.hidden.length ? `. Скрыто слоёв: ${S.hidden.length}` : ''}`;
}
function toggleLayer(k) { setLayers(S.hidden.includes(k) ? S.hidden.filter(x => x !== k) : [...S.hidden, k]); }
async function setLayers(list) {
  S.hidden = list; UI.hidden = list; saveUi(); drawLayers();
  if (genBusy || genTimer || S.docStale || S.gen.state !== 'ok') { scheduleGen(0); return; }
  setPaneState('busy');
  try { const r = await call('render', {hidden: list}); S.gen.svg = r.svg; S.gen.at = Date.now(); }
  catch (e) { toast('Схема не перерисована: ' + e.message, 5000); }
  drawPane();
}
$('#bLay').onclick = e => { e.stopPropagation(); drawLineStyles();
  const m = $('#layMenu'), r = m.getBoundingClientRect(), z = m.offsetHeight ? r.height / m.offsetHeight : 1, down = innerHeight - r.bottom, up = down < 420 && r.top > down;
  m.classList.toggle('up', up); m.querySelector('.menu-list').style.maxHeight = ((up ? r.top : down) / z - 16) + 'px';   // меню не выходит за окно: панель схемы бывает низкой
  m.classList.toggle('open');
};
$('#layList').onchange = e => { const k = e.target.dataset.lay; if (k) toggleLayer(k); };
document.addEventListener('click', e => { if (!e.target.closest('#layMenu')) $('#layMenu').classList.remove('open'); });

/* ---------- оформление линий: меняет чертёж, а не только просмотр ---------- */
function drawLineStyles() {
  const off = approved() ? ' disabled' : '';
  $('#styList').innerHTML = Object.entries(LINE_STYLES).map(([k, [t, vs]]) => `<div class="sub lyn">${t}</div>`
    + Object.entries(vs).map(([v, l]) => `<label class="lyr"><input type="radio" name="sty-${k}" value="${v}"${lineStyle(k) === v ? ' checked' : ''}${off}> ${l}</label>`).join('')).join('')
    + `<div class="sub lyn">${off ? 'Версия утверждена, правка закрыта.' : 'Попадает в DXF и на печать.'}</div>`;
}
$('#styList').onchange = e => { D().sheet[e.target.name.slice(4)] = e.target.value; touch(true); };

/* ---------- схема справа или снизу, граница перетаскивается; запоминается для шага ---------- */
function orient(st = S.step) { return UI.split?.[st]?.o || (innerWidth >= 1680 ? 'right' : 'bottom'); }
function applySplit(mode) {
  const m = $('main.data'), sz = UI.split?.[S.step]?.p, right = orient() === 'right';
  Object.assign(m.style, {width: '', height: '', maxHeight: '', flex: ''});
  $('#spl').hidden = mode !== 'split';
  $('#bOri').title = right ? 'Поставить схему под данными' : 'Поставить схему справа от данных'; $('#bOri').setAttribute('aria-label', $('#bOri').title);
  if (mode !== 'split') return;
  if (right) m.style.width = ((sz || 0.46) * 100).toFixed(1) + '%';
  else if (sz) Object.assign(m.style, {height: (sz * 100).toFixed(1) + '%', maxHeight: 'none', flex: 'none'});
}
function toggleOrient() { UI.split = {...UI.split, [S.step]: {o: orient() === 'right' ? 'bottom' : 'right'}}; S.zoom = 1; S.modOn = null; S.spot = false; setUi({}); }
$('#bOri').onclick = toggleOrient;
(() => {
  const h = $('#spl');
  h.onpointerdown = e => {
    const w = $('#work').getBoundingClientRect(), right = orient() === 'right', m = $('main.data');
    h.setPointerCapture(e.pointerId); h.classList.add('on');
    h.onpointermove = ev => {
      const p = Math.min(0.8, Math.max(0.2, right ? (ev.clientX - w.left) / w.width : (ev.clientY - w.top) / w.height)); h._p = p;
      if (right) m.style.width = p * 100 + '%'; else Object.assign(m.style, {height: p * 100 + '%', maxHeight: 'none', flex: 'none'});
    };
    h.onpointerup = () => { h.onpointermove = null; h.classList.remove('on'); if (h._p) { UI.split = {...UI.split, [S.step]: {o: orient(), p: h._p}}; h._p = 0; setUi({}); } };
  };
  h.ondblclick = () => { UI.split = {...UI.split, [S.step]: {o: orient()}}; setUi({}); };
  let t; window.addEventListener('resize', () => { if (UI.split?.[S.step]?.o) return; clearTimeout(t); t = setTimeout(renderChrome, 150); });
})();

/* ---------- ТУ из PDF ---------- */
const fileB64 = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => no(r.error); r.readAsDataURL(f); });
/** Значения из текстового PDF ТУ — в окно сверки; target — проект или черновик мастера, onDone — вернуться в мастер. */
async function tuFromPdf(file, target, onDone) {
  if (!target && approved()) { toast('Версия утверждена — данные не меняются'); return; }
  if (!file) {
    const inp = $('#fPdf'); inp.value = '';
    inp.onchange = () => { if (inp.files[0]) tuFromPdf(inp.files[0], target, onDone); };
    inp.click(); return;
  }
  if (!/\.pdf$/i.test(file.name)) { toast('Нужен файл PDF с текстом ТУ'); return; }
  toast(`Читаю «${file.name}»…`, 30000);
  try {
    const r = await call('parse_tu', {data: await fileB64(file)});
    toast(r.found.length ? `Найдено значений: ${r.found.length}` : 'Знакомых значений не нашлось');
    showTu(r, file.name, target, onDone);
  } catch (e) { toast('ТУ не прочитаны: ' + e.message, 8000); onDone?.(0); }
}
function showTu(r, name, target, onDone) {
  const tgt = target || D(), F = r.found;
  const val = (v, u) => v === null || v === undefined || v === '' ? '—' : typeof v === 'number' ? `${plain(v, 3)} ${u}` : String(v);
  const b = modal(`<div class="mh"><h2>ТУ из PDF</h2><button class="x" id="tuX1" aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 8px">${esc(name)} · страниц ${r.pages}. Отметьте, что внести. Значения «проверить» (диапазон, среднее) не отмечены — сверьте с фрагментом.</p>
    <div class="mb">${F.length ? `<table class="itab tut"><thead><tr><th></th><th>Параметр</th><th>Сейчас</th><th>Из ТУ</th><th>Где в ТУ</th></tr></thead><tbody>${F.map((f, i) =>
      `<tr><td><input type="checkbox" data-tu="${i}"${f.sure ? ' checked' : ''} aria-label="${esc(f.label)}"></td><td>${esc(f.label)}${f.sure ? '' : ' <span class="pre">проверить</span>'}</td>
      <td class="muted nw">${esc(val(getPath(f.path, tgt), f.unit))}</td><td class="nw"><b>${esc(val(f.value, f.unit))}</b></td><td class="sub">стр. ${f.page}<div class="snip">«${esc(f.snippet)}»</div></td></tr>`).join('')}</tbody></table>`
      : '<p class="muted">В тексте не нашлось знакомых формулировок (номер ТУ, давления, график, нагрузки). Внесите значения вручную.</p>'}</div>
    <div class="mf"><span class="sub" id="tuN"></span><span style="flex:1"></span><button class="btn" id="tuX">Отмена</button><button class="btn pri" id="tuOk"${F.length ? '' : ' disabled'}>Принять</button></div>`, true);
  const cntN = () => { const n = b.querySelectorAll('[data-tu]:checked').length; b.querySelector('#tuN').textContent = `Отмечено: ${n}`; };
  b.onchange = cntN; cntN();
  const cancel = () => { closeModal(); onDone?.(0); };
  b.querySelector('#tuX').onclick = cancel; b.querySelector('#tuX1').onclick = cancel;
  b.querySelector('#tuOk').onclick = () => {
    let n = 0;
    b.querySelectorAll('[data-tu]:checked').forEach(x => { const f = F[+x.dataset.tu]; setPathOn(tgt, f.path, f.value); n++; });
    closeModal();
    if (onDone) onDone(n);
    else if (n) { touch(true, `ТУ из PDF: ${n} знач.`); toast(`Внесено из ТУ: ${n}`); }
  };
}
(() => {   // перетаскивание PDF в окно программы
  let n = 0;
  const files = e => [...(e.dataTransfer?.types || [])].includes('Files');
  document.addEventListener('dragenter', e => { if (files(e)) { n++; $('#drop').hidden = false; } });
  document.addEventListener('dragleave', e => { if (files(e) && --n <= 0) { n = 0; $('#drop').hidden = true; } });
  document.addEventListener('dragover', e => { if (files(e)) e.preventDefault(); });
  document.addEventListener('drop', e => {
    if (!files(e)) return;
    e.preventDefault(); n = 0; $('#drop').hidden = true;
    const f = e.dataTransfer.files[0]; if (!f) return;
    if (WZ && !$('#modal').hidden) { wzRead(); tuFromPdf(f, WZ.d, () => wzDraw()); } else tuFromPdf(f);
  });
})();

/* ---------- новый проект: пустой, из шаблона, мастер ---------- */
function blankProject() {
  const d = EXAMPLE();
  Object.assign(d.project, {code: '', name: '', addr: '', tuNo: '', customer: '', tso: ''});
  Object.assign(d.tu, {p1: [null, null, null], p2: [null, null, null], pst: null, sumP1: null, sumP2: null, tau1: null, tau2: null, cut: null, brk: null,
    sumTau1: null, table: [], qHeat: null, qGvs: null});
  d.circuits = [{id: 'C1', type: 'Отопление', name: 'Отопление', pipes: 'Т11/Т21', q: null, t1: 80, t2: 60, conn: 'авто', dp: null, h: null, v: null, pa: null, hx: '1×100 %', pump: '1 раб. + 1 рез.'}];
  Object.assign(d.gvs, {qmax: null, qavg: null, circ: null, hreq: null, hcw: null, hcwMax: null, dpCirc: null});
  return applyShop(d);
}
function versionData() { const {log, review, versions, tasks, calcSnap, revisions, ...rest} = structuredClone(D()); return rest; }
function fromTemplate(p) {
  const d = fromFile(p);
  Object.assign(d.project, {code: '', name: '', addr: '', tuNo: ''});
  return Object.assign(d, {ver: 1, status: 'draft', approvedBy: '', review: [], log: [], versions: [], tasks: {}, revisions: []});
}
let WZ = null;
const WZ_T = ['Объект', 'Технические условия', 'Контуры', 'ГВС'];
const WZ_F = [
  [['project.code', 'Шифр', 't', 1], ['project.name', 'Наименование объекта', 't', 1], ['project.addr', 'Адрес', 't', 1],
    ['project.city', 'Город (температура наружного воздуха по СП 131)', 'sel', 1, '', CITIES], ['project.stage', 'Стадия', 'sel', 1, '', ['П', 'Р']]],
  [['project.tuNo', 'Номер и дата ТУ', 't', 0], ['project.tso', 'ТСО', 't', 0], ['tu.p1.0', 'Давление в подающем P1', 'n', 1, 'МПа'], ['tu.p2.0', 'Давление в обратном P2', 'n', 1, 'МПа'],
    ['tu.pst', 'Статическое давление', 'n', 0, 'МПа'], ['tu.tau1', 'График: τ1 при tн.р', 'n', 1, '°C'], ['tu.tau2', 'График: τ2 при tн.р', 'n', 1, '°C'],
    ['tu.cut', 'Срезка графика', 'n', 0, '°C'], ['tu.brk', 'Точка излома', 'n', 1, '°C'], ['tu.qHeat', 'Нагрузка отопления по ТУ', 'n', 1, 'кВт'], ['tu.qGvs', 'Нагрузка ГВС по ТУ', 'n', 1, 'кВт'],
    ['tu.reqHeat', 'Схема присоединения отопления', 'sel', 0, '', [['independent', 'Независимая'], ['dependent', 'Зависимая'], ['', 'Не задана']]]],
  null,
  [['gvs.qmax', 'Нагрузка ГВС максимальная', 'n', 1, 'кВт'], ['gvs.qavg', 'Нагрузка ГВС средняя', 'n', 1, 'кВт'], ['gvs.circ', 'Теплопотери циркуляции', 'n', 0, 'кВт'],
    ['gvs.hreq', 'Требуемый напор ГВС', 'n', 1, 'м'], ['gvs.hcw', 'Гарантированный напор ХВС', 'n', 1, 'м'], ['gvs.zones', 'Зоны ГВС', 'sel', 1, '', [[1, 'Одна зона'], [2, 'Две зоны — данные 2-й зоны на шаге «ГВС и ХВС»']]]]];
const WZ_C = [['name', 'Наименование', 't'], ['type', 'Тип', 'sel', Object.keys(MAP.type)], ['q', 'Q, кВт', 'n', 'кВт'], ['t1', 't1, °C', 'n', '°C'], ['t2', 't2, °C', 'n', '°C'],
  ['dp', 'Δp сист., кПа', 'n', 'кПа'], ['h', 'Отметка, м', 'n', 'м'], ['v', 'Объём, л', 'n', 'л']];
function wizard(d) { WZ = {i: 0, d: d || blankProject(), err: {}}; wzDraw(); }
function wzInput([path, , kind, , unit, list], d) {
  const v = getPath(path, d);
  if (kind === 'sel') return `<select data-w="${path}">${list.map(o => { const [x, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(x)}"${String(x) === String(v ?? '') ? ' selected' : ''}>${esc(l)}</option>`; }).join('')}</select>`;
  if (kind === 'n') return `<input inputmode="decimal" data-w="${path}" data-u="${esc(unit)}" value="${esc(plain(v, 4))}"><span class="u">${esc(unit)}</span>`;
  return `<input class="t" data-w="${path}" value="${esc(v ?? '')}">`;
}
function wzDraw() {
  const w = WZ, d = w.d, i = w.i, er = w.err;
  const bar = WZ_T.map((t, k) => `<span class="wzs${k === i ? ' on' : k < i ? ' done' : ''}"><i>${k < i ? '✓' : k + 1}</i>${t}</span>`).join('');
  let body;
  if (i === 2) {
    body = `<div class="tw"><table class="itab wzc"><thead><tr>${WZ_C.map(c => `<th>${c[1]}</th>`).join('')}<th></th></tr></thead><tbody>${d.circuits.map((c, k) => `<tr>${WZ_C.map(([key, , kind, a]) => {
      const e = er[`circuits.${k}.${key}`];
      return `<td>${kind === 'sel' ? `<select class="inp" data-wc="${k}.${key}">${opts(a, c[key])}</select>`
        : `<input class="inp${kind === 'n' ? ' r' : ''}${e ? ' inv' : ''}" data-wc="${k}.${key}"${kind === 'n' ? ` data-u="${a}" inputmode="decimal"` : ''} value="${esc(kind === 'n' ? plain(c[key], 3) : c[key] ?? '')}" title="${esc(e || '')}" aria-label="${esc(c.id)} ${key}">`}</td>`;
    }).join('')}<td><button class="link" data-wcd="${k}"${d.circuits.length < 2 ? ' disabled' : ''}>Удалить</button></td></tr>`).join('')}</tbody></table></div>
    <button class="btn sm" id="wzAdd"${d.circuits.length >= 6 ? ' disabled' : ''} style="margin-top:8px">Добавить контур</button>
    ${Object.entries(er).map(([p, m]) => { const x = /^circuits\.(\d+)\.(\w+)/.exec(p); return `<div class="fi e" style="margin-top:6px">${x ? `${esc(d.circuits[+x[1]]?.id)}, ${esc(WZ_C.find(c => c[0] === x[2])?.[1] || x[2])}: ` : ''}${esc(m)}</div>`; }).join('')}
    <p class="sub">Остальное у контура (схема присоединения, резервирование ТО и насосов, Pдоп) — на шаге «Контуры». Трубопроводы — Т1n/Т2n по номеру контура.</p>`;
  } else {
    body = WZ_F[i].map(f => { const hp = HINTS[f[0].replace(/\.\d$/, '')], e = er[f[0]];
      return `<div class="f${e ? ' has-e' : ''}"><label>${esc(f[1])}${f[3] ? '<b class="req">*</b>' : ''}${hp ? `<small>${esc(hp)}</small>` : ''}</label><div class="vin">${wzInput(f, d)}</div><span></span>${e ? `<div class="fi e">${esc(e)}</div>` : ''}</div>`; }).join('');
  }
  const b = modal(`<div class="mh"><h2>Новый проект · мастер</h2><button class="x" data-wzx aria-label="Закрыть">×</button></div>
    <div class="wzbar">${bar}</div>
    <div class="mb">${i === 1 ? '<div class="banner n"><span>ТУ в PDF? Значения подставятся с номером страницы для сверки. Файл можно перетащить в окно.</span><button class="btn sm" id="wzPdf">ТУ из PDF…</button></div>' : ''}<div class="cb wzb">${body}</div></div>
    <div class="mf"><span class="sub"><b class="req">*</b> — обязательные; остальное можно заполнить потом.</span><span style="flex:1"></span>
    ${i ? '<button class="btn" id="wzB">Назад</button>' : '<button class="btn" data-wzx>Отмена</button>'}<button class="btn pri" id="wzN">${i === 3 ? 'Создать проект' : 'Дальше'}</button></div>`, true);
  b.querySelectorAll('[data-wzx]').forEach(x => { x.onclick = () => { WZ = null; closeModal(); }; });
  const q = s => b.querySelector(s);
  if (q('#wzB')) q('#wzB').onclick = () => { wzRead(); w.i--; w.err = {}; wzDraw(); };
  q('#wzN').onclick = () => { const a = wzRead(), c = wzCheck(); if (a && c) { if (i === 3) wzFinish(); else { w.i++; w.err = {}; wzDraw(); } } else wzDraw(); };
  if (q('#wzPdf')) q('#wzPdf').onclick = () => { wzRead(); tuFromPdf(null, d, () => wzDraw()); };
  if (q('#wzAdd')) q('#wzAdd').onclick = () => {
    wzRead(); const ids = new Set(d.circuits.map(c => c.id)); let k = 1; while (ids.has('C' + k)) k++;
    d.circuits.push({id: 'C' + k, type: 'Отопление', name: '', pipes: `Т1${k}/Т2${k}`, q: null, t1: 80, t2: 60, conn: 'авто', dp: null, h: null, v: null, pa: null, hx: '1×100 %', pump: '1 раб. + 1 рез.'});
    w.err = {}; wzDraw();
  };
  b.querySelectorAll('[data-wcd]').forEach(x => { x.onclick = () => { wzRead(); d.circuits.splice(+x.dataset.wcd, 1); w.err = {}; wzDraw(); }; });
  b.onkeydown = e => { if (e.key === 'Enter' && e.target.matches('input')) { e.preventDefault(); q('#wzN').click(); } };
  (b.querySelector('.has-e input, input.inv') || b.querySelector('.mb input, .mb select'))?.focus();
}
function wzRead() {
  const d = WZ.d, er = WZ.err = {}, m = $('#modal');
  const num1 = (el, set, key) => { const s = el.value.trim(); if (!s) { set(null); return; } const v = parseQty(s, el.dataset.u); if (v === null) er[key] = `Не понял «${s}»: число, выражение или число с единицей`; else set(v); };
  m.querySelectorAll('[data-w]').forEach(el => {
    const p = el.dataset.w;
    if (el.tagName === 'SELECT') setPathOn(d, p, p === 'gvs.zones' ? +el.value : el.value);
    else if (el.dataset.u !== undefined) num1(el, v => setPathOn(d, p, v), p);
    else setPathOn(d, p, el.value.trim());
  });
  m.querySelectorAll('[data-wc]').forEach(el => {
    const [k, key] = el.dataset.wc.split('.'), c = d.circuits[+k];
    if (el.dataset.u !== undefined) num1(el, v => { c[key] = v; }, `circuits.${k}.${key}`); else c[key] = el.value.trim();
  });
  return !Object.keys(er).length;
}
function wzCheck() {
  const d = WZ.d, er = WZ.err, i = WZ.i;
  const need = p => { if (!er[p] && !filled(getPath(p, d))) er[p] = 'Обязательное поле'; };
  if (i === 2) {
    d.circuits.forEach((c, k) => {
      for (const key of ['name', 'q', 't1', 't2', 'dp', 'h', 'v']) need(`circuits.${k}.${key}`);
      if (Number.isFinite(c.q) && c.q <= 0) er[`circuits.${k}.q`] = 'нагрузка больше нуля';
      if (Number.isFinite(c.t1) && Number.isFinite(c.t2) && c.t1 <= c.t2) er[`circuits.${k}.t2`] = 'температура обратной ниже подачи';
    });
  } else for (const f of WZ_F[i]) if (f[3]) need(f[0]);
  const t = d.tu;
  if (i === 1) {
    if (t.p1[0] > 2.5) er['tu.p1.0'] = 'Больше 2,5 МПа — проверьте единицы: можно писать «7 кгс/см²»';
    if (t.p1[0] && t.p2[0] && t.p1[0] <= t.p2[0]) er['tu.p2.0'] = 'P2 должно быть меньше P1';
    if (t.tau1 && t.tau2 && t.tau1 <= t.tau2) er['tu.tau2'] = 'τ2 должна быть ниже τ1';
  }
  if (i === 3 && d.gvs.qavg > d.gvs.qmax) er['gvs.qavg'] = 'Средняя нагрузка больше максимальной';
  return !Object.keys(er).length;
}
function wzFinish() {
  const d = WZ.d, t = d.tu; WZ = null; closeModal();
  t.p1 = [t.p1[0], t.p1[1] ?? t.p1[0], t.p1[2] ?? t.p1[0]]; t.p2 = [t.p2[0], t.p2[1] ?? t.p2[0], t.p2[2] ?? t.p2[0]];
  if (t.sumP1 === null) t.sumP1 = t.p1[0];
  if (t.sumP2 === null) t.sumP2 = t.p2[0];
  if (t.sumTau1 === null) t.sumTau1 = t.brk;
  startProject(d, true, 'home');
  toast('Проект создан. Под пустыми полями — откуда взять значения; летние давления приняты равными расчётным', 6000);
}
async function saveTemplate() {
  const b = modal(`<div class="mh"><h2>Сохранить как шаблон</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">Шаблон мастерской: контуры, ГВС, ТУ, настройки расчёта, подписи. В новом проекте по шаблону шифр, объект, адрес и номер ТУ пустые, журнал и замечания не переносятся.</p>
    <label class="pf2"><span>Название</span><input class="inp" id="tpN" value="${esc(D().project.name || '')}"></label>
    <label class="pf2" style="margin-top:8px"><span>Примечание</span><input class="inp" id="tpD" placeholder="например: жилой дом, 2 контура, ГВС двухступенчатая"></label>
    <label class="chkl"><input type="checkbox" id="tpE" checked> С подобранным оборудованием</label></div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="tpOk">Сохранить</button></div>`);
  const n = b.querySelector('#tpN'); n.focus(); n.select();
  b.querySelector('#tpOk').onclick = async () => {
    const name = n.value.trim(); if (!name) { n.focus(); return; }
    const data = versionData(); if (!b.querySelector('#tpE').checked) data.equipment = {};
    try { await call('template_save', {name, project: data, note: b.querySelector('#tpD').value.trim()}); closeModal(); toast(`Шаблон «${name}» сохранён — «Новый проект…»`); }
    catch (e) { toast('Шаблон не сохранён: ' + e.message, 6000); }
  };
}

/* ---------- каталог оборудования мастерской ---------- */
const CAT_KIND = {pump: 'Насос', valve: 'Клапан регулирующий', rdd: 'Регулятор перепада', hx: 'Теплообменник', tank: 'Бак', safety: 'Клапан предохранительный', meter: 'Учёт', auto: 'Автоматика', generic: 'Прочее'};
const CAT_COL = [['MARKA', 'Марка', 170], ['ZAVOD', 'Изготовитель', 120], ['G', 'Q, м³/ч', 62], ['H', 'H, м', 56], ['N', 'N, кВт', 56], ['KVS', 'Kvs', 56], ['DN', 'DN', 50],
  ['DP_SET', 'Уставка, кПа', 66], ['F', 'F, м²', 56], ['V', 'V, л', 56], ['PSET', 'Pнастр, МПа', 66], ['MASSA', 'Масса, кг', 62], ['QH', 'Q:H насоса', 130], ['Z', 'z клапана', 56], ['GAB', 'L×B×H, мм', 110], ['PRIM', 'Примечание', 150]];
async function openCatalog() {
  try { const r = await call('catalog_get'); catDraw({items: r.items, path: r.path, kind: ''}); }
  catch (e) { toast(e.message, 6000); }
}
function catDraw(st) {
  const L = st.items, rows = L.map((x, i) => [x, i]).filter(([x]) => !st.kind || x.kind === st.kind);
  const b = modal(`<div class="mh"><h2>Каталог оборудования мастерской</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 6px">Принятые в мастерской марки. На шаге «Подбор» каталог предлагает подходящие позиции с проверкой по расчёту. Файл: ${esc(st.path)}</p>
    <div class="bar"><div class="chips"><button class="chip${st.kind ? '' : ' on'}" data-catk="">Все · ${L.length}</button>${Object.entries(CAT_KIND).filter(([k]) => L.some(x => x.kind === k)).map(([k, l]) => `<button class="chip${st.kind === k ? ' on' : ''}" data-catk="${k}">${l} · ${L.filter(x => x.kind === k).length}</button>`).join('')}</div>
    <span style="flex:1"></span><select class="inp" id="catK" style="width:auto">${Object.entries(CAT_KIND).map(([k, l]) => `<option value="${k}"${(st.kind || 'pump') === k ? ' selected' : ''}>${l}</option>`).join('')}</select><button class="btn sm" id="catAdd">Добавить</button></div>
    <div class="mb"><div class="tw"><table class="itab catt"><thead><tr><th>Тип</th>${CAT_COL.map(c => `<th>${c[1]}</th>`).join('')}<th></th></tr></thead><tbody>
    ${rows.map(([x, i]) => `<tr><td><select class="inp" data-ck="${i}.kind">${Object.entries(CAT_KIND).map(([k, l]) => `<option value="${k}"${x.kind === k ? ' selected' : ''}>${l}</option>`).join('')}</select></td>
      ${CAT_COL.map(([k, l, w]) => `<td><input class="inp" style="width:${w}px" data-ck="${i}.${k}" value="${esc(x[k] || '')}" aria-label="${esc(l)}"></td>`).join('')}<td><button class="link" data-cdel="${i}" title="Удалить строку">×</button></td></tr>`).join('')
      || `<tr><td colspan="${CAT_COL.length + 2}" class="muted">Позиций нет. «Добавить» или «В каталог» в строке шага «Подбор».</td></tr>`}</tbody></table></div></div>
    <div class="mf"><span class="sub">${L.length} поз. Числа — как в подборе: «6,3», «DN 25», «6 бар».</span><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="catSave">Сохранить каталог</button></div>`, true);
  const sync = () => b.querySelectorAll('[data-ck]').forEach(el => { const [i, k] = el.dataset.ck.split('.'), v = el.value.trim(); if (v) L[+i][k] = v; else delete L[+i][k]; });
  b.querySelectorAll('[data-catk]').forEach(x => { x.onclick = () => { sync(); st.kind = x.dataset.catk; catDraw(st); }; });
  b.querySelectorAll('[data-cdel]').forEach(x => { x.onclick = () => { sync(); L.splice(+x.dataset.cdel, 1); catDraw(st); }; });
  b.querySelector('#catAdd').onclick = () => {
    sync(); const kind = b.querySelector('#catK').value; L.push({kind}); if (st.kind && st.kind !== kind) st.kind = kind; catDraw(st);
    $('#modal').querySelector(`[data-ck="${L.length - 1}.MARKA"]`)?.focus();
  };
  b.querySelector('#catSave').onclick = async () => {
    sync();
    const items = L.filter(x => Object.keys(x).some(k => k !== 'kind' && k !== 'id' && x[k]));
    try { const r = await call('catalog_put', {items}); closeModal(); S.catM = null; toast(`Каталог сохранён: ${r.items.length} поз.`); if (S.step === 'pick') renderPage(); }
    catch (e) { toast('Каталог не сохранён: ' + e.message, 7000); }
  };
}
const CAT_LV = {ok: ['подходит', 'p-ok'], warn: ['проверить', 'p-pre'], bad: ['не подходит', 'p-none']};
function catBlock(r) {
  const k0 = r.keys[0], m = S.catM;
  if (!m || m.key !== k0 || m.at !== S.gen.at) { loadCat(r); return '<div class="catb sub">Каталог мастерской: подбираю…</div>'; }
  if (m.err) return `<div class="catb sub">Каталог мастерской: ${esc(m.err)}</div>`;
  const it = m.res.items;
  return `<div class="catb"><div class="cath"><b>Из каталога мастерской</b><span class="sub">${m.res.total ? `позиций этого типа ${m.res.total} · сначала подходящие и ближайшие к расчёту` : 'позиций этого типа нет'}</span><span style="flex:1"></span>
    ${approved() ? '' : '<button class="btn sm" data-catadd title="Записать марку и параметры этой позиции в каталог мастерской">В каталог</button>'}<button class="btn sm" data-catopen>Каталог…</button></div>
    ${it.slice(0, 4).map((x, i) => {
      const lv = CAT_LV[x.level] || CAT_LV.warn;
      const main = ['G', 'H', 'KVS', 'DN', 'F', 'V', 'PSET', 'DP_SET', 'N'].filter(k => x.fields[k]).map(k => `${EQ_NAME[k] || k} ${x.fields[k]}`).join(' · ');
      return `<div class="cati"><span class="pill ${lv[1]}">${lv[0]}</span><div><b>${esc(x.fields.MARKA || '—')}</b> <span class="sub">${esc([x.fields.ZAVOD, main].filter(Boolean).join(' · '))}</span>${x.checks.length ? `<div class="sub">${esc(x.checks.join('; '))}</div>` : ''}</div>
        <button class="btn sm" data-catpick="${i}"${approved() ? ' disabled' : ''}>Выбрать</button></div>`;
    }).join('')}</div>`;
}
function loadCat(r) {
  const key = r.keys[0], at = S.gen.at, tag = `${key}|${at}`;
  if (loadCat.tag === tag) return;
  loadCat.tag = tag;
  call('catalog_match', {model: toModel(), keys: r.keys}).then(res => ({key, at, res}), e => ({key, at, err: e.message})).then(m => {
    if (loadCat.tag === tag) loadCat.tag = '';
    S.catM = m;
    if (S.step === 'pick' && rowByKey(key)?.keys.includes(S.pickOpen)) renderPage();
  });
}

/* ---------- контуры: копия ---------- */
function copyCircuit(i) {
  const L = D().circuits; if (L.length >= 6) return;
  const ids = new Set(L.map(c => c.id)); let k = 1; while (ids.has('C' + k)) k++;
  const c = {...structuredClone(L[i]), id: 'C' + k, name: `${L[i].name} (копия)`, pipes: `Т1${k}/Т2${k}`};
  L.splice(i + 1, 0, c); S.circuit = c.id;
  touch(true, `Копия контура ${L[i].id} → ${c.id}`);
}

/* ---------- готовность к выпуску ---------- */
/** Пункты готовности: [уровень, что, подробно, шаг, поле, действие]; e — блокирует выпуск. */
function readiness() {
  const d = D(), g = S.gen, c = cnt(checks()), cn = cnt(calcNotes()), sp = g.state === 'ok' ? g.spec : [];
  const bad7 = g.state === 'ok' ? g.checks.filter(x => !x.ok).length : 0, rv = rvOpen().length, pc = k => Math.round((stepProgress(k) ?? 0) * 100);
  const sg = [['dev', 'Разраб.'], ['chk', 'Пров.'], ['nk', 'Н.контр.'], ['gip', 'ГИП']].filter(([k]) => !d.sheet[k]).map(x => x[1]);
  return [
    [pc('object') === 100 ? 'o' : 'e', 'Объект и ТУ заполнены', `${pc('object')} % обязательных полей`, 'object'],
    [pc('circuits') === 100 ? 'o' : 'e', 'Контуры заполнены', `${d.circuits.length} конт. · ${pc('circuits')} % полей`, 'circuits'],
    [pc('gvs') === 100 ? 'o' : 'e', 'ГВС и ХВС заполнены', `${pc('gvs')} % обязательных полей`, 'gvs'],
    [c.e ? 'e' : 'o', 'Исходные данные без ошибок', c.e ? `Ошибок: ${c.e}` : 'Ошибок нет', 'check'],
    [g.state !== 'ok' || bad7 ? 'e' : 'o', 'Схема собрана, проверки ТЗ 7.4 пройдены', g.state !== 'ok' ? (g.msg || 'Схема не собрана').replace('|', ': ') : bad7 ? `Ошибок проверок схемы: ${bad7}` : `${g.template} · ${g.format}`, 'check'],
    [cn.w + c.w ? 'w' : 'o', 'Замечания расчёта разобраны', cn.w + c.w ? `Предупреждений: ${cn.w + c.w}` : 'Предупреждений нет', 'check'],
    [g.questionnaires ? 'w' : 'o', 'Оборудование подобрано', sp.length ? `Подобрано ${sp.filter(r => r.status === 'ok').length} из ${sp.length}${g.questionnaires ? ` · нужны опросные листы: ${g.questionnaires}` : ''}` : '—', 'pick'],
    [rv ? 'e' : 'o', 'Замечания ГИП приняты', rv ? `Не приняты: ${rv}` : 'Открытых замечаний нет', 'check'],
    [d.project.tuNo ? 'o' : 'w', 'Номер и дата ТУ указаны', d.project.tuNo || 'Не указаны', 'object', 'project.tuNo'],
    [sg.length ? 'w' : 'o', 'Подписи основной надписи', sg.length ? `Не заполнено: ${sg.join(', ')}` : 'Заполнены', 'object', `sheet.${['dev', 'chk', 'nk', 'gip'].find(k => !d.sheet[k]) || 'dev'}`],
    [approved() ? 'o' : 'w', 'Версия утверждена ГИПом', approved() ? d.approvedBy : 'Черновик: выпуск возможен, но без утверждения', ''],
    [S.dirty ? 'w' : 'o', 'Проект сохранён', S.dirty ? 'Есть несохранённые изменения' : (S.path || 'Файл проекта'), '', '', S.dirty ? 'save' : '']];
}
const rdRow = ([l, t, p, st, path, act]) => `<div class="chk"><span class="lvl ${l}">${{e: 'Блокирует', w: 'Внимание', o: 'Готово'}[l]}</span><div><b style="font-weight:500">${esc(t)}</b><p>${esc(p)}</p></div>${
  act === 'save' ? '<button class="link" data-act8="save">Сохранить</button>' : l !== 'o' && path ? `<button class="link" data-gof="${path}">Перейти</button>` : l !== 'o' && st ? `<button class="link" data-go="${st}">Перейти</button>` : '<span></span>'}</div>`;
const relBanner = () => !S.relRes ? '' : `<div class="banner o"><b>Комплект выпущен</b><span>${esc(S.relRes.folder)} · файлов ${S.relRes.files.length}${S.relRes.checks_ok ? '' : ' · в протоколе проверок есть ошибки'}</span>${TAURI ? '<button class="btn sm" data-reveal8="rel">Открыть папку</button>' : ''}</div>
  <div class="res">${S.relRes.files.map(f => `<code>${esc(f.split(/[\\/]/).pop())}</code>`).join('')}</div>`;
const repBanner = () => !S.repRes ? '' : `<div class="banner o"><b>Расчётная записка</b><span>${esc(S.repRes.path)}</span>${TAURI ? '<button class="btn sm" data-reveal8="rep">Открыть папку</button>' : ''}</div>`;
const REL = [['scheme', 'Схема и листы'], ['spec', 'Спецификация'], ['report', 'Расчётная записка'], ['protocols', 'Протоколы подбора'], ['questionnaires', 'Опросные листы'], ['project', 'Файл проекта']];
/** Что отмечено к выпуску: сначала — как принято в настройках, задания смежникам — только по отметке. */
const relSel = () => S.relSel ||= {scheme: true, spec: true, ...Object.fromEntries(['report', 'protocols', 'questionnaires', 'project'].map(k => [k, WS.release[k] !== false]))};
const relOn = k => !!relSel()[k] && (k !== 'questionnaires' || !!S.gen.questionnaires);
function relList(blk) {
  const g = S.gen, df = S.taskDiff || {}, off = blk ? ' disabled' : '';
  const sub = {scheme: `DXF${D().sheet.album !== false && g.pages?.length ? `, листов ${g.pages.length}` : ''}, протокол проверок`, spec: `XLSX${g.state === 'ok' ? `, позиций ${g.spec.length}` : ''}`, report: 'DOCX', protocols: 'DOCX: теплообменники, насосы, клапаны',
    questionnaires: g.questionnaires ? `XLSX, позиций ${g.questionnaires}` : 'не нужны: данные есть у всех позиций', project: '.itp этой версии'};
  const one = {scheme: ['data-exp1', 'Схема и спецификация — отдельными файлами в выбранную папку'], spec: ['data-exp1', 'Схема и спецификация — отдельными файлами в выбранную папку'], report: ['data-report', 'Только записка'], questionnaires: ['data-ol1', 'Только опросные листы']};
  const row = (k, n, s, dis, btn) => `<div class="dv"><label><input type="checkbox" data-rel="${k}"${relOn(k) ? ' checked' : ''}${dis ? ' disabled' : ''}><b>${n}</b></label><span>${s}</span>${btn}</div>`;
  return REL.map(([k, n]) => row(k, n, sub[k], k === 'questionnaires' && !g.questionnaires,
    one[k] ? `<button class="link" ${one[k][0]} title="${one[k][1]}"${k === 'questionnaires' && !g.questionnaires ? ' disabled' : off}>Отдельно…</button>` : k === 'protocols' ? '<button class="link" data-go="pick">К подбору</button>' : '<button class="link" data-file="saveas">Отдельно…</button>')).join('')
    + TASK.map(([k, n, t]) => { const is = D().tasks?.[k], ch = df[k];
      return row(k, `Задание ${n}`, `${is ? `выдано № ${is.no}, ${esc(new Date(is.at).toLocaleDateString('ru-RU'))}${ch ? (ch.length ? ` · <b class="bad">изменилось: ${ch.length}</b>` : ' · без изменений') : ''}` : 'не выдавалось'}
        ${ch?.length ? `<div class="tdf">${ch.slice(0, 5).map(c => `<div>${esc(c.name)}: ${esc(c.text)}</div>`).join('')}${ch.length > 5 ? `<div>и ещё ${ch.length - 5}</div>` : ''}</div>` : ''}`, false, `<button class="link" data-tk1="${k}" title="${esc(t)}"${off}>Отдельно…</button>`); }).join('');
}
async function doReport() {
  if (S.gen.state !== 'ok') { toast('Записка строится по собранной схеме — сначала устраните ошибку схемы', 5000); return; }
  const path = await askPath(baseName('расчётная записка'), 'docx', 'Документ Word');
  if (!path) return;
  toast('Формирую расчётную записку…', 30000);
  try { S.repRes = await call('report', {model: toModel(), path}); toast('Расчётная записка готова'); if (S.step === 'docs') renderPage(); }
  catch (e) { toast('Записка не сформирована: ' + e.message, 7000); }
}
async function doRelease() {
  if (readiness().some(x => x[0] === 'e')) { toast('Выпуск недоступен: есть пункты «Блокирует»'); go('docs'); return; }
  const parts = REL.filter(([k]) => relOn(k)), kinds = TASK.map(x => x[0]).filter(relOn);
  if (!parts.length && !kinds.length) { toast('Отметьте хотя бы один документ'); go('docs'); return; }
  let folder;
  if (TAURI) folder = await TAURI.dialog.open({directory: true, multiple: false, title: 'Папка, в которой создать комплект', defaultPath: WS.release.dir ? WS.release.dir : S.path ? S.path.replace(/[\\/][^\\/]*$/, '') : undefined});
  else folder = prompt('Папка для комплекта выпуска', 'out');
  if (!folder) return;
  const d = D(), name = `${d.project.code || 'ИТП'} версия ${d.ver} ${new Date().toLocaleDateString('ru-RU')}`;
  toast('Собираю комплект…', 60000);
  try {
    S.relRes = await call('release', {model: toModel(), project: d, folder, name, skip: REL.map(x => x[0]).filter(k => !relOn(k)), kinds});
    if (kinds.length) noteTasks(S.relRes);
    d.log.push({t: Date.now(), r: S.role === 'gip' ? 'ГИП' : 'Инженер', w: 'Выпуск комплекта', a: '', b: S.relRes.folder.split(/[\\/]/).pop()});
    for (const k of kinds) S.relSel[k] = false;          // выдано: повторный выпуск без отметки номер не поднимет
    S.dirty = true; toast(`Комплект выпущен, файлов: ${S.relRes.files.length}`); render(); loadTaskDiff();
  } catch (e) { toast('Комплект не выпущен: ' + e.message, 8000); render(); }
}

/* ---------- версии: сравнение утверждённой с текущей ---------- */
async function compareVersion(ver) {
  const v = D().versions.find(x => x.ver === ver); if (!v) return;
  const old = fromFile(v.data), cur = versionData(), idx = fieldIndex();
  const fa = flat({...old, log: 0, review: 0, versions: 0}), fb = flat({...cur, log: 0, review: 0, versions: 0}), data = [];
  for (const k of new Set([...Object.keys(fa), ...Object.keys(fb)])) if (fa[k] !== fb[k] && !/^(ver|status|approvedBy|log|review|versions)$/.test(k)) data.push([pathLabel(k, fa[k] === undefined ? cur : old, idx), show(fa[k]), show(fb[k])]);
  toast(`Собираю версию ${ver} для сравнения…`, 30000);
  const saved = S.d; S.d = old; let model; try { model = toModel(); } finally { S.d = saved; }
  let r; try { r = await call('generate', {model}); } catch (e) { r = {error: e.message}; }
  S.docStale = true;
  const cg = !r.error && S.prevGen ? diffGen({pick: r.pick, spec: r.spec}, S.prevGen) : {items: [], keys: []};
  const sd = [], keys = new Set(cg.keys);
  if (!r.error && S.gen.state === 'ok') {
    const by = L => new Map(L.filter(x => x.block).map(x => [x.keys[0], x])), A = by(r.spec), B = by(S.gen.spec);
    for (const [k, b] of B) { const a = A.get(k);
      if (!a) { sd.push([`поз. ${b.pos}`, '—', `добавлена: ${b.name}`]); keys.add(k); continue; }
      if ((a.marka || '') !== (b.marka || '')) { sd.push([`поз. ${b.pos} · марка`, a.marka || '—', b.marka || '—']); keys.add(k); }
      if (String(a.qty) !== String(b.qty)) { sd.push([`поз. ${b.pos} · количество`, String(a.qty), String(b.qty)]); keys.add(k); } }
    for (const [k, a] of A) if (!B.has(k)) sd.push([`поз. ${a.pos} (версия ${ver})`, a.name, 'удалена']);
  }
  const tbl = (rows, empty) => rows.length ? `<table class="itab"><thead><tr><th>Что</th><th>Версия ${ver}</th><th>Сейчас</th></tr></thead><tbody>${rows.map(([a, b, c]) => `<tr><td>${esc(a)}</td><td class="muted">${esc(b)}</td><td><b>${esc(c)}</b></td></tr>`).join('')}</tbody></table>` : `<p class="muted">${empty}</p>`;
  toast(`Версия ${ver}: отличий в данных ${data.length}`);
  const b = modal(`<div class="mh"><h2>Версия ${ver} → текущие данные</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 8px">Утверждена: ${esc(v.by || '—')}, ${esc(new Date(v.at).toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit'}))}. Обе версии собраны полностью, как основная.</p>
    <div class="mb"><h3 class="h3">Исходные данные и подбор · ${data.length}</h3>${tbl(data.slice(0, 200), 'Без изменений.')}
    <h3 class="h3">Расчёт по элементам схемы · ${cg.items.length}</h3>${r.error ? `<p class="bad">Версия ${ver} не собирается: ${esc(r.error)}</p>` : tbl(cg.items, 'Расчётные значения не изменились.')}
    <h3 class="h3">Спецификация · ${sd.length}</h3>${tbl(sd, 'Позиции, марки и количества те же.')}</div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Закрыть</button><button class="btn pri" id="vShow"${keys.size ? '' : ' disabled'}>Показать изменённые на схеме</button></div>`, true);
  b.querySelector('#vShow').onclick = () => {
    closeModal(); if (S.mode === 'data' && !schemeWin) setMode('split');
    requestAnimationFrame(() => { S.flash = [...keys]; overlays(); clearTimeout(S.flashT); S.flashT = setTimeout(() => { S.flash = null; overlays(); }, 6000); });
  };
}

/* ---------- главный экран проекта ---------- */
const getRecent = () => { try { return JSON.parse(localStorage.getItem('itp-recent') || '[]'); } catch { return []; } };
function addRecent(path) {
  const d = D(), L = [{path, title: `${d.project.code || 'без шифра'} · ${d.project.name || ''}`, at: Date.now()}, ...getRecent().filter(x => x.path !== path)].slice(0, 8);
  try { localStorage.setItem('itp-recent', JSON.stringify(L)); } catch { /* без списка недавних */ }
}
P.home = () => {
  const d = D(), g = S.gen, sm = g.summary || {}, sp = g.state === 'ok' ? g.spec : [], okN = sp.filter(r => r.status === 'ok').length;
  const rd = readiness(), rdOk = rd.filter(x => x[0] === 'o').length, todo = rd.filter(x => x[0] !== 'o'), next = todo.find(x => x[3])?.[3] || 'docs';
  const qh = d.circuits.reduce((a, c) => a + (+c.q || 0), 0), un = u => `<small class="un">${u}</small>`;
  const kpi = (lbl, v, sub, st) => `<button class="stat kpi" data-go="${st}"><div class="sub">${lbl}</div><div>${v}</div><div class="sub">${sub}</div></button>`;
  const L = d.log.slice(-8).reverse(), R = getRecent(), V = (d.versions || []).slice().reverse();
  return `<div class="ph"><div><h1>${esc(d.project.code || 'Без шифра')} · ${esc(d.project.name || 'объект')}</h1>
    <p class="keep">${esc([d.project.addr, d.project.stage && `стадия ${d.project.stage}`, `версия ${d.ver}`, {draft: 'черновик', rev: 'на проверке', ok: 'утверждена'}[d.status]].filter(Boolean).join(' · '))}</p></div>
    <button class="btn" data-file="new">Новый проект…</button><button class="btn" data-file="open">Открыть…</button><button class="btn pri" data-go="${next}">Продолжить: ${esc(STEP_NAME[next])}</button></div>
  <div class="stats">
    ${kpi('Отопление', `${fmt(qh, 0)}${un('кВт')}`, `контуров ${d.circuits.length}`, 'circuits')}
    ${kpi('ГВС, макс.', `${fmt(gvsQ(), 0)}${un('кВт')}`, d.gvs.zones === 2 ? 'две зоны' : 'одна зона', 'gvs')}
    ${kpi('Сетевая вода', Number.isFinite(sm.g_net) ? `${fmt(sm.g_net, 2)}${un('т/ч')}` : '—', 'расход в режиме Р1', 'calc')}
    ${kpi('Подбор', sp.length ? `${okN}${un('из ' + sp.length)}` : '—', g.questionnaires ? `опросных листов ${g.questionnaires}` : 'позиций спецификации', 'pick')}
    ${kpi('Лист', esc(g.format || '—'), rowsName(g.rows), 'scheme')}
    ${kpi('Готовность', `${rdOk}${un('из ' + rd.length)}`, todo.length ? `осталось ${todo.length}` : 'можно выпускать', 'docs')}</div>
  <div class="hg"><section class="card hs"><h2>Схема <small>${g.state === 'ok' ? `${esc(g.format || '')} · ${rowsName(g.rows)}` : ''}</small></h2>${g.svg && g.state === 'ok'
    ? `<button class="hsi" data-sheet title="Открыть схему на весь экран"><img src="${sheetUrl()}" alt="Схема ИТП, лист ${esc(g.format || '')}"></button>`
    : `<p class="muted" style="padding:14px 16px;margin:0">${esc((g.msg || 'Схема собирается…').replace('|', ': '))}</p>`}</section>
  <div>
    <section class="card"><h2>Что осталось до выпуска <small><a class="lnk" data-go="docs">все пункты</a></small></h2>${todo.length ? todo.slice(0, 6).map(rdRow).join('')
      : '<div class="chk"><span class="lvl o">Готово</span><div>Все пункты выполнены, комплект можно выпускать.</div><span></span></div>'}</section>
    ${R.length ? `<section class="card"><h2>Недавние проекты</h2>${R.map((x, i) => `<div class="chk"><span class="lvl n">.itp</span><div>${esc(x.title)}<p>${esc(x.path)}</p></div><button class="btn sm" data-recent="${i}"${x.path === S.path ? ' disabled' : ''}>${x.path === S.path ? 'Открыт' : 'Открыть'}</button></div>`).join('')}</section>` : ''}
    ${V.length ? `<section class="card"><h2>Версии <small>утверждённые ГИПом</small></h2>${V.map(v => `<div class="chk"><span class="lvl o">Версия ${v.ver}</span><div>${esc(v.by || '')}<p>${esc(new Date(v.at).toLocaleString('ru-RU'))}</p></div><button class="btn sm" data-vcmp="${v.ver}">Сравнить с текущей</button></div>`).join('')}</section>` : ''}
    ${L.length ? `<section class="card"><h2>Последние правки <small><a class="lnk" data-log8>журнал</a></small></h2>${L.map(x => `<div class="lg hl"><span class="sub">${new Date(x.t).toLocaleString('ru-RU', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'})}</span><div>${esc(x.w)}<div class="sub">${esc(x.r)}${x.y ? ' · ' + esc(x.y) : ''}</div></div><span class="lv">${x.a ? `${esc(x.a)} → ` : ''}<b>${esc(x.b)}</b></span></div>`).join('')}</section>` : ''}
    <section class="card"><h2>Мастерская <small>общие для всех проектов</small></h2><div class="cb ws">
      <button class="btn" data-file="wizard">Мастер нового проекта…</button><button class="btn" data-file="tpl">Сохранить как шаблон…</button>
      <button class="btn" data-file="catalog">Каталог оборудования…</button><button class="btn" data-file="tu"${approved() ? ' disabled' : ''}>ТУ из PDF…</button></div></section>
  </div></div>`;
};
/** Лист картинкой для главного экрана: чертёж большой, второй раз в страницу его не вставляем. */
function sheetUrl() {
  if (sheetUrl.at !== S.gen.at) {
    if (sheetUrl.url) URL.revokeObjectURL(sheetUrl.url);
    sheetUrl.url = URL.createObjectURL(new Blob([S.gen.svg], {type: 'image/svg+xml'})); sheetUrl.at = S.gen.at;
  }
  return sheetUrl.url;
}

/* ---------- теплообменники: предварительный подбор по каталогу Ридан НН ---------- */
const HX_V = {ok: 'подходит', area: 'мала площадь', velocity: 'велика скорость', large: 'велик типоразмер'};
function loadHx() {
  const at = S.gen.at; if (loadHx.at === at) return;
  loadHx.at = at;
  call('hx_select', {model: toModel()}).then(r => ({at, ...r}), e => ({at, items: [], err: e.message})).then(r => {
    if (S.gen.at !== at) return;       // схема уже пересобрана — придёт свежий ответ
    S.hx = r;
    const c = $('#hxCard');            // только этот раздел: ввод в полях позиций не сбивается
    if (S.step === 'pick' && c) { c.innerHTML = hxCard(); bindHx(c); }
  });
}
function hxCard() {
  if (S.gen.state !== 'ok') return '';
  if (S.hx?.at !== S.gen.at) loadHx();
  const h = S.hx, fresh = h?.at === S.gen.at, off = approved() || !fresh ? ' disabled' : '';
  if (!h) return '<section class="card"><h2>Теплообменники · каталог Ридан НН</h2><p class="muted" style="padding:10px 16px;margin:0">Подбираю…</p></section>';
  if (!h.err && !h.items.length) return '';
  const row = (x, i) => {
    const cur = x.models.find(m => m.model === x.marka), sel = cur || x.models.find(m => m.best), ok = x.models.filter(m => m.verdict === 'ok');
    const list = cur && cur.verdict !== 'ok' ? [cur, ...ok] : ok;
    const st = x.predv ? (cur?.verdict === 'ok' && x.area >= x.f_need * 0.999 ? ['предварительно', 'p-pre'] : ['подбор устарел', 'p-none']) : x.marka ? ['принято', 'p-ok'] : ['не принято', 'p-none'];
    return `<tr><td class="r" style="font-weight:600">${x.pos ?? '—'}</td><td>${esc(x.title)}<div class="sub">${x.count > 1 ? `${x.count} шт. · ` : ''}${fmt(x.q, 0)} кВт · F треб. ${fmt(x.f_need, 2)} м²</div></td>
      <td>${list.length ? `<select class="inp" data-hxs="${i}"${off} aria-label="Модель, ${esc(x.title)}">${list.map(m => `<option value="${esc(m.model)}"${m === sel ? ' selected' : ''}>${esc(m.model)} · DN ${m.dn} · ${m.n} пл. · ${fmt(m.area, 2)} м² · рама ${Math.round(m.fill * 100)} % · ${fmt(Math.max(m.v_heat, m.v_cold), 1)} м/с${m.best ? ' · наименьшая' : ''}${m.verdict !== 'ok' ? ' · ' + HX_V[m.verdict] : ''}</option>`).join('')}</select>` : '<span class="bad">Подходящих моделей нет</span>'}</td>
      <td><span class="pill ${st[1]}">${st[0]}</span>${x.marka ? `<div class="sub">${esc(x.marka)}</div>` : ''}</td><td class="r"><button class="btn sm" data-hxp="${i}"${list.length ? off : ' disabled'}>Выбрать</button></td></tr>`;
  };
  return `<section class="card"><div class="bar"><b style="font-weight:600">Теплообменники · каталог Ридан НН</b><span style="flex:1"></span>
      <button class="btn sm" data-hxall${off} title="Наименьшая подходящая модель для каждого теплообменника без принятой марки">Подобрать все</button>
      <button class="btn sm" data-hxprot${fresh ? '' : ' disabled'} title="DOCX: исходные данные, расчёт площади, проверка всех моделей каталога, принятое решение">Протокол подбора…</button></div>
    ${h.err ? `<p class="bad" style="padding:10px 16px;margin:0">${esc(h.err)}</p>` : `<div class="tw"><table style="min-width:820px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Назначение</th><th>Подходящие модели</th><th>Состояние</th><th></th></tr></thead><tbody>${h.items.map(row).join('')}</tbody></table></div>
    <div class="note" style="padding:0 14px 12px">Предварительно: k = ${fmt(D().cfg.k, 0)} Вт/(м²·К), скорость в патрубках до ${fmt(D().cfg.portV, 1)} м/с — допущения («Расчёт»). Потери давления не считаются, поэтому опросный лист остаётся до ответа изготовителя. Источник: ${esc(h.source)}.</div>`}
    ${S.hxRes ? `<div class="banner o" style="margin:0 14px 12px"><b>Протокол подбора</b><span>${esc(S.hxRes.path)}</span>${TAURI ? '<button class="btn sm" data-hxrev>Открыть папку</button>' : ''}</div>` : ''}</section>`;
}
function applyHx(x, m) {
  const keys = rowByKey(x.key)?.keys || [x.key];
  for (const [c, v] of [['MARKA', m.model], ['ZAVOD', S.hx.vendor], ['F', plain(m.area, 2)], ['PREDV', String(m.n)]]) setEquipment(keys, c, v);
}
async function doHxProtocol() {
  if (S.gen.state !== 'ok') { toast('Протокол строится по собранной схеме — сначала устраните ошибку схемы', 5000); return; }
  const path = await askPath(baseName('протокол подбора ТО'), 'docx', 'Документ Word');
  if (!path) return;
  try { S.hxRes = await call('hx_protocol', {model: toModel(), path}); toast(`Протокол готов, теплообменников: ${S.hxRes.count}`); if (S.step === 'pick') renderPage(); }
  catch (e) { toast('Протокол не сформирован: ' + e.message, 7000); }
}
function bindHx(pg) {
  pg.querySelectorAll('[data-hxp]').forEach(b => { b.onclick = () => {
    const x = S.hx.items[+b.dataset.hxp], m = x.models.find(q => q.model === pg.querySelector(`[data-hxs="${b.dataset.hxp}"]`).value);
    applyHx(x, m); touch(true, `Предварительный подбор: ${x.title} — ${m.model}`);
  }; });
  pg.querySelectorAll('[data-hxall]').forEach(b => { b.onclick = () => {
    const L = S.hx.items.filter(x => (!x.marka || x.predv) && x.models.some(m => m.best));
    if (!L.length) { toast('У всех теплообменников уже принята марка'); return; }
    for (const x of L) applyHx(x, x.models.find(m => m.best));
    touch(true, `Предварительный подбор ТО по каталогу: ${L.length}`); toast(`Подобрано предварительно: ${L.length}`);
  }; });
  pg.querySelectorAll('[data-hxprot]').forEach(b => { b.onclick = doHxProtocol; });
  pg.querySelectorAll('[data-hxrev]').forEach(b => { b.onclick = () => TAURI.opener.revealItemInDir(S.hxRes.path).catch(e => toast(String(e))); });
}

/* ---------- насосы: предварительный подбор по каталогам CNP TD и Ридан ---------- */
const PMP_V = {ok: 'подходит', vfd: 'с регулированием', chart: 'проверить по графику', head: 'мал напор', flow: 'мала подача', large: 'велик', temp: 'вода горячее допустимой', pressure: 'давление выше допустимого'};
const PMP_VEND = ['CNP', 'Ридан'];
function loadPmp() {
  const at = S.gen.at; if (loadPmp.at === at) return;
  loadPmp.at = at;
  call('pump_select', {model: toModel()}).then(r => ({at, ...r}), e => ({at, items: [], sources: [], err: e.message})).then(r => {
    if (S.gen.at !== at) return;       // схема уже пересобрана — придёт свежий ответ
    S.pmp = r;
    const c = $('#pmpCard');
    if (S.step === 'pick' && c) { c.innerHTML = pmpCard(); bindPmp(c); }
  });
}
const pmpGood = m => ['ok', 'vfd', 'chart'].includes(m.verdict);
function pmpCard() {
  if (S.gen.state !== 'ok') return '';
  if (S.pmp?.at !== S.gen.at) loadPmp();
  const h = S.pmp, fresh = h?.at === S.gen.at, off = approved() || !fresh ? ' disabled' : '';
  if (!h) return '<section class="card"><h2>Насосы · каталоги CNP и Ридан</h2><p class="muted" style="padding:10px 16px;margin:0">Подбираю…</p></section>';
  const opt = (m, sel) => `<option value="${esc(m.model)}"${m === sel ? ' selected' : ''}>${esc(m.model)} · ${plain(m.n, 2)} кВт · DN ${m.dn} · ${m.qw ? `раб. точка ${fmt(m.qw, 1)} м³/ч, ${fmt(m.hw, 1)} м` : `номинал ${plain(m.q, 1)} м³/ч, ${plain(m.h, 1)} м`} · ${PMP_V[m.verdict]}${m.best ? ' · наименьшая мощность' : ''}</option>`;
  const row = (x, i) => {
    const name = `<td class="r" style="font-weight:600">${x.pos ?? '—'}</td><td>${esc(x.title)}<div class="sub">${x.ready ? `нужно ${fmt(x.q, 2)} м³/ч, ${fmt(x.h, 1)} м · вода ${fmt(x.t, 0)} °C` : 'нет требуемых подачи и напора'}</div></td>`;
    if (!x.ready) return `<tr>${name}<td class="muted">Введите подачу и напор — подбор появится</td><td><span class="pill ${x.marka ? 'p-ok' : 'p-none'}">${x.marka ? 'принято' : 'не принято'}</span>${x.marka ? `<div class="sub">${esc(x.marka)}</div>` : ''}</td><td class="r"><button class="btn sm" data-pmpopen="${esc(x.key)}"${approved() ? ' disabled' : ''}>Ввести Q и H</button></td></tr>`;
    const cur = x.models.find(m => m.model === x.marka), good = x.models.filter(pmpGood).sort((a, b) => a.n - b.n), list = cur && !good.includes(cur) ? [cur, ...good] : good;
    const sel = cur || good.find(m => m.best) || good[0];
    const st = x.predv ? (cur && pmpGood(cur) ? ['предварительно', 'p-pre'] : ['подбор устарел', 'p-none']) : x.marka ? ['принято', 'p-ok'] : ['не принято', 'p-none'];
    return `<tr>${name}<td>${list.length ? `<select class="inp" data-pmps="${i}"${off} aria-label="Модель, ${esc(x.title)}">${PMP_VEND.map(v => { const L = list.filter(m => m.vendor === v); return L.length ? `<optgroup label="${v}">${L.map(m => opt(m, sel)).join('')}</optgroup>` : ''; }).join('')}</select>` : '<span class="bad">В каталогах нет подходящей модели</span><div class="sub">для малых подач с большим напором нужны многоступенчатые насосы</div>'}</td>
      <td><span class="pill ${st[1]}">${st[0]}</span>${x.marka ? `<div class="sub">${esc(x.marka)}</div>` : ''}</td><td class="r"><button class="btn sm" data-pmpp="${i}"${list.length ? off : ' disabled'}>Выбрать</button></td></tr>`;
  };
  return `<section class="card"><div class="bar"><b style="font-weight:600">Насосы · каталоги CNP и Ридан</b><span style="flex:1"></span>
      ${[...PMP_VEND].sort((a, b) => (b === WS.pick.pump) - (a === WS.pick.pump)).map(v => `<button class="btn sm${v === WS.pick.pump ? ' pri' : ''}" data-pmpall="${v}"${off} title="Насосы ${v} наименьшей мощности для всех позиций без принятой марки">Подобрать все · ${v}</button>`).join('')}
      <button class="btn sm" data-pmpprot${fresh ? '' : ' disabled'} title="DOCX: требования, подходящие модели, графики, принятое решение">Протокол подбора…</button></div>
    ${h.err ? `<p class="bad" style="padding:10px 16px;margin:0">${esc(h.err)}</p>` : `<div class="tw"><table style="min-width:820px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Назначение</th><th>Подходящие модели</th><th>Состояние</th><th></th></tr></thead><tbody>${h.items.map(row).join('')}</tbody></table></div>
    <div class="note" style="padding:0 14px 12px">CNP TD — рабочая точка по характеристике из каталога; Ридан — по номинальной точке, рабочую смотрите по графику изготовителя. «С регулированием» — напора заметно больше, нужен частотный преобразователь или балансировка. Для ГВС заказывайте корпус из нержавеющей стали или бронзы. Подбор предварительный до ответа изготовителя.${h.sources.length ? ` Источники: ${h.sources.map(s => esc(`${s.name} — ${s.source}`)).join('; ')}.` : ''}</div>`}
    ${S.pmpRes ? `<div class="banner o" style="margin:0 14px 12px"><b>Протокол подбора</b><span>${esc(S.pmpRes.path)}</span>${TAURI ? '<button class="btn sm" data-pmprev>Открыть папку</button>' : ''}</div>` : ''}</section>`;
}
function applyPmp(x, m) {
  const keys = rowByKey(x.key)?.keys || [x.key];
  for (const [c, v] of [['MARKA', m.model], ['ZAVOD', m.vendor], ['N', plain(m.n, 3)], ['MASSA', m.mass ? plain(m.mass, 1) : ''], ['QH', m.curve], ['NOM', m.nom], ['INFO', m.info], ['PREDV', PMP_MARK]]) setEquipment(keys, c, v);
}
async function doPmpProtocol() {
  if (S.gen.state !== 'ok') { toast('Протокол строится по собранной схеме — сначала устраните ошибку схемы', 5000); return; }
  const path = await askPath(baseName('протокол подбора насосов'), 'docx', 'Документ Word');
  if (!path) return;
  try { S.pmpRes = await call('pump_protocol', {model: toModel(), path}); toast(`Протокол готов, насосов: ${S.pmpRes.count}`); if (S.step === 'pick') renderPage(); }
  catch (e) { toast('Протокол не сформирован: ' + e.message, 7000); }
}
function bindPmp(pg) {
  pg.querySelectorAll('[data-pmpp]').forEach(b => { b.onclick = () => {
    const x = S.pmp.items[+b.dataset.pmpp], m = x.models.find(q => q.model === pg.querySelector(`[data-pmps="${b.dataset.pmpp}"]`).value);
    applyPmp(x, m); touch(true, `Предварительный подбор: ${x.title} — ${m.model}`);
  }; });
  pg.querySelectorAll('[data-pmpall]').forEach(b => { b.onclick = () => {
    const v = b.dataset.pmpall, best = x => x.models.find(m => m.best && m.vendor === v), open = S.pmp.items.filter(x => x.ready && (!x.marka || x.predv)), L = open.filter(best);
    if (!L.length) { toast(open.length ? `В каталоге ${v} нет подходящих моделей` : 'У всех насосов уже принята марка или нет требуемых данных'); return; }
    for (const x of L) applyPmp(x, best(x));
    touch(true, `Предварительный подбор насосов ${v}: ${L.length}`); toast(`Подобрано предварительно: ${L.length}${open.length > L.length ? `, без подходящей модели: ${open.length - L.length}` : ''}`, 5000);
  }; });
  pg.querySelectorAll('[data-pmpopen]').forEach(b => { b.onclick = () => {
    const k = b.dataset.pmpopen; S.pickOpen = k; S.pickFilter = 'all'; renderPage();
    const e = $('#page').querySelector(`[data-eq="G|${CSS.escape(rowByKey(k)?.keys[0] || k)}"]`); e?.scrollIntoView({block: 'center'}); e?.focus();
  }; });
  pg.querySelectorAll('[data-pmpprot]').forEach(b => { b.onclick = doPmpProtocol; });
  pg.querySelectorAll('[data-pmprev]').forEach(b => { b.onclick = () => TAURI.opener.revealItemInDir(S.pmpRes.path).catch(e => toast(String(e))); });
}

/* ---------- клапаны и регулятор перепада: предварительный подбор по каталогу Ридан ---------- */
const VLV_V = {ok: 'подходит', small: 'мал: велики потери', large: 'велик: мал авторитет', over: 'велик: регулирует у закрытия', cav: 'возможна кавитация', close: 'привод не закроет', pressure: 'давление выше PN', temp: 'вода горячее допустимой', range: 'настройка вне диапазона', dn: 'DN меньше требуемого'};
function loadVlv() {
  const at = S.gen.at; if (loadVlv.at === at) return;
  loadVlv.at = at;
  call('valve_select', {model: toModel()}).then(r => ({at, ...r}), e => ({at, items: [], sources: [], err: e.message})).then(r => {
    if (S.gen.at !== at) return;       // схема уже пересобрана — придёт свежий ответ
    S.vlv = r;
    const c = $('#vlvCard');
    if (S.step === 'pick' && c) { c.innerHTML = vlvCard(); bindVlv(c); }
  });
}
function vlvCard() {
  if (S.gen.state !== 'ok') return '';
  if (S.vlv?.at !== S.gen.at) loadVlv();
  const h = S.vlv, fresh = h?.at === S.gen.at, off = approved() || !fresh ? ' disabled' : '';
  if (!h) return '<section class="card"><h2>Клапаны и регулятор перепада · каталог Ридан</h2><p class="muted" style="padding:10px 16px;margin:0">Подбираю…</p></section>';
  const about = (x, m) => x.kind === 'valve' ? ` · потери ${fmt(m.dp, 0)} кПа · авторитет ${fmt(m.auth, 2)}` : x.kind === 'rdd' ? ` · загрузка ${Math.round(m.load * 100)} %` : '';
  const row = (x, i) => {
    const need = x.params.slice(0, 3).map(([a, b]) => `${/^[А-Я][а-я]/.test(a) ? a[0].toLowerCase() + a.slice(1) : a}: ${b}`).join(' · ');
    const name = `<td class="r" style="font-weight:600">${x.pos ?? '—'}</td><td>${esc(x.title)}<div class="sub">${esc(x.ready ? need : x.why)}</div></td>`;
    const mark = x.marka ? `<div class="sub">${esc(x.marka)}</div>` : '';
    if (!x.ready) return `<tr>${name}<td class="muted">Подбор появится, когда хватит данных</td><td><span class="pill ${x.marka ? 'p-ok' : 'p-none'}">${x.marka ? 'принято' : 'не принято'}</span>${mark}</td><td></td></tr>`;
    const cur = x.models.find(m => m.model === x.marka), good = x.models.filter(m => m.verdict === 'ok'), list = cur && !good.includes(cur) ? [cur, ...good] : good, sel = cur || good.find(m => m.best);
    const st = x.predv ? (cur?.verdict === 'ok' ? ['предварительно', 'p-pre'] : ['подбор устарел', 'p-none']) : x.marka ? ['принято', 'p-ok'] : ['не принято', 'p-none'];
    const why = [...new Set(x.models.map(m => VLV_V[m.verdict]))].join('; ');
    return `<tr>${name}<td>${list.length ? `<select class="inp" data-vlvs="${i}"${off} aria-label="Модель, ${esc(x.title)}">${list.map(m => `<option value="${esc(m.model)}"${m === sel ? ' selected' : ''}>${esc(m.model)}${about(x, m)}${m.best ? ' · рекомендуется' : ''}${m.verdict !== 'ok' ? ' · ' + VLV_V[m.verdict] : ''}</option>`).join('')}</select>` : `<span class="bad">В каталоге нет подходящей модели</span><div class="sub">${esc(why)}</div>`}</td>
      <td><span class="pill ${st[1]}">${st[0]}</span>${mark}</td><td class="r"><button class="btn sm" data-vlvp="${i}"${list.length ? off : ' disabled'}>Выбрать</button></td></tr>`;
  };
  return `<section class="card"><div class="bar"><b style="font-weight:600">Клапаны и регулятор перепада · каталог Ридан</b><span style="flex:1"></span>
      <button class="btn sm" data-vlvall${off} title="Рекомендуемая модель для каждой позиции без принятой марки">Подобрать все</button>
      <button class="btn sm" data-vlvprot${fresh ? '' : ' disabled'} title="DOCX: требования, проверка моделей, принятое решение">Протокол подбора…</button></div>
    ${h.err ? `<p class="bad" style="padding:10px 16px;margin:0">${esc(h.err)}</p>` : `<div class="tw"><table style="min-width:820px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Назначение</th><th>Подходящие модели</th><th>Состояние</th><th></th></tr></thead><tbody>${h.items.map(row).join('')}</tbody></table></div>
    <div class="note" style="padding:0 14px 12px">Регулирующие клапаны проверены по потерям, авторитету, кавитации и закрытию приводом; регулятор — по Kv и настройке блока. Предохранительные — по DN (СП 510.1325800, табл. 8.3) и настройке: коэффициента расхода в открытом каталоге нет, впишите его и диаметр седла из паспорта в подбор позиции — программа проверит пропускную способность. Подбор предварительный до ответа изготовителя.${h.sources.length ? ` Источники: ${h.sources.map(s => esc(`${s.name} — ${s.source}`)).join('; ')}.` : ''}</div>`}
    ${S.vlvRes ? `<div class="banner o" style="margin:0 14px 12px"><b>Протокол подбора</b><span>${esc(S.vlvRes.path)}</span>${TAURI ? '<button class="btn sm" data-vlvrev>Открыть папку</button>' : ''}</div>` : ''}</section>`;
}
function applyVlv(x, m) {
  const f = [['MARKA', m.model], ['ZAVOD', m.vendor], ['DN', String(m.dn)], ['KVS', m.kvs ? plain(m.kvs, 2) : ''], ['PN', x.kind === 'safety' ? '' : plain(m.pn * 10, 0)], ['Z', m.z ? plain(m.z, 2) : ''], ['MASSA', m.mass ? plain(m.mass, 2) : ''], ['INFO', m.info], ['PREDV', VLV_MARK]];
  for (const [c, v] of f) setEquipment([x.key], c, v);
}
async function doVlvProtocol() {
  if (S.gen.state !== 'ok') { toast('Протокол строится по собранной схеме — сначала устраните ошибку схемы', 5000); return; }
  const path = await askPath(baseName('протокол подбора клапанов'), 'docx', 'Документ Word');
  if (!path) return;
  try { S.vlvRes = await call('valve_protocol', {model: toModel(), path}); toast(`Протокол готов, клапанов: ${S.vlvRes.count}`); if (S.step === 'pick') renderPage(); }
  catch (e) { toast('Протокол не сформирован: ' + e.message, 7000); }
}
function bindVlv(pg) {
  pg.querySelectorAll('[data-vlvp]').forEach(b => { b.onclick = () => {
    const x = S.vlv.items[+b.dataset.vlvp], m = x.models.find(q => q.model === pg.querySelector(`[data-vlvs="${b.dataset.vlvp}"]`).value);
    applyVlv(x, m); touch(true, `Предварительный подбор: ${x.title} — ${m.model}`);
  }; });
  pg.querySelectorAll('[data-vlvall]').forEach(b => { b.onclick = () => {
    const open = S.vlv.items.filter(x => x.ready && (!x.marka || x.predv)), L = open.filter(x => x.models.some(m => m.best));
    if (!L.length) { toast(open.length ? 'В каталоге нет подходящих моделей' : 'У всех клапанов уже принята марка или не хватает данных'); return; }
    for (const x of L) applyVlv(x, x.models.find(m => m.best));
    touch(true, `Предварительный подбор клапанов: ${L.length}`); toast(`Подобрано предварительно: ${L.length}${open.length > L.length ? `, без подходящей модели: ${open.length - L.length}` : ''}`, 5000);
  }; });
  pg.querySelectorAll('[data-vlvprot]').forEach(b => { b.onclick = doVlvProtocol; });
  pg.querySelectorAll('[data-vlvrev]').forEach(b => { b.onclick = () => TAURI.opener.revealItemInDir(S.vlvRes.path).catch(e => toast(String(e))); });
}

/* ---------- гидравлика: давления, участки, переходы, увязка ветвей, проверки ---------- */
const PIPE_CFG = ['ke', 'pipeRes', 'isoL', 'isoK', 'fillH'];
const HY_REG = {P1: 'Р1', P2: 'Излом', S: 'Лето'};
const HY_NAME = {valve: 'Регулирующий клапан', rdd: 'РДД'};
const HY_KIND = {valve: 'клапан', rdd: 'РДД', pump: 'насос', sys: 'система'};
const hy = () => S.hy ||= {r: 'P1', net: 'nom', tab: 'p', way: '', el: null, red: null};
/** Состояние сети для выбранных режима и давления; летом в ТУ одно значение. */
function hyState() { const p = S.gen.press, h = hy(); return p?.states[`${h.r}_${h.net}`] || p?.states[`${h.r}_nom`] || null; }
function hyWay() {
  const p = S.gen.press, st = hyState(), h = hy(); if (!p) return null;
  const w = h.way.startsWith('2:') ? p.second[h.way.slice(2)] : st?.ways[h.way];
  return w || Object.values(st?.ways || {})[0] || Object.values(p.second)[0] || null;
}
/** Давление в начале и конце участка, кПа, и что на нём гасит или добавляет напор. */
function hyEnds(id) {
  const p = S.gen.press, st = hyState(); if (!p) return null;
  for (const w of [...Object.values(st?.ways || {}), ...Object.values(p.second)]) {
    const L = w.pts.filter(x => x[7] === id && x[2] !== 'src'); if (!L.length) continue;
    const own = L.find(x => ['valve', 'rdd', 'pump'].includes(x[2]) && Math.abs(x[5]) > .05);
    return {a: L[0][6] + L[0][5], b: L.at(-1)[6], own: own && {kind: own[2], dp: own[5]}, pts: L};
  }
  return null;
}
const mpaS = k => fmt(k / 1000 * PK[punit], punit === 'МПа' ? 3 : 1);
function runPressure(id) {
  const e = hyEnds(id); if (!e) return '';
  const row = (n, v, u, c = '') => `<div class="kr ${c}"><span class="nm">${n}</span><span class="v">${v}<small class="un">${esc(u)}</small></span><span class="src-empty"></span></div>`;
  return `<div class="kg">Давление, ${HY_REG[hyState()?.regime || 'P1']}</div>${row('В начале', mpaS(e.a), punit, 'c')}${row('В конце', mpaS(e.b), punit, 'c')}
    ${row('Потери на участке', fmt(e.a - e.b - (e.own?.dp || 0), 2), 'кПа')}${e.own ? row(e.own.dp < 0 ? 'Насос добавляет' : `Гасит ${HY_KIND[e.own.kind]}`, fmt(Math.abs(e.own.dp), 1), 'кПа') : ''}`;
}
/** Путь воды и выбранный элемент — на схеме. */
function hydOverlay(list) {
  view._ways = [];
  const pk = S.gen.pick, h = hy(); if (S.step !== 'pipes' || !pk || !S.gen.press) return;
  const runs = pk.pipes.flatMap(p => p.runs), near = (key, id) => {
    const L = pk.elements.filter(e => e.key === key), segs = runs.find(x => x.id === id)?.segs;
    if (L.length < 2 || !segs) return L;
    const d = e => Math.min(...segs.map(g => Math.abs((e.rect[0] + e.rect[2]) / 2 - (g[0] + g[2]) / 2) + Math.abs((e.rect[1] + e.rect[3]) / 2 - (g[1] + g[3]) / 2)));
    return [...L].sort((a, b) => d(a) - d(b)).slice(0, 1);
  };
  const mark = L => L.forEach(e => list.push({rect: e.rect, cls: 'pk-chg still', pad: 1.6}));
  if (h.tab === 'p') {
    const w = hyWay(); if (!w) return;
    const ids = new Set(w.pts.map(x => x[7])); view._ways = runs.filter(x => ids.has(x.id)).map(x => x.segs);
    const x = w.pts[h.el]; if (x?.[1]) mark(near(x[1], x[7]));
  }
  if (h.tab === 't' && h.red !== null) for (const [, x, y] of S.gen.press.reducers[h.red]?.at || []) list.push({rect: [x - 2.5, y - 2.5, x + 2.5, y + 2.5], cls: 'pk-chg still', pad: 1});
}
function hyShow() {   // показать выбранное место на схеме
  if (S.mode === 'data' && !schemeWin) setMode('split');
  requestAnimationFrame(() => { overlays(); const b = view.querySelector('.pk-chg.still'); if (!b) return;
    view.scrollTo({left: b.offsetLeft - view.clientWidth / 2, top: b.offsetTop - view.clientHeight / 2, behavior: 'smooth'}); });
}
function hyChart(w) {
  const L = w.pts, W = 810, H = 250, l = 56, R = 14, t = 32, b = 40, p0 = L[0][6] + L[0][5], ys = [p0, ...L.map(x => x[6])], mx = Math.max(...ys), mn = Math.min(...ys);
  const pad = (mx - mn) * .08 || 10, Y = y => t + (H - t - b) * (1 - (y - mn + pad) / (mx - mn + 2 * pad)), X = i => l + (W - l - R) * i / L.length;
  const step = [1, 2, 5, 10, 20, 50, 100, 200].find(z => (mx - mn + 2 * pad) / z <= 6) || 500, grid = [];
  for (let y = Math.ceil((mn - pad) / step) * step; y <= mx + pad; y += step) grid.push(y);
  const lx = []; let low = 0;
  const labs = L.map((x, i) => [x, i]).filter(([x]) => ['valve', 'rdd', 'hx', 'pump', 'sys'].includes(x[2]) && Math.abs(x[5]) > .05).map(([x, i]) => {
    const cx = (X(i) + X(i + 1)) / 2, n = HY_KIND[x[2]] || (/II ступень/.test(x[0]) ? 'ТО II ст.' : /I ступень/.test(x[0]) ? 'ТО I ст.' : 'ТО'), end = cx > W - 90;
    const ya = Y(x[6] + x[5]), yb = Y(x[6]), small = Math.abs(ya - yb) < 22; low = lx.length && cx - lx.at(-1) < 56 && !low ? 1 : 0; lx.push(cx);
    return `<line x1="${cx}" x2="${cx}" y1="${t - 4}" y2="${H - b}" class="g d"/><text x="${cx}" y="${low ? t + 4 : t - 10}" text-anchor="${cx > W - 40 ? 'end' : 'middle'}">${n}</text>
      <text class="v" x="${small ? cx : cx + (end ? -8 : 8)}" y="${small ? Math.max(ya, yb) + 17 : Math.min(H - b - 6, Math.max(t + 14, (ya + yb) / 2 + 4))}" text-anchor="${small ? 'middle' : end ? 'end' : 'start'}">${x[5] < 0 ? '+' : '−'}${fmt(Math.abs(x[5]), Math.abs(x[5]) < 10 ? 1 : 0)}</text>`;
  }).join('');
  const e = hy().el, mk = punit === 'МПа' ? (step < 10 ? 3 : 2) : 1;
  return `<svg class="hch" viewBox="0 0 ${W} ${H}" role="img" aria-label="Давление по пути воды, ${esc(punit)}">${grid.map(y => `<line x1="${l}" x2="${W - R}" y1="${Y(y)}" y2="${Y(y)}" class="g"/><text x="${l - 8}" y="${Y(y) + 4}" text-anchor="end">${fmt(y / 1000 * PK[punit], mk)}</text>`).join('')}
    ${e !== null && L[e] ? `<rect x="${X(e) - 2}" y="${t}" width="${X(e + 1) - X(e) + 4}" height="${H - t - b}" class="s"/>` : ''}${labs}
    <path d="M${X(0)} ${Y(p0)}${L.map((x, i) => `L${X(i + 1).toFixed(1)} ${Y(x[6]).toFixed(1)}`).join('')}"/>
    ${L.map((x, i) => `<rect data-hyel="${i}" x="${X(i)}" y="${t}" width="${X(i + 1) - X(i)}" height="${H - t - b}" fill="transparent"><title>${esc(x[0])}${x[3] ? `, DN ${x[3]}` : ''}: ${fmt(x[5], 2)} кПа, после ${mpaS(x[6])} ${esc(punit)}</title></rect>`).join('')}
    <text x="${l}" y="${H - 10}">${mpaS(p0)} ${esc(punit)}</text><text x="${W - R}" y="${H - 10}" text-anchor="end">${mpaS(L.at(-1)[6])} ${esc(punit)}</text></svg>`;
}
const HY_TAB = {
  p() {
    const p = S.gen.press, st = hyState(), h = hy(), w = hyWay();
    if (!w) return `<div class="banner w"><b>Давлений пока нет</b><span>${D().tu.p1[0] && D().tu.p2[0] ? 'Нужны длины труб: задайте помещение или впишите длины на вкладке «Участки».' : 'Нужны давления P1 и P2 по ТУ — шаг «Объект и ТУ» — и длины труб.'}</span></div>`;
    const cur = Object.values(p.second).includes(w) ? '2:' + w.id : w.id, seg = (k, n) => `<button data-hyway="${k}" class="${cur === k ? 'on' : ''}">${esc(n)}</button>`;
    const top = w.pts.map((x, i) => [x, i]).filter(([x]) => !['pipe', 'src'].includes(x[2]) && x[5] > .05).sort((a, b) => b[0][5] - a[0][5]).slice(0, 7), pipe = w.pts.filter(x => x[2] === 'pipe').reduce((a, x) => a + x[5], 0);
    const nm = id => D().circuits.some(c => c.id === id) ? id : id === 'GVS2' ? 'ГВС 2' : 'ГВС';
    return `<section class="card"><div class="bar"><b style="font-weight:600">Сетевая вода</b><div class="seg">${Object.keys(st?.ways || {}).map(k => seg(k, nm(k))).join('') || '<span class="sub" style="padding:4px 10px">нет данных</span>'}</div>
      ${Object.keys(p.second).length ? `<b style="font-weight:600;margin-left:10px">После теплообменников</b><div class="seg">${Object.keys(p.second).map(k => seg('2:' + k, nm(k))).join('')}</div>` : ''}<span class="sub">${esc(w.title)}</span></div>
      <div class="hy2"><div>${hyChart(w)}</div><div>${top.map(([x, i]) => `<button class="hyr${h.el === i ? ' on' : ''}" data-hyel="${i}"><span>${esc(HY_NAME[x[2]] || x[0])}${x[3] ? ` DN ${x[3]}` : ''}</span><b>${fmt(x[5], x[5] < 10 ? 1 : 0)} кПа</b></button>`).join('')}<div class="hyr muted"><span>Трубы, отводы, тройники</span><b>${fmt(pipe, 1)} кПа</b></div></div></div></section>`;
  },
  u() {
    const t = S.gen.pipes, p = S.gen.press, h = hy(), off = approved() ? ' disabled' : '', own = Object.keys(D().pipeLen || {}).length, total = t.rows.reduce((a, x) => a + (x.len || 0), 0);
    const row = x => {
      const g = p?.rows[x.id]?.reg[h.r], e = x.spare ? null : hyEnds(x.id), dead = !g && !x.side;
      return `<tr data-plr="${esc(x.key)}" class="${dead ? 'muted' : ''}" style="cursor:pointer"><td style="white-space:nowrap">${pipeSw(x.code)} ${esc(x.code)}</td><td>${esc(x.from)} → ${esc(x.to)}${x.spare ? '<div class="sub">резервная ветвь</div>' : x.side ? '<div class="sub">в баланс магистралей не входит</div>' : ''}</td><td class="r">${x.dn ?? '—'}</td>
        <td class="r"><input inputmode="decimal" class="ci" style="width:58px" data-pl="${esc(x.key)}" value="${x.src === 'in' ? plain(x.len, 2) : ''}" placeholder="${x.src !== 'in' && x.len !== null ? plain(x.len, 1) : 'нет'}" title="${{in: 'Введено вручную', plan: 'По трассе на плане помещения', pre: 'Допущение для резервной ветви', none: 'Длины нет: впишите'}[x.src]}" aria-label="Длина, м: ${esc(x.code)} ${esc(x.from)} → ${esc(x.to)}"${off}></td>
        <td class="r">${fmt(g ? g[0] : x.side ? x.g : null, 2)}</td><td class="r">${g ? fmt(g[1], 0) : '—'}</td><td class="r">${fmt(g ? g[2] : x.side ? x.v : null, 2)}</td><td class="r">${g ? fmt(g[3], 0) : '—'}</td>
        <td class="r" title="${esc(x.zeta_note)}"><b>${fmt(g ? g[4] : x.side ? x.dp : null, 2)}</b>${e?.own && g ? `<div class="sub">${HY_KIND[e.own.kind]} ${e.own.dp < 0 ? '+' : ''}${fmt(Math.abs(e.own.dp), 0)}</div>` : ''}</td>
        <td class="r">${e && g ? mpaS(e.a) : '—'}</td><td class="r">${e && g ? mpaS(e.b) : '—'}</td><td class="r${x.iso_note.includes('НЕ ДОСТИГНУТА') ? ' bad' : ''}" title="${esc(x.iso_note)}">${x.iso ?? '—'}</td></tr>`;
    };
    const loss = Object.entries(t.modules).map(([k, n]) => `<tr><td>${esc(n)}</td>${['net', 'sec'].map(q => { const v = t.losses[k]?.[q]; return `<td class="r">${v === undefined ? `${fmt(t.default, 0)} <span class="muted">настройка</span>` : `<b>${fmt(v, 1)}</b> <span class="muted">по участкам</span>`}</td>`; }).join('')}</tr>`).join('');
    return `<section class="card"><div class="bar"><b style="font-weight:600">Участки, ${HY_REG[h.r]}</b><span class="sub">${t.rows.length} шт., ${fmt(total, 1)} м</span><span style="flex:1"></span><span class="sub">серым — длина по плану</span><button class="btn sm" data-plclr${off}${own ? '' : ' disabled'}>Сбросить введённые длины</button></div>
      <div class="tw"><table class="itab" style="min-width:1020px"><thead><tr><th>Труба</th><th>Участок</th><th class="r">DN</th><th class="r">Длина, м</th><th class="r">G, т/ч</th><th class="r">t, °C</th><th class="r">v, м/с</th><th class="r">R, Па/м</th><th class="r">Δp, кПа</th><th class="r">P в начале</th><th class="r">P в конце, ${esc(punit)}</th><th class="r">Изоляция, мм</th></tr></thead><tbody>${t.rows.map(row).join('')}</tbody></table></div>
      <div class="note" style="padding:0 14px 12px">Трассы и длины по плану — предварительные: под потолком, без опор и уклонов. Местные сопротивления — справочные средние, к скорости в самой арматуре; Kvs из подбора их заменяет. Изоляция — по СП 61.13330.2012, пояснение — при наведении.</div></section>
    <div class="rgrid"><section class="card"><h2>Потери в обвязке, кПа <small>идут в напор насосов, авторитет клапанов и уставку РДД</small></h2><div class="tw"><table class="itab"><thead><tr><th>Контур, зона</th><th class="r">По сетевой воде</th><th class="r">По нагреваемой</th></tr></thead><tbody>${loss}</tbody></table></div></section>
    <section class="card"><h2>Настройки</h2><div class="cb">${CFG_FIELDS.filter(x => PIPE_CFG.includes(x[0])).map(([k, l, u, q]) => fld(l, num('cfg.' + k, D().cfg[k], u), 'cfg', q || '')).join('')}</div></section></div>`;
  },
  t() {
    const L = S.gen.press?.reducers || [], show = lineStyle('reducers') === 'show', el = k => { const e = S.gen.pick?.elements.find(x => x.key === k); return e ? `${e.title.toLowerCase()}${e.pos ? ` поз. ${e.pos}` : ''}` : ''; };
    return `<section class="card"><div class="bar"><b style="font-weight:600">Переходы диаметров</b><span style="flex:1"></span><label class="lyr"><input type="checkbox" id="hyRed"${show ? ' checked' : ''}${approved() ? ' disabled' : ''}> Показывать на схеме</label></div>
      ${L.length ? `<div class="tw"><table class="itab" style="min-width:820px"><thead><tr><th>Переход</th><th>У чего стоит</th><th class="r">Сужений</th><th class="r">Расширений</th><th class="r">Всего, шт.</th><th>Строка спецификации</th></tr></thead><tbody>${L.map((x, i) => `<tr data-hyred="${i}" class="${hy().red === i ? 'on' : ''}" style="cursor:pointer"><td style="white-space:nowrap"><b>DN ${x.big}×${x.small}</b></td><td>${esc([...new Set(x.at.map(a => el(a[0])).filter(Boolean))].join(', '))}</td><td class="r">${x.down}</td><td class="r">${x.up}</td><td class="r"><b>${x.down + x.up}</b></td><td>${esc(x.name)}</td></tr>`).join('')}</tbody></table></div>`
        : '<p class="muted" style="padding:12px 16px;margin:0">Диаметры труб и арматуры совпадают — переходы не нужны.</p>'}
      <div class="note" style="padding:0 14px 12px">Находятся сами: где DN трубы не совпадает с DN арматуры. Щелчок по строке показывает места на схеме. Переходов к патрубкам теплообменников и насосов здесь нет: их диаметры даёт изготовитель. Ответвления — тройниками. Приварные — ГОСТ 17378-2001 (от DN 32), до DN 25 и на оцинкованных трубах — муфты по ГОСТ 8957-75.</div></section>`;
  },
  b() {
    const st = hyState(), p = S.gen.press, set = st ? Math.max(1, (st.p1 - st.p2) * 1000 - st.rdd) : 1;
    const rows = Object.values(st?.ways || {}).map(w => { const ex = w.valve - w.open, k = x => Math.max(0, Math.min(100, x / set * 100)).toFixed(1);
      return `<tr><td>${esc(w.title)}</td><td><div class="hyb"><i style="width:${k(w.rest)}%"></i><i class="o" style="width:${k(w.open)}%"></i><i class="x" style="width:${k(ex)}%"></i></div></td><td class="r">${fmt(w.rest, 1)}</td><td class="r">${fmt(w.open, 1)}</td><td class="r${ex < -.5 ? ' bad' : ''}"><b>${fmt(ex, 1)}</b></td><td class="r">${ex < 0 ? '—' : fmt(Math.sqrt(w.open / w.valve) * 100, 0) + ' %'}</td></tr>`; }).join('');
    const circ = (p?.circ || []).map(c => { const z2 = c.id === 'GVS2'; return `<section class="card"><h2>Насос циркуляции <small>${esc(c.name)}</small></h2><div class="cb">
      ${fld('Потери в системе', num(z2 ? 'gvs.z2.dpCirc' : 'gvs.dpCirc', vv(z2 ? D().gvs.z2.dpCirc : D().gvs.dpCirc), 'кПа'), 'in', 'по разделу ВК')}
      ${fld('Подача', calcOut(fmt(c.g, 2), 'т/ч'), 'calc')}${fld('Потери внутри ИТП', calcOut(fmt(c.own, 1), 'кПа'), 'calc', 'Т4, теплообменник, Т3')}
      ${fld('Напор насоса', calcOut(c.h ? fmt(c.h, 1) : '—', 'м'), 'calc', c.h ? 'с запасом из настроек' : 'нужны потери в системе')}</div></section>`; }).join('');
    return `<section class="card"><div class="bar"><b style="font-weight:600">Ветви сетевой воды, ${HY_REG[hy().r]}</b><span style="flex:1"></span><span class="hyl"><i></i>трубы, арматура, ТО</span><span class="hyl"><i class="o"></i>клапан открыт полностью</span><span class="hyl"><i class="x"></i>лишний напор</span></div>
      ${rows ? `<div class="tw"><table class="itab" style="min-width:860px"><thead><tr><th>Ветвь</th><th style="width:34%">Перепад на ветвях ${fmt(set, 0)} кПа</th><th class="r">Без клапана, кПа</th><th class="r">Клапан, кПа</th><th class="r">Лишнее, кПа</th><th class="r">Нужная доля Kvs</th></tr></thead><tbody>${rows}</tbody></table></div><div class="note" style="padding:0 14px 12px">Лишний напор гасит регулирующий клапан, прикрываясь. Если лишнее велико во всех трёх режимах, возьмите клапан с меньшим Kvs или поставьте балансировочный.</div>`
        : '<p class="muted" style="padding:12px 16px;margin:0">Нужны давления P1 и P2 по ТУ и длины труб.</p>'}</section>${circ ? `<div class="rgrid">${circ}</div>` : ''}`;
  },
  c() { return `<section class="card">${(S.gen.press?.checks || []).map(([l, t, d]) => `<div class="chk"><span class="lvl ${l}">${{e: 'Ошибка', w: 'Внимание', o: 'Выполнено'}[l]}</span><div><b style="font-weight:500">${esc(t)}</b><p>${esc(d)}</p></div><span></span></div>`).join('')}</section>`; }
};
P.pipes = () => {
  const ok = S.gen.state === 'ok', t = ok ? S.gen.pipes : null, p = ok ? S.gen.press : null, h = hy(), st = p && hyState();
  const title = '<h1>Гидравлика</h1><p>Только сам ИТП: от ввода теплосети до выходов к системам. Потери считаются по длинам участков — из плана помещения или введённым вручную. Сопротивление систем берётся от ОВ и ВК.</p>';
  if (!t) return `<div class="ph"><div>${title}</div></div>` + waitGen(S.gen.state === 'error' ? 'Схема не собрана — участков нет.' : 'Схема собирается…');
  const has = k => !!p?.states[`${k}_nom`], left = t.rows.filter(x => x.len === null).length, tu = D().tu;
  const seg = (a, on, dis, txt, tip = '') => `<button ${a} class="${on ? 'on' : ''}"${dis ? ' disabled' : ''}${tip ? ` title="${tip}"` : ''}>${txt}</button>`;
  const hint = !D().room && left ? `<div class="banner w"><b>Длины не заданы</b><span>Задайте помещение — программа проложит трубы на плане и возьмёт длины оттуда. Или впишите длины на вкладке «Участки».</span><button class="btn sm" data-plroom>К помещению</button></div>`
    : left ? `<div class="banner w"><b>Без длины: ${left}</b><span>Эти участки не вошли в спецификацию и потери. Впишите длину на вкладке «Участки»: оборудование не поместилось на плане или трасса не построена.</span></div>` : '';
  const need = st ? Object.values(st.ways).sort((a, b) => b.rest + b.open - a.rest - a.open)[0] : null, two = (a, b) => `${fmt(a, 2)} / ${fmt(b, 2)}`;
  const nets = st ? `<div class="seg" role="group" aria-label="Давление сети, МПа">${seg('data-hynet="nom"', h.net === 'nom' || h.r === 'S', false, `Расчётное ${two(p.states[`${h.r}_nom`].p1, p.states[`${h.r}_nom`].p2)}`)}${seg('data-hynet="min"', h.net === 'min' && h.r !== 'S', h.r === 'S', `Худшее ${two(tu.p1[1] ?? tu.p1[0], tu.p2[2] ?? tu.p2[0])}`, 'Наименьшее P1 и наибольшее P2 по ТУ')}</div>` : '';
  const kp = st && need ? `<div class="hyk"><div><span>Напор на вводе</span><b>${fmt((st.p1 - st.p2) * 1000, 0)} <small>кПа</small></b><em>P1 − P2 = ${fmt(st.p1, 2)} − ${fmt(st.p2, 2)} МПа</em></div><div><span>Нужно ИТП в этом режиме</span><b>${fmt(need.rest + need.open, 1)} <small>кПа</small></b><em title="${esc(need.title)}">диктует ${esc(D().circuits.some(c => c.id === need.id) ? need.id : need.title)}</em></div>
    <div><span>Уставка РДД</span><b>${p.set ? fmt(p.set, 0) : '—'} <small>${p.set ? 'кПа' : ''}</small></b><em>${p.set ? 'по худшему из режимов' : 'регулятора нет'}</em></div><div><span>Расход из сети</span><b>${fmt(st.g, 2)} <small>т/ч</small></b><em>${{P1: 'расчётная зима', P2: 'точка излома', S: 'только ГВС'}[h.r]}</em></div></div>` : '';
  const bad = (p?.checks || []).filter(x => x[0] !== 'o').length, tabs = [['p', 'Давления', ''], ['u', 'Участки', t.rows.length], ['t', 'Переходы', (p?.reducers || []).reduce((a, x) => a + x.down + x.up, 0)], ['b', 'Увязка', ''], ['c', 'Проверки', bad]];
  return `<div class="ph" style="align-items:center"><div>${title}</div><span style="flex:1"></span><div class="seg" role="group" aria-label="Режим">${Object.entries(HY_REG).map(([k, n]) => seg(`data-hyreg="${k}"`, h.r === k, p && Object.keys(p.states).length && !has(k), n)).join('')}</div>${nets}</div>
  ${hint}${kp}<div class="tabs hyt" role="tablist">${tabs.map(([k, n, c]) => `<button role="tab" aria-selected="${h.tab === k}" class="${h.tab === k ? 'on' : ''}" data-hytab="${k}">${n}${c ? ` <small>${c}</small>` : ''}</button>`).join('')}</div>${HY_TAB[h.tab]()}`;
};
function showRun(key) {
  const p = S.gen.pipes?.rows.find(x => x.key === key), pp = S.gen.pick?.pipes.find(x => x.code === p?.code), run = pp?.runs.find(r => r.id === p.id);
  if (!run) return;
  const s = [...run.segs].sort((a, b) => Math.hypot(b[2] - b[0], b[3] - b[1]) - Math.hypot(a[2] - a[0], a[3] - a[1]))[0];
  if (S.mode === 'data' && !schemeWin) setMode('split');
  requestAnimationFrame(() => { view._sel = {type: 'pipe', code: p.code, id: run.id, x: (s[0] + s[2]) / 2, y: (s[1] + s[3]) / 2, p: pp, run}; renderCard(); overlays(); });
}
function bindPipes(pg) {
  const h = hy(), on = (k, f) => pg.querySelectorAll(`[data-hy${k}]`).forEach(b => { b.onclick = () => { f(b.dataset['hy' + k]); renderPage(); overlays(); }; });
  on('reg', v => { h.r = v; h.el = null; if (view._sel) renderCard(); }); on('net', v => { h.net = v; if (view._sel) renderCard(); });
  on('tab', v => { h.tab = v; h.el = h.red = null; }); on('way', v => { h.way = v; h.el = null; });
  pg.querySelectorAll('[data-hyel]').forEach(b => { b.onclick = () => { h.el = +b.dataset.hyel; renderPage(); hyShow(); }; });
  pg.querySelectorAll('[data-hyred]').forEach(b => { b.onclick = () => { h.red = +b.dataset.hyred; renderPage(); hyShow(); }; });
  const rd = pg.querySelector('#hyRed'); if (rd) rd.onchange = () => { D().sheet.reducers = rd.checked ? 'show' : 'hide'; touch(true); };
  pg.querySelectorAll('[data-pl]').forEach(e => { e.onclick = ev => ev.stopPropagation(); e.onchange = () => {
    const L = (D().pipeLen ||= {}), k = e.dataset.pl;
    if (!e.value.trim()) { delete L[k]; touch(true, 'Длина трубы — по плану'); return; }
    const v = parseQty(e.value, 'м'); if (v === null || v < 0 || v > 1000) { bad(e); return; }
    L[k] = +v.toFixed(2); touch(true, 'Длина трубы');
  }; });
  pg.querySelectorAll('[data-plr]').forEach(r => { r.onclick = () => showRun(r.dataset.plr); });
  const c = pg.querySelector('[data-plclr]'); if (c) c.onclick = () => { D().pipeLen = {}; touch(true, 'Введённые длины труб сброшены'); };
  const m = pg.querySelector('[data-plroom]'); if (m) m.onclick = () => go('room');
}
function bindPage08(pg) {
  bindHx(pg); bindPmp(pg); bindVlv(pg); bindPage10(pg);
  pg.querySelectorAll('[data-tupdf]').forEach(b => { b.onclick = () => tuFromPdf(); });
  pg.querySelectorAll('[data-report]').forEach(b => { b.onclick = doReport; });
  pg.querySelectorAll('[data-release]').forEach(b => { b.onclick = doRelease; });
  pg.querySelectorAll('[data-reveal8]').forEach(b => { b.onclick = () => TAURI.opener.revealItemInDir(b.dataset.reveal8 === 'rel' ? S.relRes.files[0] : S.repRes.path).catch(e => toast(String(e))); });
  pg.querySelectorAll('[data-act8="save"]').forEach(b => { b.onclick = () => saveProject(false); });
  pg.querySelectorAll('[data-vcmp]').forEach(b => { b.onclick = () => compareVersion(+b.dataset.vcmp); });
  pg.querySelectorAll('[data-recent]').forEach(b => { b.onclick = async () => { const r = getRecent()[+b.dataset.recent]; if (r && await confirmDiscard()) openPath(r.path); }; });
  pg.querySelectorAll('[data-log8]').forEach(b => { b.onclick = openLog; });
  pg.querySelectorAll('[data-catopen]').forEach(b => { b.onclick = openCatalog; });
  pg.querySelectorAll('[data-catpick]').forEach(b => { b.onclick = () => {
    const m = S.catM, r = m && rowByKey(m.key), x = m?.res.items[+b.dataset.catpick]; if (!r || !x) return;
    for (const [code, v] of Object.entries(x.fields)) setEquipment(r.keys, code, v);
    S.pickOpen = m.key; touch(true, `Подбор поз. ${r.pos}: ${x.fields.MARKA} из каталога`);
  }; });
  pg.querySelectorAll('[data-catadd]').forEach(b => { b.onclick = async () => {
    const m = S.catM, r = m && rowByKey(m.key); if (!r) return;
    const item = {kind: m.res.kind || 'generic'};
    for (const f of r.fields) if (f.value) item[f.code] = f.value;
    if (!item.MARKA) { toast('Сначала укажите марку — без неё в каталог не добавить'); return; }
    try { const cur = await call('catalog_get'); await call('catalog_put', {items: [...cur.items, item]}); S.catM = null; toast(`В каталог: ${item.MARKA}`); renderPage(); }
    catch (e) { toast('Не добавлено: ' + e.message, 6000); }
  }; });
}

/* ====================== 0.10: режимы, помещение, выпуск, обновление ====================== */
const PIPE_SIDE = {N: 'верхняя', E: 'правая', S: 'нижняя', W: 'левая'};
const anl = () => S.gen.state === 'ok' ? S.gen.analysis : null;
const waitGen = t => `<section class="card"><p class="muted" style="padding:12px 16px;margin:0">${t}</p></section>`;
const opt2 = (list, cur) => list.map(([v, l]) => `<option value="${esc(v)}"${String(v) === String(cur) ? ' selected' : ''}>${esc(l)}</option>`).join('');

/* ---------- шаг «Режимы» ---------- */
P.regimes = () => {
  const a = anl(), t = D().tu, off = approved() ? ' disabled' : '';
  const head = `<div class="ph"><div><h1>Режимы</h1><p>Что происходит не в одной расчётной точке, а во всём диапазоне: давления по элементам, горячая вода зимой и летом, кавитация, расходомер. Те же графики — в расчётной записке.</p></div></div>`;
  if (!a) return head + waitGen('Графики появятся после сборки схемы.');
  // пьезометр
  const ids = [...new Map(a.piezo.map(p => [p.id, p.title])).entries()];
  if (!ids.some(([k]) => k === S.pzId)) S.pzId = ids[0]?.[0];
  const regs = a.piezo.filter(p => p.id === S.pzId);
  if (!regs.some(p => p.regime === S.pzReg)) S.pzReg = regs[0]?.regime;
  const p = regs.find(x => x.regime === S.pzReg), k = PK[punit], pd = punit === 'МПа' ? 3 : 1;
  const pz = !p ? '<p class="muted" style="padding:0 16px 12px">Нужны давления P1 и P2 по ТУ — шаг «Объект и ТУ».</p>' : `<div class="rgrid"><div class="cb">
      ${fld('Давление P1: расч. · мин. · макс.', p3('p1'), 'tu')}${fld('Давление P2: расч. · мин. · макс.', p3('p2'), 'tu')}
      ${fld('Располагаемый напор в режиме', calcOut(fmt((p.p1 - p.p2) * 1000, 0), 'кПа'), 'calc', 'P1 − P2')}
      ${a.rdd ? fld('Уставка регулятора перепада', calcOut(fmt(a.rdd_set, 0), 'кПа'), 'pre', 'клапан + остальной участок, по худшему контуру') : ''}
      <table class="itab" style="margin-top:8px"><thead><tr><th>Элемент</th><th class="r">Потери, кПа</th><th class="r">Давление после, ${esc(punit)}</th></tr></thead><tbody>
      ${p.points.map(x => `<tr><td>${esc(x.name)}</td><td class="r${x.dp < 0 ? ' bad' : ''}">${x.name === 'Ввод' ? '' : fmt(x.dp, 1)}</td><td class="r"><b>${fmt(x.p / 1000 * k, pd)}</b></td></tr>`).join('')}</tbody></table></div>
    <div class="rch">${p.svg}<p class="note">Расход из сети ${fmt(p.g, 2)} т/ч. Потери обвязки, ТО и системы — по квадрату расхода; излишек гасят регулирующий клапан и РДД.</p></div></div>
    ${p.warnings.map(w => `<div class="banner w" style="margin:0 16px 12px"><span>${esc(w)}</span></div>`).join('')}`;
  // ГВС
  const gvs = a.gvs.map(z => { const mx = Math.max(...z.rows.map(r => r.f)); return `<section class="card"><h2>${esc(z.name)}: теплообменник в трёх режимах <small>принято ${fmt(z.f, 2)} м²</small></h2><div class="tw"><table style="min-width:760px"><thead><tr><th>Режим</th><th class="r">τ1 / τ2, °C</th><th class="r">Холодная, °C</th><th class="r">Q, кВт</th><th class="r">Из сети, т/ч</th>${z.two ? '<th class="r">I ступень, м²</th><th class="r">II ступень, м²</th>' : ''}<th class="r">Площадь, м²</th><th style="width:22%"></th></tr></thead><tbody>
    ${z.rows.map(r => `<tr${r.f === mx ? ' class="on"' : ''}><td><b style="font-weight:500">${esc(r.name)}</b>${r.note ? `<div class="sub">${esc(r.note)}</div>` : ''}</td><td class="r">${fmt(r.tau1, 0)} / ${fmt(r.tau2, 0)}</td><td class="r">${fmt(r.tc, 0)}</td><td class="r">${fmt(r.q, 0)}</td><td class="r">${fmt(r.g, 2)}</td>
      ${z.two ? (r.f2 === null ? '<td class="r muted" colspan="2">ступени вместе</td>' : `<td class="r">${fmt(r.f1, 2)}</td><td class="r">${fmt(r.f2, 2)}</td>`) : ''}<td class="r"><b>${r.f ? fmt(r.f, 2) : '—'}</b>${r.f === mx ? ' <span class="pill p-pre">худший</span>' : ''}</td><td><div class="cbar"><i style="width:${mx ? r.f / mx * 100 : 0}%"></i></div></td></tr>`).join('')}
    </tbody></table></div><div class="note" style="padding:0 16px 12px">Площадь принята ${esc(z.note)}. Летом работает только вода из сети, холодная ${fmt(D().gvs.tcs, 0)} °C.</div></section>`; }).join('');
  // кавитация
  const cav = `<section class="card"><h2>Кавитация клапанов и регулятора перепада <small>худший режим каждого</small></h2>${a.cavitation.length ? `<div class="tw"><table style="min-width:820px"><thead><tr><th>Клапан</th><th>Режим</th><th class="r">t, °C</th><th class="r">P1, МПа</th><th class="r">z</th><th class="r">Перепад, кПа</th><th class="r">Допустимо, кПа</th><th class="r">Запас, кПа</th><th></th></tr></thead><tbody>
    ${a.cavitation.map(c => `<tr title="${esc(c.formula)}"><td><b style="font-weight:500">${esc(c.title)}</b></td><td>${esc(c.regime)}</td><td class="r">${fmt(c.t, 0)}</td><td class="r">${fmt(c.p1 / 1000, 2)}</td>
      <td class="r"><input class="ci" style="width:52px" data-cavz="${esc(c.key)}" value="${c.z_src === 'pick' ? plain(c.z, 2) : ''}" placeholder="${plain(c.z, 2)}" title="Из паспорта клапана; пусто — допущение из настроек расчёта"${off}></td>
      <td class="r">${fmt(c.dp, 0)}</td><td class="r calcv">${fmt(c.allow, 0)}</td><td class="r${c.ok ? '' : ' bad'}">${fmt(c.allow - c.dp, 0)}</td><td><span class="pill ${c.ok ? 'p-ok' : 'p-none'}">${c.ok ? 'нет кавитации' : 'возможна'}</span></td></tr>`).join('')}</tbody></table></div>
    <div class="note" style="padding:0 16px 12px">Δp доп = z·(P1 − Pнас), давления абсолютные. z серым — допущение ${fmt(D().cfg.cavZ, 2)} до подбора клапана; впишите паспортное.</div>` : '<p class="muted" style="padding:0 16px 12px">Нужны давления P1 и P2 по ТУ.</p>'}</section>`;
  // расходомер
  const m = a.meter, cur = +(D().equipment['INLET.fe1']?.DN || 0), sel = S.metDn || cur || m.pick || m.dn_speed, md = m.meters.find(x => x.dn === +sel) || m.meters[0];
  const met = `<section class="card"><h2>Расходомер узла учёта <small>${cur ? `принят DN ${cur}` : 'DN не принят'}</small></h2><div class="rgrid"><div class="cb">
    ${fld('DN по скорости не более 2 м/с', calcOut(m.dn_speed ?? '—', ''), 'pre', 'прежняя оценка, без проверки летнего расхода')}
    ${fld('DN по диапазону режимов', calcOut(m.pick ?? 'нет', ''), 'calc', 'покрывает все режимы, скорость до 3 м/с')}
    ${fld('Прибор', `<select id="metDn">${opt2(m.meters.map(x => [x.dn, `DN ${x.dn}${x.ok ? '' : ' — не покрывает'}`]), md.dn)}</select>`)}
    ${fld('Gmin прибора', `<input data-met="gmin" value="${md.src === 'pick' ? plain(md.gmin, 3) : ''}" placeholder="${plain(md.gmin, 2)}"><span class="u">м³/ч</span>`, md.src, md.src === 'pick' ? 'по паспорту' : 'серым — допущение, впишите паспортное')}
    ${fld('Gmax прибора', `<input data-met="gmax" value="${md.src === 'pick' ? plain(md.gmax, 3) : ''}" placeholder="${plain(md.gmax, 1)}"><span class="u">м³/ч</span>`, md.src)}
    ${fld('Скорость при наибольшем расходе', calcOut(fmt(md.v, 2), 'м/с'), 'calc')}
    <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap"><button class="btn sm pri" data-metset="${md.dn}"${off}${cur === md.dn ? ' disabled' : ''}>Принять DN ${md.dn} на Т1 и Т2</button>${md.src === 'pick' ? `<button class="btn sm" data-metclr="${md.dn}"${off}>Убрать паспортные</button>` : ''}</div></div>
    <div class="rch">${m.svg}</div></div>
    <div class="banner ${m.ok ? 'o' : 'w'}" style="margin:0 16px 12px"><span>${esc(m.text)}</span></div>${m.notes.map(n => `<p class="note" style="padding:0 16px 8px;margin:0">${esc(n)}</p>`).join('')}</section>`;
  if (Object.keys(S.gen.press?.states || {}).length) return `${head}<div class="banner n"><b>Давление по элементам</b><span>Теперь на шаге «Гидравлика»: по каждому участку и во всех режимах.</span><button class="btn sm" data-go="pipes">Открыть</button></div>${gvs}${met}${cav}`;
  return `${head}<section class="card"><div class="bar"><b style="font-weight:600">Давление от ввода до выхода</b><span style="flex:1"></span>
      ${ids.length ? `<select class="inp" id="pzId" style="width:auto">${opt2(ids, S.pzId)}</select><div class="tabs">${regs.map(x => `<button class="${x.regime === S.pzReg ? 'on' : ''}" data-pzr="${x.regime}">${esc(x.regime_name)}</button>`).join('')}</div>` : ''}</div>${pz}</section>
    ${gvs}${met}${cav}`;
};

/* ---------- характеристика насоса в строке подбора ---------- */
function pumpGraph(r) {
  const p = anl()?.pumps.find(x => r.keys.includes(x.key)); if (!p) return '';
  const st = {ok: ['подходит', 'p-ok'], warn: ['проверить', 'p-pre'], bad: ['не подходит', 'p-none'], none: ['нет характеристики', '']}[p.status];
  return `<div class="pgr"><div class="cath"><b>${esc(p.title)}</b><span class="pill ${st[1]}">${st[0]}</span></div>${p.svg}
    <p class="note" style="margin:4px 0 0">${esc(p.text)}${p.has_curve ? '' : ' Впишите точки из каталога в поле «Характеристика Q:H»: подача в м³/ч, двоеточие, напор в м, через «;».'}</p></div>`;
}

/* ---------- правка положения на схеме ---------- */
let moveOn = false;
function toggleMove() {
  if (!moveOn && approved()) { toast('Версия утверждена — положение не меняется'); return; }
  moveOn = !moveOn;
  if (moveOn && S.mode === 'data' && !schemeWin) setMode('split');
  $('#bMove').setAttribute('aria-pressed', String(moveOn)); drawMove();
}
$('#bMove').onclick = toggleMove;
function drawMove() {
  view.querySelectorAll('.pk-mv').forEach(n => n.remove());
  $('#mvBar')?.remove();
  if (!moveOn || S.gen.state !== 'ok' || !view.querySelector('svg')) return;
  const L = S.gen.movable, n = Object.keys(D().shifts || {}).length, order = {module: 0, label: 1, leader: 2};
  for (const m of L.slice().sort((a, b) => order[a.kind] - order[b.kind])) {
    const pad = m.kind === 'module' ? 4 : 0.6, a = SchemeView.place(view, m.box[0] - pad, m.box[3] + pad), b = SchemeView.place(view, m.box[2] + pad, m.box[1] - pad);
    const d = document.createElement('div'); d.className = `pk-mv mv-${m.kind}${m.moved ? ' moved' : ''}`; d.title = `${m.title}${m.moved ? ' — сдвинуто; двойной щелчок — вернуть автоматическое' : ' — перетащите'}`;
    Object.assign(d.style, {left: a.left + 'px', top: a.top + 'px', width: b.left - a.left + 'px', height: b.top - a.top + 'px'});
    if (m.kind === 'module') d.innerHTML = `<span>${esc(D().circuits.some(c => c.id === m.title.slice(7)) ? m.title.slice(7) : MOD_NAME[m.title.slice(7)] || m.title)}</span>`;
    d.onpointerdown = e => startMove(e, m, d);
    d.ondblclick = e => { e.stopPropagation(); if (m.moved) { delete D().shifts[m.id]; touch(false, `Вернуть автоматическое: ${m.title}`); } };
    view.appendChild(d);
  }
  const bar = document.createElement('div'); bar.id = 'mvBar'; bar.className = 'mvbar';
  bar.innerHTML = `<b>Правка положения</b><span>Тяните выноску, подпись или модуль за название. Модули — вправо и вниз. Сдвинуто: ${n}</span><button class="btn sm" id="mvAll"${n ? '' : ' disabled'}>Вернуть автоматическое всё</button><button class="btn sm pri" id="mvOk">Готово</button>`;
  $('#pBar').after(bar);
  $('#mvAll').onclick = () => { D().shifts = {}; touch(false, 'Положение на схеме: всё автоматически'); };
  $('#mvOk').onclick = toggleMove;
}
function startMove(e, m, d) {
  if (e.button || approved()) return;
  e.stopPropagation(); e.preventDefault();
  const v = S.gen.pick.view, k = v.w / view.querySelector('svg').getBoundingClientRect().width, x0 = e.clientX, y0 = e.clientY;
  let dx = 0, dy = 0; d.setPointerCapture(e.pointerId); d.classList.add('drag');
  d.onpointermove = ev => {
    dx = ev.clientX - x0; dy = ev.clientY - y0;
    if (m.kind === 'module') { dx = Math.max(dx, -m.base[0] / k); dy = Math.max(dy, m.base[1] / k); }      // не левее и не выше автоматического
    d.style.transform = `translate(${dx}px,${dy}px)`;
  };
  d.onpointerup = () => {
    d.onpointermove = d.onpointerup = null; d.classList.remove('drag');
    if (Math.abs(dx) + Math.abs(dy) < 3) { d.style.transform = ''; return; }
    const r = x => Math.round(x * 2) / 2, to = [r(m.base[0] + dx * k), r(m.base[1] - dy * k)];
    (D().shifts ||= {})[m.id] = to; touch(false, `Сдвинуто: ${m.title}`);
  };
}

/* ---------- шаг «Помещение» ---------- */
const ROOM = () => ({l: 8, b: 5, h: 2.7, doors: [{wall: 'S', at: 0.5, width: 0.9}], inlet: {wall: 'W', at: 1.6, width: 0.6}, obstacles: [], items: {}});
const RN = (path, v, u = 'м') => `<input inputmode="decimal" class="ci" style="width:58px" data-rm="${path}" value="${plain(v, 2)}" aria-label="${path}">${u ? `<span class="un">${u}</span>` : ''}`;
P.room = () => {
  const r = D().room, g = S.gen, plan = r && g.state === 'ok' ? g.room : null, off = approved() ? ' disabled' : '';
  const head = `<div class="ph"><div><h1>Помещение ИТП</h1><p>Размеры, двери и ввод задаёте вы — программа расставляет оборудование схемы внутри и проверяет проходы (СП 510.1325800.2022, табл. Е.2). Оборудование на плане можно двигать мышью.</p></div>
    ${r ? `<button class="btn" data-rmauto${off}${Object.values(r.items || {}).some(x => x.x != null) ? '' : ' disabled'}>Расставить автоматически</button><button class="btn" data-rmdel${off}>Убрать помещение</button>` : ''}</div>`;
  if (!r) return `${head}<section class="card"><div class="cb"><p style="margin:4px 0 12px">Помещение ещё не задано. Без него в комплекте не будет плана, а в задании АР/КР — размеров и проходов.</p>
    <button class="btn pri" data-rmnew${off}>Задать помещение…</button></div></section>`;
  const wallSel = (path, v) => `<select class="ci" data-rs="${path}">${opt2(Object.entries(PIPE_SIDE), v)}</select>`;
  const op = (path, o, name, del) => `<tr><td>${name}</td><td>${wallSel(path + '.wall', o.wall)}</td><td class="r">${RN(path + '.at', o.at)}</td><td class="r">${RN(path + '.width', o.width)}</td><td>${del}</td></tr>`;
  const bad = plan?.problems || [];
  return `${head}<div class="rgrid room"><div>
    <section class="card"><h2>Размеры в свету</h2><div class="cb rmd">
      <label>Длина ${RN('l', r.l)}</label><label>Ширина ${RN('b', r.b)}</label><label>Высота ${RN('h', r.h)}</label></div></section>
    <section class="card"><h2>Двери и ввод <small>отступ — от левого или нижнего угла стены</small></h2><div class="tw"><table class="itab"><thead><tr><th></th><th>Стена</th><th class="r">Отступ</th><th class="r">Ширина</th><th></th></tr></thead><tbody>
      ${r.doors.map((o, i) => op(`doors.${i}`, o, `Дверь ${i + 1}`, `<button class="link" data-rmx="doors.${i}"${off}>Удалить</button>`)).join('')}${op('inlet', r.inlet, 'Ввод Т1, Т2', '')}</tbody></table></div>
      <div class="bar"><button class="btn sm" data-rmadd="door"${off}>Добавить дверь</button></div></section>
    <section class="card"><h2>Препятствия <small>колонны, приямок; от левого нижнего угла</small></h2>${r.obstacles.length ? `<div class="tw"><table class="itab"><thead><tr><th>Название</th><th class="r">X</th><th class="r">Y</th><th class="r">По X</th><th class="r">По Y</th><th></th></tr></thead><tbody>
      ${r.obstacles.map((o, i) => `<tr><td><input class="ci w" style="width:110px" data-rt="obstacles.${i}.name" value="${esc(o.name)}"></td>${['x', 'y', 'l', 'b'].map(k => `<td class="r">${RN(`obstacles.${i}.${k}`, o[k], '')}</td>`).join('')}<td><button class="link" data-rmx="obstacles.${i}"${off}>Удалить</button></td></tr>`).join('')}</tbody></table></div>` : ''}
      <div class="bar"><button class="btn sm" data-rmadd="col"${off}>Колонна</button><button class="btn sm" data-rmadd="pit"${off}>Приямок</button></div></section></div>
   <div><section class="card"><div class="bar"><b style="font-weight:600">План</b><span class="pill ${!plan ? '' : plan.ok ? 'p-ok' : 'p-none'}">${!plan ? 'строится…' : plan.ok ? 'проходы соблюдены' : `нарушений: ${bad.length}`}</span><span style="flex:1"></span><label class="sub"><input type="checkbox" id="rmPipes"${S.roomPipes === false ? '' : ' checked'}> трубы</label><span class="sub">двойной щелчок по предмету — повернуть</span></div>
      <div class="rplan" id="rplan">${plan ? roomSvg(plan) : ''}</div>
      ${bad.map(p => `<div class="chk"><span class="lvl e">Нарушение</span><div>${esc(p.text)}</div><span></span></div>`).join('')}</section>
    <section class="card"><h2>Оборудование <small>габариты до подбора — допущение, впишите паспортные</small></h2><div class="tw"><table class="itab" style="min-width:560px"><thead><tr><th class="r">№</th><th>Наименование</th><th class="r">Поз.</th><th class="r">Длина</th><th class="r">Глубина</th><th class="r">Высота</th><th>Источник</th><th></th></tr></thead><tbody>
      ${(plan?.items || []).map((x, i) => `<tr><td class="r">${i + 1}</td><td>${esc(x.name)}</td><td class="r">${esc(x.pos || '—')}</td>${['l', 'b', 'h'].map(k => `<td class="r"><input inputmode="decimal" class="ci" style="width:52px" data-ri="${esc(x.key)}|${k}" value="${plain(x[k], 2)}"${off}></td>`).join('')}<td>${x.src === 'in' ? '<span class="muted">ввод</span>' : chip(x.src)}</td><td>${x.manual ? `<button class="link" data-rif="${esc(x.key)}"${off}>Автоместо</button>` : ''}</td></tr>`).join('')}</tbody></table></div></section></div></div>`;
};
/** Трассы труб на плане: цвета — как на схеме. */
function roomPipes(Y) {
  return `<g class="rpipes">${(S.gen.pipes?.rows || []).filter(p => p.route.length > 1).map(p => `<polyline points="${p.route.map(([x, y]) => `${x},${Y(y)}`).join(' ')}" stroke="${pipeColor(p.code) || '#666'}"><title>${esc(`${p.code} DN ${p.dn ?? '—'}: ${p.from} → ${p.to}, ${plain(p.plan, 1)} м`)}</title></polyline>`).join('')}</g>`;
}
/** План в метрах: Y вверх, предметы — перетаскиваемые группы. */
function roomSvg(pl) {
  const r = pl.room, m = 1.25, W = r.l + 2 * m, H = r.b + 2 * m, Y = y => r.b - y, bad = new Set(pl.problems.flatMap(p => [p.a, p.b]));
  const wall = o => ({S: [o.at, 0, o.at + o.width, 0], N: [o.at, r.b, o.at + o.width, r.b], W: [0, o.at, 0, o.at + o.width], E: [r.l, o.at, r.l, o.at + o.width]}[o.wall]);
  const door = o => { const [x0, y0, x1, y1] = wall(o), w = o.width, v = {S: [0, -w], N: [0, w], W: [-w, 0], E: [w, 0]}[o.wall], sw = {S: 0, N: 1, W: 1, E: 0}[o.wall];
    return `<line x1="${x0}" y1="${Y(y0)}" x2="${x1}" y2="${Y(y1)}" class="rgap"/><path d="M${x0} ${Y(y0)}L${x0 + v[0]} ${Y(y0 + v[1])}A${w} ${w} 0 0 ${sw} ${x1} ${Y(y1)}" class="rdoor"/>`; };
  const dim = `<text x="${r.l / 2}" y="${r.b + 1.08}" class="rdim">${plain(r.l, 2)} м</text><text transform="translate(${-1.0} ${r.b / 2}) rotate(-90)" class="rdim">${plain(r.b, 2)} м</text>`;
  const inl = (() => { const o = r.inlet, [x0, y0, x1, y1] = wall(o), v = {S: [0, -1], N: [0, 1], W: [-1, 0], E: [1, 0]}[o.wall];
    return [0.25, 0.75].map((t, i) => { const x = x0 + (x1 - x0) * t, y = y0 + (y1 - y0) * t; return `<line x1="${x + v[0] * .55}" y1="${Y(y + v[1] * .55)}" x2="${x - v[0] * .12}" y2="${Y(y - v[1] * .12)}" class="rin${i}"/><text x="${x + v[0] * .75}" y="${Y(y + v[1] * .75) + .08}" class="rlab">Т${i + 1}</text>`; }).join(''); })();
  const obs = r.obstacles.map(o => `<g class="robs"><rect x="${o.x}" y="${Y(o.y + o.b)}" width="${o.l}" height="${o.b}"/><path d="M${o.x} ${Y(o.y)}L${o.x + o.l} ${Y(o.y + o.b)}${o.pit ? `M${o.x} ${Y(o.y + o.b)}L${o.x + o.l} ${Y(o.y)}` : ''}"/><title>${esc(o.name)}</title></g>`).join('');
  const gaps = pl.problems.filter(p => p.b && p.have >= 0).map(p => { const c = k => { const i = pl.items.find(x => x.key === k); const w = i.rot ? i.b : i.l, h = i.rot ? i.l : i.b; return [i.x, i.y, i.x + w, i.y + h]; }, a = c(p.a), b = c(p.b);
    const mid = (a0, a1, b0, b1) => a1 < b0 ? [a1, b0] : b1 < a0 ? [a0, b1] : [(Math.max(a0, b0) + Math.min(a1, b1)) / 2, (Math.max(a0, b0) + Math.min(a1, b1)) / 2], [x0, x1] = mid(a[0], a[2], b[0], b[2]), [y0, y1] = mid(a[1], a[3], b[1], b[3]);
    return `<line x1="${x0}" y1="${Y(y0)}" x2="${x1}" y2="${Y(y1)}" class="rbad"/><text x="${(x0 + x1) / 2}" y="${Y((y0 + y1) / 2) - .07}" class="rbadt">${plain(p.have, 2)}</text>`; }).join('');
  const items = pl.items.map((i, n) => i.x == null ? '' : (() => { const w = i.rot ? i.b : i.l, h = i.rot ? i.l : i.b;
    return `<g class="rit k-${i.kind}${bad.has(i.key) ? ' bad' : ''}${i.manual ? ' man' : ''}" data-rk="${esc(i.key)}" transform="translate(${i.x} ${Y(i.y + h)})"><rect width="${w}" height="${h}" rx=".03"/>${i.kind === 'tank' ? `<circle cx="${w / 2}" cy="${h / 2}" r="${w / 2}"/>` : ''}<text x="${w / 2}" y="${h / 2 + .09}">${n + 1}</text><title>${n + 1}. ${esc(i.name)} — ${plain(i.l, 2)}×${plain(i.b, 2)} м</title></g>`; })()).join('');
  return `<svg viewBox="${-m} ${-m} ${W} ${H}" class="rsvg" role="img" aria-label="План помещения ИТП"><rect x="-.2" y="-.2" width="${r.l + .4}" height="${r.b + .4}" class="rwall"/><rect width="${r.l}" height="${r.b}" class="rfloor"/>${pl.doors.map(z => `<rect x="${z[0]}" y="${Y(z[3])}" width="${z[2] - z[0]}" height="${z[3] - z[1]}" class="rzone"/>`).join('')}${r.doors.map(door).join('')}${inl}${obs}${items}${S.roomPipes === false ? '' : roomPipes(Y)}${gaps}${dim}</svg>`;
}
/** Перед ручной правкой остальные предметы закрепляются там, где стоят: иначе автоматика переставит их заново. */
function pinRoom() { for (const x of S.gen.room?.items || []) if (x.x != null) Object.assign(roomItem(x.key), {x: x.x, y: x.y, rot: x.rot}); }
function roomItem(key) { const r = D().room; return ((r.items ||= {})[key] ||= {}); }
function bindRoom(pg) {
  const rp = $('#rmPipes'); if (rp) rp.onchange = () => { S.roomPipes = rp.checked; renderPage(); };
  const nm = $('[data-rmnew]'); if (nm) nm.onclick = () => { D().room = ROOM(); touch(true, 'Задано помещение ИТП'); };
  const dl = $('[data-rmdel]'); if (dl) dl.onclick = () => { D().room = null; touch(true, 'Помещение ИТП убрано'); };
  const au = $('[data-rmauto]'); if (au) au.onclick = () => { for (const k of Object.keys(D().room.items)) { const i = D().room.items[k]; delete i.x; delete i.y; delete i.rot; if (!Object.keys(i).length) delete D().room.items[k]; } touch(true, 'Расстановка — автоматически'); };
  const set = (path, v) => setPathOn(D().room, path, v);
  pg.querySelectorAll('[data-rm]').forEach(e => { e.onchange = () => { const v = parseQty(e.value, 'м'), p = e.dataset.rm, pos = !/\.(at|x|y)$/.test(p); if (v === null || v < 0 || (pos && !v) || v > 100) { bad(e); return; } set(p, +v.toFixed(3)); touch(true); }; });
  pg.querySelectorAll('[data-rs],[data-rt]').forEach(e => { e.onchange = () => { set(e.dataset.rs || e.dataset.rt, e.value); touch(true); }; });
  pg.querySelectorAll('[data-rmx]').forEach(e => { e.onclick = () => { const [k, i] = e.dataset.rmx.split('.'); D().room[k].splice(+i, 1); touch(true); }; });
  pg.querySelectorAll('[data-rmadd]').forEach(e => { e.onclick = () => { const r = D().room, k = e.dataset.rmadd;
    if (k === 'door') r.doors.push({wall: 'E', at: 0.5, width: 0.9});
    else if (k === 'pit') r.obstacles.push({name: 'Приямок', x: +(r.l - 0.7).toFixed(2), y: 0.2, l: 0.5, b: 0.5, pit: true});
    else r.obstacles.push({name: 'Колонна', x: +(r.l / 2).toFixed(2), y: +(r.b / 2).toFixed(2), l: 0.4, b: 0.4, pit: false});
    touch(true); }; });
  pg.querySelectorAll('[data-ri]').forEach(e => { e.onchange = () => { const [key, k] = e.dataset.ri.split('|'), v = parseQty(e.value, 'м'); if (v === null || v <= 0 || v > 20) { bad(e); return; } roomItem(key)[k] = +v.toFixed(3); touch(true, 'Габариты на плане'); }; });
  pg.querySelectorAll('[data-rif]').forEach(e => { e.onclick = () => { const i = D().room.items[e.dataset.rif]; if (i) { delete i.x; delete i.y; delete i.rot; } touch(true, 'Место предмета — автоматически'); }; });
  const svg = pg.querySelector('.rsvg'); if (!svg || approved()) return;
  const plan = S.gen.room, r = plan.room;
  svg.querySelectorAll('[data-rk]').forEach(g => {
    const it = plan.items.find(x => x.key === g.dataset.rk), w = it.rot ? it.b : it.l, h = it.rot ? it.l : it.b;
    g.ondblclick = () => { const cx = it.x + w / 2, cy = it.y + h / 2; pinRoom(); const i = roomItem(it.key); i.rot = !it.rot; i.x = +(cx - h / 2).toFixed(2); i.y = +(cy - w / 2).toFixed(2); touch(false, `Повёрнуто на плане: ${it.name}`); };
    g.onpointerdown = e => {
      if (e.button) return; e.preventDefault(); g.setPointerCapture(e.pointerId);
      const k = 1 / svg.getScreenCTM().a, x0 = e.clientX, y0 = e.clientY; let x = it.x, y = it.y, mv = false;
      g.onpointermove = ev => {
        const dx = (ev.clientX - x0) * k, dy = -(ev.clientY - y0) * k; if (!mv && Math.hypot(dx, dy) < 0.04) return; mv = true;
        x = Math.min(r.l - w, Math.max(0, Math.round((it.x + dx) * 20) / 20)); y = Math.min(r.b - h, Math.max(0, Math.round((it.y + dy) * 20) / 20));
        g.setAttribute('transform', `translate(${x} ${r.b - y - h})`); g.classList.add('drag');
      };
      g.onpointerup = () => { g.onpointermove = g.onpointerup = null; g.classList.remove('drag'); if (!mv) return; pinRoom(); Object.assign(roomItem(it.key), {x: +x.toFixed(3), y: +y.toFixed(3), rot: it.rot}); touch(false, `Сдвинуто на плане: ${it.name}`); };
    };
  });
}

/* ---------- экспорт: листы комплекта, изменения, задания ---------- */
const TASK = [['eom', 'ЭОМ', 'электроприёмники, мощности, режимы'], ['ak', 'АК', 'точки контроля и управления, сигналы, уставки'], ['vk', 'ВК', 'холодная вода, ГВС, водоотведение'], ['ar', 'АР, КР', 'помещение, габариты, массы, нагрузки']];
function docs10() {
  const d = D(), g = S.gen, off = approved() ? ' disabled' : '', al = d.sheet.album !== false;
  const pages = al && g.pages?.length ? g.pages.map((p, i) => `<button class="pgc" data-pg="${i}"><b>${i + 1}</b><span>${esc(p.title)}</span><i>${esc(p.format)}</i></button>`).join('') : '';
  const base = (d.versions || []).slice().sort((a, b) => b.ver - a.ver).find(v => v.ver < d.ver), rv = d.revisions || [];
  const revs = rv.map((r, i) => `<div class="chk"><span class="lvl n">Изм. ${r.no}</span><div><b style="font-weight:500">${esc(r.text || 'Без текста')}</b><p>${esc([r.doc && `№ док. ${r.doc}`, r.date, `участков схемы: ${new Set(r.keys).size}`, r.base && `к версии ${r.base}`].filter(Boolean).join(' · '))}</p></div>
    <div class="rva">${i === rv.length - 1 ? `<button class="link" data-rved${off}>Изменить</button><button class="link" data-rvdel${off}>Удалить</button>` : ''}</div></div>`).join('');
  return `<div class="grid2" style="margin-bottom:16px"><section class="card"><h2>Листы в DXF</h2><div class="cb">
      <label class="chkl"><input type="checkbox" id="albOn"${al ? ' checked' : ''}${off}> Комплект: общие данные, схема, спецификация по ГОСТ 21.110${d.room ? ', план ИТП' : ''}</label>
      ${al ? `<div class="pgs">${pages || '<span class="sub">Листы появятся после сборки схемы.</span>'}</div><p class="note">Все листы — в одном файле: в модели рядом и отдельными вкладками для печати. Щелчок — посмотреть лист.${d.room ? '' : ' План ИТП добавится, когда задано <a class="lnk" data-go="room">помещение</a>.'}</p>` : '<p class="note">В DXF — только схема, лист 1 из 1.</p>'}</div></section>
    ${base || rv.length ? `<section class="card"><h2>Изменения после выпуска</h2>${revs}
      <div class="bar">${base ? `<button class="btn" data-rvnew${off}>Оформить изменение ${rv.length ? Math.max(...rv.map(r => r.no)) + 1 : 1} к версии ${base.ver}…</button>` : ''}</div></section>` : ''}</div>
  ${S.taskRes ? `<div class="banner o"><b>Задания записаны</b><span>${esc(S.taskRes.folder)}</span>${TAURI ? '<button class="btn sm" data-tkrev>Открыть папку</button>' : ''}</div>` : ''}`;
}
async function loadTaskDiff() {
  const t = D().tasks || {}, at = S.gen.at;
  if (S.gen.state !== 'ok' || !Object.keys(t).length || loadTaskDiff.at === at) return;
  loadTaskDiff.at = at;
  try { const r = await call('tasks_diff', {model: toModel(), issued: t}); if (S.gen.at === at) { S.taskDiff = r; if (S.step === 'docs') renderPage(); } } catch { /* схема не собралась — сравнивать нечего */ }
}
function noteTasks(r) {
  D().tasks = {...(D().tasks || {})};
  for (const [k, v] of Object.entries(r.issued)) D().tasks[k] = {no: v.no, at: Date.now(), rows: v.rows};
  D().log.push({t: Date.now(), r: S.role === 'gip' ? 'ГИП' : 'Инженер', w: 'Задания смежникам', a: '', b: Object.entries(r.issued).map(([k, v]) => `${TASK.find(x => x[0] === k)[1]} № ${v.no}`).join(', ')});
  S.taskDiff = null; loadTaskDiff.at = 0; S.dirty = true;
}
async function issueTasks(kinds) {
  let folder;
  if (TAURI) folder = await TAURI.dialog.open({directory: true, multiple: false, title: 'Папка для заданий смежникам', defaultPath: S.path ? S.path.replace(/[\\/][^\\/]*$/, '') : undefined});
  else folder = prompt('Папка для заданий', 'out');
  if (!folder) return;
  try {
    const r = await call('tasks_issue', {model: toModel(), kinds, folder, issued: D().tasks || {}});
    noteTasks(r); S.taskRes = r; toast(`Заданий выдано: ${r.files.length}`); render(); loadTaskDiff();
  } catch (e) { toast('Задания не сформированы: ' + e.message, 7000); }
}
async function editRevision(last) {
  const d = D(), cur = last ? d.revisions.at(-1) : null;
  const base = cur ? d.versions.find(v => v.ver === cur.base) : d.versions.slice().sort((a, b) => b.ver - a.ver).find(v => v.ver < d.ver);
  let ch = {keys: cur?.keys || [], texts: []};
  if (base) {
    toast('Сравниваю с утверждённой версией…', 30000);
    const saved = S.d; let old; S.d = fromFile(structuredClone(base.data)); S.d.revisions = []; try { old = toModel(); } finally { S.d = saved; }
    try { ch = await call('changes', {old, new: toModel()}); toast(`Изменённых участков: ${ch.keys.length}`); } catch (e) { toast('Версии не сравниваются: ' + e.message, 7000); if (!cur) return; }
  }
  const no = cur?.no || (d.revisions.length ? Math.max(...d.revisions.map(r => r.no)) + 1 : 1);
  const text = cur?.text || (ch.texts.length ? ch.texts.slice(0, 3).join('; ') + (ch.texts.length > 3 ? ` и ещё ${ch.texts.length - 3}` : '') : '');
  const b = modal(`<div class="mh"><h2>Изменение ${no}${base ? ` к версии ${base.ver}` : ''}</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><div class="cb">${`<div class="f"><label>№ документа (разрешения)</label><div class="vin"><input class="t" id="rvDoc" value="${esc(cur?.doc || '')}" placeholder="например, 15-26"></div><span></span></div>
      <div class="f"><label>Дата</label><div class="vin"><input class="t" id="rvDate" value="${esc(cur?.date || new Date().toLocaleDateString('ru-RU', {day: '2-digit', month: '2-digit', year: '2-digit'}))}"></div><span></span></div>`}
      <label class="pf2" style="margin-top:8px"><span>Содержание изменения</span><textarea id="rvText" rows="3">${esc(text)}</textarea></label></div>
      <h3 class="h3">Что обвести на схеме · ${ch.keys.length}</h3>${ch.keys.length ? `<div class="tdl">${ch.keys.map((k, i) => `<label class="chkl"><input type="checkbox" data-rk2="${esc(k)}"${!cur || cur.keys.includes(k) ? ' checked' : ''}> ${esc(ch.texts[i] || k)}</label>`).join('')}</div>` : '<p class="muted">Элементы схемы не изменились.</p>'}
      ${ch.texts.length > ch.keys.length ? `<p class="note">Исключено из схемы (облаком не показать): ${esc(ch.texts.slice(ch.keys.length).join('; '))}</p>` : ''}</div>
    <div class="mf"><span class="sub">Облака и строка «Изм.» — на листе схемы и в DXF.</span><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="rvSave">Сохранить</button></div>`, true);
  b.querySelector('#rvSave').onclick = () => {
    const r = {no, base: base?.ver || cur?.base || null, doc: b.querySelector('#rvDoc').value.trim(), date: b.querySelector('#rvDate').value.trim(), text: b.querySelector('#rvText').value.trim(), keys: [...b.querySelectorAll('[data-rk2]:checked')].map(x => x.dataset.rk2)};
    if (cur) d.revisions[d.revisions.length - 1] = r; else d.revisions.push(r);
    closeModal(); touch(true, `Изменение ${no}`);
  };
}
async function showSheet(i) {
  try { const r = await call('page', {n: i}); const b = modal(`<div class="mh"><h2>Лист ${i + 1}. ${esc(r.title)}</h2><button class="x" data-mx aria-label="Закрыть">×</button></div><div class="mb shp">${r.svg}</div>`, true); const s = b.querySelector('svg'); s.removeAttribute('height'); s.removeAttribute('width'); s.style.width = '100%'; }
  catch (e) { toast('Лист не показан: ' + e.message, 6000); }
}

/* ---------- проект из другой версии программы ---------- */
/** Расчётные значения элементов — чтобы после обновления программы показать, что в расчёте стало другим. */
function calcSnapshot() {
  if (S.gen.state !== 'ok' || !S.gen.pick) return D().calcSnap || null;
  const el = {};
  for (const e of S.gen.pick.elements) if (e.key && !(e.key in el)) { const v = {}; for (const p of e.params) if (WATCH[p.name]) v[WATCH[p.name]] = p.value; for (const g of e.calc?.groups || []) for (const r of g.rows) if (r.name === 'Площадь F (оценка)') v['F, оценка'] = r.value; if (Object.keys(v).length) el[e.key] = v; }
  return {app: S.appVersion || '', el};
}
function afterGen() {
  loadTaskDiff();
  const o = S.opened; if (!o) return;
  S.opened = null;
  if (o.ver === S.appVersion || (!o.changes.length && !o.snap)) return;
  const now = calcSnapshot().el, rows = [];
  if (o.snap?.el) for (const [k, v] of Object.entries(now)) for (const [n, x] of Object.entries(v)) { const was = o.snap.el[k]?.[n]; if (was !== undefined && was !== x) rows.push([`${k} · ${n}`, was, x]); }
  if (!rows.length && !o.changes.length) return;
  modal(`<div class="mh"><h2>Проект сохранён в версии ${esc(o.ver || 'до 0.5')}, сейчас ${esc(S.appVersion || '')}</h2><button class="x" data-mx aria-label="Закрыть">×</button></div><div class="mb">
    ${o.changes.map(c => `<h3 class="h3">Что изменилось в расчёте · ${esc(c.version)}</h3><ul class="srl">${c.items.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`).join('')}
    <h3 class="h3">Значения этого проекта</h3>${rows.length ? `<table class="itab"><thead><tr><th>Элемент</th><th>Было</th><th>Стало</th></tr></thead><tbody>${rows.slice(0, 80).map(([a, b, c]) => `<tr><td>${esc(a)}</td><td class="muted">${esc(b)}</td><td><b>${esc(c)}</b></td></tr>`).join('')}</tbody></table>` : `<p class="muted">${o.snap ? 'Расчётные значения не изменились.' : 'В файле нет прежних расчётных значений — их программа записывает с версии 0.10. При следующем обновлении сравнение будет.'}</p>`}</div>
    <div class="mf"><span class="sub">Файл не изменён, пока вы его не сохраните.</span><span style="flex:1"></span><button class="btn pri" data-mx>Понятно</button></div>`, true);
}

/* ---------- обновление программы ---------- */
const REL_API = 'https://api.github.com/repos/svvolkov92-create/ITPGenerator/releases/latest';
const verN = v => String(v || '').split('.').map(Number).reduce((a, x) => a * 1000 + (x || 0), 0);
async function updCheck(manual) {
  let rel;
  try { const r = await fetch(REL_API, {headers: {Accept: 'application/vnd.github+json'}}); if (!r.ok) throw new Error(`ответ ${r.status}`); rel = await r.json(); }
  catch (e) { if (manual) toast(`Не удалось проверить обновление: нет связи с GitHub (${e.message})`, 6000); return; }
  const ver = String(rel.tag_name || '').replace(/^v/, ''), has = (rel.assets || []).some(a => a.name === `ITP-Konstruktor-${ver}-setup.exe`);
  S.upd = has && /^\d+\.\d+\.\d+$/.test(ver) && verN(ver) > verN(S.appVersion) ? {ver, notes: String(rel.body || '')} : null;
  const c = $('#hUpd'); c.hidden = !S.upd; if (S.upd) c.textContent = `Обновление ${S.upd.ver}`;
  if (manual) { if (S.upd) updShow(); else toast(`Установлена последняя версия — ${S.appVersion}`); }
}
$('#hUpd').onclick = () => updShow();
function updShow() {
  const u = S.upd; if (!u) return;
  const notes = u.notes.split('\n').map(l => l.trim()).filter(Boolean).slice(0, 40).map(l => /^#+ /.test(l) ? `<h3 class="h3">${esc(l.replace(/^#+ /, ''))}</h3>` : `<p style="margin:3px 0">${esc(l.replace(/\*\*|`/g, '').replace(/^[-*] /, '— '))}</p>`).join('');
  const b = modal(`<div class="mh"><h2>Версия ${esc(u.ver)} <span class="sub">установлена ${esc(S.appVersion || '')}</span></h2><button class="x" data-mx aria-label="Закрыть">×</button></div><div class="mb">${notes}</div>
    <div class="mf"><label class="chkl"><input type="checkbox" id="uAuto"${UI.noUpd ? '' : ' checked'}> Проверять при запуске</label><span class="sub" id="uSt"></span><span style="flex:1"></span><button class="btn" data-mx>Позже</button><button class="btn pri" id="uGo"${TAURI ? '' : ' disabled title="Работает в установленной программе"'}>Скачать и установить</button></div>`, true);
  b.querySelector('#uAuto').onchange = e => setUi({noUpd: !e.target.checked});
  b.querySelector('#uGo').onclick = async () => {
    if (S.dirty && !await saveProject(false)) return;
    const st = b.querySelector('#uSt'), go = b.querySelector('#uGo'); go.disabled = true; st.textContent = 'Загружаю установщик, около 40 МБ…';
    try { await call('update_get', {version: u.ver}); st.textContent = 'Запускаю установщик, программа закроется…'; await call('update_run', {version: u.ver}); S.dirty = false; setTimeout(() => TAURI.core.invoke('quit'), 800); }
    catch (e) { st.textContent = ''; go.disabled = false; toast(e.message, 8000); }
  };
}

function bindPage10(pg) {
  const q = s => pg.querySelector(s);
  if (S.step === 'room') bindRoom(pg);
  if (S.step === 'pipes') bindPipes(pg);
  if (q('#pzId')) q('#pzId').onchange = e => { S.pzId = e.target.value; renderPage(); };
  pg.querySelectorAll('[data-pzr]').forEach(b => { b.onclick = () => { S.pzReg = b.dataset.pzr; renderPage(); }; });
  pg.querySelectorAll('[data-cavz]').forEach(e => { e.onchange = () => { const s = e.value.trim(), v = s ? parseQty(s) : null; if (s && (v === null || v <= 0 || v > 1)) { bad(e); return; } setEquipment(rowByKey(e.dataset.cavz)?.keys || [e.dataset.cavz], 'Z', s ? plain(v, 2) : ''); touch(true, `Коэффициент z: ${e.dataset.cavz}`); }; });
  if (q('#metDn')) q('#metDn').onchange = e => { S.metDn = +e.target.value; renderPage(); };
  pg.querySelectorAll('[data-met]').forEach(e => { e.onchange = () => {
    const v = parseQty(e.value, 'м³/ч'); if (v === null || v <= 0) { bad(e); return; }
    const dn = +q('#metDn').value, a = anl().meter.meters.find(x => x.dn === dn), L = (D().meters ||= []); let m = L.find(x => x.dn === dn);
    const n = {dn, gmin: m?.gmin ?? a.gmin, gmax: m?.gmax ?? a.gmax, name: m?.name || '', [e.dataset.met]: v};
    if (n.gmin >= n.gmax) { toast('Gmin должен быть меньше Gmax'); e.value = e._orig ?? ''; return; }
    if (m) Object.assign(m, n); else L.push(n);
    S.metDn = dn; touch(true, `Диапазон расходомера DN ${dn}`);
  }; });
  pg.querySelectorAll('[data-metset]').forEach(b => { b.onclick = () => { const dn = b.dataset.metset; for (const k of ['INLET.fe1', 'INLET.fe2']) setEquipment([k], 'DN', dn); S.metDn = null; touch(true, `Расходомеры узла учёта: DN ${dn}`); }; });
  pg.querySelectorAll('[data-metclr]').forEach(b => { b.onclick = () => { D().meters = D().meters.filter(m => m.dn !== +b.dataset.metclr); touch(true, `Диапазон DN ${b.dataset.metclr} — допущение`); }; });
  if (q('#albOn')) q('#albOn').onchange = e => { D().sheet.album = e.target.checked; touch(true); };
  pg.querySelectorAll('[data-pg]').forEach(b => { b.onclick = () => showSheet(+b.dataset.pg); });
  if (q('[data-rvnew]')) q('[data-rvnew]').onclick = () => editRevision(false);
  if (q('[data-rved]')) q('[data-rved]').onclick = () => editRevision(true);
  if (q('[data-rvdel]')) q('[data-rvdel]').onclick = () => { const r = D().revisions.pop(); touch(true, `Изменение ${r.no} удалено`); };
  pg.querySelectorAll('[data-tk1]').forEach(b => { b.onclick = () => issueTasks([b.dataset.tk1]); });
  pg.querySelectorAll('[data-rel]').forEach(b => { b.onchange = () => { relSel()[b.dataset.rel] = b.checked; renderPage(); }; });
  pg.querySelectorAll('[data-exp1]').forEach(b => { b.onclick = doExport; });
  pg.querySelectorAll('[data-ol1]').forEach(b => { b.onclick = doQuestionnaires; });
  pg.querySelectorAll('.dn').forEach(x => { x.ontoggle = () => { S.doneOpen = x.open; }; });
  if (q('[data-sheet]')) q('[data-sheet]').onclick = () => { S.modeBy.scheme = 'scheme'; go('scheme'); };
  if (q('[data-tkrev]')) q('[data-tkrev]').onclick = () => TAURI.opener.revealItemInDir(S.taskRes.files[0]).catch(e => toast(String(e)));
}

/* ---------- настройки: этот проект, мастерская (новые проекты), программа ---------- */
const WS = {cfg: {}, sheet: {}, release: {}, pick: {}};      // мастерская: только отличия от заводских значений
let ABOUT = null;
const ON_OFF = {report: true, protocols: true, questionnaires: true, project: true, dir: '', pump: ''};
const cfgItem = (k, lim) => { const [, n, u, h] = CFG_FIELDS.find(x => x[0] === k); return {g: 'cfg', k, n, u, h, t: 'n', lim}; };
const PN_LIST = {16: '16 бар', 25: '25 бар', 40: '40 бар'};
const ACCENTS = {'': ['Оранжевый', '#e8731a'], blue: ['Синий', '#2f6fb5'], green: ['Зелёный', '#2f7d4f'], graphite: ['Графит', '#55524c']};
const ZOOMS = [0.7, 0.8, 0.9, 1, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6];
const THEMES = {'': 'Как в Windows', light: 'Светлая', dark: 'Тёмная'};
const lineItem = k => ({g: 'sheet', k, n: LINE_STYLES[k][0], t: LINE_STYLES[k][1], h: {signals: 'ГОСТ 21.408-2013, п. 5.3.6', reducers: 'В спецификации они есть всегда'}[k] || ''});
const SETTINGS = [
  ['Оформление схемы', [['', [
    {g: 'sheet', k: 'rows', n: 'Раскладка', t: {auto: ROWS.auto, compact: ROWS.compact, 1: ROWS[1], 2: ROWS[2]}, order: ['auto', 'compact', '1', '2']},
    {g: 'sheet', k: 'format', n: 'Формат листа', t: Object.fromEntries(FORMATS.map(f => [f, f])), h: 'Авто: сначала А3, А2, А1, А2×3'},
    lineItem('signals'), lineItem('crossings'), lineItem('reducers'),
    {g: 'sheet', k: 'album', n: 'Комплект листов в одном DXF', t: 'b', h: 'Общие данные, схема, спецификация, план'}]]]],
  ['Основная надпись', [['', [['org', 'Организация'], ['dev', 'Разработал'], ['chk', 'Проверил'], ['nk', 'Нормоконтроль'], ['gip', 'ГИП']].map(([k, n]) => ({g: 'sheet', k, n, t: 's'}))]]],
  ['Расчёт', [
    ['Теплообменники', [cfgItem('k'), cfgItem('z', [0, 100]), cfgItem('dpHx', [0, 500]), cfgItem('dmin'), cfgItem('portV'), cfgItem('tGvsRet')]],
    ['Клапаны и насосы', [cfgItem('dpValve'), cfgItem('auth', [0, 0.99]), cfgItem('cavZ', [0.01, 1]), cfgItem('pmarg', [0, 100]), cfgItem('fillH', [0.1, 5])]],
    ['Трубы и изоляция', [cfgItem('v'), cfgItem('dpItp', [0, 500]), cfgItem('ke', [0.001, 5]), cfgItem('pipeRes', [0, 100]), cfgItem('isoL', [0.001, 0.2]), cfgItem('isoK', [0.01, 1])]],
    ['Учёт и сверка', [cfgItem('metV'), cfgItem('metD', [1.01, 100000]), cfgItem('tol', [0, 100])]]]],
  ['Подбор', [['', [
    {g: 'pick', k: 'pump', n: 'Предпочтительный изготовитель насосов', t: {'': 'Без предпочтения', CNP: 'CNP', 'Ридан': 'Ридан'}, all: true, h: 'Его кнопка «Подобрать все» стоит первой'},
    {g: 'pick', k: 'pn', n: 'Номинальное давление арматуры', t: PN_LIST, h: 'Для арматуры без принятой марки'},
    {act: 'catalog', n: 'Каталог оборудования мастерской', b: 'Открыть каталог…'}]]]],
  ['Выпуск', [['', [
    {g: 'release', k: 'dir', n: 'Папка для комплектов', t: 'dir', all: true, h: 'Пусто: рядом с файлом проекта'},
    {g: 'release', k: 'report', n: 'Расчётная записка', t: 'b', all: true}, {g: 'release', k: 'protocols', n: 'Протоколы подбора', t: 'b', all: true},
    {g: 'release', k: 'questionnaires', n: 'Опросные листы', t: 'b', all: true}, {g: 'release', k: 'project', n: 'Файл проекта .itp', t: 'b', all: true}]]]],
  ['Темы и оформление', [['', [
    {ui: 'theme', n: 'Тема', w: 'тёмная светлая ночь'}, {ui: 'accent', n: 'Цвет акцента', w: 'цвет оранжевый синий зелёный'},
    {ui: 'zoom', n: 'Масштаб', t: Object.fromEntries(ZOOMS.map(z => [z, `${Math.round(z * 100)} %`])), order: ZOOMS.map(String), h: 'Ctrl + и Ctrl −'},
    {ui: 'compact', n: 'Компактные строки', t: 'b', h: 'Больше данных на экране'}]]]],
  ['О программе', [['', [{about: 1, n: 'О программе', w: 'версия обновление каталог библиотека папка'}]]]]];
const SET_ALL = SETTINGS.flatMap(([s, gs]) => gs.flatMap(([, L]) => L.map(x => ({...x, s, id: `${x.g || ''}.${x.k || x.ui || x.act || 'about'}`}))));
const setById = id => SET_ALL.find(x => x.id === id);
const SET_SYN = {насос: ['pick.pump', 'cfg.pmarg', 'cfg.fillH'], автоматик: ['sheet.signals'], гост: ['sheet.signals'], изоляц: ['cfg.isoL', 'cfg.isoK', 'cfg.pipeRes'], подпис: ['sheet.dev', 'sheet.chk', 'sheet.nk', 'sheet.gip'],
  лист: ['sheet.format', 'sheet.rows', 'sheet.album'], обновл: ['.about'], теплообмен: ['cfg.k', 'cfg.z', 'cfg.dpHx', 'cfg.dmin', 'cfg.portV'], комплект: ['release.dir', 'release.report', 'release.protocols', 'release.questionnaires', 'release.project']};
/** Заводское значение: то, с чем программа приходит после установки. */
const factory = x => x.g === 'cfg' ? CFG()[x.k] : x.g === 'sheet' ? EXAMPLE().sheet[x.k] : x.k === 'pn' ? '16' : ON_OFF[x.k];
const shop = x => WS[x.g][x.k] ?? factory(x);
const inProject = x => x.k === 'pn' ? D().equipmentDefaults.ITP_KRAN_SHAR?.PN ?? '16' : x.g === 'sheet' && LINE_STYLES[x.k] ? lineStyle(x.k) : D()[x.g][x.k];
const setVal = x => x.ui ? UI[x.ui] ?? '' : x.all ? shop(x) : inProject(x);
const setDiff = x => !!x.g && !x.all && String(inProject(x)) !== String(shop(x));
const setShow = (x, v) => x.t === 'b' ? (v ? 'да' : 'нет') : typeof x.t === 'object' ? x.t[v] ?? String(v) : v === '' ? 'пусто' : typeof v === 'number' ? `${plain(v)} ${x.u || ''}`.trim() : String(v);
function setProjectOn(d, x, v) {
  if (x.k === 'pn') for (const o of Object.values(d.equipmentDefaults)) o.PN = v;
  else d[x.g][x.k] = v;
}
/** Новый проект начинается со значений мастерской. */
function applyShop(d) { for (const x of SET_ALL) if (x.g && !x.all) setProjectOn(d, x, shop(x)); return d; }
async function setShop(x, v) {
  const was = WS[x.g][x.k];
  if (x.g === 'release') S.relSel = null;
  if (v === factory(x)) delete WS[x.g][x.k]; else WS[x.g][x.k] = v;
  try { await call('settings_put', {values: WS}); return true; }
  catch (e) { if (was === undefined) delete WS[x.g][x.k]; else WS[x.g][x.k] = was; toast('Настройка не сохранена: ' + e.message, 7000); return false; }
}
async function loadShop() {
  const r = await call('settings_get');
  for (const x of SET_ALL) { const v = x.g && r.values[x.g]?.[x.k]; if (v !== undefined && typeof v === typeof factory(x) && (typeof x.t !== 'object' || v in x.t)) WS[x.g][x.k] = v; }
  ABOUT = r.about;
  if (r.error) toast(`${r.error}. Взяты заводские значения.`, 9000);
}
const setw = {sec: SETTINGS[0][0], q: ''};
const setFind = q => {
  const t = normq(q), keys = Object.entries(SET_SYN).filter(([w]) => t.includes(w) || (t.length > 2 && w.startsWith(t))).flatMap(([, ids]) => ids);
  return SET_ALL.filter(x => keys.includes(x.id) || normq([x.n, x.h, x.w, x.s, ...(typeof x.t === 'object' ? Object.values(x.t) : [])].join(' ')).includes(t));
};
function setCtl(x, off) {
  if (x.act) return `<button class="btn sm" data-setact="${x.act}">${x.b}</button>`;
  const v = setVal(x), a = `id="set-${x.id}" data-set="${x.id}"${off}`;
  if (x.t === 'b') return `<input type="checkbox" ${a}${v ? ' checked' : ''}>`;
  if (x.t === 'n') return `<input class="inp n" inputmode="decimal" ${a} value="${plain(v)}"><span class="u">${x.u || ''}</span>`;
  if (typeof x.t === 'object') return `<select class="inp" ${a}>${(x.order || Object.keys(x.t)).map(k => `<option value="${esc(k)}"${k === String(v) ? ' selected' : ''}>${esc(x.t[k])}</option>`).join('')}</select>`;
  return `<input class="inp" ${a} value="${esc(v)}">${x.t === 'dir' && TAURI ? '<button class="btn sm" data-setact="dir">Выбрать…</button>' : ''}`;
}
function setRow(x) {
  if (x.about) return setAbout();
  if (x.ui === 'theme') return `<h4>Тема</h4><div class="thc">${Object.entries(THEMES).map(([k, n]) => `<button data-setui="theme:${k}" class="${(UI.theme || '') === k ? 'on' : ''}" aria-pressed="${(UI.theme || '') === k}"><span class="thp">${themePic(k)}</span>${n}</button>`).join('')}</div>`;
  if (x.ui === 'accent') return `<h4>Цвет акцента</h4><div class="acs">${Object.entries(ACCENTS).map(([k, [n, c]]) => `<button data-setui="accent:${k}" class="${(UI.accent || '') === k ? 'on' : ''}" aria-pressed="${(UI.accent || '') === k}"><i style="background:${c}"></i>${n}</button>`).join('')}</div><div class="sub">Кнопки и выбор. Расчётные значения остаются оранжевыми, цвета труб на схеме не меняются.</div>`;
  const own = x.ui || x.all || x.act, lock = !own && approved();
  const src = x.act ? '' : x.ui ? 'Только этот компьютер' : x.all ? 'Для всех проектов' : setDiff(x)
    ? `<b>Изменено в проекте</b>В мастерской: ${esc(setShow(x, shop(x)))}<br>${lock ? '' : `<button class="link" data-setback="${x.id}">Вернуть</button>`}<button class="link" data-setup="${x.id}">Принять для мастерской</button>` : 'Как в мастерской';
  return `<div class="setr"><label for="set-${x.id}">${esc(x.n)}${x.h ? `<small>${esc(x.h)}</small>` : ''}</label><div class="setv">${setCtl(x, lock ? ' disabled' : '')}</div><div class="sets">${src}</div></div>`;
}
const themePic = k => {
  const half = (bg, sf, ln, x) => `<g transform="translate(${x} 0)"><rect width="160" height="74" fill="${bg}"/><rect y="0" width="160" height="12" fill="${sf}"/><rect x="6" y="18" width="36" height="50" rx="3" fill="${sf}"/><rect x="48" y="18" width="106" height="50" rx="3" fill="${sf}"/><path d="M56 30h60M56 40h80M56 50h44" stroke="${ln}" stroke-width="3"/><rect x="10" y="23" width="28" height="7" rx="2" fill="var(--acc)"/></g>`;
  const L = ['#f3f3f1', '#fff', '#cfccc5'], K = ['#121211', '#262422', '#5a5650'];
  return `<svg viewBox="0 0 160 74" width="100%" height="100%" preserveAspectRatio="xMinYMin slice" aria-hidden="true">${half(...(k === 'dark' ? K : L), 0)}${k ? '' : `<svg x="80" width="80" height="74" viewBox="80 0 80 74">${half(...K, 0)}</svg>`}</svg>`;
};
function setAbout() {
  const a = ABOUT || {}, row = (n, v) => `<div class="setr" style="grid-template-columns:230px minmax(0,1fr)"><span class="muted">${n}</span><span>${v}</span></div>`;
  return `<div class="abt"><div class="logo" aria-hidden="true">ИТП</div><div><b>ИТП-Конструктор ${esc(S.appVersion || '')}</b><span class="sub">Принципиальная схема ИТП, расчёт и подбор оборудования. ООО ПМ «Тандем»</span></div></div>
    ${row('Условные обозначения', `библиотека ITP_UGO ${esc(S.libVersion || '—')}`)}${a.hx ? row('Встроенные каталоги', `теплообменники Ридан НН — ${a.hx}, насосы CNP и Ридан — ${a.pumps}, клапаны Ридан — ${a.valves} моделей`) : ''}
    ${row('Данные мастерской', `<code>${esc(a.folder || '—')}</code><small class="sub" style="display:block">Настройки, каталог и шаблоны. Папку можно скопировать на другой компьютер.</small>`)}
    ${row('Обновления', `<label class="chkl" style="margin:0"><input type="checkbox" id="setUpd"${UI.noUpd ? '' : ' checked'}> Проверять при запуске</label>`)}
    ${row('Страница выпусков', '<code>github.com/svvolkov92-create/ITPGenerator/releases</code>')}
    <div class="note">Расчёты предварительные: до ответа изготовителей и расчётного ядра. Каталоги даны по открытым материалам изготовителей.</div>
    <div style="display:flex;gap:8px;margin-top:14px"><button class="btn pri" data-setact="upd">Проверить обновление</button><button class="btn" data-setact="copy">Скопировать сведения</button></div>`;
}
function setBody() {
  if (setw.q.trim()) {
    const f = setFind(setw.q);
    return f.length ? `<h3>Найдено: ${f.length}</h3>` + SETTINGS.map(([s]) => { const L = f.filter(x => x.s === s); return L.length ? `<h4>${s}</h4>${L.map(setRow).join('')}` : ''; }).join('')
      : '<h3>Ничего не нашлось</h3><p class="muted">Попробуйте другое слово: «насос», «лист», «клапан», «подпись».</p>';
  }
  const [s, gs] = SETTINGS.find(x => x[0] === setw.sec);
  return (s === 'О программе' ? '' : `<h3>${s}</h3>`) + gs.map(([t, L]) => (t ? `<h4>${t}</h4>` : '') + L.map(x => setRow(setById(`${x.g || ''}.${x.k || x.ui || x.act || 'about'}`))).join('')).join('');
}
function openSettings(sec = '', q = '') {
  if (sec) setw.sec = sec;
  setw.q = q;
  const b = modal(`<div class="seth"><h2>Настройки</h2><input id="setQ" type="search" placeholder="Найти: насос, формат, изоляция" aria-label="Поиск настройки" value="${esc(q)}"><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="setg"><div class="setn" role="group" aria-label="Разделы настроек"></div><div class="setc"></div></div>`);
  b.classList.add('setw');
  const box = b.querySelector('.setc');
  const draw = (top = box.scrollTop) => {
    if (!b.contains(box)) return;
    const id = b.contains(document.activeElement) ? document.activeElement.id : '';
    b.querySelector('.setn').innerHTML = SETTINGS.map(([s]) => { const n = SET_ALL.filter(x => x.s === s && setDiff(x)).length; return `<button data-setsec="${s}" class="${!setw.q.trim() && s === setw.sec ? 'on' : ''}">${s}${n ? `<i title="Отличий от мастерской">${n}</i>` : ''}</button>`; }).join('');
    box.innerHTML = setBody(); box.scrollTop = top;
    if (id && id !== 'setQ') document.getElementById(id)?.focus({preventScroll: true});
  };
  // правка поля завершается нажатием другой кнопки: перерисовка до отпускания мыши съела бы это нажатие
  let down = false;
  b.onpointerdown = () => { down = true; addEventListener('pointerup', () => { down = false; }, {once: true}); };
  const redraw = () => { if (down) addEventListener('pointerup', () => setTimeout(draw), {once: true}); else draw(); };
  const put = async (x, v) => {
    if (x.ui) setUi({[x.ui]: x.ui === 'zoom' ? +v : v});
    else if (x.all) await setShop(x, v);
    else if (String(inProject(x)) !== String(v)) { setProjectOn(D(), x, v); touch(true, `Настройка: ${x.n}`); }
    redraw();
  };
  b.oninput = e => { if (e.target.id === 'setQ') { setw.q = e.target.value; draw(0); } };
  b.onchange = e => {
    if (e.target.id === 'setUpd') { setUi({noUpd: !e.target.checked}); return; }
    const x = setById(e.target.dataset.set); if (!x) return;
    if (x.t === 'b') { put(x, e.target.checked); return; }
    if (x.t !== 'n') { put(x, x.t === 's' || x.t === 'dir' ? e.target.value.trim() : e.target.value); return; }
    const v = parseQty(e.target.value, x.u), [lo, hi] = x.lim || [1e-9, 1e9];
    if (v === null || v < lo || v > hi) { toast(v === null ? `Не понял значение «${e.target.value}».` : `${x.n}: допустимо ${x.lim ? `от ${plain(lo)} до ${plain(hi)}` : 'только больше нуля'}.`, 5000); e.target.value = plain(setVal(x)); return; }
    put(x, v);
  };
  b.onclick = async e => {
    const t = e.target.closest('button'); if (!t) return;
    const d = t.dataset;
    if (d.setsec) { setw.sec = d.setsec; setw.q = b.querySelector('#setQ').value = ''; draw(0); }
    else if (d.setback) { const x = setById(d.setback); put(x, shop(x)); }
    else if (d.setup) { const x = setById(d.setup); if (await setShop(x, inProject(x))) toast(`Принято для мастерской: ${x.n}`); draw(); }
    else if (d.setui) { const [k, v] = d.setui.split(':'); put({ui: k}, v); }
    else if (d.setact === 'catalog') openCatalog();
    else if (d.setact === 'upd') updCheck(true);
    else if (d.setact === 'dir') { const f = await TAURI.dialog.open({directory: true, multiple: false, title: 'Папка для комплектов выпуска', defaultPath: shop(setById('release.dir')) || undefined}); if (f) put(setById('release.dir'), f); }
    else if (d.setact === 'copy') { try { await navigator.clipboard.writeText(`ИТП-Конструктор ${S.appVersion}, ITP_UGO ${S.libVersion}, ${navigator.userAgent}`); toast('Сведения скопированы'); } catch { toast('Не удалось скопировать'); } }
  };
  draw(0);
  if (!sec) b.querySelector('#setQ').focus();
}

async function boot() {
  S.hidden = (UI.hidden || []).filter(k => LAYERS.some(x => x[0] === k));
  drawLayers();
  resetHistory();
  go(location.hash.slice(1) || 'home');
  for (let i = 0; i < 40; i++) {   // первый запуск модуля схемы из установленной программы — несколько секунд
    try { const p = await call('ping'); S.libVersion = p.library; S.appVersion = p.version; break; } catch (e) { if (i === 39) { Object.assign(S.gen, {state: 'error', msg: 'Модуль схемы не запустился|' + e.message}); drawPane(); return; } await new Promise(r => setTimeout(r, 500)); }
  }
  try { await loadShop(); } catch (e) { toast('Настройки мастерской не загружены: ' + e.message, 6000); }
  runGen();
  if (TAURI && !UI.noUpd) setTimeout(() => updCheck(false), 5000);
}
boot();
}
