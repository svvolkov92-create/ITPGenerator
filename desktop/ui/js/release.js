/* Готовность, выпуск, версии, главный экран. */
'use strict';
/* ---------- готовность к выпуску ---------- */
/** Пункты готовности: [уровень, что, подробно, шаг, поле]; e — блокирует выпуск. OWN — чего нет в общем списке проверок. */
const RD_OWN = [
  'Объект и ТУ заполнены',
  'Контуры заполнены',
  'ГВС и ХВС заполнены',
  'Номер и дата ТУ указаны',
  'Подписи основной надписи',
  'Версия утверждена ГИПом',
];
function readiness() {
  const d = D(),
    g = S.gen,
    c = cnt(checks()),
    cn = cnt(calcNotes()),
    sp = g.state === 'ok' ? g.spec.filter(r => r.block) : []; // трубы и опоры не подбираются
  const bad7 = g.state === 'ok' ? g.checks.filter(x => !x.ok).length : 0,
    rv = rvOpen().length,
    pc = k => Math.round((stepProgress(k) ?? 0) * 100);
  const sg = [
    ['dev', 'Разраб.'],
    ['chk', 'Пров.'],
    ['nk', 'Н.контр.'],
    ['gip', 'ГИП'],
  ]
    .filter(([k]) => !d.sheet[k])
    .map(x => x[1]);
  return [
    [pc('object') === 100 ? 'o' : 'e', 'Объект и ТУ заполнены', `${pc('object')} % обязательных полей`, 'object'],
    [pc('circuits') === 100 ? 'o' : 'e', 'Контуры заполнены', `${d.circuits.length} конт. · ${pc('circuits')} % полей`, 'circuits'],
    [pc('gvs') === 100 ? 'o' : 'e', 'ГВС и ХВС заполнены', hasGvs() ? `${pc('gvs')} % обязательных полей` : 'ГВС в ИТП нет', 'gvs'],
    [c.e ? 'e' : 'o', 'Исходные данные без ошибок', c.e ? `Ошибок: ${c.e}` : 'Ошибок нет', 'verify'],
    [
      g.state !== 'ok' || bad7 ? 'e' : 'o',
      'Схема и проверки ТЗ 7.4 пройдены',
      g.state !== 'ok'
        ? (g.msg || 'Схема не собрана').replace('|', ': ')
        : bad7
          ? `Ошибок проверок схемы: ${bad7}`
          : `${g.template} · ${g.format}`,
      'verify',
    ],
    [cn.w + c.w ? 'w' : 'o', 'Замечания расчёта разобраны', cn.w + c.w ? `Предупреждений: ${cn.w + c.w}` : 'Предупреждений нет', 'verify'],
    [
      g.questionnaires ? 'w' : 'o',
      'Оборудование подобрано',
      sp.length
        ? `Подобрано ${sp.filter(r => r.status === 'ok').length} из ${sp.length}${g.questionnaires ? ` · нужны опросные листы: ${g.questionnaires}` : ''}`
        : '—',
      'pick',
    ],
    [rv ? 'e' : 'o', 'Замечания ГИП приняты', rv ? `Не приняты: ${rv}` : 'Открытых замечаний нет', 'verify'],
    [d.project.tuNo ? 'o' : 'w', 'Номер и дата ТУ указаны', d.project.tuNo || 'Не указаны', 'object', 'project.tuNo'],
    [
      sg.length ? 'w' : 'o',
      'Подписи основной надписи',
      sg.length ? `Не заполнено: ${sg.join(', ')}` : 'Заполнены',
      'docs',
      `sheet.${['dev', 'chk', 'nk', 'gip'].find(k => !d.sheet[k]) || 'dev'}`,
    ],
    [approved() ? 'o' : 'w', 'Версия утверждена ГИПом', approved() ? d.approvedBy : 'Черновик: выпуск возможен, но без утверждения', ''],
    [S.dirty ? 'w' : 'o', 'Проект сохранён', S.dirty ? 'Есть несохранённые изменения' : S.path || 'Файл проекта', ''],
  ];
}
/** Замечания — только счётчиком: сам список один, на шаге «Проверки». */
function leftCard() {
  const stop = readiness().filter(x => x[0] === 'e'),
    n = vfCount(),
    b = (k, t, cls) =>
      `<button class="stat kpi" data-vfgo="${k}"><div class="sub">${t}</div><div class="${n?.[k] ? cls : ''}">${n ? n[k] : '…'}</div></button>`;
  return `<section class="card" id="leftCard"><h2>Замечания <small><a class="lnk" data-vfgo="todo">весь список</a></small></h2>
    <div class="lft">${b('bad', 'Не сходится', 'c-err')}${b('none', 'Нет данных', 'c-err')}${b('check', 'Проверить', 'c-wrn')}</div>
    <p class="note" style="padding:0 16px 12px;margin:0">${stop.length ? `<b class="bad">Выпуск закрыт:</b> ${esc(stop.map(x => `${x[1].replace(/ (заполнены|без ошибок|пройдены|приняты)$/, '')}: ${x[2]}`).join('; '))}.` : 'Выпуск открыт: блокирующих замечаний нет.'}</p></section>`;
}
const relBanner = () =>
  !S.relRes
    ? ''
    : `<div class="banner o"><b>Комплект выпущен</b><span>${esc(S.relRes.folder)} · файлов ${S.relRes.files.length}${S.relRes.checks_ok ? '' : ' · в протоколе проверок есть ошибки'}</span>${TAURI ? `<button class="btn sm" data-fshow="${esc(S.relRes.files[0])}">Открыть папку</button>` : ''}</div>
  <div class="res">${S.relRes.files.map(f => (TAURI ? `<button class="lnk" data-fopen="${esc(f)}" title="Открыть">${esc(fileName(f))}</button>` : `<code>${esc(fileName(f))}</code>`)).join('')}</div>`;
