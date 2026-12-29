/* Документы изготовителей: паспорта, руководства, сертификаты на подобранное оборудование. */
'use strict';
const DC_ST = {
  ok: ['проверено', 'p-ok'],
  seen: ['проверено', 'p-ok'],
  page: ['не открывали', 'p-miss'],
  cmp: ['сверить', 'p-pre'],
  ask: ['запросить', 'p-none'],
  own: ['добавлено вами', 'p-own'],
};
const DC_SHORT = {Паспорт: 'Пс', Руководство: 'РЭ', Сертификат: 'Ср', Каталог: 'Кт', Описание: 'ТО', Модель: '3D'};
const DC_MAIN = ['Паспорт', 'Руководство', 'Сертификат'];
const DC_F = [
  ['main', 'Паспорта, руководства, сертификаты', d => d.state === 'own' || [d.kind, ...d.covers].some(k => DC_MAIN.includes(k))],
  ['all', 'Все, с каталогами', () => true],
  ['Паспорт', 'Паспорта', d => d.kind === 'Паспорт' || d.covers.includes('Паспорт')],
  ['Руководство', 'Руководства', d => d.kind === 'Руководство' || d.covers.includes('Руководство')],
  ['Сертификат', 'Сертификаты', d => d.kind === 'Сертификат' || d.covers.includes('Сертификат')],
  ['cmp', 'Сверить', d => d.state === 'cmp'],
  ['page', 'Не открывали', d => d.state === 'page'],
  ['ask', 'Запросить', d => d.state === 'ask'],
  ['bad', 'Не открываются', d => S.dcBad?.[d.url]],
];
const DC_DIR = 'Документы изготовителей';

/* ---------- данные ---------- */
const dcSig = () => `${S.gen.at}|${JSON.stringify(D().docs || {})}`;
function loadDocs() {
  const sig = dcSig();
  if (loadDocs.sig === sig) return;
  loadDocs.sig = sig;
  call('documents', {model: toModel(), extra: D().docs || {}})
    .then(
      r => r,
      e => ({items: [], groups: [], kinds: [], unpicked: 0, err: e.message}),
    )
    .then(r => {
      if (loadDocs.sig !== sig) return; // уже запрошено более свежее
      S.dc = {sig, ...r};
      renderChrome();
      if (S.step === 'eqdocs' || S.step === 'pick') renderPage();
      renderCard();
    });
}
/** Сколько документов и сроков требуют внимания: для меню слева. */
function dcBadge() {
  if (S.gen.state !== 'ok') return null;
  loadDocs();
  const n = (S.dc?.groups || []).reduce((a, g) => a + (g.warn ? 1 : 0) + g.docs.filter(d => d.state === 'cmp').length, 0);
  return n ? ['w', n] : null;
}
const dcItem = pos => S.dc?.items.find(i => i.pos === pos);
/** Правка документов проекта: k — own, seen или files. */
function dcEdit(k, fn, why) {
  const all = (D().docs ||= {});
  fn((all[k] ||= {}));
  touch(true, why);
}

/* ---------- части экрана ---------- */
const dcPill = d => {
  const bad = S.dcBad?.[d.url];
  return bad
    ? `<span class="pill p-none" title="${esc(bad)}">не открылась</span>`
    : `<span class="pill ${DC_ST[d.state][1]}">${DC_ST[d.state][0]}</span>`;
};
const dcLink = (url, text = 'Открыть') =>
  `<a class="lnk" href="${esc(url)}" data-url="${esc(url)}" target="_blank" rel="noopener">${text}</a>`;
