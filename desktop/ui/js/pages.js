/* Страницы: объект, контуры, ГВС, расчёт, проверки, выпуск. */
'use strict';
/* ---------- страницы ---------- */
const P = {};
P.object = () => {
  const p = D().project,
    t = D().tu;
  return `${!p.code ? '<div class="banner n"><b>С чего начать</b><span>Технические условия на этой странице → «Контуры» → «ГВС и ХВС». Схема собирается сама после каждой правки; Ctrl+K — поиск по проекту.</span></div>' : ''}<div class="ph"><div><h1>Объект и технические условия</h1><p>Метка стоит только у значений не из ручного ввода: ${legend}</p></div>
  <button class="btn" data-tupdf${approved() ? ' disabled' : ''} title="Номер ТУ, давления, график, нагрузки — из текстового PDF; каждое значение со страницей и фрагментом для проверки. Можно перетащить файл в окно.">ТУ из PDF…</button>
  <div class="vin" style="width:auto"><span class="muted nw">Давление в</span><select class="inp" id="punit" style="width:auto">${opts(Object.keys(PK), punit)}</select></div>${askHead()}</div>
  <div class="grid2">
  <section class="card"><h2>Объект</h2><div class="cb">
  ${fld('Шифр', txt('project.code', p.code))}
  ${fld('Наименование', area('project.name', p.name))}
  ${fld('Адрес', area('project.addr', p.addr))}
  ${fld('Город', `<select data-s="project.city">${opts(CITIES, p.city)}</select>`, 'ref')}
  ${fld('Расчётная температура наружного воздуха', num('project.tout', p.tout, '°C'), 'ref', 'СП 131, по городу; можно уточнить')}
  ${fld('Стадия', `<select data-s="project.stage">${opts(['П', 'Р'], p.stage)}</select>`)}
  ${fld('ТСО', txt('project.tso', p.tso))}
  ${fld('Номер и дата ТУ', txt('project.tuNo', p.tuNo))}
  </div></section>
  <section class="card"><h2>Давления в точке подключения</h2><div class="cb">
  ${fld('Подающий трубопровод P1', p3('p1'), 'tu')}${fld('Обратный трубопровод P2', p3('p2'), 'tu')}
  ${fld('Располагаемый напор', calcOut(fmt((t.p1[0] - t.p2[0]) * 1000, 0), 'кПа'), 'calc', 'P1 − P2, расчётные')}
  ${fld('Статическое давление', `<input inputmode="decimal" data-pq="pst" value="${pv(t.pst)}"><span class="u">${esc(punit)}</span>`, 'tu')}
  ${fld(
    'Летний режим',
    cols([
      ['подающий P1', `<input inputmode="decimal" data-pq="sumP1" value="${pv(t.sumP1)}">`],
      ['обратный P2', `<input inputmode="decimal" data-pq="sumP2" value="${pv(t.sumP2)}">`],
    ]) + `<span class="u">${esc(punit)}</span>`,
    'tu',
  )}
  ${fld('Регулятор перепада давления на вводе', `<select data-b="tu.rdd"><option value="1"${t.rdd ? ' selected' : ''}>Есть (M03)</option><option value=""${t.rdd ? '' : ' selected'}>Нет</option></select>`)}
  ${t.rdd ? fld('Место регулятора', `<select data-s="tu.rddPlace"><option value="return"${t.rddPlace === 'supply' ? '' : ' selected'}>На обратном трубопроводе</option><option value="supply"${t.rddPlace === 'supply' ? ' selected' : ''}>На подающем трубопроводе</option></select>`, 'in', 'на подающем — ниже давление в системах с зависимым присоединением') : ''}
  </div></section>
  <section class="card"><h2>Температурный график сети</h2><div class="cb">
  ${fld('График при tн.р', pair('подача τ1', 'tu.tau1', t.tau1, 'обратка τ2', 'tu.tau2', t.tau2, '°C'), 'tu')}
  ${fld('Срезка и точка излома', pair('срезка', 'tu.cut', t.cut, 'излом', 'tu.brk', t.brk, '°C'), 'tu')}
  ${fld('Летом τ1', num('tu.sumTau1', t.sumTau1, '°C'), 'tu')}
  <p class="sub" style="margin:12px 0 6px">График таблицей ТСО — приоритетнее формулы, между точками линейная интерполяция</p>
  <div class="tw"><table><thead><tr><th class="r">tн, °C</th><th class="r">τ1, °C</th><th class="r">τ2, °C</th></tr></thead><tbody>
  ${t.table.map((r, i) => `<tr>${r.map((v, j) => `<td><input class="num" data-tb="${i}.${j}" value="${v}"></td>`).join('')}</tr>`).join('')}
  </tbody></table></div></div></section>
  <section class="card"><h2>Требования ТУ</h2><div class="cb">
  ${fld('Схема присоединения отопления', `<select data-s="tu.reqHeat"><option value="independent"${t.reqHeat === 'independent' ? ' selected' : ''}>Независимая</option><option value="dependent"${t.reqHeat === 'dependent' ? ' selected' : ''}>Зависимая</option><option value=""${!t.reqHeat ? ' selected' : ''}>Не задана</option></select>`, 'tu')}
  ${hasGvs() ? fld('Схема ГВС', `<select data-s="tu.reqGvs"><option value=""${!t.reqGvs ? ' selected' : ''}>Не задана</option><option value="M20"${t.reqGvs === 'M20' ? ' selected' : ''}>Одноступенчатая</option><option value="M21"${t.reqGvs === 'M21' ? ' selected' : ''}>Двухступенчатая смешанная</option></select>`, 'tu') : ''}
  ${fld('Нагрузка по ТУ', pair('отопление', 'tu.qHeat', t.qHeat, 'ГВС макс.', 'tu.qGvs', t.qGvs, 'кВт'), 'tu', 'для сверки с контурами')}
  </div></section></div>`;
};
const pair = (ta, pa, va, tb, pb, vb, u) =>
  `${cols([
    [ta, `<input inputmode="decimal" data-p="${pa}" value="${vv(va)}" aria-label="${esc(pa)}">`],
    [tb, `<input inputmode="decimal" data-p="${pb}" value="${vv(vb)}" aria-label="${esc(pb)}">`],
  ])}<span class="u">${u}</span>`;
