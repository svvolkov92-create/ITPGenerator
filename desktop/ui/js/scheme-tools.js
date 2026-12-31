/* Статус, модули, мини-карта, замечания ГИП, сравнение вариантов, масштаб. */
'use strict';
/* ---------- схема: статус подбора, модули, мини-карта, что изменилось ---------- */
const MOD_NAME = {INLET: 'Ввод', GVS: 'ГВС', GVS2: 'ГВС-2', MU: 'Подпитка', AUTO: 'Автоматика', METER: 'Учёт'};
function toggleStatus() {
  S.statusMap = !S.statusMap;
  $('#bStat').setAttribute('aria-pressed', String(S.statusMap));
  drawPane();
}
$('#bStat').onclick = toggleStatus;
function modules() {
  const m = new Map();
  for (const e of S.gen.pick?.elements || [])
    if (e.module) {
      const b = m.get(e.module);
      m.set(
        e.module,
        b ? [Math.min(b[0], e.rect[0]), Math.min(b[1], e.rect[1]), Math.max(b[2], e.rect[2]), Math.max(b[3], e.rect[3])] : [...e.rect],
      );
    }
  return [...m.entries()].sort((a, b) => a[1][0] - b[1][0]);
}
function drawMods() {
  const el = $('#pMods'),
    ok = S.gen.state === 'ok' && paneShown(),
    mods = ok ? modules() : [];
  el.hidden = !mods.length;
  el.innerHTML =
    '<option value="">Весь лист</option>' +
    mods
      .map(([id]) => {
        const c = D().circuits.find(x => x.id === id);
        return `<option value="${esc(id)}"${S.modOn === id ? ' selected' : ''}>${esc(c ? `${id} · ${c.name}` : MOD_NAME[id] || id)}</option>`;
      })
      .join('');
  updMini();
}
$('#pMods').onchange = e => {
  S.modOn = e.target.value || null;
  if (!S.modOn) {
    S.spot = false;
    setZoom(1);
  } else focusModule(S.modOn);
  drawMods();
};
function updMini() {
  const mini = $('#mini'),
    svg = view.querySelector('svg'),
    v = S.gen.pick?.view;
  if (!svg || !v || S.zoom <= 1.05 || !paneShown()) {
    mini.hidden = true;
    return;
  }
  mini.hidden = false;
  mini.style.right = $('#card').offsetWidth + 12 + 'px';
  const W = 190,
    H = Math.min(150, (W * v.h) / v.w),
    w = H < 150 ? W : (150 * v.w) / v.h;
  mini.style.width = w + 'px';
  mini.style.height = H + 'px';
  const sr = svg.getBoundingClientRect(),
    hr = view.getBoundingClientRect();
  const fx = (hr.left - sr.left) / sr.width,
    fy = (hr.top - sr.top) / sr.height,
    fw = view.clientWidth / sr.width,
    fh = view.clientHeight / sr.height;
  const box = r =>
    `left:${((r[0] - v.x0) / v.w) * w}px;top:${((v.y1 - r[3]) / v.h) * H}px;width:${((r[2] - r[0]) / v.w) * w}px;height:${((r[3] - r[1]) / v.h) * H}px`;
  mini.innerHTML =
    modules()
      .map(([, r]) => `<i style="${box(r)}"></i>`)
      .join('') + `<b style="left:${fx * w}px;top:${fy * H}px;width:${fw * w}px;height:${fh * H}px"></b>`;
  mini._wh = [w, H];
}
view.addEventListener('scroll', () => requestAnimationFrame(updMini));
$('#mini').onpointerdown = e => {
  e.stopPropagation();
  const [w, H] = $('#mini')._wh,
    r = $('#mini').getBoundingClientRect(),
    svg = view.querySelector('svg');
  const sr = svg.getBoundingClientRect(),
    hr = view.getBoundingClientRect();
  const px = ((e.clientX - r.left) / w) * sr.width,
    py = ((e.clientY - r.top) / H) * sr.height;
  view.scrollTo({
    left: px - view.clientWidth / 2 + (sr.left - hr.left + view.scrollLeft),
    top: py - view.clientHeight / 2 + (sr.top - hr.top + view.scrollTop),
    behavior: 'smooth',
  });
};
const WATCH = {
  'Условный проход DN': 'DN',
  'Kvs, м³/ч': 'Kvs',
  'Подача, м³/ч': 'G',
  'Напор, м': 'H',
  'Объём, л': 'V',
  'Площадь поверхности, м²': 'F',
  'Давление настройки, МПа': 'Pнастр',
  'Уставка перепада, кПа': 'уставка',
  'Тепловая мощность, кВт': 'Q',
  'Диапазон измерений': 'шкала',
  'Тип, марка': 'марка',
};
function diffGen(a, b) {
  const out = [],
    keys = new Set();
  const pa = new Map(a.pick.pipes.map(p => [p.code, p.dn]));
  for (const p of b.pick.pipes)
    if (pa.has(p.code) && (pa.get(p.code) || '') !== (p.dn || '')) out.push([`${p.code}`, pa.get(p.code) || '—', p.dn || '—']);
  const attrs = e => Object.fromEntries(e.params.map(p => [p.name, p.value]));
  const ea = new Map();
  for (const e of a.pick.elements) if (e.key && !ea.has(e.key)) ea.set(e.key, e);
  const seen = new Set();
  let added = 0;
  for (const e of b.pick.elements) {
    if (!e.key || seen.has(e.key)) continue;
    seen.add(e.key);
    const o = ea.get(e.key);
    if (!o) {
      added++;
      keys.add(e.key);
      continue;
    }
    const x = attrs(o),
      y = attrs(e);
    for (const [n, sh] of Object.entries(WATCH))
      if ((x[n] || '') !== (y[n] || '')) {
        const row = [`${sh} ${e.pos ? 'поз. ' + e.pos : e.tag || e.key}`, x[n] || '—', y[n] || '—'];
        if (!out.some(o => o.join('|') === row.join('|'))) out.push(row);
        keys.add(e.key);
      }
  }
  const removed = [...ea.keys()].filter(k => !seen.has(k)).length;
  if (added || removed)
    out.push(['Элементов', `${added ? '+' + added : ''}${added && removed ? ' / ' : ''}${removed ? '−' + removed : ''}`, '']);
  if (a.spec.length !== b.spec.length) out.push(['Позиций', String(a.spec.length), String(b.spec.length)]);
  return {items: out, keys: [...keys]};
}
function showChanges(df, ms) {
  const el = $('#chg');
  clearTimeout(showChanges.t);
  if (!df.items.length) {
    el.hidden = true;
    return;
  }
  el.innerHTML = `<div class="cgh"><b>Пересобрано · ${fmt(ms / 1000, 1)} с</b><button class="x" data-cgx aria-label="Закрыть">×</button></div>
    ${df.items
      .slice(0, 6)
      .map(
        ([n, a, b]) =>
          `<div class="cgr"><span>${esc(n)}</span><span>${b === '' ? `<b>${esc(a)}</b>` : `${esc(a)} → <b>${esc(b)}</b>`}</span></div>`,
      )
      .join('')}
    ${df.items.length > 6 ? `<div class="sub">и ещё ${df.items.length - 6}</div>` : ''}
    ${df.keys.length && paneShown() ? '<button class="btn sm pri" data-cgs>Показать на схеме</button>' : ''}`;
  el.hidden = false;
  el.querySelector('[data-cgx]').onclick = () => {
    el.hidden = true;
  };
  const sb = el.querySelector('[data-cgs]');
  if (sb)
    sb.onclick = () => {
      S.flash = df.keys;
      overlays();
      clearTimeout(S.flashT);
      S.flashT = setTimeout(() => {
        S.flash = null;
        overlays();
      }, 3000);
    };
  const arm = () => {
    showChanges.t = setTimeout(() => {
      el.hidden = true;
    }, 9000);
  };
  el.onmouseenter = () => clearTimeout(showChanges.t);
  el.onmouseleave = arm;
  arm();
}

