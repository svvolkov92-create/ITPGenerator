/* Ввод с единицами, отмена и журнал, предупреждения, сноски, прогресс. */
'use strict';
/* ---------- ввод чисел: выражения и единицы (7 кгс/см², 2×180+40, 0,33 Гкал/ч) ---------- */
const UCONV = {
  // целевая единица → множители единиц ввода (ключи — без пробелов и точек, в нижнем регистре)
  мпа: {
    мпа: 1,
    'кгс/см²': 0.0980665,
    кгс: 0.0980665,
    ат: 0.0980665,
    атм: 0.101325,
    бар: 0.1,
    bar: 0.1,
    кпа: 0.001,
    мводст: 0.00980665,
    мвс: 0.00980665,
    м: 0.00980665,
  },
  кпа: {кпа: 1, мпа: 1000, бар: 100, bar: 100, 'кгс/см²': 98.0665, мводст: 9.80665, мвс: 9.80665, м: 9.80665, па: 0.001},
  м: {м: 1, мводст: 1, мвс: 1, кпа: 1 / 9.80665, мпа: 101.972, бар: 10.1972, 'кгс/см²': 10},
  квт: {квт: 1, мвт: 1000, вт: 0.001, 'гкал/ч': 1163, 'гкал/час': 1163, 'ккал/ч': 0.001163, 'ккал/час': 0.001163, 'мкал/ч': 1.163},
  л: {л: 1, 'м³': 1000},
  'м³/ч': {'м³/ч': 1, 'л/с': 3.6, 'л/ч': 0.001, 'т/ч': 1},
  'т/ч': {'т/ч': 1, 'м³/ч': 1, 'кг/ч': 0.001, 'кг/с': 3.6},
  'кгс/см²': {'кгс/см²': 1, кгс: 1, ат: 1, мпа: 10.1972, бар: 1.01972, кпа: 0.0101972, мводст: 0.1, м: 0.1},
  мводст: {мводст: 1, м: 1, мвс: 1, мпа: 101.972, 'кгс/см²': 10, бар: 10.1972, кпа: 0.101972},
};
const unorm = u =>
  String(u || '')
    .toLowerCase()
    .replace(/[\s.]/g, '')
    .replace(/2/g, '²')
    .replace(/3/g, '³')
    .replace('м²/ч', 'м³/ч');
function evalExpr(src) {
  const s = src.replace(/\s/g, ''),
    t = s.match(/\d+(?:\.\d+)?|[-+*/()]/g);
  if (!t || t.join('') !== s) return null;
  let i = 0;
  const peek = () => t[i],
    next = () => t[i++];
  const prim = () => {
    const x = next();
    if (x === '(') {
      const v = sum();
      if (next() !== ')') throw 0;
      return v;
    }
    if (x === '-') return -prim();
    if (x === '+') return prim();
    const v = parseFloat(x);
    if (!Number.isFinite(v)) throw 0;
    return v;
  };
  const prod = () => {
    let v = prim();
    while (peek() === '*' || peek() === '/') {
      const op = next(),
        r = prim();
      v = op === '*' ? v * r : v / r;
    }
    return v;
  };
  const sum = () => {
    let v = prod();
    while (peek() === '+' || peek() === '-') {
      const op = next(),
        r = prod();
      v = op === '+' ? v + r : v - r;
    }
    return v;
  };
  try {
    const v = sum();
    return i === t.length && Number.isFinite(v) ? v : null;
  } catch {
    return null;
  }
}
/** Число из ввода: выражение и, если указана, единица — переводится в единицу поля (target). */
function parseQty(text, target = '') {
  let s = String(text ?? '')
    .trim()
    .replace(/\u00a0/g, ' ');
  if (!s) return null;
  let k = 1;
  const m = /^(.*?[\d)])\s*([a-zа-яё°][^\d()+*×·]*[23²³]?)$/i.exec(s);
  if (m) {
    const u = unorm(m[2]),
      tg = unorm(target);
    if (u !== tg) {
      const f = UCONV[tg]?.[u];
      if (f === undefined) return null;
      k = f;
    }
    s = m[1];
  }
  const v = evalExpr(
    s
      .replace(/(\d) (?=\d{3}\b)/g, '$1')
      .replace(/,/g, '.')
      .replace(/[×·]/g, '*')
      .replace(/[−–]/g, '-'),
  );
  return v === null ? null : v * k;
}
const plain = (x, d = 6) => (x == null || !Number.isFinite(+x) ? '' : String(+(+x).toFixed(d)).replace('.', ','));
const COLU = {q: 'кВт', dp: 'кПа', h: 'м', v: 'л', pa: 'МПа', t1: '°C', t2: '°C'};
const unitOf = e =>
  e.dataset.c
    ? COLU[e.dataset.c.split('.')[1]] || ''
    : e.dataset.tb
      ? '°C'
      : e.closest('.vin')?.querySelector('.u')?.textContent.trim() || '';
