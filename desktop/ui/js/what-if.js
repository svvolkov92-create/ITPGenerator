/* Главные числа проекта: строка под шапкой и проба параметров «что, если». */
'use strict';
/* ---------- главные числа ---------- */
/** По контурам: значения через косую черту, в подписи — какие контуры. */
const perCirc = (g, k, d) =>
  D()
    .circuits.map(c => g.calc?.regimes?.P1?.[c.id]?.[k])
    .map(x => (x ? fmt(x.v ?? NaN, d) : '—'))
    .join(' / ');
const elParam = (g, key, name) => g.pick?.elements.find(e => e.key === key)?.params.find(p => p.name === name)?.value || '—';
/** Код, название, единица, значение по ответу модуля схемы, шаг программы. Коды хранятся в настройках экрана. */
const NUMS = [
  ['net', 'Сетевая вода', 'т/ч', g => fmt(g.summary?.g_net ?? NaN, 2), 'calc'],
  ['rdd', 'Уставка РДД', 'кПа', g => elParam(g, 'INLET.rdd', 'Уставка перепада, кПа').replace(/ кПа$/, ''), 'calc', () => D().tu.rdd],
  ['ret', 'Возврат в сеть', '°C', g => perCirc(g, 'tau2', 0), 'calc'],
  ['kvs', 'Kvs клапанов', '', g => perCirc(g, 'kvs', 1).replace(/,0(?=$| )/g, ''), 'calc'],
  ['head', 'Напор насосов', 'м', g => perCirc(g, 'h', 1), 'calc'],
  ['f', 'Площадь ТО', 'м²', g => perCirc(g, 'f', 1), 'calc'],
  ['dn', 'Ввод Т1', '', g => g.pick?.pipes.find(p => p.code === 'Т1')?.dn || '—', 'pipes'],
  ['pick', 'Принято моделей', '', g => numPick(g.spec), 'pick'],
  ['warn', 'Замечаний расчёта', '', g => String(g.summary?.warnings ?? '—'), 'verify'],
  ['ol', 'Опросных листов', '', g => String(g.questionnaires ?? '—'), 'pick'],
  ['fmt', 'Лист', '', g => g.format || '—', 'scheme'],
];
const numPick = spec => {
  const L = (spec || []).filter(r => r.block);
  return `${L.filter(r => r.marka).length} из ${L.length}`;
};
const NUM_DEF = ['net', 'rdd', 'ret', 'kvs', 'head', 'pick'];
const numsOn = () => NUMS.filter(x => (UI.nums || NUM_DEF).includes(x[0]) && (!x[5] || x[5]()));
const numLabel = ([k, n]) =>
  ['ret', 'kvs', 'head', 'f'].includes(k) && D().circuits.length > 1
    ? `${n} ${D()
        .circuits.map(c => c.id)
        .join('/')}`
    : n;
/** Значения до последней пересборки, в которой что-то изменилось: показываются «было …». */
function numsRemember(prev, next) {
  if (!prev?.summary) return;
  const was = {};
  for (const [k, , , get] of NUMS) if (get(prev) !== get(next)) was[k] = get(prev);
  if (Object.keys(was).length) S.numWas = was;
}
function drawNums() {
  const el = $('#nums'),
    g = S.gen;
  el.hidden = !!UI.numsOff || g.state === 'start';
  if (el.hidden) return;
  const ok = g.state === 'ok';
  el.innerHTML = `<div class="numl">${numsOn()
    .map(x => {
      const [k, , u, get, go] = x,
        was = ok && S.numWas?.[k];
      return `<button data-go="${go}" class="${was ? 'ch' : ''}"><span>${esc(numLabel(x))}</span><b>${ok ? esc(get(g)) : '—'}</b>${u ? `<small>${u}</small>` : ''}${was ? `<em>было ${esc(was)}</em>` : ''}</button>`;
    })
    .join('')}</div><button class="nset" data-nset title="Какие числа показывать" aria-label="Какие числа показывать">⋯</button>`;
}
$('#nums').addEventListener('click', e => {
  if (e.target.closest('[data-nset]')) openNums();
});
function openNums() {
  const on = UI.nums || NUM_DEF;
  const b = modal(`<div class="mh"><h2>Главные числа</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">Строка под шапкой, одна на всех шагах. Рядом с изменившимся числом — каким оно было.</p>
    ${NUMS.map(([k, n, u]) => `<label class="chkl"><input type="checkbox" data-num="${k}"${on.includes(k) ? ' checked' : ''}> ${n}${u ? `, ${u}` : ''}</label>`).join('')}
    <hr class="hr"><label class="chkl"><input type="checkbox" id="numsOn"${UI.numsOff ? '' : ' checked'}> Показывать строку</label></div>
    <div class="mf"><span style="flex:1"></span><button class="btn pri" data-mx>Готово</button></div>`);
  b.onchange = () => {
    setUi({
      nums: [...b.querySelectorAll('[data-num]:checked')].map(x => x.dataset.num),
      numsOff: !b.querySelector('#numsOn').checked,
    });
    drawNums();
  };
}

