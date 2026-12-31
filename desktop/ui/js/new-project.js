/* ТУ из PDF, новый проект, шаблоны, каталог мастерской. */
'use strict';
/* ---------- ТУ из PDF ---------- */
const fileB64 = f =>
  new Promise((ok, no) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(',')[1] || '');
    r.onerror = () => no(r.error);
    r.readAsDataURL(f);
  });
/** Значения из текстового PDF ТУ — в окно сверки; target — проект или черновик мастера, onDone — вернуться в мастер. */
async function tuFromPdf(file, target, onDone) {
  if (!target && approved()) {
    toast('Версия утверждена — данные не меняются');
    return;
  }
  if (!file) {
    const inp = $('#fPdf');
    inp.value = '';
    inp.onchange = () => {
      if (inp.files[0]) tuFromPdf(inp.files[0], target, onDone);
    };
    inp.click();
    return;
  }
  if (!/\.pdf$/i.test(file.name)) {
    toast('Нужен файл PDF с текстом ТУ');
    return;
  }
  toast(`Читаю «${file.name}»…`, 30000);
  try {
    const r = await call('parse_tu', {data: await fileB64(file)});
    toast(r.found.length ? `Найдено значений: ${r.found.length}` : 'Знакомых значений не нашлось');
    showTu(r, file.name, target, onDone);
  } catch (e) {
    toast('ТУ не прочитаны: ' + e.message, 8000);
    onDone?.(0);
  }
}
function showTu(r, name, target, onDone) {
  const tgt = target || D(),
    F = r.found;
  const val = (v, u) => (v === null || v === undefined || v === '' ? '—' : typeof v === 'number' ? `${plain(v, 3)} ${u}` : String(v));
  const b = modal(
    `<div class="mh"><h2>ТУ из PDF</h2><button class="x" id="tuX1" aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 8px">${esc(name)} · страниц ${r.pages}. Отметьте, что внести. Значения «проверить» (диапазон, среднее) не отмечены — сверьте с фрагментом.</p>
    <div class="mb">${
      F.length
        ? `<table class="itab tut"><thead><tr><th></th><th>Параметр</th><th>Сейчас</th><th>Из ТУ</th><th>Где в ТУ</th></tr></thead><tbody>${F.map(
            (f, i) =>
              `<tr><td><input type="checkbox" data-tu="${i}"${f.sure ? ' checked' : ''} aria-label="${esc(f.label)}"></td><td>${esc(f.label)}${f.sure ? '' : ' <span class="pre">проверить</span>'}</td>
      <td class="muted nw">${esc(val(getPath(f.path, tgt), f.unit))}</td><td class="nw"><b>${esc(val(f.value, f.unit))}</b></td><td class="sub">стр. ${f.page}<div class="snip">«${esc(f.snippet)}»</div></td></tr>`,
          ).join('')}</tbody></table>`
        : '<p class="muted">В тексте не нашлось знакомых формулировок (номер ТУ, давления, график, нагрузки). Внесите значения вручную.</p>'
    }</div>
    <div class="mf"><span class="sub" id="tuN"></span><span style="flex:1"></span><button class="btn" id="tuX">Отмена</button><button class="btn pri" id="tuOk"${F.length ? '' : ' disabled'}>Принять</button></div>`,
    true,
  );
  const cntN = () => {
    const n = b.querySelectorAll('[data-tu]:checked').length;
    b.querySelector('#tuN').textContent = `Отмечено: ${n}`;
  };
  b.onchange = cntN;
  cntN();
  const cancel = () => {
    closeModal();
    onDone?.(0);
  };
  b.querySelector('#tuX').onclick = cancel;
  b.querySelector('#tuX1').onclick = cancel;
  b.querySelector('#tuOk').onclick = () => {
    let n = 0;
    b.querySelectorAll('[data-tu]:checked').forEach(x => {
      const f = F[+x.dataset.tu];
      setPathOn(tgt, f.path, f.value);
      n++;
    });
    closeModal();
    if (onDone) onDone(n);
    else if (n) {
      touch(true, `ТУ из PDF: ${n} знач.`);
      toast(`Внесено из ТУ: ${n}`);
    }
  };
}
(() => {
  // перетаскивание PDF в окно программы
  let n = 0;
  const files = e => [...(e.dataTransfer?.types || [])].includes('Files');
  document.addEventListener('dragenter', e => {
    if (files(e)) {
      n++;
      $('#drop').hidden = false;
    }
  });
  document.addEventListener('dragleave', e => {
    if (files(e) && --n <= 0) {
      n = 0;
      $('#drop').hidden = true;
    }
  });
  document.addEventListener('dragover', e => {
    if (files(e)) e.preventDefault();
  });
  document.addEventListener('drop', e => {
    if (!files(e)) return;
    e.preventDefault();
    n = 0;
    $('#drop').hidden = true;
    const f = e.dataTransfer.files[0];
    if (!f) return;
    if (WZ && !$('#modal').hidden) {
      wzRead();
      tuFromPdf(f, WZ.d, () => wzDraw());
    } else tuFromPdf(f);
  });
})();

