/* Шаги «Гидравлика» и «Режимы». */
'use strict';
/* ---------- гидравлика: давления, участки, переходы, увязка ветвей, проверки ---------- */
const PIPE_CFG = ['ke', 'pipeRes', 'isoL', 'isoK', 'fillH'];
const HY_REG = {P1: 'Р1', P2: 'Излом', S: 'Лето'};
const HY_NAME = {valve: 'Регулирующий клапан', rdd: 'РДД'};
const HY_KIND = {valve: 'клапан', rdd: 'РДД', pump: 'насос', sys: 'система'};
const hy = () => (S.hy ||= {r: 'P1', net: 'nom', tab: 'p', way: '', el: null, red: null});
/** Состояние сети для выбранных режима и давления; летом в ТУ одно значение. */
function hyState() {
  const p = S.gen.press,
    h = hy();
  return p?.states[`${h.r}_${h.net}`] || p?.states[`${h.r}_nom`] || null;
}
function hyWay() {
  const p = S.gen.press,
    st = hyState(),
    h = hy();
  if (!p) return null;
  const w = h.way.startsWith('2:') ? p.second[h.way.slice(2)] : st?.ways[h.way];
  return w || Object.values(st?.ways || {})[0] || Object.values(p.second)[0] || null;
}
/** Давление в начале и конце участка, кПа, и что на нём гасит или добавляет напор. */
function hyEnds(id) {
  const p = S.gen.press,
    st = hyState();
  if (!p) return null;
  for (const w of [...Object.values(st?.ways || {}), ...Object.values(p.second)]) {
    const L = w.pts.filter(x => x[7] === id && x[2] !== 'src');
    if (!L.length) continue;
    const own = L.find(x => ['valve', 'rdd', 'pump'].includes(x[2]) && Math.abs(x[5]) > 0.05);
    return {a: L[0][6] + L[0][5], b: L.at(-1)[6], own: own && {kind: own[2], dp: own[5]}, pts: L};
  }
  return null;
}
const mpaS = k => fmt((k / 1000) * PK[punit], punit === 'МПа' ? 3 : 1);
function runPressure(id) {
  const e = hyEnds(id);
  if (!e) return '';
  const row = (n, v, u, c = '') =>
    `<div class="kr ${c}"><span class="nm">${n}</span><span class="v">${v}<small class="un">${esc(u)}</small></span><span class="src-empty"></span></div>`;
  return `<div class="kg">Давление, ${HY_REG[hyState()?.regime || 'P1']}</div>${row('В начале', mpaS(e.a), punit, 'c')}${row('В конце', mpaS(e.b), punit, 'c')}
    ${row('Потери на участке', fmt(e.a - e.b - (e.own?.dp || 0), 2), 'кПа')}${e.own ? row(e.own.dp < 0 ? 'Насос добавляет' : `Гасит ${HY_KIND[e.own.kind]}`, fmt(Math.abs(e.own.dp), 1), 'кПа') : ''}`;
}
/** Путь воды и выбранный элемент — на схеме. */
function hydOverlay(list) {
  view._ways = [];
  const pk = S.gen.pick,
    h = hy();
  if (S.step !== 'pipes' || !pk || !S.gen.press) return;
  const runs = pk.pipes.flatMap(p => p.runs),
    near = (key, id) => {
      const L = pk.elements.filter(e => e.key === key),
        segs = runs.find(x => x.id === id)?.segs;
      if (L.length < 2 || !segs) return L;
      const d = e =>
        Math.min(
          ...segs.map(
            g => Math.abs((e.rect[0] + e.rect[2]) / 2 - (g[0] + g[2]) / 2) + Math.abs((e.rect[1] + e.rect[3]) / 2 - (g[1] + g[3]) / 2),
          ),
        );
      return [...L].sort((a, b) => d(a) - d(b)).slice(0, 1);
    };
  const mark = L => L.forEach(e => list.push({rect: e.rect, cls: 'pk-chg still', pad: 1.6}));
  if (h.tab === 'p') {
    const w = hyWay();
    if (!w) return;
    const ids = new Set(w.pts.map(x => x[7]));
    view._ways = runs.filter(x => ids.has(x.id)).map(x => x.segs);
    const x = w.pts[h.el];
    if (x?.[1]) mark(near(x[1], x[7]));
  }
  if (h.tab === 't' && h.red !== null)
    for (const [, x, y] of S.gen.press.reducers[h.red]?.at || [])
      list.push({rect: [x - 2.5, y - 2.5, x + 2.5, y + 2.5], cls: 'pk-chg still', pad: 1});
}
function hyShow() {
  // показать выбранное место на схеме
  if (S.mode === 'data' && !schemeWin) setMode('split');
  requestAnimationFrame(() => {
    overlays();
    const b = view.querySelector('.pk-chg.still');
    if (!b) return;
    view.scrollTo({left: b.offsetLeft - view.clientWidth / 2, top: b.offsetTop - view.clientHeight / 2, behavior: 'smooth'});
  });
}
function hyChart(w) {
  const L = w.pts,
    W = 810,
    H = 250,
    l = 56,
    R = 14,
    t = 32,
    b = 40,
    p0 = L[0][6] + L[0][5],
    ys = [p0, ...L.map(x => x[6])],
    mx = Math.max(...ys),
    mn = Math.min(...ys);
  const pad = (mx - mn) * 0.08 || 10,
    Y = y => t + (H - t - b) * (1 - (y - mn + pad) / (mx - mn + 2 * pad)),
    X = i => l + ((W - l - R) * i) / L.length;
  const step = [1, 2, 5, 10, 20, 50, 100, 200].find(z => (mx - mn + 2 * pad) / z <= 6) || 500,
    grid = [];
  for (let y = Math.ceil((mn - pad) / step) * step; y <= mx + pad; y += step) grid.push(y);
  const lx = [];
  let low = 0;
  const labs = L.map((x, i) => [x, i])
    .filter(([x]) => ['valve', 'rdd', 'hx', 'pump', 'sys'].includes(x[2]) && Math.abs(x[5]) > 0.05)
    .map(([x, i]) => {
      const cx = (X(i) + X(i + 1)) / 2,
        n = HY_KIND[x[2]] || (/II ступень/.test(x[0]) ? 'ТО II ст.' : /I ступень/.test(x[0]) ? 'ТО I ст.' : 'ТО'),
        end = cx > W - 90;
      const ya = Y(x[6] + x[5]),
        yb = Y(x[6]),
        small = Math.abs(ya - yb) < 22;
      low = lx.length && cx - lx.at(-1) < 56 && !low ? 1 : 0;
      lx.push(cx);
      return `<line x1="${cx}" x2="${cx}" y1="${t - 4}" y2="${H - b}" class="g d"/><text x="${cx}" y="${low ? t + 4 : t - 10}" text-anchor="${cx > W - 40 ? 'end' : 'middle'}">${n}</text>
      <text class="v" x="${small ? cx : cx + (end ? -8 : 8)}" y="${small ? Math.max(ya, yb) + 17 : Math.min(H - b - 6, Math.max(t + 14, (ya + yb) / 2 + 4))}" text-anchor="${small ? 'middle' : end ? 'end' : 'start'}">${x[5] < 0 ? '+' : '−'}${fmt(Math.abs(x[5]), Math.abs(x[5]) < 10 ? 1 : 0)}</text>`;
    })
    .join('');
  const e = hy().el,
    mk = punit === 'МПа' ? (step < 10 ? 3 : 2) : 1;
  return `<svg class="hch" viewBox="0 0 ${W} ${H}" role="img" aria-label="Давление по пути воды, ${esc(punit)}">${grid.map(y => `<line x1="${l}" x2="${W - R}" y1="${Y(y)}" y2="${Y(y)}" class="g"/><text x="${l - 8}" y="${Y(y) + 4}" text-anchor="end">${fmt((y / 1000) * PK[punit], mk)}</text>`).join('')}
    ${e !== null && L[e] ? `<rect x="${X(e) - 2}" y="${t}" width="${X(e + 1) - X(e) + 4}" height="${H - t - b}" class="s"/>` : ''}${labs}
    <path d="M${X(0)} ${Y(p0)}${L.map((x, i) => `L${X(i + 1).toFixed(1)} ${Y(x[6]).toFixed(1)}`).join('')}"/>
    ${L.map((x, i) => `<rect data-hyel="${i}" x="${X(i)}" y="${t}" width="${X(i + 1) - X(i)}" height="${H - t - b}" fill="transparent"><title>${esc(x[0])}${x[3] ? `, DN ${x[3]}` : ''}: ${fmt(x[5], 2)} кПа, после ${mpaS(x[6])} ${esc(punit)}</title></rect>`).join('')}
    <text x="${l}" y="${H - 10}">${mpaS(p0)} ${esc(punit)}</text><text x="${W - R}" y="${H - 10}" text-anchor="end">${mpaS(L.at(-1)[6])} ${esc(punit)}</text></svg>`;
}
const HY_TAB = {
  p() {
    const p = S.gen.press,
      st = hyState(),
      h = hy(),
      w = hyWay();
    if (!w)
      return `<div class="banner w"><b>Давлений пока нет</b><span>${D().tu.p1[0] && D().tu.p2[0] ? 'Нужны длины труб: задайте помещение или впишите длины на вкладке «Участки».' : 'Нужны давления P1 и P2 по ТУ — шаг «Объект и ТУ» — и длины труб.'}</span></div>`;
    const cur = Object.values(p.second).includes(w) ? '2:' + w.id : w.id,
      seg = (k, n) => `<button data-hyway="${k}" class="${cur === k ? 'on' : ''}">${esc(n)}</button>`;
    const top = w.pts
        .map((x, i) => [x, i])
        .filter(([x]) => !['pipe', 'src'].includes(x[2]) && x[5] > 0.05)
        .sort((a, b) => b[0][5] - a[0][5])
        .slice(0, 7),
      pipe = w.pts.filter(x => x[2] === 'pipe').reduce((a, x) => a + x[5], 0);
    const nm = id => (D().circuits.some(c => c.id === id) ? id : id === 'GVS2' ? 'ГВС 2' : 'ГВС');
    return `<section class="card"><div class="bar"><b style="font-weight:600">Сетевая вода</b><div class="seg">${
      Object.keys(st?.ways || {})
        .map(k => seg(k, nm(k)))
        .join('') || '<span class="sub" style="padding:4px 10px">нет данных</span>'
    }</div>
      ${
        Object.keys(p.second).length
          ? `<b style="font-weight:600;margin-left:10px">После теплообменников</b><div class="seg">${Object.keys(p.second)
              .map(k => seg('2:' + k, nm(k)))
              .join('')}</div>`
          : ''
      }<span class="sub">${esc(w.title)}</span></div>
      <div class="hy2"><div>${hyChart(w)}</div><div>${top.map(([x, i]) => `<button class="hyr${h.el === i ? ' on' : ''}" data-hyel="${i}"><span>${esc(HY_NAME[x[2]] || x[0])}${x[3] ? ` DN ${x[3]}` : ''}</span><b>${fmt(x[5], x[5] < 10 ? 1 : 0)} кПа</b></button>`).join('')}<div class="hyr muted"><span>Трубы, отводы, тройники</span><b>${fmt(pipe, 1)} кПа</b></div></div></div></section>`;
  },
  u() {
    const t = S.gen.pipes,
      p = S.gen.press,
      h = hy(),
      off = approved() ? ' disabled' : '',
      own = Object.keys(D().pipeLen || {}).length,
      total = t.rows.reduce((a, x) => a + (x.len || 0), 0);
    const row = x => {
      const g = p?.rows[x.id]?.reg[h.r],
        e = x.spare ? null : hyEnds(x.id),
        dead = !g && !x.side;
      return `<tr data-plr="${esc(x.key)}" class="${dead ? 'muted' : ''}" style="cursor:pointer"><td style="white-space:nowrap">${pipeSw(x.code)} ${esc(x.code)}</td><td>${esc(x.from)} → ${esc(x.to)}${x.spare ? '<div class="sub">резервная ветвь</div>' : x.side ? '<div class="sub">в баланс магистралей не входит</div>' : ''}</td><td class="r"><select class="ci" data-pldn="${esc(x.key)}" title="${D().pipeDn?.[x.key] ? 'Выбран вручную' : 'По скорости воды или по подобранной арматуре'}" aria-label="DN: ${esc(x.code)} ${esc(x.from)} → ${esc(x.to)}"${off}><option value="">${D().pipeDn?.[x.key] ? 'авто' : (x.dn ?? '—')}</option>${DN_ROW.map(d => `<option${D().pipeDn?.[x.key] === d ? ' selected' : ''}>${d}</option>`).join('')}</select></td>
        <td class="r"><input inputmode="decimal" class="ci" style="width:58px" data-pl="${esc(x.key)}" value="${x.src === 'in' ? plain(x.len, 2) : ''}" placeholder="${x.src !== 'in' && x.len !== null ? plain(x.len, 1) : 'нет'}" title="${{in: 'Введено вручную', plan: 'По трассе на плане помещения', pre: 'Допущение для резервной ветви', none: 'Длины нет: впишите'}[x.src]}" aria-label="Длина, м: ${esc(x.code)} ${esc(x.from)} → ${esc(x.to)}"${off}></td>
        <td class="r">${fmt(g ? g[0] : x.side ? x.g : null, 2)}</td><td class="r">${g ? fmt(g[1], 0) : '—'}</td><td class="r">${fmt(g ? g[2] : x.side ? x.v : null, 2)}</td><td class="r">${g ? fmt(g[3], 0) : '—'}</td>
        <td class="r" title="${esc(x.zeta_note)}"><b>${fmt(g ? g[4] : x.side ? x.dp : null, 2)}</b>${e?.own && g ? `<div class="sub">${HY_KIND[e.own.kind]} ${e.own.dp < 0 ? '+' : ''}${fmt(Math.abs(e.own.dp), 0)}</div>` : ''}</td>
        <td class="r">${e && g ? mpaS(e.a) : '—'}</td><td class="r">${e && g ? mpaS(e.b) : '—'}</td><td class="r${x.iso_note.includes('НЕ ДОСТИГНУТА') ? ' bad' : ''}" title="${esc(x.iso_note)}">${x.iso ?? '—'}</td></tr>`;
    };
    const loss = Object.entries(t.modules)
      .map(
        ([k, n]) =>
          `<tr><td>${esc(n)}</td>${['net', 'sec']
            .map(q => {
              const v = t.losses[k]?.[q];
              return `<td class="r">${v === undefined ? `${fmt(t.default, 0)} <span class="muted">настройка</span>` : `<b>${fmt(v, 1)}</b> <span class="muted">по участкам</span>`}</td>`;
            })
            .join('')}</tr>`,
      )
      .join('');
    return `<section class="card"><div class="bar"><b style="font-weight:600">Участки, ${HY_REG[h.r]}</b><span class="sub">${t.rows.length} шт., ${fmt(total, 1)} м</span><span style="flex:1"></span><span class="sub">серым — длина по плану</span><button class="btn sm" data-plclr${off}${own ? '' : ' disabled'}>Сбросить введённые длины</button></div>
      <div class="tw"><table class="itab" style="min-width:1020px"><thead><tr><th>Труба</th><th>Участок</th><th class="r">DN</th><th class="r">Длина, м</th><th class="r">G, т/ч</th><th class="r">t, °C</th><th class="r">v, м/с</th><th class="r">R, Па/м</th><th class="r">Δp, кПа</th><th class="r">P в начале</th><th class="r">P в конце, ${esc(punit)}</th><th class="r">Изоляция, мм</th></tr></thead><tbody>${t.rows.map(row).join('')}</tbody></table></div>
      <div class="note" style="padding:0 14px 12px">Трассы и длины по плану — предварительные: под потолком, без опор и уклонов. Местные сопротивления — справочные средние, к скорости в самой арматуре; Kvs из подбора их заменяет. Изоляция — по СП 61.13330.2012, пояснение — при наведении.</div></section>
    <div class="rgrid"><section class="card"><h2>Потери в обвязке, кПа <small>идут в напор насосов, авторитет клапанов и уставку РДД</small></h2><div class="tw"><table class="itab"><thead><tr><th>Контур, зона</th><th class="r">По сетевой воде</th><th class="r">По нагреваемой</th></tr></thead><tbody>${loss}</tbody></table></div></section>
    <section class="card"><h2>Настройки</h2><div class="cb">${CFG_FIELDS.filter(x => PIPE_CFG.includes(x[0]))
      .map(([k, l, u, q]) => fld(l, num('cfg.' + k, D().cfg[k], u), 'cfg', q || ''))
      .join('')}</div></section></div>`;
  },
  t() {
    const L = S.gen.press?.reducers || [],
      show = lineStyle('reducers') === 'show',
      el = k => {
        const e = S.gen.pick?.elements.find(x => x.key === k);
        return e ? `${e.title.toLowerCase()}${e.pos ? ` поз. ${e.pos}` : ''}` : '';
      };
    return `<section class="card"><div class="bar"><b style="font-weight:600">Переходы диаметров</b><span style="flex:1"></span><label class="lyr"><input type="checkbox" id="hyRed"${show ? ' checked' : ''}${approved() ? ' disabled' : ''}> Показывать на схеме</label></div>
      ${
        L.length
          ? `<div class="tw"><table class="itab" style="min-width:820px"><thead><tr><th>Переход</th><th>У чего стоит</th><th class="r">Сужений</th><th class="r">Расширений</th><th class="r">Всего, шт.</th><th>Строка спецификации</th></tr></thead><tbody>${L.map((x, i) => `<tr data-hyred="${i}" class="${hy().red === i ? 'on' : ''}" style="cursor:pointer"><td style="white-space:nowrap"><b>DN ${x.big}×${x.small}</b></td><td>${esc([...new Set(x.at.map(a => el(a[0])).filter(Boolean))].join(', '))}</td><td class="r">${x.down}</td><td class="r">${x.up}</td><td class="r"><b>${x.down + x.up}</b></td><td>${esc(x.name)}</td></tr>`).join('')}</tbody></table></div>`
          : '<p class="muted" style="padding:12px 16px;margin:0">Диаметры труб и арматуры совпадают — переходы не нужны.</p>'
      }
      <div class="note" style="padding:0 14px 12px">Находятся сами: где DN трубы не совпадает с DN арматуры. Щелчок по строке показывает места на схеме. Переходов к патрубкам теплообменников и насосов здесь нет: их диаметры даёт изготовитель. Ответвления — тройниками. Приварные — ГОСТ 17378-2001 (от DN 32), до DN 25 и на оцинкованных трубах — муфты по ГОСТ 8957-75.</div></section>`;
  },
  b() {
    const st = hyState(),
      p = S.gen.press,
      set = st ? Math.max(1, (st.p1 - st.p2) * 1000 - st.rdd) : 1;
    const rows = Object.values(st?.ways || {})
      .map(w => {
        const ex = w.valve - w.open,
          k = x => Math.max(0, Math.min(100, (x / set) * 100)).toFixed(1);
        return `<tr><td>${esc(w.title)}</td><td><div class="hyb"><i style="width:${k(w.rest)}%"></i><i class="o" style="width:${k(w.open)}%"></i><i class="x" style="width:${k(ex)}%"></i></div></td><td class="r">${fmt(w.rest, 1)}</td><td class="r">${fmt(w.open, 1)}</td><td class="r${ex < -0.5 ? ' bad' : ''}"><b>${fmt(ex, 1)}</b></td><td class="r">${ex < 0 ? '—' : fmt(Math.sqrt(w.open / w.valve) * 100, 0) + ' %'}</td></tr>`;
      })
      .join('');
    const circ = (p?.circ || [])
      .map(c => {
        const z2 = c.id === 'GVS2';
        return `<section class="card"><h2>Насос циркуляции <small>${esc(c.name)}</small></h2><div class="cb">
      ${fld('Потери в системе', num(z2 ? 'gvs.z2.dpCirc' : 'gvs.dpCirc', vv(z2 ? D().gvs.z2.dpCirc : D().gvs.dpCirc), 'кПа'), 'in', 'по разделу ВК')}
      ${fld('Подача', calcOut(fmt(c.g, 2), 'т/ч'), 'calc')}${fld('Потери внутри ИТП', calcOut(fmt(c.own, 1), 'кПа'), 'calc', 'Т4, теплообменник, Т3')}
      ${fld('Напор насоса', calcOut(c.h ? fmt(c.h, 1) : '—', 'м'), 'calc', c.h ? 'с запасом из настроек' : 'нужны потери в системе')}</div></section>`;
      })
      .join('');
    return `<section class="card"><div class="bar"><b style="font-weight:600">Ветви сетевой воды, ${HY_REG[hy().r]}</b><span style="flex:1"></span><span class="hyl"><i></i>трубы, арматура, ТО</span><span class="hyl"><i class="o"></i>клапан открыт полностью</span><span class="hyl"><i class="x"></i>лишний напор</span></div>
      ${
        rows
          ? `<div class="tw"><table class="itab" style="min-width:860px"><thead><tr><th>Ветвь</th><th style="width:34%">Перепад на ветвях ${fmt(set, 0)} кПа</th><th class="r">Без клапана, кПа</th><th class="r">Клапан, кПа</th><th class="r">Лишнее, кПа</th><th class="r">Нужная доля Kvs</th></tr></thead><tbody>${rows}</tbody></table></div><div class="note" style="padding:0 14px 12px">Лишний напор гасит регулирующий клапан, прикрываясь. Если лишнее велико во всех трёх режимах, возьмите клапан с меньшим Kvs или поставьте балансировочный.</div>`
          : '<p class="muted" style="padding:12px 16px;margin:0">Нужны давления P1 и P2 по ТУ и длины труб.</p>'
      }</section>${circ ? `<div class="rgrid">${circ}</div>` : ''}`;
  },
};
P.pipes = () => {
  const ok = S.gen.state === 'ok',
    t = ok ? S.gen.pipes : null,
    p = ok ? S.gen.press : null,
    h = hy(),
    st = p && hyState();
  const title =
    '<h1>Гидравлика</h1><p>Только сам ИТП: от ввода теплосети до выходов к системам. Потери считаются по длинам участков — из плана помещения или введённым вручную. Сопротивление систем берётся от ОВ и ВК.</p>';
  if (!t)
    return (
      `<div class="ph"><div>${title}</div></div>` +
      waitGen(S.gen.state === 'error' ? 'Схема не собрана — участков нет.' : 'Схема собирается…')
    );
  const has = k => !!p?.states[`${k}_nom`],
    left = t.rows.filter(x => x.len === null).length,
    tu = D().tu;
  const seg = (a, on, dis, txt, tip = '') =>
    `<button ${a} class="${on ? 'on' : ''}"${dis ? ' disabled' : ''}${tip ? ` title="${tip}"` : ''}>${txt}</button>`;
  const hint =
    !D().room && left
      ? `<div class="banner w"><b>Длины не заданы</b><span>Задайте помещение — программа проложит трубы на плане и возьмёт длины оттуда. Или впишите длины на вкладке «Участки».</span><button class="btn sm" data-plroom>К помещению</button></div>`
      : left
        ? `<div class="banner w"><b>Без длины: ${left}</b><span>Эти участки не вошли в спецификацию и потери. Впишите длину на вкладке «Участки»: оборудование не поместилось на плане или трасса не построена.</span></div>`
        : '';
  const need = st ? Object.values(st.ways).sort((a, b) => b.rest + b.open - a.rest - a.open)[0] : null,
    two = (a, b) => `${fmt(a, 2)} / ${fmt(b, 2)}`;
  const nets = st
    ? `<div class="seg" role="group" aria-label="Давление сети, МПа">${seg('data-hynet="nom"', h.net === 'nom' || h.r === 'S', false, `Расчётное ${two(p.states[`${h.r}_nom`].p1, p.states[`${h.r}_nom`].p2)}`)}${seg('data-hynet="min"', h.net === 'min' && h.r !== 'S', h.r === 'S', `Худшее ${two(tu.p1[1] ?? tu.p1[0], tu.p2[2] ?? tu.p2[0])}`, 'Наименьшее P1 и наибольшее P2 по ТУ')}</div>`
    : '';
  const kp =
    st && need
      ? `<div class="hyk"><div><span>Напор на вводе</span><b>${fmt((st.p1 - st.p2) * 1000, 0)} <small>кПа</small></b><em>P1 − P2 = ${fmt(st.p1, 2)} − ${fmt(st.p2, 2)} МПа</em></div><div><span>Нужно ИТП в этом режиме</span><b>${fmt(need.rest + need.open, 1)} <small>кПа</small></b><em title="${esc(need.title)}">диктует ${esc(D().circuits.some(c => c.id === need.id) ? need.id : need.title)}</em></div>
    <div><span>Уставка РДД</span><b>${p.set ? fmt(p.set, 0) : '—'} <small>${p.set ? 'кПа' : ''}</small></b><em>${p.set ? 'по худшему из режимов' : 'регулятора нет'}</em></div><div><span>Расход из сети</span><b>${fmt(st.g, 2)} <small>т/ч</small></b><em>${{P1: 'расчётная зима', P2: 'точка излома', S: 'только ГВС'}[h.r]}</em></div></div>`
      : '';
  const bad = (p?.checks || []).filter(x => x.level !== 'o').length,
    tabs = [
      ['p', 'Давления', ''],
      ['u', 'Участки', t.rows.length],
      ['t', 'Переходы', (p?.reducers || []).reduce((a, x) => a + x.down + x.up, 0)],
      ['b', 'Увязка', ''],
    ];
  return `<div class="ph" style="align-items:center"><div>${title}</div><span style="flex:1"></span><div class="seg" role="group" aria-label="Режим">${Object.entries(
    HY_REG,
  )
    .map(([k, n]) => seg(`data-hyreg="${k}"`, h.r === k, p && Object.keys(p.states).length && !has(k), n))
    .join('')}</div>${nets}</div>
  ${hint}${kp}<div class="tabs hyt" role="tablist">${tabs.map(([k, n, c]) => `<button role="tab" aria-selected="${h.tab === k}" class="${h.tab === k ? 'on' : ''}" data-hytab="${k}">${n}${c ? ` <small>${c}</small>` : ''}</button>`).join('')}<span style="flex:1"></span><button class="link" data-vfgo="Гидравлика">Замечаний: ${bad}</button></div>${HY_TAB[h.tab]()}`;
};
function showRun(key) {
  const p = S.gen.pipes?.rows.find(x => x.key === key),
    pp = S.gen.pick?.pipes.find(x => x.code === p?.code),
    run = pp?.runs.find(r => r.id === p.id);
  if (!run) return;
  const s = [...run.segs].sort((a, b) => Math.hypot(b[2] - b[0], b[3] - b[1]) - Math.hypot(a[2] - a[0], a[3] - a[1]))[0];
  if (S.mode === 'data' && !schemeWin) setMode('split');
  requestAnimationFrame(() => {
    view._sel = {type: 'pipe', code: p.code, id: run.id, x: (s[0] + s[2]) / 2, y: (s[1] + s[3]) / 2, p: pp, run};
    renderCard();
    overlays();
  });
}
function bindPipes(pg) {
  const h = hy(),
    on = (k, f) =>
      pg.querySelectorAll(`[data-hy${k}]`).forEach(b => {
        b.onclick = () => {
          f(b.dataset['hy' + k]);
          renderPage();
          overlays();
        };
      });
  on('reg', v => {
    h.r = v;
    h.el = null;
    if (view._sel) renderCard();
  });
  on('net', v => {
    h.net = v;
    if (view._sel) renderCard();
  });
  on('tab', v => {
    h.tab = v;
    h.el = h.red = null;
  });
  on('way', v => {
    h.way = v;
    h.el = null;
  });
  pg.querySelectorAll('[data-hyel]').forEach(b => {
    b.onclick = () => {
      h.el = +b.dataset.hyel;
      renderPage();
      hyShow();
    };
  });
  pg.querySelectorAll('[data-hyred]').forEach(b => {
    b.onclick = () => {
      h.red = +b.dataset.hyred;
      renderPage();
      hyShow();
    };
  });
  const rd = pg.querySelector('#hyRed');
  if (rd)
    rd.onchange = () => {
      D().sheet.reducers = rd.checked ? 'show' : 'hide';
      touch(true);
    };
  pg.querySelectorAll('[data-pl]').forEach(e => {
    e.onclick = ev => ev.stopPropagation();
    e.onchange = () => {
      const L = (D().pipeLen ||= {}),
        k = e.dataset.pl;
      if (!e.value.trim()) {
        delete L[k];
        touch(true, 'Длина трубы — по плану');
        return;
      }
      const v = parseQty(e.value, 'м');
      if (v === null || v < 0 || v > 1000) {
        bad(e);
        return;
      }
      L[k] = +v.toFixed(2);
      touch(true, 'Длина трубы');
    };
  });
  pg.querySelectorAll('[data-pldn]').forEach(e => {
    e.onclick = ev => ev.stopPropagation();
    e.onchange = () => {
      const L = (D().pipeDn ||= {});
      if (e.value) L[e.dataset.pldn] = +e.value;
      else delete L[e.dataset.pldn];
      touch(true, e.value ? `DN участка: ${e.value}` : 'DN участка — автоматически');
    };
  });
  pg.querySelectorAll('[data-plr]').forEach(r => {
    r.onclick = () => showRun(r.dataset.plr);
  });
  const c = pg.querySelector('[data-plclr]');
  if (c)
    c.onclick = () => {
      D().pipeLen = {};
      touch(true, 'Введённые длины труб сброшены');
    };
  const m = pg.querySelector('[data-plroom]');
  if (m) m.onclick = () => go('room');
}
function bindPage08(pg) {
  bindHx(pg);
  bindPmp(pg);
  bindVlv(pg);
  bindFit(pg);
  bindVerify(pg);
  bindPage10(pg);
  pg.querySelectorAll('[data-tupdf]').forEach(b => {
    b.onclick = () => tuFromPdf();
  });
  pg.querySelectorAll('[data-report]').forEach(b => {
    b.onclick = doReport;
  });
  pg.querySelectorAll('[data-startup]').forEach(b => {
    b.onclick = doStartup;
  });
  pg.querySelectorAll('[data-pdf]').forEach(b => {
    b.onclick = doPdf;
  });
  bindOwn(pg);
  bindEdits(pg);
  pg.querySelectorAll('[data-release]').forEach(b => {
    b.onclick = doRelease;
  });
  pg.querySelectorAll('[data-vcmp]').forEach(b => {
    b.onclick = () => compareVersion(+b.dataset.vcmp);
  });
  pg.querySelectorAll('[data-recent]').forEach(b => {
    b.onclick = async () => {
      const r = getRecent()[+b.dataset.recent];
      if (r && (await confirmDiscard())) openPath(r.path);
    };
  });
  pg.querySelectorAll('[data-log8]').forEach(b => {
    b.onclick = openLog;
  });
  pg.querySelectorAll('[data-catopen]').forEach(b => {
    b.onclick = openCatalog;
  });
  pg.querySelectorAll('[data-catpick]').forEach(b => {
    b.onclick = () => {
      const m = S.catM,
        r = m && rowByKey(m.key),
        x = m?.res.items[+b.dataset.catpick];
      if (!r || !x) return;
      for (const [code, v] of Object.entries(x.fields)) setEquipment(r.keys, code, v);
      S.pickOpen = m.key;
      touch(true, `Подбор поз. ${r.pos}: ${x.fields.MARKA} из каталога`);
    };
  });
  pg.querySelectorAll('[data-catadd]').forEach(b => {
    b.onclick = async () => {
      const m = S.catM,
        r = m && rowByKey(m.key);
      if (!r) return;
      const item = {kind: m.res.kind || 'generic'};
      for (const f of r.fields) if (f.value) item[f.code] = f.value;
      if (!item.MARKA) {
        toast('Сначала укажите марку — без неё в каталог не добавить');
        return;
      }
      try {
        const cur = await call('catalog_get');
        await call('catalog_put', {items: [...cur.items, item]});
        S.catM = null;
        toast(`В каталог: ${item.MARKA}`);
        renderPage();
      } catch (e) {
        toast('Не добавлено: ' + e.message, 6000);
      }
    };
  });
}

