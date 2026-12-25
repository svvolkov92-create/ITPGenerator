/* Страницы: объект, контуры, ГВС, расчёт, проверки, выпуск. */
'use strict';
/* ---------- страницы ---------- */
const P = {};
P.object = () => {
  const p = D().project,
    t = D().tu,
    sh = D().sheet,
    u = D().uute;
  return `${!p.code ? '<div class="banner n"><b>С чего начать</b><span>Технические условия на этой странице → «Контуры» → «ГВС и ХВС». Схема собирается сама после каждой правки; Ctrl+K — поиск по проекту.</span></div>' : ''}<div class="ph"><div><h1>Объект и технические условия</h1><p>Метка стоит только у значений не из ручного ввода: ${legend}</p></div>
  <button class="btn" data-tupdf${approved() ? ' disabled' : ''} title="Номер ТУ, давления, график, нагрузки — из текстового PDF; каждое значение со страницей и фрагментом для проверки. Можно перетащить файл в окно.">ТУ из PDF…</button>
  <div class="vin" style="width:auto"><span class="muted nw">Давление в</span><select class="inp" id="punit" style="width:auto">${opts(Object.keys(PK), punit)}</select></div></div>
  <div class="grid2">
  <section class="card"><h2>Объект</h2><div class="cb">
  ${fld('Шифр', txt('project.code', p.code))}
  ${fld('Наименование', txt('project.name', p.name))}
  ${fld('Адрес', txt('project.addr', p.addr))}
  ${fld('Город', `<select data-s="project.city">${opts(CITIES, p.city)}</select>`, 'ref')}
  ${fld('Расчётная температура наружного воздуха', num('project.tout', p.tout, '°C'), 'ref', 'СП 131, по городу; можно уточнить')}
  ${fld('Стадия', `<select data-s="project.stage">${opts(['П', 'Р'], p.stage)}</select>`)}
  ${fld('ТСО', txt('project.tso', p.tso))}
  ${fld('Номер и дата ТУ', txt('project.tuNo', p.tuNo))}
  </div></section>
  <section class="card"><h2>Давления в точке подключения <small>расч. · мин. · макс.</small></h2><div class="cb">
  ${fld('Подающий трубопровод P1', p3('p1'), 'tu')}${fld('Обратный трубопровод P2', p3('p2'), 'tu')}
  ${fld('Располагаемый напор', calcOut(fmt((t.p1[0] - t.p2[0]) * 1000, 0), 'кПа'), 'calc', 'P1 − P2, расчётные')}
  ${fld('Статическое давление', `<input inputmode="decimal" data-pq="pst" value="${pv(t.pst)}"><span class="u">${esc(punit)}</span>`, 'tu')}
  ${fld('Летний режим: P1 / P2', `<input inputmode="decimal" data-pq="sumP1" value="${pv(t.sumP1)}"><input inputmode="decimal" data-pq="sumP2" value="${pv(t.sumP2)}"><span class="u">${esc(punit)}</span>`, 'tu')}
  ${fld('Регулятор перепада давления на вводе', `<select data-b="tu.rdd"><option value="1"${t.rdd ? ' selected' : ''}>Есть (M03)</option><option value=""${t.rdd ? '' : ' selected'}>Нет</option></select>`)}
  ${t.rdd ? fld('Место регулятора', `<select data-s="tu.rddPlace"><option value="return"${t.rddPlace === 'supply' ? '' : ' selected'}>На обратном трубопроводе</option><option value="supply"${t.rddPlace === 'supply' ? ' selected' : ''}>На подающем трубопроводе</option></select>`, 'in', 'на подающем — ниже давление в системах с зависимым присоединением') : ''}
  </div></section>
  <section class="card"><h2>Температурный график сети</h2><div class="cb">
  ${fld('График τ1 / τ2 при tн.р', `<input data-p="tu.tau1" value="${vv(t.tau1)}"><input data-p="tu.tau2" value="${vv(t.tau2)}"><span class="u">°C</span>`, 'tu')}
  ${fld('Срезка / точка излома', `<input data-p="tu.cut" value="${vv(t.cut)}"><input data-p="tu.brk" value="${vv(t.brk)}"><span class="u">°C</span>`, 'tu')}
  ${fld('Летом τ1', num('tu.sumTau1', t.sumTau1, '°C'), 'tu')}
  <p class="sub" style="margin:12px 0 6px">График таблицей ТСО — приоритетнее формулы, между точками линейная интерполяция</p>
  <div class="tw"><table><thead><tr><th class="r">tн, °C</th><th class="r">τ1, °C</th><th class="r">τ2, °C</th></tr></thead><tbody>
  ${t.table.map((r, i) => `<tr>${r.map((v, j) => `<td><input class="num" data-tb="${i}.${j}" value="${v}"></td>`).join('')}</tr>`).join('')}
  </tbody></table></div></div></section>
  <section class="card"><h2>Требования ТУ</h2><div class="cb">
  ${fld('Схема присоединения отопления', `<select data-s="tu.reqHeat"><option value="independent"${t.reqHeat === 'independent' ? ' selected' : ''}>Независимая</option><option value="dependent"${t.reqHeat === 'dependent' ? ' selected' : ''}>Зависимая</option><option value=""${!t.reqHeat ? ' selected' : ''}>Не задана</option></select>`, 'tu')}
  ${fld('Схема ГВС', `<select data-s="tu.reqGvs"><option value=""${!t.reqGvs ? ' selected' : ''}>Не задана</option><option value="M20"${t.reqGvs === 'M20' ? ' selected' : ''}>Одноступенчатая</option><option value="M21"${t.reqGvs === 'M21' ? ' selected' : ''}>Двухступенчатая смешанная</option></select>`, 'tu')}
  ${fld('Нагрузка по ТУ: отопление / ГВС макс.', `<input data-p="tu.qHeat" value="${vv(t.qHeat)}"><input data-p="tu.qGvs" value="${vv(t.qGvs)}"><span class="u">кВт</span>`, 'tu', 'для сверки с контурами')}
  </div></section>
  <section class="card"><h2>Узел учёта тепловой энергии <small>для проекта УУТЭ, шаг «Выпуск»</small></h2><div class="cb">
  ${fld('Требования ТСО к учёту', txt('tu.meter', t.meter), 'tu')}
  ${fld('Договор теплоснабжения', txt('uute.contract', u.contract), 'in', 'номер и дата')}
  ${fld('Граница балансовой принадлежности', txt('uute.boundary', u.boundary), 'in', 'по акту разграничения')}
  ${fld('Труба от границы до узла учёта', num('uute.boundaryM', u.boundaryM ?? '', 'м'), 'in', 'для потерь; 0 — узел стоит на границе')}
  ${fld('Температура воздуха в здании', num('uute.tIn', u.tIn, '°C'), 'in', 'для месячного теплопотребления')}
  ${fld('Холодная вода в формуле учёта', num('uute.tCold', u.tCold, '°C'), 'in', '0 — договорная постоянная, ТСО пересчитает по факту')}
  ${fld('Передача данных в ТСО', txt('uute.remote', u.remote), 'in', 'например, GSM-модем')}
  </div></section>
  <section class="card"><h2>Лист схемы <small>основная надпись, ГОСТ Р 21.101 форма 3</small></h2><div class="cb">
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
  ${fld('ГИП', txt('sheet.gip', sh.gip))}
  </div></section></div>`;
};
const CITIES = ['Хабаровск', 'Владивосток', 'Комсомольск-на-Амуре', 'Благовещенск', 'Южно-Сахалинск'];
const sel2 = (i, k, list, v) => `<select class="ci" data-c="${i}.${k}">${opts(list, v)}</select>`;
P.circuits = () => {
  const cf = D().cfg;
  const rows = D()
    .circuits.map(
      (c, i) => `<tr class="${S.circuit === c.id ? 'on' : ''}" data-circ="${c.id}">
    <td class="stick" style="min-width:250px"><input class="ci w" style="width:100%;font-weight:600" data-c="${i}.name" value="${esc(c.name)}"><div class="sub" style="padding-left:6px">${c.id} · ${sel2(i, 'type', Object.keys(MAP.type), c.type)}</div></td>
    <td class="r bl"><input class="ci" data-c="${i}.q" value="${plain(c.q, 1)}"></td>
    <td class="r"><input class="ci" style="width:44px" data-c="${i}.t1" value="${c.t1}">/<input class="ci" style="width:44px" data-c="${i}.t2" value="${c.t2}"></td>
    <td class="r calcv" title="G = 3,6 · Q / (c · Δt) = 3,6 · ${c.q} / (4,19 · ${c.t1 - c.t2})">${calcV(`circuits.${c.id}.g`, 2)}</td>
    <td><div class="pcell">${pipeSw(c.pipes)}<input class="ci w" style="width:84px" data-c="${i}.pipes" value="${esc(c.pipes)}"></div></td>
    <td class="r bl"><input class="ci" data-c="${i}.dp" value="${plain(c.dp, 1)}"></td>
    <td class="r"><input class="ci" data-c="${i}.h" value="${plain(c.h, 1)}"></td>
    <td class="r"><input class="ci" data-c="${i}.v" value="${plain(c.v, 0)}"></td>
    <td class="r"><input class="ci" style="width:52px" data-c="${i}.pa" value="${c.pa == null ? '' : plain(c.pa, 2)}" title="Допустимое рабочее давление системы: по нему — давление настройки предохранительного клапана и бак"></td>
    <td class="r" title="по скорости воды ≤ ${fmt(cf.v)} м/с">${calcV(`circuits.${c.id}.dn`, 0)}<span class="pre">предв.</span></td>
    <td class="r calcv" title="v = G / (ρ · π · DN² / 4)">${calcV(`circuits.${c.id}.v`, 2)}</td>
    <td class="bl">${sel2(i, 'conn', Object.keys(MAP.conn), c.conn)}</td>
    <td>${sel2(i, 'hx', Object.keys(MAP.hx), c.hx)}</td>
    <td>${sel2(i, 'pump', Object.keys(MAP.pump), c.pump)}</td>
    <td class="nw"><button class="ib" data-mv="${i}:-1" title="Выше: порядок контуров на схеме"${!i || approved() ? ' disabled' : ''}>↑</button><button class="ib" data-mv="${i}:1" title="Ниже"${i === D().circuits.length - 1 || approved() ? ' disabled' : ''}>↓</button><button class="ib" data-cp="${i}" title="Копировать контур"${D().circuits.length >= 6 || approved() ? ' disabled' : ''}>⧉</button> <button class="link" data-del="${i}"${approved() ? ' disabled' : ''}>Удалить</button></td></tr>`,
    )
    .join('');
  return `<div class="ph"><div><h1>Контуры</h1><p>До 6 вторичных контуров. Щелчок по строке — схема приближается к модулю контура, остальное гаснет (Esc — весь лист). ↑↓ — порядок на схеме, ⧉ — копия. Ctrl+V таблицы из Excel — вставка контуров.</p></div>
    <button class="btn" id="addC"${D().circuits.length >= 6 || approved() ? ' disabled' : ''}>Добавить контур</button></div>
  <div class="card tw"><table style="min-width:1180px">
    <thead><tr class="grp"><th class="stick"></th><th colspan="4" class="bl">Нагрузка и график</th><th colspan="6" class="bl">Система и гидравлика</th><th colspan="3" class="bl">Схема и оборудование</th><th></th></tr>
    <tr><th class="stick">Контур</th><th class="r bl">Q, кВт</th><th class="r">t1/t2, °C</th><th class="r">G, т/ч</th><th>Трубы</th>
    <th class="r bl">Δp сист., кПа</th><th class="r">Отметка, м</th><th class="r">Объём, л</th><th class="r" title="Допустимое рабочее давление системы">Pдоп, МПа</th><th class="r">DN</th><th class="r">v, м/с</th><th class="bl">Присоединение</th><th>Теплообменники</th><th>Насосы</th><th></th></tr></thead>
    <tbody>${rows}</tbody></table></div>
  <div class="note">Оранжевым — расчётные значения (наведите — формула). DN предварительный, по скорости воды не более ${fmt(cf.v)} м/с (настройка на шаге «Расчёт»). Отметка — верх системы над ИТП: от неё статическое давление. Pдоп — допустимое давление системы (приборы, ТО): по нему давление настройки предохранительного клапана и объём бака.</div>`;
};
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
  const zone2 = !two
    ? ''
    : `<section class="card"><h2>${esc(z.name)} <small>свой теплообменник, циркуляция и подача холодной воды</small></h2><div class="cb">
  ${fld('Наименование зоны', txt('gvs.z2.name', z.name))}
  ${fld('Нагрузка максимальная / средняя', `<input data-p="gvs.z2.qmax" value="${vv(z.qmax)}"><input data-p="gvs.z2.qavg" value="${vv(z.qavg)}"><span class="u">кВт</span>`, 'in', 'по разделу ВК')}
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
  <div class="vin" style="width:auto"><span class="muted nw">Зоны ГВС</span>${zsel}</div></div>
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
  ${fld('Холодная вода зимой / летом', `<input data-p="gvs.tcw" value="${vv(g.tcw)}"><input data-p="gvs.tcs" value="${vv(g.tcs)}"><span class="u">°C</span>`, 'ref')}
  ${fld('Напор ХВС на вводе: гарантированный / наибольший', `<input data-p="gvs.hcw" value="${vv(g.hcw)}"><input data-p="gvs.hcwMax" value="${g.hcwMax ?? ''}"><span class="u">м</span>`, 'tu', 'наибольший — для Pнастр предохранительных клапанов и шкал')}
  ${fld('Термическая дезинфекция', `<select data-s="gvs.dis"><option value="1"${g.dis ? ' selected' : ''}>Требуется</option><option value=""${g.dis ? '' : ' selected'}>Не требуется</option></select>`)}
  ${fld('Принятая схема ГВС', `<span style="margin-left:auto">${esc(decided('scheme.gvs'))}</span>`, D().dec['scheme.gvs'] ? 'in' : 'calc', 'можно переопределить на шаге «Схема»')}
  </div></section></div>`;
};
const LVL = {e: 'Ошибка', w: 'Внимание', o: 'Выполнено', n: 'Сведения'};
const chkRow = ([l, t, p, go, path]) =>
  `<div class="chk"><span class="lvl ${l}">${LVL[l]}</span><div><b style="font-weight:500">${esc(t)}</b><p>${esc(p)}</p></div>${go ? (path ? `<button class="link" data-gof="${path}">Перейти</button>` : `<button class="link" data-go="${go}">Перейти</button>`) : '<span></span>'}</div>`;
