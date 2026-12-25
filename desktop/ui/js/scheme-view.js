/* Подсказки, правка в карточке, слои, линии, положение схемы. */
'use strict';
/* ---------- подсказки «откуда взять» под пустыми полями ---------- */
const HINTS = {
  'project.code': 'договор или задание на проектирование',
  'project.name': 'задание на проектирование',
  'project.addr': 'строительный адрес — ГПЗУ или задание',
  'project.tuNo': 'первая страница ТУ; «ТУ из PDF…» заполнит сам',
  'project.tso': 'организация, выдавшая ТУ',
  'tu.p1': 'ТУ: «давление в подающем трубопроводе в точке подключения»',
  'tu.p2': 'ТУ: «давление в обратном трубопроводе в точке подключения»',
  'tu.pst': 'ТУ: статическое давление (напор при остановке сети)',
  'tu.sumP1': 'ТУ: давления в летний (межотопительный) период',
  'tu.tau1': 'ТУ: «температурный график» — например 130/70',
  'tu.cut': 'ТУ: срезка графика и температура в точке излома',
  'tu.sumTau1': 'ТУ: температура подачи летом',
  'tu.qHeat': 'ТУ: «разрешённая тепловая нагрузка»; Гкал/ч переводятся сами',
  'tu.meter': 'ТУ: раздел «требования к узлу учёта»',
  'uute.contract': 'договор с ТСО',
  'uute.boundary': 'акт разграничения балансовой принадлежности',
  'gvs.qmax': 'раздел ВК: максимальный часовой расход теплоты на ГВС',
  'gvs.qavg': 'раздел ВК: средний часовой расход теплоты на ГВС',
  'gvs.circ': 'раздел ВК: теплопотери циркуляционных трубопроводов',
  'gvs.dpCirc': 'раздел ВК: потери давления в циркуляционном кольце',
  'gvs.z2.dpCirc': 'раздел ВК, вторая зона: потери в циркуляционном кольце',
  'gvs.hreq': 'раздел ВК: требуемый напор на выходе из ИТП',
  'gvs.hcw': 'ТУ водоканала: гарантированный напор в точке подключения',
  'gvs.z2.qmax': 'раздел ВК, вторая зона',
  'gvs.z2.hreq': 'раздел ВК, вторая зона: требуемый напор',
  'sheet.dev': 'фамилия для основной надписи',
};
const getPath = (path, o = D()) => path.split('.').reduce((a, k) => a?.[k], o);
function setPathOn(o, path, val) {
  const ks = path.split('.');
  for (const k of ks.slice(0, -1)) o = o[k];
  o[ks.at(-1)] = val;
}
function saveUi() {
  try {
    localStorage.setItem('itp-ui', JSON.stringify(UI));
  } catch {
    /* настройка на сеанс */
  }
}

/* ---------- цвет трубопровода в таблицах — как на схеме ---------- */
const pipeColor = code => S.gen.pick?.pipes.find(p => p.code === code)?.color;
const pipeSw = s =>
  String(s || '')
    .split('/')
    .map(x => x.trim())
    .filter(Boolean)
    .map(c => {
      const col = pipeColor(c);
      return col ? `<i class="sw" style="background:${esc(col)}" title="${esc(c)} — цвет на схеме"></i>` : '';
    })
    .join('');

