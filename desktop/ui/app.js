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
  sheet: {format: 'авто', rows: 'auto', org: 'ООО ПМ «Тандем»', dev: '', chk: '', nk: '', gip: ''},
  review: [],   // замечания ГИП: к полю или элементу схемы, статусы open / fixed / accepted
  log: []       // журнал правок версии
});
const ROWS = {auto: 'Авто по формату', 1: 'В один ряд', 2: 'В два ряда (ГВС снизу)'};
const FORMATS = ['авто', 'А3', 'А2', 'А1', 'А0', 'А3×3', 'А3×4', 'А2×3', 'А2×4', 'А1×3'];
/* у каждого шага свой режим окна по умолчанию; выбор инженера запоминается для шага */
const MODE_DEF = {object: 'split', circuits: 'split', gvs: 'split', check: 'data', scheme: 'split', calc: 'split', pick: 'split', docs: 'data'};

const S = {
  d: EXAMPLE(), step: 'object', role: 'eng', regime: 'P1', path: null, dirty: false, editDec: null,
  mode: 'split', modeBy: {}, zoom: 1, circuit: null, specTab: 'spec', specFilter: 'all',
  gen: {state: 'start', svg: '', msg: '', ms: 0, at: 0, checks: [], checksOk: true, spec: [], template: '', warnings: [], questionnaires: 0},
  exportRes: null, olRes: null, pickFilter: 'all', pickOpen: null, statusMap: false, modOn: null, flash: null, cmp: null,
  undo: [], redo: [], cur: null, prevGen: null, fi: {}
};
const D = () => S.d;
const approved = () => D().status === 'ok';

