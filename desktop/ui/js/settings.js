/* Окно «Настройки» и запуск программы. */
'use strict';
/* ---------- настройки: этот проект, мастерская (новые проекты), программа ---------- */
const WS = {cfg: {}, sheet: {}, release: {}, pick: {}}; // мастерская: только отличия от заводских значений
let ABOUT = null;
const ON_OFF = {pdf: true, report: true, startup: true, protocols: true, questionnaires: true, project: true, dir: '', pump: ''};
const cfgItem = (k, lim) => {
  const [, n, u, h] = CFG_FIELDS.find(x => x[0] === k);
  return {g: 'cfg', k, n, u, h, t: 'n', lim};
};
const PN_LIST = {16: '16 бар', 25: '25 бар', 40: '40 бар'};
const ACCENTS = {'': ['Оранжевый', '#e8731a'], blue: ['Синий', '#2f6fb5'], green: ['Зелёный', '#2f7d4f'], graphite: ['Графит', '#55524c']};
const ZOOMS = [0.7, 0.8, 0.9, 1, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6];
const THEMES = {'': 'Как в Windows', light: 'Светлая', dark: 'Тёмная'};
const lineItem = k => ({
  g: 'sheet',
  k,
  n: LINE_STYLES[k][0],
  t: LINE_STYLES[k][1],
  h: {signals: 'ГОСТ 21.408-2013, п. 5.3.6', reducers: 'В спецификации они есть всегда'}[k] || '',
});
const SETTINGS = [
  [
    'Оформление схемы',
    [
      [
        '',
        [
          {
            g: 'sheet',
            k: 'rows',
            n: 'Раскладка',
            t: {auto: ROWS.auto, compact: ROWS.compact, 1: ROWS[1], 2: ROWS[2]},
            order: ['auto', 'compact', '1', '2'],
          },
          {
            g: 'sheet',
            k: 'format',
            n: 'Формат листа',
            t: Object.fromEntries(FORMATS.map(f => [f, f])),
            h: 'Авто: сначала А3, А2, А1, А2×3',
          },
          lineItem('signals'),
          lineItem('crossings'),
          lineItem('reducers'),
          {g: 'sheet', k: 'album', n: 'Комплект листов в одном DXF', t: 'b', h: 'Общие данные, схема, спецификация, план'},
        ],
      ],
    ],
  ],
  [
    'Основная надпись',
    [
      [
        '',
        [
          ['org', 'Организация'],
          ['dev', 'Разработал'],
          ['chk', 'Проверил'],
          ['nk', 'Нормоконтроль'],
          ['gip', 'ГИП'],
        ].map(([k, n]) => ({g: 'sheet', k, n, t: 's'})),
      ],
    ],
  ],
  [
    'Расчёт',
    [
      [
        'Теплообменники',
        [cfgItem('k'), cfgItem('z', [0, 100]), cfgItem('dpHx', [0, 500]), cfgItem('dmin'), cfgItem('portV'), cfgItem('tGvsRet')],
      ],
      [
        'Клапаны и насосы',
        [
          cfgItem('dpValve'),
          cfgItem('auth', [0, 0.99]),
          cfgItem('cavZ', [0.01, 1]),
          cfgItem('pmarg', [0, 100]),
          cfgItem('fillH', [0.1, 5]),
        ],
      ],
      [
        'Трубы и изоляция',
        [
          cfgItem('v'),
          cfgItem('dpItp', [0, 500]),
          cfgItem('ke', [0.001, 5]),
          cfgItem('pipeRes', [0, 100]),
          cfgItem('isoL', [0.001, 0.2]),
          cfgItem('isoK', [0.01, 1]),
        ],
      ],
      ['Учёт и сверка', [cfgItem('metV'), cfgItem('metD', [1.01, 100000]), cfgItem('tol', [0, 100])]],
    ],
  ],
  [
    'Подбор',
    [
      [
        '',
        [
          {
            g: 'pick',
            k: 'pump',
            n: 'Предпочтительный изготовитель насосов',
            t: {'': 'Без предпочтения', CNP: 'CNP', Ридан: 'Ридан'},
            all: true,
            h: 'Его кнопка «Подобрать все» стоит первой',
          },
          {g: 'pick', k: 'pn', n: 'Номинальное давление арматуры', t: PN_LIST, h: 'Для арматуры без принятой марки'},
          {act: 'catalog', n: 'Каталог оборудования мастерской', b: 'Открыть каталог…'},
        ],
      ],
    ],
  ],
  [
    'Выпуск',
    [
      [
        '',
        [
          {g: 'release', k: 'dir', n: 'Папка для комплектов', t: 'dir', all: true, h: 'Пусто: рядом с файлом проекта'},
          {g: 'release', k: 'pdf', n: 'Чертежи в PDF', t: 'b', all: true},
          {g: 'release', k: 'report', n: 'Расчётная записка', t: 'b', all: true},
          {g: 'release', k: 'startup', n: 'Режимная карта и пуск', t: 'b', all: true},
          {g: 'release', k: 'protocols', n: 'Протоколы подбора', t: 'b', all: true},
          {g: 'release', k: 'questionnaires', n: 'Опросные листы', t: 'b', all: true},
          {g: 'release', k: 'project', n: 'Файл проекта .itp', t: 'b', all: true},
        ],
      ],
    ],
  ],
  [
    'Темы и оформление',
    [
      [
        '',
        [
          {ui: 'theme', n: 'Тема', w: 'тёмная светлая ночь'},
          {ui: 'accent', n: 'Цвет акцента', w: 'цвет оранжевый синий зелёный'},
          {
            ui: 'zoom',
            n: 'Масштаб',
            t: Object.fromEntries(ZOOMS.map(z => [z, `${Math.round(z * 100)} %`])),
            order: ZOOMS.map(String),
            h: 'Ctrl + и Ctrl −',
          },
          {ui: 'compact', n: 'Компактные строки', t: 'b', h: 'Больше данных на экране'},
        ],
      ],
    ],
  ],
  ['О программе', [['', [{about: 1, n: 'О программе', w: 'версия обновление каталог библиотека папка'}]]]],
];
const SET_ALL = SETTINGS.flatMap(([s, gs]) =>
  gs.flatMap(([, L]) => L.map(x => ({...x, s, id: `${x.g || ''}.${x.k || x.ui || x.act || 'about'}`}))),
);
const setById = id => SET_ALL.find(x => x.id === id);
const SET_SYN = {
  насос: ['pick.pump', 'cfg.pmarg', 'cfg.fillH'],
  автоматик: ['sheet.signals'],
  гост: ['sheet.signals'],
  изоляц: ['cfg.isoL', 'cfg.isoK', 'cfg.pipeRes'],
  подпис: ['sheet.dev', 'sheet.chk', 'sheet.nk', 'sheet.gip'],
  лист: ['sheet.format', 'sheet.rows', 'sheet.album'],
  обновл: ['.about'],
  теплообмен: ['cfg.k', 'cfg.z', 'cfg.dpHx', 'cfg.dmin', 'cfg.portV'],
  комплект: [
    'release.dir',
    'release.pdf',
    'release.report',
    'release.startup',
    'release.protocols',
    'release.questionnaires',
    'release.project',
  ],
};
/** Заводское значение: то, с чем программа приходит после установки. */
const factory = x => (x.g === 'cfg' ? CFG()[x.k] : x.g === 'sheet' ? EXAMPLE().sheet[x.k] : x.k === 'pn' ? '16' : ON_OFF[x.k]);
const shop = x => WS[x.g][x.k] ?? factory(x);
const inProject = x =>
  x.k === 'pn' ? (D().equipmentDefaults.ITP_KRAN_SHAR?.PN ?? '16') : x.g === 'sheet' && LINE_STYLES[x.k] ? lineStyle(x.k) : D()[x.g][x.k];