/* ---------- замечания ГИП ---------- */
const RV_ST = {open: ['открыто', 'p-none'], fixed: ['исправлено', 'p-pre'], accepted: ['принято', 'p-ok']};
const rvOpen = () => D().review.filter(r => r.status !== 'accepted');
function addReview(target) {
  const b = modal(`<div class="mh"><h2>Замечание</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">${esc(target.label)}</p><textarea id="rvT" rows="4" placeholder="Что исправить"></textarea></div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="rvOk">Добавить</button></div>`);
  const t = b.querySelector('#rvT');
  t.focus();
  b.querySelector('#rvOk').onclick = () => {
    const text = t.value.trim();
    if (!text) {
      t.focus();
      return;
    }
    D().review.push({
      id: Date.now().toString(36),
      at: new Date().toLocaleString('ru-RU'),
      by: S.role === 'gip' ? 'ГИП' : 'Инженер',
      target,
      text,
      status: 'open',
    });
    S.dirty = true;
    closeModal();
    render();
  };
}
function setReview(id, status) {
  const r = D().review.find(x => x.id === id);
  if (!r) return;
  if (status === 'del') D().review.splice(D().review.indexOf(r), 1);
  else {
    r.status = status;
    r.atS = new Date().toLocaleString('ru-RU');
  }
  S.dirty = true;
  render();
}
function goReview(r) {
  if (r.target.type === 'field') return goPath(r.target.path);
  const e = S.gen.pick?.elements.find(x => x.key === r.target.key);
  if (e) {
    if (S.mode === 'data' && !schemeWin) setMode('split');
    requestAnimationFrame(() => {
      view._sel = {type: 'el', key: e.key, rect: e.rect, e};
      renderCard();
      overlays();
      SchemeView.focus(view, e.rect, () => S.zoom, setZoom);
    });
  }
}
function reviewSection() {
  const L = D().review,
    gip = S.role === 'gip';
  const item = (
    r,
    i,
  ) => `<div class="chk rv"><span class="pill ${RV_ST[r.status][1]}">${RV_ST[r.status][0]}</span><div><b style="font-weight:500">${i + 1}. ${esc(r.text)}</b><p>${esc(r.target.label)} · ${esc(r.by)}, ${esc(r.at)}</p></div>
    <div class="rva"><button class="link" data-rvgo="${r.id}">Показать</button>
    ${!gip && r.status === 'open' ? `<button class="btn sm" data-rvs="${r.id}:fixed">Исправлено</button>` : ''}
    ${gip && r.status !== 'accepted' ? `<button class="btn sm" data-rvs="${r.id}:accepted">Принять</button>` : ''}
    ${gip && r.status === 'fixed' ? `<button class="btn sm" data-rvs="${r.id}:open">Вернуть</button>` : ''}
    ${gip ? `<button class="link" data-rvs="${r.id}:del">Удалить</button>` : ''}</div></div>`;
  return `<section class="card"><h2>Замечания ГИП <small>${L.length ? `открыто ${L.filter(r => r.status === 'open').length} · исправлено ${L.filter(r => r.status === 'fixed').length} · принято ${L.filter(r => r.status === 'accepted').length}` : ''}</small></h2>
    ${L.length ? L.map(item).join('') : `<div class="chk"><span class="lvl n">Нет</span><div>${gip ? 'Флажок ⚑ у поля или «Замечание» в карточке элемента — замечание инженеру. «Утвердить» доступно, когда все замечания приняты.' : 'Замечаний ГИП нет.'}</div><span></span></div>`}</section>`;
}

