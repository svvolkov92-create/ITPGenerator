/* Помещение ИТП в 3D: оборудование по габаритам каталога, трубы с отметками. Геометрия — из S.gen.scene. */
'use strict';
/* ---------- 3D-вид помещения ---------- */
// Один холст на всё время работы: при перерисовке страницы он переезжает в новое место, ракурс сохраняется.
const V3 = {T: null, r: null, cam: null, ctl: null, scene: null, root: null, box: null, data: null, sel: null, labels: [], fail: ''};
const V3_VIEW = {iso: 'Общий вид', top: 'Сверху', front: 'Спереди', side: 'Сбоку'};
const V3_OPT = {iso: 'Изоляция', dim: 'Размеры', wall: 'Стены', fit: 'Арматура', hold: 'Опоры', zone: 'Зоны обслуживания'};
const v3opt = () => (S.v3 ||= {iso: false, dim: false, wall: true, fit: true, hold: true, zone: false, full: false});
const V3_KIND = {hx: 0x6f8fa8, pump: 0x3f7d5a, tank: 0xb5473a, panel: 0x8a8f96, inlet: 0x8c7a5b, makeup: 0x8c7a5b};

function v3Html() {
  const o = v3opt();
  return `<div class="v3" id="v3"><div class="v3bar"><div class="seg">${Object.entries(V3_VIEW)
    .map(([k, n]) => `<button data-v3v="${k}">${n}</button>`)
    .join('')}</div>${Object.entries(V3_OPT)
    .map(([k, n]) => `<label class="lyr"><input type="checkbox" data-v3o="${k}"${o[k] ? ' checked' : ''}> ${n}</label>`)
    .join('')}<span style="flex:1"></span><button class="btn sm" data-v3full>${o.full ? 'Свернуть' : 'На весь экран'}</button></div>
    <div class="v3host" id="v3host"><div class="v3lab" id="v3lab"></div><div class="v3card" id="v3card" hidden></div></div>
    <div class="note v3note">Левая кнопка — вращать, правая — сдвинуть, колесо — ближе. Щелчок по предмету или трубе — параметры и размеры. Двигать оборудование — на плане. Трассы предварительные. Арматура — в каталожной длине; красная не помещается на прямой трубе. Полупрозрачное оборудование — без модели, размеры приняты.</div>${v3Notes()}</div>`;
}

/** Что в помещении не сходится: трубы в проходах и участки, где арматуре мало места. */
function v3Notes() {
  const s = S.gen.scene,
    list = [...(s?.low || []), ...(s?.tight || [])];
  if (!list.length) return '';
  const rows = list.map(x => `<li><button class="lnk" data-v3tube="${x.run}">${esc(x.text)}</button></li>`).join('');
  return `<details class="v3todo"${list.length < 6 ? ' open' : ''}><summary>Проверить при компоновке: ${list.length}</summary><ul>${rows}</ul><p class="note">Трассы и места опор — предварительные. Раздвиньте оборудование на плане или задайте помещение больше.</p></details>`;
}

async function v3Mount() {
  const host = $('#v3host');
  if (!host) return;
  $('#v3').classList.toggle('full', v3opt().full);
  if (!V3.T && !V3.fail) {
    try {
      const [T, C] = await Promise.all([import('three'), import('../vendor/three/OrbitControls.js')]);
      v3Init(T, C.OrbitControls);
    } catch (e) {
      V3.fail = e.message || String(e);
    }
  }
  const now = $('#v3host'); // пока грузилась библиотека, страницу могли перерисовать
  if (!now) return;
  if (V3.fail) {
    now.innerHTML = `<p class="muted" style="padding:16px">3D-вид не открылся: ${esc(V3.fail)}. Нужна поддержка WebGL — проверьте драйвер видеокарты. План работает как прежде.</p>`;
    return;
  }
  now.prepend(V3.r.domElement);
  V3.obs.disconnect();
  V3.obs.observe(now);
  if (V3.data !== S.gen.scene) v3Build();
  else v3Resize();
  v3Bind();
}