P.check = () => {
  const g = S.gen,
    all = [...checks(), ...calcNotes()].map(x => [x[0], chkRow(x)]);
  if (g.state === 'ok')
    all.push(
      ...g.checks.map(x => [
        x.ok ? 'o' : 'e',
        `<div class="chk"><span class="lvl ${x.ok ? 'o' : 'e'}">${x.ok ? 'Выполнено' : 'Ошибка'}</span><div><b style="font-weight:500">${esc(x.check)}</b>${[...x.errors.slice(0, 6), ...x.warnings.slice(0, 4)].map(m => `<p>${esc(m)}</p>`).join('')}</div><span></span></div>`,
      ]),
    );
  else
    all.push([
      g.state === 'error' ? 'e' : 'n',
      `<div class="chk"><span class="lvl ${g.state === 'error' ? 'e' : 'n'}">Нет схемы</span><div>${esc((g.msg || 'Схема ещё собирается').replace('|', ': '))}</div><span></span></div>`,
    ]);
  const of = l => all.filter(x => x[0] === l).map(x => x[1]),
    sec = (t, L) => (L.length ? `<section class="card"><h2>${t} <small>${L.length}</small></h2>${L.join('')}</section>` : '');
  const e = of('e'),
    w = of('w'),
    o = of('o');
  return `<div class="ph"><div><h1>Проверки</h1><p>Исходные данные (ТЗ 3.6), предварительный расчёт и схема (ТЗ 7.4). Всё пересчитывается само; «Перейти» — к месту, где исправить.</p></div></div>
  ${sec('Нужно исправить', e)}${D().review.length || S.role === 'gip' ? reviewSection() : ''}${sec('Нужно проверить', w)}
  ${e.length || w.length ? '' : '<div class="banner o"><b>Замечаний нет</b></div>'}${sec('К сведению', of('n'))}
  <details class="card dn"${S.doneOpen ? ' open' : ''}><summary>Выполнено: ${o.length}</summary>${o.join('')}</details>`;
};
P.scheme = () => {
  const d = decisions();
  return `<div class="ph"><div><h1>Схема ИТП</h1><p>Решения с основаниями. Переопределение требует комментария и сразу перестраивает схему.</p></div>
  <button class="btn" data-mode="scheme">Схема на весь экран</button><button class="btn" data-win>Отдельное окно</button></div>
  <section class="card tw"><table><thead><tr><th>Правило</th><th>Решение</th><th>Условие и значения</th><th>Основание</th><th></th></tr></thead><tbody>
  ${d
    .map(x => {
      const o = D().dec[x.k];
      return `<tr><td class="mono">${x.r}</td><td style="min-width:240px"><b style="font-weight:500">${esc(o ? o.v : x.res)}</b><div class="sub">${esc(x.n)}</div>
   ${o ? `<div class="ovr-note">Переопределено — «${esc(o.c)}»</div>` : ''}
   ${S.editDec === x.k ? `<div class="ovr"><select class="inp" id="ovV">${opts(x.opts, o?.v || x.res)}</select><textarea id="ovC" placeholder="Комментарий — обязателен">${esc(o?.c || '')}</textarea><div style="display:flex;gap:8px"><button class="btn sm pri" data-ovs="${x.k}">Сохранить</button>${o ? `<button class="btn sm" data-ovr="${x.k}">Вернуть автоматическое</button>` : ''}<button class="btn sm" data-ovx>Отмена</button></div></div>` : ''}</td>
   <td style="min-width:220px;font-size:13px">${esc(x.cond)}</td><td style="font-size:13px;min-width:160px">${esc(x.b)} ${o ? '' : chip(x.src)}</td>
   <td>${x.opts && !approved() ? `<button class="btn sm" data-ov="${x.k}">${o ? 'Изменить' : 'Переопределить'}</button>` : ''}</td></tr>`;
    })
    .join('')}
  </tbody></table></section>${cmpSection()}`;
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
  <section class="card" style="max-width:720px"><h2>Настройки расчёта <small>общие для расчёта и параметров элементов схемы</small></h2><div class="cb">
  ${CFG_FIELDS.map(([k, l, u, h]) => fld(l, num('cfg.' + k, cf[k], u), 'cfg', h || '')).join('')}
  </div></section>`;
};
P.docs = () => {
  const g = S.gen,
    blk = cnt(checks()).e > 0 || g.state !== 'ok';
  const rows = g.state === 'ok' ? g.spec : [],
    n = k => rows.filter(r => r.block && r.status === k).length;
  const show = rows.filter(r => S.specFilter === 'all' || (r.block && r.status === S.specFilter));
  let body = '',
    last = '';
  if (!rows.length) body = '<p class="muted" style="padding:14px">Спецификация появится после сборки схемы.</p>';
  else if (S.specTab === 'spec') {
    for (const r of show) {
      if (r.section !== last) {
        body += `<tr class="sec"><td colspan="6">${esc(r.section)}</td></tr>`;
        last = r.section;
      }
      const st = STATUS[r.status] || STATUS.pre;
      body += `<tr data-pos="${esc(r.pos)}"${S.hlPos === r.pos ? ' class="on" id="hlRow"' : ''}><td class="r" style="font-weight:600">${r.pos}</td><td><div>${esc(r.name)}</div>${r.summary ? `<div class="sub">${esc(r.summary)}</div>` : ''}</td><td>${esc(r.marka || '—')}</td>
        <td class="r">${r.qty}</td><td>${esc(r.unit)}</td><td>${r.block ? `<span class="pill ${st[1]}">${st[0]}</span>` : ''}</td></tr>`;
    }
    body = `<table style="min-width:900px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Наименование и техническая характеристика</th><th>Тип, марка</th><th class="r">Кол.</th><th>Ед.</th><th style="width:140px">Подбор</th></tr></thead><tbody>${body}</tbody></table>`;
  } else {
    for (const r of show) {
      const all = (r.calc?.groups || []).flatMap(gr => gr.rows.map(x => ({...x, gr: gr.name})));
      all.forEach((x, i) => {
        body += `<tr data-pos="${esc(r.pos)}">${i ? '<td></td>' : `<td class="r" style="font-weight:600">${r.pos}</td>`}<td class="sub">${i && all[i - 1].gr === x.gr ? '' : esc(x.gr)}</td><td>${esc(x.name)}</td><td class="r ${x.bad ? 'bad' : ''}" style="font-weight:600">${SchemeView.numUnit(x.value)}</td><td>${x.src === 'in' ? '<span class="muted">ввод</span>' : chip(x.src)}</td><td class="sub">${esc(x.formula)}</td></tr>`;
      });
    }
    body = `<table style="min-width:1000px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Группа</th><th>Параметр</th><th class="r">Значение</th><th>Источник</th><th>Как получено</th></tr></thead><tbody>${body}</tbody></table>`;
  }
  const er = S.exportRes,
    ol = S.olRes,
    F = [
      ['all', 'Все'],
      ['none', 'Нет данных'],
      ['pre', 'Предварительно'],
      ['ok', 'Подобрано'],
    ];
  const it = readiness(),
    left = it.filter(x => x[0] !== 'o'),
    stop = left.filter(x => x[0] === 'e').length,
    ready = it.filter(x => x[0] === 'o');
  const cnt1 = [...REL, ...TASK].filter(([k]) => relOn(k)).length;
  return `<div class="ph"><div><h1>Выпуск</h1><p class="keep">Отмеченное попадёт в одну папку: шифр, версия, дата.</p></div>
    <button class="btn" data-ans${approved() ? ' disabled' : ''} title="Заполненный производителями файл опросных листов — со сверкой с расчётом">Загрузить ответы…</button>
    <button class="btn pri" data-release${stop || !cnt1 ? ' disabled' : ''} title="${stop ? 'Сначала устраните пункты «Блокирует»' : 'Собрать отмеченные документы в одну папку'}">Выпустить отмеченное: ${cnt1}…</button></div>
  ${relBanner()}
  <div class="vg"><section class="card"><h2>Документы</h2>${relList(blk)}</section>
    <div><section class="card"><h2>${left.length ? 'Обратите внимание' : 'Всё готово'} <small>${ready.length} из ${it.length} готово</small></h2>${left.map(rdRow).join('')}
      <details class="dn"${S.doneOpen ? ' open' : ''}><summary>Готово: ${ready.length}</summary>${ready.map(rdRow).join('')}</details></section></div></div>
  ${repBanner()}
  ${specBanner()}
  ${uuteBanner()}
  ${docs10()}
  ${blk ? `<div class="banner w"><b>Документы пока не собрать</b><span>${g.state !== 'ok' ? 'Схема не собрана — см. панель схемы.' : 'Есть ошибки в исходных данных — см. «Проверки».'}</span></div>` : ''}
  ${
    er
      ? `<div class="banner o"><b>Готово</b><span>Файлы сохранены${er.checks_ok ? ', проверки 7.4 пройдены' : ' — в протоколе есть ошибки'}.</span>${fileBtns(er.dxf)}</div>
  <div class="res"><code>${esc(er.dxf)}</code><code>${esc(er.xlsx)}</code><code>${esc(er.checks)}</code></div>`
      : ''
  }
  ${ol ? `<div class="banner o"><b>Опросные листы: ${ol.count}</b><span>${esc(ol.path)}</span>${fileBtns(ol.path)}</div>` : ''}
  <div class="stats"><div class="stat"><div class="sub">Позиций</div><div>${rows.length}</div><div class="sub">по ${new Set(rows.map(r => r.section)).size} разделам</div></div>
    <div class="stat"><div class="sub">Подобрано</div><div style="color:var(--ok)">${n('ok')}</div><div class="sub">марка задана</div></div>
    <div class="stat"><div class="sub">Предварительно</div><div style="color:var(--wrn)">${n('pre')}</div><div class="sub">характеристика по расчёту</div></div>
    <div class="stat"><div class="sub">Нет данных</div><div style="color:var(--err)">${n('none')}</div><div class="sub">нужен подбор производителя</div></div></div>
  <section class="card"><div class="bar">
    <div class="tabs" role="tablist"><button role="tab" data-tab="spec" class="${S.specTab === 'spec' ? 'on' : ''}">Спецификация</button><button role="tab" data-tab="calc" class="${S.specTab === 'calc' ? 'on' : ''}">Расчётные параметры</button></div>
    <button class="btn sm" data-spf="docx"${blk ? ' disabled' : ''}>Word…</button><button class="btn sm" data-spf="xlsx"${blk ? ' disabled' : ''}>Excel…</button>
    <span style="flex:1"></span><div class="chips">${F.map(([k, l]) => `<button class="chip ${S.specFilter === k ? 'on' : ''}" data-f="${k}">${l}</button>`).join('')}</div></div>
    <div class="tw" data-eng>${body}</div>
    <div class="note" style="padding:0 14px 12px">Серая строка под наименованием — расчётные параметры позиции; полностью — на вкладке «Расчётные параметры» и в Excel на одноимённом листе.</div></section>`;
};