const STEPS = [['g', 'Исходные данные'], ['object', 'Объект и ТУ'], ['circuits', 'Контуры'], ['gvs', 'ГВС и ХВС'], ['check', 'Проверки'],
  ['g', 'Решения и расчёт'], ['scheme', 'Схема'], ['calc', 'Расчёт'], ['pick', 'Подбор'], ['g', 'Выпуск'], ['docs', 'Экспорт']];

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
    scheme: {template: templateId(), sheet_format: d.sheet.format === 'авто' ? 'auto' : d.sheet.format, rows: d.sheet.rows || 'auto'},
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
    const prev = S.prevGen;
    S.prevGen = {pick: r.pick, spec: r.spec};
    if (prev?.pick) showChanges(diffGen(prev, S.prevGen), r.ms);
    Object.assign(S.gen, {state: 'ok', summary: r.summary, svg: r.svg, msg: '', ms: r.ms, at: Date.now(), checks: r.checks, checksOk: r.checks_ok,
      spec: r.spec, template: r.template, rows: r.rows, warnings: r.warnings, counts: r.counts, pick: r.pick, format: r.format, questionnaires: r.questionnaires, calcWarnings: r.calc_warnings || []});
  } catch (e) {
    Object.assign(S.gen, {state: 'error', msg: (e.kind === 'layout' ? 'Схема не укладывается в шаблон|' : e.kind === 'model' ? 'Не хватает данных для схемы|' : 'Ошибка модуля схемы|') + e.message});
  }
  genBusy = false;
  drawPane();
  renderChrome();
  const typing = $('#page').contains(document.activeElement) && document.activeElement.matches('input,select,textarea');
  if (!typing && S.step !== 'calc') renderPage();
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
  const list = [], pk = S.gen.pick;
  const c = D().circuits.find(x => x.id === S.circuit);
  if (c && ['circuits', 'calc'].includes(S.step) && pk) {
    const els = pk.elements.filter(e => e.module === c.id);
    if (els.length) list.push({rect: SchemeView.boxOf(els), cls: 'pk-mod', label: `${c.id} · ${c.name}`});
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
  SchemeView.overlays(view, list);
}
view.addEventListener('click', e => { const p = e.target.closest('.pk-pin'); if (p) { S.hlRv = p.dataset.rv; go('check'); } });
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
  drawMods();
  const sc = k => g.spec.filter(r => r.status === k).length;
  $('#pFoot').innerHTML = g.state === 'ok' && S.statusMap
    ? `<span class="pill p-ok">подобрано ${sc('ok')}</span><span class="pill p-pre">предварительно ${sc('pre')}</span><span class="pill p-none">нет данных ${sc('none')}</span><a data-go="pick">Подбор</a>`
    : g.state === 'ok'
    ? `<span>Шаблон <b style="color:var(--ink)">${esc(g.template)}</b></span><span>Формат ${esc(g.format || '—')}${g.rows === 2 ? ', в два ряда' : ''}</span><span>Элементов ${g.counts?.elements ?? '—'} · позиций ${g.counts?.positions ?? '—'}</span>
       <span>Проверки 7.4: <a data-go="check">${bad ? `ошибок ${bad}` : 'пройдены'}</a></span>${g.questionnaires ? `<span>Нет данных подбора: <a data-go="pick">${g.questionnaires} поз.</a></span>` : ''}`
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
  el.innerHTML = SchemeView.cardHtml(sel, spec, true) + cardActions(sel, spec);
  el.querySelector('[data-pk-x]').onclick = () => { view._sel = null; renderCard(); overlays(); };
  el.querySelectorAll('[data-act]').forEach(b => { b.onclick = () => cardAct(b.dataset.act, sel, spec); });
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
  const missPath = !d.project.code ? 'project.code' : d.circuits.findIndex(c => String(c.pipes).split('/').length !== 2) >= 0 ? `circuits.${d.circuits.findIndex(c => String(c.pipes).split('/').length !== 2)}.pipes` : '';
  r.push([miss.length ? 'e' : 'o', 'Обязательные поля заполнены', miss.length ? 'Не заполнено: ' + miss.join(', ') + '.' : 'Все разделы исходных данных заполнены.', miss.length ? 'object' : '', missPath]);
  r.push([t.p1[1] > t.p2[2] ? 'o' : 'e', 'Давление в подающем больше, чем в обратном, во всех режимах', `Мин. P1 = ${fmt(t.p1[1], 2)} МПа, макс. P2 = ${fmt(t.p2[2], 2)} МПа; лето ${fmt(t.sumP1, 2)} / ${fmt(t.sumP2, 2)} МПа.`, t.p1[1] > t.p2[2] ? '' : 'object', 'tu.p1']);
  d.circuits.forEach((c, i) => { const ok = c.t1 <= n1.t1 - d.cfg.dmin; r.push([ok ? 'o' : 'e', `${c.name}: температура подачи достижима`, `t11 = ${c.t1} °C, τ1 − δmin = ${fmt(n1.t1 - d.cfg.dmin, 0)} °C (Р1, с учётом срезки).`, ok ? '' : 'circuits', `circuits.${i}.t1`]); });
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
  for (const w of g.calcWarnings || []) if (!out.some(x => x[2] === w)) {
    const [head, ...rest] = w.split(': ');
    out.push(['w', head, rest.join(': ') || w, /^ГВС|зон/.test(w) ? 'gvs' : /^Контур/.test(w) ? 'circuits' : 'calc', warnPath(w) || '']);
  }
  if (g.questionnaires) out.push(['n', `Нет данных подбора: ${g.questionnaires} поз.`, 'Теплообменники, учёт, автоматика и позиции без расчётных данных — по опросным листам производителям; ответы загружаются на шаге «Подбор».', 'pick']);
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
const pv = v => fmt(v * PK[punit], punit === 'МПа' ? 2 : 1);
function fld(lbl, inner, src = 'in', hint = '') {
  const path = pathOf(inner), iss = (path && S.fi[path]) || [], lv = iss.some(x => x[0] === 'e') ? 'e' : iss.some(x => x[0] === 'w') ? 'w' : iss.length ? 'r' : '';
  const ch = path && src !== 'in' ? chip(src).replace('<span class="src', `<span data-refp="${path}" data-refs="${src}" class="src`) : chip(src);
  const flag = path && S.role === 'gip' && !approved() ? `<button class="rvf" data-rvf="${path}" title="Замечание к полю" aria-label="Замечание к полю">⚑</button>` : '';
  return `<div class="f${lv ? ' has-' + lv : ''}"><label>${lbl}${hint ? `<small>${hint}</small>` : ''}</label><div class="vin">${inner}</div>${ch}${flag}${iss.map(([l, t]) => `<div class="fi ${l}">${esc(t)}</div>`).join('')}</div>`;
}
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
  return `${!p.code ? '<div class="banner n"><b>С чего начать</b><span>Технические условия на этой странице → «Контуры» → «ГВС и ХВС». Схема собирается сама после каждой правки; Ctrl+K — поиск по проекту.</span></div>' : ''}<div class="ph"><div><h1>Объект и технические условия</h1><p>Метка стоит только у значений не из ручного ввода: ${legend}</p></div>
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
  ${fld('Раскладка', `<select data-s="sheet.rows">${Object.entries(ROWS).map(([v, l]) => `<option value="${v}"${(sh.rows || 'auto') === v ? ' selected' : ''}>${l}</option>`).join('')}</select>`, 'in', 'два ряда — ГВС под отоплением; авто — строятся оба варианта, берётся обычный для ИТП лист (А2, А2×3, А1), при равенстве — меньший')}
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
    <td class="r bl"><input class="ci" data-c="${i}.q" value="${plain(c.q, 1)}"></td>
    <td class="r"><input class="ci" style="width:44px" data-c="${i}.t1" value="${c.t1}">/<input class="ci" style="width:44px" data-c="${i}.t2" value="${c.t2}"></td>
    <td class="r calcv" title="G = 3,6 · Q / (c · Δt) = 3,6 · ${c.q} / (4,19 · ${c.t1 - c.t2})">${fmt(k.g, 2)}</td>
    <td><input class="ci w" style="width:84px" data-c="${i}.pipes" value="${esc(c.pipes)}"></td>
    <td class="r bl"><input class="ci" data-c="${i}.dp" value="${plain(c.dp, 1)}"></td>
    <td class="r"><input class="ci" data-c="${i}.h" value="${plain(c.h, 1)}"></td>
    <td class="r"><input class="ci" data-c="${i}.v" value="${plain(c.v, 0)}"></td>
    <td class="r"><input class="ci" style="width:52px" data-c="${i}.pa" value="${c.pa == null ? '' : plain(c.pa, 2)}" title="Допустимое рабочее давление системы: по нему — давление настройки предохранительного клапана и бак"></td>
    <td class="r" title="по скорости воды ≤ ${fmt(cf.v)} м/с">${k.dn}<span class="pre">предв.</span></td>
    <td class="r calcv" title="v = G / (ρ · π · DN² / 4)">${fmt(k.v, 2)}</td>
    <td class="bl">${sel2(i, 'conn', Object.keys(MAP.conn), c.conn)}</td>
    <td>${sel2(i, 'hx', Object.keys(MAP.hx), c.hx)}</td>
    <td>${sel2(i, 'pump', Object.keys(MAP.pump), c.pump)}</td>
    <td><button class="link" data-del="${i}"${approved() ? ' disabled' : ''}>Удалить</button></td></tr>`; }).join('');
  return `<div class="ph"><div><h1>Контуры</h1><p>До 6 вторичных контуров. Щелчок по строке — схема приближается к модулю контура. Ctrl+V таблицы из Excel — вставка контуров.</p></div>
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
const chkRow = ([l, t, p, go, path]) => `<div class="chk"><span class="lvl ${l}">${LVL[l]}</span><div><b style="font-weight:500">${esc(t)}</b><p>${esc(p)}</p></div>${go ? (path ? `<button class="link" data-gof="${path}">Перейти</button>` : `<button class="link" data-go="${go}">Перейти</button>`) : '<span></span>'}</div>`;
P.check = () => {
  const r = checks(), c = cnt(r), g = S.gen, cn = calcNotes(), cc = cnt(cn);
  return `<div class="ph"><div><h1>Проверки</h1><p>Исходные данные (ТЗ 3.6), предварительный расчёт и схема (ТЗ 7.4). Всё пересчитывается само; «Перейти» — к месту, где исправить.</p></div></div>
  ${c.e ? `<div class="banner e"><b>${c.e} ош.</b><span>Исправьте исходные данные перед выпуском.</span></div>` : c.w + cc.w ? `<div class="banner w"><b>${c.w + cc.w} предупр.</b><span>Выпуск возможен, но проверьте.</span></div>` : '<div class="banner o"><b>Замечаний нет</b></div>'}
  ${reviewSection()}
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
  </tbody></table></section>${cmpSection()}`;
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
      body += `<tr${S.hlPos === r.pos ? ' class="on" id="hlRow"' : ''}><td class="r" style="font-weight:600">${r.pos}</td><td><div>${esc(r.name)}</div>${r.summary ? `<div class="sub">${esc(r.summary)}</div>` : ''}</td><td>${esc(r.marka || '—')}</td>
        <td class="r">${r.qty}</td><td>${esc(r.unit)}</td><td><span class="pill ${st[1]}">${st[0]}</span></td></tr>`;
    }
    body = `<table style="min-width:900px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Наименование и техническая характеристика</th><th>Тип, марка</th><th class="r">Кол.</th><th>Ед.</th><th style="width:140px">Подбор</th></tr></thead><tbody>${body}</tbody></table>`;
  } else {
    for (const r of show) {
      const all = (r.calc?.groups || []).flatMap(gr => gr.rows.map(x => ({...x, gr: gr.name})));
      all.forEach((x, i) => { body += `<tr>${i ? '<td></td>' : `<td class="r" style="font-weight:600">${r.pos}</td>`}<td class="sub">${i && all[i - 1].gr === x.gr ? '' : esc(x.gr)}</td><td>${esc(x.name)}</td><td class="r ${x.bad ? 'bad' : ''}" style="font-weight:600">${SchemeView.numUnit(x.value)}</td><td>${x.src === 'in' ? '<span class="muted">ввод</span>' : chip(x.src)}</td><td class="sub">${esc(x.formula)}</td></tr>`; });
    }
    body = `<table style="min-width:1000px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Группа</th><th>Параметр</th><th class="r">Значение</th><th>Источник</th><th>Как получено</th></tr></thead><tbody>${body}</tbody></table>`;
  }
  const er = S.exportRes, ol = S.olRes, F = [['all', 'Все'], ['none', 'Нет данных'], ['pre', 'Предварительно'], ['ok', 'Подобрано']];
  return `<div class="ph"><div><h1>Экспорт</h1><p>Схема DXF${g.format ? ` (${esc(g.format)})` : ''}, спецификация XLSX по ГОСТ 21.110 с листом «Расчётные параметры», протокол проверок. Опросные листы — по позициям без данных подбора.</p></div>
    <button class="btn" id="bOl"${blk || !g.questionnaires ? ' disabled' : ''} title="XLSX: перечень и по листу на каждую позицию без данных">Опросные листы (${g.questionnaires || 0})…</button>
    <button class="btn" data-ans${approved() ? ' disabled' : ''} title="Заполненный производителями файл опросных листов — со сверкой с расчётом">Загрузить ответы…</button>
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
const plain = (x, d = 6) => String(+x.toFixed(d)).replace('.', ',');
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
const snap = () => { const {log, review, ...rest} = D(); return JSON.stringify(rest); };
function flat(o, pre = '', out = {}) {
  if (o && typeof o === 'object') { for (const [k, v] of Object.entries(o)) flat(v, pre ? `${pre}.${k}` : k, out); }
  else out[pre] = o;
  return out;
}
const CIRC_COL = {name: 'наименование', q: 'нагрузка, кВт', t1: 't подачи', t2: 't обратки', dp: 'Δp системы, кПа', h: 'отметка, м', v: 'объём, л', pa: 'Pдоп, МПа', pipes: 'трубы', conn: 'присоединение', hx: 'теплообменники', pump: 'насосы', type: 'тип', id: 'обозначение'};
const EQ_NAME = {MARKA: 'марка', ZAVOD: 'изготовитель', MASSA: 'масса', PRIM: 'примечание', INFO: 'сведения', F: 'F', G: 'Q', H: 'H', N: 'N', KVS: 'Kvs', DN: 'DN', DP_SET: 'уставка', PSET: 'Pнастр', V: 'V', DIAP: 'шкала'};
function pathLabel(p, d, idx) {
  const ks = p.split('.');
  if (ks[0] === 'circuits') return `${d.circuits[+ks[1]]?.id || 'Контур'} · ${CIRC_COL[ks[2]] || ks[2]}`;
  if (ks[0] === 'equipment') return `Подбор ${ks[1]}.${ks[2]} · ${EQ_NAME[ks[3]] || ks[3]}`;
  if (ks[0] === 'dec') return `Решение ${ks[1]}.${ks[2]}`;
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
  const {log, review} = D(), was = JSON.parse(S.cur);
  S.d = {...JSON.parse(prev), log, review};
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
  if (cid && ci(cid) >= 0) { const i = ci(cid); if (/возврат/i.test(w)) return `circuits.${i}.t2`; if (/предохранительн|Бак/.test(w)) return `circuits.${i}.pa`; }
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
    object: [d.project.code, d.project.name, d.project.addr, d.project.tout, d.tu.p1[0], d.tu.p2[0], d.tu.tau1, d.tu.tau2, d.tu.qHeat, d.tu.qGvs, d.tu.table.length >= 2],
    circuits: d.circuits.length ? d.circuits.flatMap(c => [c.name, c.q, c.t1, c.t2, c.dp, c.h, c.v, String(c.pipes).split('/').length === 2]) : [false],
    gvs: [g.qmax, g.qavg, g.th, g.tcw, g.hcw, g.hreq, ...(g.zones === 2 ? [z.qmax, z.hreq, ...(z.booster === 'external' ? [z.extP, z.extG] : [])] : [])]
  }[k];
  if (req) return req.filter(filled).length / req.length;
  if (k === 'pick') { const sp = S.gen.state === 'ok' ? S.gen.spec : []; return sp.length ? sp.filter(r => r.status === 'ok').length / sp.length : 0; }
  return null;
}
function ring(n, p, done) {
  if (done) return '<span class="d ok" aria-label="готово">✓</span>';
  if (p === null) return `<span class="d">${n}</span>`;
  return `<span class="d rg" title="Заполнено ${Math.round(p * 100)} %"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10.25"/><circle cx="12" cy="12" r="10.25" class="fg" stroke-dasharray="${(p * 64.4).toFixed(1)} 64.4"/></svg><i>${n}</i></span>`;
}