function dcMark(d, marka) {
  if (approved()) return '';
  if (d.state === 'own') return `<button class="btn sm" data-dcdel="${esc(d.url)}" data-dcm="${esc(marka)}">Убрать</button>`;
  if (d.state === 'seen') return `<button class="btn sm" data-dcseen="${esc(d.url)}" title="Снять отметку «проверено»">Снять</button>`;
  return d.url && (d.state === 'page' || d.state === 'cmp')
    ? `<button class="btn sm" data-dcseen="${esc(d.url)}" title="Документ открыт, марка сверена">Сверил</button>`
    : '';
}
/** Значки видов документов в строке подбора: есть, сверить, нет. */
function dcBadges(r) {
  if (!r.marka) return '<span class="muted">—</span>';
  const it = dcItem(r.pos);
  if (!it) return '<span class="muted">…</span>';
  const st = {};
  for (const d of it.docs)
    for (const k of [d.kind, ...d.covers]) {
      if (!DC_SHORT[k]) continue;
      const v = d.state === 'cmp' ? 'cm' : d.url ? 'has' : 'no';
      if (st[k] !== 'has') st[k] = v === 'no' ? st[k] || v : v;
    }
  const text = {has: 'есть ссылка', cm: 'сверить', no: 'нет файла, запросить'};
  return `<span class="dk">${Object.keys(DC_SHORT)
    .filter(k => st[k])
    .map(k => `<i class="${st[k]}" title="${k}: ${text[st[k]]}">${DC_SHORT[k]}</i>`)
    .join('')}</span>`;
}
/** Документы изделия под строкой подбора. */
function dcBlock(r) {
  const it = r.marka && dcItem(r.pos);
  if (!it) return '';
  const rows = it.docs
    .map(
      d => `<tr><td class="muted">${esc(d.kind)}</td><td>${esc(d.title)}${d.note ? `<div class="sub">${esc(d.note)}</div>` : ''}</td><td>${esc(d.edition || '—')}</td>
      <td class="muted nw">${d.url ? (d.scope === 'article' ? 'это изделие' : 'вся серия') : ''}</td><td>${dcPill(d)}</td><td class="nw">${d.url ? dcLink(d.url) : ''}</td><td class="r">${dcMark(d, it.marka)}</td></tr>`,
    )
    .join('');
  const add =
    S.dcAdd === it.marka
      ? `<div class="dcf"><select class="inp" id="dcK" aria-label="Вид документа">${S.dc.kinds.map(k => `<option>${k}</option>`).join('')}</select><input class="inp" id="dcN" placeholder="Название документа" aria-label="Название документа"><input class="inp" id="dcU" placeholder="Ссылка https://…" aria-label="Ссылка"><button class="btn sm pri" data-dcsave="${esc(it.marka)}">Добавить</button><button class="btn sm" data-dcadd="">Отмена</button></div>`
      : `<div class="pea">${approved() ? '' : `<button class="btn sm" data-dcadd="${esc(it.marka)}">Добавить свою ссылку</button>`}${it.code && !approved() ? `<button class="btn sm" data-dcfiles="${esc(it.code)}" title="Паспорт, руководство, декларации и чертежи — отдельными ссылками">Список файлов с сайта изготовителя</button>` : ''}<button class="btn sm" data-dcget="${it.pos}">Скачать в папку объекта</button></div>`;
  return `<div class="dcb"><h3 class="h3">Документы изготовителя</h3>${it.warn ? `<div class="banner w"><span>${esc(it.warn)}</span></div>` : ''}
    <div class="tw"><table class="dct"><thead><tr><th>Вид</th><th>Документ</th><th>Редакция, срок</th><th>На что</th><th>Состояние</th><th></th><th></th></tr></thead><tbody>${rows}</tbody></table></div>${add}</div>`;
}
/** Документы в карточке элемента на схеме. */
function dcCard(spec) {
  const it = spec?.marka && dcItem(spec.pos);
  if (!it) return '';
  return `<div class="kg">Документы</div>${it.warn ? `<div class="sub">${esc(it.warn)}</div>` : ''}${it.docs
    .map(d => `<div class="dcr"><span>${esc(d.kind)}: ${esc(d.title)}</span>${d.url ? dcLink(d.url) : dcPill(d)}</div>`)
    .join('')}`;
}

