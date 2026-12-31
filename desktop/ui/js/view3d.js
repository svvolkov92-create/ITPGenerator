/* Помещение ИТП в 3D: оборудование по габаритам каталога, трубы с отметками. Геометрия — из S.gen.scene. */
'use strict';
/* ---------- 3D-вид помещения ---------- */
// Один холст на всё время работы: при перерисовке страницы он переезжает в новое место, ракурс сохраняется.
const V3 = {T: null, r: null, cam: null, ctl: null, scene: null, root: null, box: null, data: null, sel: null, labels: [], fail: ''};
const V3_VIEW = {iso: 'Общий вид', top: 'Сверху', front: 'Спереди', side: 'Сбоку'};
const V3_OPT = {iso: 'Изоляция', dim: 'Размеры', wall: 'Стены', fit: 'Арматура', hold: 'Опоры', zone: 'Зоны обслуживания'};
const v3opt = () => (S.v3 ||= {iso: false, dim: false, wall: true, fit: true, hold: true, zone: false, full: false, move: false});
const V3_KIND = {hx: 0x6f8fa8, pump: 0x3f7d5a, tank: 0xb5473a, panel: 0x8a8f96, inlet: 0x8c7a5b, makeup: 0x8c7a5b, upd: 0xb5473a};

function v3Html() {
  const o = v3opt();
  return `<div class="v3" id="v3"><div class="v3bar"><div class="seg">${Object.entries(V3_VIEW)
    .map(([k, n]) => `<button data-v3v="${k}">${n}</button>`)
    .join('')}</div>${Object.entries(V3_OPT)
    .map(([k, n]) => `<label class="lyr"><input type="checkbox" data-v3o="${k}"${o[k] ? ' checked' : ''}> ${n}</label>`)
    .join(
      '',
    )}<span style="flex:1"></span>${mvCount() ? `<button class="btn sm" data-mvall${approved() ? ' disabled' : ''}>Трубы автоматически</button>` : ''}<button class="btn sm${o.move ? ' pri' : ''}" data-mvon aria-pressed="${o.move}"${approved() ? ' disabled' : ''}>Двигать</button><button class="btn sm" data-v3full>${o.full ? 'Свернуть' : 'На весь экран'}</button></div>
    <div class="v3host" id="v3host"><div class="v3lab" id="v3lab"></div><div class="v3card" id="v3card" hidden></div></div>
    <div class="note v3note">Левая кнопка — вращать, правая — сдвинуть, колесо — ближе. Щелчок по предмету, трубе или опоре — параметры и размеры. «Двигать» — тяните оборудование по полу, а трубу поперёк неё: вбок или по высоте; точное место — числом в карточке. Опоры, длины и потери пересчитаются. Трассы предварительные. Арматура — в каталожной длине; красная не помещается на прямой трубе. Полупрозрачное оборудование — без модели, размеры приняты.</div>${v3Notes()}</div>`;
}

/** Что в помещении не сходится: трубы в проходах и участки, где арматуре мало места. */
function v3Notes() {
  const s = S.gen.scene,
    list = [...(s?.clash || []), ...(s?.low || []), ...(s?.straight || []), ...(s?.serve || []), ...(s?.tight || []), ...(s?.loose || [])];
  if (!list.length) return '';
  const rows = list.map(x => `<li><button class="lnk" data-v3tube="${x.run}">${esc(x.text)}</button></li>`).join('');
  return `<details class="v3todo"${list.length < 6 ? ' open' : ''}><summary>Проверить при компоновке: ${list.length}</summary><ul>${rows}</ul><p class="note">Трассы и места опор — предварительные. Сдвиньте трубу или оборудование либо задайте помещение больше.</p></details>`;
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
  V3.r.shadowMap.enabled = true;
  V3.r.shadowMap.type = T.PCFShadowMap;
  V3.T = T;
  V3.cam = new T.PerspectiveCamera(42, 1.5, 0.05, 200);
  V3.scene = new T.Scene();
  V3.scene.add(new T.HemisphereLight(0xffffff, 0x9a948a, 1.0));
  const sun = new T.DirectionalLight(0xffffff, 1.6);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.bias = -0.0006;
  sun.shadow.normalBias = 0.01;
  V3.sun = sun;
  V3.scene.add(sun, sun.target);
  V3.scene.environment = v3Sky();
  V3.scene.environmentIntensity = 0.55;
  V3.ctl = new OrbitControls(V3.cam, V3.r.domElement);
  V3.ctl.maxPolarAngle = Math.PI * 0.55;
  V3.ctl.addEventListener('change', v3Draw);
  V3.obs = new ResizeObserver(v3Resize);
  let down = null;
  const el = V3.r.domElement;
  el.addEventListener('pointerdown', mvStart, true); // раньше, чем вид начнёт вращаться
  el.addEventListener('pointerdown', e => {
    down = [e.clientX, e.clientY];
  });
  el.addEventListener('pointerup', e => {
    if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 4 && !e.button) v3Pick(e);
    down = null;
  });
}

