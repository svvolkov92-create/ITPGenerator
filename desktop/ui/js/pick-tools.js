/* «Подбор»: принять рекомендованное одним окном, поиск и отбор строк, сравнение моделей таблицей. */
'use strict';
/* ---------- рекомендованное по всем каталогам ---------- */
const PICK_SRC = [
  ['hx', loadHx, () => S.hx],
  ['pmp', loadPmp, () => S.pmp],
  ['vlv', loadVlv, () => S.vlv],
  ['fit', loadFit, () => S.fit],
];
const picksReady = () => S.gen.state === 'ok' && PICK_SRC.every(([, , get]) => get()?.at === S.gen.at);
/** Дождаться подбора по всем каталогам для показанной схемы. */
async function waitPicks() {
  for (let n = 0; n < 300; n++) {
    if (S.gen.state === 'error') return false;
    if (picksReady()) return true;
    if (S.gen.state === 'ok' && !genBusy && !genTimer) for (const [, load] of PICK_SRC) load();
    await new Promise(r => setTimeout(r, 100));
  }
  return false;
}
/** Что можно принять: позиции без марки (или с устаревшей), для которых в каталоге есть рекомендация. */
function recList() {
  if (!picksReady()) return null;
  const out = [],
    free = x => !x.marka || (x.predv && !x.done);
  let none = 0;
  const add = (g, x, m, model, sub, run) => {
    if (m && m.model === x.marka) return;
    if (m) out.push({g, pos: x.pos, title: x.title, model, sub, run: () => run(x, m)});
    else none++;
  };
  for (const x of S.hx.items.filter(free)) {
    const m = x.models.find(q => q.best);
    add(
      'Теплообменники',
      x,
      m,
      m?.model,
      m && `${S.hx.vendor} · ${m.n} пл. · ${fmt(m.area, 2)} м² при нужных ${fmt(x.f_need, 2)}`,
      applyHx,
    );
  }
  const vend = [...PMP_VEND].sort((a, b) => (b === WS.pick.pump) - (a === WS.pick.pump));
  for (const x of S.pmp.items.filter(x => x.ready && free(x))) {
    const m = vend.map(v => x.models.find(q => q.best && q.vendor === v)).find(Boolean);
    add('Насосы', x, m, m?.model, m && `${m.vendor} · ${plain(m.n, 2)} кВт · ${PMP_V[m.verdict]}`, applyPmp);
  }
  for (const x of S.vlv.items.filter(x => x.ready && free(x))) {
    const m = x.models.find(q => q.best);
    add(
      'Клапаны и регулятор перепада',
      x,
      m,
      m?.model,
      m && `${m.vendor} · DN ${m.dn}${m.kvs ? ` · Kvs ${plain(m.kvs, 2)}` : ''}`,
      applyVlv,
    );
  }
  for (const x of fitOpen(S.fit.items)) {
    const m = fitBest(x);
    add('Арматура, приборы и баки', x, m, m?.model, m && `${m.vendor} · ${x.qty} шт.${m.ask ? ` · ${m.ask}` : ''}`, applyFit);
  }
  return {items: out, none};
}
async function openAccept() {
  if (approved()) return toast('Версия утверждена — подбор не меняется');
  if (!picksReady()) toast('Подбираю по каталогам…', 30000);
  if (!(await waitPicks())) return toast('Подбор недоступен: схема не собрана', 5000);
  $('#toast').hidden = true;
  const {items: L, none} = recList(),
    at = S.gen.at;
  if (!L.length)
    return toast(
      none ? `Подходящих моделей в каталогах нет, позиций: ${none} — по опросным листам` : 'Всё, что есть в каталогах, уже принято',
      6000,
    );
  const groups = [...new Set(L.map(x => x.g))];
  const b = modal(
    `<div class="mh"><h2>Принять рекомендованное</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">Подбор предварительный, до ответа изготовителей. Снимите отметку с того, что подберёте сами. Отменить всё сразу — Ctrl+Z.${none ? ` Без подходящей модели в каталогах — ${none}: они пойдут в опросные листы.` : ''}</p>
    <table class="itab act"><thead><tr><th></th><th class="r">Поз.</th><th>Назначение</th><th>Модель</th></tr></thead><tbody>
    ${groups
      .map(
        (g, k) =>
          `<tr class="sec"><td><input type="checkbox" checked data-accg="${k}" aria-label="${esc(g)}: все"></td><td colspan="3">${esc(g)} · ${L.filter(x => x.g === g).length}</td></tr>${L.map((x, i) => (x.g === g ? `<tr><td><input type="checkbox" checked data-acc="${i}" data-accof="${k}" aria-label="Поз. ${esc(x.pos)}"></td><td class="r">${esc(x.pos ?? '—')}</td><td>${esc(x.title)}</td><td><b>${esc(x.model)}</b><div class="sub">${esc(x.sub)}</div></td></tr>` : '')).join('')}`,
      )
      .join('')}</tbody></table></div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="accOk">Принять: ${L.length}</button></div>`,
    true,
  );
  const box = [...b.querySelectorAll('[data-acc]')],
    ok = b.querySelector('#accOk');
  b.onchange = e => {
    const g = e.target.dataset.accg;
    if (g !== undefined) for (const x of box) if (x.dataset.accof === g) x.checked = e.target.checked;
    b.querySelectorAll('[data-accg]').forEach(q => {
      const of = box.filter(x => x.dataset.accof === q.dataset.accg);
      q.checked = of.every(x => x.checked);
      q.indeterminate = !q.checked && of.some(x => x.checked);
    });
    const n = box.filter(x => x.checked).length;
    ok.textContent = `Принять: ${n}`;
    ok.disabled = !n;
  };
  ok.focus();
  ok.onclick = () => {
    closeModal();
    if (S.gen.at !== at) return toast('Схема пересобралась, пока окно было открыто — откройте его ещё раз', 5000);
    const chosen = box.filter(x => x.checked).map(x => L[+x.dataset.acc]);
    for (const x of chosen) x.run();
    touch(true, `Принято рекомендованное: ${chosen.length}`);
    toast(`Принято моделей: ${chosen.length}. Отменить — Ctrl+Z`, 5000);
  };
}
document.addEventListener('click', e => {
  if (e.target.closest('[data-accept]')) openAccept();
});
function recBtn() {
  const n = recList()?.items.length;
  return `<button class="btn pri" id="bRec" data-accept${approved() || n === 0 ? ' disabled' : ''} title="Рекомендуемые модели из всех каталогов — одним списком с отметками">${n === 0 ? 'Рекомендованное принято' : `Принять рекомендованное${n ? `: ${n}` : ''}…`}</button>`;
}