/* ---------- быстрая правка подбора в карточке элемента ---------- */
function quickEdit(spec) {
  if (!spec?.fields?.length || approved()) return '';
  return `<div class="kg">Подбор<span class="kgs">Enter — сохранить и к следующей позиции без подбора</span></div><div class="qe">${spec.fields
    .map(
      f =>
        `<label><span>${esc(f.label)}</span><span class="vin"><input class="${f.code in EQ_DEC ? '' : 't'}" data-qe="${f.code}" value="${esc(f.value)}" placeholder="${esc(f.calc ? 'расчёт ' + f.calc : '')}"><span class="u">${esc(f.unit)}</span></span></label>`,
    )
    .join('')}</div>`;
}
function bindQuickEdit(el, spec) {
  el.querySelectorAll('[data-qe]').forEach(inp => {
    inp.onfocus = () => {
      inp._orig = inp.value;
    };
    inp.onchange = () => {
      const v = eqValue(inp.dataset.qe, inp.value);
      if (v === null) {
        bad(inp);
        return;
      }
      setEquipment(spec.keys, inp.dataset.qe, v);
      touch(S.step === 'pick', `Подбор поз. ${spec.pos}`);
    };
    inp.onkeydown = e => {
      if (e.key === 'Escape') {
        inp.value = inp._orig ?? inp.value;
        e.stopPropagation();
        inp.blur();
        return;
      }
      if (e.key !== 'Enter') return;
      e.preventDefault();
      inp.blur();
      nextUnpicked(spec.pos);
    };
  });
}
function nextUnpicked(pos) {
  const sp = S.gen.spec,
    i = sp.findIndex(r => String(r.pos) === String(pos));
  for (let k = 1; k < sp.length; k++) {
    const r = sp[(i + k) % sp.length];
    if (r.status === 'ok' || !r.fields?.length) continue;
    selectPos(r.pos);
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        const f = $('#card [data-qe]');
        f?.focus();
        f?.select();
      }),
    );
    return;
  }
  toast('Других позиций без подбора нет');
}
/** После пересборки — мигнуть строками и карточкой, у которых поменялись значения. */
function flashChanged() {
  const keys = S.chg;
  S.chg = null;
  if (!keys?.length || !S.gen.pick) return;
  const pos = new Set(S.gen.pick.elements.filter(e => e.pos && keys.includes(e.key)).map(e => e.pos));
  const blink = n => {
    n.classList.remove('flash');
    void n.offsetWidth;
    n.classList.add('flash');
  };
  for (const p of pos)
    $('#page')
      .querySelectorAll(`tr[data-pos="${CSS.escape(p)}"]`)
      .forEach(blink);
  if (view._sel?.key && keys.includes(view._sel.key)) blink($('#card'));
}

/* ---------- слои схемы: только просмотр, DXF не меняется ---------- */
const LAYERS = [
  ['kip', 'КИП'],
  ['auto', 'Автоматика и сигналы'],
  ['leaders', 'Выноски'],
  ['dn', 'Подписи DN'],
];
function drawLayers() {
  $('#layList').innerHTML =
    '<div class="sub lyn">Слои</div>' +
    LAYERS.map(
      ([k, l]) => `<label class="lyr"><input type="checkbox" data-lay="${k}"${S.hidden.includes(k) ? '' : ' checked'}> ${l}</label>`,
    ).join('') +
    '<div class="sub lyn">Слои — только просмотр: в DXF и на печати всё на месте.</div>';
  const b = $('#bLay');
  b.classList.toggle('on', S.hidden.length > 0);
  b.title = `Вид схемы: линии автоматики, пересечения труб, слои${S.hidden.length ? `. Скрыто слоёв: ${S.hidden.length}` : ''}`;
}
function toggleLayer(k) {
  setLayers(S.hidden.includes(k) ? S.hidden.filter(x => x !== k) : [...S.hidden, k]);
}
async function setLayers(list) {
  S.hidden = list;
  UI.hidden = list;
  saveUi();
  drawLayers();
  if (genBusy || genTimer || S.docStale || S.gen.state !== 'ok') {
    scheduleGen(0);
    return;
  }
  setPaneState('busy');
  try {
    const r = await call('render', {hidden: list});
    S.gen.svg = r.svg;
    S.gen.at = Date.now();
    S.gen.svgKey = '';
  } catch (e) {
    toast('Схема не перерисована: ' + e.message, 5000);
  }
  drawPane();
}
$('#bLay').onclick = e => {
  e.stopPropagation();
  drawLineStyles();
  const m = $('#layMenu'),
    r = m.getBoundingClientRect(),
    z = m.offsetHeight ? r.height / m.offsetHeight : 1,
    down = innerHeight - r.bottom,
    up = down < 420 && r.top > down;
  m.classList.toggle('up', up);
  m.querySelector('.menu-list').style.maxHeight = (up ? r.top : down) / z - 16 + 'px'; // меню не выходит за окно: панель схемы бывает низкой
  m.classList.toggle('open');
};
$('#layList').onchange = e => {
  const k = e.target.dataset.lay;
  if (k) toggleLayer(k);
};
document.addEventListener('click', e => {
  if (!e.target.closest('#layMenu')) $('#layMenu').classList.remove('open');
});

