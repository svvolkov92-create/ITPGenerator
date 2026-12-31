/* «Выпуск»: наборы документов и просмотр до выпуска. */
'use strict';
/* ---------- наборы ---------- */
const DOC_SETS = [
  ['Полный', ['scheme', 'pdf', 'spec', 'report', 'startup', 'protocols', 'questionnaires', 'uute', 'project']],
  ['Заказчику', ['pdf', 'spec', 'report', 'startup']],
  ['Смежникам', ['pdf', 'eom', 'ak', 'vk', 'ov', 'ar']],
  ['Изготовителям', ['protocols', 'questionnaires']],
];
const SET_PRE = 'set:'; // свои наборы — в настройках мастерской, раздел release: одна строка с кодами документов
const ownSets = () =>
  Object.entries(WS.release)
    .filter(([k]) => k.startsWith(SET_PRE))
    .map(([k, v]) => [k.slice(SET_PRE.length), String(v).split(',').filter(Boolean)]);
const relKeys = () => [...REL, ...TASK].map(x => x[0]).filter(relOn);
function setBar() {
  const sig = L =>
      L.filter(k => k !== 'questionnaires' || S.gen.questionnaires)
        .sort()
        .join(),
    cur = sig(relKeys()),
    chipOf = ([n, L], own) =>
      `<span class="chip${sig(L) === cur ? ' on' : ''}"><button data-dset="${esc(n)}" data-own="${own ? 1 : ''}">${esc(n)}</button>${own ? `<button class="chx" data-dsetx="${esc(n)}" title="Удалить набор" aria-label="Удалить набор ${esc(n)}">×</button>` : ''}</span>`;
  return `<div class="bar dsets"><span class="sub">Набор:</span>${DOC_SETS.map(x => chipOf(x, false)).join('')}${ownSets()
    .map(x => chipOf(x, true))
    .join('')}<button class="link" data-dsetadd>Сохранить свой…</button></div>`;
}
async function putSets(change) {
  const was = {...WS.release};
  change(WS.release);
  try {
    await call('settings_put', {values: WS});
  } catch (e) {
    WS.release = was;
    toast('Набор не сохранён: ' + e.message, 7000);
  }
  if (S.step === 'docs') renderPage();
}
function openSetSave() {
  const keys = relKeys();
  if (!keys.length) return toast('Сначала отметьте документы');
  const names = [...REL, ...TASK.map(([k, n]) => [k, `Задание ${n}`])];
  const b = modal(`<div class="mh"><h2>Свой набор документов</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">${esc(
      names
        .filter(x => keys.includes(x[0]))
        .map(x => x[1])
        .join(', '),
    )}. Набор будет во всех проектах на этом компьютере.</p>
    <label class="pf2"><span>Название</span><input class="inp" id="dsN" maxlength="30" placeholder="например: Экспертиза"></label></div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="dsOk">Сохранить</button></div>`);
  const inp = b.querySelector('#dsN'),
    save = () => {
      const n = inp.value.trim();
      if (!n) return inp.focus();
      if (DOC_SETS.some(x => x[0].toLowerCase() === n.toLowerCase())) return toast('Такой набор уже есть — назовите иначе');
      closeModal();
      putSets(r => {
        r[SET_PRE + n] = keys.join(',');
      });
    };
  inp.focus();
  inp.onkeydown = e => {
    if (e.key === 'Enter') save();
  };
  b.querySelector('#dsOk').onclick = save;
}