/* ---------- правка арматуры ---------- */
const ED_KIND = {
  ball: 'Кран шаровой',
  butterfly: 'Затвор дисковый',
  balance: 'Клапан балансировочный',
  check: 'Клапан обратный',
  filter: 'Фильтр сетчатый',
  mano: 'Манометр',
  thermo: 'Термометр',
  drain: 'Спускник',
  vent: 'Воздухоотводчик',
};
/** Блок карточки элемента: убрать его или поставить рядом новый. */
function editCard(sel) {
  if (sel.type !== 'el' || approved()) return '';
  const e = sel.e;
  if (e.add)
    return `<div class="kg">Изменить схему</div><div class="ked"><p class="note">Добавлен вручную.</p><button class="btn sm" data-eddel="${esc(e.add)}">Убрать</button></div>`;
  if (!e.slot) return '';
  return `<div class="kg">Изменить схему</div><div class="ked">
    <div class="ked-r"><select class="inp" data-edk aria-label="Что добавить">${opt2(Object.entries(ED_KIND), S.edKind || 'ball')}</select><button class="btn sm" data-edadd="before" title="По ходу воды">Добавить до</button><button class="btn sm" data-edadd="after" title="По ходу воды">после</button></div>
    ${e.keep ? `<p class="note">Убрать нельзя. ${esc(e.keep)}.</p>` : '<button class="btn sm" data-eddel="">Убрать этот элемент</button>'}</div>`;
}
function bindEditCard(el, sel) {
  const k = el.querySelector('[data-edk]');
  if (k)
    k.onchange = () => {
      S.edKind = k.value;
    };
  el.querySelectorAll('[data-edadd]').forEach(b => {
    b.onclick = () => {
      const L = D().edits,
        kind = k.value,
        n = Math.max(0, ...L.map(x => +(/\d+/.exec(x.id || '')?.[0] || 0))) + 1;
      L.push({op: 'add', at: sel.e.slot, side: b.dataset.edadd, kind, id: `add${n}`});
      editDone(`Добавлено: ${ED_KIND[kind].toLowerCase()}`);
    };
  });
  el.querySelectorAll('[data-eddel]').forEach(b => {
    b.onclick = () => {
      const id = b.dataset.eddel;
      if (id) dropEdit(D().edits.findIndex(x => x.id === id && x.at.startsWith(`${sel.e.module}/`)));
      else D().edits.push({op: 'del', at: sel.e.slot, side: 'after', kind: '', id: ''});
      view._sel = null;
      editDone(`Убрано: ${sel.e.title.toLowerCase()}`);
    };
  });
}
/** Правка снята вместе с подбором добавленного элемента. */
function dropEdit(i) {
  const [x] = D().edits.splice(i, 1);
  if (x?.id) delete D().equipment[`${x.at.split('/')[0]}.${x.id}`];
}
function editDone(why) {
  S.edWait = true; // после сборки: если место не нашлось, правка снимается с объяснением
  touch(true, why);
}
/** Правки, которые не поместились на схему, не копятся: сразу снимаются. */
function checkEdits() {
  if (!S.edWait) return;
  S.edWait = false;
  const L = S.gen.edits || [],
    last = L.length - 1;
  if (last < 0 || !L[last].why || L.length !== D().edits.length) return;
  dropEdit(last);
  touch(true, 'Правка схемы снята');
  toast(`Не применено — ${L[last].why}`, 7000);
}
/** Список правок на шаге «Схема». */
function editSection() {
  const L = D().edits;
  if (!L.length) return '';
  const off = approved() ? ' disabled' : '';
  return `<section class="card" id="edCard"><h2>Арматура изменена вручную <small>${L.length}</small></h2>
    ${L.map((x, i) => {
      const g = S.gen.edits?.[i];
      return `<div class="edl"><span>${esc(g?.text || x.at)}${g?.why ? `<div class="sub bad">Не применено: ${esc(g.why)}</div>` : ''}</span><button class="link" data-edx="${i}"${off}>Отменить</button></div>`;
    }).join('')}
    <div class="edl"><span class="muted">Щёлкните элемент на схеме, чтобы убрать его или добавить рядом новый.</span><button class="link" data-edx="all"${off}>Вернуть всё как было</button></div></section>`;
}
function bindEdits(pg) {
  pg.querySelectorAll('[data-edx]').forEach(b => {
    b.onclick = () => {
      if (b.dataset.edx === 'all') while (D().edits.length) dropEdit(0);
      else dropEdit(+b.dataset.edx);
      touch(true, 'Правка схемы отменена');
    };
  });
}