/* ====================== 0.10: режимы, помещение, выпуск, обновление ====================== */
const PIPE_SIDE = {N: 'верхняя', E: 'правая', S: 'нижняя', W: 'левая'};
const anl = () => (S.gen.state === 'ok' ? S.gen.analysis : null);
const waitGen = t => `<section class="card"><p class="muted" style="padding:12px 16px;margin:0">${t}</p></section>`;
const opt2 = (list, cur) =>
  list.map(([v, l]) => `<option value="${esc(v)}"${String(v) === String(cur) ? ' selected' : ''}>${esc(l)}</option>`).join('');

/* ---------- свои проверочные режимы ---------- */
const OWN_MAX = 3;
const OWN_F = {tn: [-60, 15], tau1: [30, 180], p1: [0.01, 2.5], p2: [0.01, 2.5]}; // пределы, как в модели
const OWN_ST = {ok: ['хватает', 'p-ok'], check: ['впритык', 'p-pre'], bad: ['не хватает', 'p-none']};
/** Заготовки: частые случаи с числами этого проекта. */
const OWN_NEW = {
  cold: () => ['Сеть холоднее графика', {tau1: Math.round((S.gen.calc?.tau1 ?? D().tu.cut ?? 110) - 15)}],
  head: () => ['Напор на вводе мал', {p1: D().tu.p1[1] ?? D().tu.p1[0], p2: D().tu.p2[2] ?? D().tu.p2[0]}],
  off: () => ['Контур в ремонте', {off: D().circuits.length > 1 || hasGvs() ? [D().circuits[0].id] : []}],
  own: () => ['Свой режим', {}],
};
const ownModules = () => [
  ...D().circuits.map(c => [c.id, `${c.id} · ${c.name}`]),
  ...(hasGvs()
    ? [['GVS', D().gvs.zones === 2 ? 'ГВС, 1-я зона' : 'ГВС'], ...(D().gvs.zones === 2 ? [['GVS2', D().gvs.z2.name]] : [])]
    : []),
];
function ownCard() {
  const L = D().ownReg,
    off = approved() ? ' disabled' : '';
  const add =
    L.length < OWN_MAX
      ? `<div class="chips own-add"><span class="muted">Добавить:</span>${[
          ['cold', 'сеть холоднее графика'],
          ['head', 'напор на вводе мал'],
          ['off', 'контур в ремонте'],
          ['own', 'пустой режим'],
        ]
          .map(([k, n]) => `<button class="chip" data-ownadd="${k}"${off}>+ ${n}</button>`)
          .join('')}</div>`
      : `<p class="note own-add">Режимов не больше ${OWN_MAX}: удалите лишний, чтобы добавить новый.</p>`;
  return `<section class="card" id="ownCard"><h2>Свои проверочные режимы <small>${L.length} из ${OWN_MAX}</small></h2>
    <p class="note" style="padding:0 16px 8px;margin:0">Справится ли уже подобранное оборудование при других условиях. Подбор от этих режимов не меняется.</p>
    ${L.map(ownOne).join('')}${add}</section>`;
}
function ownOne(x, i) {
  const r = S.gen.own?.[i],
    off = approved() ? ' disabled' : '',
    mods = ownModules();
  const inp = (k, label, d) => {
    const pr = k[0] === 'p',
      v = x[k] ?? null,
      was = r?.[k] ?? null;
    return `<label><span>${label}, ${pr ? esc(punit) : '°C'}</span><input inputmode="decimal" class="inp" data-ownf="${i}.${k}" value="${v === null ? '' : pr ? pv(v) : plain(v, 1)}" placeholder="${was === null ? '—' : pr ? pv(was) : fmt(was, d)}" title="Пусто — как в расчёте"${off}></label>`;
  };
  const st = r && {ok: ['Справляется', 'p-ok'], check: ['Проверить', 'p-pre'], bad: ['Не справляется', 'p-none']}[r.state];
  const rows = (r?.rows || [])
    .map(b =>
      b.q === undefined
        ? `<tr><td><b style="font-weight:500">${esc(b.title)}</b></td><td class="r muted" colspan="6">не нагреть</td><td><span class="pill p-none">не хватает</span></td></tr>`
        : `<tr><td><b style="font-weight:500">${esc(b.title)}</b></td><td class="r">${fmt(b.q, 0)}</td><td class="r">${fmt(b.t1, 0)} / ${fmt(b.t2, 0)}</td><td class="r">${fmt(b.g, 2)}</td><td class="r">${fmt(b.tau2, 0)}</td><td class="r">${fmt(b.need, 0)} / ${fmt(b.avail, 0)}</td><td class="r"><b${b.share < 100 ? ' class="bad"' : ''}>${b.share} %</b></td><td><span class="pill ${OWN_ST[b.state][1]}">${OWN_ST[b.state][0]}</span></td></tr>`,
    )
    .join('');
  const notes = r
    ? [
        ...r.rows.filter(b => b.notes.length).map(b => [b.state, `${b.title}. ${b.notes.join(' ')}`]),
        ...r.checks.map(c => [c.state, c.text]),
      ]
    : [];
  return `<div class="own"><div class="own-h"><input class="inp" data-ownn="${i}" value="${esc(x.name)}" maxlength="60" aria-label="Название режима"${off}>${st ? `<span class="pill ${st[1]}">${st[0]}</span>` : ''}<span style="flex:1"></span><button class="link" data-owndel="${i}"${off}>Удалить</button></div>
    <div class="own-f">${inp('tn', 'Наружный воздух', 0)}${inp('tau1', 'Подача сети τ1', 0)}${inp('p1', 'Давление P1', 2)}${inp('p2', 'Давление P2', 2)}
      <div class="own-m"><span>Работают</span><div class="chips">${mods.map(([id, n]) => `<button class="chip${(x.off || []).includes(id) ? '' : ' on'}" data-ownm="${i}.${id}" aria-pressed="${!(x.off || []).includes(id)}" title="${(x.off || []).includes(id) ? 'Выключен — нажмите, чтобы включить' : 'Включён — нажмите, чтобы выключить'}"${off}>${esc(n)}</button>`).join('')}</div></div></div>
    ${rows ? `<div class="tw"><table class="itab" style="min-width:760px"><thead><tr><th>Контур, зона</th><th class="r">Q, кВт</th><th class="r">t1 / t2, °C</th><th class="r">Из сети, т/ч</th><th class="r">τ2, °C</th><th class="r">Напор нужен / есть, кПа</th><th class="r">Даст</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>` : ''}
    ${notes.map(([s, t]) => `<div class="own-n ${s}">${esc(t)}</div>`).join('')}</div>`;
}
function bindOwn(pg) {
  const L = D().ownReg;
  pg.querySelectorAll('[data-ownadd]').forEach(b => {
    b.onclick = () => {
      const [name, f] = OWN_NEW[b.dataset.ownadd](),
        same = L.filter(x => x.name.startsWith(name)).length;
      L.push({name: same ? `${name} ${same + 1}` : name, tn: null, tau1: null, p1: null, p2: null, off: [], ...f});
      touch(true, 'Добавлен проверочный режим');
    };
  });
  pg.querySelectorAll('[data-owndel]').forEach(b => {
    b.onclick = () => {
      L.splice(+b.dataset.owndel, 1);
      touch(true, 'Удалён проверочный режим');
    };
  });
  pg.querySelectorAll('[data-ownn]').forEach(e => {
    e.onchange = () => {
      L[+e.dataset.ownn].name = e.value.trim() || 'Без названия';
      touch(true);
    };
  });
  pg.querySelectorAll('[data-ownm]').forEach(b => {
    b.onclick = () => {
      const [i, id] = b.dataset.ownm.split('.'),
        x = L[+i],
        set = new Set(x.off);
      if (!set.delete(id)) set.add(id);
      x.off = [...set];
      touch(true, `Режим «${x.name}»`);
    };
  });
  pg.querySelectorAll('[data-ownf]').forEach(e => {
    e.onchange = () => {
      const [i, k] = e.dataset.ownf.split('.'),
        [lo, hi] = OWN_F[k],
        pr = k[0] === 'p';
      let v = null;
      if (e.value.trim()) {
        v = toNum(e.value, pr ? punit : '°C');
        if (v !== null && pr) v /= PK[punit];
        if (v === null) {
          bad(e);
          return;
        }
        if (v < lo || v > hi) {
          toast(`Значение — от ${pr ? pv(lo) : lo} до ${pr ? pv(hi) : hi} ${pr ? punit : '°C'}`);
          renderPage();
          return;
        }
      }
      L[+i][k] = v;
      touch(true, `Режим «${L[+i].name}»`);
    };
  });
}