/* ---------- просмотр ---------- */
const PV_NAME = k => REL.find(x => x[0] === k)?.[1] || `Задание ${TASK.find(x => x[0] === k)?.[1]}`;
const PV = {at: 0, html: {}, busy: '', page: 0};
/** Просмотр справа от списка: листы — как в DXF и PDF, остальное — тот же файл, что уйдёт в папку. */
function pvCard() {
  const k = S.docPv;
  if (!k) return '';
  if (PV.at !== S.gen.at) Object.assign(PV, {at: S.gen.at, html: {}, busy: ''});
  const head = more =>
    `<section class="card pv" id="pvCard"><div class="bar"><b>${esc(PV_NAME(k))}</b>${more || ''}<span style="flex:1"></span><button class="x" data-pvx aria-label="Закрыть просмотр">×</button></div>`;
  if (S.gen.state !== 'ok') return `${head()}<p class="muted pvm">Просмотр появится, когда соберётся схема.</p></section>`;
  if (k === 'project')
    return `${head()}<p class="muted pvm">Файл .itp: исходные данные, решения, подбор, замечания и журнал этой версии. Открывается только в программе.</p></section>`;
  if (k === 'spec')
    return `${head(`<span class="sub">позиций ${S.gen.spec.length}</span>`)}<div class="pvd"><table><tr><th>Поз.</th><th>Наименование</th><th>Тип, марка</th><th>Изготовитель</th><th>Кол.</th></tr>${S.gen.spec
      .map(
        (r, i, L) =>
          `${r.section !== L[i - 1]?.section ? `<tr><td></td><td colspan="4"><b>${esc(r.section)}</b></td></tr>` : ''}<tr><td>${esc(r.pos)}</td><td>${esc(r.name)}</td><td>${esc(r.marka)}</td><td>${esc(r.vendor)}</td><td>${esc(r.qty)} ${esc(r.unit)}</td></tr>`,
      )
      .join('')}</table></div></section>`;
  const sheets = k === 'scheme' || k === 'pdf',
    all = sheets ? S.gen.pages : [],
    n = sheets ? Math.min(PV.page, Math.max(0, all.length - 1)) : 0,
    id = sheets ? `sheet:${n}` : k,
    html = PV.html[id];
  if (sheets && !all.length)
    return `${head()}<button class="pvs" data-sheet title="Открыть схему">${S.gen.svg ? `<img src="${sheetUrl()}" alt="Схема">` : ''}</button></section>`;
  if (html === undefined) pvLoad(id, k, n);
  const nav =
    sheets && all.length
      ? `<button class="btn sm" data-pvp="-1"${n ? '' : ' disabled'} aria-label="Предыдущий лист">‹</button><span class="sub">лист ${n + 1} из ${all.length} · ${esc(all[n].title)} · ${esc(all[n].format)}</span><button class="btn sm" data-pvp="1"${n < all.length - 1 ? '' : ' disabled'} aria-label="Следующий лист">›</button>`
      : '';
  return `${head(nav)}${html === undefined ? '<p class="muted pvm">Готовлю просмотр…</p>' : sheets ? `<button class="pvs" data-pg="${n}" title="Открыть крупно">${html}</button>` : `<div class="pvd">${html || '<p class="muted">Документ пустой: данных для него нет.</p>'}</div>`}</section>`;
}
async function pvLoad(id, k, n) {
  if (PV.busy === id) return;
  PV.busy = id;
  const at = S.gen.at;
  let html;
  try {
    if (id.startsWith('sheet:')) {
      const box = document.createElement('div');
      box.innerHTML = (await call('page', {n})).svg;
      const s = box.querySelector('svg');
      s.removeAttribute('width');
      s.removeAttribute('height');
      html = box.innerHTML;
    } else html = (await call('preview', {model: toModel(), kind: k, issued: D().tasks || {}})).html;
  } catch (e) {
    html = `<p class="bad">${esc(e.message)}</p>`;
  }
  if (PV.busy === id) PV.busy = '';
  if (S.gen.at !== at) return;
  PV.html[id] = html;
  pvDraw();
}
function pvDraw() {
  const c = $('#pvCard');
  if (!c || S.step !== 'docs') return;
  c.outerHTML = pvCard();
  bindPv($('#page'));
}
function bindPv(pg) {
  const on = (s, f) =>
    pg.querySelectorAll(s).forEach(b => {
      b.onclick = () => f(b.dataset);
    });
  on('[data-pvx]', () => {
    S.docPv = null;
    renderPage();
  });
  on('[data-pvp]', d => {
    PV.page += +d.pvp;
    pvDraw();
  });
  on('#pvCard [data-pg]', d => showSheet(+d.pg));
  on('#pvCard [data-sheet]', () => go('scheme'));
}
function bindDocView(pg) {
  if (S.step !== 'docs') return;
  bindPv(pg);
  pg.querySelectorAll('.dv').forEach(r => {
    r.onclick = e => {
      if (e.target.closest('input,.link,[data-vfgo]')) return;
      S.docPv = S.docPv === r.dataset.doc ? null : r.dataset.doc;
      PV.page = 0;
      renderPage();
      $(`.dv[data-doc="${r.dataset.doc}"] .dvn`)?.focus({preventScroll: true});
    };
  });
  pg.querySelectorAll('[data-dset]').forEach(b => {
    b.onclick = () => {
      const L = (b.dataset.own ? ownSets() : DOC_SETS).find(x => x[0] === b.dataset.dset)[1];
      S.relSel = Object.fromEntries(L.map(k => [k, true]));
      renderPage();
    };
  });
  pg.querySelectorAll('[data-dsetx]').forEach(b => {
    b.onclick = () => putSets(r => delete r[SET_PRE + b.dataset.dsetx]);
  });
  pg.querySelectorAll('[data-dsetadd]').forEach(b => {
    b.onclick = openSetSave;
  });
}