/* ---------- новый проект: пустой, из шаблона, мастер ---------- */
function blankProject() {
  const d = EXAMPLE();
  Object.assign(d.project, {code: '', name: '', addr: '', tuNo: '', customer: '', tso: ''});
  Object.assign(d.tu, {
    p1: [null, null, null],
    p2: [null, null, null],
    pst: null,
    sumP1: null,
    sumP2: null,
    tau1: null,
    tau2: null,
    cut: null,
    brk: null,
    sumTau1: null,
    table: [],
    qHeat: null,
    qGvs: null,
  });
  d.circuits = [
    {
      id: 'C1',
      type: 'Отопление',
      name: 'Отопление',
      pipes: 'Т11/Т21',
      q: null,
      t1: 80,
      t2: 60,
      conn: 'авто',
      dp: null,
      h: null,
      v: null,
      pa: null,
      hx: '1×100 %',
      pump: '1 раб. + 1 рез.',
    },
  ];
  Object.assign(d.gvs, {qmax: null, qavg: null, circ: null, hreq: null, hcw: null, hcwMax: null, dpCirc: null});
  return applyShop(d);
}
function versionData() {
  const {log, review, versions, tasks, calcSnap, revisions, ...rest} = structuredClone(D());
  return rest;
}
function fromTemplate(p) {
  const d = fromFile(p);
  Object.assign(d.project, {code: '', name: '', addr: '', tuNo: ''});
  return Object.assign(d, {ver: 1, status: 'draft', approvedBy: '', review: [], log: [], versions: [], tasks: {}, revisions: []});
}
let WZ = null;
const WZ_T = ['Объект', 'Технические условия', 'Контуры', 'ГВС'];
const WZ_F = [
  [
    ['project.code', 'Шифр', 't', 1],
    ['project.name', 'Наименование объекта', 't', 1],
    ['project.addr', 'Адрес', 't', 1],
    ['project.city', 'Город (температура наружного воздуха по СП 131)', 'sel', 1, '', CITIES],
    ['project.stage', 'Стадия', 'sel', 1, '', ['П', 'Р']],
  ],
  [
    ['project.tuNo', 'Номер и дата ТУ', 't', 0],
    ['project.tso', 'ТСО', 't', 0],
    ['tu.p1.0', 'Давление в подающем P1', 'n', 1, 'МПа'],
    ['tu.p2.0', 'Давление в обратном P2', 'n', 1, 'МПа'],
    ['tu.pst', 'Статическое давление', 'n', 0, 'МПа'],
    ['tu.tau1', 'График: τ1 при tн.р', 'n', 1, '°C'],
    ['tu.tau2', 'График: τ2 при tн.р', 'n', 1, '°C'],
    ['tu.cut', 'Срезка графика', 'n', 0, '°C'],
    ['tu.brk', 'Точка излома', 'n', 1, '°C'],
    ['tu.qHeat', 'Нагрузка отопления по ТУ', 'n', 1, 'кВт'],
    ['tu.qGvs', 'Нагрузка ГВС по ТУ', 'n', 0, 'кВт'],
    [
      'tu.reqHeat',
      'Схема присоединения отопления',
      'sel',
      0,
      '',
      [
        ['independent', 'Независимая'],
        ['dependent', 'Зависимая'],
        ['', 'Не задана'],
      ],
    ],
  ],
  null,
  [
    [
      'gvs.on',
      'ГВС готовится в этом ИТП',
      'sel',
      1,
      '',
      [
        [true, 'Да'],
        [false, 'Нет — только отопление и вентиляция'],
      ],
    ],
    ['gvs.qmax', 'Нагрузка ГВС максимальная', 'n', 1, 'кВт'],
    ['gvs.qavg', 'Нагрузка ГВС средняя', 'n', 1, 'кВт'],
    ['gvs.circ', 'Теплопотери циркуляции', 'n', 0, 'кВт'],
    ['gvs.hreq', 'Требуемый напор ГВС', 'n', 1, 'м'],
    ['gvs.hcw', 'Гарантированный напор ХВС', 'n', 1, 'м'],
    [
      'gvs.zones',
      'Зоны ГВС',
      'sel',
      1,
      '',
      [
        [1, 'Одна зона'],
        [2, 'Две зоны — данные 2-й зоны на шаге «ГВС и ХВС»'],
      ],
    ],
  ],
];
/** Поля шага мастера: без ГВС вопросов о ней нет, а нагрузка ГВС по ТУ — не обязательна: о ней узнаём последним шагом. */
const wzFields = (i, d) => (i === 3 && !d.gvs.on ? WZ_F[i].slice(0, 1) : WZ_F[i]);
const WZ_C = [
  ['name', 'Наименование', 't'],
  ['type', 'Тип', 'sel', Object.keys(MAP.type)],
  ['q', 'Q, кВт', 'n', 'кВт'],
  ['t1', 't1, °C', 'n', '°C'],
  ['t2', 't2, °C', 'n', '°C'],
  ['dp', 'Δp сист., кПа', 'n', 'кПа'],
  ['h', 'Отметка, м', 'n', 'м'],
  ['v', 'Объём, л', 'n', 'л'],
];
function wizard(d) {
  WZ = {i: 0, d: d || blankProject(), err: {}};
  wzDraw();
}
function wzInput([path, , kind, , unit, list], d) {
  const v = getPath(path, d);
  if (kind === 'sel')
    return `<select data-w="${path}">${list
      .map(o => {
        const [x, l] = Array.isArray(o) ? o : [o, o];
        return `<option value="${esc(x)}"${String(x) === String(v ?? '') ? ' selected' : ''}>${esc(l)}</option>`;
      })
      .join('')}</select>`;
  if (kind === 'n')
    return `<input inputmode="decimal" data-w="${path}" data-u="${esc(unit)}" value="${esc(plain(v, 4))}"><span class="u">${esc(unit)}</span>`;
  return `<input class="t" data-w="${path}" value="${esc(v ?? '')}">`;
}
function wzDraw() {
  const w = WZ,
    d = w.d,
    i = w.i,
    er = w.err;
  const bar = WZ_T.map(
    (t, k) => `<span class="wzs${k === i ? ' on' : k < i ? ' done' : ''}"><i>${k < i ? '✓' : k + 1}</i>${t}</span>`,
  ).join('');
  let body;
  if (i === 2) {
    body = `<div class="tw"><table class="itab wzc"><thead><tr>${WZ_C.map(c => `<th>${c[1]}</th>`).join('')}<th></th></tr></thead><tbody>${d.circuits
      .map(
        (c, k) =>
          `<tr>${WZ_C.map(([key, , kind, a]) => {
            const e = er[`circuits.${k}.${key}`];
            return `<td>${
              kind === 'sel'
                ? `<select class="inp" data-wc="${k}.${key}">${opts(a, c[key])}</select>`
                : `<input class="inp${kind === 'n' ? ' r' : ''}${e ? ' inv' : ''}" data-wc="${k}.${key}"${kind === 'n' ? ` data-u="${a}" inputmode="decimal"` : ''} value="${esc(kind === 'n' ? plain(c[key], 3) : (c[key] ?? ''))}" title="${esc(e || '')}" aria-label="${esc(c.id)} ${key}">`
            }</td>`;
          }).join('')}<td><button class="link" data-wcd="${k}"${d.circuits.length < 2 ? ' disabled' : ''}>Удалить</button></td></tr>`,
      )
      .join('')}</tbody></table></div>
    <button class="btn sm" id="wzAdd"${d.circuits.length >= 6 ? ' disabled' : ''} style="margin-top:8px">Добавить контур</button>
    ${Object.entries(er)
      .map(([p, m]) => {
        const x = /^circuits\.(\d+)\.(\w+)/.exec(p);
        return `<div class="fi e" style="margin-top:6px">${x ? `${esc(d.circuits[+x[1]]?.id)}, ${esc(WZ_C.find(c => c[0] === x[2])?.[1] || x[2])}: ` : ''}${esc(m)}</div>`;
      })
      .join('')}
    <p class="sub">Остальное у контура (схема присоединения, резервирование ТО и насосов, Pдоп) — на шаге «Контуры». Трубопроводы — Т1n/Т2n по номеру контура.</p>`;
  } else {
    body = wzFields(i, d)
      .map(f => {
        const hp = HINTS[f[0].replace(/\.\d$/, '')],
          e = er[f[0]];
        return `<div class="f${e ? ' has-e' : ''}"><label>${esc(f[1])}${f[3] ? '<b class="req">*</b>' : ''}${hp ? `<small>${esc(hp)}</small>` : ''}</label><div class="vin">${wzInput(f, d)}</div><span></span>${e ? `<div class="fi e">${esc(e)}</div>` : ''}</div>`;
      })
      .join('');
  }
  const b = modal(
    `<div class="mh"><h2>Новый проект · мастер</h2><button class="x" data-wzx aria-label="Закрыть">×</button></div>
    <div class="wzbar">${bar}</div>
    <div class="mb">${i === 1 ? '<div class="banner n"><span>ТУ в PDF? Значения подставятся с номером страницы для сверки. Файл можно перетащить в окно.</span><button class="btn sm" id="wzPdf">ТУ из PDF…</button></div>' : ''}<div class="cb wzb">${body}</div></div>
    <div class="mf"><span class="sub"><b class="req">*</b> — обязательные; остальное можно заполнить потом.</span><span style="flex:1"></span>
    ${i ? '<button class="btn" id="wzB">Назад</button>' : '<button class="btn" data-wzx>Отмена</button>'}<button class="btn pri" id="wzN">${i === 3 ? 'Создать проект' : 'Дальше'}</button></div>`,
    true,
  );
  b.querySelectorAll('[data-wzx]').forEach(x => {
    x.onclick = () => {
      WZ = null;
      closeModal();
    };
  });
  const q = s => b.querySelector(s);
  if (q('#wzB'))
    q('#wzB').onclick = () => {
      wzRead();
      w.i--;
      w.err = {};
      wzDraw();
    };
  q('#wzN').onclick = () => {
    const a = wzRead(),
      c = wzCheck();
    if (a && c) {
      if (i === 3) wzFinish();
      else {
        w.i++;
        w.err = {};
        wzDraw();
      }
    } else wzDraw();
  };
  if (q('#wzPdf'))
    q('#wzPdf').onclick = () => {
      wzRead();
      tuFromPdf(null, d, () => wzDraw());
    };
  if (q('#wzAdd'))
    q('#wzAdd').onclick = () => {
      wzRead();
      const ids = new Set(d.circuits.map(c => c.id));
      let k = 1;
      while (ids.has('C' + k)) k++;
      d.circuits.push({
        id: 'C' + k,
        type: 'Отопление',
        name: '',
        pipes: `Т1${k}/Т2${k}`,
        q: null,
        t1: 80,
        t2: 60,
        conn: 'авто',
        dp: null,
        h: null,
        v: null,
        pa: null,
        hx: '1×100 %',
        pump: '1 раб. + 1 рез.',
      });
      w.err = {};
      wzDraw();
    };
  b.querySelectorAll('[data-wcd]').forEach(x => {
    x.onclick = () => {
      wzRead();
      d.circuits.splice(+x.dataset.wcd, 1);
      w.err = {};
      wzDraw();
    };
  });
  const on = q('[data-w="gvs.on"]');
  if (on)
    on.onchange = () => {
      wzRead();
      w.err = {};
      wzDraw();
    };
  b.onkeydown = e => {
    if (e.key === 'Enter' && e.target.matches('input')) {
      e.preventDefault();
      q('#wzN').click();
    }
  };
  (b.querySelector('.has-e input, input.inv') || b.querySelector('.mb input, .mb select'))?.focus();
}
function wzRead() {
  const d = WZ.d,
    er = (WZ.err = {}),
    m = $('#modal');
  const num1 = (el, set, key) => {
    const s = el.value.trim();
    if (!s) {
      set(null);
      return;
    }
    const v = parseQty(s, el.dataset.u);
    if (v === null) er[key] = `Не понял «${s}»: число, выражение или число с единицей`;
    else set(v);
  };
  m.querySelectorAll('[data-w]').forEach(el => {
    const p = el.dataset.w;
    if (el.tagName === 'SELECT') setPathOn(d, p, p === 'gvs.zones' ? +el.value : p === 'gvs.on' ? el.value === 'true' : el.value);
    else if (el.dataset.u !== undefined) num1(el, v => setPathOn(d, p, v), p);
    else setPathOn(d, p, el.value.trim());
  });
  m.querySelectorAll('[data-wc]').forEach(el => {
    const [k, key] = el.dataset.wc.split('.'),
      c = d.circuits[+k];
    if (el.dataset.u !== undefined)
      num1(
        el,
        v => {
          c[key] = v;
        },
        `circuits.${k}.${key}`,
      );
    else c[key] = el.value.trim();
  });
  return !Object.keys(er).length;
}
function wzCheck() {
  const d = WZ.d,
    er = WZ.err,
    i = WZ.i;
  const need = p => {
    if (!er[p] && !filled(getPath(p, d))) er[p] = 'Обязательное поле';
  };
  if (i === 2) {
    d.circuits.forEach((c, k) => {
      for (const key of ['name', 'q', 't1', 't2', 'dp', 'h', 'v']) need(`circuits.${k}.${key}`);
      if (Number.isFinite(c.q) && c.q <= 0) er[`circuits.${k}.q`] = 'нагрузка больше нуля';
      if (Number.isFinite(c.t1) && Number.isFinite(c.t2) && c.t1 <= c.t2) er[`circuits.${k}.t2`] = 'температура обратной ниже подачи';
    });
  } else for (const f of wzFields(i, d)) if (f[3]) need(f[0]);
  const t = d.tu;
  if (i === 1) {
    if (t.p1[0] > 2.5) er['tu.p1.0'] = 'Больше 2,5 МПа — проверьте единицы: можно писать «7 кгс/см²»';
    if (t.p1[0] && t.p2[0] && t.p1[0] <= t.p2[0]) er['tu.p2.0'] = 'P2 должно быть меньше P1';
    if (t.tau1 && t.tau2 && t.tau1 <= t.tau2) er['tu.tau2'] = 'τ2 должна быть ниже τ1';
  }
  if (i === 3 && d.gvs.on && d.gvs.qavg > d.gvs.qmax) er['gvs.qavg'] = 'Средняя нагрузка больше максимальной';
  return !Object.keys(er).length;
}
function wzFinish() {
  const d = WZ.d,
    t = d.tu;
  WZ = null;
  closeModal();
  t.p1 = [t.p1[0], t.p1[1] ?? t.p1[0], t.p1[2] ?? t.p1[0]];
  t.p2 = [t.p2[0], t.p2[1] ?? t.p2[0], t.p2[2] ?? t.p2[0]];
  if (t.sumP1 === null) t.sumP1 = t.p1[0];
  if (t.sumP2 === null) t.sumP2 = t.p2[0];
  if (t.sumTau1 === null) t.sumTau1 = t.brk;
  startProject(d, true, 'home');
  toast('Проект создан. Под пустыми полями — откуда взять значения; летние давления приняты равными расчётным', 6000);
}
async function saveTemplate() {
  const b = modal(`<div class="mh"><h2>Сохранить как шаблон</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">Шаблон мастерской: контуры, ГВС, ТУ, настройки расчёта, подписи. В новом проекте по шаблону шифр, объект, адрес и номер ТУ пустые, журнал и замечания не переносятся.</p>
    <label class="pf2"><span>Название</span><input class="inp" id="tpN" value="${esc(D().project.name || '')}"></label>
    <label class="pf2" style="margin-top:8px"><span>Примечание</span><input class="inp" id="tpD" placeholder="например: жилой дом, 2 контура, ГВС двухступенчатая"></label>
    <label class="chkl"><input type="checkbox" id="tpE" checked> С подобранным оборудованием</label></div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="tpOk">Сохранить</button></div>`);
  const n = b.querySelector('#tpN');
  n.focus();
  n.select();
  b.querySelector('#tpOk').onclick = async () => {
    const name = n.value.trim();
    if (!name) {
      n.focus();
      return;
    }
    const data = versionData();
    if (!b.querySelector('#tpE').checked) data.equipment = {};
    try {
      await call('template_save', {name, project: data, note: b.querySelector('#tpD').value.trim()});
      closeModal();
      toast(`Шаблон «${name}» сохранён — «Новый проект…»`);
    } catch (e) {
      toast('Шаблон не сохранён: ' + e.message, 6000);
    }
  };
}