/* ---------- поиск и отбор ---------- */
const PICK_ST = {all: 'Все', no: 'Не принято', yes: 'Принято'};
const pkActive = () => S.step === 'pick' && (!!S.pkQ?.trim() || (S.pkSt || 'all') !== 'all');
const pickBar = () =>
  `<div class="pkbar" role="search"><input class="inp" id="pkQ" type="search" data-free placeholder="Поиск: DN50, насос, 23" aria-label="Поиск по подбору" value="${esc(S.pkQ || '')}"><div class="chips">${Object.entries(
    PICK_ST,
  )
    .map(([k, t]) => `<button class="chip ${(S.pkSt || 'all') === k ? 'on' : ''}" data-pkst="${k}">${t}</button>`)
    .join('')}</div><span class="sub" id="pkN" role="status"></span><span style="flex:1"></span>${foldAll()}</div>`;
const pkNorm = s => normq(String(s).replace(/(dn|kvs)\s*(?=\d)/gi, '$1'));
/** Текст строки, по которому её ищут: без моделей, которые лежат в списке, но не выбраны. */
function pkText(tr) {
  const sel = tr.querySelector('select');
  return pkNorm([...tr.cells].map(td => (td.contains(sel) ? sel?.selectedOptions[0]?.textContent || '' : td.textContent)).join(' '));
}
/** Спрятать строки, не подходящие под отбор; пустые группы и блоки — тоже. */
function pickApply() {
  if (S.step !== 'pick') return;
  const pg = $('#page'),
    on = pkActive(),
    rows = [...pg.querySelectorAll('tr[data-ppos]')],
    toks = pkNorm(S.pkQ || '')
      .split(' ')
      .filter(Boolean),
    st = S.pkSt || 'all',
    known = new Set(rows.flatMap(tr => tr.dataset.ppos.split(','))),
    seen = new Set();
  const fits = tr => {
    if (st !== 'all' && (tr.dataset.acc === '1') !== (st === 'yes')) return false;
    const text = toks.length ? pkText(tr) : '';
    return toks.every(t => (/^\d+$/.test(t) && known.has(t) ? tr.dataset.ppos.split(',').includes(t) : text.includes(t)));
  };
  for (const tr of rows) {
    const ok = !on || fits(tr);
    tr.hidden = !ok;
    for (let n = tr.nextElementSibling; n?.matches('.pe,.cmpr'); n = n.nextElementSibling) n.hidden = !ok;
    if (ok) for (const p of tr.dataset.ppos.split(',')) seen.add(p);
  }
  pg.querySelectorAll('tr.sec').forEach(h => {
    let any = !on;
    for (let n = h.nextElementSibling; n && !n.matches('.sec'); n = n.nextElementSibling) any ||= n.matches('[data-ppos]') && !n.hidden;
    h.hidden = !any;
  });
  pg.querySelectorAll('section.card.fold').forEach(c => {
    c.hidden = on && !c.querySelector('tr[data-ppos]:not([hidden])');
  });
  $('#pkN').textContent = on ? (seen.size ? `найдено позиций: ${seen.size}` : 'ничего не найдено') : '';
  const b = $('#bRec');
  if (b) b.outerHTML = recBtn();
}
function bindPickBar(pg) {
  const q = pg.querySelector('#pkQ');
  if (!q) return;
  const redo = was => {
    if (was === pkActive()) return pickApply();
    renderPage(); // отбор раскрывает свёрнутые блоки
    if (document.activeElement !== $('#pkQ') && S.pkFocus) $('#pkQ').focus();
  };
  q.oninput = () => {
    const was = pkActive(),
      at = q.selectionStart;
    S.pkQ = q.value;
    S.pkFocus = true;
    redo(was);
    S.pkFocus = false;
    $('#pkQ').setSelectionRange(at, at);
  };
  pg.querySelectorAll('[data-pkst]').forEach(b => {
    b.onclick = () => {
      S.pkSt = b.dataset.pkst;
      renderPage();
    };
  });
  pickApply();
}

