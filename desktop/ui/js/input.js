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
const pageInputs = () => [
  ...$('#page').querySelectorAll('input:not([type=checkbox]):not(:disabled),select:not(:disabled),textarea[data-line]:not(:disabled)'),
];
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
    if (e.target.matches('input,textarea[data-line]')) e.target._orig = e.target.value;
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
    if (!el.matches('input,select,textarea[data-line]') || e.ctrlKey || e.altKey) return;
    if (e.key === 'Escape' && el._orig !== undefined && !el.matches('select')) {
      el.value = el._orig;
      el.classList.remove('inv');
      hideTip();
      e.stopPropagation();
      el.blur();
      return;
    }
    // Tab после правки: страница перерисуется, и браузер потерял бы место — переход, как по Enter
    const tab = e.key === 'Tab' && el._orig !== undefined && el.value !== el._orig;
    if (e.key === 'Enter' || tab) {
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
  if (ks[0] === 'equipment') return `Подбор ${ks[1]}.${ks[2]} · ${EQ_NAME[ks[3]] || ks[3]}`; // сравнение версий
  if (ks[0] === 'dec')
    return `Решение: ${decisions().find(x => x.k === `${ks[1]}.${ks[2]}`)?.n || ks[2]}${{c: ', пояснение', at: ', дата'}[ks[3]] || ''}`;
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
/** Правка оборудования — одной строкой на позицию: «Насос поз. 3: — → RV 65-160/2», а не девятью значениями. */
function eqLog(key, a, b) {
  const x = a.equipment[key] || {},
    y = b.equipment[key] || {},
    r = S.gen.state === 'ok' ? rowByKey(key) : null,
    w = r ? `${r.name.replace(/ [A-Z]*=?\d.*$/, '')}, поз. ${r.pos}` : `Подбор ${key}`;
  if ((x.MARKA || '') !== (y.MARKA || '')) return [{w, a: x.MARKA || '—', b: y.MARKA || 'марка снята'}];
  return [...new Set([...Object.keys(x), ...Object.keys(y)])]
    .filter(c => x[c] !== y[c] && !['PREDV', 'CAT'].includes(c))
    .map(c => ({w: `${w} · ${EQ_NAME[c] || c}`, a: show(x[c]), b: show(y[c])}));
}
const ROOM_LOG = {l: 'длина', b: 'ширина', h: 'высота', doors: 'двери', inlet: 'ввод', obstacles: 'препятствия', pipes: 'трасса трубы'};
/** Помещение: размеры — числами, предметы — по имени, без координат каждого закреплённого соседа. */
function roomLog(a, b) {
  if (!a || !b)
    return [{w: 'Помещение ИТП', a: a ? 'было' : '—', b: b ? `${plain(b.l, 2)} × ${plain(b.b, 2)} × ${plain(b.h, 2)} м` : 'убрано'}];
  const out = [],
    same = k => JSON.stringify(a[k] ?? null) === JSON.stringify(b[k] ?? null);
  for (const [k, n] of Object.entries(ROOM_LOG))
    if (!same(k))
      out.push({
        w: `Помещение: ${n}`,
        a: typeof b[k] === 'number' ? show(a[k]) : '',
        b: typeof b[k] === 'number' ? show(b[k]) : 'изменено',
      });
  if (!same('items')) {
    const was = S.gen.room?.items || [],
      moved = [...new Set([...Object.keys(a.items || {}), ...Object.keys(b.items || {})])].filter(k => {
        const p = b.items?.[k],
          q = a.items?.[k],
          at = was.find(x => x.key === k);
        if (p && !q && at && p.x === at.x && p.y === at.y && !p.l && !p.b && !p.h) return false; // закреплён там, где стоял
        return JSON.stringify(p) !== JSON.stringify(q);
      });
    const nm = moved.map(k => was.find(x => x.key === k)?.name || k);
    out.push({
      w: 'Помещение: расстановка',
      a: '',
      b: nm.length ? `${nm.slice(0, 2).join(', ')}${nm.length > 2 ? ` и ещё ${nm.length - 2}` : ''}` : 'закреплена',
    });
  }
  return out;
}
/** Что изменилось между двумя состояниями — строками, понятными без знания устройства файла. */
function diffRows(a, b, why = '') {
  const out = [];
  if (a.circuits.length !== b.circuits.length) {
    const ia = new Set(a.circuits.map(c => c.id)),
      ib = new Set(b.circuits.map(c => c.id));
    for (const c of b.circuits) if (!ia.has(c.id)) out.push({w: `Контур ${c.id} «${c.name}»`, a: '—', b: 'добавлен'});
    for (const c of a.circuits) if (!ib.has(c.id)) out.push({w: `Контур ${c.id} «${c.name}»`, a: 'был', b: 'удалён'});
  }
  const skipC = out.length > 0,
    order = L => L.map(c => c.id).join(', ');
  if (!skipC && order(a.circuits) !== order(b.circuits)) {
    out.push({w: 'Порядок контуров', a: order(a.circuits), b: order(b.circuits)});
    b = {...b, circuits: a.circuits.map(c => b.circuits.find(x => x.id === c.id))};
  }
  for (const k of new Set([...Object.keys(a.equipment), ...Object.keys(b.equipment)]))
    if (JSON.stringify(a.equipment[k]) !== JSON.stringify(b.equipment[k])) out.push(...eqLog(k, a, b));
  if (JSON.stringify(a.room) !== JSON.stringify(b.room)) out.push(...roomLog(a.room, b.room));
  const fa = flat({...a, equipment: 0, room: 0}),
    fb = flat({...b, equipment: 0, room: 0}),
    idx = fieldIndex(),
    once = (w, x = 'изменено') => ({w, a: '', b: x});
  for (const k of new Set([...Object.keys(fa), ...Object.keys(fb)])) {
    if (fa[k] === fb[k] || (skipC && k.startsWith('circuits.')) || /^dec\..*\.at$/.test(k)) continue;
    const top = k.split('.')[0];
    if (top === 'docs') out.push(once(why || 'Документы изготовителей'));
    else if (top === 'asks') out.push(once('Вопросы смежникам'));
    else if (top === 'shifts') out.push(once('Положение на схеме'));
    else if (top === 'edits') out.push(once('Арматура на схеме'));
    else if (top === 'meters') out.push(once('Диапазон расходомера'));
    else if (top === 'agreed') out.push(once(`Возврат ${k.split('.')[1]}, согласование с ТСО`, fb[k] === undefined ? 'снято' : 'записано'));
    else if (top === 'checked') out.push({w: why || 'Проверка параметров', a: fa[k] ? 'проверено' : '—', b: fb[k] ? 'проверено' : '—'});
    else out.push({w: pathLabel(k, fa[k] === undefined ? b : a, idx), a: show(fa[k]), b: show(fb[k])});
  }
  const seen = new Set();
  return out.filter(x => {
    const s = [x.w, x.a, x.b].join('|');
    return !seen.has(s) && seen.add(s);
  });
}
function logDiff(a, b, why) {
  const out = diffRows(a, b, why);
  if (!out.length) return;
  const t = Math.max(Date.now(), (S.moments.at(-1)?.t || 0) + 1),
    r = S.role === 'gip' ? 'ГИП' : 'Инженер',
    log = D().log;
  if (out.length > 6) {
    const what = [...new Set(out.map(x => x.w))];
    log.push({t, r, w: why || 'Изменено сразу несколько значений', a: '', b: '', l: what.slice(0, 12), n: what.length});
  } else for (const x of out) log.push({t, r, ...x, ...(why ? {y: why} : {})});
  if (log.length > 500) log.splice(0, log.length - 500);
  // состояние после правки: к нему можно вернуться из журнала, пока программа открыта
  S.moments.push({t, s: JSON.stringify(b)});
  if (S.moments.length > 100) S.moments.splice(1, 1); // первое — проект, каким его открыли
}
function resetHistory() {
  S.undo = [];
  S.redo = [];
  S.cur = snap();
  S.moments = [{t: Date.now(), s: S.cur}];
  S.prevGen = null;
}
/** Данные — из снимка; журнал, замечания, версии и задания остаются нынешними. */
function toSnap(s, label) {
  const {log, review, versions, tasks, calcSnap} = D(),
    was = JSON.parse(S.cur);
  S.d = {...JSON.parse(s), log, review, versions, tasks, calcSnap};
  logDiff(was, JSON.parse(s), label);
  S.cur = s;
  S.dirty = true;
  S.exportRes = S.olRes = null;
  scheduleGen();
  render();
  toast(label);
}
function travel(from, to, label) {
  if (approved() || !from.length) return;
  const prev = from.pop();
  to.push(S.cur);
  toSnap(prev, label);
}
const undo = () => travel(S.undo, S.redo, 'Отменено');
const redo = () => travel(S.redo, S.undo, 'Повторено');
/** Вернуть проект к моменту из журнала. Сам возврат — обычная правка: отменяется Ctrl+Z. */
function goMoment(t) {
  const m = S.moments.find(x => x.t === t);
  if (!m || approved() || m.s === S.cur) return;
  S.undo.push(S.cur);
  S.redo = [];
  toSnap(
    m.s,
    `Возврат к ${m === S.moments[0] ? 'началу работы' : new Date(t).toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit', second: '2-digit'})}`,
  );
  openLog();
}
const logRow = x =>
  `<div>${esc(x.w)}${x.n ? ` <span class="sub">· значений ${x.n}</span>` : ''}</div>${x.l ? `<div class="sub">${x.l.map(esc).join('; ')}${x.n > x.l.length ? ` и ещё ${x.n - x.l.length}` : ''}</div>` : ''}`;
const logVal = x => (x.b ? `<span class="lv">${x.a ? `${esc(x.a)} → ` : ''}<b>${esc(x.b)}</b></span>` : '<span></span>');
function openLog() {
  let day = '';
  const groups = [];
  for (const x of D().log.slice().reverse())
    if (groups.at(-1)?.t === x.t) groups.at(-1).L.push(x);
    else groups.push({t: x.t, L: [x]});
  const first = S.moments[0],
    back = m =>
      approved()
        ? ''
        : m.s === S.cur
          ? '<span class="pill p-ok">сейчас</span>'
          : `<button class="link" data-moment="${m.t}">вернуть сюда</button>`;
  $('#dT').textContent = 'Журнал правок';
  $('#dB').innerHTML =
    `<p class="sub" style="margin-top:0">Версия ${D().ver}. Хранится в файле проекта, последние 500 правок. «Вернуть сюда» — к состоянию после правки, пока программа открыта; сам возврат отменяется Ctrl+Z.</p>` +
    (groups.length
      ? groups
          .map(g => {
            const dt = new Date(g.t),
              d = dt.toLocaleDateString('ru-RU'),
              m = S.moments.find(x => x.t === g.t),
              head = d !== day ? `<div class="lgd">${d}</div>` : '';
            day = d;
            return `${head}<div class="lgg"><div class="lgt"><span class="sub">${dt.toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit'})} · ${esc(g.L[0].r)}${g.L[0].y ? ` · ${esc(g.L[0].y)}` : ''}</span>${m ? back(m) : ''}</div>${g.L.map(x => `<div class="lg2"><div>${logRow(x)}</div>${logVal(x)}</div>`).join('')}</div>`;
          })
          .join('')
      : '<p class="muted">Правок пока нет.</p>') +
    (groups.length && S.moments.length > 1
      ? `<div class="lgg"><div class="lgt"><span class="sub">Начало работы</span>${back(first)}</div></div>`
      : '');
  $('#dB')
    .querySelectorAll('[data-moment]')
    .forEach(b => {
      b.onclick = () => goMoment(+b.dataset.moment);
    });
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
/** Обязательные поля шага: [путь, значение]. */
function stepFields(k) {
  const d = D(),
    of = L => L.map(p => [p, getPath(p)]);
  if (k === 'object')
    return [
      ...of(['project.code', 'project.name', 'project.addr', 'project.tout']),
      ['tu.p1', d.tu.p1[0]],
      ['tu.p2', d.tu.p2[0]],
      ...of(['tu.tau1', 'tu.tau2', 'tu.qHeat', ...(hasGvs() ? ['tu.qGvs'] : []), 'tu.brk']),
    ];
  if (k === 'circuits')
    return d.circuits.flatMap((c, i) => [
      ...['name', 'q', 't1', 't2', 'dp', 'h', 'v'].map(x => [`circuits.${i}.${x}`, c[x]]),
      [`circuits.${i}.pipes`, String(c.pipes).split('/').length === 2],
    ]);
  if (k === 'gvs' && hasGvs())
    return of([
      ...['qmax', 'qavg', 'th', 'tcw', 'hcw', 'hreq'].map(x => `gvs.${x}`),
      ...(d.gvs.zones === 2 ? ['qmax', 'hreq', ...(d.gvs.z2.booster === 'external' ? ['extP', 'extG'] : [])].map(x => `gvs.z2.${x}`) : []),
    ]);
  return [];
}
function stepProgress(k) {
  if (k === 'gvs' && !hasGvs()) return 1;
  const req = stepFields(k);
  if (req.length) return req.filter(x => filled(x[1])).length / req.length;
  if (k === 'circuits') return 0;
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