const CITIES = ['Хабаровск', 'Владивосток', 'Комсомольск-на-Амуре', 'Благовещенск', 'Южно-Сахалинск'];
const sel2 = (i, k, list, v) => `<select class="ci" data-c="${i}.${k}">${opts(list, v)}</select>`;
/** Столбцы таблицы контуров по видам: Q видна всегда, остальное — без прокрутки вбок. */
const CIRC_VIEW = {load: 'Нагрузка и график', sys: 'Система', eq: 'Оборудование', all: 'Всё'};
const CIRC_COLS = {load: ['t1', 't2', 'pipes'], sys: ['dp', 'h', 'v', 'pa'], eq: ['conn', 'hx', 'pump']};
const circView = () => (CIRC_VIEW[UI.circ] ? UI.circ : 'load');
/** Поле контура — на экран: переключить вид, если его столбец сейчас скрыт. */
function circShow(col) {
  const v = Object.keys(CIRC_COLS).find(k => CIRC_COLS[k].includes(col));
  if (v && circView() !== 'all' && circView() !== v) UI.circ = v;
}
P.circuits = () => {
  const cf = D().cfg,
    v = circView(),
    on = k => v === 'all' || v === k;
  const cell = (i, k, val, w = '', more = '') =>
    `<input class="ci"${w ? ` style="width:${w}px"` : ''} data-c="${i}.${k}" value="${val}"${more}>`;
  const head = {
    load: '<th class="r bl">t1/t2, °C</th><th class="r">G, т/ч</th><th>Трубы</th>',
    sys: '<th class="r bl">Δp системы, кПа</th><th class="r">Отметка, м</th><th class="r">Объём, л</th><th class="r" title="Допустимое рабочее давление системы">Pдоп, МПа</th><th class="r">DN</th><th class="r">v, м/с</th>',
    eq: '<th class="bl">Присоединение</th><th>Теплообменники</th><th>Насосы</th>',
  };
  const span = 3 + [...(on('load') ? [3] : []), ...(on('sys') ? [6] : []), ...(on('eq') ? [3] : [])].reduce((a, b) => a + b, 0);
  const rows = D()
    .circuits.map((c, i) => {
      const part = {
        load: () => `<td class="r bl nw">${cell(i, 't1', vv(c.t1), 44)}/${cell(i, 't2', vv(c.t2), 44)}</td>
    <td class="r calcv" title="G = 3,6 · Q / (c · Δt) = 3,6 · ${c.q ?? '—'} / (4,19 · ${c.t1 - c.t2})">${calcV(`circuits.${c.id}.g`, 2)}</td>
    <td><div class="pcell">${pipeSw(c.pipes)}<input class="ci w" style="width:84px" data-c="${i}.pipes" value="${esc(c.pipes)}"></div></td>`,
        sys: () => `<td class="r bl">${cell(i, 'dp', plain(c.dp, 1))}</td>
    <td class="r">${cell(i, 'h', plain(c.h, 1))}</td>
    <td class="r">${cell(i, 'v', plain(c.v, 0))}</td>
    <td class="r">${cell(i, 'pa', c.pa == null ? '' : plain(c.pa, 2), 52, ' title="Допустимое рабочее давление системы: по нему — давление настройки предохранительного клапана и бак"')}</td>
    <td class="r" title="по скорости воды ≤ ${fmt(cf.v)} м/с">${calcV(`circuits.${c.id}.dn`, 0)}<span class="pre">предв.</span></td>
    <td class="r calcv" title="v = G / (ρ · π · DN² / 4)">${calcV(`circuits.${c.id}.v`, 2)}</td>`,
        eq: () => `<td class="bl">${sel2(i, 'conn', Object.keys(MAP.conn), c.conn)}</td>
    <td>${sel2(i, 'hx', Object.keys(MAP.hx), c.hx)}</td>
    <td>${sel2(i, 'pump', Object.keys(MAP.pump), c.pump)}</td>`,
      };
      const note = circNotes(c),
        cls = S.circuit === c.id ? 'on' : '';
      return `<tr class="${cls}" data-circ="${c.id}">
    <td class="cname"><textarea class="ci w" rows="1" data-line data-c="${i}.name" aria-label="Наименование, ${c.id}">${esc(c.name)}</textarea><div class="sub">${c.id} · ${sel2(i, 'type', Object.keys(MAP.type), c.type)}</div></td>
    <td class="r bl">${cell(i, 'q', plain(c.q, 1))}</td>
    ${Object.keys(part)
      .filter(on)
      .map(k => part[k]())
      .join('')}
    <td class="r"><button class="ib" data-cmore="${i}" aria-haspopup="menu" title="Порядок, копия, удаление" aria-label="Действия с контуром ${c.id}">⋯</button></td></tr>${note ? `<tr class="cnr ${cls}" data-circ="${c.id}"><td colspan="${span}">${note}</td></tr>` : ''}`;
    })
    .join('');
  return `<div class="ph"><div><h1>Контуры</h1><p>До 6 вторичных контуров. Щелчок по строке — схема приближается к модулю контура, остальное гаснет (Esc — весь лист). «⋯» — порядок на схеме, копия, удаление. Ctrl+V таблицы из Excel — вставка контуров.</p></div>
    ${askHead()}<button class="btn" id="addC"${D().circuits.length >= 6 || approved() ? ' disabled' : ''}>Добавить контур</button></div>
  <div class="seg cvs" role="group" aria-label="Столбцы таблицы">${Object.entries(CIRC_VIEW)
    .map(([k, t]) => `<button data-cview="${k}" class="${k === v ? 'on' : ''}" aria-pressed="${k === v}">${t}</button>`)
    .join('')}</div>
  <div class="card tw"><table class="ctab">
    <thead><tr><th>Контур</th><th class="r bl">Q, кВт</th>${Object.keys(head)
      .filter(on)
      .map(k => head[k])
      .join('')}<th></th></tr></thead>
    <tbody>${rows}</tbody></table></div>
  <div class="note">Оранжевым — расчётные значения (наведите — формула). ${on('sys') ? `DN предварительный, по скорости воды не более ${fmt(cf.v)} м/с (настройка на шаге «Расчёт»). Отметка — верх системы над ИТП: от неё статическое давление. Pдоп — допустимое давление системы (приборы, ТО): по нему давление настройки предохранительного клапана и объём бака.` : ''}</div>`;
};
function moveCircuit(i, dir) {
  const L = D().circuits,
    j = i + dir;
  if (j < 0 || j >= L.length) return;
  [L[i], L[j]] = [L[j], L[i]];
  touch(true, `Порядок контуров: ${L[j].id} ${dir < 0 ? 'выше' : 'ниже'}`);
}
function circMenu(i, btn) {
  const n = D().circuits.length,
    c = D().circuits[i],
    r = btn.getBoundingClientRect();
  popMenu(r.right, r.bottom + 4, `${c.id} · ${c.name}`, [
    ['Выше на схеме', () => moveCircuit(i, -1), !i || approved()],
    ['Ниже на схеме', () => moveCircuit(i, 1), i === n - 1 || approved()],
    ['Копировать', () => copyCircuit(i), n >= 6 || approved()],
    null,
    [
      'Удалить',
      () => {
        D().circuits.splice(i, 1);
        touch(true);
        toast(`Контур ${c.id} удалён. Вернуть — Ctrl+Z`, 5000);
      },
      approved(),
    ],
  ]);
}
/** Расчётное значение из параметров элемента схемы (модуль схемы): строка row элемента key. */
function elValue(key, row) {
  const e = S.gen.pick?.elements.find(x => x.key === key);
  for (const g of e?.calc?.groups || []) for (const r of g.rows) if (r.name === row) return r;
  return null;
}
const PUMPS = Object.keys(MAP.pump);
P.gvs = () => {
  const g = D().gvs,
    z = g.z2,
    two = g.zones === 2;
  const zsel = `<select data-n="gvs.zones"><option value="1"${two ? '' : ' selected'}>Одна зона</option><option value="2"${two ? ' selected' : ''}>Две зоны</option></select>`;
  const calcRow = (lbl, key, row, hint = '') => {
    const v = elValue(key, row);
    return fld(
      lbl,
      v
        ? `<span class="ev" style="margin-left:auto">${calcOut(esc(v.value.replace(/ [^ ]+$/, '')), esc(v.value.split(' ').at(-1)))}</span>`
        : '<span class="muted" style="margin-left:auto">—</span>',
      v ? v.src : 'none',
      hint || v?.formula || '',
    );
  };
  const has = `<select data-b="gvs.on" aria-label="Горячее водоснабжение в ИТП"><option value="1"${hasGvs() ? ' selected' : ''}>Есть</option><option value=""${hasGvs() ? '' : ' selected'}>Нет</option></select>`;
  if (!hasGvs())
    return `<div class="ph"><div><h1>ГВС и ХВС</h1><p>Готовит ли этот ИТП горячую воду.</p></div>
  <div class="vin" style="width:auto"><span class="muted nw">ГВС в ИТП</span>${has}</div></div>
  <div class="banner n"><b>Горячего водоснабжения нет</b><span>Схема, расчёт, спецификация, узел учёта и задания — только для отопления и вентиляции. Введённые нагрузки ГВС сохранены: вернутся, если выбрать «Есть».</span></div>`;
  const zone2 = !two
    ? ''
    : `<section class="card"><h2>${esc(z.name)} <small>свой теплообменник, циркуляция и подача холодной воды</small></h2><div class="cb">
  ${fld('Наименование зоны', txt('gvs.z2.name', z.name))}
  ${fld('Нагрузка зоны', pair('максимальная', 'gvs.z2.qmax', z.qmax, 'средняя', 'gvs.z2.qavg', z.qavg, 'кВт'), 'in', 'по разделу ВК')}
  ${fld('Теплопотери циркуляции', num('gvs.z2.circ', z.circ, 'кВт'))}
  ${fld('Потери циркуляции в системе', num('gvs.z2.dpCirc', vv(z.dpCirc), 'кПа'), 'in', 'по разделу ВК — для напора насоса циркуляции')}
  ${fld('Требуемый напор ГВС зоны', num('gvs.z2.hreq', z.hreq, 'м'), 'in', 'на выходе из ИТП, по разделу ВК')}
  ${fld('Трубопроводы: подающий / циркуляционный / ХВС', txt('gvs.z2.pipes', z.pipes), 'in', 'обозначения на схеме')}
  ${fld('Циркуляционные насосы', `<select data-s="gvs.z2.circPump">${opts(PUMPS, z.circPump)}</select>`)}
  ${fld('Повысительные насосы ХВС зоны', `<select data-s="gvs.z2.booster"><option value="itp"${z.booster === 'itp' ? ' selected' : ''}>В составе ИТП</option><option value="external"${z.booster === 'external' ? ' selected' : ''}>В насосной водоснабжения</option></select>`, 'in', 'в ИТП — подбираются здесь; в насосной — давление и расход вводятся как ИД')}
  ${
    z.booster === 'itp'
      ? `${fld('Резервирование насосов', `<select data-s="gvs.z2.bstPump">${opts(PUMPS, z.bstPump)}</select>`)}
  ${calcRow('Подача повысительных насосов', 'GVS2.bst_pump', 'Подача Q')}
  ${calcRow('Напор повысительных насосов', 'GVS2.bst_pump', 'Напор H')}`
      : `${fld('Давление ХВС зоны на вводе в ИТП', num('gvs.z2.extP', z.extP, 'МПа'), 'in', 'от насосной водоснабжения (раздел ВК)')}
  ${fld('Расход от насосной', num('gvs.z2.extG', z.extG, 'м³/ч'), 'in', 'не меньше наибольшего часового расхода зоны')}
  ${fld('Расход горячей воды зоны', calcOut(calcV('zones.GVS2.vol', 2), 'м³/ч'), 'calc', '3,6 · Qмакс / (c · (tг − tх)) / ρ')}`
  }
  </div></section>`;
  return `<div class="ph"><div><h1>ГВС и ХВС</h1><p>Закрытая система, одна или две зоны. Нагрузка ГВС вводится; расчёт по водопотреблению — во второй версии.</p></div>
  <div class="vin" style="width:auto"><span class="muted nw">ГВС в ИТП</span>${has}<span class="muted nw">Зоны</span>${zsel}</div>${askHead()}</div>
  <div class="grid2"><section class="card"><h2>${two ? 'ГВС, 1-я зона' : 'Нагрузки и температуры'}</h2><div class="cb">
  ${fld('Нагрузка ГВС максимальная', num('gvs.qmax', g.qmax, 'кВт'), 'in', 'по разделу ВК')}${fld('Нагрузка ГВС средняя', num('gvs.qavg', g.qavg, 'кВт'))}
  ${fld('Теплопотери циркуляции', num('gvs.circ', g.circ, 'кВт'))}
  ${fld('Потери циркуляции в системе', num('gvs.dpCirc', vv(g.dpCirc), 'кПа'), 'in', 'по разделу ВК — для напора насоса циркуляции')}
  ${fld('Нагрузка Qмакс включает теплопотери циркуляции', `<select data-s="gvs.inclCirc"><option value="1"${g.inclCirc ? ' selected' : ''}>Да (СП 30)</option><option value=""${g.inclCirc ? '' : ' selected'}>Нет — добавить к ТО</option></select>`)}
  ${fld('Требуемый напор ГВС', num('gvs.hreq', g.hreq, 'м'), 'in', 'на выходе из ИТП, по разделу ВК')}
  ${fld('Расход горячей воды', calcOut(calcV('zones.GVS.g', 2), 'т/ч'), 'calc', '3,6 · Qмакс / (c · (tг − tх))')}
  ${fld('Расход циркуляции', calcOut(calcV('zones.GVS.circ', 2), 'т/ч'), 'calc', '3,6 · Qц / (c · 10 °C)')}
  ${fld('Циркуляционные насосы ГВС', `<select data-s="gvs.circPump">${opts(PUMPS, g.circPump)}</select>`)}
  </div></section>
  ${zone2}
  <section class="card"><h2>Холодная вода и температуры</h2><div class="cb">
  ${fld('Температура ГВС у теплообменника', num('gvs.th', g.th, '°C'), 'ref', 'СанПиН 1.2.3685-21')}
  ${fld('Температура холодной воды', pair('зимой', 'gvs.tcw', g.tcw, 'летом', 'gvs.tcs', g.tcs, '°C'), 'ref')}
  ${fld('Напор ХВС на вводе', pair('гарантированный', 'gvs.hcw', g.hcw, 'наибольший', 'gvs.hcwMax', g.hcwMax, 'м'), 'tu', 'наибольший — для Pнастр предохранительных клапанов и шкал')}
  ${fld('Термическая дезинфекция', `<select data-s="gvs.dis"><option value="1"${g.dis ? ' selected' : ''}>Требуется</option><option value=""${g.dis ? '' : ' selected'}>Не требуется</option></select>`)}
  ${fld('Принятая схема ГВС', `<span style="margin-left:auto">${esc(decided('scheme.gvs'))}</span>`, D().dec['scheme.gvs'] ? 'in' : 'calc', 'можно переопределить на шаге «Схема»')}
  </div></section></div>`;
};
/** Решение без кодов модулей: они нужны программе, а не инженеру. */
const plainRes = v => v.replace(/ \(M\d+\)/, '');
P.scheme = () => {
  const d = decisions();
  return `<div class="ph"><div><h1>Схема ИТП</h1><p>Что программа решила за вас и почему. «Изменить» просит пояснение и сразу перестраивает схему. Арматура и приборы меняются на самой схеме: щёлкните элемент, в карточке — «Изменить схему».</p></div>
  <button class="btn" data-mode="scheme">Схема на весь экран</button><button class="btn" data-win>Отдельное окно</button></div>
  <section class="card tw"><table class="dct2"><thead><tr><th>Вопрос</th><th>Принято</th><th>Потому что</th><th></th></tr></thead><tbody>
  ${d
    .map(x => {
      const o = D().dec[x.k];
      return `<tr><td title="${esc(`${x.r} · ${x.cond}`)}">${esc(x.n)}</td><td style="min-width:130px"><b style="font-weight:600">${esc(plainRes(o ? o.v : x.res))}</b>
   ${o ? `<div class="ovr-note">Изменено вручную — «${esc(o.c)}»</div>` : ''}
   ${S.editDec === x.k ? `<div class="ovr"><select class="inp" id="ovV">${x.opts.map(v => `<option value="${esc(v)}"${v === (o?.v || x.res) ? ' selected' : ''}>${esc(plainRes(v))}</option>`).join('')}</select><textarea id="ovC" placeholder="Почему — обязательно">${esc(o?.c || '')}</textarea><div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm pri" data-ovs="${x.k}">Сохранить</button>${o ? `<button class="btn sm" data-ovr="${x.k}">Вернуть автоматическое</button>` : ''}<button class="btn sm" data-ovx>Отмена</button></div></div>` : ''}</td>
   <td style="min-width:170px">${o ? `<span class="muted">Программа предложила бы: ${esc(plainRes(x.res).toLowerCase())}.</span> ` : ''}${esc(x.why)}
   <details class="why"><summary>Почему так</summary>${esc(x.alt)}<div class="sub">Основание: ${esc(x.b)}</div></details></td>
   <td class="r">${x.go ? `<button class="btn sm" data-go="${x.go}">К контурам</button>` : x.opts && !approved() ? `<button class="btn sm" data-ov="${x.k}">Изменить</button>` : ''}</td></tr>`;
    })
    .join('')}
  </tbody></table></section>${editSection()}${cmpSection()}`;
};
function calcRow(c) {
  const x = S.gen.calc.regimes[S.regime]?.[c.id],
    on = S.circuit === c.id ? ' class="on"' : '';
  if (!x)
    return `<tr data-circ="${c.id}"${on}><td>${esc(c.name)}</td><td colspan="10" class="muted">Режим не рассчитан — см. «Проверки»</td></tr>`;
  const how = {independent: `ТО ${c.hx}`, dependent: 'насос смешения', direct: 'прямое присоединение'}[x.con];
  const cell = (k, cls = '', after = '') => `<td class="r ${cls} ${x[k].bad ? 'bad' : ''}">${T(x[k])}${after}</td>`,
    pre = '<span class="pre">предв.</span>';
  return `<tr data-circ="${c.id}"${on}><td style="min-width:190px"><b style="font-weight:500">${esc(c.name)}</b><div class="sub">${esc(c.pipes)} · ${esc(how)}</div></td>
    ${cell('q')}${cell('t1', '', ` / ${fmt(x.t2, 1)}`)}<td class="r ${x.tau2.bad ? 'bad' : ''}">${fmt(x.tau1, 0)} / ${T(x.tau2)}</td>${cell('g2')}${cell('g1', 'bl')}
    ${x.f ? cell('lmtd') + cell('f', '', pre) : '<td class="r muted" colspan="2">без теплообменника</td>'}${cell('kvs', 'bl')}${cell('auth')}
    ${x.h ? cell('h', 'bl', pre) : '<td class="r bl muted">без насоса</td>'}</tr>`;
}
function calcTable() {
  TR.clear();
  trN = 0;
  if (!calcOk())
    return waitGen(
      S.gen.state === 'error' ? 'Схема не собрана — расчёта нет. Причина — на шаге «Проверки».' : 'Расчёт появится после сборки схемы.',
    );
  const rows =
    S.regime === 'P3'
      ? D().circuits.map(c => `<tr><td>${esc(c.name)}</td><td colspan="10" class="muted">Отопление в летнем режиме не работает</td></tr>`)
      : D().circuits.map(calcRow);
  return `<div class="tw"><table style="min-width:1100px"><thead>
  <tr class="grp"><th></th><th colspan="4">Нагреваемая сторона</th><th colspan="3" class="bl">Теплообменник</th><th colspan="2" class="bl">Регулирующий клапан</th><th class="bl">Насос</th></tr>
  <tr><th>Контур</th><th class="r">Q, кВт</th><th class="r">t11/t21, °C</th><th class="r">τ1/τ2, °C</th><th class="r">G втор., т/ч</th><th class="r bl">G сети, т/ч</th><th class="r">Δtср, °C</th><th class="r">F, м²</th><th class="r bl">Kvs</th><th class="r">Авторитет</th><th class="r bl">H, м</th></tr></thead>
  <tbody>${rows.join('')}</tbody></table></div>`;
}
function bindCalc(box) {
  box.querySelectorAll('[data-tr]').forEach(b => {
    b.onclick = () => openTrace(b.dataset.tr);
  });
}
P.calc = () => {
  const cf = D().cfg;
  return `<div class="ph"><div><h1>Расчёт</h1><p>Нажмите подчёркнутое число — формула, подстановка и источники. Это те же числа, что в параметрах элементов схемы, спецификации и записке.</p></div></div>
  <section class="card"><div class="bar"><div class="tabs">${Object.entries(REG)
    .map(([k, n]) => `<button class="${k === S.regime ? 'on' : ''}" data-reg="${k}">${n}</button>`)
    .join('')}</div></div>
  <div id="calcT">${calcTable()}</div></section>
  ${wiCard()}
  <section class="card" style="max-width:720px"><h2>Настройки расчёта <small>общие для расчёта и параметров элементов схемы</small></h2><div class="cb">
  ${CFG_FIELDS.map(([k, l, u, h]) => fld(l, num('cfg.' + k, cf[k], u), 'cfg', h || '')).join('')}
  </div></section>`;
};
/** Лист схемы и подписи, данные для проекта узла учёта: нужны только документам, поэтому стоят на шаге «Выпуск». */
const sheetCard = () => {
  const sh = D().sheet;
  return `<section class="card"><h2>Лист схемы <small>основная надпись, ГОСТ Р 21.101 форма 3</small></h2><div class="cb">
  ${fld('Формат', `<select data-s="sheet.format">${opts(FORMATS, sh.format)}</select>`, 'in', 'авто — наименьший по ГОСТ 2.301, куда помещается схема')}
  ${fld(
    'Раскладка',
    `<select data-s="sheet.rows">${['auto', 'compact', '1', '2']
      .map(v => [v, ROWS[v]])
      .map(([v, l]) => `<option value="${v}"${(sh.rows || 'auto') === v ? ' selected' : ''}>${l}</option>`)
      .join('')}</select>`,
    'in',
    'компактная — ввод в одну линию с первым контуром, остальные ряды под ним; авто — компактная, если схема ложится на обычный для ИТП лист (А2, А1), иначе лучшая из трёх',
  )}
  ${Object.entries(LINE_STYLES)
    .map(([k, [t, vs]]) =>
      fld(
        t,
        `<select data-s="sheet.${k}">${Object.entries(vs)
          .map(([v, l]) => `<option value="${v}"${lineStyle(k) === v ? ' selected' : ''}>${l}</option>`)
          .join('')}</select>`,
        'in',
      ),
    )
    .join('')}
  ${fld('Организация', txt('sheet.org', sh.org))}
  ${fld('Разработал', txt('sheet.dev', sh.dev))}
  ${fld('Проверил', txt('sheet.chk', sh.chk))}
  ${fld('Нормоконтроль', txt('sheet.nk', sh.nk))}
  ${fld('ГИП', txt('sheet.gip', sh.gip))}</div></section>`;
};
const uuteCard = () => {
  const u = D().uute;
  return `<section class="card"><h2>Узел учёта тепловой энергии <small>для проекта УУТЭ</small></h2><div class="cb">
  ${fld('Требования ТСО к учёту', txt('tu.meter', D().tu.meter), 'tu')}
  ${fld('Договор теплоснабжения', txt('uute.contract', u.contract), 'in', 'номер и дата')}
  ${fld('Граница балансовой принадлежности', txt('uute.boundary', u.boundary), 'in', 'по акту разграничения')}
  ${fld('Труба от границы до узла учёта', num('uute.boundaryM', u.boundaryM ?? '', 'м'), 'in', 'для потерь; 0 — узел стоит на границе')}
  ${fld('Температура воздуха в здании', num('uute.tIn', u.tIn, '°C'), 'in', 'для месячного теплопотребления')}
  ${fld('Холодная вода в формуле учёта', num('uute.tCold', u.tCold, '°C'), 'in', '0 — договорная постоянная, ТСО пересчитает по факту')}
  ${fld('Передача данных в ТСО', txt('uute.remote', u.remote), 'in', 'например, GSM-модем')}
  </div></section>`;
};
P.docs = () => {
  const g = S.gen,
    blk = cnt(checks()).e > 0 || g.state !== 'ok',
    er = S.exportRes,
    ol = S.olRes,
    stop = readiness().some(x => x[0] === 'e'),
    n = [...REL, ...TASK].filter(([k]) => relOn(k)).length;
  return `<div class="ph"><div><h1>Выпуск</h1><p class="keep">Отмеченное попадёт в одну папку: шифр, версия, дата.</p></div>
    <button class="btn" data-ans${approved() ? ' disabled' : ''} title="Заполненный производителями файл опросных листов — со сверкой с расчётом">Загрузить ответы…</button>
    <button class="btn pri" data-release${stop || !n ? ' disabled' : ''} title="${stop ? 'Сначала устраните то, что закрывает выпуск' : 'Собрать отмеченные документы в одну папку'}">Выпустить отмеченное: ${n}…</button></div>
  ${relBanner()}
  <div class="vg${S.docPv ? ' pvo' : ''}"><section class="card"><h2>Документы <small>щелчок по названию — просмотр</small></h2>${setBar()}${relList(blk)}</section><div>${pvCard()}${leftCard()}</div></div>
  ${repBanner()}
  ${startBanner()}
  ${pdfBanner()}
  ${specBanner()}
  ${uuteBanner()}
  ${
    er
      ? `<div class="banner o"><b>Готово</b><span>Файлы сохранены${er.checks_ok ? ', проверки 7.4 пройдены' : ' — в протоколе есть ошибки'}.</span>${fileBtns(er.dxf)}</div>
  <div class="res"><code>${esc(er.dxf)}</code><code>${esc(er.xlsx)}</code><code>${esc(er.checks)}</code></div>`
      : ''
  }
  ${ol ? `<div class="banner o"><b>Опросные листы: ${ol.count}</b><span>${esc(ol.path)}</span>${fileBtns(ol.path)}</div>` : ''}
  ${docs10()}
  <div class="grid2">${sheetCard()}${uuteCard()}</div>`;
};
