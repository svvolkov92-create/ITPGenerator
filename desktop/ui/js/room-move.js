/* Перенос оборудования и труб — на плане и в 3D. Трассу правит экран, концы и соседей подтягивает движок. */
'use strict';
const MV_STEP = 0.05; // шаг переноса, м
const MV_AXIS = ['X', 'Y', 'Z'];
const mvAxis = (a, b) => [0, 1, 2].reduce((m, k) => (Math.abs(a[k] - b[k]) > Math.abs(a[m] - b[m]) ? k : m), 0);
const mvSame = (a, b) => a.every((v, k) => Math.abs(v - b[k]) < 0.004);
const mvRound = p => p.map(v => +v.toFixed(2));
/** Без нулевых отрезков и лишних точек на прямой. */
function mvTidy(pts) {
  const out = [];
  for (const p of pts) {
    if (out.length && mvSame(out.at(-1), p)) continue;
    const [q, r] = [out.at(-1), out.at(-2)];
    if (r && [0, 1, 2].some(ax => [0, 1, 2].every(k => k === ax || (Math.abs(r[k] - q[k]) < 0.004 && Math.abs(q[k] - p[k]) < 0.004))))
      out.pop();
    out.push(p);
  }
  return out;
}
/** Что под точкой p (план, м): отрезок трассы, который можно двигать. Выход сквозь стену — отдельный отрезок. */
function mvFind(tube, p) {
  let best = null;
  const near = (a, b, x) => {
    const d = Math.hypot(...[0, 1, 2].map(k => Math.max(Math.min(a[k], b[k]) - p[k], p[k] - Math.max(a[k], b[k]), 0)));
    if (!best || d < best.d - 1e-6) best = {...x, d, a, b, axis: mvAxis(a, b)};
  };
  for (const s of tube.secs || []) {
    s.pts.forEach((q, i) => i && near(s.pts[i - 1], q, {sec: s, i: i - 1}));
    s.ends.forEach((e, k) => {
      if (e.kind === 'exit')
        near(k ? s.pts.at(-1) : tube.pts[0], k ? tube.pts.at(-1) : s.pts[0], {sec: s, i: k ? s.pts.length - 1 : -1, wall: true});
    });
  }
  // насос, патрубок теплообменника — двигаются вместе с оборудованием
  tube.pts.forEach((q, i) => i && near(tube.pts[i - 1], q, {fixed: true}));
  return best && !best.fixed && best.d < 0.3 ? best : null;
}
/** Отрезок seg трубы сдвинут вдоль оси ax на v метров: новые точки и новые места узлов на концах. */
function mvShift(tube, seg, ax, v) {
  const pts = seg.sec.pts.map(p => [...p]),
    n = pts.length,
    nodes = {},
    move = p => p.map((x, k) => (k === ax ? x + v : x));
  /** Конец отрезка едет вместе с трубой: тройник — куда угодно, врезка — вдоль своей трубы, выход — вдоль стены. */
  const goes = side => {
    const e = seg.sec.ends[side],
      at = side ? pts[n - 1] : pts[0],
      face = side ? tube.pts.at(-1) : tube.pts[0];
    if (e.kind === 'tee' || (e.kind === 'tap' && e.axis === ax)) nodes[e.key] = mvRound(move(at));
    else if (e.kind === 'exit' && mvAxis(face, at) !== ax) nodes[e.key] = mvRound(move(face));
    else return false;
    return true;
  };
  let out;
  if (seg.wall) {
    const side = seg.i < 0 ? 0 : 1;
    if (!goes(side)) return null;
    out = side ? [...pts, move(pts[n - 1])] : [move(pts[0]), ...pts];
  } else {
    const {i} = seg,
      head = i === 0 && goes(0) ? [] : pts.slice(0, i + 1),
      tail = i === n - 2 && goes(1) ? [] : pts.slice(i + 1);
    out = [...head, move(pts[i]), move(pts[i + 1]), ...tail];
  }
  return {pts: mvTidy(out.map(mvRound)), nodes};
}
/** Насколько отрезок можно сдвинуть вдоль оси, не выходя из помещения. */
function mvClamp(seg, ax, v) {
  const r = S.gen.room.room,
    hi = [r.l, r.b, r.h][ax] - 0.05,
    now = seg.a[ax];
  return Math.min(hi - now, Math.max(0.05 - now, v));
}
/** Сдвиг с шагом 5 см: новая координата кратна шагу. */
const mvSnap = (seg, ax, v) => mvClamp(seg, ax, +(Math.round((seg.a[ax] + v) / MV_STEP) * MV_STEP - seg.a[ax]).toFixed(3));
const mvName = t =>
  t.tank ? `подводка к ${t.tank.endsWith('.upd') ? 'установке давления' : 'баку'} ${t.tank.split('.')[0]}` : `${t.code} DN ${t.dn}`;