/** Отражения для металла: светлый потолок, тёмный пол. */
function v3Sky() {
  const T = V3.T,
    sky = new T.Scene(),
    gen = new T.PMREMGenerator(V3.r),
    side = c => new T.MeshBasicMaterial({color: c, side: T.BackSide}),
    [w, top, low] = [side(0xb9bcc0), side(0xffffff), side(0x6f6a61)];
  sky.add(new T.Mesh(new T.BoxGeometry(10, 4, 10), [w, w, top, low, w, w]));
  const map = gen.fromScene(sky, 0.03).texture;
  gen.dispose();
  return map;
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
    for (const m of [x.material].flat()) if (m && !m.userData.shared) m.dispose();
  });
}

function v3Build() {
  const T = V3.T,
    s = S.gen.scene,
    plan = S.gen.room;
  const was = V3.parts || new Map();
  for (const x of was.values()) x.group.removeFromParent(); // готовые модели переживут перестройку
  if (V3.root) {
    V3.scene.remove(V3.root);
    v3Free(V3.root);
  }
  V3.root = new T.Group();
  V3.mats ||= new Map();
  V3.parts = new Map();
  V3.doors = [];
  V3.ghost = V3.mark = null;
  V3.tip = [];
  V3.scene.add(V3.root);
  V3.data = s;
  V3.labels = [];
  V3.pick = [];
  if (!s || !plan) {
    was.forEach(x => v3Free(x.group));
    return v3Draw();
  }
  const r = plan.room,
    key = `${r.l}×${r.b}×${r.h}`,
    far = Math.hypot(r.l, r.b) / 2 + 0.5;
  V3.sun.position.set(r.l / 2 + 3, 12, -r.b / 2 + 4);
  V3.sun.target.position.set(r.l / 2, 0, -r.b / 2);
  Object.assign(V3.sun.shadow.camera, {left: -far, right: far, top: far, bottom: -far, near: 1, far: 20});
  V3.sun.shadow.camera.updateProjectionMatrix();
  v3Room(r);
  const bad = new Set(plan.problems.flatMap(p => [p.a, p.b]));
  /** Модель строится, только если её данные изменились: перенос одного предмета не перестраивает остальное. */
  const part = (kind, to, data, make) => {
    let key = `${kind}${JSON.stringify(data)}`;
    while (V3.parts.has(key)) key += '+'; // одинаковые предметы
    const x = was.get(key) || make();
    was.delete(key);
    V3.parts.set(key, x);
    to.add(x.group);
    if (x.label) V3.labels.push(x.label);
    return x.group;
  };
  const size = [r.l, r.b, r.h];
  s.items.forEach((it, i) => {
    const args = [it, i + 1, bad.has(it.key)];
    V3.pick.push(part('item', V3.root, [args, size, s.ports], () => v3Item(...args)));
  });
  for (const t of s.tubes) V3.pick.push(part('tube', V3.root, [t, size, v3opt().fit, pipeColor(t.code)], () => ({group: v3Tube(t)})));
  V3.holds = new T.Group();
  V3.holds.name = 'hold';
  V3.root.add(V3.holds);
  for (const h of s.supports) part('hold', V3.holds, [h, size], () => ({group: v3HoldModel(h, r)}));
  was.forEach(x => v3Free(x.group));
  v3Zones(s.zones);
  // пересечения: красный шар и подпись видны сквозь всё
  for (const c of s.clash) {
    const m = v3Mat(0xd8231c, {opacity: 0.55}),
      at = v3p(...c.at);
    m.depthTest = false;
    v3Mesh(new T.SphereGeometry(0.11, 20, 14), m, at);
    V3.labels.push({at: at.clone().add(new T.Vector3(0, 0.2, 0)), html: 'пересечение', full: 'пересечение', bad: true});
  }
  V3.dims = new T.Group();
  V3.root.add(V3.dims);
  if (V3.box !== key) {
    V3.box = key;
    v3Look('iso');
  }
  v3Options();
  v3Resize();
  v3Reselect();
}
/** После пересчёта выбранное остаётся выбранным. */
function v3Reselect() {
  const {item, tube, seg} = V3.sel || {};
  let next = null;
  if (item) next = V3.data.items.find(i => i.key === item.key);
  if (next) return v3Select({item: next});
  if (tube) next = V3.data.tubes.find(t => t.move && t.move === tube.move);
  if (next && seg) {
    const p = seg.a.map((v, k) => (v + seg.b[k]) / 2);
    return v3Select({tube: next, seg: mvFind(next, p)});
  }
  if (V3.sel) v3Select(next ? {tube: next, seg: null} : null);
}