function v3Init(T, OrbitControls) {
  V3.r = new T.WebGLRenderer({antialias: true, preserveDrawingBuffer: true});
  V3.r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  V3.T = T;
  V3.cam = new T.PerspectiveCamera(42, 1.5, 0.05, 200);
  V3.scene = new T.Scene();
  V3.scene.add(new T.HemisphereLight(0xffffff, 0x9a948a, 2.1));
  const sun = new T.DirectionalLight(0xffffff, 1.9);
  sun.position.set(4, 9, 6);
  V3.scene.add(sun);
  V3.ctl = new OrbitControls(V3.cam, V3.r.domElement);
  V3.ctl.maxPolarAngle = Math.PI * 0.55;
  V3.ctl.addEventListener('change', v3Draw);
  V3.obs = new ResizeObserver(v3Resize);
  let down = null;
  const el = V3.r.domElement;
  el.addEventListener('pointerdown', e => {
    down = [e.clientX, e.clientY];
  });
  el.addEventListener('pointerup', e => {
    if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 4 && !e.button) v3Pick(e);
    down = null;
  });
}

/* ---------- построение ---------- */
const v3p = (x, y, z) => new V3.T.Vector3(x, z, -y); // план: X вправо, Y вверх, Z — отметка
function v3Mat(color, o = {}) {
  const {side, opacity = 1, metal = 0.1} = o;
  return new V3.T.MeshStandardMaterial({
    color,
    roughness: 0.62,
    metalness: metal,
    side: side ?? V3.T.FrontSide,
    transparent: opacity < 1,
    opacity,
    depthWrite: opacity === 1,
  });
}
function v3Mesh(geo, mat, at, to = V3.root) {
  const m = new V3.T.Mesh(geo, mat);
  if (at) m.position.copy(at);
  to.add(m);
  return m;
}
/** Цилиндр между двумя точками сцены. */
function v3Rod(a, b, r, mat, to = V3.root, r2 = r) {
  const d = b.clone().sub(a),
    m = v3Mesh(new V3.T.CylinderGeometry(r2, r, d.length(), 20), mat, a.clone().add(b).multiplyScalar(0.5), to);
  m.quaternion.setFromUnitVectors(new V3.T.Vector3(0, 1, 0), d.normalize());
  return m;
}
function v3Free(o) {
  o.traverse(x => {
    x.geometry?.dispose();
    for (const m of [x.material].flat()) m?.dispose();
  });
}

function v3Build() {
  const T = V3.T,
    s = S.gen.scene,
    plan = S.gen.room;
  if (V3.root) {
    V3.scene.remove(V3.root);
    v3Free(V3.root);
  }
  V3.root = new T.Group();
  V3.scene.add(V3.root);
  V3.data = s;
  V3.labels = [];
  V3.pick = [];
  if (!s || !plan) return v3Draw();
  const r = plan.room,
    key = `${r.l}×${r.b}×${r.h}`;
  v3Room(r);
  const bad = new Set(plan.problems.flatMap(p => [p.a, p.b]));
  s.items.forEach((it, i) => v3Item(it, i + 1, bad.has(it.key)));
  s.tubes.forEach(v3Tube);
  v3Holds(s.supports, r);
  v3Zones(s.zones);
  V3.dims = new T.Group();
  V3.root.add(V3.dims);
  if (V3.box !== key) {
    V3.box = key;
    v3Look('iso');
  }
  v3Options();
  v3Resize();
}