/* ---------- оформление линий: меняет чертёж, а не только просмотр ---------- */
function drawLineStyles() {
  const off = approved() ? ' disabled' : '';
  $('#styList').innerHTML =
    Object.entries(LINE_STYLES)
      .map(
        ([k, [t, vs]]) =>
          `<div class="sub lyn">${t}</div>` +
          Object.entries(vs)
            .map(
              ([v, l]) =>
                `<label class="lyr"><input type="radio" name="sty-${k}" value="${v}"${lineStyle(k) === v ? ' checked' : ''}${off}> ${l}</label>`,
            )
            .join(''),
      )
      .join('') + `<div class="sub lyn">${off ? 'Версия утверждена, правка закрыта.' : 'Попадает в DXF и на печать.'}</div>`;
}
$('#styList').onchange = e => {
  D().sheet[e.target.name.slice(4)] = e.target.value;
  touch(true);
};

/* ---------- схема справа или снизу, граница перетаскивается; запоминается для шага ---------- */
function orient(st = S.step) {
  return UI.split?.[st]?.o || (innerWidth >= 1680 ? 'right' : 'bottom');
}
function applySplit(mode) {
  const m = $('main.data'),
    sz = UI.split?.[S.step]?.p,
    right = orient() === 'right';
  Object.assign(m.style, {width: '', height: '', maxHeight: '', flex: ''});
  $('#spl').hidden = mode !== 'split';
  $('#bOri').title = right ? 'Поставить схему под данными' : 'Поставить схему справа от данных';
  $('#bOri').setAttribute('aria-label', $('#bOri').title);
  if (mode !== 'split') return;
  if (right) m.style.width = ((sz || 0.46) * 100).toFixed(1) + '%';
  else if (sz) Object.assign(m.style, {height: (sz * 100).toFixed(1) + '%', maxHeight: 'none', flex: 'none'});
}
function toggleOrient() {
  UI.split = {...UI.split, [S.step]: {o: orient() === 'right' ? 'bottom' : 'right'}};
  S.zoom = 1;
  S.modOn = null;
  S.spot = false;
  setUi({});
}
$('#bOri').onclick = toggleOrient;
(() => {
  const h = $('#spl');
  h.onpointerdown = e => {
    const w = $('#work').getBoundingClientRect(),
      right = orient() === 'right',
      m = $('main.data');
    h.setPointerCapture(e.pointerId);
    h.classList.add('on');
    h.onpointermove = ev => {
      const p = Math.min(0.8, Math.max(0.2, right ? (ev.clientX - w.left) / w.width : (ev.clientY - w.top) / w.height));
      h._p = p;
      if (right) m.style.width = p * 100 + '%';
      else Object.assign(m.style, {height: p * 100 + '%', maxHeight: 'none', flex: 'none'});
    };
    h.onpointerup = () => {
      h.onpointermove = null;
      h.classList.remove('on');
      if (h._p) {
        UI.split = {...UI.split, [S.step]: {o: orient(), p: h._p}};
        h._p = 0;
        setUi({});
      }
    };
  };
  h.ondblclick = () => {
    UI.split = {...UI.split, [S.step]: {o: orient()}};
    setUi({});
  };
  let t;
  window.addEventListener('resize', () => {
    if (UI.split?.[S.step]?.o) return;
    clearTimeout(t);
    t = setTimeout(renderChrome, 150);
  });
})();