const fileName = f => f.split(/[\\/]/).pop();
const repBanner = () =>
  !S.repRes ? '' : `<div class="banner o"><b>Расчётная записка</b><span>${esc(S.repRes.path)}</span>${fileBtns(S.repRes.path)}</div>`;
const startBanner = () =>
  !S.startRes
    ? ''
    : `<div class="banner o"><b>Режимная карта и инструкция по пуску</b><span>${esc(S.startRes.path)}</span>${fileBtns(S.startRes.path)}</div>`;
const pdfBanner = () =>
  !S.pdfRes
    ? ''
    : `<div class="banner o"><b>Чертежи в PDF, страниц ${S.pdfRes.count}</b><span>${esc(S.pdfRes.path)}</span>${fileBtns(S.pdfRes.path)}</div>`;
const specBanner = () =>
  !S.specRes ? '' : `<div class="banner o"><b>Спецификация</b><span>${esc(S.specRes.path)}</span>${fileBtns(S.specRes.path)}</div>`;
const uuteBanner = () =>
  !S.uuteRes ? '' : `<div class="banner o"><b>Проект узла учёта</b><span>${esc(S.uuteRes.path)}</span>${fileBtns(S.uuteRes.path)}</div>`;
const REL = [
  ['scheme', 'Схема и листы'],
  ['pdf', 'Чертежи в PDF'],
  ['spec', 'Спецификация'],
  ['report', 'Расчётная записка'],
  ['startup', 'Режимная карта и пуск'],
  ['protocols', 'Протоколы подбора'],
  ['questionnaires', 'Опросные листы'],
  ['uute', 'Узел учёта (УУТЭ)'],
  ['project', 'Файл проекта'],
];
/** Что отмечено к выпуску: сначала — как принято в настройках, задания смежникам — только по отметке. */
const relSel = () =>
  (S.relSel ||= {
    scheme: true,
    spec: true,
    ...Object.fromEntries(['pdf', 'report', 'startup', 'protocols', 'questionnaires', 'project'].map(k => [k, WS.release[k] !== false])),
  });