/* ---------- шаг «Документы» ---------- */
function dcRows() {
  const q = (S.dcQ || '').trim().toLowerCase(),
    f = DC_F.find(x => x[0] === (S.dcF || 'main'))[2];
  return (S.dc?.groups || []).flatMap(g => {
    const hay = [g.name, ...g.markas, g.vendor, g.code].join(' ').toLowerCase();
    return g.docs.filter(d => f(d) && (!q || hay.includes(q) || d.title.toLowerCase().includes(q))).map(d => ({g, d}));
  });
}
const dcBody = () =>
  dcRows()
    .map(
      ({g, d}, i, L) =>
        `<tr${i && L[i - 1].g === g ? '' : ' class="dcg"'}>${
          i && L[i - 1].g === g
            ? '<td></td><td></td>'
            : `<td style="font-weight:600">${g.pos.join(', ')}</td><td>${esc(g.markas.slice(0, 3).join(', '))}${g.markas.length > 3 ? ` и ещё ${g.markas.length - 3}` : ''}<div class="sub">${esc(g.vendor)}${g.code ? ' · ' + esc(g.code) : ''}</div></td>`
        }<td>${esc(d.kind)}</td><td>${esc(d.title)}${d.note ? `<div class="sub">${esc(d.note)}</div>` : ''}</td><td>${esc(d.edition || '—')}</td><td>${dcPill(d)}</td><td class="nw">${d.url ? dcLink(d.url) : '<span class="muted">нет файла</span>'}</td><td class="r">${dcMark(d, g.markas[0])}</td></tr>`,
    )
    .join('') || '<tr><td colspan="8" class="muted">Ничего не найдено. Измените запрос или фильтр.</td></tr>';
P.eqdocs = () => {
  const run = S.dcRun,
    off = run || !S.dc?.groups.length ? ' disabled' : '';
  const head = `<div class="ph"><div><h1>Документы на оборудование</h1><p>Паспорта, руководства и сертификаты на принятые марки. «Проверено» — документ открыт, изделие сверено; «не открывали» — ссылка со страницы изготовителя; «сверить» — в документе есть расхождение; «запросить» — открытого документа нет.</p></div>
    <button class="btn" id="dcCheck"${off}>Проверить ссылки</button><button class="btn" id="dcAll"${off}>Скачать все файлы…</button><button class="btn pri" id="dcReg"${off}>Реестр в Excel…</button></div>`;
  if (S.gen.state !== 'ok') return `${head}<div class="banner w"><b>Схема не собрана</b><span>Причина — на шаге «Проверки».</span></div>`;
  loadDocs();
  if (!S.dc) return `${head}<p class="muted">Собираю список…</p>`;
  if (S.dc.err) return `${head}<p class="bad">${esc(S.dc.err)}</p>`;
  if (!S.dc.groups.length)
    return `${head}<div class="banner n"><b>Оборудование ещё не подобрано</b><span>Документы появятся у позиций с маркой.</span><button class="btn sm" data-go="pick">К подбору</button></div>`;
  const all = S.dc.groups.flatMap(g => g.docs),
    n = (...s) => all.filter(d => s.includes(d.state)).length,
    stat = (t, v) => `<div class="stat"><div class="sub">${t}</div><div>${v}</div></div>`;
  const res = S.dcRes;
  return `${head}
  ${run ? `<div class="banner n"><b>${run.name}</b><span>${run.i} из ${run.n}</span><button class="btn sm" id="dcStop">Остановить</button></div>` : ''}
  ${res && !run ? `<div class="banner ${res.miss.length ? 'w' : 'o'}"><b>${esc(res.title)}</b><span>${esc(res.text)}</span>${res.path ? fileBtns(res.path) : ''}${res.show && TAURI ? `<button class="btn sm" data-fshow="${esc(res.show)}">Показать в папке</button>` : ''}</div>${res.miss.length ? `<details class="idle"><summary>Не получилось: ${res.miss.length}</summary>${res.miss.map(x => `<div class="sub">${esc(x)}</div>`).join('')}</details>` : ''}` : ''}
  <div class="stats">${stat('Со ссылкой', all.filter(d => d.url).length)}${stat('Проверено', n('ok', 'seen', 'own'))}${stat('Сверить', n('cmp'))}${stat('Запросить', n('ask'))}</div>
  ${S.dc.groups
    .filter(g => g.warn)
    .map(g => `<div class="banner w"><b>Поз. ${g.pos.join(', ')}</b><span>${esc(g.warn)}</span></div>`)
    .join('')}
  ${S.dc.unpicked ? `<p class="sub">Без марки: ${S.dc.unpicked} поз. — документы появятся после <a class="lnk" data-go="pick">подбора</a>.</p>` : ''}
  <div class="chips" style="margin:0 0 12px"><input class="inp" id="dcQ" style="width:240px" placeholder="Марка, артикул, документ" aria-label="Поиск документа" value="${esc(S.dcQ || '')}">${DC_F.map(
    ([k, l, f]) => [k, l, all.filter(f).length],
  )
    .filter(([k, , c]) => k !== 'bad' || c)
    .map(([k, l, c]) => `<button class="chip ${(S.dcF || 'main') === k ? 'on' : ''}" data-dcf="${k}">${l} · ${c}</button>`)
    .join('')}</div>
  <section class="card"><div class="tw"><table class="dct" style="min-width:960px"><thead><tr><th style="width:80px">Поз.</th><th style="width:22%">Марка</th><th>Вид</th><th>Документ</th><th>Редакция, срок</th><th>Состояние</th><th>Ссылка</th><th></th></tr></thead><tbody id="dcB">${dcBody()}</tbody></table></div></section>`;
};