/* ---------- шаг «Режимы» ---------- */
P.regimes = () => {
  const a = anl(),
    off = approved() ? ' disabled' : '';
  const head = `<div class="ph"><div><h1>Режимы</h1><p>Что происходит не в одной расчётной точке, а во всём диапазоне: давления по элементам, горячая вода зимой и летом, кавитация, расходомер. Те же графики — в расчётной записке.</p></div></div>`;
  if (!a) return head + waitGen('Графики появятся после сборки схемы.');
  // пьезометр
  const ids = [...new Map(a.piezo.map(p => [p.id, p.title])).entries()];
  if (!ids.some(([k]) => k === S.pzId)) S.pzId = ids[0]?.[0];
  const regs = a.piezo.filter(p => p.id === S.pzId);
  if (!regs.some(p => p.regime === S.pzReg)) S.pzReg = regs[0]?.regime;
  const p = regs.find(x => x.regime === S.pzReg),
    k = PK[punit],
    pd = punit === 'МПа' ? 3 : 1;
  const pz = !p
    ? '<p class="muted" style="padding:0 16px 12px">Нужны давления P1 и P2 по ТУ — шаг «Объект и ТУ».</p>'
    : `<div class="rgrid"><div class="cb">
      ${fld('Давление P1: расч. · мин. · макс.', p3('p1'), 'tu')}${fld('Давление P2: расч. · мин. · макс.', p3('p2'), 'tu')}
      ${fld('Располагаемый напор в режиме', calcOut(fmt((p.p1 - p.p2) * 1000, 0), 'кПа'), 'calc', 'P1 − P2')}
      ${a.rdd ? fld('Уставка регулятора перепада', calcOut(fmt(a.rdd_set, 0), 'кПа'), 'pre', 'клапан + остальной участок, по худшему контуру') : ''}
      <table class="itab" style="margin-top:8px"><thead><tr><th>Элемент</th><th class="r">Потери, кПа</th><th class="r">Давление после, ${esc(punit)}</th></tr></thead><tbody>
      ${p.points.map(x => `<tr><td>${esc(x.name)}</td><td class="r${x.dp < 0 ? ' bad' : ''}">${x.name === 'Ввод' ? '' : fmt(x.dp, 1)}</td><td class="r"><b>${fmt((x.p / 1000) * k, pd)}</b></td></tr>`).join('')}</tbody></table></div>
    <div class="rch">${p.svg}<p class="note">Расход из сети ${fmt(p.g, 2)} т/ч. Потери обвязки, ТО и системы — по квадрату расхода; излишек гасят регулирующий клапан и РДД.</p></div></div>
    ${p.warnings.map(w => `<div class="banner w" style="margin:0 16px 12px"><span>${esc(w)}</span></div>`).join('')}`;
  // ГВС
  const gvs = a.gvs
    .map(z => {
      const mx = Math.max(...z.rows.map(r => r.f));
      return `<section class="card"><h2>${esc(z.name)}: теплообменник в трёх режимах <small>принято ${fmt(z.f, 2)} м²</small></h2><div class="tw"><table style="min-width:760px"><thead><tr><th>Режим</th><th class="r">τ1 / τ2, °C</th><th class="r">Холодная, °C</th><th class="r">Q, кВт</th><th class="r">Из сети, т/ч</th>${z.two ? '<th class="r">I ступень, м²</th><th class="r">II ступень, м²</th>' : ''}<th class="r">Площадь, м²</th><th style="width:22%"></th></tr></thead><tbody>
    ${z.rows
      .map(
        r => `<tr${r.f === mx ? ' class="on"' : ''}><td><b style="font-weight:500">${esc(r.name)}</b>${r.note ? `<div class="sub">${esc(r.note)}</div>` : ''}</td><td class="r">${fmt(r.tau1, 0)} / ${fmt(r.tau2, 0)}</td><td class="r">${fmt(r.tc, 0)}</td><td class="r">${fmt(r.q, 0)}</td><td class="r">${fmt(r.g, 2)}</td>
      ${z.two ? (r.f2 === null ? '<td class="r muted" colspan="2">ступени вместе</td>' : `<td class="r">${fmt(r.f1, 2)}</td><td class="r">${fmt(r.f2, 2)}</td>`) : ''}<td class="r"><b>${r.f ? fmt(r.f, 2) : '—'}</b>${r.f === mx ? ' <span class="pill p-pre">худший</span>' : ''}</td><td><div class="cbar"><i style="width:${mx ? (r.f / mx) * 100 : 0}%"></i></div></td></tr>`,
      )
      .join('')}
    </tbody></table></div><div class="note" style="padding:0 16px 12px">Площадь принята ${esc(z.note)}. Летом работает только вода из сети, холодная ${fmt(D().gvs.tcs, 0)} °C.</div></section>`;
    })
    .join('');
  // кавитация
  const cav = `<section class="card"><h2>Кавитация клапанов и регулятора перепада <small>худший режим каждого</small></h2>${
    a.cavitation.length
      ? `<div class="tw"><table style="min-width:820px"><thead><tr><th>Клапан</th><th>Режим</th><th class="r">t, °C</th><th class="r">P1, МПа</th><th class="r">z</th><th class="r">Перепад, кПа</th><th class="r">Допустимо, кПа</th><th class="r">Запас, кПа</th><th></th></tr></thead><tbody>
    ${a.cavitation
      .map(
        c => `<tr title="${esc(c.formula)}"><td><b style="font-weight:500">${esc(c.title)}</b></td><td>${esc(c.regime)}</td><td class="r">${fmt(c.t, 0)}</td><td class="r">${fmt(c.p1 / 1000, 2)}</td>
      <td class="r"><input class="ci" style="width:52px" data-cavz="${esc(c.key)}" value="${c.z_src === 'pick' ? plain(c.z, 2) : ''}" placeholder="${plain(c.z, 2)}" title="Из паспорта клапана; пусто — допущение из настроек расчёта"${off}></td>
      <td class="r">${fmt(c.dp, 0)}</td><td class="r calcv">${fmt(c.allow, 0)}</td><td class="r${c.ok ? '' : ' bad'}">${fmt(c.allow - c.dp, 0)}</td><td><span class="pill ${c.ok ? 'p-ok' : 'p-none'}">${c.ok ? 'нет кавитации' : 'возможна'}</span></td></tr>`,
      )
      .join('')}</tbody></table></div>
    <div class="note" style="padding:0 16px 12px">Δp доп = z·(P1 − Pнас), давления абсолютные. z серым — допущение ${fmt(D().cfg.cavZ, 2)} до подбора клапана; впишите паспортное.</div>`
      : '<p class="muted" style="padding:0 16px 12px">Нужны давления P1 и P2 по ТУ.</p>'
  }</section>`;
  // расходомер: здесь только проверка, прибор принимается в «Подборе»
  const m = a.meter,
    cur = +(D().equipment['INLET.fe1']?.DN || 0);
  const met = `<section class="card"><h2>Расходомер узла учёта <small>${cur ? `принят DN ${cur}` : 'DN не принят'}</small></h2><div class="rgrid"><div class="cb">
    ${fld('DN по скорости не более 2 м/с', calcOut(m.dn_speed ?? '—', ''), 'pre', 'прежняя оценка, без проверки летнего расхода')}
    ${fld('DN по диапазону режимов', calcOut(m.pick ?? 'нет', ''), 'calc', 'покрывает все режимы, скорость до 3 м/с')}
    <div style="margin-top:10px"><button class="btn sm" data-go="pick">${cur ? 'Изменить' : 'Принять'} в «Подборе»</button></div></div>
    <div class="rch">${m.svg}</div></div>
    <div class="banner ${m.ok ? 'o' : 'w'}" style="margin:0 16px 12px"><span>${esc(m.text)}</span></div>${m.notes.map(n => `<p class="note" style="padding:0 16px 8px;margin:0">${esc(n)}</p>`).join('')}</section>`;
  if (Object.keys(S.gen.press?.states || {}).length) return `${head}${ownCard()}${gvs}${met}${cav}`;
  return `${head}<section class="card"><div class="bar"><b style="font-weight:600">Давление от ввода до выхода</b><span style="flex:1"></span>
      ${ids.length ? `<select class="inp" id="pzId" style="width:auto">${opt2(ids, S.pzId)}</select><div class="tabs">${regs.map(x => `<button class="${x.regime === S.pzReg ? 'on' : ''}" data-pzr="${x.regime}">${esc(x.regime_name)}</button>`).join('')}</div>` : ''}</div>${pz}</section>
    ${ownCard()}${gvs}${met}${cav}`;
};

/* ---------- характеристика насоса в строке подбора ---------- */
function pumpGraph(r) {
  const p = anl()?.pumps.find(x => r.keys.includes(x.key));
  if (!p) return '';
  const st = {ok: ['подходит', 'p-ok'], warn: ['проверить', 'p-pre'], bad: ['не подходит', 'p-none'], none: ['нет характеристики', '']}[
    p.status
  ];
  return `<div class="pgr"><div class="cath"><b>${esc(p.title)}</b><span class="pill ${st[1]}">${st[0]}</span></div>${p.svg}
    <p class="note" style="margin:4px 0 0">${esc(p.text)}${p.has_curve ? '' : ' Впишите точки из каталога в поле «Характеристика Q:H»: подача в м³/ч, двоеточие, напор в м, через «;».'}</p></div>`;
}