/* ---------- палитра команд Ctrl+K ---------- */
const CFG_FIELDS = [['v', 'Скорость воды для выбора DN, не более', 'м/с'], ['dpValve', 'Потери на регулирующем клапане, не менее', 'кПа'], ['auth', 'Авторитет клапана, не менее', ''],
  ['dpHx', 'Потери в теплообменнике по стороне', 'кПа', 'допуск для опросного листа'], ['dpItp', 'Потери в обвязке ИТП', 'кПа'], ['k', 'Коэффициент теплопередачи для оценки F', 'Вт/(м²·К)'],
  ['z', 'Запас поверхности теплообмена', '%'], ['dmin', 'Недогрев на теплообменнике δmin', '°C'], ['pmarg', 'Запас напора насоса', '%'],
  ['tGvsRet', 'Греющая вода после ТО ГВС в точке излома', '°C'], ['tol', 'Допуск сверки нагрузок с ТУ', '%']];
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
  ['Сравнить варианты решения', '', () => go('scheme')], [UI.compact ? 'Обычная плотность' : 'Компактный режим', '', () => setUi({compact: !UI.compact})]];
function paletteItems() {
  const it = [];
  for (const [k, t] of STEPS) if (k !== 'g') it.push({kind: 'Шаг', title: t, run: () => go(k)});
  for (const [t, kb, run] of ACTIONS()) it.push({kind: 'Действие', title: t, sub: kb, run});
  for (const c of D().circuits) it.push({kind: 'Контур', title: `${c.id} · ${c.name}`, sub: `${c.q} кВт · ${c.t1}/${c.t2} °C`, run: () => { S.circuit = c.id; go('circuits'); requestAnimationFrame(() => { overlays(); focusModule(c.id); }); }});
  if (S.gen.state === 'ok') {
    for (const r of S.gen.spec) it.push({kind: `Поз. ${r.pos}`, title: r.name, sub: [r.marka, STATUS[r.status]?.[0]].filter(Boolean).join(' · '), run: () => selectPos(r.pos)});
    const tags = new Set();
    for (const e of S.gen.pick.elements) if (e.tag && !tags.has(e.tag)) { tags.add(e.tag); it.push({kind: 'Прибор', title: `${e.tag} · ${e.title}`, sub: e.kontur, run: () => selectPos(e.pos)}); }
  }
  for (const f of fieldIndex()) it.push({kind: 'Поле', title: f.label, sub: STEP_NAME[f.step], run: () => focusField(f)});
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

/* ---------- окно поверх программы ---------- */
function modal(html, wide = false) {
  const m = $('#modal'), b = m.querySelector('.mbox');
  b.className = 'mbox' + (wide ? ' wide' : ''); b.innerHTML = html; m.hidden = false;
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
function setEquipment(keys, code, value) {
  for (const k of keys) {
    const eq = (D().equipment[k] ||= {});
    if (value) eq[code] = value; else delete eq[code];
    if (!Object.keys(eq).length) delete D().equipment[k];
  }
}
const rowByKey = k => S.gen.spec.find(r => r.keys.includes(k));
const PICK_F = [['all', 'Все'], ['none', 'Нет данных'], ['pre', 'Предварительно'], ['ok', 'Подобрано']];
P.pick = () => {
  const g = S.gen, rows = g.state === 'ok' ? g.spec : [], n = k => rows.filter(r => r.status === k).length;
  const list = rows.filter(r => S.pickFilter === 'all' || r.status === S.pickFilter);
  const editor = r => {
    const k0 = r.keys[0], w = r.calc?.warnings || [];
    return `<tr class="pe"><td></td><td colspan="6"><div class="peg">${r.fields.map(f => `<label class="pf2"><span>${esc(f.label)}</span>
      <span class="vin"><input class="${f.code in EQ_DEC ? '' : 't'}" data-eq="${f.code}|${esc(k0)}"${f.code in EQ_DEC ? ` data-eqn="1"` : ''} value="${esc(f.value)}" placeholder="${esc(f.calc ? 'расчёт ' + f.calc : '')}"><span class="u">${esc(f.unit)}</span></span></label>`).join('')}</div>
      ${r.info ? `<div class="sub" style="margin-top:6px"><b>Сведения производителя:</b> ${esc(r.info)}</div>` : ''}
      ${w.map(x => `<div class="kw">${esc(x)}</div>`).join('')}
      <div class="pea"><span class="sub">Элементы схемы: ${r.keys.map(esc).join(', ')}</span><span style="flex:1"></span>
      <button class="btn sm" data-pkshow="${r.pos}">Показать на схеме</button><button class="btn sm" data-pkclr="${esc(k0)}"${approved() ? ' disabled' : ''}>Очистить подбор</button></div></td></tr>`;
  };
  let body = '', last = '';
  for (const r of list) {
    if (r.section !== last) { body += `<tr class="sec"><td colspan="7">${esc(r.section)}</td></tr>`; last = r.section; }
    const st = STATUS[r.status] || STATUS.pre, open = S.pickOpen && r.keys.includes(S.pickOpen);
    body += `<tr class="pk${open ? ' on' : ''}" data-pk="${esc(r.keys[0] || '')}"><td class="r" style="font-weight:600">${r.pos}</td><td><div>${esc(r.name)}</div>${r.summary ? `<div class="sub">${esc(r.summary)}</div>` : ''}</td>
      <td>${esc(r.marka || '—')}</td><td>${esc(r.vendor || '—')}</td><td class="r">${r.qty}</td><td><span class="pill ${st[1]}">${st[0]}</span></td><td class="r"><span class="chev">${open ? '▾' : '▸'}</span></td></tr>${open ? editor(r) : ''}`;
  }
  return `<div class="ph"><div><h1>Подбор оборудования</h1><p>Марка, изготовитель и параметры принятого оборудования. Пустое поле — по расчёту (серым). В поле можно писать с единицами: «6 бар», «DN 25».</p></div>
    <button class="btn" id="bOl2"${!g.questionnaires ? ' disabled' : ''}>Опросные листы (${g.questionnaires || 0})…</button>
    <button class="btn pri" data-ans${approved() ? ' disabled' : ''}>Загрузить ответы производителей…</button></div>
  ${rows.length ? `<div class="prog"><div style="width:${(n('ok') / rows.length * 100).toFixed(1)}%"></div></div><p class="sub" style="margin:-6px 0 12px">Подобрано ${n('ok')} из ${rows.length} позиций</p>` : ''}
  <section class="card"><div class="bar"><b style="font-weight:600">Позиции спецификации</b><span style="flex:1"></span>
    <div class="chips">${PICK_F.map(([k, l]) => `<button class="chip ${S.pickFilter === k ? 'on' : ''}" data-pkf="${k}">${l}${k === 'all' ? '' : ` · ${n(k)}`}</button>`).join('')}</div></div>
    <div class="tw">${rows.length ? `<table style="min-width:900px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Наименование и техническая характеристика</th><th>Тип, марка</th><th>Изготовитель</th><th class="r">Кол.</th><th style="width:130px">Подбор</th><th style="width:30px"></th></tr></thead><tbody>${body}</tbody></table>`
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
  el.innerHTML = mods.map(([id]) => `<button class="mchip${S.modOn === id ? ' on' : ''}" data-mod="${esc(id)}">${esc(D().circuits.some(c => c.id === id) ? id : MOD_NAME[id] || id)}</button>`).join('')
    + (mods.length ? '<button class="mchip" data-mod="">Весь лист</button>' : '');
  updMini();
}
$('#pMods').onclick = e => {
  const b = e.target.closest('[data-mod]'); if (!b) return;
  S.modOn = b.dataset.mod || null;
  if (!S.modOn) setZoom(1); else focusModule(S.modOn);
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
  const o = [['rows', 'Раскладка листа: один или два ряда'], ['gvs', 'Схема ГВС: одноступенчатая или двухступенчатая']];
  for (const c of D().circuits) o.push([`hx:${c.id}`, `Резервирование теплообменников ${c.id}`], [`pump:${c.id}`, `Насосы ${c.id}`]);
  return o;
}
function cmpVariants(what) {
  if (what === 'rows') {
    const cur = String(S.gen.rows || 1);
    return [['1', 'В один ряд'], ['2', 'В два ряда (ГВС снизу)']].map(([v, l]) => ({label: l, current: v === cur,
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
    check: !(c.e + bad7 + c.w + cn.w + rvN) && g.state === 'ok', scheme: g.state === 'ok', calc: g.state === 'ok' && !cn.w, pick: stepProgress('pick') === 1, docs: !!S.exportRes};
  let n = 0;
  $('#nav').innerHTML = STEPS.map(([k, t]) => {
    if (k === 'g') return `<div class="grp">${t}</div>`;
    n++;
    const b = badge[k];
    return `<a href="#${k}" class="${k === S.step ? 'on' : ''}"${k === 'pick' && b ? ' title="Позиций без данных подбора"' : ''}>${ring(n, stepProgress(k), done[k])}<span>${t}</span>${b ? `<span class="b ${b[0]}">${b[1]}</span>` : ''}</a>`;
  }).join('');
  $('#hRv').hidden = !rvN; $('#hRv').textContent = `Замечания ГИП: ${rvN}`;
  $('#bUndo').disabled = !S.undo.length || approved(); $('#bRedo').disabled = !S.redo.length || approved();
  const st = {draft: ['draft', 'черновик'], rev: ['rev', 'на проверке'], ok: ['ok', 'утверждена']}[d.status];
  $('#hVer').className = 'chip ' + st[0]; $('#hVer').textContent = `Версия ${d.ver} · ${st[1]}`;
  const fname = S.path ? S.path.split(/[\\/]/).pop() : 'Новый проект';
  $('#hProj').textContent = `${d.project.code || 'без шифра'} · ${d.project.name || ''}${d.project.addr ? ', ' + d.project.addr : ''}`;
  $('#hSub').textContent = fname; $('#hSub').classList.toggle('dirty', S.dirty);
  document.title = `${S.dirty ? '• ' : ''}${fname} — ИТП-Конструктор`;
  const gip = S.role === 'gip';
  $('#bSend').textContent = gip ? (approved() ? `Создать версию ${d.ver + 1}` : 'Утвердить версию') : (d.status === 'rev' ? 'Отправлено ГИПу' : 'На проверку ГИПу');
  $('#bSend').disabled = gip ? (!approved() && (c.e > 0 || g.state !== 'ok' || rvN > 0)) : d.status !== 'draft';
  $('#bSend').title = gip && !approved() && rvN ? `Не приняты замечания: ${rvN}` : '';
  // режим окна: если схема открыта в отдельном окне, здесь только данные
  const mode = schemeWin ? 'data' : S.mode;
  $('#work').className = 'work ' + {split: 'split', data: 'data-only', scheme: 'scheme-only'}[mode];
  document.querySelectorAll('#modes button').forEach(b => { b.classList.toggle('on', b.dataset.mode === mode); b.disabled = schemeWin && b.dataset.mode !== 'data'; });
  $('#modes').title = schemeWin ? 'Схема открыта в отдельном окне' : '';
  $('#foot').innerHTML = `<span>Модуль схемы: <b>${g.state === 'ok' ? `готов · ${fmt(g.ms / 1000, 1)} с` : g.state === 'error' ? 'ошибка' : g.state === 'msg' ? 'нет шаблона' : 'запуск'}</b></span><span>Библиотека УГО: <b>ITP_UGO ${esc(S.libVersion || '—')}</b></span><span>Шаблон: <b>${esc(templateId() || '—')}</b></span><span>Формат: <b>${esc(g.format || '—')}</b></span><span>Файл: <b>${esc(S.path || 'не сохранён')}</b></span><span>Программа: <b>${esc(S.appVersion || '—')}</b></span>
    <span class="uictl"><button data-ui="compact" title="Плотность строк">${UI.compact ? 'Компактно' : 'Удобно'}</button><button data-ui="-" title="Мельче (Ctrl −)">−</button><b>${Math.round(UI.zoom * 100)} %</b><button data-ui="+" title="Крупнее (Ctrl +)">+</button></span>`;
}
function renderPage() {
  const pg = $('#page'), fk = pg.contains(document.activeElement) ? focusKey(document.activeElement) : null;
  S.fi = fieldIssues();
  pg.innerHTML = (approved() ? `<div class="banner o"><b>Версия ${D().ver} утверждена${D().approvedBy ? ' · ' + esc(D().approvedBy) : ''}</b><span>Данные заблокированы. Изменения — через новую версию.</span></div>` : '') + P[S.step]();
  if (approved()) pg.querySelectorAll('input,select,textarea').forEach(e => { e.disabled = true; });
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
  pg.querySelectorAll('tr[data-pk]').forEach(tr => { tr.onclick = () => { const k = tr.dataset.pk; S.pickOpen = S.pickOpen && rowByKey(k)?.keys.includes(S.pickOpen) ? null : k; renderPage(); if (S.pickOpen) selectPos(rowByKey(k)?.pos); }; });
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
  d.review = Array.isArray(p.review) ? p.review : [];
  d.log = Array.isArray(p.log) ? p.log : [];
  return d;
}
function resetView() { view._sel = null; S.circuit = null; S.zoom = 1; S.cmp = null; S.pickOpen = null; S.modOn = null; $('#chg').hidden = true; resetHistory(); }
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
function setZoom(z) { S.zoom = z; SchemeView.draw(view, S.gen, z); updMini(); }
window.addEventListener('hashchange', () => go(location.hash.slice(1)));
window.addEventListener('resize', () => drawPane());
$('#dX').onclick = () => { $('#drawer').classList.remove('open'); };
const menu = $('#fileMenu');
const closeMenu = () => { menu.classList.remove('open'); $('#bFile').setAttribute('aria-expanded', 'false'); };
const FILE = {new: newProject, open: openProject, save: () => saveProject(false), saveas: () => saveProject(true), export: () => go('docs'), window: openSchemeWindow, answers: importAnswers, log: openLog};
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
  if (e.key === 'Escape') { $('#dX').click(); closeMenu(); closeCmd(); closeModal(); hideTip(); }
  if (e.ctrlKey && !e.altKey) {
    const k = e.key.toLowerCase(), inText = e.target.matches?.('input:not([type=checkbox]),textarea');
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
  else if (!approved()) { d.status = 'ok'; d.approvedBy = `ГИП, ${new Date().toLocaleDateString('ru-RU')}`; }
  else { d.status = 'draft'; d.ver++; d.approvedBy = ''; d.review = []; }
  const nm = {draft: 'черновик', rev: 'на проверке', ok: 'утверждена'};
  d.log.push({t: Date.now(), r: S.role === 'gip' ? 'ГИП' : 'Инженер', w: `Версия ${d.ver}`, a: nm[was], b: nm[d.status]});
  S.cur = snap();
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
  resetHistory();
  go(location.hash.slice(1) || 'object');
  for (let i = 0; i < 40; i++) {   // первый запуск модуля схемы из установленной программы — несколько секунд
    try { const p = await call('ping'); S.libVersion = p.library; S.appVersion = p.version; break; } catch (e) { if (i === 39) { Object.assign(S.gen, {state: 'error', msg: 'Модуль схемы не запустился|' + e.message}); drawPane(); return; } await new Promise(r => setTimeout(r, 500)); }
  }
  runGen();
}
boot();
}