function v3Room(r) {
  const T = V3.T,
    line = new T.LineBasicMaterial({color: 0x9b968c}),
    walls = new T.Group();
  walls.name = 'wall';
  V3.root.add(walls);
  const floor = v3Mesh(new T.PlaneGeometry(r.l, r.b), v3Mat(0xd9d5cc), v3p(r.l / 2, r.b / 2, 0));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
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
      v3Door(walls, v3p(x0 + (dx * (a + b)) / 2, y0 + (dy * (a + b)) / 2, 0), b - a, DOOR, turn);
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

/** Дверь: полотно, коробка, ручка. */
function v3Door(to, at, w, h, turn) {
  const T = V3.T,
    g = new T.Group(),
    k = v3Kit(g),
    P = (x, y, z) => new T.Vector3(x, y, z),
    leaf = v3Paint(0x8d949b);
  g.position.copy(at);
  g.rotation.y = turn;
  k.box(w - 0.06, h - 0.04, 0.05, P(0, h / 2, 0.03), leaf);
  for (const s of [-1, 1]) k.box(0.05, h, 0.09, P(s * (w / 2 - 0.02), h / 2, 0), v3Paint('dark'));
  k.box(w, 0.05, 0.09, P(0, h - 0.02, 0), v3Paint('dark'));
  for (const s of [-1, 1]) k.box(0.12, 0.02, 0.02, P(w / 2 - 0.14, h * 0.5, 0.03 + s * 0.05), v3Paint('zinc'));
  k.done();
  g.userData = {look: P(0, 0, 1).applyAxisAngle(P(0, 1, 0), turn)};
  V3.doors.push(g);
  to.add(g);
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
  const col = bad ? 0xc0392b : V3_KIND[it.kind],
    see = it.src === 'pre' && it.kind !== 'panel' ? 0.45 : 1, // размеры — допущение: предмет полупрозрачный
    m = v3Paint(col, see),
    k = v3Kit(g),
    {l, b, h} = it;
  // сторона обслуживания — в осях предмета
  const look = v3dir(it.look || [0, 1, 0]).applyAxisAngle(new T.Vector3(0, 1, 0), it.rot ? -Math.PI / 2 : 0),
    out = look.z < -0.5 ? -1 : 1;
  if (it.kind === 'hx') v3Hx(k, it, m, see);
  else if (it.kind === 'pump') {
    const across = it.rot ? 1 : -1;
    for (let i = 0; i < it.count; i++)
      v3Pump(k, {...it, bad}, it.count === 2 ? across * (i ? 1 : -1) * (b / 2 - it.one / 2) : 0, m, see, out);
  } else if (it.kind === 'tank') v3Tank(k, it, m, see, look);
  else if (it.kind === 'panel') v3Panel(k, it, m, see, out);
  else if (it.kind === 'upd') v3Unit(k, it, m, see, out);
  else v3Frame(k, it, m);
  k.done();
  const top = it.kind === 'inlet' ? h : it.z + h;
  const size = `${[l, b, h].map(x => Math.round(x * 1000)).join('×')}`;
  const label = {
    at: v3p(it.x + w / 2, it.y + d / 2, top + 0.12),
    html: `<b>${n}</b>`,
    full: `<b>${n}</b> ${esc(it.name)}<br>${size}${it.src === 'pre' ? ' *' : ''}`,
    bad,
  };
  return {group: g, label};
}

function v3Tube(t) {
  const T = V3.T,
    g = new T.Group(),
    code = pipeColor(t.code) || '#777',
    r = Math.max(0.008, t.od / 2000),
    pts = t.pts.map(p => v3p(...p)),
    part = name => {
      const x = new T.Group();
      x.name = name;
      g.add(x);
      return x;
    };
  g.userData = {tube: t};
  const k = v3Kit(g),
    paint = v3Paint(new T.Color(code).getHex());
  if (v3opt().fit) v3Pipe(k, pts, r, paint, t.fit, f => v3Cone(f, r));
  else v3Pipe(k, pts, r, paint);
  for (const p of [pts[0], pts.at(-1)]) k.ball(p, r, paint); // стык с соседним участком без щели
  k.done();
  if (t.iso) {
    // цилиндры в фольге: у арматуры прерываются, цвет трубы — на бандажах
    const iso = v3Kit(part('iso')),
      R = r + t.iso / 1000;
    v3Pipe(iso, pts, R, v3Paint('plate'), t.fit, f => v3Cone(f, r) + 0.03);
    pts.forEach((p, i) => {
      if (!i) return;
      const u = p.clone().sub(pts[i - 1]),
        L = u.length();
      u.normalize();
      for (let s = 0.3; s < L - 0.2; s += 0.6) {
        const c = pts[i - 1].clone().addScaledVector(u, s);
        if (t.fit.some(f => v3p(...f.at).distanceTo(c) < f.len / 2 + 0.06)) continue;
        iso.rod(c.clone().addScaledVector(u, -0.012), c.clone().addScaledVector(u, 0.012), R + 0.002, paint, undefined, 24);
      }
    });
    iso.done();
  }
  const fit = part('fit');
  for (const f of t.fit) {
    const one = new T.Group();
    one.userData = {fit: f};
    fit.add(one);
    const q = v3Kit(one);
    v3Fit(q, f, r);
    q.done();
  }
  for (const x of t.sensors || []) {
    const q = v3Kit(fit);
    v3Sensor(
      q,
      x,
      r,
      t.fit.find(f => f.key === x.of),
    );
    q.done();
  }
  return g;
}
/** Опора: подвес — тяги к перекрытию, кронштейн — к стене, стойка — на пол. */
function v3HoldModel(h, r) {
  const g = new V3.T.Group(),
    k = v3Kit(g);
  g.userData = {hold: h};
  v3Hold(k, h, r);
  k.done();
  return g;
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
/* ---------- показ ---------- */
function v3Draw() {
  if (!V3.r || !V3.root) return;
  V3.scene.background = new V3.T.Color(getComputedStyle(document.body).backgroundColor);
  // дверь, как и стена, снаружи не видна
  for (const g of V3.doors) g.visible = g.userData.look.dot(V3.cam.position.clone().sub(g.position)) < 0;
  V3.r.render(V3.scene, V3.cam);
  const box = $('#v3lab');
  if (!box) return;
  const el = V3.r.domElement,
    W = el.clientWidth,
    H = el.clientHeight,
    full = v3opt().dim;
  const put = [...V3.labels.map(x => ({...x, html: full ? x.full : x.html})), ...(V3.size || []), ...(V3.tip || [])];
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

/** Что под указателем: {item | tube, fit | hold, point, group}. */
function v3Hit(e) {
  const seen = x => {
    for (let o = x; o; o = o.parent) if (!o.visible) return false;
    return true;
  };
  // рама узла ввода прозрачна: сначала то, что за ней
  const hits = mvRay(e)
      .intersectObjects([...V3.pick, V3.holds], true)
      .filter(h => h.object.isMesh && seen(h.object)),
    hit = hits.find(h => !h.object.material.transparent) || hits[0];
  let o = hit?.object,
    fit = null;
  while (o && !o.userData.item && !o.userData.tube && !o.userData.hold) {
    fit ||= o.userData.fit;
    o = o.parent;
  }
  return o ? {...o.userData, fit, point: hit.point, group: o} : null;
}
function v3Pick(e) {
  if (!V3.root || !V3.pick.length) return;
  const h = v3Hit(e);
  if (h?.tube) h.seg = h.tube.spare ? null : mvFind(h.tube, [h.point.x, -h.point.z, h.point.y]);
  v3Select(h);
}
function v3Select(sel) {
  V3.sel = sel;
  v3Size(sel?.item);
  mvGhost(sel?.seg ? [sel.seg.a, sel.seg.b] : null, sel?.tube?.od, 'mark');
  const c = $('#v3card');
  if (c) {
    c.hidden = !sel;
    c.innerHTML = !sel ? '' : sel.item ? v3ItemCard(sel.item) : sel.hold ? v3HoldCard(sel.hold) : v3TubeCard(sel.tube, sel.fit);
    v3Bind();
  }
  v3Draw();
}
function v3HoldCard(h) {
  return `<button class="x" data-v3x aria-label="Закрыть">×</button><h3>${V3_HOLD[h.kind]}</h3>${v3Rows([
    ['Труба', `${esc(h.code)} DN ${h.dn}`],
    ['Диаметр хомута', `${plain(h.pipe, 1)} мм`],
    ['Нагрузка', `${fmt(h.load, 1)} кг`],
  ])}<p>${h.tight ? 'Свободного места не нашлось — показана условно.' : 'Место и вид опоры программа выбирает сама; шаг — по СП 73.13330.2016, табл. 2.'} Нагрузка — труба с водой, изоляцией и арматурой, со стояками.</p>`;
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
  ])}<p>${esc(it.note)}</p>${mvFields(V3.sel)}<button class="btn sm" data-v3near>Приблизить</button>`;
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
  ])}<p>${t.tank ? `Подводка к ${t.tank.endsWith('.upd') ? 'установке поддержания давления' : 'расширительному баку'}. DN — допущение: уточните по штуцеру. В спецификацию труб не входит.` : t.spare ? 'Ветвь ко второму насосу, место условное.' : 'Отметка — от пола, трасса предварительная.'}</p>${mvFields(V3.sel)}${!t.spare && x ? '<button class="btn sm" data-v3run>Показать на схеме</button>' : ''}`;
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
      if (x.dataset.v3o === 'fit') return v3Build(); // без арматуры труба сплошная
      v3Options();
      v3Draw();
    };
  });
  const f = b.querySelector('[data-v3full]'),
    c = b.querySelector('[data-v3x]'),
    r = b.querySelector('[data-v3run]');
  f.onclick = () => v3Full(!v3opt().full);
  const on = b.querySelector('[data-mvon]'),
    all = b.querySelector('[data-mvall]');
  on.onclick = () => {
    const now = (v3opt().move = !v3opt().move);
    on.classList.toggle('pri', now);
    on.setAttribute('aria-pressed', now);
    $('#v3host').classList.toggle('moving', now);
  };
  $('#v3host').classList.toggle('moving', !!v3opt().move);
  if (all) all.onclick = mvAutoAll;
  if (V3.sel && !$('#v3card').hidden) mvBindCard($('#v3card'));
  const nr = b.querySelector('[data-v3near]');
  if (nr) nr.onclick = () => v3Near(V3.sel.item);
  b.querySelectorAll('[data-v3tube]').forEach(x => {
    x.onclick = () => {
      const tube = S.gen.scene.tubes.find(t => t.id === +x.dataset.v3tube && !t.spare);
      if (tube) v3Select({tube, seg: null});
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