/* ---------- сравнение вариантов ---------- */
const CMP_ROWS = [
  ['Расход сетевой воды', 'т/ч', 'g_net', 2],
  ['Площадь теплообменников (оценка)', 'м²', 'f_total', 1],
  ['Теплообменников', 'шт.', 'hx', 0],
  ['Насосов', 'шт.', 'pumps', 0],
  ['Позиций спецификации', '', 'positions', 0],
  ['Элементов на схеме', '', 'elements', 0],
  ['Формат листа', '', 'format'],
  ['Замечаний расчёта', '', 'warnings', 0],
  ['Ошибок проверок схемы', '', 'checks_failed', 0],
  ['Опросных листов', '', 'questionnaires', 0],
];
function cmpOptions() {
  const o = [
    ['rows', 'Раскладка листа: компактная, один или два ряда'],
    ...(hasGvs() ? [['gvs', 'Схема ГВС: одноступенчатая или двухступенчатая']] : []),
  ];
  for (const c of D().circuits) o.push([`hx:${c.id}`, `Резервирование теплообменников ${c.id}`], [`pump:${c.id}`, `Насосы ${c.id}`]);
  return o;
}
function cmpVariants(what) {
  if (what === 'rows') {
    const cur = rowsKey(S.gen.rows);
    return ['compact', '1', '2']
      .map(v => [v, ROWS[v]])
      .map(([v, l]) => ({
        label: l,
        current: v === cur,
        apply: d => {
          d.sheet.rows = v;
        },
        accept: () => {
          D().sheet.rows = v;
        },
      }));
  }
  if (what === 'gvs') {
    const cur = decided('scheme.gvs');
    return ['Одноступенчатая (M20)', 'Двухступенчатая смешанная (M21)'].map(v => ({
      label: v,
      current: v === cur,
      apply: d => {
        d.dec['scheme.gvs'] = {v, c: 'вариант'};
      },
      accept: () => {
        D().dec['scheme.gvs'] = {
          v,
          c: `Принято по сравнению вариантов, ${new Date().toLocaleDateString('ru-RU')}`,
          at: new Date().toLocaleString('ru-RU'),
        };
      },
    }));
  }
  const [k, id] = what.split(':'),
    list = Object.keys(k === 'hx' ? MAP.hx : MAP.pump);
  return list.map(v => ({
    label: v,
    current: D().circuits.find(c => c.id === id)?.[k] === v,
    apply: d => {
      const c = d.circuits.find(x => x.id === id);
      if (c) c[k] = v;
    },
    accept: () => {
      const c = D().circuits.find(x => x.id === id);
      if (c) c[k] = v;
    },
  }));
}
async function runCompare() {
  const what = $('#cmpWhat').value,
    vs = cmpVariants(what);
  S.cmp = {what, vs, res: vs.map(() => null), busy: true};
  renderPage();
  for (let i = 0; i < vs.length; i++) {
    const saved = S.d,
      copy = structuredClone(saved);
    vs[i].apply(copy);
    S.d = copy;
    let model;
    try {
      model = toModel();
    } finally {
      S.d = saved;
    }
    try {
      S.cmp.res[i] = (await call('generate', {model})).summary;
    } catch (e) {
      S.cmp.res[i] = {error: e.message};
    }
    S.docStale = true;
    if (S.step === 'scheme') renderPage();
  }
  S.cmp.busy = false;
  if (S.step === 'scheme') renderPage();
}
function cmpSection() {
  const c = S.cmp,
    opts2 = cmpOptions();
  let table = '';
  if (c) {
    const max = k => Math.max(...c.res.map(r => +r?.[k] || 0), 1e-9);
    table = `<div class="tw"><table class="cmpt"><thead><tr><th></th>${c.vs.map(v => `<th>${esc(v.label)}${v.current ? ' <span class="pill p-ok">текущий</span>' : ''}</th>`).join('')}</tr></thead><tbody>
    ${CMP_ROWS.map(
      ([n, u, k, d]) =>
        `<tr><td>${n}${u ? `<span class="un">${u}</span>` : ''}</td>${c.res
          .map(r =>
            !r
              ? '<td class="muted">…</td>'
              : r.error
                ? `<td class="bad">${k === 'g_net' ? esc(r.error) : ''}</td>`
                : `<td class="r">${d === undefined ? esc(r[k] || '—') : `<div class="cbar"><i style="width:${((+r[k] || 0) / max(k)) * 100}%"></i><span>${fmt(+r[k], d)}</span></div>`}</td>`,
          )
          .join('')}</tr>`,
    ).join('')}
    <tr><td></td>${c.vs.map((v, i) => `<td>${v.current ? '' : `<button class="btn sm" data-cmpok="${i}"${c.busy || approved() || !c.res[i] || c.res[i].error ? ' disabled' : ''}>Принять вариант</button>`}</td>`).join('')}</tr></tbody></table></div>`;
  }
  return `<section class="card"><h2>Сравнение вариантов <small>каждый вариант собирается полностью, как основной</small></h2><div class="bar">
    <select class="inp" id="cmpWhat" style="width:auto">${opts2.map(([v, l]) => `<option value="${v}"${c?.what === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>
    <button class="btn" id="bCmp"${c?.busy ? ' disabled' : ''}>${c?.busy ? 'Сравниваю…' : 'Сравнить'}</button></div>${table}</section>`;
}

/* ---------- плотность и масштаб интерфейса ---------- */
const UI = (() => {
  try {
    return {zoom: 1, compact: false, card: 350, ...JSON.parse(localStorage.getItem('itp-ui') || '{}')};
  } catch {
    return {zoom: 1, compact: false, card: 350};
  }
})();
function applyUi() {
  document.body.classList.toggle('compact', !!UI.compact);
  for (const k of ['theme', 'accent'])
    if (UI[k]) document.documentElement.dataset[k] = UI[k];
    else delete document.documentElement.dataset[k];
  for (const s of ['header', 'nav', 'main.data', 'footer']) {
    const el = $(s);
    if (el) el.style.zoom = UI.zoom === 1 ? '' : String(UI.zoom);
  }
  $('#card').style.width = UI.card + 'px';
}
function setUi(p) {
  Object.assign(UI, p);
  UI.zoom = Math.min(1.6, Math.max(0.7, Math.round(UI.zoom * 10) / 10));
  try {
    localStorage.setItem('itp-ui', JSON.stringify(UI));
  } catch {
    /* без сохранения: настройка на сеанс */
  }
  applyUi();
  renderChrome();
  requestAnimationFrame(drawPane);
}
(() => {
  // ширина карточки элемента — перетаскиванием левого края
  const h = document.createElement('div');
  h.className = 'cres';
  h.title = 'Ширина карточки';
  $('#card').before(h);
  h.onpointerdown = e => {
    const x0 = e.clientX,
      w0 = $('#card').offsetWidth;
    h.setPointerCapture(e.pointerId);
    h.onpointermove = ev => {
      UI.card = Math.min(640, Math.max(260, w0 - (ev.clientX - x0)));
      $('#card').style.width = UI.card + 'px';
    };
    h.onpointerup = () => {
      h.onpointermove = null;
      setUi({});
    };
  };
})();