const mvPipes = () => (D().room.pipes ||= {});
const mvNodes = () => (D().room.nodes ||= {});
function mvSave(tube, seg, ax, v) {
  const to = Math.abs(v) > 0.004 && mvShift(tube, seg, ax, v);
  if (!to || to.pts.length < 2 || approved()) return false;
  (mvPipes()[tube.move] ||= {})[seg.sec.n] = to.pts;
  Object.assign(mvNodes(), to.nodes);
  if (V3.sel?.tube?.move === tube.move) {
    const go = p => p.map((x, k) => (k === ax ? x + v : x)); // карточка останется на том же отрезке
    V3.sel.seg = {...seg, a: go(seg.a), b: go(seg.b)};
  }
  touch(false, `Сдвинута труба: ${mvName(tube)}`);
  return true;
}
/** Трасса как сейчас — закреплена: другие сдвиги её больше не изменят. */
function mvPin(tubes, why) {
  for (const t of tubes) for (const s of t.secs || []) if (s.pts.length > 1) (mvPipes()[t.move] ||= {})[s.n] = s.pts;
  touch(false, why);
}
function mvAuto(tube) {
  delete mvPipes()[tube.move];
  for (const s of tube.secs) for (const e of s.ends) delete mvNodes()[e.key];
  touch(false, `Трасса автоматически: ${mvName(tube)}`);
}
function mvAutoAll() {
  D().room.pipes = {};
  D().room.nodes = {};
  touch(false, 'Трассы труб: все автоматически');
}
const mvCount = () => Object.keys(D().room?.pipes || {}).length;
function mvItem(it, x, y, rot = it.rot, why = 'Сдвинуто') {
  const r = S.gen.room.room,
    w = rot ? it.b : it.l,
    h = rot ? it.l : it.b,
    lim = (v, hi) => +Math.max(0, Math.min(hi, v)).toFixed(3);
  pinRoom();
  Object.assign(roomItem(it.key), {x: lim(x, r.l - w), y: lim(y, r.b - h), rot});
  touch(false, `${why}: ${it.name}`);
}
function mvTurn(it) {
  const w = it.rot ? it.b : it.l,
    h = it.rot ? it.l : it.b;
  mvItem(it, it.x + w / 2 - h / 2, it.y + h / 2 - w / 2, !it.rot, 'Повёрнуто');
}

/* ---------- план ---------- */
/** Невидимые широкие полосы над трубами — за них тянут; Y — переворот оси. */
function mvPlan(Y) {
  const out = [];
  (S.gen.scene?.tubes || []).forEach((t, n) => {
    for (const s of t.secs || []) {
      const all = s.pts.map((p, i) => i && [s.pts[i - 1], p]).filter(Boolean);
      if (s.ends[0].kind === 'exit') all.push([t.pts[0], s.pts[0]]);
      if (s.ends[1].kind === 'exit') all.push([s.pts.at(-1), t.pts.at(-1)]);
      for (const [a, b] of all) {
        const ax = mvAxis(a, b);
        if (ax === 2) continue;
        const mid = a.map((v, k) => (v + b[k]) / 2);
        out.push(
          `<line class="rseg ax${ax}" data-mt="${n}" data-at="${mid}" x1="${a[0]}" y1="${Y(a[1])}" x2="${b[0]}" y2="${Y(b[1])}"><title>${esc(`${mvName(t)}, отметка ${plain(a[2], 2)} м${t.manual ? ' — сдвинута вручную' : ''} — тяните поперёк`)}</title></line>`,
        );
      }
    }
  });
  return out.join('');
}
/** Опоры на плане: подвес — кружок, стойка — квадрат, кронштейн — треугольник. */
function mvHolds(Y) {
  return `<g class="rhold">${(S.gen.scene?.supports || [])
    .map(({at: [x, y], kind, tight}) => {
      const q = Y(y),
        s = 0.05,
        c = tight ? ' class="bad"' : '';
      return kind === 'floor'
        ? `<rect${c} x="${x - s}" y="${q - s}" width="${2 * s}" height="${2 * s}"/>`
        : kind === 'wall'
          ? `<path${c} d="M${x - s} ${q + s}h${2 * s}L${x} ${q - s}z"/>`
          : `<circle${c} cx="${x}" cy="${q}" r="${s}"/>`;
    })
    .join('')}</g>`;
}
function mvBindPlan(svg) {
  const Y = y => S.gen.room.room.b - y;
  svg.querySelectorAll('[data-mt]').forEach(g => {
    const tube = S.gen.scene.tubes[+g.dataset.mt],
      seg = mvFind(tube, g.dataset.at.split(',').map(Number));
    if (!seg) return g.remove();
    const ax = seg.axis === 0 ? 1 : 0;
    g.onpointerdown = e => {
      if (e.button) return;
      e.preventDefault();
      g.setPointerCapture(e.pointerId);
      const k = 1 / svg.getScreenCTM().a,
        ghost = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
      let v = 0;
      ghost.setAttribute('class', 'rghost');
      svg.append(ghost);
      g.onpointermove = ev => {
        const d = ax ? -(ev.clientY - e.clientY) * k : (ev.clientX - e.clientX) * k;
        v = Math.abs(d) < 0.03 ? 0 : mvSnap(seg, ax, d);
        const to = v && mvShift(tube, seg, ax, v);
        ghost.setAttribute('points', to ? to.pts.map(p => `${p[0]},${Y(p[1])}`).join(' ') : '');
      };
      g.onpointerup = g.onpointercancel = ev => {
        g.onpointermove = g.onpointerup = g.onpointercancel = null;
        if (ev.type !== 'pointerup' || !mvSave(tube, seg, ax, v)) ghost.remove();
      };
    };
  });
}