const isNumIn = e =>
  e?.matches?.('input[data-p],input[data-pp],input[data-pq],input[data-tb],input[data-eqn]') ||
  (e?.matches?.('input[data-c]') && e.dataset.c.split('.')[1] in COLU);
const focusKey = el => {
  for (const a of ['p', 's', 'pp', 'pq', 'c', 'tb', 'n', 'b', 'eq'])
    if (el?.dataset?.[a] !== undefined) return `[data-${a}="${CSS.escape(el.dataset[a])}"]`;
  return null;
};
const pageInputs = () => [...$('#page').querySelectorAll('input:not([type=checkbox]):not(:disabled),select:not(:disabled)')];
function showTip(anchor, html, below = true) {
  const t = $('#tip');
  t.innerHTML = html;
  t.hidden = false;
  const r = anchor.getBoundingClientRect(),
    w = t.offsetWidth;
  t.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + 'px';
  t.style.top = (below ? r.bottom + 6 : r.top - t.offsetHeight - 6) + 'px';
}
const hideTip = () => {
  $('#tip').hidden = true;
};
function bindSmartInputs(pg) {
  pg.addEventListener('focusin', e => {
    if (e.target.matches('input')) e.target._orig = e.target.value;
  });
  pg.addEventListener('focusout', e => {
    if (isNumIn(e.target)) hideTip();
  });
  pg.addEventListener('input', e => {
    const el = e.target;
    if (!isNumIn(el)) return;
    const s = el.value.trim();
    if (!s || /^[−-]?\d+(?:[.,]\d+)?$/.test(s)) {
      hideTip();
      el.classList.remove('inv');
      return;
    }
    const u = unitOf(el),
      v = parseQty(s, u);
    el.classList.toggle('inv', v === null);
    showTip(el, v === null ? 'Не понял значение: выражение или единица не распознаны' : `= <b>${plain(v, 3)}</b> ${esc(u)}`);
  });
  pg.addEventListener('keydown', e => {
    const el = e.target;
    if (!el.matches('input,select') || e.ctrlKey || e.altKey) return;
    if (e.key === 'Escape' && el._orig !== undefined && el.matches('input')) {
      el.value = el._orig;
      el.classList.remove('inv');
      hideTip();
      e.stopPropagation();
      el.blur();
      return;
    }
    // Tab после правки: страница перерисуется, и браузер потерял бы место — переход, как по Enter
    const tab = e.key === 'Tab' && el._orig !== undefined && el.value !== el._orig;
    if ((e.key === 'Enter' && !el.matches('textarea')) || tab) {
      const list = pageInputs(),
        nk = focusKey(list[list.indexOf(el) + (tab && e.shiftKey ? -1 : 1)]);
      if (tab && !nk) return;
      e.preventDefault();
      el.blur();
      if (nk) {
        const n = $('#page').querySelector(nk);
        n?.focus();
        n?.select?.();
      }
      return;
    }
    if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && isNumIn(el)) {
      const v = parseQty(el.value, unitOf(el));
      if (v === null) return;
      e.preventDefault();
      const d = (String(el.value).split(/[.,]/)[1] || '').replace(/\D.*$/, '').length,
        step = 10 ** -d * (e.shiftKey ? 10 : 1);
      el.value = plain(v + (e.key === 'ArrowUp' ? step : -step), d);
      el.dispatchEvent(new Event('change'));
      const n = $('#page').querySelector(focusKey(el));
      if (n && n !== document.activeElement) n.focus();
    }
  });
}