const relOn = k => !!relSel()[k] && (k !== 'questionnaires' || !!S.gen.questionnaires);
function relList(blk) {
  const g = S.gen,
    df = S.taskDiff || {},
    off = blk ? ' disabled' : '';
  const sub = {
    scheme: `DXF${D().sheet.album !== false && g.pages?.length ? `, листов ${g.pages.length}` : ''}, протокол проверок`,
    spec: `XLSX и DOCX${g.state === 'ok' ? `, позиций ${g.spec.length}` : ''}`,
    pdf: `PDF, масштаб 1:1${D().sheet.album !== false && g.pages?.length ? `, листов ${g.pages.length}` : ''}`,
    report: 'DOCX',
    startup: `DOCX: режимы${D().ownReg?.length ? ' и свои проверочные' : ''}, уставки, показания приборов, порядок пуска`,
    protocols: 'DOCX: теплообменники, насосы, клапаны',
    questionnaires: g.questionnaires ? `XLSX, позиций ${g.questionnaires}` : 'не нужны: данные есть у всех позиций',
    project: '.itp этой версии',
    uute: `DOCX, DXF и PDF${g.uute?.length ? ` · <button class="link" data-vfgo="Узел учёта">уточнить: ${g.uute.length}</button>` : ''}`,
  };
  const one = {
    scheme: ['data-exp1', 'Схема и спецификация — отдельными файлами в выбранную папку'],
    pdf: ['data-pdf', 'Только чертежи: каждый лист — страница своего формата'],
    report: ['data-report', 'Только записка'],
    startup: ['data-startup', 'Только режимная карта и инструкция по пуску'],
    questionnaires: ['data-ol1', 'Только опросные листы'],
  };
  const row = (k, n, s, dis, btn) =>
    `<div class="dv${S.docPv === k ? ' on' : ''}" data-doc="${k}"><input type="checkbox" data-free data-rel="${k}" aria-label="В комплект: ${n}"${relOn(k) ? ' checked' : ''}${dis ? ' disabled' : ''}><button class="dvn" title="Посмотреть, что будет в документе" aria-expanded="${S.docPv === k}">${n}</button><span>${s}</span>${btn}</div>`;
  return (
    REL.map(([k, n]) =>
      row(
        k,
        n,
        sub[k],
        k === 'questionnaires' && !g.questionnaires,
        one[k]
          ? `<button class="link" ${one[k][0]} title="${one[k][1]}"${k === 'questionnaires' && !g.questionnaires ? ' disabled' : off}>Отдельно…</button>`
          : k === 'spec'
            ? `<span><button class="link" data-spf="docx" title="Только спецификация, документ Word"${off}>Word…</button> <button class="link" data-spf="xlsx" title="Только спецификация, книга Excel"${off}>Excel…</button></span>`
            : k === 'uute'
              ? `<span><button class="link" data-uute="docx" title="Пояснительная записка по п. 44 Правил коммерческого учёта"${off}>Записка…</button> <button class="link" data-uute="dxf" title="Чертежи DXF: схема узла учёта, план, соединения, монтажные схемы, спецификация"${off}>DXF…</button> <button class="link" data-uute="pdf" title="Те же чертежи в PDF"${off}>PDF…</button></span>`
              : k === 'protocols'
                ? '<button class="link" data-go="pick">К подбору</button>'
                : '<button class="link" data-file="saveas">Отдельно…</button>',
      ),
    ).join('') +
    TASK.map(([k, n, t]) => {
      const is = D().tasks?.[k],
        ch = df[k];
      return row(
        k,
        `Задание ${n}`,
        `${is ? `выдано № ${is.no}, ${esc(new Date(is.at).toLocaleDateString('ru-RU'))}${ch ? (ch.length ? ` · <b class="bad">изменилось: ${ch.length}</b>` : ' · без изменений') : ''}` : 'не выдавалось'}
        ${
          ch?.length
            ? `<div class="tdf">${ch
                .slice(0, 5)
                .map(c => `<div>${esc(c.name)}: ${esc(c.text)}</div>`)
                .join('')}${ch.length > 5 ? `<div>и ещё ${ch.length - 5}</div>` : ''}</div>`
            : ''
        }`,
        false,
        `<button class="link" data-tk1="${k}" title="${esc(t)}"${off}>Отдельно…</button>`,
      );
    }).join('')
  );
}
async function doReport() {
  if (S.gen.state !== 'ok') {
    toast('Записка строится по собранной схеме — сначала устраните ошибку схемы', 5000);
    return;
  }
  const path = await askPath(baseName('расчётная записка'), 'docx', 'Документ Word');
  if (!path) return;
  toast('Формирую расчётную записку…', 30000);
  try {
    S.repRes = await call('report', {model: toModel(), path});
    toast('Расчётная записка готова');
    if (S.step === 'docs') renderPage();
  } catch (e) {
    toast('Записка не сформирована: ' + e.message, 7000);
  }
}
async function doPdf() {
  if (S.gen.state !== 'ok') {
    toast('PDF строится по собранной схеме — сначала устраните ошибку схемы', 5000);
    return;
  }
  const path = await askPath(baseName('чертежи'), 'pdf', 'Документ PDF');
  if (!path) return;
  toast('Рисую листы…', 60000);
  try {
    S.pdfRes = await call('pdf', {model: toModel(), path});
    toast(`Чертежи готовы, страниц: ${S.pdfRes.count}`);
    if (S.step === 'docs') renderPage();
  } catch (e) {
    toast('PDF не сформирован: ' + e.message, 7000);
  }
}
async function doStartup() {
  if (S.gen.state !== 'ok') {
    toast('Режимная карта строится по собранной схеме — сначала устраните ошибку схемы', 5000);
    return;
  }
  const path = await askPath(baseName('режимная карта и пуск'), 'docx', 'Документ Word');
  if (!path) return;
  toast('Формирую режимную карту…', 30000);
  try {
    S.startRes = await call('startup', {model: toModel(), path});
    toast('Режимная карта готова');
    if (S.step === 'docs') renderPage();
  } catch (e) {
    toast('Режимная карта не сформирована: ' + e.message, 7000);
  }
}
async function doRelease() {
  if (readiness().some(x => x[0] === 'e')) {
    toast('Выпуск недоступен: есть пункты «Блокирует»');
    go('docs');
    return;
  }
  const parts = REL.filter(([k]) => relOn(k)),
    kinds = TASK.map(x => x[0]).filter(relOn);
  if (!parts.length && !kinds.length) {
    toast('Отметьте хотя бы один документ');
    go('docs');
    return;
  }
  let folder;
  if (TAURI)
    folder = await TAURI.dialog.open({
      directory: true,
      multiple: false,
      title: 'Папка, в которой создать комплект',
      defaultPath: WS.release.dir ? WS.release.dir : S.path ? S.path.replace(/[\\/][^\\/]*$/, '') : undefined,
    });
  else folder = prompt('Папка для комплекта выпуска', 'out');
  if (!folder) return;
  const d = D(),
    name = `${d.project.code || 'ИТП'} версия ${d.ver} ${new Date().toLocaleDateString('ru-RU')}`;
  toast('Собираю комплект…', 60000);
  try {
    S.relRes = await call('release', {
      model: toModel(),
      project: d,
      folder,
      name,
      skip: REL.map(x => x[0]).filter(k => !relOn(k)),
      kinds,
      uute_set: relOn('uute'),
    });
    if (kinds.length) noteTasks(S.relRes);
    d.log.push({
      t: Date.now(),
      r: S.role === 'gip' ? 'ГИП' : 'Инженер',
      w: 'Выпуск комплекта',
      a: '',
      b: S.relRes.folder.split(/[\\/]/).pop(),
    });
    for (const k of kinds) S.relSel[k] = false; // выдано: повторный выпуск без отметки номер не поднимет
    S.dirty = true;
    toast(`Комплект выпущен, файлов: ${S.relRes.files.length}`);
    render();
    loadTaskDiff();
  } catch (e) {
    toast('Комплект не выпущен: ' + e.message, 8000);
    render();
  }
}