function v3Room(r) {
  const T = V3.T,
    line = new T.LineBasicMaterial({color: 0x9b968c}),
    walls = new T.Group();
  walls.name = 'wall';
  V3.root.add(walls);
  const floor = v3Mesh(new T.PlaneGeometry(r.l, r.b), v3Mat(0xd9d5cc), v3p(r.l / 2, r.b / 2, 0));
  floor.rotation.x = -Math.PI / 2;
  const grid = [];
  for (let x = 1; x < r.l; x++) grid.push(v3p(x, 0, 0.003), v3p(x, r.b, 0.003));
  for (let y = 1; y < r.b; y++) grid.push(v3p(0, y, 0.003), v3p(r.l, y, 0.003));
  if (grid.length) V3.root.add(new T.LineSegments(new T.BufferGeometry().setFromPoints(grid), new T.LineBasicMaterial({color: 0xbdb8ad})));
  // стены видны только изнутри: ближняя к глазу сама не мешает
  const DOOR = Math.min(2, r.h - 0.1),
    side = {
      S: [0, 0, 1, 0, r.l, 0],
      N: [r.l, r.b, -1, 0, r.l, Math.PI],
      W: [0, r.b, 0, -1, r.b, -Math.PI / 2],
      E: [r.l, 0, 0, 1, r.b, Math.PI / 2],
    };
  for (const [w, [x0, y0, dx, dy, len, turn]] of Object.entries(side)) {
    const mat = v3Mat(0xece9e2);
    const piece = (a, b, z0, z1) => {
      if (b - a < 0.01 || z1 - z0 < 0.01) return;
      const m = v3Mesh(
        new T.PlaneGeometry(b - a, z1 - z0),
        mat,
        v3p(x0 + (dx * (a + b)) / 2, y0 + (dy * (a + b)) / 2, (z0 + z1) / 2),
        walls,
      );
      m.rotation.y = turn + Math.PI; // лицом внутрь
    };
    const back = w === 'N' || w === 'W',
      holes = r.doors
        .filter(d => d.wall === w)
        .map(d => (back ? [len - d.at - d.width, len - d.at] : [d.at, d.at + d.width]))
        .sort((a, b) => a[0] - b[0]);
    let c = 0;
    for (const [a, b] of holes) {
      piece(c, a, 0, r.h);
      piece(a, b, DOOR, r.h);
      c = Math.max(c, b);
    }
    piece(c, len, 0, r.h);
  }
  const box = new T.EdgesGeometry(new T.BoxGeometry(r.l, r.h, r.b));
  const edges = new T.LineSegments(box, line);
  edges.position.copy(v3p(r.l / 2, r.b / 2, r.h / 2));
  walls.add(edges);
  for (const o of r.obstacles) {
    const h = o.pit ? 0.01 : r.h;
    v3Mesh(new T.BoxGeometry(o.l, h, o.b), v3Mat(o.pit ? 0x6b675f : 0xc7c1b4), v3p(o.x + o.l / 2, o.y + o.b / 2, h / 2 + 0.002));
  }
}