/* ---------- сравнение моделей ---------- */
const cmpM = (kind, x) => `${kind}:${x.key}`;
const cmpBtn = (kind, x, n) =>
  n > 1
    ? `<button class="btn sm" data-cmpm="${esc(cmpM(kind, x))}" aria-expanded="${S.cmpM === cmpM(kind, x)}">${S.cmpM === cmpM(kind, x) ? 'Свернуть' : 'Сравнить'}</button>`
    : '';
const cmpNum = (v, d, u = '') => (v == null || v === '' ? '—' : `${plain(v, d)}${u}`);
/** Столбцы таблицы сравнения: заголовок, значение модели m для позиции x. */
const CMP_COL = {
  hx: [
    ['DN', m => m.dn],
    ['Пластин', m => m.n],
    ['Площадь, м²', (m, x) => `${fmt(m.area, 2)}<small class="un">нужно ${fmt(x.f_need, 2)}</small>`],
    [
      'Рама занята',
      m => `<div class="cbar"><i style="width:${Math.min(100, m.fill * 100)}%"></i><span>${Math.round(m.fill * 100)} %</span></div>`,
    ],
    ['Скорость, м/с', m => fmt(Math.max(m.v_heat, m.v_cold), 1)],
    ['Оценка', m => (m.best ? 'наименьшая' : HX_V[m.verdict])],
  ],
  pmp: [
    ['Изготовитель', m => esc(m.vendor)],
    ['Мощность, кВт', m => cmpNum(m.n, 2)],
    ['DN', m => m.dn],
    ['Точка, м³/ч · м', m => (m.qw ? `${fmt(m.qw, 1)} · ${fmt(m.hw, 1)}` : `номинал ${plain(m.q, 1)} · ${plain(m.h, 1)}`)],
    ['Масса, кг', m => cmpNum(m.mass, 0)],
    ['Оценка', m => PMP_V[m.verdict] + (m.best ? ', наименьшая мощность' : '')],
  ],
  vlv: [
    ['DN', m => m.dn],
    ['Kvs, м³/ч', m => cmpNum(m.kvs, 2)],
    ['Потери, кПа', m => (m.dp == null ? '—' : fmt(m.dp, 0))],
    ['Авторитет', m => (m.auth == null ? '—' : fmt(m.auth, 2))],
    ['Масса, кг', m => cmpNum(m.mass, 1)],
    ['Оценка', m => (m.best ? 'рекомендуется' : VLV_V[m.verdict])],
  ],
  fit: [
    ['Изготовитель', m => esc(m.vendor)],
    ['DN', m => m.dn ?? '—'],
    ['Kvs, м³/ч', m => cmpNum(m.kvs, 1)],
    ['Диапазон, м³/ч', m => (m.qmax ? `${plain(m.qmin, 3)}–${plain(m.qmax, 1)}` : '—')],
    ['Объём, л', m => cmpNum(m.v, 0)],
    ['PN', m => (m.pn ? plain(m.pn * 10, 0) : '—')],
    ['До, °C', m => cmpNum(m.t_lim, 0)],
    ['Масса, кг', m => cmpNum(m.mass, 1)],
    ['Подтвердить', m => esc(m.ask || '')],
  ],
};
/** Таблица под строкой подбора; pick — выбранная модель, list — те же модели, что в выпадающем списке. */
function cmpRow(kind, x, list, pick, span) {
  if (S.cmpM !== cmpM(kind, x) || !list.length) return '';
  const cols = CMP_COL[kind].map(([t, f]) => [t, list.map(m => String(f(m, x)))]).filter(([, v]) => v.some(s => s && s !== '—'));
  return `<tr class="cmpr"><td colspan="${span}"><div class="tw cmpx"><table class="itab"><thead><tr><th>Модель</th>${cols.map(([t]) => `<th${/^(Изгот|Оценка|Подтв)/.test(t) ? '' : ' class="r"'}>${t}</th>`).join('')}</tr></thead><tbody>${list
    .map(
      (m, i) =>
        `<tr tabindex="0" data-cmpv="${esc(m.model)}" class="${m === pick ? 'on' : ''}" aria-selected="${m === pick}"><td><b>${esc(m.model)}</b></td>${cols.map(([t, v]) => `<td${/^(Изгот|Оценка|Подтв)/.test(t) ? '' : ' class="r"'}>${v[i]}</td>`).join('')}</tr>`,
    )
    .join(
      '',
    )}</tbody></table></div><div class="sub">Щелчок по строке или Enter — выбрать модель; «Выбрать» выше — принять её.</div></td></tr>`;
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-cmpm]');
  if (b) {
    S.cmpM = S.cmpM === b.dataset.cmpm ? null : b.dataset.cmpm;
    renderPage();
    $('#page')
      .querySelector(`[data-cmpm="${CSS.escape(b.dataset.cmpm)}"]`)
      ?.focus({preventScroll: true});
    return;
  }
  const r = e.target.closest('[data-cmpv]');
  if (r) cmpTake(r);
});
$('#page').addEventListener('keydown', e => {
  if (!e.target.matches('[data-cmpv]')) return;
  if (e.key === 'Enter') cmpTake(e.target);
  if (e.key === 'ArrowDown') e.target.nextElementSibling?.focus();
  if (e.key === 'ArrowUp') e.target.previousElementSibling?.focus();
  if (/^(Enter|Arrow(Up|Down))$/.test(e.key)) e.preventDefault();
});
/** Модель из таблицы — в список строки подбора. */
function cmpTake(r) {
  const sel = r.closest('.cmpr').previousElementSibling.querySelector('select');
  if (!sel || sel.disabled) return;
  sel.value = r.dataset.cmpv;
  r.parentElement.querySelectorAll('tr').forEach(x => {
    x.classList.toggle('on', x === r);
    x.setAttribute('aria-selected', String(x === r));
  });
}