/* ---------- версии: сравнение утверждённой с текущей ---------- */
async function compareVersion(ver) {
  const v = D().versions.find(x => x.ver === ver);
  if (!v) return;
  const old = fromFile(v.data),
    cur = versionData(),
    idx = fieldIndex();
  const fa = flat({...old, log: 0, review: 0, versions: 0}),
    fb = flat({...cur, log: 0, review: 0, versions: 0}),
    data = [];
  for (const k of new Set([...Object.keys(fa), ...Object.keys(fb)]))
    if (fa[k] !== fb[k] && !/^(ver|status|approvedBy|log|review|versions)$/.test(k))
      data.push([pathLabel(k, fa[k] === undefined ? cur : old, idx), show(fa[k]), show(fb[k])]);
  toast(`Собираю версию ${ver} для сравнения…`, 30000);
  const saved = S.d;
  S.d = old;
  let model;
  try {
    model = toModel();
  } finally {
    S.d = saved;
  }
  let r;
  try {
    r = await call('generate', {model, trial: true});
  } catch (e) {
    r = {error: e.message};
  }
  const cg = !r.error && S.prevGen ? diffGen({pick: r.pick, spec: r.spec}, S.prevGen) : {items: [], keys: []};
  const sd = [],
    keys = new Set(cg.keys);
  if (!r.error && S.gen.state === 'ok') {
    const by = L => new Map(L.filter(x => x.block).map(x => [x.keys[0], x])),
      A = by(r.spec),
      B = by(S.gen.spec);
    for (const [k, b] of B) {
      const a = A.get(k);
      if (!a) {
        sd.push([`поз. ${b.pos}`, '—', `добавлена: ${b.name}`]);
        keys.add(k);
        continue;
      }
      if ((a.marka || '') !== (b.marka || '')) {
        sd.push([`поз. ${b.pos} · марка`, a.marka || '—', b.marka || '—']);
        keys.add(k);
      }
      if (String(a.qty) !== String(b.qty)) {
        sd.push([`поз. ${b.pos} · количество`, String(a.qty), String(b.qty)]);
        keys.add(k);
      }
    }
    for (const [k, a] of A) if (!B.has(k)) sd.push([`поз. ${a.pos} (версия ${ver})`, a.name, 'удалена']);
  }
  const tbl = (rows, empty) =>
    rows.length
      ? `<table class="itab"><thead><tr><th>Что</th><th>Версия ${ver}</th><th>Сейчас</th></tr></thead><tbody>${rows.map(([a, b, c]) => `<tr><td>${esc(a)}</td><td class="muted">${esc(b)}</td><td><b>${esc(c)}</b></td></tr>`).join('')}</tbody></table>`
      : `<p class="muted">${empty}</p>`;
  toast(`Версия ${ver}: отличий в данных ${data.length}`);
  const b = modal(
    `<div class="mh"><h2>Версия ${ver} → текущие данные</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 8px">Утверждена: ${esc(v.by || '—')}, ${esc(new Date(v.at).toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit'}))}. Обе версии собраны полностью, как основная.</p>
    <div class="mb"><h3 class="h3">Исходные данные и подбор · ${data.length}</h3>${tbl(data.slice(0, 200), 'Без изменений.')}
    <h3 class="h3">Расчёт по элементам схемы · ${cg.items.length}</h3>${r.error ? `<p class="bad">Версия ${ver} не собирается: ${esc(r.error)}</p>` : tbl(cg.items, 'Расчётные значения не изменились.')}
    <h3 class="h3">Спецификация · ${sd.length}</h3>${tbl(sd, 'Позиции, марки и количества те же.')}</div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Закрыть</button><button class="btn pri" id="vShow"${keys.size ? '' : ' disabled'}>Показать изменённые на схеме</button></div>`,
    true,
  );
  b.querySelector('#vShow').onclick = () => {
    closeModal();
    if (S.mode === 'data' && !schemeWin) setMode('split');
    requestAnimationFrame(() => {
      S.flash = [...keys];
      overlays();
      clearTimeout(S.flashT);
      S.flashT = setTimeout(() => {
        S.flash = null;
        overlays();
      }, 6000);
    });
  };
}