/* ---------- действия ---------- */
/** Папка объекта: рядом с файлом проекта, а пока он не сохранён — спросить. */
async function dcFolder() {
  if (!TAURI) return `out/${DC_DIR}`;
  if (S.path) return `${S.path.replace(/[\\/][^\\/]*$/, '')}\\${DC_DIR}`;
  const f = await TAURI.dialog.open({directory: true, title: 'Папка объекта для документов изготовителей'});
  return f ? `${f}\\${DC_DIR}` : null;
}
/** Работа по списку: по одному запросу, чтобы программа отвечала на остальное. */
async function dcWork(name, list, fn) {
  const run = (S.dcRun = {name, i: 0, n: list.length, stop: false});
  S.dcRes = null;
  try {
    for (const x of list) {
      if (run.stop) break;
      run.i++;
      if (S.step === 'eqdocs') renderPage();
      await fn(x);
    }
  } finally {
    S.dcRun = null;
  }
  return run.stop;
}
async function dcCheckLinks() {
  const urls = [...new Set(S.dc.groups.flatMap(g => g.docs.map(d => d.url).filter(Boolean)))],
    bad = {};
  const stop = await dcWork('Проверяю ссылки', urls, async url => {
    const r = await call('docs_check', {url}).catch(e => ({ok: false, text: e.message}));
    if (!r.ok) bad[url] = r.text;
  });
  S.dcBad = bad;
  const miss = Object.entries(bad).map(([u, t]) => `${u} — ${t}`);
  S.dcRes = {
    title: stop ? 'Проверка остановлена' : 'Ссылки проверены',
    text: miss.length
      ? `Не открылись: ${miss.length}. Некоторые сайты не пускают программы — откройте в браузере.`
      : `Открываются все: ${urls.length}.`,
    miss,
  };
  if (S.step === 'eqdocs') renderPage();
}
const dcArticle = code => call('docs_files', {code}).then(r => r.files);
/** groups — записи с docs, code, pos; скачиваются файлы, страницы сайтов пропускаются. */
async function dcDownload(groups) {
  if (S.dcRun) return;
  const folder = await dcFolder();
  if (!folder) return;
  const got = [],
    miss = [],
    done = new Set(),
    found = {};
  let pages = 0;
  const stop = await dcWork('Скачиваю документы', groups, async g => {
    let docs = g.docs.filter(d => d.url && d.kind !== 'Страница' && d.kind !== 'Модель');
    if (g.code && g.docs.some(d => d.kind === 'Страница' && d.covers.length)) {
      try {
        const files = await dcArticle(g.code);
        found[g.code] = files;
        docs = [...files.filter(d => d.kind !== 'Модель'), ...docs];
      } catch (e) {
        miss.push(`Поз. ${g.pos.join(', ')}, артикул ${g.code} — ${e.message}`);
      }
    }
    for (const d of docs) {
      if (done.has(d.url)) continue;
      done.add(d.url);
      const item = `поз. ${g.pos.slice(0, 4).join(', ')}${g.pos.length > 4 ? '…' : ''} ${g.markas[0]}`;
      try {
        got.push((await call('docs_get', {url: d.url, folder, item, name: `${d.kind} ${d.title}`})).path);
      } catch (e) {
        if (/страница, а не файл/.test(e.message)) pages++;
        else miss.push(`Поз. ${g.pos.join(', ')}, ${d.title} — ${e.message}`);
      }
    }
  });
  S.dcRes = {
    title: stop ? 'Загрузка остановлена' : got.length ? 'Документы скачаны' : 'Файлы не скачаны',
    text: `Файлов: ${got.length}${got.length ? `, папка «${folder}»` : ''}.${pages ? ` Страниц сайтов пропущено: ${pages}.` : ''}`,
    show: got[0],
    miss,
  };
  if (Object.keys(found).length && !approved()) dcEdit('files', f => Object.assign(f, found), 'Документы изготовителей: список файлов');
  if (S.step === 'eqdocs') renderPage();
  else toast(`${S.dcRes.title}. ${S.dcRes.text}${miss.length ? ' Не получилось: ' + miss.join('; ') : ''}`, 8000);
}
async function dcRegister() {
  const path = await askPath(baseName('реестр документов'), 'xlsx', 'Книга Excel');
  if (!path) return;
  try {
    const r = await call('docs_register', {model: toModel(), path, extra: D().docs || {}});
    S.dcRes = {title: 'Реестр сохранён', text: r.path, path: r.path, miss: []};
    if (S.step === 'eqdocs') renderPage();
  } catch (e) {
    toast('Реестр не сохранён: ' + e.message, 7000);
  }
}
function bindDocs(pg) {
  const on = (id, fn) => {
    const b = pg.querySelector(id);
    if (b) b.onclick = fn;
  };
  on('#dcCheck', dcCheckLinks);
  on('#dcAll', () => dcDownload(S.dc.groups));
  on('#dcReg', dcRegister);
  on('#dcStop', () => {
    if (S.dcRun) S.dcRun.stop = true;
  });
  const q = pg.querySelector('#dcQ');
  if (q)
    q.oninput = () => {
      S.dcQ = q.value;
      pg.querySelector('#dcB').innerHTML = dcBody();
    };
}
document.addEventListener('click', e => {
  const link = e.target.closest('a[data-url]');
  if (link) {
    if (!TAURI) return; // в браузере ссылка открывается сама
    e.preventDefault();
    TAURI.core.invoke('open_url', {url: link.dataset.url}).catch(err => toast('Ссылка не открылась: ' + err, 7000));
    return;
  }
  const b = e.target.closest('button');
  if (!b) return;
  const {dcf, dcseen, dcadd, dcsave, dcdel, dcm, dcfiles, dcget} = b.dataset;
  if (dcf) {
    S.dcF = dcf;
    renderPage();
  } else if (dcseen)
    dcEdit(
      'seen',
      s => {
        if (s[dcseen]) delete s[dcseen];
        else s[dcseen] = new Date().toISOString().slice(0, 10);
      },
      'Отметка о документе изготовителя',
    );
  else if (dcadd !== undefined) {
    S.dcAdd = dcadd || null;
    renderPage();
    $('#dcN')?.focus();
  } else if (dcsave) {
    const title = $('#dcN').value.trim(),
      url = $('#dcU').value.trim(),
      kind = $('#dcK').value;
    if (!title || !/^https?:\/\/[^\s/]+\.[^\s]+/.test(url)) {
      toast('Укажите название и ссылку, которая начинается с https://', 5000);
      return;
    }
    S.dcAdd = null;
    dcEdit('own', o => (o[dcsave] ||= []).push({kind, title, url}), `Документ: ${title}`);
  } else if (dcdel)
    dcEdit(
      'own',
      o => {
        o[dcm] = (o[dcm] || []).filter(d => d.url !== dcdel);
        if (!o[dcm].length) delete o[dcm];
      },
      'Убрана своя ссылка на документ',
    );
  else if (dcfiles) {
    b.disabled = true;
    dcArticle(dcfiles).then(
      files => dcEdit('files', f => (f[dcfiles] = files), `Документы артикула ${dcfiles}`),
      err => {
        b.disabled = false;
        toast('Список не получен: ' + err.message, 7000);
      },
    );
  } else if (dcget) {
    const it = dcItem(+dcget);
    if (it) dcDownload([{...it, pos: [it.pos], markas: [it.marka]}]);
  }
});