/* ---------- отмена, повтор и журнал правок ---------- */
const snap = () => {
  const {log, review, versions, tasks, calcSnap, ...rest} = D();
  return JSON.stringify(rest);
};
function flat(o, pre = '', out = {}) {
  if (o && typeof o === 'object') {
    for (const [k, v] of Object.entries(o)) flat(v, pre ? `${pre}.${k}` : k, out);
  } else out[pre] = o;
  return out;
}
const CIRC_COL = {
  name: 'наименование',
  q: 'нагрузка, кВт',
  t1: 't подачи',
  t2: 't обратки',
  dp: 'Δp системы, кПа',
  h: 'отметка, м',
  v: 'объём, л',
  pa: 'Pдоп, МПа',
  pipes: 'трубы',
  conn: 'присоединение',
  hx: 'теплообменники',
  pump: 'насосы',
  type: 'тип',
  id: 'обозначение',
};
const EQ_NAME = {
  MARKA: 'марка',
  ZAVOD: 'изготовитель',
  MASSA: 'масса',
  PRIM: 'примечание',
  INFO: 'сведения',
  F: 'F',
  G: 'Q',
  H: 'H',
  N: 'N',
  KVS: 'Kvs',
  DN: 'DN',
  DP_SET: 'уставка',
  PSET: 'Pнастр',
  V: 'V',
  DIAP: 'шкала',
  PREDV: 'предварительный подбор',
  PODTV: 'подтверждение изготовителя',
  CAT: 'из каталога',
  NOM: 'номинал Q:H',
  QH: 'характеристика',
  Z: 'z',
  GAB: 'габариты',
};
function pathLabel(p, d, idx) {
  const ks = p.split('.');
  if (ks[0] === 'circuits') return `${d.circuits[+ks[1]]?.id || 'Контур'} · ${CIRC_COL[ks[2]] || ks[2]}`;
  if (ks[0] === 'equipment') return `Подбор ${ks[1]}.${ks[2]} · ${EQ_NAME[ks[3]] || ks[3]}`;
  if (ks[0] === 'dec') return `Решение ${ks[1]}.${ks[2]}`;
  if (p === 'gvs.on') return 'ГВС в этом ИТП';
  if (ks[0] === 'shifts') return 'Положение на схеме';
  if (ks[0] === 'room') return 'Помещение ИТП';
  if (ks[0] === 'pipeDn') return `DN трубы ${p.split('.').slice(1).join('.').split('|')[0]}`;
  if (ks[0] === 'pipeLen') return `Длина трубы ${p.split('.').slice(1).join('.').split('|')[0]}`;
  if (ks[0] === 'edits') return 'Арматура на схеме';
  if (ks[0] === 'ownReg') return `Свой режим ${+ks[1] + 1}`;
  if (ks[0] === 'meters') return 'Диапазон расходомера';
  if (ks[0] === 'revisions') return 'Изменение после выпуска';
  if (ks[0] === 'tu' && ks[1] === 'table') return `График ТСО, строка ${+ks[2] + 1}`;
  const f = (idx || fieldIndex()).find(x => x.path === p || p.startsWith(x.path + '.'));
  if (f) return f.label + (/\.\d$/.test(p) && f.path !== p ? ` (${['расч.', 'мин.', 'макс.'][+ks.at(-1)]})` : '');
  return p;
}
const show = v =>
  v === null || v === undefined || v === ''
    ? '—'
    : typeof v === 'number'
      ? plain(v, 3)
      : typeof v === 'boolean'
        ? v
          ? 'да'
          : 'нет'
        : String(v);
