/* Поиск Ctrl+K и окно поверх программы. */
'use strict';
/* ---------- палитра команд Ctrl+K ---------- */
const CFG_FIELDS = [
  ['v', 'Скорость воды для выбора DN, не более', 'м/с'],
  ['dpValve', 'Потери на регулирующем клапане, не менее', 'кПа'],
  ['auth', 'Авторитет клапана, не менее', ''],
  ['dpHx', 'Потери в теплообменнике по стороне', 'кПа', 'допуск для опросного листа'],
  ['dpItp', 'Потери в обвязке ИТП, пока нет длин труб', 'кПа', 'с длинами считаются по участкам — шаг «Гидравлика»'],
  ['k', 'Коэффициент теплопередачи для оценки F', 'Вт/(м²·К)'],
  ['z', 'Запас поверхности теплообмена', '%'],
  ['portV', 'Скорость в патрубках ТО при подборе по каталогу, не более', 'м/с', 'допущение, не предел изготовителя'],
  ['dmin', 'Недогрев на теплообменнике δmin', '°C'],
  ['pmarg', 'Запас напора насоса', '%'],
  ['cavZ', 'Коэффициент кавитации z до подбора клапана', '', 'допущение; паспортное значение — в подборе клапана'],
  ['metV', 'Расходомер: скорость при Gmax', 'м/с', 'допущение до паспорта прибора'],
  ['metD', 'Расходомер: Gmax / Gmin', '', 'допущение до паспорта прибора'],
  ['tGvsRet', 'Греющая вода после ТО ГВС в точке излома', '°C'],
  ['tol', 'Допуск сверки нагрузок с ТУ', '%'],
  ['fillH', 'Время заполнения систем подпиткой, не более 5', 'ч', 'СП 510.1325800, п. 8.3.7'],
  ['ke', 'Эквивалентная шероховатость труб', 'мм'],
  ['pipeRes', 'Запас труб и изоляции в спецификации', '%'],
  ['isoL', 'Теплопроводность изоляции λ', 'Вт/(м·К)', 'допущение до выбора марки'],
  ['isoK', 'Коэффициент района строительства K', '', 'СП 61.13330.2012, табл. 13: Дальний Восток — 0,96'],
];
function fieldIndex() {
  const out = [],
    tmp = document.createElement('div'),
    fi = S.fi;
  S.fi = {};
  for (const step of ['object', 'gvs', 'docs']) {
    tmp.innerHTML = step === 'docs' ? sheetCard() + uuteCard() : P[step]();
    tmp.querySelectorAll('.f').forEach(f => {
      const lab = f.querySelector('label')?.firstChild?.textContent?.trim(),
        inp = f.querySelector('[data-p],[data-s],[data-pp],[data-pq],[data-n],[data-b]');
      if (lab && inp)
        out.push({
          step,
          label: lab,
          sel: focusKey(inp),
          path: pathOf(inp.outerHTML),
          unit: f.querySelector('.u')?.textContent.trim() || '',
        });
    });
  }
  S.fi = fi;
  for (const [k, l] of CFG_FIELDS) out.push({step: 'calc', label: l, sel: `[data-p="cfg.${k}"]`, path: 'cfg.' + k});
  return out;
}
const STEP_NAME = Object.fromEntries(STEPS.filter(x => x[0] !== 'g'));
function focusField(f) {
  go(f.step);
  requestAnimationFrame(() => {
    const el = $('#page').querySelector(f.sel);
    if (!el) return;
    el.scrollIntoView({block: 'center', behavior: 'smooth'});
    el.focus({preventScroll: true});
    const row = el.closest('.f,td');
    row?.classList.add('flash');
    setTimeout(() => row?.classList.remove('flash'), 1600);
  });
}
function goPath(path) {
  const m = /^circuits\.(\d+)\.(\w+)/.exec(path);
  if (m) {
    S.circuit = D().circuits[+m[1]]?.id;
    circShow(m[2]);
    return focusField({step: 'circuits', sel: `[data-c="${m[1]}.${m[2]}"]`});
  }
  const f = fieldIndex().find(x => x.path === path);
  if (f) focusField(f);
}
function selectPos(pos) {
  const els = S.gen.pick?.elements.filter(e => e.pos === String(pos)) || [];
  if (!els.length) return;
  if (S.mode === 'data' && !schemeWin) setMode('split');
  requestAnimationFrame(() => {
    view._sel = {type: 'el', key: els[0].key, rect: els[0].rect, e: els[0]};
    renderCard();
    overlays();
    SchemeView.focus(view, SchemeView.boxOf(els), () => S.zoom, setZoom);
  });
}
const ACTIONS = () => [
  ['Сохранить', 'Ctrl+S', () => saveProject(false)],
  ['Открыть проект…', 'Ctrl+O', openProject],
  ['Новый проект', 'Ctrl+N', newProject],
  [
    'Экспорт схемы и спецификации…',
    '',
    () => {
      go('docs');
      doExport();
    },
  ],
  [`Опросные листы (${S.gen.questionnaires || 0})…`, '', doQuestionnaires],
  ['Загрузить ответы производителей…', '', importAnswers],
  ['Схема в отдельном окне', 'Ctrl+Shift+W', openSchemeWindow],
  ['Журнал правок', 'Ctrl+H', openLog],
  ['Отменить', 'Ctrl+Z', undo],
  ['Повторить', 'Ctrl+Y', redo],
  [S.statusMap ? 'Скрыть статус подбора на схеме' : 'Показать статус подбора на схеме', '', toggleStatus],
  ['Сравнить варианты решения', '', () => go('scheme')],
  [UI.compact ? 'Обычная плотность' : 'Компактный режим', '', () => setUi({compact: !UI.compact})],
  ['Мастер нового проекта', '', FILE.wizard],
  ['ТУ из PDF…', '', () => tuFromPdf()],
  ['Сохранить как шаблон…', '', saveTemplate],
  ['Каталог оборудования мастерской…', '', openCatalog],
  ['Расчётная записка…', '', doReport],
  ['Чертежи в PDF…', '', doPdf],
  ['Режимная карта и инструкция по пуску…', '', doStartup],
  ['Протокол подбора теплообменников…', '', doHxProtocol],
  ['Протокол подбора насосов…', '', doPmpProtocol],
  ['Выпустить комплект…', '', doRelease],
  ['Вопросы смежникам…', '', openAsks],
  ['Принять рекомендованное оборудование…', '', openAccept],
  ['Что, если… — попробовать параметр', '', () => go('calc')],
  ['Главные числа под шапкой…', '', openNums],
  ['Документы изготовителей: паспорта, сертификаты', '', () => go('eqdocs')],
  ['Задания смежникам', '', () => go('docs')],
  ['Правка положения на схеме', '', toggleMove],
  ['Проверить обновление программы', '', () => updCheck(true)],
  ['Настройки', 'Ctrl+,', () => openSettings()],
  ['Темы и оформление', '', () => openSettings('Темы и оформление')],
  ['О программе', '', () => openSettings('О программе')],
  ['Выпуск: готовность и документы', '', () => go('docs')],
  [orient() === 'right' ? 'Схема снизу' : 'Схема справа', '', toggleOrient],
  ...LAYERS.map(([k, l]) => [`${S.hidden.includes(k) ? 'Показать' : 'Скрыть'} на схеме: ${l}`, '', () => toggleLayer(k)]),
];
function paletteItems() {
  const it = [];
  for (const [k, t] of STEPS) if (k !== 'g') it.push({kind: 'Шаг', title: t, run: () => go(k)});
  for (const [t, kb, run] of ACTIONS()) it.push({kind: 'Действие', title: t, sub: kb, run});
  for (const c of D().circuits)
    it.push({
      kind: 'Контур',
      title: `${c.id} · ${c.name}`,
      sub: `${c.q} кВт · ${c.t1}/${c.t2} °C`,
      run: () => {
        S.circuit = c.id;
        go('circuits');
        requestAnimationFrame(() => {
          overlays();
          focusModule(c.id);
        });
      },
    });
  if (S.gen.state === 'ok') {
    for (const r of S.gen.spec.filter(x => x.block))
      it.push({
        kind: `Поз. ${r.pos}`,
        title: r.name,
        sub: [r.marka, STATUS[r.status]?.[0]].filter(Boolean).join(' · '),
        run: () => selectPos(r.pos),
      });
    const tags = new Set();
    for (const e of S.gen.pick.elements)
      if (e.tag && !tags.has(e.tag)) {
        tags.add(e.tag);
        it.push({kind: 'Прибор', title: `${e.tag} · ${e.title}`, sub: e.kontur, run: () => selectPos(e.pos)});
      }
  }
  for (const x of SET_ALL) if (!x.about) it.push({kind: 'Настройка', title: x.n, sub: x.s, run: () => openSettings(x.s, x.n)});
  for (const f of fieldIndex())
    if (!f.path?.startsWith('cfg.') && !f.path?.startsWith('sheet.'))
      it.push({kind: 'Поле', title: f.label, sub: STEP_NAME[f.step], run: () => focusField(f)});
  return it;
}
const cmd = {items: [], shown: [], i: 0};
const normq = s =>
  s
    .toLowerCase()
    .replace(/ё/g, 'е')
    .replace(/[.,«»"()]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
function cmdFilter() {
  const q = normq($('#cmdIn').value),
    toks = q.split(' ').filter(Boolean);
  const scored = [];
  for (const x of cmd.items) {
    if (!toks.length) {
      if (x.kind === 'Шаг' || x.kind === 'Действие') scored.push([0, x]);
      continue;
    }
    const t = normq(x.title),
      h = normq(`${x.kind} ${x.title} ${x.sub || ''}`);
    if (!toks.every(k => h.includes(k))) continue;
    scored.push([
      (t.startsWith(q) ? 4 : 0) + (normq(x.kind).startsWith(q) ? 3 : 0) + toks.filter(k => h.includes(' ' + k) || h.startsWith(k)).length,
      x,
    ]);
  }
  cmd.shown = scored
    .sort((a, b) => b[0] - a[0])
    .slice(0, 40)
    .map(x => x[1]);
  cmd.i = 0;
  cmdDraw();
}
function cmdDraw() {
  $('#cmdList').innerHTML = cmd.shown.length
    ? cmd.shown
        .map(
          (x, i) =>
            `<div class="ci2${i === cmd.i ? ' on' : ''}" role="option" data-ci="${i}"><span class="ck">${esc(x.kind)}</span><span class="ct">${esc(x.title)}</span><span class="cs">${esc(x.sub || '')}</span></div>`,
        )
        .join('')
    : '<div class="cnone">Ничего не найдено</div>';
  $('#cmdList').querySelector('.on')?.scrollIntoView({block: 'nearest'});
}
function openCmd() {
  cmd.items = paletteItems();
  $('#cmdk').hidden = false;
  $('#cmdIn').value = '';
  cmdFilter();
  $('#cmdIn').focus();
}
const closeCmd = () => {
  $('#cmdk').hidden = true;
};
function runCmd(i) {
  const x = cmd.shown[i];
  closeCmd();
  x?.run();
}
$('#cmdIn').oninput = cmdFilter;
$('#cmdIn').onkeydown = e => {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    cmd.i = (cmd.i + (e.key === 'ArrowDown' ? 1 : -1) + cmd.shown.length) % Math.max(1, cmd.shown.length);
    cmdDraw();
  }
  if (e.key === 'Enter') {
    e.preventDefault();
    runCmd(cmd.i);
  }
  if (e.key === 'Escape') {
    e.stopPropagation();
    closeCmd();
  }
};
$('#cmdList').onclick = e => {
  const o = e.target.closest('[data-ci]');
  if (o) runCmd(+o.dataset.ci);
};
$('#cmdk').onclick = e => {
  if (e.target.id === 'cmdk') closeCmd();
};
$('#bCmd').onclick = openCmd;
$('#nav').addEventListener(
  'toggle',
  e => {
    const t = e.target.dataset?.stg;
    if (t) S.nav[t] = e.target.open;
  },
  true,
);

/* ---------- окно поверх программы ---------- */
function modal(html, wide = false) {
  const m = $('#modal'),
    b = m.querySelector('.mbox');
  b.className = 'mbox' + (wide ? ' wide' : '');
  b.innerHTML = html;
  m.hidden = false;
  b.onchange = b.onkeydown = b.oninput = b.onclick = null; // обработчики прежнего окна
  b.querySelectorAll('[data-mx]').forEach(x => {
    x.onclick = closeModal;
  });
  return b;
}
const closeModal = () => {
  $('#modal').hidden = true;
  $('#modal .mbox').innerHTML = '';
};
$('#modal').onclick = e => {
  if (e.target.id === 'modal') closeModal();
};
