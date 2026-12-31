/* Показ расчётных чисел, проверки, изменение данных. */
'use strict';
/* ---------- расчётные значения: всё считает модуль (generators/dxf/calctable.py), здесь только показ ---------- */
const REG = {P1: 'Р1 · зимний расчётный', P2: 'Р2 · точка излома', P3: 'Р3 · летний'};
const calcOk = () => S.gen.state === 'ok' && !!S.gen.calc;
/** Расчётное число на странице: путь в S.gen.calc и знаков после запятой. Обновляется и во время ввода в поле. */
const calcV = (path, d) => `<span data-cv="${path}" data-cd="${d}">${calcText(path, d)}</span>`;
function calcText(path, d) {
  return calcOk() ? fmt(path.split('.').reduce((o, k) => o?.[k], S.gen.calc) ?? NaN, d) : '—';
}
/** Обновить числа, не трогая поле, в котором пишут. */
function refreshCalc(pg) {
  pg.querySelectorAll('[data-cv]').forEach(e => {
    e.textContent = calcText(e.dataset.cv, +e.dataset.cd);
  });
  const t = pg.querySelector('#calcT');
  if (t) {
    t.innerHTML = calcTable();
    bindCalc(t);
  }
}
const TR = new Map();
let trN = 0;
function T(x) {
  const id = 't' + ++trN;
  TR.set(id, x);
  return `<button class="num-l" data-tr="${id}">${fmt(x.v ?? NaN, x.d)}</button>`;
}
function openTrace(id) {
  const t = TR.get(id);
  if (!t) return;
  document.querySelectorAll('.num-l.on').forEach(b => b.classList.remove('on'));
  document.querySelector(`[data-tr="${id}"]`)?.classList.add('on');
  $('#dT').textContent = t.title;
  $('#dB').innerHTML = `<div class="big">${fmt(t.v ?? NaN, t.d)} <small>${esc(t.unit)}</small></div>
   <div class="fx"><span class="lb">Формула</span>${esc(t.f)}</div><div class="fx"><span class="lb">Подстановка</span>${esc(t.s)}</div>
   ${t.note ? `<div class="fx"><span class="lb">Примечание</span>${esc(t.note)}</div>` : ''}
   <h3 style="font-size:13px;margin:16px 0 4px">Исходные значения</h3>
   <ul class="srcl">${t.src.map(([n, v, s]) => `<li><span>${esc(n)}</span><b>${esc(v)}</b>${{ТУ: chip('tu'), настройка: chip('cfg'), расчёт: chip('calc'), допущение: chip('pre')}[s] || `<span class="muted">${esc(s)}</span>`}</li>`).join('')}</ul>
   <p class="muted" style="font-size:12.5px;margin-top:14px">Свойства воды — константа c = 4,19 кДж/(кг·К) до подключения расчётного ядра (IAPWS-IF97).</p>`;
  $('#drawer').classList.add('open');
}