/** Предмет: группа в своих осях — X вдоль длины, Z поперёк, Y вверх; начало — середина основания. */
function v3Item(it, n, bad) {
  const T = V3.T,
    g = new T.Group(),
    w = it.rot ? it.b : it.l,
    d = it.rot ? it.l : it.b;
  g.position.copy(v3p(it.x + w / 2, it.y + d / 2, 0));
  if (it.rot) g.rotation.y = Math.PI / 2;
  g.userData = {item: it};
  V3.root.add(g);
  V3.pick.push(g);
  const col = bad ? 0xc0392b : V3_KIND[it.kind],
    see = it.src === 'pre' && it.kind !== 'panel' ? {opacity: 0.45} : {}, // размеры — допущение: предмет полупрозрачный
    m = v3Mat(col, see),
    steel = v3Mat(0xb9bcc0, {metal: 0.5, ...see});
  const box = (l, h, b, x, y, z, mat = m) => v3Mesh(new T.BoxGeometry(l, h, b), mat, new T.Vector3(x, y, z), g);
  const P = (x, y, z) => new T.Vector3(x, y, z);
  const {l, b, h} = it;
  if (it.kind === 'hx') {
    const f = it.front ? 1 : -1,
      t = Math.min(0.03, l * 0.08),
      pack = l * 0.55;
    box(t, h, b, (f * (l - t)) / 2, h / 2, 0); // неподвижная плита с патрубками
    box(t, h * 0.94, b, f * (l / 2 - t * 1.5 - pack), h * 0.47, 0);
    const step = Math.max(0.012, pack / 28);
    for (let x = step / 2; x < pack; x += step) box(step * 0.55, h * 0.86, b * 0.86, f * (l / 2 - t - x), h * 0.49, 0, steel);
    box(l, 0.025, 0.03, 0, h * 0.97, 0, steel);
    box(l, 0.02, 0.03, 0, 0.03, 0, steel);
    box(t, h, b * 0.35, (-f * (l - t)) / 2, h / 2, 0, steel);
    const across = it.rot ? 1 : -1; // доля ширины в сцене 3D отсчитывается по плану
    for (const [a, up] of Object.values(V3.data.ports))
      v3Rod(
        P(f * (l / 2 - 0.01), h * up, across * (a - 0.5) * b),
        P(f * (l / 2 + 0.03), h * up, across * (a - 0.5) * b),
        Math.min(0.09, b * 0.13),
        steel,
        g,
      );
  } else if (it.kind === 'pump') {
    const across = it.rot ? 1 : -1;
    for (let i = 0; i < it.count; i++) {
      const z = it.count === 2 ? across * (i ? 1 : -1) * (b / 2 - it.one / 2) : 0,
        ax = it.z + it.axis,
        top = it.z + h,
        R = Math.min(it.one / 2, l * 0.42);
      box(l * 0.7, it.z, it.one * 0.8, 0, it.z / 2, z, v3Mat(0xa7a297));
      v3Rod(P(-l / 2 + 0.005, ax, z), P(l / 2 - 0.005, ax, z), R * 0.42, m, g);
      for (const s of [-1, 1]) v3Rod(P((s * l) / 2, ax, z), P((s * l) / 2 - s * 0.02, ax, z), R * 0.72, steel, g);
      v3Rod(P(0, it.z + 0.005, z), P(0, ax + (top - ax) * 0.18, z), R * 0.85, m, g);
      v3Rod(P(0, ax + (top - ax) * 0.18, z), P(0, ax + (top - ax) * 0.32, z), R * 0.45, steel, g);
      v3Rod(P(0, ax + (top - ax) * 0.32, z), P(0, top, z), R * 0.62, v3Mat(bad ? 0xc0392b : 0x2f5fa8, see), g);
      box(R * 0.7, (top - ax) * 0.22, R * 0.35, 0, ax + (top - ax) * 0.6, z + R * 0.72, steel);
    }
  } else if (it.kind === 'tank') {
    const R = l / 2,
      foot = h > 0.6 ? 0.1 : 0.03,
      cap = Math.min(R * 0.5, (h - foot) * 0.25);
    v3Rod(P(0, foot + cap, 0), P(0, h - cap, 0), R, m, g);
    for (const [y, k] of [
      [foot + cap, -1],
      [h - cap, 1],
    ]) {
      const s = v3Mesh(new T.SphereGeometry(R, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2), m, P(0, y, 0), g);
      s.scale.y = (cap / R) * k;
      s.material = v3Mat(col, {side: T.DoubleSide});
    }
    for (let k = 0; k < 3; k++) {
      const a = (k * 2 * Math.PI) / 3;
      v3Rod(
        P(Math.cos(a) * R * 0.7, 0, Math.sin(a) * R * 0.7),
        P(Math.cos(a) * R * 0.7, foot + cap, Math.sin(a) * R * 0.7),
        0.015,
        steel,
        g,
      );
    }
  } else if (it.kind === 'panel') {
    box(l, h, b, 0, it.z + h / 2, 0);
    for (const k of [-1, 1]) box(l * 0.92, h * 0.94, 0.006, 0, it.z + h / 2, (k * b) / 2, v3Mat(0xd5d8db));
  } else {
    // узел ввода и подпитки: рама, трубы и арматура видны сквозь неё
    box(l, h, b, 0, h / 2, 0, v3Mat(col, {opacity: 0.12}));
    const e = new T.LineSegments(new T.EdgesGeometry(new T.BoxGeometry(l, h, b)), new T.LineBasicMaterial({color: col}));
    e.position.set(0, h / 2, 0);
    g.add(e);
  }
  const top = it.kind === 'inlet' ? h : it.z + h;
  const size = `${[l, b, h].map(x => Math.round(x * 1000)).join('×')}`;
  V3.labels.push({
    at: v3p(it.x + w / 2, it.y + d / 2, top + 0.12),
    html: `<b>${n}</b>`,
    full: `<b>${n}</b> ${esc(it.name)}<br>${size}${it.src === 'pre' ? ' *' : ''}`,
    bad,
  });
}