/* ---------- главный экран проекта ---------- */
const getRecent = () => {
  try {
    return JSON.parse(localStorage.getItem('itp-recent') || '[]');
  } catch {
    return [];
  }
};
function addRecent(path) {
  const d = D(),
    L = [
      {path, title: `${d.project.code || 'без шифра'} · ${d.project.name || ''}`, at: Date.now()},
      ...getRecent().filter(x => x.path !== path),
    ].slice(0, 8);
  try {
    localStorage.setItem('itp-recent', JSON.stringify(L));
  } catch {
    /* без списка недавних */
  }
}
P.home = () => {
  const d = D(),
    g = S.gen,
    sm = g.summary || {},
    sp = g.state === 'ok' ? g.spec.filter(r => r.block) : [], // трубы и опоры не подбираются
    okN = sp.filter(r => r.status === 'ok').length;
  const rd = readiness(),
    rdOk = rd.filter(x => x[0] === 'o').length,
    todo = rd.filter(x => x[0] !== 'o'),
    next = todo.find(x => x[3])?.[3] || 'docs';
  const qh = d.circuits.reduce((a, c) => a + (+c.q || 0), 0),
    un = u => `<small class="un">${u}</small>`;
  const kpi = (lbl, v, sub, st) =>
    `<button class="stat kpi" data-go="${st}"><div class="sub">${lbl}</div><div>${v}</div><div class="sub">${sub}</div></button>`;
  const L = d.log.slice(-8).reverse(),
    R = getRecent(),
    V = (d.versions || []).slice().reverse();
  return `<div class="ph"><div><h1>${esc(d.project.code || 'Без шифра')} · ${esc(d.project.name || 'объект')}</h1>
    <p class="keep">${esc([d.project.addr, d.project.stage && `стадия ${d.project.stage}`, `версия ${d.ver}`, {draft: 'черновик', rev: 'на проверке', ok: 'утверждена'}[d.status]].filter(Boolean).join(' · '))}</p></div>
    ${askOpen().length ? askHead() : ''}<button class="btn" data-file="new">Новый проект…</button><button class="btn" data-file="open">Открыть…</button><button class="btn pri" data-go="${next}">Продолжить: ${esc(STEP_NAME[next])}</button></div>
  <div class="stats">
    ${kpi('Отопление', `${fmt(qh, 0)}${un('кВт')}`, `контуров ${d.circuits.length}`, 'circuits')}
    ${hasGvs() ? kpi('ГВС, макс.', `${fmt(gvsQ(), 0)}${un('кВт')}`, d.gvs.zones === 2 ? 'две зоны' : 'одна зона', 'gvs') : kpi('ГВС', 'нет', 'только отопление и вентиляция', 'gvs')}
    ${kpi('Сетевая вода', Number.isFinite(sm.g_net) ? `${fmt(sm.g_net, 2)}${un('т/ч')}` : '—', 'расход в режиме Р1', 'calc')}
    ${kpi('Подбор', sp.length ? `${okN}${un('из ' + sp.length)}` : '—', g.questionnaires ? `опросных листов ${g.questionnaires}` : 'позиций спецификации', 'pick')}
    ${kpi('Лист', esc(g.format || '—'), rowsName(g.rows), 'scheme')}
    ${kpi('Готовность', `${rdOk}${un('из ' + rd.length)}`, todo.length ? `осталось ${todo.length}` : 'можно выпускать', 'docs')}</div>
  <div class="hg"><section class="card hs"><h2>Схема <small>${g.state === 'ok' ? `${esc(g.format || '')} · ${rowsName(g.rows)}` : ''}</small></h2>${
    g.svg && g.state === 'ok'
      ? `<button class="hsi" data-sheet title="Открыть схему на весь экран"><img src="${sheetUrl()}" alt="Схема ИТП, лист ${esc(g.format || '')}"></button>`
      : `<p class="muted" style="padding:14px 16px;margin:0">${esc((g.msg || 'Схема собирается…').replace('|', ': '))}</p>`
  }</section>
  <div>
    ${leftCard()}
    ${R.length ? `<section class="card"><h2>Недавние проекты</h2>${R.map((x, i) => `<div class="chk"><span class="lvl n">.itp</span><div>${esc(x.title)}<p>${esc(x.path)}</p></div><button class="btn sm" data-recent="${i}"${x.path === S.path ? ' disabled' : ''}>${x.path === S.path ? 'Открыт' : 'Открыть'}</button></div>`).join('')}</section>` : ''}
    ${V.length ? `<section class="card"><h2>Версии <small>утверждённые ГИПом</small></h2>${V.map(v => `<div class="chk"><span class="lvl o">Версия ${v.ver}</span><div>${esc(v.by || '')}<p>${esc(new Date(v.at).toLocaleString('ru-RU'))}</p></div><button class="btn sm" data-vcmp="${v.ver}">Сравнить с текущей</button></div>`).join('')}</section>` : ''}
    ${L.length ? `<section class="card"><h2>Последние правки <small><a class="lnk" data-log8>журнал</a></small></h2>${L.map(x => `<div class="lg hl"><span class="sub">${new Date(x.t).toLocaleString('ru-RU', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'})}</span><div>${logRow(x)}<div class="sub">${esc(x.r)}${x.y ? ' · ' + esc(x.y) : ''}</div></div>${logVal(x)}</div>`).join('')}</section>` : ''}
    <section class="card"><h2>Мастерская <small>общие для всех проектов</small></h2><div class="cb ws">
      <button class="btn" data-file="wizard">Мастер нового проекта…</button><button class="btn" data-file="tpl">Сохранить как шаблон…</button>
      <button class="btn" data-file="catalog">Каталог оборудования…</button><button class="btn" data-file="tu"${approved() ? ' disabled' : ''}>ТУ из PDF…</button></div></section>
  </div></div>`;
};
/** Лист картинкой для главного экрана: чертёж большой, второй раз в страницу его не вставляем. */
function sheetUrl() {
  if (sheetUrl.at !== S.gen.at) {
    if (sheetUrl.url) URL.revokeObjectURL(sheetUrl.url);
    sheetUrl.url = URL.createObjectURL(new Blob([S.gen.svg], {type: 'image/svg+xml'}));
    sheetUrl.at = S.gen.at;
  }
  return sheetUrl.url;
}