/* ---------- проверки ---------- */
function checks() {
  const d = D(),
    t = d.tu,
    r = [],
    sumQ = d.circuits.reduce((a, c) => a + c.q, 0),
    dq = t.qHeat ? (Math.abs(sumQ - t.qHeat) / t.qHeat) * 100 : 0,
    tau1 = calcOk() ? S.gen.calc.tau1 : null;
  const miss = [
    !d.project.code && 'шифр',
    !d.circuits.length && 'контуры',
    d.circuits.some(c => String(c.pipes).split('/').length !== 2) && 'обозначения труб контура (вида Т11/Т21)',
  ].filter(Boolean);
  const missPath = !d.project.code
    ? 'project.code'
    : d.circuits.findIndex(c => String(c.pipes).split('/').length !== 2) >= 0
      ? `circuits.${d.circuits.findIndex(c => String(c.pipes).split('/').length !== 2)}.pipes`
      : '';
  r.push([
    miss.length ? 'e' : 'o',
    'Обязательные поля заполнены',
    miss.length ? 'Не заполнено: ' + miss.join(', ') + '.' : 'Все разделы исходных данных заполнены.',
    miss.length ? 'object' : '',
    missPath,
  ]);
  r.push([
    t.p1[1] > t.p2[2] ? 'o' : 'e',
    'Давление в подающем больше, чем в обратном, во всех режимах',
    `Мин. P1 = ${fmt(t.p1[1], 2)} МПа, макс. P2 = ${fmt(t.p2[2], 2)} МПа; лето ${fmt(t.sumP1, 2)} / ${fmt(t.sumP2, 2)} МПа.`,
    t.p1[1] > t.p2[2] ? '' : 'object',
    'tu.p1',
  ]);
  if (tau1 !== null)
    d.circuits.forEach((c, i) => {
      const dm = connOf(c) === 'independent' ? d.cfg.dmin : 0,
        ok = c.t1 <= tau1 - dm;
      r.push([
        ok ? 'o' : 'e',
        `${c.name}: температура подачи достижима`,
        `t11 = ${c.t1} °C, τ1${dm ? ' − δmin' : ''} = ${fmt(tau1 - dm, 0)} °C (Р1, с учётом срезки).`,
        ok ? '' : 'circuits',
        `circuits.${i}.t1`,
      ]);
    });
  r.push([
    dq > d.cfg.tol ? 'w' : 'o',
    'Сумма нагрузок контуров совпадает с нагрузкой по ТУ',
    `Контуры ${fmt(sumQ, 0)} кВт, по ТУ ${fmt(t.qHeat, 0)} кВт — расхождение ${fmt(dq, 1)} % при допуске ${d.cfg.tol} %.`,
    dq > d.cfg.tol ? 'circuits' : '',
    'tu.qHeat',
  ]);
  if (!hasGvs()) {
    r.push([
      t.qGvs ? 'w' : 'o',
      'Горячего водоснабжения в ИТП нет',
      t.qGvs ? `В ТУ есть нагрузка ГВС ${fmt(t.qGvs, 0)} кВт: проверьте, что вода готовится не в этом ИТП.` : 'В ТУ нагрузки ГВС нет.',
      t.qGvs ? 'gvs' : '',
      t.qGvs ? 'tu.qGvs' : '',
    ]);
    return r;
  }
  const dqg = t.qGvs ? (Math.abs(gvsQ() - t.qGvs) / t.qGvs) * 100 : 0;
  r.push([
    dqg > d.cfg.tol ? 'w' : 'o',
    'Нагрузка ГВС совпадает с ТУ',
    `Зоны ГВС ${fmt(gvsQ(), 0)} кВт, по ТУ ${fmt(t.qGvs, 0)} кВт — расхождение ${fmt(dqg, 1)} %.`,
    dqg > d.cfg.tol ? 'gvs' : '',
    'tu.qGvs',
  ]);
  const gv = d.gvs.th + d.cfg.dmin;
  r.push([
    t.brk >= gv && t.sumTau1 >= gv ? 'o' : 'w',
    'Температура сети в точке излома и летом достаточна для ГВС',
    `τ1 излом ${show(t.brk)} °C, лето ${show(t.sumTau1)} °C при требуемых ${gv} °C.`,
    '',
    'tu.brk',
  ]);
  return r;
}
/** Замечания расчёта по элементам схемы (авторитет клапана, шкала прибора …) и позиции без данных подбора. */
function calcNotes() {
  const g = S.gen,
    out = [];
  if (g.state !== 'ok' || !g.pick) return out;
  const seen = new Set();
  for (const e of g.pick.elements)
    for (const w of e.calc?.warnings || []) {
      const k = `${e.kontur}|${w}`;
      if (seen.has(k)) continue;
      seen.add(k);
      out.push([
        'w',
        `${e.kontur || e.title}: ${e.title.toLowerCase()}${e.pos ? ', поз. ' + e.pos : ''}`,
        w,
        'calc',
        warnPath(w, e.module) || '',
      ]);
    }
  for (const c of g.press?.checks || [])
    if (c.level === 'e')
      out.push([
        'e',
        `Гидравлика: ${c.title}`,
        c.text + (c.fixes.length ? ` Вариантов решения: ${c.fixes.length} — на шаге «Гидравлика».` : ''),
        'pipes',
        '',
      ]);
  for (const w of g.calcWarnings || [])
    if (!out.some(x => x[2] === w)) {
      const [head, ...rest] = w.split(': ');
      out.push(['w', head, rest.join(': ') || w, /^ГВС|зон/.test(w) ? 'gvs' : /^Контур/.test(w) ? 'circuits' : 'calc', warnPath(w) || '']);
    }
  if (g.questionnaires)
    out.push([
      'n',
      `Нужны опросные листы: ${g.questionnaires} поз.`,
      'Теплообменники, учёт, автоматика и позиции без расчётных данных — по опросным листам производителям; ответы загружаются на шаге «Подбор».',
      'pick',
    ]);
  return out;
}
const cnt = r => ({e: r.filter(x => x[0] === 'e').length, w: r.filter(x => x[0] === 'w').length});