function v3Tube(t) {
  const T = V3.T,
    g = new T.Group(),
    col = new T.Color(pipeColor(t.code) || '#777'),
    m = v3Mat(col),
    r = Math.max(0.008, t.od / 2000);
  g.userData = {tube: t};
  V3.root.add(g);
  V3.pick.push(g);
  const pts = t.pts.map(p => v3p(...p)),
    iso = new T.Group();
  iso.name = 'iso';
  const im = v3Mat(col.clone().lerp(new T.Color(0xffffff), 0.55), {opacity: 0.38}),
    ri = r + t.iso / 1000;
  pts.forEach((p, i) => {
    if (i) v3Rod(pts[i - 1], p, r, m, g);
    if (i && i < pts.length - 1) v3Mesh(new T.SphereGeometry(r, 16, 12), m, p, g);
    if (i && t.iso) v3Rod(pts[i - 1], p, ri, im, iso);
  });
  g.add(iso);
  const fit = new T.Group();
  fit.name = 'fit';
  g.add(fit);
  for (const f of t.fit) v3Fit(f, fit);
}
/** Опоры: подвес — тяга к перекрытию, кронштейн — к стене, стойка — на пол. */
function v3Holds(list, r) {
  const T = V3.T,
    g = new T.Group(),
    m = v3Mat(0x7d8288, {metal: 0.4});
  g.name = 'hold';
  V3.root.add(g);
  for (const h of list) {
    const [x, y, z] = h.at,
      R = h.od / 2000,
      c = v3p(x, y, z),
      u = [new T.Vector3(1, 0, 0), new T.Vector3(0, 0, -1), new T.Vector3(0, 1, 0)][h.axis];
    v3Rod(c.clone().addScaledVector(u, -0.015), c.clone().addScaledVector(u, 0.015), R + 0.006, m, g);
    if (h.kind === 'hang') v3Rod(v3p(x, y, z + R), v3p(x, y, r.h), 0.005, m, g);
    else if (h.kind === 'floor') v3Rod(v3p(x, y, 0), v3p(x, y, z - R), 0.02, m, g);
    else {
      const to = [
        [x, [0, y]],
        [y, [x, 0]],
        [r.l - x, [r.l, y]],
        [r.b - y, [x, r.b]],
      ].sort((a, b) => a[0] - b[0])[0][1];
      v3Rod(v3p(x, y, z - R - 0.01), v3p(...to, z - R - 0.01), 0.014, m, g);
    }
  }
}
function v3Zones(list) {
  const T = V3.T,
    g = new T.Group(),
    m = v3Mat(0x2f8f5b, {opacity: 0.16});
  g.name = 'zone';
  V3.root.add(g);
  for (const {
    rect: [x0, y0, x1, y1],
  } of list)
    v3Mesh(new T.BoxGeometry(x1 - x0, 2, y1 - y0), m, v3p((x0 + x1) / 2, (y0 + y1) / 2, 1), g);
}
/** Арматура на трубе: корпус с фланцами, привод у регулирующих, мембрана у РДД, рукоятка у кранов. */
function v3Fit(f, to) {
  const T = V3.T,
    R = f.od / 2000,
    L = f.len / 2,
    u = [new T.Vector3(1, 0, 0), new T.Vector3(0, 0, -1), new T.Vector3(0, 1, 0)][f.axis],
    c = v3p(...f.at),
    up = f.axis === 2 ? new T.Vector3(1, 0, 0) : new T.Vector3(0, 1, 0);
  const body = v3Mat(f.tight ? 0xc0392b : {valve: 0xe8731a, rdd: 0x8a5a00}[f.kind] || 0x4a4f55),
    face = Math.min(0.02, L * 0.3), // толщина фланца
    g = new T.Group();
  g.userData = {fit: f};
  to.add(g);
  const at = k => c.clone().addScaledVector(u, k);
  v3Rod(at(-L), at(L), R * 1.15, body, g);
  if (L > 0.03) v3Rod(at(-L * 0.45), at(L * 0.45), R * 1.5 + 0.004, body, g);
  for (const s of [-1, 1]) v3Rod(at(s * L), at(s * (L - face)), R * 1.75 + 0.006, body, g);
  const over = k => c.clone().addScaledVector(up, k);
  if (f.kind === 'valve') {
    v3Rod(over(0), over(R + 0.09), 0.012, body, g);
    v3Rod(over(R + 0.07), over(R + 0.2), 0.04, v3Mat(0xdadcdf), g);
  } else if (f.kind === 'rdd') {
    v3Rod(over(0), over(R + 0.12), 0.014, body, g);
    v3Rod(over(R + 0.08), over(R + 0.12), 0.1, v3Mat(0xdadcdf), g);
  } else if (f.block === 'ITP_KRAN_SHAR') {
    v3Rod(over(0), over(R + 0.04), 0.007, body, g);
    v3Rod(over(R + 0.04), over(R + 0.04).addScaledVector(u, 0.09), 0.007, v3Mat(0xb5473a), g);
  } else if (f.block === 'ITP_RASHODOMER' || f.block === 'ITP_VODOSCHETCHIK') {
    v3Rod(over(0), over(R + 0.11), 0.035, v3Mat(0x2f5fa8), g);
  } else if (f.block === 'ITP_FILTR' || f.block === 'ITP_GRYAZEVIK') {
    v3Rod(over(0), over(-R - 0.09), R * 0.9, body, g);
  }
}