function logDiff(a, b, why) {
  const out = [];
  if (a.circuits.length !== b.circuits.length) {
    const ia = new Set(a.circuits.map(c => c.id)),
      ib = new Set(b.circuits.map(c => c.id));
    for (const c of b.circuits) if (!ia.has(c.id)) out.push({w: `Контур ${c.id} «${c.name}»`, a: '—', b: 'добавлен'});
    for (const c of a.circuits) if (!ib.has(c.id)) out.push({w: `Контур ${c.id} «${c.name}»`, a: 'был', b: 'удалён'});
  }
  const fa = flat(a),
    fb = flat(b),
    keys = new Set([...Object.keys(fa), ...Object.keys(fb)]),
    idx = fieldIndex(),
    skipC = out.length > 0;
  let docs = false;
  for (const k of keys) {
    if (fa[k] === fb[k] || (skipC && k.startsWith('circuits.'))) continue;
    if (k.startsWith('docs.')) {
      docs = true; // ссылки и отметки о документах: одна запись на действие, без адресов
      continue;
    }
    if (k.startsWith('checked.')) {
      out.push({w: why || 'Проверка параметров', a: fa[k] ? 'проверено' : '—', b: fb[k] ? 'проверено' : '—'});
      continue;
    }
    out.push({w: pathLabel(k, fa[k] === undefined ? b : a, idx), a: show(fa[k]), b: show(fb[k])});
  }
  if (docs) out.push({w: why || 'Документы изготовителей', a: '—', b: 'изменено'});
  if (!out.length) return;
  const t = Date.now(),
    r = S.role === 'gip' ? 'ГИП' : 'Инженер',
    log = D().log;
  if (out.length > 6)
    log.push({
      t,
      r,
      w: why || 'Изменения',
      a: '',
      b: `${out.length} знач.: ${out
        .slice(0, 4)
        .map(x => x.w)
        .join('; ')}…`,
    });
  else for (const x of out) log.push({t, r, ...x, ...(why ? {y: why} : {})});
  if (log.length > 500) log.splice(0, log.length - 500);
}
function resetHistory() {
  S.undo = [];
  S.redo = [];
  S.cur = snap();
  S.prevGen = null;
}
function travel(from, to, label) {
  if (approved() || !from.length) return;
  const prev = from.pop();
  to.push(S.cur);
  const {log, review, versions, tasks, calcSnap} = D(),
    was = JSON.parse(S.cur);
  S.d = {...JSON.parse(prev), log, review, versions, tasks, calcSnap};
  logDiff(was, JSON.parse(prev), label);
  S.cur = prev;
  S.dirty = true;
  S.exportRes = S.olRes = null;
  scheduleGen();
  render();
  toast(label);
}
const undo = () => travel(S.undo, S.redo, 'Отменено');
const redo = () => travel(S.redo, S.undo, 'Повторено');
function openLog() {
  const L = D().log.slice().reverse();
  let day = '';
  $('#dT').textContent = 'Журнал правок';
  $('#dB').innerHTML =
    `<p class="sub" style="margin-top:0">Версия ${D().ver}. Хранится в файле проекта, последние 500 правок. Ctrl+Z — отменить, Ctrl+Y — повторить.</p>` +
    (L.length
      ? L.map(x => {
          const dt = new Date(x.t),
            d = dt.toLocaleDateString('ru-RU'),
            h = dt.toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit'});
          const head = d !== day ? `<div class="lgd">${d}</div>` : '';
          day = d;
          return `${head}<div class="lg"><span class="sub">${h}</span><div><div>${esc(x.w)}</div><div class="sub">${esc(x.r)}${x.y ? ' · ' + esc(x.y) : ''}</div></div><span class="lv">${x.a ? `${esc(x.a)} → ` : ''}<b>${esc(x.b)}</b></span></div>`;
        }).join('')
      : '<p class="muted">Правок пока нет.</p>');
  $('#drawer').classList.add('open');
}

/* ---------- предупреждения у поля ---------- */
const pathOf = html => {
  const m = /data-(p|s|n|b|pp|pq)="([^"]+)"/.exec(html);
  if (!m) return '';
  return m[1] === 'pp' ? 'tu.' + m[2].split('.')[0] : m[1] === 'pq' ? 'tu.' + m[2] : m[2];
};
function warnPath(w, module) {
  const ci = id => D().circuits.findIndex(c => c.id === id);
  const cid = /^Контур (C\d+)/.exec(w)?.[1] || (module && /^C\d+$/.test(module) ? module : null);
  if (cid && ci(cid) >= 0) {
    const i = ci(cid);
    if (/возврат/i.test(w)) return `circuits.${i}.t2`;
    if (/предохранительн|Бак|выше допустимого/.test(w)) return `circuits.${i}.pa`;
    if (/ниже статики/.test(w)) return `circuits.${i}.h`;
    if (/сопротивления системы/.test(w)) return `circuits.${i}.dp`;
    if (/рисоединен/.test(w)) return `circuits.${i}.conn`;
  }
  const z2 = module === 'GVS2' || w.startsWith(D().gvs.z2.name);
  if (/напора ХВС/.test(w)) return z2 ? 'gvs.z2.hreq' : 'gvs.hcw';
  if (/давления от насосной/.test(w)) return 'gvs.z2.extP';
  if (/расход от насосной/.test(w)) return 'gvs.z2.extG';
  if (/обратн\S* вод\S* отопления|I ступень/.test(w)) return 'cfg.tGvsRet';
  if (/располагаемого напора/.test(w)) return 'tu.p1';
  return null;
}
function fieldIssues() {
  const m = {},
    add = (p, l, t) => {
      const a = (m[p] ||= []);
      if (!a.some(x => x[1] === t)) a.push([l, t]);
    };
  for (const [l, , p, , path] of checks()) if (path && (l === 'e' || l === 'w')) add(path, l, p);
  const g = S.gen;
  if (g.state === 'ok') {
    for (const e of g.pick?.elements || [])
      for (const w of e.calc?.warnings || []) {
        const p = warnPath(w, e.module);
        if (p) add(p, 'w', w);
      }
    for (const w of g.calcWarnings || []) {
      const p = warnPath(w);
      if (p) add(p, 'w', w);
    }
  }
  for (const r of D().review) if (r.target.type === 'field' && r.status !== 'accepted') add(r.target.path, 'r', `Замечание ГИП: ${r.text}`);
  return m;
}