/* ---------- изменение данных ---------- */
function touch(redraw = false, why = '') {
  if (approved()) return;
  askPrune();
  const now = snap();
  if (S.cur !== null && now !== S.cur) {
    S.undo.push(S.cur);
    if (S.undo.length > 100) S.undo.shift();
    S.redo = [];
    logDiff(JSON.parse(S.cur), JSON.parse(now), why);
  }
  S.cur = now;
  S.dirty = true;
  S.exportRes = null;
  S.olRes = null;
  S.specRes = null;
  scheduleGen();
  if (redraw) renderPage();
  renderChrome();
}
const PK = {МПа: 1, 'кгс/см²': 10.197, 'м вод. ст.': 101.97};
let punit = 'МПа';
const pv = v => (v == null || v === '' ? '' : fmt(v * PK[punit], punit === 'МПа' ? 2 : 1));
function fld(lbl, inner, src = 'in', hint = '') {
  const path = pathOf(inner),
    iss = (path && S.fi[path]) || [],
    lv = iss.some(x => x[0] === 'e') ? 'e' : iss.some(x => x[0] === 'w') ? 'w' : iss.length ? 'r' : '';
  const ch =
    path && src !== 'in' ? chip(src).replace('<span class="src', `<span data-refp="${path}" data-refs="${src}" class="src`) : chip(src);
  const flag =
    path && S.role === 'gip' && !approved()
      ? `<button class="rvf" data-rvf="${path}" title="Замечание к полю" aria-label="Замечание к полю">⚑</button>`
      : '';
  const val = path ? getPath(path) : undefined,
    empty = path && HINTS[path] && !filled(Array.isArray(val) ? val[0] : val);
  return `<div class="f${lv ? ' has-' + lv : ''}${empty ? ' empty-f' : ''}"><label>${lbl}${hint ? `<small>${hint}</small>` : ''}</label><div class="vin">${inner}</div>${ch}${flag}${empty ? `<div class="fh">Откуда взять: ${HINTS[path]}${path.startsWith('sheet.') ? '' : askBtn(path)}</div>` : ''}${iss.map(([l, t]) => `<div class="fi ${l}">${esc(t)}</div>`).join('')}</div>`;
}
const num = (path, v, u = '') =>
  `<input inputmode="decimal" data-p="${path}" value="${esc(v)}" aria-label="${esc(path)}"><span class="u">${u}</span>`;
const txt = (path, v) => `<input class="t" data-s="${path}" value="${esc(v)}">`;
/** Длинный текст в одну мысль: строка переносится, поле растёт; Enter — готово. */
const area = (path, v) => `<textarea class="t" rows="1" data-line data-s="${path}">${esc(v)}</textarea>`;
/** Несколько чисел в одной строке: подпись над каждым. */
const cols = L => `<div class="cols">${L.map(([t, inp]) => `<label><small>${t}</small>${inp}</label>`).join('')}</div>`;
const p3 = k =>
  cols(
    D().tu[k].map((v, i) => {
      const t = ['расч.', 'мин.', 'макс.'][i];
      return [t, `<input inputmode="decimal" data-pp="${k}.${i}" value="${pv(v)}" aria-label="${k} ${t}">`];
    }),
  ) + `<span class="u">${esc(punit)}</span>`;
const vv = v => v ?? '';
const opts = (list, cur) => list.map(o => `<option${o === cur ? ' selected' : ''}>${esc(o)}</option>`).join('');
const calcOut = (v, u) => `<span class="calcv">${v}</span><span class="u">${u}</span>`;
const legend = `<span class="legend">${['calc', 'pre', 'tu', 'ref', 'cfg', 'pick'].map(chip).join('')}</span>`;