/* ---------- показ ---------- */
function v3Draw() {
  if (!V3.r || !V3.root) return;
  V3.scene.background = new V3.T.Color(getComputedStyle(document.body).backgroundColor);
  V3.r.render(V3.scene, V3.cam);
  const box = $('#v3lab');
  if (!box) return;
  const el = V3.r.domElement,
    W = el.clientWidth,
    H = el.clientHeight,
    full = v3opt().dim;
  const put = [...V3.labels.map(x => ({...x, html: full ? x.full : x.html})), ...(V3.size || [])];
  box.innerHTML = put
    .map(x => {
      const p = x.at.clone().project(V3.cam);
      if (p.z > 1) return '';
      return `<span class="${x.cls || ''}${x.bad ? ' bad' : ''}" style="left:${(((p.x + 1) / 2) * W).toFixed(1)}px;top:${(((1 - p.y) / 2) * H).toFixed(1)}px">${x.html}</span>`;
    })
    .join('');
}
function v3Resize() {
  const h = $('#v3host');
  if (!h || !V3.r || !h.clientWidth) return;
  V3.r.setSize(h.clientWidth, h.clientHeight);
  V3.cam.aspect = h.clientWidth / h.clientHeight;
  V3.cam.updateProjectionMatrix();
  v3Draw();
}
function v3Options() {
  const o = v3opt();
  V3.root.traverse(x => {
    if (x.name in o) x.visible = o[x.name];
  });
}
function v3Look(k) {
  const r = S.gen.room?.room;
  if (!r) return;
  const c = v3p(r.l / 2, r.b / 2, r.h * 0.4),
    half = Math.tan(((V3.cam.fov / 2) * Math.PI) / 180) * Math.min(1, V3.cam.aspect),
    d = {iso: [0.5, 0.62, 0.85], top: [0, 1, 0.001], front: [0, 0.12, 1], side: [1, 0.12, 0]}[k],
    size = ((Math.hypot(r.l, r.b, r.h) / 2) * (k === 'iso' ? 0.84 : 0.98)) / Math.sin(Math.atan(half)) / Math.hypot(...d);
  V3.ctl.target.copy(c);
  V3.cam.position.set(c.x + d[0] * size, c.y + d[1] * size, c.z + d[2] * size);
  V3.ctl.update();
  v3Draw();
}