/* ---------- что, если ---------- */
/** Параметры, которые можно попробовать: [путь, название, единица]. */
function wiParams() {
  const out = [];
  for (const [i, c] of D().circuits.entries())
    for (const [k, n, u] of [
      ['t2', 't2 обратки', '°C'],
      ['t1', 't1 подачи', '°C'],
      ['q', 'нагрузка', 'кВт'],
      ['dp', 'сопротивление системы', 'кПа'],
      ['h', 'отметка верха', 'м'],
    ])
      out.push([`circuits.${i}.${k}`, `${c.id}: ${n}`, u]);
  out.push(['tu.cut', 'Срезка графика', '°C'], ['tu.brk', 'Точка излома', '°C']);
  if (hasGvs()) out.push(['gvs.qmax', 'Нагрузка ГВС максимальная', 'кВт'], ['gvs.th', 'Температура ГВС', '°C']);
  for (const [k, n, u] of CFG_FIELDS) out.push([`cfg.${k}`, n, u]);
  return out;
}
function wiCard() {
  const w = (S.wi ||= {ch: [{p: 'circuits.0.t2', v: ''}]}),
    P0 = wiParams();
  if (!P0.length || S.gen.state !== 'ok') return '';
  for (const c of w.ch) if (!P0.some(x => x[0] === c.p)) Object.assign(c, {p: P0[0][0], v: ''});
  const row = (c, i) => {
    const [, , u] = P0.find(x => x[0] === c.p);
    return `<div class="wir"><select class="inp" data-free data-wip="${i}" aria-label="Параметр">${P0.map(([p, n]) => `<option value="${p}"${p === c.p ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select>
      <span class="sub nw">сейчас ${esc(plain(getPath(c.p), 3) || '—')} →</span><span class="vin"><input class="inp" inputmode="decimal" data-free data-wiv="${i}" value="${esc(c.v)}" placeholder="вариант" aria-label="Значение варианта"><span class="u">${u}</span></span>
      ${w.ch.length > 1 ? `<button class="link" data-wix="${i}">Убрать</button>` : ''}</div>`;
  };
  let res = '';
  if (w.err) res = `<p class="bad" style="padding:0 16px 12px;margin:0">С такими данными схема не собирается: ${esc(w.err)}</p>`;
  else if (w.res && w.at === S.gen.at) {
    const base = {...S.gen},
      L = NUMS.filter(x => !x[5] || x[5]()).map(x => [numLabel(x) + (x[2] ? `, ${x[2]}` : ''), x[3](base), x[3](w.res)]);
    const fresh = (w.res.calc_warnings || []).filter(x => !S.gen.calcWarnings.includes(x)),
      gone = S.gen.calcWarnings.filter(x => !(w.res.calc_warnings || []).includes(x));
    res = `<div class="tw"><table class="wit"><thead><tr><th>Показатель</th><th class="r">Сейчас</th><th class="r">Вариант</th></tr></thead><tbody>${L.map(([n, a, b]) => `<tr${a !== b ? ' class="df"' : ''}><td>${esc(n)}</td><td class="r">${esc(a)}</td><td class="r">${a !== b ? `<b>${esc(b)}</b>` : esc(b)}</td></tr>`).join('')}</tbody></table></div>
      ${gone.map(x => `<div class="wim ok">Замечание уйдёт: ${esc(x)}</div>`).join('')}${fresh.map(x => `<div class="wim bad">Появится: ${esc(x)}</div>`).join('')}`;
  } else if (w.res) res = '<p class="sub" style="padding:0 16px 12px;margin:0">Проект изменился — посчитайте вариант заново.</p>';
  const ready = w.res && !w.err && w.at === S.gen.at;
  return `<section class="card" id="wiCard"><h2>Что, если… <small>проект не меняется, пока не нажмёте «Применить»</small></h2><div class="wib">${w.ch.map(row).join('')}
    <div class="wia">${w.ch.length < 4 ? '<button class="link" data-wiadd>+ ещё параметр</button>' : ''}<span style="flex:1"></span>
    <button class="btn" data-wigo${w.busy ? ' disabled' : ''}>${w.busy ? 'Считаю…' : 'Посчитать вариант'}</button>${ready ? `<button class="btn pri" data-wiok${approved() ? ' disabled' : ''}>Применить</button>` : ''}</div></div>${res}</section>`;
}
const wiDraw = () => {
  const c = $('#wiCard');
  if (!c) return;
  const e = document.activeElement,
    k = c.contains(e) ? ['wip', 'wiv'].find(x => e.dataset[x] !== undefined) : '';
  const sel = k && `[data-${k}="${e.dataset[k]}"]`;
  c.outerHTML = wiCard();
  bindWi($('#page'));
  if (sel) $('#wiCard').querySelector(sel)?.focus({preventScroll: true});
};
/** Значения варианта числами; null — какое-то не введено или не понято. */
function wiValues() {
  const P0 = wiParams(),
    out = [];
  for (const [i, c] of S.wi.ch.entries()) {
    const v = parseQty(c.v, P0.find(x => x[0] === c.p)[2]);
    if (v === null) {
      $(`[data-wiv="${i}"]`)?.focus();
      toast(c.v ? `Не понял значение «${c.v}»` : 'Введите значение варианта');
      return null;
    }
    out.push([c.p, v]);
  }
  return out;
}
async function wiRun() {
  const w = S.wi,
    vals = wiValues();
  if (!vals || w.busy) return;
  Object.assign(w, {busy: true, err: '', res: null, at: S.gen.at});
  wiDraw();
  try {
    w.res = await tryModel(d => {
      for (const [p, v] of vals) setPathOn(d, p, v);
    });
    w.vals = vals;
  } catch (e) {
    w.err = e.message;
  }
  w.busy = false;
  wiDraw();
}
function bindWi(pg) {
  const w = S.wi,
    stale = () => {
      w.res = null;
      w.err = '';
    };
  pg.querySelectorAll('[data-wip]').forEach(e => {
    e.onchange = () => {
      Object.assign(w.ch[+e.dataset.wip], {p: e.value, v: ''});
      stale();
      wiDraw();
    };
  });
  pg.querySelectorAll('[data-wiv]').forEach(e => {
    e.oninput = () => {
      w.ch[+e.dataset.wiv].v = e.value;
    };
    e.onkeydown = ev => {
      if (ev.key !== 'Enter') return;
      ev.preventDefault();
      ev.stopPropagation();
      wiRun();
    };
  });
  const on = (s, f) => pg.querySelectorAll(s).forEach(b => (b.onclick = () => f(b)));
  on('[data-wix]', b => {
    w.ch.splice(+b.dataset.wix, 1);
    stale();
    wiDraw();
  });
  on('[data-wiadd]', () => {
    const used = w.ch.map(c => c.p);
    w.ch.push({p: wiParams().find(x => !used.includes(x[0]))[0], v: ''});
    stale();
    wiDraw();
  });
  on('[data-wigo]', wiRun);
  on('[data-wiok]', () => {
    const names = wiParams();
    for (const [p, v] of w.vals) setPathOn(D(), p, v);
    const why = `Вариант: ${w.vals.map(([p, v]) => `${names.find(x => x[0] === p)[1]} = ${plain(v, 3)}`).join(', ')}`;
    S.wi = null;
    touch(true, why);
    toast('Вариант применён. Вернуть — Ctrl+Z', 5000);
  });
}