/* ---------- каталог оборудования мастерской ---------- */
const CAT_KIND = {
  pump: 'Насос',
  valve: 'Клапан регулирующий',
  rdd: 'Регулятор перепада',
  hx: 'Теплообменник',
  tank: 'Бак',
  upd: 'Установка давления',
  safety: 'Клапан предохранительный',
  meter: 'Учёт',
  auto: 'Автоматика',
  generic: 'Прочее',
};
const CAT_COL = [
  ['MARKA', 'Марка', 170],
  ['ZAVOD', 'Изготовитель', 120],
  ['G', 'Q, м³/ч', 62],
  ['H', 'H, м', 56],
  ['N', 'N, кВт', 56],
  ['KVS', 'Kvs', 56],
  ['DN', 'DN', 50],
  ['DP_SET', 'Уставка, кПа', 66],
  ['F', 'F, м²', 56],
  ['V', 'V, л', 56],
  ['PSET', 'Pнастр, МПа', 66],
  ['MASSA', 'Масса, кг', 62],
  ['QH', 'Q:H насоса', 130],
  ['Z', 'z клапана', 56],
  ['GAB', 'L×B×H, мм', 110],
  ['PRIM', 'Примечание', 150],
];
async function openCatalog() {
  try {
    const r = await call('catalog_get');
    catDraw({items: r.items, path: r.path, kind: ''});
  } catch (e) {
    toast(e.message, 6000);
  }
}
function catDraw(st) {
  const L = st.items,
    rows = L.map((x, i) => [x, i]).filter(([x]) => !st.kind || x.kind === st.kind);
  const b = modal(
    `<div class="mh"><h2>Каталог оборудования мастерской</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 6px">Принятые в мастерской марки. На шаге «Подбор» каталог предлагает подходящие позиции с проверкой по расчёту. Файл: ${esc(st.path)}</p>
    <div class="bar"><div class="chips"><button class="chip${st.kind ? '' : ' on'}" data-catk="">Все · ${L.length}</button>${Object.entries(
      CAT_KIND,
    )
      .filter(([k]) => L.some(x => x.kind === k))
      .map(
        ([k, l]) =>
          `<button class="chip${st.kind === k ? ' on' : ''}" data-catk="${k}">${l} · ${L.filter(x => x.kind === k).length}</button>`,
      )
      .join('')}</div>
    <span style="flex:1"></span><select class="inp" id="catK" style="width:auto">${Object.entries(CAT_KIND)
      .map(([k, l]) => `<option value="${k}"${(st.kind || 'pump') === k ? ' selected' : ''}>${l}</option>`)
      .join('')}</select><button class="btn sm" id="catAdd">Добавить</button></div>
    <div class="mb"><div class="tw"><table class="itab catt"><thead><tr><th>Тип</th>${CAT_COL.map(c => `<th>${c[1]}</th>`).join('')}<th></th></tr></thead><tbody>
    ${
      rows
        .map(
          ([x, i]) => `<tr><td><select class="inp" data-ck="${i}.kind">${Object.entries(CAT_KIND)
            .map(([k, l]) => `<option value="${k}"${x.kind === k ? ' selected' : ''}>${l}</option>`)
            .join('')}</select></td>
      ${CAT_COL.map(([k, l, w]) => `<td><input class="inp" style="width:${w}px" data-ck="${i}.${k}" value="${esc(x[k] || '')}" aria-label="${esc(l)}"></td>`).join('')}<td><button class="link" data-cdel="${i}" title="Удалить строку">×</button></td></tr>`,
        )
        .join('') ||
      `<tr><td colspan="${CAT_COL.length + 2}" class="muted">Позиций нет. «Добавить» или «В каталог» в строке шага «Подбор».</td></tr>`
    }</tbody></table></div></div>
    <div class="mf"><span class="sub">${L.length} поз. Числа — как в подборе: «6,3», «DN 25», «6 бар».</span><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="catSave">Сохранить каталог</button></div>`,
    true,
  );
  const sync = () =>
    b.querySelectorAll('[data-ck]').forEach(el => {
      const [i, k] = el.dataset.ck.split('.'),
        v = el.value.trim();
      if (v) L[+i][k] = v;
      else delete L[+i][k];
    });
  b.querySelectorAll('[data-catk]').forEach(x => {
    x.onclick = () => {
      sync();
      st.kind = x.dataset.catk;
      catDraw(st);
    };
  });
  b.querySelectorAll('[data-cdel]').forEach(x => {
    x.onclick = () => {
      sync();
      L.splice(+x.dataset.cdel, 1);
      catDraw(st);
    };
  });
  b.querySelector('#catAdd').onclick = () => {
    sync();
    const kind = b.querySelector('#catK').value;
    L.push({kind});
    if (st.kind && st.kind !== kind) st.kind = kind;
    catDraw(st);
    $('#modal')
      .querySelector(`[data-ck="${L.length - 1}.MARKA"]`)
      ?.focus();
  };
  b.querySelector('#catSave').onclick = async () => {
    sync();
    const items = L.filter(x => Object.keys(x).some(k => k !== 'kind' && k !== 'id' && x[k]));
    try {
      const r = await call('catalog_put', {items});
      closeModal();
      S.catM = null;
      toast(`Каталог сохранён: ${r.items.length} поз.`);
      if (S.step === 'pick') renderPage();
    } catch (e) {
      toast('Каталог не сохранён: ' + e.message, 7000);
    }
  };
}
const CAT_LV = {ok: ['подходит', 'p-ok'], warn: ['проверить', 'p-pre'], bad: ['не подходит', 'p-none']};
function catBlock(r) {
  const k0 = r.keys[0],
    m = S.catM;
  if (!m || m.key !== k0 || m.at !== S.gen.at) {
    loadCat(r);
    return '<div class="catb sub">Каталог мастерской: подбираю…</div>';
  }
  if (m.err) return `<div class="catb sub">Каталог мастерской: ${esc(m.err)}</div>`;
  const it = m.res.items;
  return `<div class="catb"><div class="cath"><b>Из каталога мастерской</b><span class="sub">${m.res.total ? `позиций этого типа ${m.res.total} · сначала подходящие и ближайшие к расчёту` : 'позиций этого типа нет'}</span><span style="flex:1"></span>
    ${approved() ? '' : '<button class="btn sm" data-catadd title="Записать марку и параметры этой позиции в каталог мастерской">В каталог</button>'}<button class="btn sm" data-catopen>Каталог…</button></div>
    ${it
      .slice(0, 4)
      .map((x, i) => {
        const lv = CAT_LV[x.level] || CAT_LV.warn;
        const main = ['G', 'H', 'KVS', 'DN', 'F', 'V', 'PSET', 'DP_SET', 'N']
          .filter(k => x.fields[k])
          .map(k => `${EQ_NAME[k] || k} ${x.fields[k]}`)
          .join(' · ');
        return `<div class="cati"><span class="pill ${lv[1]}">${lv[0]}</span><div><b>${esc(x.fields.MARKA || '—')}</b> <span class="sub">${esc([x.fields.ZAVOD, main].filter(Boolean).join(' · '))}</span>${x.checks.length ? `<div class="sub">${esc(x.checks.join('; '))}</div>` : ''}</div>
        <button class="btn sm" data-catpick="${i}"${approved() ? ' disabled' : ''}>Выбрать</button></div>`;
      })
      .join('')}</div>`;
}
function loadCat(r) {
  const key = r.keys[0],
    at = S.gen.at,
    tag = `${key}|${at}`;
  if (loadCat.tag === tag) return;
  loadCat.tag = tag;
  call('catalog_match', {model: toModel(), keys: r.keys})
    .then(
      res => ({key, at, res}),
      e => ({key, at, err: e.message}),
    )
    .then(m => {
      if (loadCat.tag === tag) loadCat.tag = '';
      S.catM = m;
      if (S.step === 'pick' && rowByKey(key)?.keys.includes(S.pickOpen)) renderPage();
    });
}

/* ---------- контуры: копия ---------- */
function copyCircuit(i) {
  const L = D().circuits;
  if (L.length >= 6) return;
  const ids = new Set(L.map(c => c.id));
  let k = 1;
  while (ids.has('C' + k)) k++;
  const c = {...structuredClone(L[i]), id: 'C' + k, name: `${L[i].name} (копия)`, pipes: `Т1${k}/Т2${k}`};
  L.splice(i + 1, 0, c);
  S.circuit = c.id;
  touch(true, `Копия контура ${L[i].id} → ${c.id}`);
}