/* ---------- 3D ---------- */
/** Луч из-под указателя. */
function mvRay(e) {
  const T = V3.T,
    b = V3.r.domElement.getBoundingClientRect(),
    ray = new T.Raycaster();
  ray.setFromCamera(new T.Vector2(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2), V3.cam);
  return ray;
}
function mvGhost(pts, od, group = 'ghost') {
  const T = V3.T;
  if (V3[group]) {
    V3.root.remove(V3[group]);
    v3Free(V3[group]);
  }
  V3[group] = null;
  if (!pts) return;
  const g = (V3[group] = new T.Group()),
    m = v3Mat(0xe8731a, {opacity: group === 'ghost' ? 0.85 : 0.45});
  m.depthTest = group !== 'ghost';
  V3.root.add(g);
  pts.forEach((p, i) => i && v3Rod(v3p(...pts[i - 1]), v3p(...p), od / 2000 + 0.012, m, g));
}
const mvTip = (at, html) => {
  V3.tip = html ? [{at, html, cls: 'dim'}] : [];
  v3Draw();
};
/** Начало переноса: предмет едет по полу, труба — поперёк себя, по горизонтали или по высоте. */
function mvStart(e) {
  if (e.button || !v3opt().move || approved()) return;
  const hit = v3Hit(e);
  if (!hit || !(hit.item || hit.tube)) return;
  const el = V3.r.domElement;
  V3.ctl.enabled = false; // иначе вместе с предметом повернётся вид
  el.setPointerCapture(e.pointerId);
  const go = hit.item ? mvDragItem(e, hit) : mvDragTube(e, hit);
  const end = ev => {
    el.removeEventListener('pointermove', go.move);
    el.removeEventListener('pointerup', end);
    el.removeEventListener('pointercancel', end);
    V3.ctl.enabled = true;
    mvTip();
    go.end(ev.type === 'pointerup');
  };
  el.addEventListener('pointermove', go.move);
  el.addEventListener('pointerup', end);
  el.addEventListener('pointercancel', end);
}
function mvDragItem(e, hit) {
  const T = V3.T,
    it = hit.item,
    r = S.gen.room.room,
    w = it.rot ? it.b : it.l,
    h = it.rot ? it.l : it.b,
    floor = new T.Plane(new T.Vector3(0, 1, 0), -hit.point.y),
    from = hit.point.clone(),
    at = new T.Vector3(),
    snap = (v, hi) => Math.max(0, Math.min(hi, Math.round(v / MV_STEP) * MV_STEP));
  let x = it.x,
    y = it.y,
    on = false;
  return {
    move(ev) {
      if (!on && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < 4) return;
      if (!mvRay(ev).ray.intersectPlane(floor, at)) return;
      on = true;
      x = snap(it.x + at.x - from.x, r.l - w);
      y = snap(it.y - (at.z - from.z), r.b - h);
      hit.group.position.copy(v3p(x + w / 2, y + h / 2, 0));
      mvTip(v3p(x + w / 2, y + h / 2, it.z + it.h + 0.3), `до стен: слева ${plain(x, 2)}, снизу ${plain(y, 2)} м`);
    },
    end(ok) {
      if (ok && on && (x !== it.x || y !== it.y)) mvItem(it, x, y);
      else {
        hit.group.position.copy(v3p(it.x + w / 2, it.y + h / 2, 0));
        v3Draw();
      }
    },
  };
}
function mvDragTube(e, hit) {
  const {tube} = hit,
    p = [hit.point.x, -hit.point.z, hit.point.y],
    seg = tube.spare ? null : mvFind(tube, p),
    el = V3.r.domElement;
  /** Ось плана на экране: сколько пикселей в метре и куда. */
  const screen = k => {
    const q = [...p];
    q[k] += 0.2;
    const [a, b] = [hit.point, v3p(...q)].map(x => x.clone().project(V3.cam));
    return [((b.x - a.x) * el.clientWidth) / 0.4, ((a.y - b.y) * el.clientHeight) / 0.4];
  };
  let ax = -1,
    dir = null,
    v = 0;
  return {
    move(ev) {
      const d = [ev.clientX - e.clientX, ev.clientY - e.clientY];
      if (ax < 0) {
        if (Math.hypot(...d) < 6) return;
        if (!seg) return toast('Этот отрезок закреплён на оборудовании — сдвиньте само оборудование');
        const pick = [0, 1, 2]
          .filter(k => k !== seg.axis)
          .map(k => [k, screen(k)])
          .filter(([, s]) => Math.hypot(...s) > 12)
          .map(([k, s]) => [k, s, Math.abs(d[0] * s[0] + d[1] * s[1]) / Math.hypot(...s)])
          .sort((a, b) => b[2] - a[2])[0];
        if (!pick) return;
        [ax, dir] = pick;
      }
      v = mvSnap(seg, ax, (d[0] * dir[0] + d[1] * dir[1]) / (dir[0] ** 2 + dir[1] ** 2));
      const to = mvShift(tube, seg, ax, v);
      mvGhost(to?.pts, tube.od);
      const q = [...p];
      q[ax] += v;
      mvTip(
        v3p(...q),
        !to
          ? 'сюда нельзя: труба выходит сквозь стену'
          : `${ax === 2 ? 'отметка' : MV_AXIS[ax]} ${plain(seg.a[ax] + v, 2)} м (${v > 0 ? '+' : ''}${plain(v, 2)})`,
      );
    },
    end(ok) {
      if (ok && ax >= 0 && mvSave(tube, seg, ax, v)) return;
      mvGhost();
      v3Draw();
    },
  };
}
/** Поля карточки: место предмета или отрезка трубы числом. */
function mvFields(sel) {
  if (approved()) return '';
  const inp = (k, name, v) =>
    `<div><label>${name}, м</label><input inputmode="decimal" class="ci" data-mv="${k}" value="${plain(v, 2)}"></div>`;
  if (sel.item) {
    const man = S.gen.room.items.find(i => i.key === sel.item.key)?.manual;
    return `<div class="mvf">${inp(0, 'От левой стены', sel.item.x)}${inp(1, 'От нижней стены', sel.item.y)}</div><button class="btn sm" data-mvturn>Повернуть</button>${man ? '<button class="btn sm" data-mvauto>Автоместо</button>' : ''}`;
  }
  const {tube, seg} = sel;
  if (!tube?.secs || tube.spare) return '';
  const f = seg
    ? `<div class="mvf">${[0, 1, 2]
        .filter(k => k !== seg.axis)
        .map(k => inp(k, ['От левой стены', 'От нижней стены', 'Отметка оси'][k], seg.a[k]))
        .join('')}</div>`
    : '<p>Отрезок закреплён на оборудовании и двигается вместе с ним.</p>';
  return `${f}${tube.manual ? '<button class="btn sm" data-mvauto>Вернуть автоматическую</button>' : '<button class="btn sm" data-mvpin title="Другие сдвиги эту трубу больше не изменят">Закрепить трассу</button>'}`;
}
function mvBindCard(c) {
  const {item, tube, seg} = V3.sel || {};
  c.querySelectorAll('[data-mv]').forEach(e => {
    e.onchange = () => {
      const v = parseQty(e.value, 'м'),
        k = +e.dataset.mv;
      if (v === null || v < 0 || v > 100) return bad(e);
      if (item) mvItem(item, k ? item.x : v, k ? v : item.y);
      else if (!mvSave(tube, seg, k, mvClamp(seg, k, v - seg.a[k]))) {
        toast('Так сдвинуть нельзя: труба выходит сквозь стену');
        e.value = plain(seg.a[k], 2);
      }
    };
  });
  const on = (q, f) => {
    const b = c.querySelector(q);
    if (b) b.onclick = f;
  };
  on('[data-mvturn]', () => mvTurn(item));
  on('[data-mvpin]', () => mvPin([tube], `Трасса закреплена: ${mvName(tube)}`));
  on('[data-mvauto]', () => {
    if (tube) return mvAuto(tube);
    const i = roomItem(item.key);
    for (const k of ['x', 'y', 'rot']) delete i[k];
    touch(false, `Место автоматически: ${item.name}`);
  });
}