/** Подойти к предмету ближе, не меняя направления взгляда. */
function v3Near(it) {
  const w = it.rot ? it.b : it.l,
    d = it.rot ? it.l : it.b,
    c = v3p(it.x + w / 2, it.y + d / 2, it.z + it.h / 2),
    dir = V3.cam.position.clone().sub(V3.ctl.target).normalize();
  V3.ctl.target.copy(c);
  V3.cam.position.copy(c).addScaledVector(dir, Math.max(1.2, Math.hypot(w, d, it.h) * 2.4));
  V3.ctl.update();
  v3Draw();
}

/** Размерные линии выбранного предмета: длина, ширина, высота в мм. */
function v3Size(it) {
  const T = V3.T;
  for (const x of [...V3.dims.children]) {
    V3.dims.remove(x);
    v3Free(x);
  }
  V3.size = [];
  if (!it) return;
  const w = it.rot ? it.b : it.l,
    d = it.rot ? it.l : it.b,
    z0 = it.kind === 'panel' || it.kind === 'pump' ? it.z : 0,
    z1 = z0 + it.h,
    o = 0.08,
    x0 = it.x,
    y0 = it.y,
    x1 = x0 + w,
    y1 = y0 + d,
    mm = x => Math.round(x * 1000);
  const mat = new T.LineBasicMaterial({color: 0xe8731a, depthTest: false});
  const seg = (a, b, text) => {
    V3.dims.add(new T.LineSegments(new T.BufferGeometry().setFromPoints([v3p(...a), v3p(...b)]), mat));
    V3.size.push({at: v3p((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2), html: text, cls: 'dim'});
  };
  seg([x0, y0 - o, z0], [x1, y0 - o, z0], mm(w));
  seg([x1 + o, y0, z0], [x1 + o, y1, z0], mm(d));
  seg([x1 + o, y0 - o, z0], [x1 + o, y0 - o, z1], mm(it.h));
  const box = new T.LineSegments(new T.EdgesGeometry(new T.BoxGeometry(w, it.h, d)), mat);
  box.position.copy(v3p((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2));
  V3.dims.add(box);
}

function v3Pick(e) {
  const T = V3.T,
    b = V3.r.domElement.getBoundingClientRect(),
    ray = new T.Raycaster();
  ray.setFromCamera(new T.Vector2(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2), V3.cam);
  const seen = x => {
    for (let o = x; o; o = o.parent) if (!o.visible) return false;
    return true;
  };
  // рама узла ввода прозрачна: сначала то, что за ней
  const hits = ray.intersectObjects(V3.pick, true).filter(h => h.object.isMesh && seen(h.object)),
    hit = hits.find(h => !h.object.material.transparent) || hits[0];
  let o = hit?.object,
    fit = null;
  while (o && !o.userData.item && !o.userData.tube) {
    fit ||= o.userData.fit;
    o = o.parent;
  }
  v3Select(o ? {...o.userData, fit} : null);
}
function v3Select(sel) {
  V3.sel = sel;
  v3Size(sel?.item);
  const c = $('#v3card');
  if (c) {
    c.hidden = !sel;
    c.innerHTML = !sel ? '' : sel.item ? v3ItemCard(sel.item) : v3TubeCard(sel.tube, sel.fit);
    v3Bind();
  }
  v3Draw();
}
const v3Rows = L =>
  L.filter(x => x[1])
    .map(([a, b]) => `<div><span>${a}</span><b>${b}</b></div>`)
    .join('');
function v3ItemCard(it) {
  const mm = x => Math.round(x * 1000);
  return `<button class="x" data-v3x aria-label="Закрыть">×</button><h3>${esc(it.name)}</h3>${v3Rows([
    ['Позиция', it.pos ? esc(it.pos) : ''],
    ['Габариты L×B×H', `${mm(it.l)}×${mm(it.b)}×${mm(it.h)} мм`],
    ['Один насос', it.count === 2 ? `${mm(it.l)}×${mm(it.one)}×${mm(it.h)} мм` : ''],
    ['Масса', it.mass ? `${plain(it.mass, 0)} кг${it.count === 2 ? ' (один)' : ''}` : ''],
  ])}<p>${esc(it.note)}</p><button class="btn sm" data-v3near>Приблизить</button>`;
}
function v3TubeCard(t, f) {
  const x = S.gen.pipes?.rows.find(r => r.id === t.id);
  return `<button class="x" data-v3x aria-label="Закрыть">×</button><h3>${pipeSw(t.code)} ${esc(t.code)} · DN ${t.dn}</h3>${v3Rows([
    ['Участок', x ? `${esc(x.from)} → ${esc(x.to)}` : ''],
    ['Элемент', f ? `${esc(f.name)}, DN ${f.dn}` : ''],
    ['Длина элемента', f ? `${Math.round(f.len * 1000)} мм${f.cat ? '' : ' (типичная)'}` : ''],
    ['Труба', x ? `${plain(x.od, 1)}×${plain(x.wall, 1)} мм` : ''],
    ['Изоляция', t.iso ? `${t.iso} мм` : ''],
    ['Длина', t.tank ? `${fmt(t.len, 1)} м` : !t.spare && x?.len ? `${fmt(x.len, 1)} м` : ''],
    ['Расход', x?.g ? `${fmt(x.g, 2)} т/ч` : ''],
    ['Скорость', x?.v ? `${fmt(x.v, 2)} м/с` : ''],
    ['Потери', x?.dp ? `${fmt(x.dp, 2)} кПа` : ''],
  ])}<p>${t.tank ? 'Подводка к расширительному баку. DN — допущение: уточните по штуцеру бака. В спецификацию труб не входит.' : t.spare ? 'Ветвь ко второму насосу, место условное.' : 'Отметка — от пола, трасса предварительная.'}</p>${!t.spare && x ? '<button class="btn sm" data-v3run>Показать на схеме</button>' : ''}`;
}

function v3Bind() {
  const b = $('#v3');
  if (!b) return;
  b.querySelectorAll('[data-v3v]').forEach(x => {
    x.onclick = () => v3Look(x.dataset.v3v);
  });
  b.querySelectorAll('[data-v3o]').forEach(x => {
    x.onchange = () => {
      v3opt()[x.dataset.v3o] = x.checked;
      v3Options();
      v3Draw();
    };
  });
  const f = b.querySelector('[data-v3full]'),
    c = b.querySelector('[data-v3x]'),
    r = b.querySelector('[data-v3run]');
  f.onclick = () => v3Full(!v3opt().full);
  const nr = b.querySelector('[data-v3near]');
  if (nr) nr.onclick = () => v3Near(V3.sel.item);
  b.querySelectorAll('[data-v3tube]').forEach(x => {
    x.onclick = () => {
      const tube = S.gen.scene.tubes.find(t => t.id === +x.dataset.v3tube && !t.spare);
      if (tube) v3Select({tube});
    };
  });
  if (c) c.onclick = () => v3Select(null);
  if (r)
    r.onclick = () => {
      const x = S.gen.pipes.rows.find(q => q.id === V3.sel.tube.id);
      v3Full(false);
      showRun(x.key);
    };
}
function v3Full(on) {
  v3opt().full = on;
  const b = $('#v3');
  if (!b) return;
  b.classList.toggle('full', on);
  b.querySelector('[data-v3full]').textContent = on ? 'Свернуть' : 'На весь экран';
  v3Resize();
}
document.addEventListener(
  'keydown',
  e => {
    if (e.key !== 'Escape' || !$('#v3') || !(V3.sel || v3opt().full)) return;
    e.stopPropagation();
    if (V3.sel) v3Select(null);
    else v3Full(false);
  },
  true,
);