/* ---------- источник значения: сноска с пунктом нормы ---------- */
function refText(path, src) {
  const d = D();
  const R = {
    'project.tout': `<b>СП 131.13330.2025</b>, табл. 5.1 — температура воздуха наиболее холодной пятидневки обеспеченностью 0,92, г. ${esc(d.project.city)}. Можно уточнить вручную.`,
    'project.city': 'Город задаёт расчётную температуру наружного воздуха по <b>СП 131.13330.2025</b>, табл. 5.1.',
    'gvs.th': '<b>СанПиН 1.2.3685-21</b>: температура горячей воды в местах водоразбора — не ниже 60 °C и не выше 75 °C.',
    'gvs.tcw': 'Принято по умолчанию: 5 °C зимой и 15 °C летом, если нет данных водоканала. Уточните по ТУ водоканала.',
  };
  if (R[path]) return R[path];
  if (src === 'tu')
    return `<b>Технические условия</b> ${esc(d.project.tuNo || '— номер не указан')}${d.project.tso ? `, ${esc(d.project.tso)}` : ''}. Номер и дата ТУ — на шаге «Объект и ТУ».`;
  if (src === 'cfg') return '<b>Настройка расчёта</b> — общая для проекта, меняется на шаге «Расчёт». Щелчок по метке — перейти.';
  if (src === 'calc') return 'Расчёт по исходным данным проекта. Формула — в подписи поля и в подсказке к значению.';
  if (src === 'pre') return 'Предварительная оценка: уточняется при подборе оборудования.';
  if (src === 'ref') return 'Справочное значение; можно уточнить вручную.';
  if (src === 'pick') return 'Данные подобранного оборудования — шаг «Подбор».';
  return '';
}
document.addEventListener('mouseover', e => {
  const c = e.target.closest?.('[data-refs]');
  if (c) {
    const t = refText(c.dataset.refp, c.dataset.refs);
    if (t) showTip(c, t);
  } else if (!e.target.closest?.('#tip') && !isNumIn(document.activeElement)) hideTip();
});

/* ---------- прогресс шагов ---------- */
const filled = v => v !== '' && v !== null && v !== undefined && v !== false && !(typeof v === 'number' && !Number.isFinite(v));
function stepProgress(k) {
  const d = D(),
    g = d.gvs,
    z = g.z2;
  const req = {
    object: [
      d.project.code,
      d.project.name,
      d.project.addr,
      d.project.tout,
      d.tu.p1[0],
      d.tu.p2[0],
      d.tu.tau1,
      d.tu.tau2,
      d.tu.qHeat,
      ...(hasGvs() ? [d.tu.qGvs] : []),
      d.tu.brk,
    ],
    circuits: d.circuits.length
      ? d.circuits.flatMap(c => [c.name, c.q, c.t1, c.t2, c.dp, c.h, c.v, String(c.pipes).split('/').length === 2])
      : [false],
    gvs: hasGvs() && [
      g.qmax,
      g.qavg,
      g.th,
      g.tcw,
      g.hcw,
      g.hreq,
      ...(g.zones === 2 ? [z.qmax, z.hreq, ...(z.booster === 'external' ? [z.extP, z.extG] : [])] : []),
    ],
  }[k];
  if (k === 'gvs' && !hasGvs()) return 1;
  if (req) return req.filter(filled).length / req.length;
  if (k === 'pick') {
    const sp = S.gen.state === 'ok' ? S.gen.spec.filter(r => r.block) : [];
    return sp.length ? sp.filter(r => r.status === 'ok').length / sp.length : 0;
  }
  return null;
}
function ring(n, p, done) {
  if (done) return '<span class="d ok" aria-label="готово">✓</span>';
  if (p === null) return `<span class="d">${n}</span>`;
  return `<span class="d rg" title="Заполнено ${Math.round(p * 100)} %"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10.25"/><circle cx="12" cy="12" r="10.25" class="fg" stroke-dasharray="${(p * 64.4).toFixed(1)} 64.4"/></svg><i>${n}</i></span>`;
}