const setVal = x => (x.ui ? (UI[x.ui] ?? '') : x.all ? shop(x) : inProject(x));
const setDiff = x => !!x.g && !x.all && String(inProject(x)) !== String(shop(x));
const setShow = (x, v) =>
  x.t === 'b'
    ? v
      ? 'да'
      : 'нет'
    : typeof x.t === 'object'
      ? (x.t[v] ?? String(v))
      : v === ''
        ? 'пусто'
        : typeof v === 'number'
          ? `${plain(v)} ${x.u || ''}`.trim()
          : String(v);
function setProjectOn(d, x, v) {
  if (x.k === 'pn') for (const o of Object.values(d.equipmentDefaults)) o.PN = v;
  else d[x.g][x.k] = v;
}
/** Новый проект начинается со значений мастерской. */
function applyShop(d) {
  for (const x of SET_ALL) if (x.g && !x.all) setProjectOn(d, x, shop(x));
  return d;
}
async function setShop(x, v) {
  const was = WS[x.g][x.k];
  if (x.g === 'release') S.relSel = null;
  if (v === factory(x)) delete WS[x.g][x.k];
  else WS[x.g][x.k] = v;
  try {
    await call('settings_put', {values: WS});
    return true;
  } catch (e) {
    if (was === undefined) delete WS[x.g][x.k];
    else WS[x.g][x.k] = was;
    toast('Настройка не сохранена: ' + e.message, 7000);
    return false;
  }
}
async function loadShop() {
  const r = await call('settings_get');
  for (const x of SET_ALL) {
    const v = x.g && r.values[x.g]?.[x.k];
    if (v !== undefined && typeof v === typeof factory(x) && (typeof x.t !== 'object' || v in x.t)) WS[x.g][x.k] = v;
  }
  for (const [k, v] of Object.entries(r.values.release || {})) if (k.startsWith(SET_PRE) && typeof v === 'string') WS.release[k] = v;
  ABOUT = r.about;
  if (r.error) toast(`${r.error}. Взяты заводские значения.`, 9000);
}
const setw = {sec: SETTINGS[0][0], q: ''};
const setFind = q => {
  const t = normq(q),
    keys = Object.entries(SET_SYN)
      .filter(([w]) => t.includes(w) || (t.length > 2 && w.startsWith(t)))
      .flatMap(([, ids]) => ids);
  return SET_ALL.filter(
    x => keys.includes(x.id) || normq([x.n, x.h, x.w, x.s, ...(typeof x.t === 'object' ? Object.values(x.t) : [])].join(' ')).includes(t),
  );
};
function setCtl(x, off) {
  if (x.act) return `<button class="btn sm" data-setact="${x.act}">${x.b}</button>`;
  const v = setVal(x),
    a = `id="set-${x.id}" data-set="${x.id}"${off}`;
  if (x.t === 'b') return `<input type="checkbox" ${a}${v ? ' checked' : ''}>`;
  if (x.t === 'n') return `<input class="inp n" inputmode="decimal" ${a} value="${plain(v)}"><span class="u">${x.u || ''}</span>`;
  if (typeof x.t === 'object')
    return `<select class="inp" ${a}>${(x.order || Object.keys(x.t)).map(k => `<option value="${esc(k)}"${k === String(v) ? ' selected' : ''}>${esc(x.t[k])}</option>`).join('')}</select>`;
  return `<input class="inp" ${a} value="${esc(v)}">${x.t === 'dir' && TAURI ? '<button class="btn sm" data-setact="dir">Выбрать…</button>' : ''}`;
}
function setRow(x) {
  if (x.about) return setAbout();
  if (x.ui === 'theme')
    return `<h4>Тема</h4><div class="thc">${Object.entries(THEMES)
      .map(
        ([k, n]) =>
          `<button data-setui="theme:${k}" class="${(UI.theme || '') === k ? 'on' : ''}" aria-pressed="${(UI.theme || '') === k}"><span class="thp">${themePic(k)}</span>${n}</button>`,
      )
      .join('')}</div>`;
  if (x.ui === 'accent')
    return `<h4>Цвет акцента</h4><div class="acs">${Object.entries(ACCENTS)
      .map(
        ([k, [n, c]]) =>
          `<button data-setui="accent:${k}" class="${(UI.accent || '') === k ? 'on' : ''}" aria-pressed="${(UI.accent || '') === k}"><i style="background:${c}"></i>${n}</button>`,
      )
      .join('')}</div><div class="sub">Кнопки и выбор. Расчётные значения остаются оранжевыми, цвета труб на схеме не меняются.</div>`;
  const own = x.ui || x.all || x.act,
    lock = !own && approved();
  const src = x.act
    ? ''
    : x.ui
      ? 'Только этот компьютер'
      : x.all
        ? 'Для всех проектов'
        : setDiff(x)
          ? `<b>Изменено в проекте</b>В мастерской: ${esc(setShow(x, shop(x)))}<br>${lock ? '' : `<button class="link" data-setback="${x.id}">Вернуть</button>`}<button class="link" data-setup="${x.id}">Принять для мастерской</button>`
          : 'Как в мастерской';
  return `<div class="setr"><label for="set-${x.id}">${esc(x.n)}${x.h ? `<small>${esc(x.h)}</small>` : ''}</label><div class="setv">${setCtl(x, lock ? ' disabled' : '')}</div><div class="sets">${src}</div></div>`;
}
const themePic = k => {
  const half = (bg, sf, ln, x) =>
    `<g transform="translate(${x} 0)"><rect width="160" height="74" fill="${bg}"/><rect y="0" width="160" height="12" fill="${sf}"/><rect x="6" y="18" width="36" height="50" rx="3" fill="${sf}"/><rect x="48" y="18" width="106" height="50" rx="3" fill="${sf}"/><path d="M56 30h60M56 40h80M56 50h44" stroke="${ln}" stroke-width="3"/><rect x="10" y="23" width="28" height="7" rx="2" fill="var(--acc)"/></g>`;
  const L = ['#f3f3f1', '#fff', '#cfccc5'],
    K = ['#121211', '#262422', '#5a5650'];
  return `<svg viewBox="0 0 160 74" width="100%" height="100%" preserveAspectRatio="xMinYMin slice" aria-hidden="true">${half(...(k === 'dark' ? K : L), 0)}${k ? '' : `<svg x="80" width="80" height="74" viewBox="80 0 80 74">${half(...K, 0)}</svg>`}</svg>`;
};
function setAbout() {
  const a = ABOUT || {},
    row = (n, v) =>
      `<div class="setr" style="grid-template-columns:230px minmax(0,1fr)"><span class="muted">${n}</span><span>${v}</span></div>`;
  return `<div class="abt"><div class="logo" aria-hidden="true">ИТП</div><div><b>ИТП-Конструктор ${esc(S.appVersion || '')}</b><span class="sub">Принципиальная схема ИТП, расчёт и подбор оборудования. ООО ПМ «Тандем»</span></div></div>
    ${row('Условные обозначения', `библиотека ITP_UGO ${esc(S.libVersion || '—')}`)}${a.hx ? row('Встроенные каталоги', `теплообменники Ридан НН — ${a.hx}, насосы Ридан и CNP — ${a.pumps}, клапаны Ридан — ${a.valves} моделей`) : ''}
    ${row('Данные мастерской', `<code>${esc(a.folder || '—')}</code><small class="sub" style="display:block">Настройки, каталог и шаблоны. Папку можно скопировать на другой компьютер.</small>`)}
    ${row('Обновления', `<label class="chkl" style="margin:0"><input type="checkbox" id="setUpd"${UI.noUpd ? '' : ' checked'}> Проверять при запуске</label>`)}
    ${row('Страница выпусков', '<code>github.com/svvolkov92-create/ITPGenerator/releases</code>')}
    <div class="note">Расчёты предварительные: до ответа изготовителей и расчётного ядра. Каталоги даны по открытым материалам изготовителей.</div>
    <div style="display:flex;gap:8px;margin-top:14px"><button class="btn pri" data-setact="upd">Проверить обновление</button><button class="btn" data-setact="copy">Скопировать сведения</button></div>`;
}
function setBody() {
  if (setw.q.trim()) {
    const f = setFind(setw.q);
    return f.length
      ? `<h3>Найдено: ${f.length}</h3>` +
          SETTINGS.map(([s]) => {
            const L = f.filter(x => x.s === s);
            return L.length ? `<h4>${s}</h4>${L.map(setRow).join('')}` : '';
          }).join('')
      : '<h3>Ничего не нашлось</h3><p class="muted">Попробуйте другое слово: «насос», «лист», «клапан», «подпись».</p>';
  }
  const [s, gs] = SETTINGS.find(x => x[0] === setw.sec);
  return (
    (s === 'О программе' ? '' : `<h3>${s}</h3>`) +
    gs
      .map(([t, L]) => (t ? `<h4>${t}</h4>` : '') + L.map(x => setRow(setById(`${x.g || ''}.${x.k || x.ui || x.act || 'about'}`))).join(''))
      .join('')
  );
}
function openSettings(sec = '', q = '') {
  if (sec) setw.sec = sec;
  setw.q = q;
  const b =
    modal(`<div class="seth"><h2>Настройки</h2><input id="setQ" type="search" placeholder="Найти: насос, формат, изоляция" aria-label="Поиск настройки" value="${esc(q)}"><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="setg"><div class="setn" role="group" aria-label="Разделы настроек"></div><div class="setc"></div></div>`);
  b.classList.add('setw');
  const box = b.querySelector('.setc');
  const draw = (top = box.scrollTop) => {
    if (!b.contains(box)) return;
    const id = b.contains(document.activeElement) ? document.activeElement.id : '';
    b.querySelector('.setn').innerHTML = SETTINGS.map(([s]) => {
      const n = SET_ALL.filter(x => x.s === s && setDiff(x)).length;
      return `<button data-setsec="${s}" class="${!setw.q.trim() && s === setw.sec ? 'on' : ''}">${s}${n ? `<i title="Отличий от мастерской">${n}</i>` : ''}</button>`;
    }).join('');
    box.innerHTML = setBody();
    box.scrollTop = top;
    if (id && id !== 'setQ') document.getElementById(id)?.focus({preventScroll: true});
  };
  // правка поля завершается нажатием другой кнопки: перерисовка до отпускания мыши съела бы это нажатие
  let down = false;
  b.onpointerdown = () => {
    down = true;
    addEventListener(
      'pointerup',
      () => {
        down = false;
      },
      {once: true},
    );
  };
  const redraw = () => {
    if (down) addEventListener('pointerup', () => setTimeout(draw), {once: true});
    else draw();
  };
  const put = async (x, v) => {
    if (x.ui) setUi({[x.ui]: x.ui === 'zoom' ? +v : v});
    else if (x.all) await setShop(x, v);
    else if (String(inProject(x)) !== String(v)) {
      setProjectOn(D(), x, v);
      touch(true, `Настройка: ${x.n}`);
    }
    redraw();
  };
  b.oninput = e => {
    if (e.target.id === 'setQ') {
      setw.q = e.target.value;
      draw(0);
    }
  };
  b.onchange = e => {
    if (e.target.id === 'setUpd') {
      setUi({noUpd: !e.target.checked});
      return;
    }
    const x = setById(e.target.dataset.set);
    if (!x) return;
    if (x.t === 'b') {
      put(x, e.target.checked);
      return;
    }
    if (x.t !== 'n') {
      put(x, x.t === 's' || x.t === 'dir' ? e.target.value.trim() : e.target.value);
      return;
    }
    const v = parseQty(e.target.value, x.u),
      [lo, hi] = x.lim || [1e-9, 1e9];
    if (v === null || v < lo || v > hi) {
      toast(
        v === null
          ? `Не понял значение «${e.target.value}».`
          : `${x.n}: допустимо ${x.lim ? `от ${plain(lo)} до ${plain(hi)}` : 'только больше нуля'}.`,
        5000,
      );
      e.target.value = plain(setVal(x));
      return;
    }
    put(x, v);
  };
  b.onclick = async e => {
    const t = e.target.closest('button');
    if (!t) return;
    const d = t.dataset;
    if (d.setsec) {
      setw.sec = d.setsec;
      setw.q = b.querySelector('#setQ').value = '';
      draw(0);
    } else if (d.setback) {
      const x = setById(d.setback);
      put(x, shop(x));
    } else if (d.setup) {
      const x = setById(d.setup);
      if (await setShop(x, inProject(x))) toast(`Принято для мастерской: ${x.n}`);
      draw();
    } else if (d.setui) {
      const [k, v] = d.setui.split(':');
      put({ui: k}, v);
    } else if (d.setact === 'catalog') openCatalog();
    else if (d.setact === 'upd') updCheck(true);
    else if (d.setact === 'dir') {
      const f = await TAURI.dialog.open({
        directory: true,
        multiple: false,
        title: 'Папка для комплектов выпуска',
        defaultPath: shop(setById('release.dir')) || undefined,
      });
      if (f) put(setById('release.dir'), f);
    } else if (d.setact === 'copy') {
      try {
        await navigator.clipboard.writeText(`ИТП-Конструктор ${S.appVersion}, ITP_UGO ${S.libVersion}, ${navigator.userAgent}`);
        toast('Сведения скопированы');
      } catch {
        toast('Не удалось скопировать');
      }
    }
  };
  draw(0);
  if (!sec) b.querySelector('#setQ').focus();
}

async function boot() {
  S.hidden = (UI.hidden || []).filter(k => LAYERS.some(x => x[0] === k));
  drawLayers();
  resetHistory();
  go(location.hash.slice(1) || 'home');
  for (let i = 0; i < 40; i++) {
    // первый запуск модуля схемы из установленной программы — несколько секунд
    try {
      const p = await call('ping');
      S.libVersion = p.library;
      S.appVersion = p.version;
      break;
    } catch (e) {
      if (i === 39) {
        Object.assign(S.gen, {state: 'error', msg: 'Модуль схемы не запустился|' + e.message});
        drawPane();
        return;
      }
      await new Promise(r => setTimeout(r, 500));
    }
  }
  try {
    await loadShop();
  } catch (e) {
    toast('Настройки мастерской не загружены: ' + e.message, 6000);
  }
  runGen();
  DRAFT.timer = setInterval(draftTick, DRAFT_MS);
  draftOffer().catch(e => toast('Копии прошлой работы не прочитаны: ' + e.message, 6000));
  if (TAURI && !UI.noUpd) setTimeout(() => updCheck(false), 5000);
}
boot();
