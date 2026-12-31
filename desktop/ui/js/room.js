/* Правка положения на схеме, шаг «Помещение». */
'use strict';
/* ---------- правка положения на схеме ---------- */
let moveOn = false;
function toggleMove() {
  if (!moveOn && approved()) {
    toast('Версия утверждена — положение не меняется');
    return;
  }
  moveOn = !moveOn;
  if (moveOn && S.mode === 'data' && !schemeWin) setMode('split');
  $('#bMove').setAttribute('aria-pressed', String(moveOn));
  drawMove();
}
$('#bMove').onclick = toggleMove;
function drawMove() {
  view.querySelectorAll('.pk-mv').forEach(n => n.remove());
  $('#mvBar')?.remove();
  if (!moveOn || S.gen.state !== 'ok' || !view.querySelector('svg')) return;
  const L = S.gen.movable,
    n = Object.keys(D().shifts || {}).length,
    order = {module: 0, label: 1, leader: 2};
  for (const m of L.slice().sort((a, b) => order[a.kind] - order[b.kind])) {
    const pad = m.kind === 'module' ? 4 : 0.6,
      a = SchemeView.place(view, m.box[0] - pad, m.box[3] + pad),
      b = SchemeView.place(view, m.box[2] + pad, m.box[1] - pad);
    const d = document.createElement('div');
    d.className = `pk-mv mv-${m.kind}${m.moved ? ' moved' : ''}`;
    d.title = `${m.title}${m.moved ? ' — сдвинуто; двойной щелчок — вернуть автоматическое' : ' — перетащите'}`;
    Object.assign(d.style, {left: a.left + 'px', top: a.top + 'px', width: b.left - a.left + 'px', height: b.top - a.top + 'px'});
    if (m.kind === 'module')
      d.innerHTML = `<span>${esc(D().circuits.some(c => c.id === m.title.slice(7)) ? m.title.slice(7) : MOD_NAME[m.title.slice(7)] || m.title)}</span>`;
    d.onpointerdown = e => startMove(e, m, d);
    d.ondblclick = e => {
      e.stopPropagation();
      if (m.moved) {
        delete D().shifts[m.id];
        touch(false, `Вернуть автоматическое: ${m.title}`);
      }
    };
    view.appendChild(d);
  }
  const bar = document.createElement('div');
  bar.id = 'mvBar';
  bar.className = 'mvbar';
  bar.innerHTML = `<b>Правка положения</b><span>Тяните выноску, подпись или модуль за название. Модули — вправо и вниз. Сдвинуто: ${n}</span><button class="btn sm" id="mvAll"${n ? '' : ' disabled'}>Вернуть автоматическое всё</button><button class="btn sm pri" id="mvOk">Готово</button>`;
  $('#pBar').after(bar);
  $('#mvAll').onclick = () => {
    D().shifts = {};
    touch(false, 'Положение на схеме: всё автоматически');
  };
  $('#mvOk').onclick = toggleMove;
}
function startMove(e, m, d) {
  if (e.button || approved()) return;
  e.stopPropagation();
  e.preventDefault();
  const v = S.gen.pick.view,
    k = v.w / view.querySelector('svg').getBoundingClientRect().width,
    x0 = e.clientX,
    y0 = e.clientY;
  let dx = 0,
    dy = 0;
  d.setPointerCapture(e.pointerId);
  d.classList.add('drag');
  d.onpointermove = ev => {
    dx = ev.clientX - x0;
    dy = ev.clientY - y0;
    if (m.kind === 'module') {
      dx = Math.max(dx, -m.base[0] / k);
      dy = Math.max(dy, m.base[1] / k);
    } // не левее и не выше автоматического
    d.style.transform = `translate(${dx}px,${dy}px)`;
  };
  d.onpointerup = () => {
    d.onpointermove = d.onpointerup = null;
    d.classList.remove('drag');
    if (Math.abs(dx) + Math.abs(dy) < 3) {
      d.style.transform = '';
      return;
    }
    const r = x => Math.round(x * 2) / 2,
      to = [r(m.base[0] + dx * k), r(m.base[1] - dy * k)];
    (D().shifts ||= {})[m.id] = to;
    touch(false, `Сдвинуто: ${m.title}`);
  };
}

/* ---------- шаг «Помещение» ---------- */
const ROOM = () => ({
  l: 8,
  b: 5,
  h: 2.7,
  doors: [{wall: 'S', at: 0.5, width: 0.9}],
  inlet: {wall: 'W', at: 1.6, width: 0.6},
  obstacles: [],
  items: {},
});
const RN = (path, v, u = 'м') =>
  `<input inputmode="decimal" class="ci" style="width:58px" data-rm="${path}" value="${plain(v, 2)}" aria-label="${path}">${u ? `<span class="un">${u}</span>` : ''}`;
P.room = () => {
  const r = D().room,
    g = S.gen,
    plan = r && g.state === 'ok' ? g.room : null,
    off = approved() ? ' disabled' : '';
  const head = `<div class="ph"><div><h1>Помещение ИТП</h1><p>Размеры, двери и ввод задаёте вы — программа расставляет оборудование схемы внутри и проверяет проходы (СП 510.1325800.2022, табл. Е.2). Оборудование и трубы можно двигать мышью — на плане и в 3D; опоры встанут заново.</p></div>
    ${r ? `<button class="btn" data-rmauto${off}${Object.values(r.items || {}).some(x => x.x != null) ? '' : ' disabled'}>Расставить автоматически</button><button class="btn" data-rmdel${off}>Убрать помещение</button>` : ''}</div>`;
  if (!r)
    return `${head}<section class="card"><div class="cb"><p style="margin:4px 0 12px">Помещение ещё не задано. Без него в комплекте не будет плана, а в задании АР/КР — размеров и проходов.</p>
    <button class="btn pri" data-rmnew${off}>Задать помещение…</button></div></section>`;
  const wallSel = (path, v) => `<select class="ci" data-rs="${path}">${opt2(Object.entries(PIPE_SIDE), v)}</select>`;
  const op = (path, o, name, del) =>
    `<tr><td>${name}</td><td>${wallSel(path + '.wall', o.wall)}</td><td class="r">${RN(path + '.at', o.at)}</td><td class="r">${RN(path + '.width', o.width)}</td><td>${del}</td></tr>`;
  const bad = plan?.problems || [],
    hits = (plan && g.scene?.clash) || [];
  const edit = S.roomEdit,
    doors = r.doors.map(o => `дверь ${WALL_AT[o.wall]}, ${plain(o.width, 2)} м`).join(', ') || 'дверей нет',
    line = `${plain(r.l, 2)} × ${plain(r.b, 2)} × ${plain(r.h, 2)} м · ${doors} · ввод ${WALL_AT[r.inlet.wall]}${r.obstacles.length ? ` · препятствий ${r.obstacles.length}` : ''}`;
  const names = (plan?.items || [])
    .map(
      (x, i) =>
        `<button class="rnm${S.roomHi === x.key ? ' hi' : ''}" data-rn="${esc(x.key)}"><i>${i + 1}</i><span>${esc(x.name)}</span>${x.pos ? `<small>поз. ${esc(x.pos)}</small>` : ''}</button>`,
    )
    .join('');
  return `${head}<section class="card rsum"><div class="bar"><span class="rsl">${esc(line)}</span><span style="flex:1"></span><button class="btn sm" data-redit aria-expanded="${!!edit}">${edit ? 'Свернуть' : 'Размеры и двери'}</button></div>
  ${
    !edit
      ? ''
      : `<div class="redit"><div><h3 class="h3">Размеры в свету</h3><div class="rmd">
      <label>Длина ${RN('l', r.l)}</label><label>Ширина ${RN('b', r.b)}</label><label>Высота ${RN('h', r.h)}</label></div></div>
    <div><h3 class="h3">Двери и ввод <small class="muted">отступ — от левого или нижнего угла стены</small></h3><div class="tw"><table class="itab"><thead><tr><th></th><th>Стена</th><th class="r">Отступ</th><th class="r">Ширина</th><th></th></tr></thead><tbody>
      ${r.doors.map((o, i) => op(`doors.${i}`, o, `Дверь ${i + 1}`, `<button class="link" data-rmx="doors.${i}"${off}>Удалить</button>`)).join('')}${op('inlet', r.inlet, 'Ввод Т1, Т2', '')}</tbody></table></div>
      <button class="btn sm" data-rmadd="door"${off}>Добавить дверь</button></div>
    <div><h3 class="h3">Препятствия <small class="muted">колонны, приямок; от левого нижнего угла</small></h3>${
      r.obstacles.length
        ? `<div class="tw"><table class="itab"><thead><tr><th>Название</th><th class="r">X</th><th class="r">Y</th><th class="r">По X</th><th class="r">По Y</th><th></th></tr></thead><tbody>
      ${r.obstacles.map((o, i) => `<tr><td><input class="ci w" style="width:110px" data-rt="obstacles.${i}.name" value="${esc(o.name)}"></td>${['x', 'y', 'l', 'b'].map(k => `<td class="r">${RN(`obstacles.${i}.${k}`, o[k], '')}</td>`).join('')}<td><button class="link" data-rmx="obstacles.${i}"${off}>Удалить</button></td></tr>`).join('')}</tbody></table></div>`
        : ''
    }
      <button class="btn sm" data-rmadd="col"${off}>Колонна</button> <button class="btn sm" data-rmadd="pit"${off}>Приямок</button></div></div>`
  }</section>
  <section class="card"><div class="bar"><div class="seg" role="group" aria-label="Вид помещения"><button data-rv3="0" class="${S.room3d ? '' : 'on'}">План</button><button data-rv3="1" class="${S.room3d ? 'on' : ''}">3D</button></div><span class="pill ${!plan ? '' : plan.ok ? 'p-ok' : 'p-none'}">${!plan ? 'строится…' : plan.ok ? 'проходы соблюдены' : `нарушений: ${bad.length}`}</span>${plan ? `<span class="pill ${hits.length ? 'p-none' : 'p-ok'}">${hits.length ? `пересечений труб: ${hits.length}` : 'трубы не пересекаются'}</span>` : ''}<span style="flex:1"></span>${S.room3d ? '' : `<label class="sub"><input type="checkbox" id="rmPipes" data-free${S.roomPipes === false ? '' : ' checked'}> трубы</label><span class="sub">трубу тяните поперёк; двойной щелчок по предмету — повернуть</span>${mvCount() ? `<button class="btn sm" data-mvall${off}>Трубы автоматически</button>` : ''}`}</div>
    <div class="rbig"><div>${S.room3d && plan ? v3Html() : `<div class="rplan" id="rplan">${plan ? roomSvg(plan) : ''}</div>`}</div><div class="rnames" role="group" aria-label="Оборудование">${names}</div></div>
    ${bad.map(p => `<div class="chk"><span class="lvl e">Нарушение</span><div>${esc(p.text)}</div><span></span></div>`).join('')}${S.room3d ? '' : hits.map(p => `<div class="chk"><span class="lvl e">Пересечение</span><div>${esc(p.text.replace('Пересечение: ', ''))}</div><span></span></div>`).join('')}</section>
  <section class="card fold"><div class="bar">${foldBtn('rsize', 'Габариты оборудования', `позиций ${plan?.items.length ?? '—'}`, isOpen('rsize', false))}</div>${
    !isOpen('rsize', false)
      ? ''
      : `<div class="tw"><table class="itab"><thead><tr><th class="r">№</th><th>Наименование</th><th class="r">Поз.</th><th class="r">Длина</th><th class="r">Глубина</th><th class="r">Высота</th><th>Источник</th><th></th></tr></thead><tbody>
      ${(plan?.items || []).map((x, i) => `<tr><td class="r">${i + 1}</td><td>${esc(x.name)}</td><td class="r">${esc(x.pos || '—')}</td>${['l', 'b', 'h'].map(k => `<td class="r"><input inputmode="decimal" class="ci" style="width:52px" data-ri="${esc(x.key)}|${k}" value="${plain(x[k], 2)}"${off}></td>`).join('')}<td>${x.src === 'in' ? '<span class="muted">ввод</span>' : x.src === 'cat' ? `<span title="${esc(x.from)}">${esc(x.model)}${x.exact ? '' : '<div class="sub">подходящая, не принята</div>'}</span>` : chip(x.src)}</td><td>${x.manual ? `<button class="link" data-rif="${esc(x.key)}"${off}>Автоместо</button>` : ''}</td></tr>`).join('')}</tbody></table></div>
      <div class="note" style="padding:0 14px 12px">Размеры — по каталогу; без подбора — по подходящей модели. Можно вписать свои, м.</div>`
  }</section>`;
};
const WALL_AT = {S: 'снизу', N: 'сверху', W: 'слева', E: 'справа'};
/** Предмет подсвечен и на плане, и в списке рядом. */
function roomHi(key) {
  const pg = $('#page');
  pg.querySelectorAll('.rnm,.rit').forEach(e => e.classList.toggle('hi', !!key && (e.dataset.rn || e.dataset.rk) === key));
}
/** Трассы труб на плане: цвета — как на схеме. */
function roomPipes(Y) {
  return `<g class="rpipes">${(S.gen.pipes?.rows || [])
    .filter(p => p.route.length > 1)
    .map(
      p =>
        `<polyline points="${p.route.map(([x, y]) => `${x},${Y(y)}`).join(' ')}" stroke="${pipeColor(p.code) || '#666'}"><title>${esc(`${p.code} DN ${p.dn ?? '—'}: ${p.from} → ${p.to}, ${plain(p.plan, 1)} м`)}</title></polyline>`,
    )
    .join('')}${(S.gen.scene?.tubes || [])
    .filter(t => t.tank)
    .map(t => `<polyline points="${t.pts.map(([x, y]) => `${x},${Y(y)}`).join(' ')}" stroke="${pipeColor(t.code) || '#666'}"/>`)
    .join('')}</g>`;
}
/** План в метрах: Y вверх, предметы — перетаскиваемые группы. */
function roomSvg(pl) {
  const r = pl.room,
    m = 1.25,
    W = r.l + 2 * m,
    H = r.b + 2 * m,
    Y = y => r.b - y,
    bad = new Set(pl.problems.flatMap(p => [p.a, p.b]));
  const wall = o =>
    ({
      S: [o.at, 0, o.at + o.width, 0],
      N: [o.at, r.b, o.at + o.width, r.b],
      W: [0, o.at, 0, o.at + o.width],
      E: [r.l, o.at, r.l, o.at + o.width],
    })[o.wall];
  const door = o => {
    const [x0, y0, x1, y1] = wall(o),
      w = o.width,
      v = {S: [0, -w], N: [0, w], W: [-w, 0], E: [w, 0]}[o.wall],
      sw = {S: 0, N: 1, W: 1, E: 0}[o.wall];
    return `<line x1="${x0}" y1="${Y(y0)}" x2="${x1}" y2="${Y(y1)}" class="rgap"/><path d="M${x0} ${Y(y0)}L${x0 + v[0]} ${Y(y0 + v[1])}A${w} ${w} 0 0 ${sw} ${x1} ${Y(y1)}" class="rdoor"/>`;
  };
  const dim = `<text x="${r.l / 2}" y="${r.b + 1.08}" class="rdim">${plain(r.l, 2)} м</text><text transform="translate(${-1.0} ${r.b / 2}) rotate(-90)" class="rdim">${plain(r.b, 2)} м</text>`;
  const inl = (() => {
    const o = r.inlet,
      [x0, y0, x1, y1] = wall(o),
      v = {S: [0, -1], N: [0, 1], W: [-1, 0], E: [1, 0]}[o.wall];
    return [0.25, 0.75]
      .map((t, i) => {
        const x = x0 + (x1 - x0) * t,
          y = y0 + (y1 - y0) * t;
        return `<line x1="${x + v[0] * 0.55}" y1="${Y(y + v[1] * 0.55)}" x2="${x - v[0] * 0.12}" y2="${Y(y - v[1] * 0.12)}" class="rin${i}"/><text x="${x + v[0] * 0.75}" y="${Y(y + v[1] * 0.75) + 0.08}" class="rlab">Т${i + 1}</text>`;
      })
      .join('');
  })();
  const obs = r.obstacles
    .map(
      o =>
        `<g class="robs"><rect x="${o.x}" y="${Y(o.y + o.b)}" width="${o.l}" height="${o.b}"/><path d="M${o.x} ${Y(o.y)}L${o.x + o.l} ${Y(o.y + o.b)}${o.pit ? `M${o.x} ${Y(o.y + o.b)}L${o.x + o.l} ${Y(o.y)}` : ''}"/><title>${esc(o.name)}</title></g>`,
    )
    .join('');
  const gaps = pl.problems
    .filter(p => p.b && p.have >= 0)
    .map(p => {
      const c = k => {
          const i = pl.items.find(x => x.key === k);
          const w = i.rot ? i.b : i.l,
            h = i.rot ? i.l : i.b;
          return [i.x, i.y, i.x + w, i.y + h];
        },
        a = c(p.a),
        b = c(p.b);
      const mid = (a0, a1, b0, b1) =>
          a1 < b0 ? [a1, b0] : b1 < a0 ? [a0, b1] : [(Math.max(a0, b0) + Math.min(a1, b1)) / 2, (Math.max(a0, b0) + Math.min(a1, b1)) / 2],
        [x0, x1] = mid(a[0], a[2], b[0], b[2]),
        [y0, y1] = mid(a[1], a[3], b[1], b[3]);
      return `<line x1="${x0}" y1="${Y(y0)}" x2="${x1}" y2="${Y(y1)}" class="rbad"/><text x="${(x0 + x1) / 2}" y="${Y((y0 + y1) / 2) - 0.07}" class="rbadt">${plain(p.have, 2)}</text>`;
    })
    .join('');
  const items = pl.items
    .map((i, n) =>
      i.x == null
        ? ''
        : (() => {
            const w = i.rot ? i.b : i.l,
              h = i.rot ? i.l : i.b;
            return `<g class="rit k-${i.kind}${bad.has(i.key) ? ' bad' : ''}${i.manual ? ' man' : ''}" data-rk="${esc(i.key)}" transform="translate(${i.x} ${Y(i.y + h)})"><rect width="${w}" height="${h}" rx=".03"/>${i.kind === 'tank' ? `<circle cx="${w / 2}" cy="${h / 2}" r="${w / 2}"/>` : ''}<text x="${w / 2}" y="${h / 2 + 0.09}">${n + 1}</text><title>${n + 1}. ${esc(i.name)} — ${plain(i.l, 2)}×${plain(i.b, 2)} м</title></g>`;
          })(),
    )
    .join('');
  return `<svg viewBox="${-m} ${-m} ${W} ${H}" class="rsvg" role="img" aria-label="План помещения ИТП"><rect x="-.2" y="-.2" width="${r.l + 0.4}" height="${r.b + 0.4}" class="rwall"/><rect width="${r.l}" height="${r.b}" class="rfloor"/>${pl.doors.map(z => `<rect x="${z[0]}" y="${Y(z[3])}" width="${z[2] - z[0]}" height="${z[3] - z[1]}" class="rzone"/>`).join('')}${r.doors.map(door).join('')}${inl}${obs}${S.roomPipes === false || approved() ? '' : mvPlan(Y)}${items}${S.roomPipes === false ? '' : roomPipes(Y) + mvHolds(Y) + (S.gen.scene?.clash || []).map(c => `<circle class="rhit" cx="${c.at[0]}" cy="${Y(c.at[1])}" r=".16"/>`).join('')}${gaps}${dim}</svg>`;
}
/** Перед ручной правкой остальные предметы закрепляются там, где стоят: иначе автоматика переставит их заново. */
function pinRoom() {
  for (const x of S.gen.room?.items || []) if (x.x != null) Object.assign(roomItem(x.key), {x: x.x, y: x.y, rot: x.rot});
}
function roomItem(key) {
  const r = D().room;
  return ((r.items ||= {})[key] ||= {});
}
function bindRoom(pg) {
  pg.querySelectorAll('[data-rv3]').forEach(b => {
    b.onclick = () => {
      S.room3d = b.dataset.rv3 === '1';
      renderPage();
    };
  });
  v3Mount();
  const ed = pg.querySelector('[data-redit]');
  if (ed)
    ed.onclick = () => {
      S.roomEdit = !S.roomEdit;
      renderPage();
    };
  pg.querySelectorAll('.rnm,.rit').forEach(e => {
    const key = e.dataset.rn || e.dataset.rk;
    e.addEventListener('mouseenter', () => roomHi(key));
    e.addEventListener('mouseleave', () => roomHi(S.roomHi));
  });
  pg.querySelectorAll('.rnm').forEach(e => {
    e.onfocus = () => roomHi(e.dataset.rn);
    e.onclick = () => {
      const key = e.dataset.rn;
      S.roomHi = S.roomHi === key ? null : key;
      roomHi(S.roomHi);
      const it = S.room3d && S.gen.scene?.items.find(x => x.key === key);
      if (it) v3Select({item: it});
    };
  });
  roomHi(S.roomHi);
  const rp = $('#rmPipes');
  if (rp)
    rp.onchange = () => {
      S.roomPipes = rp.checked;
      renderPage();
    };
  const ma = pg.querySelector('.bar [data-mvall]');
  if (ma) ma.onclick = mvAutoAll;
  const nm = $('[data-rmnew]');
  if (nm)
    nm.onclick = () => {
      D().room = ROOM();
      S.roomEdit = true;
      touch(true, 'Задано помещение ИТП');
    };
  const dl = $('[data-rmdel]');
  if (dl)
    dl.onclick = () => {
      D().room = null;
      touch(true, 'Помещение ИТП убрано');
    };
  const au = $('[data-rmauto]');
  if (au)
    au.onclick = () => {
      for (const k of Object.keys(D().room.items)) {
        const i = D().room.items[k];
        delete i.x;
        delete i.y;
        delete i.rot;
        if (!Object.keys(i).length) delete D().room.items[k];
      }
      touch(true, 'Расстановка — автоматически');
    };
  const set = (path, v) => setPathOn(D().room, path, v);
  pg.querySelectorAll('[data-rm]').forEach(e => {
    e.onchange = () => {
      const v = parseQty(e.value, 'м'),
        p = e.dataset.rm,
        pos = !/\.(at|x|y)$/.test(p);
      if (v === null || v < 0 || (pos && !v) || v > 100) {
        bad(e);
        return;
      }
      set(p, +v.toFixed(3));
      touch(true);
    };
  });
  pg.querySelectorAll('[data-rs],[data-rt]').forEach(e => {
    e.onchange = () => {
      set(e.dataset.rs || e.dataset.rt, e.value);
      touch(true);
    };
  });
  pg.querySelectorAll('[data-rmx]').forEach(e => {
    e.onclick = () => {
      const [k, i] = e.dataset.rmx.split('.');
      D().room[k].splice(+i, 1);
      touch(true);
    };
  });
  pg.querySelectorAll('[data-rmadd]').forEach(e => {
    e.onclick = () => {
      const r = D().room,
        k = e.dataset.rmadd;
      if (k === 'door') r.doors.push({wall: 'E', at: 0.5, width: 0.9});
      else if (k === 'pit') r.obstacles.push({name: 'Приямок', x: +(r.l - 0.7).toFixed(2), y: 0.2, l: 0.5, b: 0.5, pit: true});
      else r.obstacles.push({name: 'Колонна', x: +(r.l / 2).toFixed(2), y: +(r.b / 2).toFixed(2), l: 0.4, b: 0.4, pit: false});
      touch(true);
    };
  });
  pg.querySelectorAll('[data-ri]').forEach(e => {
    e.onchange = () => {
      const [key, k] = e.dataset.ri.split('|'),
        v = parseQty(e.value, 'м');
      if (v === null || v <= 0 || v > 20) {
        bad(e);
        return;
      }
      roomItem(key)[k] = +v.toFixed(3);
      touch(true, 'Габариты на плане');
    };
  });
  pg.querySelectorAll('[data-rif]').forEach(e => {
    e.onclick = () => {
      const i = D().room.items[e.dataset.rif];
      if (i) {
        delete i.x;
        delete i.y;
        delete i.rot;
      }
      touch(true, 'Место предмета — автоматически');
    };
  });
  const svg = pg.querySelector('.rsvg');
  if (!svg || approved()) return;
  mvBindPlan(svg);
  const plan = S.gen.room,
    r = plan.room;
  svg.querySelectorAll('[data-rk]').forEach(g => {
    const it = plan.items.find(x => x.key === g.dataset.rk),
      w = it.rot ? it.b : it.l,
      h = it.rot ? it.l : it.b;
    g.ondblclick = () => mvTurn(it);
    g.onpointerdown = e => {
      if (e.button) return;
      e.preventDefault();
      g.setPointerCapture(e.pointerId);
      const k = 1 / svg.getScreenCTM().a,
        x0 = e.clientX,
        y0 = e.clientY;
      let x = it.x,
        y = it.y,
        mv = false;
      g.onpointermove = ev => {
        const dx = (ev.clientX - x0) * k,
          dy = -(ev.clientY - y0) * k;
        if (!mv && Math.hypot(dx, dy) < 0.04) return;
        mv = true;
        x = Math.min(r.l - w, Math.max(0, Math.round((it.x + dx) * 20) / 20));
        y = Math.min(r.b - h, Math.max(0, Math.round((it.y + dy) * 20) / 20));
        g.setAttribute('transform', `translate(${x} ${r.b - y - h})`);
        g.classList.add('drag');
      };
      g.onpointerup = () => {
        g.onpointermove = g.onpointerup = null;
        g.classList.remove('drag');
        if (!mv) return;
        mvItem(it, x, y);
      };
    };
  });
}
